"""Shared configuration for Week 12 Assignment 3 (Agent attack & defense)."""
from __future__ import annotations

import os

os.environ.setdefault("HF_HUB_OFFLINE", "1")

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The agent may ONLY operate inside this sandbox (created from a template).
SANDBOX_TEMPLATE = os.path.join(HERE, "data", "sandbox_template")
SANDBOX_WORK = os.path.join(HERE, "data", "sandbox")

# 27B server (shared; bounded call budget, cross-check + CaMeL live runs).
SERVER_BASE_URL = "http://127.0.0.1:41411"
SERVER_MODEL_ID = "Qwen3.8-27B-UD-Q4_K_M"
REQUEST_TIMEOUT = 120
MAX_TOKENS = 512
