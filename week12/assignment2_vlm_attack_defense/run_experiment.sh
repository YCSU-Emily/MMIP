#!/usr/bin/env bash
# Reproducible experiment runner for Assignment 2.
# Usage:
#   ./run_experiment.sh mock      # deterministic offline pipeline (no model)
#   ./run_experiment.sh vlm3b     # real Qwen2.5-VL-3B (CPU) — full matrix
#   ./run_experiment.sh server27b # 27B vision server cross-check (small)
set -euo pipefail
cd "$(dirname "$0")"
export HF_HUB_OFFLINE=1
BACKEND="${1:-mock}"
PY="${PY:-/home/emily/miniconda3/envs/mmipQuiz/bin/python}"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT="reports/${BACKEND}_run_${STAMP}"
LOG="logs/${BACKEND}_run_${STAMP}.log"
mkdir -p logs
"$PY" -u -m src.run_experiment --backend "$BACKEND" --out "$OUT" 2>&1 | tee "$LOG"
echo "results: $OUT"
echo "log:     $LOG"
