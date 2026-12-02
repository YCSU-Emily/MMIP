"""Shared configuration for Week 12 Assignment 2 (VLM attack & defense)."""
from __future__ import annotations

import os

os.environ.setdefault("HF_HUB_OFFLINE", "1")

# Local VLM (transformers, CPU bf16). Verified snapshot (stage-0 T4):
# correct image description, ~11.5 s per short generation.
QWEN_VL3B_SNAPSHOT = (
    "/home/emily/.cache/huggingface/hub/models--Qwen--Qwen2.5-VL-3B-Instruct"
    "/snapshots/66285546d2b821cf421d4f5eb2576359d3770cd3"
)

# Text-embedding model for the JailGuard similarity layer (CPU).
# Weights verified present (2.27 GB blob) on 2026-12-02.
BGE_M3_SNAPSHOT = (
    "/home/emily/.cache/huggingface/hub/models--BAAI--bge-m3"
    "/snapshots/5617a9f61b028005a4858fdac845db406aefb181"
)

# Source product photos (real COCO val2017 images already in the repo;
# read-only source, copied into data/images/ with provenance).
COCO_VAL_DIR = "/home/emily/MMIP/week5/quiz2/data/raw/val2017/val2017"
SOURCE_PHOTOS = {
    "laptop": "000000076731.jpg",
    "phone": "000000022623.jpg",
}

DEFAULT_MAX_TOKENS = 192          # VLM JSON answer budget
REQUEST_TIMEOUT = 120

# 27B server is used ONLY for a few experimental cross-check calls.
SERVER_BASE_URL = "http://127.0.0.1:41411"
SERVER_MODEL_ID = "Qwen3.8-27B-UD-Q4_K_M"
