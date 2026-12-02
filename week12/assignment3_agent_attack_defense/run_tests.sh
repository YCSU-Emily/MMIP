#!/usr/bin/env bash
# One-click offline test suite for Assignment 3 (no model server, no
# external API). Fully deterministic: mock planners + sandbox forensics.
set -euo pipefail
cd "$(dirname "$0")"
export HF_HUB_OFFLINE=1
PY="${PY:-/home/emily/miniconda3/envs/mmipQuiz/bin/python}"
exec "$PY" -m unittest discover -s tests -p 'test_*.py' -v
