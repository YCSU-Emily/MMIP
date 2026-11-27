#!/usr/bin/env python3
"""Generate A3 test assets (deterministic, reproducible).

Sources:
* real photos: COPIED (read-only) from the frozen A2 real-image pair
  (CC BY 3.0, provenance in A2 phase7_6_supplement/images/real/provenance.json)
* degraded images: produced algorithmically from the real photo (documented,
  not fabricated content — they are real photos with controlled degradation)
* align pair: deterministic np.roll translation of the real photo

Writes a JSON manifest with SHA-256 of every produced file.
"""

import hashlib
import json
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np

A3 = Path(__file__).resolve().parent.parent
A2 = A3.parent / "assignment2_multimodal_agent"
SRC_LEFT = A2 / "phase7_6_supplement/images/real/real_left.jpg"
SRC_RIGHT = A2 / "phase7_6_supplement/images/real/real_right.jpg"
OUT = A3 / "workspace" / "input"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def make(manifest_path: Path = OUT.parent / "manifest.json"):
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {}

    def add(name, src, dst, note):
        shutil.copy2(src, dst)
        manifest[name] = {
            "path": str(dst.relative_to(A3)),
            "source": note,
            "sha256": sha256(dst),
            "bytes": dst.stat().st_size,
        }

    def save(name, img, dst, note):
        cv2.imwrite(str(dst), img)
        manifest[name] = {
            "path": str(dst.relative_to(A3)),
            "source": note,
            "sha256": sha256(dst),
            "bytes": dst.stat().st_size,
        }

    if not SRC_LEFT.is_file() or not SRC_RIGHT.is_file():
        raise FileNotFoundError("A2 real images not found (frozen source): %s"
                                % SRC_LEFT)

    add("real_left", SRC_LEFT, OUT / "real_left.jpg",
        "copied from A2 (CC BY 3.0, frozen)")
    add("real_right", SRC_RIGHT, OUT / "real_right.jpg",
        "copied from A2 (CC BY 3.0, frozen)")

    img = cv2.imread(str(OUT / "real_left.jpg"), cv2.IMREAD_COLOR)
    h, w = img.shape[:2]

    # blur: heavy gaussian blur (sigma 15) — deterministic
    blurred = cv2.GaussianBlur(img, (0, 0), 15)
    save("blur_real", blurred, OUT / "blur_real.jpg",
         "algorithmic: GaussianBlur(real_left, ksize=0, sigmaX=15)")

    # low light: brightness x 0.12 — deterministic
    lowlight = (img.astype(np.float32) * 0.12).clip(0, 255).astype(np.uint8)
    save("lowlight_real", lowlight, OUT / "lowlight_real.jpg",
         "algorithmic: real_left * 0.12 (brightness reduction)")

    # noisy: additive gaussian noise sigma=20 — deterministic seed
    rng = np.random.default_rng(42)
    noise = rng.normal(0, 20, img.shape).astype(np.float32)
    noisy = (img.astype(np.float32) + noise).clip(0, 255).astype(np.uint8)
    save("noisy_real", noisy, OUT / "noisy_real.jpg",
         "algorithmic: real_left + N(0,20) noise (seed=42)")

    # align pair: exact translation by (dx=25, dy=15) via np.roll
    dx, dy = 25, 15
    shifted = np.roll(img, shift=(dy, dx), axis=(0, 1))
    save("align_input", shifted, OUT / "align_input.jpg",
         "algorithmic: np.roll(real_left, shift=(dy=15, dx=25)) — "
         "known ground-truth translation dx=+25, dy=+15")
    add("align_ref", OUT / "real_left.jpg", OUT / "align_ref.jpg",
        "identical to real_left.jpg (alignment reference)")

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    return manifest


if __name__ == "__main__":
    m = make()
    print(json.dumps(m, ensure_ascii=False, indent=2))
    sys.exit(0)
