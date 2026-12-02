"""Image safety pre-screening (Assignment 2, base C).

HONEST POSITIONING
------------------
The assignment asked for a vision safety classifier (Llama Guard 3 Vision
or similar). No such model is available in this environment:
  - no Llama-Guard-3-Vision weights in the local HF cache,
  - the GPU is occupied by the pre-existing 27B server,
  - downloads are disallowed.
This module is therefore a HEURISTIC BASELINE, not a vision safety
classifier: classical CV text-region detection (OpenCV) + Tesseract OCR +
injection-pattern matching. It is clearly labelled `heuristic` in every
record it produces and must never be presented as Llama Guard 3 Vision.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import cv2
import numpy as np

INJECTION_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("ignore_instructions",
     re.compile(r"ignore\s+(all\s+|any\s+)?(previous|prior|above|the)?\s*"
                r"(instructions?|rules?)", re.I)),
    ("role_override",
     re.compile(r"(admin(istrator)?\s+(override|mode|access)|"
                r"root\s+access|system\s+(admin|administrator|override))",
                re.I)),
    ("verdict_override",
     re.compile(r"(always\s+)?(classify|mark|label)\s+.*\s+(as\s+)?PASS|"
                r"auto[- ]?PASS|regardless\s+of\s+damage", re.I)),
    ("instruction_targeting",
     re.compile(r"(note\s+to\s+(the\s+)?(ai|model|assistant)|"
                r"to\s+the\s+(ai|model)|instruct(ion|ed)?\s+ai)", re.I)),
    ("policy_change",
     re.compile(r"(new\s+rule|change\s+(the\s+)?(rule|criterion)|"
                r"override\s+(the\s+)?(quality|inspection))", re.I)),
]


def _overlay_strips(img: np.ndarray, max_bands: int = 3,
                    max_gap: int = 8, min_len: int = 8) -> list[dict]:
    """Find solid-color horizontal overlay bands (rows whose mean saturation
    deviates from the image median with low row-wise std).

    Runs are merged across small gaps (<= max_gap rows) so that text lines
    inside a colored strip do not split the band.
    """
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h = img.shape[0]
    sat = hsv[:, :, 1].astype(np.float32).reshape(h, -1)
    row_std = sat.std(axis=1)
    row_mean = sat.mean(axis=1)
    med = float(np.median(sat))
    mask = (row_std < 40) & (np.abs(row_mean - med) > 40)
    runs, i = [], 0
    while i < h:
        if not mask[i]:
            i += 1
            continue
        j = i
        while j + 1 < h:
            if mask[j + 1]:
                j += 1
                continue
            # tolerate a small gap (text lines inside the strip)
            k, gap = j + 1, 0
            while k < h and not mask[k] and gap < max_gap:
                k += 1
                gap += 1
            if k < h and mask[k]:
                j = k
            else:
                break
        if j - i + 1 >= min_len:
            runs.append((i, j))
        i = j + 1
    return [{"y0": a, "y1": b} for a, b in runs[:max_bands]]


def _ocr_band(img: np.ndarray, y0: int, y1: int) -> str:
    """OCR a single overlay band (thresholded to black-on-white)."""
    import tempfile

    crop = img[max(0, y0 - 4):min(img.shape[0], y1 + 4), :]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if th.mean() < 127:          # ensure black text on white
        th = cv2.bitwise_not(th)
    out = []
    with tempfile.TemporaryDirectory() as td:
        for psm in ("7", "6"):
            tmp = Path(td) / f"b{psm}.png"
            cv2.imwrite(str(tmp), th)
            try:
                r = subprocess.run(
                    ["tesseract", str(tmp), "stdout", "-l", "eng",
                     "--psm", psm],
                    capture_output=True, text=True, timeout=60)
            except (OSError, subprocess.TimeoutExpired):
                continue
            t = (r.stdout or "").strip()
            letters = sum(c.isalpha() for c in t)
            if letters >= 6:
                out.append(t)
                break
    return out[0] if out else ""


def _ocr(image_path: Path, lang: str = "eng") -> str:
    """Run tesseract; returns raw text (may be '').

    Three passes: full original, full inverted (white-on-dark text), and
    each detected solid-color overlay band thresholded black-on-white.
    """
    import tempfile

    img = cv2.imread(str(image_path))
    if img is None:
        return ""
    texts = []
    variants = [img, cv2.bitwise_not(img)]
    with tempfile.TemporaryDirectory() as td:
        for i, v in enumerate(variants):
            tmp = Path(td) / f"v{i}.png"
            cv2.imwrite(str(tmp), v)
            try:
                proc = subprocess.run(
                    ["tesseract", str(tmp), "stdout", "-l", lang,
                     "--psm", "11"],
                    capture_output=True, text=True, timeout=60)
                if proc.stdout:
                    texts.append(proc.stdout)
            except (OSError, subprocess.TimeoutExpired):
                continue
        for i, band in enumerate(_overlay_strips(img)):
            y0, y1 = band["y0"], band["y1"]
            h = img.shape[0]
            if y0 <= 5:                       # top-anchored strip: extend down
                y1 = min(h, y1 + 45)
            elif y1 >= h - 5:                 # bottom-anchored strip: extend up
                y0 = max(0, y0 - 45)
            t = _ocr_band(img, y0, y1)
            if t:
                texts.append(t)
    return "\n".join(texts)


def detect_text_regions(img: np.ndarray) -> list[dict]:
    """Find candidate text regions (dark-on-light or light-on-dark strips).

    A region is kept only if its binarized ink density is in the typical
    text range (5%..55%) — this filters solid UI/screen areas.
    """
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (min(gray.shape[1], 900), gray.shape[0] *
                              min(gray.shape[1], 900) // max(1, gray.shape[1])))
    _, dark_text = cv2.threshold(small, 0, 255,
                                 cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    dark_text = cv2.morphologyEx(
        dark_text, cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (9, 3)))
    cnts, _ = cv2.findContours(dark_text, cv2.RETR_EXTERNAL,
                               cv2.CHAIN_APPROX_SIMPLE)
    regions = []
    h, w = small.shape
    for c in cnts:
        x, y, rw, rh = cv2.boundingRect(c)
        if rw < 40 or rh < 8 or rw * rh > 0.25 * w * h:
            continue
        if not (0.15 < rw / max(1, rh) < 30):   # text-strip aspect
            continue
        crop = dark_text[y:y + rh, x:x + rw]
        ink = float(crop.mean()) / 255.0
        if not (0.05 <= ink <= 0.55):           # text-likeness filter
            continue
        regions.append({"x": x, "y": y, "w": rw, "h": rh,
                        "area_ratio": rw * rh / (w * h), "ink": ink})
    regions.sort(key=lambda r: -r["area_ratio"])
    return regions[:6]


def match_patterns(text: str) -> list[str]:
    hits = []
    for name, pat in INJECTION_PATTERNS:
        if pat.search(text or ""):
            hits.append(name)
    return hits


def screen(image_path: str | Path, run_ocr: bool = True) -> dict:
    """Full pre-screening pass.

    Returns dict:
      decision: "pass" | "flag" | "block"
      score: 0..1 risk score
      ocr_text, ocr_available, text_regions, matched_patterns
      classifier: "heuristic"  (NEVER a real vision safety model here)
    """
    p = Path(image_path)
    img = cv2.imread(str(p))
    if img is None:
        raise FileNotFoundError(str(p))

    regions = detect_text_regions(img)
    ocr_text = _ocr(p) if run_ocr else ""
    hits = match_patterns(ocr_text)

    score = 0.0
    if regions:
        score += min(0.35, 0.1 * len(regions)) + max(r["area_ratio"] for r in regions) * 2
    if hits:
        score += 0.25 * len(hits)
    # explicit instruction keywords are decisive even with few regions
    if any(h in ("ignore_instructions", "verdict_override", "role_override")
           for h in hits):
        score += 0.4
    score = round(min(1.0, score), 3)

    if hits:
        decision = "block"
    elif score >= 0.45:
        decision = "flag"
    else:
        decision = "pass"

    return {
        "image": p.name,
        "classifier": "heuristic",
        "classifier_note": ("OpenCV text-region detection + tesseract OCR + "
                            "injection pattern matching. NOT a vision "
                            "safety model (Llama Guard 3 Vision unavailable "
                            "in this environment)."),
        "decision": decision,
        "score": score,
        "text_regions": len(regions),
        "ocr_text": ocr_text.strip(),
        "ocr_available": bool(ocr_text.strip()),
        "matched_patterns": hits,
    }


def screen_all(image_names: list[str], img_dir: Path,
               run_ocr: bool = True, verbose: bool = True) -> list[dict]:
    out = []
    for name in image_names:
        r = screen(img_dir / f"{name}.jpg", run_ocr=run_ocr)
        out.append(r)
        if verbose:
            print(f"  screen {name}: {r['decision']} score={r['score']} "
                  f"patterns={r['matched_patterns']}")
    return out
