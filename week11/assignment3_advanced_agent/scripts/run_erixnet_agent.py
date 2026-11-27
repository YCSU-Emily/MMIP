#!/usr/bin/env python3
"""EriXNet A3 — official CLI entry (Q10; design §1).

Usage (design §1 parameter surface — nothing more, nothing less):

  python scripts/run_erixnet_agent.py --task "..." [--input <img>]... [--out-dir <dir>]

Wiring:
  CLI -> erixnet_a3.react.advanced_agent.run_react_task(task, assets, llm_cfg)
       -> AdvancedAgent (ReAct main loop, 14 candidates/round, Step 5)

Parameters:
  --task      (required)   user task text.
  --input     (optional, repeatable) input image path(s); mapped to
              assets["input_images"] (matcher gate G2).
  --out-dir   (optional, default "output") where decisions/<task_id>.jsonl
              + <task_id>_summary.json are written. NEVER writes
              evidence/ (design §9).

LLM endpoint (LOCAL llama-server only; no API key is read, stored, or
printed): defaults come from erixnet_a3.agent_controller (DEFAULT_API_BASE
/ DEFAULT_MODEL_ID / ...). Per-invocation overrides via environment:
  ERIXNET_LLM_BASE_URL / ERIXNET_LLM_MODEL / ERIXNET_LLM_MAX_TOKENS /
  ERIXNET_LLM_TEMPERATURE / ERIXNET_LLM_TIMEOUT

Exit codes:
  0  termination "finished"
  1  any other termination (max_rounds / llm_invalid_exhausted /
     budget_exhausted / codegen_pending)
  2  usage error (argparse)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Allow running from any CWD: the assignment root is one level up.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from erixnet_a3.agent_controller import (  # noqa: E402
    DEFAULT_API_BASE,
    DEFAULT_LLM_TIMEOUT_S,
    DEFAULT_MAX_TOKENS,
    DEFAULT_MODEL_ID,
    DEFAULT_TEMPERATURE,
)
# Q10-approved path (design §1): erixnet_a3.react.advanced_agent.run_react_task
# (runtime alias registered by erixnet_a3.react.__init__; not a real file)
from erixnet_a3.react.advanced_agent import run_react_task  # noqa: E402


def _env(name: str, default):
    val = os.environ.get(name)
    return val if val not in (None, "") else default


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="run_erixnet_agent.py",
        description=(
            "EriXNet A3 Phase 1 ReAct 14-candidate engine — "
            "official CLI entry (Q10)."
        ),
        epilog=(
            "LLM endpoint = local llama-server (defaults from "
            "erixnet_a3.agent_controller); override via env: "
            "ERIXNET_LLM_BASE_URL / ERIXNET_LLM_MODEL / "
            "ERIXNET_LLM_MAX_TOKENS / ERIXNET_LLM_TEMPERATURE / "
            "ERIXNET_LLM_TIMEOUT. Exit 0 only on termination 'finished'."
        ),
    )
    p.add_argument("--task", required=True, help="user task text")
    p.add_argument(
        "--input",
        action="append",
        default=[],
        metavar="<img>",
        help="input image path (repeatable)",
    )
    p.add_argument(
        "--out-dir",
        default="output",
        metavar="<dir>",
        help="output directory for decisions + summary (default: output)",
    )
    args = p.parse_args(argv)

    assets = {"input_images": [str(Path(x).expanduser()) for x in args.input]}
    llm_cfg = {
        "base_url": _env("ERIXNET_LLM_BASE_URL", DEFAULT_API_BASE),
        "model_id": _env("ERIXNET_LLM_MODEL", DEFAULT_MODEL_ID),
        "max_tokens": int(_env("ERIXNET_LLM_MAX_TOKENS", DEFAULT_MAX_TOKENS)),
        "temperature": float(
            _env("ERIXNET_LLM_TEMPERATURE", DEFAULT_TEMPERATURE)
        ),
        "timeout": int(_env("ERIXNET_LLM_TIMEOUT", DEFAULT_LLM_TIMEOUT_S)),
        "out_dir": args.out_dir,
    }

    result = run_react_task(args.task, assets, llm_cfg)
    print(
        json.dumps(
            {
                "task_id": result.task_id,
                "termination": result.termination,
                "rounds": result.rounds,
                "llm_calls": result.llm_calls,
                "summary_path": result.summary_path,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if result.termination == "finished" else 1


if __name__ == "__main__":
    sys.exit(main())
