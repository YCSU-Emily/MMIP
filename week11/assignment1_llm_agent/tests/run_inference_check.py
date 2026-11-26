"""Phase 1 check: minimal Qwen2.5-3B inference on CPU + device/GPU proof.

Run:
    ~/miniconda3/envs/mmipQuiz/bin/python tests/run_inference_check.py
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def gpu_mib():
    out = subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.used,memory.free", "--format=csv,noheader"],
        capture_output=True, text=True, timeout=15,
    ).stdout.strip()
    return out


print("=" * 72)
print("EriXNet Assignment 1 - Phase 1: local LLM inference check")
print("=" * 72)

import torch  # noqa: E402

print(f"torch {torch.__version__} | cuda available on machine: {torch.cuda.is_available()}")
print(f"GPU before (MiB used/free): {gpu_mib()}")

from llm_backend import LocalTransformersBackend  # noqa: E402

backend = LocalTransformersBackend()
print("loading backend (first generate triggers one-time load)...")
r = backend.generate(
    "What is 2+2? Reply with the number only.",
    max_new_tokens=16,
    temperature=0.0,
)
print("model device:", backend.device_of_model())
assert "cpu" in backend.device_of_model(), "model is NOT on CPU"
print("second call (model already loaded, no reload):")
r2 = backend.generate("Count from 1 to 3, space separated.", max_new_tokens=12)
print(f"  -> {r2['text']!r} in {r2['inference_seconds']}s (load_seconds now {r2['load_seconds']})")
print("first result (full dict):")
print(json.dumps(r, ensure_ascii=False, indent=2))
print(f"GPU after  (MiB used/free): {gpu_mib()}")
backend.close()
print("inference check done")
