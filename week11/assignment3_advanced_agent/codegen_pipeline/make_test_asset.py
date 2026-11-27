"""產生 moiré 測試影像（真實照片 + 文件化的合成週期性疊加）。

- 基礎：workspace/input/real_left.jpg 中央裁切（真實照片，非合成背景）。
- 疊加：兩組已知空間頻率的週期性正弦格線（amplitude/phase 全部記錄於 manifest）。
- 輸出：
    test_input_clean.png   — 基礎照片（無疊加；用於「保留結構」的客觀基準）
    test_input_moire.png   — 基礎 + 週期性疊加（Agent 收到的輸入）
    asset_manifest.json    — 頻率/振幅/裁切參數（verifier 用它定位 FFT 峰）

合成部分為明確文件化的測試資料（spec 允許「自行設計測試圖片與客觀評估指標」）。
"""
from __future__ import annotations

import json
import pathlib

import numpy as np
from PIL import Image

A3 = pathlib.Path(__file__).resolve().parents[1]
SRC = A3 / "workspace" / "input" / "real_left.jpg"
CROP_W, CROP_H = 960, 540

# 週期性疊加參數（cycles/px；已知真值，供 verifier 量測）
PATTERNS = [
    {"name": "vertical_grid", "u": 0.0, "v": 1.0 / 7.0, "amplitude": 20.0, "phase": 0.0},
    {"name": "diagonal_grid", "u": 0.06, "v": 0.06, "amplitude": 14.0, "phase": 0.785},
]


def build(out_dir: pathlib.Path) -> dict:
    img = Image.open(SRC).convert("L")
    w, h = img.size
    left, top = (w - CROP_W) // 2, (h - CROP_H) // 2
    base = np.asarray(img.crop((left, top, left + CROP_W, top + CROP_H)), dtype=np.float32)

    yy, xx = np.mgrid[0:CROP_H, 0:CROP_W]
    moire = np.zeros_like(base)
    for p in PATTERNS:
        moire += p["amplitude"] * np.sin(
            2 * np.pi * (p["u"] * xx + p["v"] * yy) + p["phase"]
        )
    contaminated = np.clip(base + moire, 0, 255).astype(np.uint8)

    out_dir.mkdir(parents=True, exist_ok=True)
    Image.fromarray(base.astype(np.uint8), mode="L").save(out_dir / "test_input_clean.png")
    Image.fromarray(contaminated, mode="L").save(out_dir / "test_input_moire.png")
    manifest = {
        "source": str(SRC),
        "crop": {"left": left, "top": top, "width": CROP_W, "height": CROP_H},
        "patterns": PATTERNS,
        "synthetic_overlay": True,
        "note": "真實照片 + 文件化合成週期性疊加（spec 允許自行設計測試圖片）",
    }
    (out_dir / "asset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


if __name__ == "__main__":
    import sys

    build(pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else A3 / "workspace" / "output" / "codegen_demo")
