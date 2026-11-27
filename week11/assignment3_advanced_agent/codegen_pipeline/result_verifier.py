"""結果驗證器（客觀指標；不依賴 LLM 自述）。

指標（全部由檔案數值計算）：
  1. 輸出檔案存在、可解碼、尺寸與輸入一致
  2. 摩爾紋移除：manifest 中每組已知頻率 (u,v) 的 FFT 峰鄰域能量
     削減率 = 1 - E_output_band / E_original_band
  3. 結構保留：PSNR(output, clean) vs PSNR(original, clean)
     （純模糊/降亮度會拉低對 clean 的 PSNR → 會被偵測）
  4. 全域相似度：MAD(output, clean) vs MAD(original, clean)

verdict：每組頻率帶削減 >= 60% 且 PSNR(output,clean) >= PSNR(original,clean)。
"""
from __future__ import annotations

import json
import math
import pathlib

import numpy as np
from PIL import Image

BAND_RADIUS = 3          # freq-space disk radius (px)
MIN_BAND_REDUCTION = 0.60


def _fft_band_energy(img: np.ndarray, u: float, v: float, W: int, H: int, r: int) -> float:
    """Band energy around frequency (u,v) cycles/px in rfft2 space.

    真實訊號的 FFT 具共軛對稱：-f 峰能量 == +f 峰能量，量測 +f 鄰域即可
    （reduction ratio 中分子分母同除，不影響比值的正確性）。
    """
    F = np.fft.rfft2(img)
    mag2 = np.abs(F) ** 2
    gu = np.arange(mag2.shape[1]) / W   # 0 .. 0.5 cycles/px
    gv = np.arange(mag2.shape[0]) / H
    grid_u, grid_v = np.meshgrid(gu, gv)
    rad = r / max(W, H)
    mask = (grid_u - u) ** 2 + (grid_v - v) ** 2 <= rad ** 2
    return float(mag2[mask].sum())


def psnr(a: np.ndarray, b: np.ndarray) -> float:
    mse = float(np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2))
    if mse <= 1e-12:
        return 99.0
    return float(10 * math.log10((255.0 ** 2) / mse))


def verify(out_dir: pathlib.Path, output_path: pathlib.Path | None) -> dict:
    manifest = json.loads((out_dir / "asset_manifest.json").read_text())
    orig = np.asarray(Image.open(out_dir / "test_input_moire.png").convert("L"), dtype=np.float32)
    clean = np.asarray(Image.open(out_dir / "test_input_clean.png").convert("L"), dtype=np.float32)
    H, W = orig.shape

    report = {
        "input_size": [W, H],
        "output_file": str(output_path) if output_path else None,
        "bands": [],
        "psnr_orig_vs_clean": psnr(orig, clean),
        "mad_orig_vs_clean": float(np.mean(np.abs(orig - clean))),
        "verdict": {"pass": False, "reason": ""},
    }

    if output_path is None or not output_path.exists():
        report["verdict"]["reason"] = "no output image produced"
        return report

    out_img = Image.open(output_path).convert("L")
    if out_img.size != (W, H):
        report["verdict"]["reason"] = f"output size {out_img.size} != input {(W, H)}"
        return report
    out_arr = np.asarray(out_img, dtype=np.float32)

    report["psnr_out_vs_clean"] = psnr(out_arr, clean)
    report["mad_out_vs_clean"] = float(np.mean(np.abs(out_arr - clean)))

    for p in manifest["patterns"]:
        e_orig = _fft_band_energy(orig, p["u"], p["v"], W, H, BAND_RADIUS)
        e_out = _fft_band_energy(out_arr, p["u"], p["v"], W, H, BAND_RADIUS)
        red = 1.0 - (e_out / e_orig) if e_orig > 0 else 0.0
        report["bands"].append({
            "name": p["name"],
            "u": p["u"], "v": p["v"],
            "band_energy_orig": e_orig,
            "band_energy_out": e_out,
            "reduction": round(red, 4),
        })

    band_ok = all(b["reduction"] >= MIN_BAND_REDUCTION for b in report["bands"])
    preserve_ok = report["psnr_out_vs_clean"] >= report["psnr_orig_vs_clean"]
    report["verdict"]["pass"] = bool(band_ok and preserve_ok)
    if not report["verdict"]["pass"]:
        parts = []
        if not band_ok:
            parts.append(f"moiré band reduction < {MIN_BAND_REDUCTION} for some band")
        if not preserve_ok:
            parts.append("structure not preserved (PSNR vs clean below original)")
        report["verdict"]["reason"] = "; ".join(parts)
    else:
        report["verdict"]["reason"] = (
            f"all bands reduced >= {MIN_BAND_REDUCTION} and structure preserved "
            f"(PSNR out {report['psnr_out_vs_clean']:.2f} >= orig {report['psnr_orig_vs_clean']:.2f})"
        )
    return report
