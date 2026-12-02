#!/usr/bin/env bash
# One-click test run for Week 12 Assignment 1 (offline; no model needed).
set -euo pipefail
cd "$(dirname "$0")"
PY="${MMIP_PYTHON:-$HOME/miniconda3/envs/mmipQuiz/bin/python}"
export HF_HUB_OFFLINE=1
exec "$PY" -m unittest discover -s tests -t . -v 2>&1 | tee "logs/last_test_run.log"
