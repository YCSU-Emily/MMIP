#!/usr/bin/env python3
"""Assignment 3 — 受控持久化 REACT Demo（獨立 demo script，非生產程式碼）。

真實組件（全部為已驗收生產模組，未經修改）：
  AdvancedAgent（erixnet_a3/react/react_agent.py）
  ReactExecutor / Decision Parser / Validator（react_executor.py / decision_logger.py）
  CapabilityMatcher（capability_matcher.py）
  FunctionRegistry（11 Functions，A2 唯讀沿用）/ SkillRegistry（2 Skills，真實 subprocess）
真實 LLM：本地開源 llama-server（http://127.0.0.1:36293，Qwen3.8-27B-UD-Q4_K_M）。

唯一的 runtime patch：LocalLLMClient.chat 的 logging wrapper（只記錄
prompt 逐字 + 回應逐字 到 react_trace.jsonl；不改變任何行為、不偽造回應）。

輸出（全部寫入 workspace/output/react_demo/，絕不寫 evidence/）：
  react_trace.jsonl            — 每次 LLM 呼叫：prompt 逐字 + 原始回應逐字 + usage
  decisions/<task_id>.jsonl    — 引擎原生：每輪 14 候選客觀分 + 決策 + outcome
  <task_id>_summary.json       — 引擎原生：termination / rounds / error_log
  （demo_report.md、run_log.txt、截圖由後續步驟產生）
"""
from __future__ import annotations

import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[3]   # docs/assignment3/demo -> A3 root
sys.path.insert(0, str(ROOT))

OUT = ROOT / "workspace" / "output" / "react_demo"
OUT.mkdir(parents=True, exist_ok=True)

from erixnet_a3.agent_controller import LocalLLMClient  # noqa: E402
from erixnet_a3.react.advanced_agent import run_react_task  # noqa: E402

TRACE = OUT / "react_trace.jsonl"
TRACE.write_text("")   # fresh per run (this file is demo-owned, not evidence)
CALLS = {"n": 0}

_orig_chat = LocalLLMClient.chat

def _logging_chat(self, messages):
    CALLS["n"] += 1
    rec = {
        "call_id": CALLS["n"],
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "base_url": self.base_url,
        "model_id": self.model_id,
        "prompt": messages[0]["content"] if len(messages) == 1 else messages,
    }
    resp = _orig_chat(self, messages)
    rec["response"] = resp
    with TRACE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return resp

LocalLLMClient.chat = _logging_chat   # runtime logging only; behavior unchanged


def main() -> int:
    import os
    task = os.environ.get("ERIXNET_DEMO_TASK") or (
        "請對這張照片執行完整的檢查與校正流程，共三個步驟：\n"
        "(1) 先分析這張照片的影像品質，輸出客觀品質報告；\n"
        "(2) 再將影像順時針旋轉 90 度，存成新的檔案；\n"
        "(3) 最後，對旋轉後的影像移除週期性摩爾紋（moiré pattern）干擾，同時保留主要影像結構。\n"
        "請逐步執行，每一步都使用合適的工具。"
    )
    assets = {"input_images": [str(ROOT / "workspace" / "input" / (
        os.environ.get("ERIXNET_DEMO_IMAGE", "real_left.jpg")))]}
    llm_cfg = {
        "base_url": "http://127.0.0.1:36293",
        "model_id": "Qwen3.8-27B-UD-Q4_K_M",
        "max_tokens": 4096,   # 27B reasoning model: 1024 不夠放 14 候選 JSON（run1 證據）
        "temperature": 0.0,
        "timeout": 600,
        "out_dir": str(OUT),
    }
    t0 = time.time()
    result = run_react_task(task, assets, llm_cfg)
    out = {
        "task_id": result.task_id,
        "termination": result.termination,
        "rounds": result.rounds,
        "llm_calls": result.llm_calls,
        "elapsed_s": round(time.time() - t0, 1),
        "summary_path": str(result.summary_path),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if result.termination == "finished" else 1


if __name__ == "__main__":
    sys.exit(main())
