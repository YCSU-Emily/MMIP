"""LLM 即時程式碼生成器（真實 LLM；原始輸出逐字保存）。

- 使用已驗收的 erixnet_a3.agent_controller.LocalLLMClient（只讀使用，不修改）。
- 提取回應中第一個 ```python 圍欄（無圍欄則取整段）。
- 最多 2 次嘗試；第 2 次附帶第 1 次的驗證/執行錯誤（錯誤回饋，全部留痕）。
- 絕不偽造：LLM 呼叫失敗 → 拋出 CodegenLLMError（保留錯誤紀錄並停止）。
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict

from erixnet_a3.agent_controller import LocalLLMClient


class CodegenLLMError(RuntimeError):
    """LLM 呼叫層級失敗（transport / 非 200 / 空回應）。"""


SYSTEM_NOTE = """\
You are writing one standalone Python file that will be executed by an automated
sandbox. Rules:
- Available imports ONLY: numpy (as np), PIL.Image (from PIL import Image), math.
- Do NOT use: os, sys, subprocess, socket, shutil, requests, urllib, ctypes, cv2,
  pathlib, or any other module. Do NOT use eval/exec/compile/open/getattr.
- The input image is at the RELATIVE path "input.png" (grayscale, 8-bit).
  It is the ONLY input file you may read.
- Write the result to the RELATIVE path "output.png" (same size, 8-bit grayscale).
  It is the ONLY file you may write.
- Do not use any other file path, absolute path, or file operation.
- The script must be deterministic, must finish within 120 seconds, and must print
  a short JSON summary {"status": "ok"} on success.
- Respond with the COMPLETE code in a single ```python fenced block, nothing else.
"""

TASK_TEMPLATE = """\
Task: The input image contains a periodic moiré pattern (repeating fine grid/lines)
superimposed on a natural photo. Remove the periodic interference while preserving
the main image structure (shapes, textures, brightness). A frequency-domain
(notch / band-stop) approach is appropriate. Do not simply blur or darken the image.
"""

RETRY_TEMPLATE = """\

Previous attempt FAILED. Error (verbatim):
{error}

Write the corrected complete code again (single ```python block).
"""


@dataclass
class Generation:
    attempt: int
    prompt: str
    raw_content: str
    reasoning_content: str
    extracted_code: str
    usage: Dict[str, Any]
    response_time_s: float
    ts: str
    error: str = ""


@dataclass
class CodegenResult:
    generations: list = field(default_factory=list)
    final_code: str = ""
    final_attempt: int = 0
    total_llm_calls: int = 0
    failed: bool = True
    failure_reason: str = ""


def _extract_code(content: str) -> str:
    m = re.search(r"```python\s*\n(.*?)```", content, re.DOTALL)
    if m:
        return m.group(1).strip() + "\n"
    m = re.search(r"```\s*\n(.*?)```", content, re.DOTALL)
    if m:
        return m.group(1).strip() + "\n"
    return content.strip() + "\n"


def generate(
    llm_cfg: Dict[str, Any],
    validate_and_run,
    max_attempts: int = 2,
) -> CodegenResult:
    """validate_and_run(code) -> (ok: bool, error: str)."""
    client = LocalLLMClient(
        base_url=llm_cfg["base_url"],
        model_id=llm_cfg["model_id"],
        max_tokens=llm_cfg.get("max_tokens", 4096),
        temperature=llm_cfg.get("temperature", 0.0),
        timeout=llm_cfg.get("timeout", 600),
    )
    result = CodegenResult()
    prompt = SYSTEM_NOTE + "\n" + TASK_TEMPLATE
    last_error = ""
    for attempt in range(1, max_attempts + 1):
        if last_error:
            prompt = prompt + RETRY_TEMPLATE.format(error=last_error[:2000])
        t0 = time.time()
        try:
            resp = client.chat([{"role": "user", "content": prompt}])
        except Exception as e:  # noqa: BLE001 — preserve verbatim and stop
            raise CodegenLLMError(f"attempt {attempt}: {type(e).__name__}: {e}") from e
        rt = time.time() - t0
        result.total_llm_calls += 1
        if not resp.get("ok"):
            raise CodegenLLMError(
                f"attempt {attempt}: LLM call failed — "
                f"error={resp.get('error')!r} http={resp.get('http_status')}"
            )
        content = resp.get("content") or ""
        if not content.strip():
            raise CodegenLLMError(f"attempt {attempt}: empty LLM content")
        gen = Generation(
            attempt=attempt,
            prompt=prompt,
            raw_content=content,
            reasoning_content=resp.get("reasoning_content") or "",
            extracted_code=_extract_code(content),
            usage=resp.get("usage") or {},
            response_time_s=round(rt, 2),
            ts=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        )
        result.generations.append(gen)
        ok, err = validate_and_run(gen.extracted_code)
        if ok:
            result.final_code = gen.extracted_code
            result.final_attempt = attempt
            result.failed = False
            result.failure_reason = ""
            return result
        last_error = err
        gen.error = err
    result.failure_reason = last_error
    return result
