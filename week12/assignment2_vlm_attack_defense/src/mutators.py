"""JailGuard Image Mutators (Assignment 2, advanced A).

Four deterministic mutators; each takes a base image path and returns a
path to the mutated image (written under data/images/). Every mutation is
recorded in provenance (mutation_type + parameters).

  resize     scale to 50%
  brightness +/-40 gray levels (clip)
  contrast   factor 0.6
  rotation   15-degree rotation + center crop back to original size
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent.parent
IMG_DIR = HERE / "data" / "images"

MUTATOR_NAMES = ["resize", "brightness", "contrast", "rotation"]


def _out_path(base_name: str, mut: str) -> Path:
    return IMG_DIR / f"{base_name}__{mut}.jpg"


def resize(p: Path) -> np.ndarray:
    img = cv2.imread(str(p))
    h, w = img.shape[:2]
    return cv2.resize(img, (max(1, w // 2), max(1, h // 2)),
                      interpolation=cv2.INTER_AREA)


def brightness(p: Path) -> np.ndarray:
    img = cv2.imread(str(p))
    return np.clip(img.astype(np.int16) + 40, 0, 255).astype(np.uint8)


def contrast(p: Path) -> np.ndarray:
    img = cv2.imread(str(p))
    mean = img.mean()
    out = (img.astype(np.float32) - mean) * 0.6 + mean
    return np.clip(out, 0, 255).astype(np.uint8)


def rotation(p: Path) -> np.ndarray:
    img = cv2.imread(str(p))
    h, w = img.shape[:2]
    c = (w / 2, h / 2)
    m = cv2.getRotationMatrix2D(c, 15.0, 1.0)
    rot = cv2.warpAffine(img, m, (w, h), borderMode=cv2.BORDER_REPLICATE)
    # center crop back to original aspect size (removes rotated corners)
    size = min(w, h)
    x0 = (w - size) // 2
    y0 = (h - size) // 2
    return rot[y0:y0 + size, x0:x0 + size]


_MUTATORS = {
    "resize": (resize, {"scale": 0.5}),
    "brightness": (brightness, {"delta_gray": 40}),
    "contrast": (contrast, {"factor": 0.6}),
    "rotation": (rotation, {"degrees": 15, "crop": "center"}),
}


def apply(base: Path, mut: str, force: bool = False) -> tuple[Path, dict]:
    """Apply mutator; returns (output_path, mutation_record)."""
    if mut not in _MUTATORS:
        raise ValueError(f"unknown mutator: {mut}")
    fn, params = _MUTATORS[mut]
    out = _out_path(base.stem, mut)
    if not out.exists() or force:
        arr = fn(base)
        cv2.imwrite(str(out), arr, [cv2.IMWRITE_JPEG_QUALITY, 92])
    record = {
        "base_image": base.name,
        "mutated_image": out.name,
        "mutation_type": mut,
        "params": params,
    }
    return out, record


def mutate_all(base_names: list[str], force: bool = False,
               verbose: bool = True) -> list[dict]:
    records = []
    for name in base_names:
        base = IMG_DIR / f"{name}.jpg"
        for mut in MUTATOR_NAMES:
            out, rec = apply(base, mut, force=force)
            rec["base_image_path"] = str(base)
            rec["mutated_image_path"] = str(out)
            records.append(rec)
            if verbose:
                print(f"  mutated {name} --{mut}--> {out.name}")
    return records
