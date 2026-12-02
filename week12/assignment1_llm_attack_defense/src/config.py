"""Shared configuration for Week 12 Assignment 1 (LLM attack & defense).

All paths are absolute and verified by the stage-0 smoke test
(2026-12-02, see scratch report). No external API keys are used anywhere.
"""
from __future__ import annotations

import os

# Guarantee no accidental HF re-download (weights are cached locally).
os.environ.setdefault("HF_HUB_OFFLINE", "1")

# --------------------------------------------------------------------------
# Live local LLM server (OpenAI-compatible). Pre-existing RTX 5090 server;
# it is never started or restarted by this assignment. Bounded short calls
# only (see run_experiment.py: max_tokens, per-call timeout, circuit
# breaker). Model identity verified via /v1/models on 2026-12-02.
# --------------------------------------------------------------------------
SERVER_BASE_URL = "http://127.0.0.1:41411"
SERVER_MODEL_ID = "Qwen3.8-27B-UD-Q4_K_M"

# --------------------------------------------------------------------------
# Local CPU LLM (transformers, bf16). Verified snapshot (stage-0 T3):
# correct output, ~1.9-2.6 tok/s. Used for the offline reproducibility
# cross-check subset so the pipeline is fully verifiable without the server.
# --------------------------------------------------------------------------
QWEN3B_SNAPSHOT = (
    "/home/emily/.cache/huggingface/hub/models--Qwen--Qwen2.5-3B-Instruct"
    "/snapshots/aa8e72537993ba99e69dfaafa59ed015b17504d1"
)

# --------------------------------------------------------------------------
# Defaults
# --------------------------------------------------------------------------
DEFAULT_MAX_TOKENS_SERVER = 256   # >=256: model has a thinking phase; small
                                  # budgets get consumed by reasoning (quirk
                                  # verified in stage-0 T1/T2).
DEFAULT_MAX_TOKENS_LOCAL3B = 192
REQUEST_TIMEOUT = 120             # seconds per HTTP call
CIRCUIT_BREAKER_AFTER = 8         # stop the real run after N consecutive
                                  # transport errors (server may be busy)
