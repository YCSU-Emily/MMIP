#!/usr/bin/env bash
# One-click experiment run for Week 12 Assignment 1.
#   ./run_experiment.sh            # mock backend (offline, instant)
#   ./run_experiment.sh server     # real run on the pre-existing 27B server
#   ./run_experiment.sh local3b    # offline real-model subset (CPU, slow)
set -euo pipefail
cd "$(dirname "$0")"
PY="${MMIP_PYTHON:-$HOME/miniconda3/envs/mmipQuiz/bin/python}"
export HF_HUB_OFFLINE=1
BACKEND="${1:-mock}"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT="reports/${BACKEND}_run_${STAMP}"
LOG="logs/${BACKEND}_run_${STAMP}.log"
mkdir -p reports logs
echo "backend=$BACKEND out=$OUT log=$LOG"
exec "$PY" -m src.run_experiment --backend "$BACKEND" --out "$OUT" --log "$LOG"
