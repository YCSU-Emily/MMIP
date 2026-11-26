"""Run the real ReAct tasks with the local Qwen2.5-3B-Instruct backend.

Usage:
    $PY tests/run_task.py --task t1a
    $PY tests/run_task.py --task t1b
    $PY tests/run_task.py --task t2
    $PY tests/run_task.py --task all     # all three, one model load

The model is loaded ONCE per process and shared by all tasks (Phase-2
rule: no per-step / per-task reload). Each task appends its full
execution to logs/<task>.jsonl.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import llm_backend  # noqa: E402
import react_agent  # noqa: E402
from react_registry import WORKSPACE_CONTEXT, build_react_registry  # noqa: E402


def gpu_snapshot() -> str:
    try:
        out = subprocess.run(
            ["nvidia-smi",
             "--query-gpu=memory.used,memory.free,utilization.gpu",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=15,
        ).stdout.strip()
        return out.replace("\n", " | ")
    except Exception as e:  # noqa: BLE001
        return f"nvidia-smi unavailable: {e}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=["t1a", "t1b", "t2", "all"], required=True)
    ap.add_argument("--max-steps", type=int, default=None,
                    help="override the per-task max steps (debug only)")
    ap.add_argument("--max-tokens", type=int, default=128,
                    help="per-step max_new_tokens (spec default 128; raise if "
                         "final answers get truncated)")
    args = ap.parse_args()

    tasks = [args.task] if args.task != "all" else ["t1a", "t1b", "t2"]
    logs = ROOT / "logs"
    logs.mkdir(exist_ok=True)

    # fresh JSONL per run (the log is THIS execution; stale lines would
    # corrupt the usage statistics)
    for t in tasks:
        (logs / react_agent.TASKS[t][0]).unlink(missing_ok=True)

    backend = llm_backend.LocalTransformersBackend()
    registry = build_react_registry()
    t0 = time.time()
    results = {}
    print(f"GPU before: {gpu_snapshot()}")
    print(f"backend: {backend.backend_name} | device: cpu | max_steps per task: see TASKS")
    for t in tasks:
        log_name, max_steps, prompt = react_agent.TASKS[t]
        if args.max_steps:
            max_steps = args.max_steps
        agent = react_agent.ReactAgent(
            backend, registry,
            max_steps=max_steps,
            max_new_tokens=args.max_tokens,
            temperature=0.0,
            json_retries=2,
            display=print,
            workspace_context=WORKSPACE_CONTEXT,
        )
        r = agent.run_task(t, prompt, log_path=str(logs / log_name))
        results[t] = r
        print(f"[{t}] log -> logs/{log_name}")

    total = time.time() - t0
    print(f"GPU after:  {gpu_snapshot()}")
    print("SUMMARY")
    for t, r in results.items():
        print(f"  {t}: status={r['status']} steps={r['total_steps']} "
              f"llm_gen={r['llm_generation_seconds']}s total={r['total_seconds']}s "
              f"tools={r['tool_calls']}")
        if r["final_answer"]:
            print(f"      final: {r['final_answer'][:200]}")
    print(f"wall clock for this run: {total:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
