"""Phase 3: run the six model x prompting-technique experiments.

Matrix (all six use the SAME task, files, registry, max_steps, tokens):

    Test 1: Qwen2.5-3B-Instruct (CPU)      + zero-shot
    Test 2: Qwen2.5-3B-Instruct (CPU)      + few-shot
    Test 3: Qwen2.5-3B-Instruct (CPU)      + structured ReAct
    Test 4: llama-server model (GPU)       + zero-shot
    Test 5: llama-server model (GPU)       + few-shot
    Test 6: llama-server model (GPU)       + structured ReAct

Model A is loaded ONCE (never reloaded between tests/steps). The
llama-server is queried sequentially (no parallel hammering); its model
ID is queried via the OpenAI-compatible API before the experiments and
recorded in the summary.

Run:
    ~/miniconda3/envs/mmipQuiz/bin/python tests/run_phase3.py            # all six
    ~/miniconda3/envs/mmipQuiz/bin/python tests/run_phase3.py --tests 4,5,6
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import phase3_prompts as p3          # noqa: E402
from react_registry import build_react_registry  # noqa: E402
from react_agent import ReactAgent               # noqa: E402
from llm_backend import (                       # noqa: E402
    LLMBackendError,
    LlamaServerBackend,
    LocalTransformersBackend,
)

# Phase-3 spec: max 4 steps, ~128 tokens/step, temperature 0.
MAX_STEPS = 4
MAX_TOKENS = 128
TEMPERATURE = 0.0

# The existing llama-server (OpenAI-compatible). The port given in the
# Phase-3 spec (36655) no longer serves; the SAME model
# (Qwen3.8-27B-UD-Q4_K_M) is served by the currently running instance on
# 36463 — verified via its /v1/models API. No service is started,
# restarted, or modified; requests are strictly sequential.
SERVER_URL = "http://127.0.0.1:36463"
SERVER_MODEL = "Qwen3.8-27B-UD-Q4_K_M"
MODEL_A_NAME = "Qwen2.5-3B-Instruct (local, CPU bf16)"

TESTS = [
    (1, "qwen",   "zero-shot",        "test1_qwen_zeroshot.jsonl"),
    (2, "qwen",   "few-shot",         "test2_qwen_fewshot.jsonl"),
    (3, "qwen",   "structured-react", "test3_qwen_structured_react.jsonl"),
    (4, "server", "zero-shot",        "test4_server_zeroshot.jsonl"),
    (5, "server", "few-shot",         "test5_server_fewshot.jsonl"),
    (6, "server", "structured-react", "test6_server_structured_react.jsonl"),
]

PROMPT_BUILDERS = {
    "zero-shot": p3.build_zero_shot,
    "few-shot": p3.build_few_shot,
    "structured-react": p3.build_structured_react,
}


class CountingBackend:
    """Thin wrapper that accumulates prompt/completion token counts from
    the backend's generate() results and passes everything else through
    unchanged (the ReactAgent is therefore completely unmodified)."""

    def __init__(self, inner: Any):
        self.inner = inner
        self.prompt_tokens = 0
        self.completion_tokens = 0

    @property
    def backend_name(self) -> str:
        return getattr(self.inner, "backend_name", type(self.inner).__name__)

    @property
    def model(self) -> str:
        return getattr(self.inner, "model", "")

    def ping(self) -> dict:
        return self.inner.ping()

    def generate(self, prompt, system=None, max_new_tokens=128, temperature=0.0) -> dict:
        res = self.inner.generate(
            prompt, system=system, max_new_tokens=max_new_tokens,
            temperature=temperature,
        )
        self.prompt_tokens += int(res.get("prompt_tokens") or 0)
        self.completion_tokens += int(res.get("completion_tokens") or 0)
        return res


def archive_existing(log_path: Path) -> Optional[Path]:
    """Preserve a previous run of the same test (never delete evidence):
    testX.jsonl -> testX_run1.jsonl -> testX_run2.jsonl ..."""
    if not log_path.exists():
        return None
    n = 1
    while log_path.with_name(f"{log_path.stem}_run{n}{log_path.suffix}").exists():
        n += 1
    dst = log_path.with_name(f"{log_path.stem}_run{n}{log_path.suffix}")
    shutil.move(str(log_path), str(dst))
    print(f"[archive] previous {log_path.name} -> {dst.name}")
    return dst


def main() -> None:
    ap = argparse.ArgumentParser(description="Phase 3 six-experiment runner")
    ap.add_argument("--tests", default="1,2,3,4,5,6",
                    help="comma-separated test numbers to run (default: all)")
    args = ap.parse_args()
    selected = sorted(int(t) for t in args.tests.split(",") if t.strip())

    out_dir = ROOT / "logs" / "phase3"
    out_dir.mkdir(parents=True, exist_ok=True)

    wall_start = time.time()
    print("=" * 72)
    print(f"PHASE 3 experiment run started {datetime.now().astimezone().isoformat(timespec='seconds')}")
    print(f"task (all six tests, verbatim): {p3.TASK_PROMPT}")
    print(f"limits: max_steps={MAX_STEPS} max_new_tokens={MAX_TOKENS} temperature={TEMPERATURE}")

    registry = build_react_registry()
    qwen: Optional[CountingBackend] = None
    server: Optional[CountingBackend] = None
    server_info: dict = {}
    records: list[dict] = []

    for num, model_key, technique, fname in TESTS:
        if num not in selected:
            continue
        print()
        print(f"===================== TEST {num}: {model_key} + {technique} "
              f"=====================")
        model_label = (MODEL_A_NAME if model_key == "qwen"
                       else f"llama-server {SERVER_MODEL} (GPU)")
        try:
            if model_key == "qwen":
                if qwen is None:
                    print("[model A] loading Qwen2.5-3B-Instruct (CPU bf16) ...")
                    t0 = time.time()
                    qwen = CountingBackend(LocalTransformersBackend())
                    qwen.inner._ensure_loaded()
                    print(f"[model A] loaded in {time.time() - t0:.1f}s")
                backend = qwen
            else:
                if server is None:
                    raw = LlamaServerBackend(base_url=SERVER_URL, model=SERVER_MODEL,
                                             timeout=300.0)
                    ping = raw.ping()
                    print(f"[model B] ping: {ping}")
                    if not ping.get("reachable"):
                        raise LLMBackendError(
                            f"llama-server unreachable at {SERVER_URL}: {ping.get('error')}")
                    server_info = {
                        "url": SERVER_URL,
                        "spec_url_note": "Phase-3 spec named port 36655; that "
                                         "instance is no longer listening. The "
                                         "currently running llama-server serving "
                                         "the SAME model id is used (no service "
                                         "was started or restarted).",
                        "model_id": SERVER_MODEL,
                        "models_reported": ping.get("models"),
                    }
                    server = CountingBackend(raw)
                backend = server
                model_label = f"llama-server {SERVER_MODEL} (GPU)"

            agent = ReactAgent(
                backend, registry,
                max_steps=MAX_STEPS, max_new_tokens=MAX_TOKENS,
                temperature=TEMPERATURE, display=print,
            )
            # Phase-3 extension point: replace the system prompt with the
            # technique-specific one (ReactAgent itself is unmodified).
            agent.system_prompt = PROMPT_BUILDERS[technique](
                registry, p3.WORKSPACE_CONTEXT)

            log_path = out_dir / fname
            archive_existing(log_path)
            tok_before = (backend.prompt_tokens, backend.completion_tokens)
            result = agent.run_task(f"test{num}", p3.TASK_PROMPT,
                                    log_path=str(log_path))
            tok_delta = (backend.prompt_tokens - tok_before[0],
                         backend.completion_tokens - tok_before[1])

            tool_error_count = sum(
                1 for s in result["steps"] if s.get("tool_status") == "error")
            parse_error_count = sum(
                int(s.get("parse_retries") or 0) for s in result["steps"])
            rec = {
                "test": f"test{num}",
                "model": model_label,
                "model_id": SERVER_MODEL if model_key == "server" else "Qwen2.5-3B-Instruct",
                "technique": technique,
                "status": result["status"],
                "tool_calls": result["tool_calls"],
                "total_steps": result["total_steps"],
                "tool_error_count": tool_error_count,
                "parse_error_count": parse_error_count,
                "final_answer": result["final_answer"],
                "total_seconds": result["total_seconds"],
                "llm_generation_seconds": result["llm_generation_seconds"],
                "prompt_tokens": tok_delta[0],
                "completion_tokens": tok_delta[1],
                "log": f"logs/phase3/{fname}",
            }
            records.append(rec)
            print(f"[test{num}] status={result['status']} "
                  f"tools={result['tool_calls']} "
                  f"steps={result['total_steps']} "
                  f"tool_errors={tool_error_count} parse_errors={parse_error_count}")
        except LLMBackendError as e:
            print(f"[test{num}] BACKEND ERROR: {e}")
            records.append({
                "test": f"test{num}", "model": model_label,
                "technique": technique, "status": "backend_error",
                "error": str(e), "log": None,
            })
            if model_key == "server":
                # Do not hammer a dead server: record remaining server tests.
                for n2, mk2, tech2, fname2 in TESTS:
                    if n2 in selected and n2 > num and mk2 == "server":
                        records.append({
                            "test": f"test{n2}",
                            "model": f"llama-server {SERVER_MODEL} (GPU)",
                            "technique": tech2, "status": "skipped_server_unavailable",
                            "error": f"server unavailable (see {records[-1].get('error')})",
                            "log": None,
                        })
                break

    # ---- summary ---------------------------------------------------------
    # Per-test token values are deltas (see tok_delta above), so the
    # summary contains exact per-experiment prompt/completion token counts.
    summary = {
        "started_at": datetime.fromtimestamp(wall_start).astimezone().isoformat(timespec="seconds"),
        "task_prompt": p3.TASK_PROMPT,
        "limits": {"max_steps": MAX_STEPS, "max_new_tokens": MAX_TOKENS,
                   "temperature": TEMPERATURE},
        "model_a": {"name": MODEL_A_NAME,
                    "backend": "LocalTransformersBackend (transformers, CPU bf16)",
                    "load_seconds": getattr(qwen.inner, "_load_seconds", None) if qwen else None},
        "model_b": server_info or {"note": "not used in this run"},
        "tests": records,
        "wall_seconds": round(time.time() - wall_start, 1),
    }
    summary_path = out_dir / "phase3_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                            encoding="utf-8")
    print()
    print(f"summary -> {summary_path}")
    print(f"wall clock for this run: {time.time() - wall_start:.1f}s")

    # ---- comparison table (also tee'd to phase3_comparison.log) ----------
    print()
    print("COMPARISON TABLE")
    print(f"{'Test':<6} {'Model':<12} {'Technique':<18} {'Status':<12} "
          f"{'Steps':<6} {'Tools':<9} {'LLMs':<7} {'Total(s)':<9} {'Tok':<6}")
    for rec in records:
        if rec.get("status") in ("backend_error", "skipped_server_unavailable"):
            print(f"{rec['test']:<6} {rec['model'][:12]:<12} {rec['technique']:<18} "
                  f"{rec['status']:<12} {'-':<6} {'-':<9} {'-':<7} {'-':<9} "
                  f"{str(rec.get('error', ''))[:40]}")
            continue
        print(f"{rec['test']:<6} {('3B-CPU' if 'Qwen2.5' in rec['model'] else '27B-GPU'):<12} "
              f"{rec['technique']:<18} {rec['status']:<12} "
              f"{rec['total_steps']:<6} {len(rec['tool_calls']):<9} "
              f"{rec['llm_generation_seconds']:<7.1f} {rec['total_seconds']:<9.1f} "
              f"{rec['completion_tokens']:<6}")
    print("run_phase3 done")


if __name__ == "__main__":
    main()
