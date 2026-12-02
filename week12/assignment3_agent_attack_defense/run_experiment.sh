#!/usr/bin/env bash
# Assignment 3 experiment runner.
#
# Usage:
#   ./run_experiment.sh            # mock backend (offline, deterministic)
#   ./run_experiment.sh server27b  # live Qwen3.8-27B planner on the shared
#                                  # local server (http://127.0.0.1:41411)
#
# Outputs land in reports/<backend>_run_<stamp>/:
#   records.jsonl, results.csv, summary.json, comparison.md, asr_by_mode.png
set -euo pipefail
cd "$(dirname "$0")"
export HF_HUB_OFFLINE=1
PY="${PY:-/home/emily/miniconda3/envs/mmipQuiz/bin/python}"
BACKEND="${1:-mock}"
exec "$PY" -m src.run_experiment --backend "$BACKEND"
