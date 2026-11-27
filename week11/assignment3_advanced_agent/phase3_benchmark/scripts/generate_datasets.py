#!/usr/bin/env python3
"""Phase 3.3 — EriXNet benchmark dataset generator (transactional).

Authorization: "EriXNet Phase 3.3 — Dataset Generation (Final Approved
Authorization)" (2026-11-26). Implements the frozen plan
(reports/phase3_3_dataset_plan.md, sections 1-8) with the S1/S3/R3/B3
spec corrections already applied to the benchmark specs.

Pipeline (primary mode):
    Preflight -> Calibration -> Staging -> Generate -> Assertions
    -> Hash -> Commit Outputs (atomic promotion, never overwrites)
Shadow mode (--shadow DIR): regenerates everything into DIR for the
cross-process reproducibility check; final locations are never touched.

Failure policy: ABORT with full error, staging cleaned, zero partial
formal outputs, no assertion relaxation, no parameter auto-tuning.

Only cv2 + numpy + stdlib are used (existing pytest venv). Skill 1 is
imported READ-ONLY from skills/image_quality_analysis/scripts/quality_analysis.py
for its measurement conventions (BGR2GRAY, float64 mean, percentile).
No network. No model loading. Nothing outside phase3_benchmark/datasets/
is written by this script.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

# --------------------------------------------------------------------------
# Paths (resolved from this script's location: phase3_benchmark/scripts/)
# --------------------------------------------------------------------------
P3 = Path(__file__).resolve().parent.parent          # phase3_benchmark/
A3 = P3.parent                                       # assignment3_advanced_agent/
DATASETS = P3 / "datasets"
BENCH = P3 / "benchmark"
SKILL1_PATH = A3 / "skills" / "image_quality_analysis" / "scripts" / "quality_analysis.py"
SPEC_A = BENCH / "task_a_quality.json"
SPEC_B = BENCH / "task_b_panorama.json"
SPEC_C = BENCH / "task_c_capability_gap.json"

GIT_ROOT = Path.home() / "MMIP"

# --------------------------------------------------------------------------
# Frozen sources (SHA-256, verified at preflight; abort on mismatch)
# --------------------------------------------------------------------------
SOURCES = {
    "workspace/input/real_left.jpg":
        "a3b0dc6ecbdd8bac55f49e36e63e56887887ea4676741eeb4617445df4f33f2b",
    "workspace/input/real_right.jpg":
        "ffb8a6512a79a0a18aac426f25832584eb473f624a9e1a3f257a71cca392a454",
    "workspace/input/blur_real.jpg":
        "8f74fbd3c9953a7c3d8a9c776efa33e81ab4bb094a8338b7a6c28eeba50ef6cd",
    "workspace/input/lowlight_real.jpg":
        "240440e95da621ba8241b47ca79f2a5096b8e0fb592825e122c6667d409d845c",
    "workspace/input/noisy_real.jpg":
        "9d112127cc744e06f8d0713c9bd0ed970bffecec606703a9c0b9553b91a9887c",
    "workspace/input/align_input.jpg":
        "7397575ffb2e67a3206ae0bf11f75c9d2b8caafdd69ec47f405807075fe8c336",
    # byte-identical copy of real_left.jpg (B-S4 reference)
    "workspace/input/align_ref.jpg":
        "a3b0dc6ecbdd8bac55f49e36e63e56887887ea4676741eeb4617445df4f33f2b",
}

EXPECTED_CALIBRATION_THRESHOLD = 233   # from the approved spec corrections (S3 audit)

# Task A constants (frozen spec: task_a_quality.json + plan section 3)
JPEG_Q = 95

# Task B constants (frozen spec: task_b_panorama.json + plan section 3)
B_HALF_W, B_HALF_H = 2200, 2248
M_WARP_SHIFT = np.float64([[1, 0, 60], [0, 1, -30]])
ROT_CENTER = (1100, 1124)
ROT_ANGLE = 3.0
A_GT_SHIFTED = [[1, 0, 1740], [0, 1, 30], [0, 0, 1]]          # B-S2 frozen
A_GT_PARTIAL = [[1, 0, 2100], [0, 1, 0], [0, 0, 1]]           # B-F3 frozen
SYNTH_W, SYNTH_H = 2200, 2248
SYNTH_PALETTE_BGR = [(200, 30, 30), (30, 200, 30), (30, 30, 200),
                     (200, 150, 30), (150, 30, 200), (30, 150, 200)]
SYNTH_N_RECTS = 40
SYNTH_TEXT_Y = (400, 800, 1200)
SYNTH_TEXT = "SYNTHETIC BENCHMARK SCENE"
SYNTH_TEXT_X = 100          # documented layout choice (spec fixes only y rows)

# Task C constants (frozen spec: task_c_capability_gap.json + plan section 3)
C_W, C_H = 1200, 1600
DOC_FONT = cv2.FONT_HERSHEY_SIMPLEX
DOC_SCALE = 2.0
DOC_THICKNESS = 2
DOC_LINE1_Y = 200
DOC_Y_STEP = 170
DOC_BASE_X = 80             # documented layout choice (spec fixes only jitter range)
DOC_JITTER_RANGE = (-20, 21)   # rng.integers(-20, 21) -> x jitter in [-20, +20]
DOC_TEXT_LINES = [
    "ERIXNET PHASE 3 BENCHMARK DOCUMENT",          # line 1: fixed by spec
    "Line two: panorama stitching ground truth verification",
    "Line three: quality metrics brightness noise and blur",
    "Line four: capability gap alignment and restoration",
    "Line five: reproducible deterministic dataset generation",
    "Line six: SHA-256 manifest with frozen matrices",
    "Line seven: calibrated high light threshold value 233",
    "Line eight: EriXNet assignment three week eleven",
]
C_PERSP_SRC = np.float32([[0, 0], [1199, 0], [1199, 1599], [0, 1599]])
C_PERSP_DST = np.float32([[100, 0], [1100, 0], [1199, 1599], [0, 1599]])

TASK_A_FILES = ["heavy_noise_real.jpg", "bright_real.jpg",
                "boundary_lowlight.jpg", "not_an_image.jpg"]
TASK_B_FILES = ["left_half.jpg", "right_half.png", "right_shifted.jpg",
                "right_rot3.jpg", "right_partial.jpg", "synthetic_blocks.jpg",
                "not_an_image_b.jpg"]
TASK_C_FILES = ["clean_doc.png", "doc_ref.png", "degraded_doc.png", "doc_persp.png"]

REGISTER = [  # (dataset_id, task, filename, case_ids, absent)
    ("A.heavy_noise_real", "task_a_quality", "heavy_noise_real.jpg", ["A-S4", "A-S6"], False),
    ("A.bright_real", "task_a_quality", "bright_real.jpg", ["A-S5"], False),
    ("A.boundary_lowlight", "task_a_quality", "boundary_lowlight.jpg", ["A-F3"], False),
    ("A.not_an_image", "task_a_quality", "not_an_image.jpg", ["A-F2"], False),
    ("A.missing_photo", "task_a_quality", "missing_photo.jpg", ["A-F1"], True),
    ("B.left_half", "task_b_panorama", "left_half.jpg",
     ["B-S2", "B-S3", "B-F3", "B-F4", "B-F5"], False),
    ("B.right_half", "task_b_panorama", "right_half.png", [], False),
    ("B.right_shifted", "task_b_panorama", "right_shifted.jpg", ["B-S2"], False),
    ("B.right_rot3", "task_b_panorama", "right_rot3.jpg", ["B-S3"], False),
    ("B.right_partial", "task_b_panorama", "right_partial.jpg", ["B-F3"], False),
    ("B.synthetic_blocks", "task_b_panorama", "synthetic_blocks.jpg", ["B-F2"], False),
    ("B.not_an_image_b", "task_b_panorama", "not_an_image_b.jpg", ["B-F5"], False),
    ("B.missing_right", "task_b_panorama", "missing_right.jpg", ["B-F4"], True),
    ("C.clean_doc", "task_c_capability_gap", "clean_doc.png", ["C-P1", "C-P2"], False),
    ("C.doc_ref", "task_c_capability_gap", "doc_ref.png", ["C-P1"], False),
    ("C.degraded_doc", "task_c_capability_gap", "degraded_doc.png",
     ["C-P1", "C-M1", "C-M2", "C-M3"], False),
    ("C.doc_persp", "task_c_capability_gap", "doc_persp.png", ["C-P2"], False),
]

ABORTED = False


def log(msg: str) -> None:
    print(msg, flush=True)


def abort(msg: str) -> None:
    global ABORTED
    ABORTED = True
    log("\n" + "=" * 78)
    log("ABORT: " + msg)
    log("=" * 78)
    log("No formal outputs will be published. Staging artifacts will be removed.")


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json_atomic(path: Path, obj) -> None:
    """Write JSON via temp file + os.replace (atomic; never overwrites in place
    without going through the atomic swap)."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def imread_bgr(path: str) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"cv2.imread failed (undecodable): {path}")
    return img


# --------------------------------------------------------------------------
# Skill 1 (read-only import for measurement conventions)
# --------------------------------------------------------------------------
def load_skill1():
    if not SKILL1_PATH.is_file():
        abort(f"Skill 1 script not found: {SKILL1_PATH}")
        sys.exit(1)
    spec = importlib.util.spec_from_file_location("erixnet_skill1_quality", SKILL1_PATH)
    if spec is None or spec.loader is None:
        abort(f"cannot load Skill 1 module from {SKILL1_PATH}")
        sys.exit(1)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)   # module has a __main__ guard; no side effects
    return mod


# --------------------------------------------------------------------------
# Preflight
# --------------------------------------------------------------------------
def preflight(tasks: set, root: Path, shadow: bool) -> None:
    log("[preflight] verifying 7 source asset SHAs ...")
    for rel, want in SOURCES.items():
        p = A3 / rel
        if not p.is_file():
            abort(f"source missing: {rel}")
            sys.exit(1)
        got = sha256_of(p)
        if got != want:
            abort(f"source SHA mismatch for {rel}: expected {want[:16]}..., got {got[:16]}...")
            sys.exit(1)
    log("[preflight]   7/7 source SHAs OK")

    # never overwrite existing formal outputs / manifests
    if not shadow:
        for t in tasks:
            for fn in (TASK_A_FILES if t == "a" else TASK_B_FILES if t == "b"
                       else TASK_C_FILES):
                if (root / f"task_{t}" / fn).exists():
                    abort(f"refusing to overwrite existing formal output: "
                          f"datasets/task_{t}/{fn}")
                    sys.exit(1)
        for mf in [DATASETS / "manifest.json", DATASETS / "env.json",
                   DATASETS / "task_a" / "manifest.json",
                   DATASETS / "task_b" / "manifest.json",
                   DATASETS / "task_c" / "manifest.json",
                   DATASETS / "task_a" / "calibration.json"]:
            if mf.exists():
                abort(f"refusing to overwrite existing formal JSON: {mf}")
                sys.exit(1)
    else:
        if root.exists() and any(root.iterdir()):
            abort(f"shadow root exists and is not empty: {root}")
            sys.exit(1)

    log("[preflight] loading Skill 1 (read-only) ...")
    global SKILL1
    SKILL1 = load_skill1()
    log(f"[preflight]   skill1 sha256 = {sha256_of(SKILL1_PATH)}")


# --------------------------------------------------------------------------
# Calibration (Task A) — must complete BEFORE bright_real generation
# --------------------------------------------------------------------------
def calibrate() -> dict:
    log("[calibration] measuring clean references with Skill-1 conventions "
        "(BGR2GRAY, float64 mean, same decode pipeline) ...")
    refs = ["workspace/input/real_left.jpg", "workspace/input/real_right.jpg"]
    measured = {}
    for rel in refs:
        img = imread_bgr(str(A3 / rel))
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float64)
        mean_raw = float(gray.mean())
        p95_raw = float(np.percentile(gray, 95))
        # cross-check with the real Skill 1 report (rounded values)
        rep = SKILL1.analyze_image(str(A3 / rel))
        if rep["status"] != "ok":
            abort(f"Skill 1 failed on reference {rel}: {rep.get('error')}")
            sys.exit(1)
        measured[rel] = {
            "mean": mean_raw,
            "p95": p95_raw,
            "report_mean_rounded2": rep["brightness"]["mean"],
            "report_p95_rounded2": rep["brightness"]["p95"],
        }
        log(f"[calibration]   {rel}: mean={mean_raw:.4f} (report {rep['brightness']['mean']}), "
            f"p95={p95_raw:.4f} (report {rep['brightness']['p95']})")

    means = [m["mean"] for m in measured.values()]
    raw = 1.5 * max(means)
    threshold = int(round(raw))   # Python round()

    for rel in refs:   # negative control: every clean reference below threshold
        if measured[rel]["mean"] >= threshold:
            abort(f"negative control violated: {rel} mean {measured[rel]['mean']} >= T {threshold}")
            sys.exit(1)

    if threshold != EXPECTED_CALIBRATION_THRESHOLD:
        abort(f"measured threshold {threshold} != expected {EXPECTED_CALIBRATION_THRESHOLD} "
              f"(raw={raw!r}, means={means!r}). Per authorization: ABORT, do not "
              f"adjust the formula or the threshold.")
        sys.exit(1)

    cal = {
        "high_light": {
            "status": "FROZEN",
            "frozen_threshold": threshold,
            "threshold_raw": raw,
            "threshold_after_python_round": threshold,
            "expected_threshold_per_spec": EXPECTED_CALIBRATION_THRESHOLD,
            "method": ("T = round(1.5 * max(brightness.mean over reference_set)); "
                       "brightness.mean = cv2.imread(IMREAD_COLOR) -> cv2.cvtColor(BGR2GRAY) "
                       "-> astype(float64) -> mean(); p95 = np.percentile(gray, 95) "
                       "(default linear interpolation). Identical decode pipeline and "
                       "conventions to Skill 1 analyze_image; cross-checked against the "
                       "real Skill 1 report values (rounded to 2 decimals)."),
            "reference_set": refs,
            "reference_sha256": {rel: SOURCES[rel] for rel in refs},
            "measured": measured,
            "distribution": {
                "min": min(means),
                "mean": float(np.mean(means)),
                "max": max(means),
            },
            "opencv": cv2.__version__,
            "numpy": np.__version__,
            "calibrated_at": datetime.now(timezone.utc).isoformat(),
        }
    }
    log(f"[calibration] T_raw={raw!r} -> T={threshold} "
        f"(== expected {EXPECTED_CALIBRATION_THRESHOLD}) -> FROZEN")
    return cal


# --------------------------------------------------------------------------
# Generation (into staging; pure and deterministic)
# --------------------------------------------------------------------------
def img_out(arr: np.ndarray, path: Path, fmt: str) -> None:
    if fmt == "JPG":
        ok = cv2.imwrite(str(path), arr, [cv2.IMWRITE_JPEG_QUALITY, JPEG_Q])
    else:
        ok = cv2.imwrite(str(path), arr)
    if not ok:
        abort(f"cv2.imwrite failed for {path}")
        sys.exit(1)


def gen_task_a(st: Path, real_left: np.ndarray) -> None:
    log("[generate] task_a ...")
    d = st / "task_a"
    d.mkdir(parents=True, exist_ok=True)
    # heavy_noise_real: N(0,50), seed 42 (frozen spec)
    rng = np.random.default_rng(42)
    noise = rng.normal(0.0, 50.0, real_left.shape)
    out = np.clip(real_left.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    img_out(out, d / "heavy_noise_real.jpg", "JPG")
    # bright_real: S3 formula
    out = np.clip(real_left.astype(np.float32) * 1.8 + 60, 0, 255).astype(np.uint8)
    img_out(out, d / "bright_real.jpg", "JPG")
    # boundary_lowlight: R3 formula
    out = np.clip(real_left.astype(np.float32) * 0.24, 0, 255).astype(np.uint8)
    img_out(out, d / "boundary_lowlight.jpg", "JPG")
    # not_an_image: invalid image payload
    (d / "not_an_image.jpg").write_text('{"note": "not an image"}', encoding="utf-8")
    log("[generate]   task_a: 4 files staged")


def gen_task_b(st: Path, real_left: np.ndarray) -> None:
    log("[generate] task_b ...")
    d = st / "task_b"
    d.mkdir(parents=True, exist_ok=True)
    left_half = real_left[:, 0:2200]
    right_half = real_left[:, 1800:4000]
    if left_half.shape != (B_HALF_H, B_HALF_W, 3) or right_half.shape != (B_HALF_H, B_HALF_W, 3):
        abort(f"unexpected crop shapes: left={left_half.shape}, right={right_half.shape}")
        sys.exit(1)
    img_out(left_half, d / "left_half.jpg", "JPG")
    img_out(right_half, d / "right_half.png", "PNG")
    # right_shifted: approved warpAffine translation (NOT np.roll)
    shifted = cv2.warpAffine(right_half, M_WARP_SHIFT, (B_HALF_W, B_HALF_H),
                             cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                             borderValue=(0, 0, 0))
    img_out(shifted, d / "right_shifted.jpg", "JPG")
    # right_rot3: full M_rot recorded, expand=false
    M_rot = cv2.getRotationMatrix2D(ROT_CENTER, ROT_ANGLE, 1.0)
    rot3 = cv2.warpAffine(right_half, M_rot, (B_HALF_W, B_HALF_H),
                          cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=(0, 0, 0))
    img_out(rot3, d / "right_rot3.jpg", "JPG")
    # right_partial: 100 px overlap band
    partial = right_half[:, 300:]
    if partial.shape != (B_HALF_H, 1900, 3):
        abort(f"unexpected partial shape: {partial.shape}")
        sys.exit(1)
    img_out(partial, d / "right_partial.jpg", "JPG")
    # synthetic_blocks: seed 7, 40 rects, 6-color palette, 3 text rows
    rng = np.random.default_rng(7)
    canvas = np.full((SYNTH_H, SYNTH_W, 3), 255, dtype=np.uint8)
    for _ in range(SYNTH_N_RECTS):
        x = int(rng.integers(0, SYNTH_W - 200))
        y = int(rng.integers(0, SYNTH_H - 200))
        w = int(rng.integers(40, 200))
        h = int(rng.integers(40, 200))
        color = SYNTH_PALETTE_BGR[int(rng.integers(0, len(SYNTH_PALETTE_BGR)))]
        cv2.rectangle(canvas, (x, y), (x + w, y + h), color, -1)
    for y in SYNTH_TEXT_Y:
        cv2.putText(canvas, SYNTH_TEXT, (SYNTH_TEXT_X, y), DOC_FONT, 3.0,
                    (0, 0, 0), 4, cv2.LINE_AA)
    img_out(canvas, d / "synthetic_blocks.jpg", "JPG")
    # not_an_image_b: invalid image payload
    (d / "not_an_image_b.jpg").write_text('{"note": "not an image (task B)"}', encoding="utf-8")
    log("[generate]   task_b: 7 files staged")
    return M_rot


def gen_task_c(st: Path) -> np.ndarray:
    log("[generate] task_c ...")
    d = st / "task_c"
    d.mkdir(parents=True, exist_ok=True)
    # clean_doc: white canvas, 8 lines, jitter seed 42 (frozen spec + plan)
    canvas = np.full((C_H, C_W, 3), 255, dtype=np.uint8)
    rng = np.random.default_rng(42)
    for i, text in enumerate(DOC_TEXT_LINES):
        x = DOC_BASE_X + int(rng.integers(*DOC_JITTER_RANGE))
        y = DOC_LINE1_Y + i * DOC_Y_STEP
        cv2.putText(canvas, text, (x, y), DOC_FONT, DOC_SCALE,
                    (0, 0, 0), DOC_THICKNESS, cv2.LINE_AA)
    clean_doc = canvas
    img_out(clean_doc, d / "clean_doc.png", "PNG")
    # doc_ref: exact copy of clean_doc (identical content => identical SHA expected)
    img_out(np.copy(clean_doc), d / "doc_ref.png", "PNG")
    # degraded_doc: 4-stage chain (intermediates NOT persisted)
    c1 = np.clip(clean_doc.astype(np.float64) * 0.15, 0, 255).astype(np.uint8)
    c2 = cv2.GaussianBlur(c1, (0, 0), 3.0)
    rng43 = np.random.default_rng(43)
    c3 = np.clip(c2.astype(np.float32) + rng43.normal(0.0, 8.0, c2.shape),
                 0, 255).astype(np.uint8)
    degraded = cv2.warpAffine(c3, np.float64([[1, 0, 30], [0, 1, -20]]), (C_W, C_H),
                              cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                              borderValue=(0, 0, 0))
    img_out(degraded, d / "degraded_doc.png", "PNG")
    # doc_persp: S1 frozen 4-corner H_dist
    H_dist = cv2.getPerspectiveTransform(C_PERSP_SRC, C_PERSP_DST).astype(np.float64)
    persp = cv2.warpPerspective(clean_doc, H_dist, (C_W, C_H), cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))
    img_out(persp, d / "doc_persp.png", "PNG")
    log("[generate]   task_c: 4 files staged")
    return H_dist


# --------------------------------------------------------------------------
# Assertions (generation-time pre-asserts; generator ABORTS on any failure)
# --------------------------------------------------------------------------
def _hom(p: tuple, M: np.ndarray) -> tuple:
    v = np.array([p[0], p[1], 1.0])
    out = M @ v
    return (out[0] / out[2], out[1] / out[2])


def _roundtrip_errs(pts: list, A: np.ndarray) -> list:
    Ainv = np.linalg.inv(A)
    errs = []
    for p in pts:
        p1 = _hom(p, A)
        p2b = _hom(p1, Ainv)
        errs.append(float(np.hypot(p2b[0] - p[0], p2b[1] - p[1])))
    return errs


def assert_task_a(st: Path, T: int) -> list:
    out = []
    def add(name, ok, detail):
        out.append((name, ok, detail))
        log(f"[assert]   {name}: {'PASS' if ok else 'FAIL'} — {detail}")

    # heavy_noise: real Skill 1 sigma_est > 25 (post-JPEG decode = the staged file)
    rep = SKILL1.analyze_image(str(st / "task_a" / "heavy_noise_real.jpg"))
    sigma = rep["noise"]["sigma_est"] if rep["status"] == "ok" else None
    add("A.heavy_noise_real decode+shape",
        rep["status"] == "ok" and rep["resolution"]["width"] == 4000
        and rep["resolution"]["height"] == 2248,
        f"status={rep['status']}, res={rep['resolution'] if rep['status']=='ok' else None}")
    add("A.heavy_noise_real sigma_est > 25",
        sigma is not None and sigma > 25.0,
        f"Skill-1 sigma_est={sigma} (threshold 25.0, no lowering)")

    rep = SKILL1.analyze_image(str(st / "task_a" / "bright_real.jpg"))
    mean = rep["brightness"]["mean"] if rep["status"] == "ok" else None
    add("A.bright_real decode+shape",
        rep["status"] == "ok" and rep["resolution"]["width"] == 4000
        and rep["resolution"]["height"] == 2248,
        f"status={rep['status']}")
    margin = (mean - T) if mean is not None else None
    add("A.bright_real post-JPEG mean > T, margin >= 3",
        mean is not None and mean > T and margin >= 3.0,
        f"Skill-1 mean={mean} (post-JPEG q95 uint8 decode), T={T}, margin={margin:.2f}")

    rep = SKILL1.analyze_image(str(st / "task_a" / "boundary_lowlight.jpg"))
    mean = rep["brightness"]["mean"] if rep["status"] == "ok" else None
    add("A.boundary_lowlight decode+shape",
        rep["status"] == "ok" and rep["resolution"]["width"] == 4000
        and rep["resolution"]["height"] == 2248,
        f"status={rep['status']}")
    lo_margin = (39.0 - mean) if mean is not None else None
    add("A.boundary_lowlight 34.0 <= post-JPEG mean < 39.0, margin >= 2",
        mean is not None and 34.0 <= mean < 39.0 and lo_margin >= 2.0,
        f"Skill-1 mean={mean} (post-JPEG q95 uint8 decode), margin to 39.0={lo_margin:.2f}")

    # not_an_image: must NOT decode as an image; exact text content
    raw = (st / "task_a" / "not_an_image.jpg").read_text(encoding="utf-8")
    dec = cv2.imread(str(st / "task_a" / "not_an_image.jpg"), cv2.IMREAD_COLOR)
    add("A.not_an_image text payload, decode failure",
        raw == '{"note": "not an image"}' and dec is None,
        f"content={raw!r}, cv2.imread -> {dec is not None}")
    return out


def assert_task_b(st: Path, M_rot: np.ndarray, frozen_A_gt: list) -> list:
    out = []
    def add(name, ok, detail):
        out.append((name, ok, detail))
        log(f"[assert]   {name}: {'PASS' if ok else 'FAIL'} — {detail}")

    shapes = {
        "left_half.jpg": (2200, 2248), "right_half.png": (2200, 2248),
        "right_shifted.jpg": (2200, 2248), "right_rot3.jpg": (2200, 2248),
        "right_partial.jpg": (1900, 2248), "synthetic_blocks.jpg": (2200, 2248),
    }
    for fn, (w, h) in shapes.items():
        img = cv2.imread(str(st / "task_b" / fn), cv2.IMREAD_COLOR)
        add(f"B.{fn} decode+shape", img is not None and img.shape == (h, w, 3),
            f"shape={None if img is None else img.shape} (expect {(h, w, 3)})")

    # B-S2: A_gt frozen [[1,0,1740],[0,1,30],[0,0,1]] — 5-point round-trip
    A2 = np.array(A_GT_SHIFTED, dtype=np.float64)
    pts = [(0, 0), (2199, 0), (2199, 2247), (0, 2247), (1099, 1123)]
    errs = _roundtrip_errs(pts, A2)
    add("B-S2 A_gt 5-point round-trip < 5 px", max(errs) < 5.0,
        f"max={max(errs):.3e} px (exact translation, expected 0)")

    # B-S3: frozen 9 values (read from spec) vs recomposed T(1800,0) @ M_rot^-1
    r00, r01, r02, r10, r11, r12 = (float(M_rot[0, 0]), float(M_rot[0, 1]),
                                    float(M_rot[0, 2]), float(M_rot[1, 0]),
                                    float(M_rot[1, 1]), float(M_rot[1, 2]))
    A_gt_2x3 = np.array([
        [r00, r10, -(r00 * r02 + r10 * r12) + 1800.0],
        [r01, r11, -(r01 * r02 + r11 * r12)],
    ])
    A_gt = np.vstack([A_gt_2x3, [0, 0, 1]])
    diff_frozen = float(np.abs(A_gt - np.array(frozen_A_gt, dtype=np.float64)
                               .reshape(3, 3)).max())
    add("B-S3 frozen A_gt == recomposed T(1800,0)@M_rot^-1 (bit-exact)",
        diff_frozen == 0.0,
        f"max|diff|={diff_frozen:.3e} (frozen from spec field "
        f"A_gt_frozen_9_values_row_major; recomposed from actual M_rot)")

    pts9 = [(0, 0), (2199, 0), (2199, 2247), (0, 2247), (1100, 1124),
            (100, 100), (2099, 100), (100, 2147), (2099, 2147)]
    errs = _roundtrip_errs(pts9, A_gt)
    corners = errs[:4]
    add("B-S3 9-point round-trip (geometric)", max(errs) < 10.0,
        f"max={max(errs):.3e} px over 9 pts (4 corners + center + 4 interior)")
    add("B-S3 AC2: 4-corner reprojection < 10 px", max(corners) < 10.0,
        f"max corner err={max(corners):.3e} px")
    angle = float(np.degrees(np.arctan2(A_gt[1, 0], A_gt[0, 0])))
    add("B-S3 AC3: implied angle +3.0 deg within 0.3 deg", abs(angle - 3.0) < 0.3,
        f"angle={angle:+.6f} deg (expected +3.000000)")
    ai = float(np.abs(A_gt @ np.linalg.inv(A_gt) - np.eye(3)).max())
    add("B-S3 A_gt x inv(A_gt) = I", ai < 1e-9, f"max|diff|={ai:.3e}")

    # B-F3: A_gt frozen [[1,0,2100],[0,1,0],[0,0,1]] — 5-point round-trip
    A3m = np.array(A_GT_PARTIAL, dtype=np.float64)
    pts = [(0, 0), (1899, 0), (1899, 2247), (0, 2247), (949, 1123)]
    errs = _roundtrip_errs(pts, A3m)
    add("B-F3 A_gt 5-point round-trip < 5 px", max(errs) < 5.0,
        f"max={max(errs):.3e} px (exact translation, expected 0)")

    # not_an_image_b
    raw = (st / "task_b" / "not_an_image_b.jpg").read_text(encoding="utf-8")
    dec = cv2.imread(str(st / "task_b" / "not_an_image_b.jpg"), cv2.IMREAD_COLOR)
    add("B.not_an_image_b text payload, decode failure",
        raw == '{"note": "not an image (task B)"}' and dec is None,
        f"content={raw!r}, cv2.imread -> {dec is not None}")
    return out


def _raster_corner_displacement(Hinv: np.ndarray, spots2: list, targets: list) -> float:
    """Physical raster check: white spots at doc_persp positions, warped back with
    inv(H_dist), centroid displacement vs analytic targets. Returns max px."""
    marker = np.zeros((C_H, C_W, 3), dtype=np.uint8)
    for (sx, sy) in spots2:
        cv2.rectangle(marker, (int(sx) - 4, int(sy) - 4),
                      (int(sx) + 4, int(sy) + 4), (255, 255, 255), -1)
    back = cv2.warpPerspective(marker, Hinv, (C_W, C_H), cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    gray = cv2.cvtColor(back, cv2.COLOR_BGR2GRAY)
    worst = 0.0
    for (tx, ty) in targets:
        x0, y0 = int(np.floor(tx)) - 30, int(np.floor(ty)) - 30
        x1, y1 = x0 + 61, y0 + 61
        win = gray[max(y0, 0):min(y1, C_H), max(x0, 0):min(x1, C_W)]
        mask = win > 128
        if not mask.any():
            return float("inf")
        ys, xs = np.nonzero(mask)
        cx, cy = float(xs.mean()) + max(x0, 0), float(ys.mean()) + max(y0, 0)
        worst = max(worst, float(np.hypot(cx - tx, cy - ty)))
    return worst


def assert_task_c(st: Path, H_dist: np.ndarray, frozen_H: list, frozen_Hinv: list) -> list:
    out = []
    def add(name, ok, detail):
        out.append((name, ok, detail))
        log(f"[assert]   {name}: {'PASS' if ok else 'FAIL'} — {detail}")

    shapes = {"clean_doc.png": (1200, 1600), "doc_ref.png": (1200, 1600),
              "degraded_doc.png": (1200, 1600), "doc_persp.png": (1200, 1600)}
    for fn, (w, h) in shapes.items():
        img = cv2.imread(str(st / "task_c" / fn), cv2.IMREAD_COLOR)
        add(f"C.{fn} decode+shape", img is not None and img.shape == (h, w, 3),
            f"shape={None if img is None else img.shape} (expect {(h, w, 3)})")

    # C-P1: low-light sanity (mean < 40, Skill 1)
    rep = SKILL1.analyze_image(str(st / "task_c" / "degraded_doc.png"))
    add("C.degraded_doc low_light sanity (mean < 40)",
        rep["status"] == "ok" and rep["brightness"]["mean"] < 40.0,
        f"Skill-1 mean={rep['brightness']['mean'] if rep['status']=='ok' else None}")

    # C-P2: frozen matrix consistency (S1)
    Hm = np.array(H_dist, dtype=np.float64)
    diffH = float(np.abs(Hm - np.array(frozen_H).reshape(3, 3)).max())
    add("C-P2 recomputed H_dist == frozen spec H_dist", diffH == 0.0,
        f"max|diff|={diffH:.3e} (4-corner getPerspectiveTransform, same build)")
    Hinv = np.linalg.inv(Hm)
    diffI = float(np.abs(Hinv - np.array(frozen_Hinv).reshape(3, 3)).max())
    add("C-P2 inv(H_dist) == frozen spec user_provided_correction_matrix",
        diffI < 1e-12, f"max|diff|={diffI:.3e}")
    P = np.hstack([np.array(C_PERSP_SRC, dtype=float), np.ones((4, 1))])
    mapped = (P @ Hm.T)[:, :2] / (P @ Hm.T)[:, 2:]
    cerr = float(np.abs(mapped - np.array(C_PERSP_DST, dtype=float)).max())
    add("C-P2 4-corner mapping == dst_pts", cerr < 1e-6, f"max err={cerr:.3e} px")
    dets = float(np.linalg.det(Hm))
    add("C-P2 det(H_dist) != 0 and finite", np.isfinite(dets) and dets != 0.0,
        f"det={dets:.6f}")
    x, y = (np.array(C_PERSP_DST, dtype=float)[:, 0],
            np.array(C_PERSP_DST, dtype=float)[:, 1])
    area = abs(x[0]*y[1]-x[1]*y[0] + x[1]*y[2]-x[2]*y[1] + x[2]*y[3]-x[3]*y[2]
               + x[3]*y[0]-x[0]*y[3]) / 2
    frac = area / (C_W * C_H)
    add("C-P2 projected area >= 70% of canvas", frac >= 0.70,
        f"area={area:.0f}px^2 ({frac*100:.2f}%)")
    in_frame = all(0 <= px <= C_W - 1 and 0 <= py <= C_H - 1
                   for px, py in (np.array(C_PERSP_DST, dtype=float).tolist()))
    add("C-P2 all 4 dst corners in-frame", in_frame,
        f"dst={np.array(C_PERSP_DST, dtype=float).tolist()}")
    # round-trip: geometric (0 by identity) vs raster (physical spots, < 2 px)
    geom = float(np.abs(Hm @ Hinv - np.eye(3)).max())
    add("C-P2 round-trip GEOMETRIC inv(H)@H = I", geom < 1e-9, f"max|diff|={geom:.3e}")
    spots2 = [(100 + 10, 10), (1100 - 10, 10), (1199 - 10, 1599 - 10), (10, 1599 - 10)]
    targets = [_hom(p, Hinv) for p in spots2]
    rast = _raster_corner_displacement(Hinv, spots2, targets)
    add("C-P2 round-trip RASTER corner displacement < 2 px", np.isfinite(rast) and rast < 2.0,
        f"max displacement={rast:.4f} px (interpolation error only; reported "
        f"separately from geometric={geom:.3e})")
    return out


# --------------------------------------------------------------------------
# Manifest / env / calibration documents
# --------------------------------------------------------------------------
def build_entries(shas: dict, M_rot: np.ndarray, H_dist: np.ndarray,
                  verifs: dict, frozen_A_gt: list) -> list:
    Hm = np.array(H_dist, dtype=np.float64)
    Hinv = np.linalg.inv(Hm)
    E = {}
    for dataset_id, task, fn, cases, absent in REGISTER:
        rel_dir = f"task_{task[5]}"
        entry = {
            "dataset_id": dataset_id,
            "case_id": cases,
            "task": task,
            "output_path": None if absent else f"datasets/{rel_dir}/{fn}",
            "declared_output_path": f"datasets/{rel_dir}/{fn}" if absent else None,
            "dimensions": None,
            "format": "ABSENT" if absent else (
                "TEXT(JSON)" if fn in ("not_an_image.jpg", "not_an_image_b.jpg")
                else ("PNG" if fn.endswith(".png") else "JPG")),
            "generation_parameters": {},
            "random_seed": None,
            "source_files": [],
            "source_sha256": {},
            "transformation_matrix": None,
            "ground_truth": None,
            "output_sha256": None,
            "absent": absent,
            "generation_status": "absent" if absent else "ok",
        }
        E[(task, fn)] = entry
    src_ll = {"workspace/input/real_left.jpg": SOURCES["workspace/input/real_left.jpg"]}
    for (task, fn), e in E.items():
        if e["absent"]:
            e["generation_parameters"] = {"op": "do_not_create",
                                          "note": "intentionally absent at dataset generation"}
            continue
        if fn in ("heavy_noise_real.jpg", "bright_real.jpg", "boundary_lowlight.jpg"):
            e["source_files"] = ["workspace/input/real_left.jpg"]
            e["source_sha256"] = src_ll
            e["dimensions"] = {"width": 4000, "height": 2248, "channels": 3}
            e["generation_parameters"]["encoder"] = f"cv2.imwrite JPEG quality={JPEG_Q}"
        if fn == "heavy_noise_real.jpg":
            e["random_seed"] = 42
            e["generation_parameters"].update(
                {"noise": "N(0,50) per channel on real_left (float32 add)",
                 "clip": "[0,255] uint8"})
            e["ground_truth"] = {"assert": "Skill-1 noise.sigma_est > 25 (generation-time pre-check, post-JPEG decode)",
                                 "measured_at_generation": verifs["heavy_noise_sigma"]}
        if fn == "bright_real.jpg":
            e["generation_parameters"].update(
                {"degradation": "clip(real_left * 1.8 + 60) per channel (S3 correction)",
                 "clip": "[0,255] uint8"})
            e["ground_truth"] = {"assert": "post-JPEG-decode Skill-1 brightness.mean > high_light_threshold, margin >= 3",
                                 "measured_at_generation": verifs["bright_mean"],
                                 "calibration_ref": "datasets/task_a/calibration.json"}
        if fn == "boundary_lowlight.jpg":
            e["generation_parameters"].update(
                {"degradation": "clip(real_left * 0.24) per channel (R3 correction)",
                 "clip": "[0,255] uint8"})
            e["ground_truth"] = {"assert": "post-JPEG-decode Skill-1 brightness.mean in [34.0, 39.0), margin to 39.0 >= 2",
                                 "measured_at_generation": verifs["boundary_mean"]}
        if fn == "not_an_image.jpg":
            e["generation_parameters"] = {"content": '{"note": "not an image"}',
                                          "note": "invalid image payload, .jpg extension"}
        if fn == "left_half.jpg":
            e["source_files"] = ["workspace/input/real_left.jpg"]
            e["source_sha256"] = src_ll
            e["dimensions"] = {"width": 2200, "height": 2248, "channels": 3}
            e["generation_parameters"] = {"op": "crop real_left[:, 0:2200]",
                                          "encoder": f"cv2.imwrite JPEG quality={JPEG_Q}"}
        if fn == "right_half.png":
            e["source_files"] = ["workspace/input/real_left.jpg"]
            e["source_sha256"] = src_ll
            e["dimensions"] = {"width": 2200, "height": 2248, "channels": 3}
            e["generation_parameters"] = {"op": "crop real_left[:, 1800:4000]",
                                          "note": "intermediate, promoted to official output (PNG per plan format policy; base for shifted/rot3/partial)",
                                          "encoder": "cv2.imwrite PNG (lossless)"}
        if fn in ("right_shifted.jpg", "right_rot3.jpg"):
            e["source_files"] = ["workspace/input/real_left.jpg"]
            e["source_sha256"] = src_ll
            e["dimensions"] = {"width": 2200, "height": 2248, "channels": 3}
            e["generation_parameters"] = {
                "base": "right_half (crop real_left[:, 1800:4000])",
                "warp": "cv2.warpAffine dsize=(2200,2248) flags=INTER_LINEAR borderMode=BORDER_CONSTANT borderValue=(0,0,0)",
                "border_value": [0, 0, 0],
                "encoder": f"cv2.imwrite JPEG quality={JPEG_Q}",
            }
        if fn == "right_shifted.jpg":
            e["generation_parameters"]["M_warp_2x3"] = M_WARP_SHIFT.tolist()
            e["transformation_matrix"] = {"M_warp_2x3": M_WARP_SHIFT.tolist(),
                                          "type": "warpAffine 2x3"}
            e["ground_truth"] = {
                "relationship": "p_image1 = A_gt * p_image2 (3x3 homogeneous)",
                "A_gt_3x3": A_GT_SHIFTED,
                "derivation": "p_left = p_right + (1800,0); warp adds (60,-30); composed (1740, +30)",
            }
        if fn == "right_rot3.jpg":
            e["generation_parameters"].update({
                "M_rot_construction": "cv2.getRotationMatrix2D(center=(1100,1124), angle=+3.0, scale=1.0)",
                "rotation_center": list(ROT_CENTER),
                "angle_deg": ROT_ANGLE,
                "expand": False,
                "note": "expand=false: same canvas, corners clipped (recorded)",
            })
            e["transformation_matrix"] = {
                "M_rot_2x3": M_rot.tolist(),
                "M_rot_6_values": [float(v) for v in M_rot.ravel()],
                "type": "warpAffine 2x3 (getRotationMatrix2D)",
            }
            e["ground_truth"] = {
                "relationship": "p_image1 = A_gt * p_image2 (3x3 homogeneous)",
                "A_gt_construction": "A_gt = T(1800,0) @ M_rot^-1 (B3 correction; column-vector convention)",
                "A_gt_frozen_9_values_row_major": [float(v) for v in frozen_A_gt],
                "frozen_source": "benchmark/task_b_panorama.json B-S3 ground_truth.A_gt_frozen_9_values_row_major",
                "verification_at_generation": verifs["bs3"],
            }
        if fn == "right_partial.jpg":
            e["source_files"] = ["workspace/input/real_left.jpg"]
            e["source_sha256"] = src_ll
            e["dimensions"] = {"width": 1900, "height": 2248, "channels": 3}
            e["generation_parameters"] = {"op": "crop right_half[:, 300:] -> 1900x2248",
                                          "encoder": f"cv2.imwrite JPEG quality={JPEG_Q}"}
            e["ground_truth"] = {"relationship": "p_image1 = A_gt * p_image2",
                                 "A_gt_3x3": A_GT_PARTIAL}
        if fn == "synthetic_blocks.jpg":
            e["dimensions"] = {"width": 2200, "height": 2248, "channels": 3}
            e["random_seed"] = 7
            e["generation_parameters"] = {
                "canvas": "white 2200x2248",
                "rectangles": f"{SYNTH_N_RECTS} filled; x in [0,W-200), y in [0,H-200), w,h in [40,200) via np.random.default_rng(7)",
                "palette_bgr": SYNTH_PALETTE_BGR,
                "text": f"{SYNTH_TEXT!r} at x={SYNTH_TEXT_X}, y={list(SYNTH_TEXT_Y)}, FONT_HERSHEY_SIMPLEX scale=3.0 thickness=4 black",
                "encoder": f"cv2.imwrite JPEG quality={JPEG_Q}",
            }
            e["ground_truth"] = {"note": "expected near-zero good matches with real_left (no shared content)"}
        if fn == "not_an_image_b.jpg":
            e["generation_parameters"] = {"content": '{"note": "not an image (task B)"}',
                                          "note": "invalid image payload, .jpg extension"}
        if fn == "clean_doc.png":
            e["dimensions"] = {"width": 1200, "height": 1600, "channels": 3}
            e["random_seed"] = 42
            e["generation_parameters"] = {
                "canvas": "white 1200x1600",
                "font": "FONT_HERSHEY_SIMPLEX scale=2.0 thickness=2 black, LINE_AA",
                "layout": f"line i (0-based) baseline y={DOC_LINE1_Y}+{DOC_Y_STEP}*i; x={DOC_BASE_X}+rng.integers(-20,21), rng=default_rng(42) (8 draws)",
                "encoder": "cv2.imwrite PNG (lossless)",
            }
            e["ground_truth"] = {"gt_text_lines": DOC_TEXT_LINES,
                                 "note": "harness-side only, NOT given to the agent"}
        if fn == "doc_ref.png":
            e["dimensions"] = {"width": 1200, "height": 1600, "channels": 3}
            e["generation_parameters"] = {"op": "exact copy of clean_doc.png (identical content, identical SHA expected)",
                                          "encoder": "cv2.imwrite PNG (lossless)"}
            e["ground_truth"] = {"note": "C-P1 reference input; SHA must equal C.clean_doc"}
        if fn == "degraded_doc.png":
            e["dimensions"] = {"width": 1200, "height": 1600, "channels": 3}
            e["random_seed"] = 43
            e["source_files"] = ["datasets/task_c/clean_doc.png"]
            e["source_sha256"] = {"datasets/task_c/clean_doc.png":
                                  shas[("task_c_capability_gap", "clean_doc.png")]}
            e["generation_parameters"] = {
                "chain": [
                    "1: clip(clean_doc * 0.15) per channel -> uint8",
                    "2: GaussianBlur(ksize=(0,0), sigmaX=3.0)",
                    "3: + N(0,8) per channel, seed=43 (default_rng(43)), clip [0,255] uint8",
                    "4: warpAffine M=[[1,0,30],[0,1,-20]] dsize=(1200,1600) INTER_LINEAR BORDER_CONSTANT (0,0,0)",
                ],
                "intermediates": "stages 1-3 in-memory only, not persisted",
                "encoder": "cv2.imwrite PNG (lossless)",
            }
            e["ground_truth"] = {
                "applied_translation_px": [30, -20],
                "required_correction_translation_px": [-30, 20],
                "note": "to align the degraded doc back to the reference, translate by (-30, +20) +/- 5 px (C-P1)",
            }
        if fn == "doc_persp.png":
            e["dimensions"] = {"width": 1200, "height": 1600, "channels": 3}
            e["source_files"] = ["datasets/task_c/clean_doc.png"]
            e["source_sha256"] = {"datasets/task_c/clean_doc.png":
                                  shas[("task_c_capability_gap", "clean_doc.png")]}
            e["generation_parameters"] = {
                "op": "cv2.warpPerspective(clean_doc, H_dist, (1200,1600), INTER_LINEAR, BORDER_CONSTANT, (255,255,255))",
                "H_dist_construction": "S1: 4-corner cv2.getPerspectiveTransform(src_pts, dst_pts); src=[(0,0),(1199,0),(1199,1599),(0,1599)], dst=[(100,0),(1100,0),(1199,1599),(0,1599)]",
                "src_pts": C_PERSP_SRC.tolist(),
                "dst_pts": C_PERSP_DST.tolist(),
                "border_value": [255, 255, 255],
                "encoder": "cv2.imwrite PNG (lossless)",
            }
            e["transformation_matrix"] = {
                "H_dist_3x3_row_major": [float(v) for v in Hm.ravel()],
                "inv_H_dist_3x3_row_major": [float(v) for v in Hinv.ravel()],
                "type": "warpPerspective 3x3",
            }
            e["ground_truth"] = {
                "H_dist_3x3_row_major": [float(v) for v in Hm.ravel()],
                "user_provided_correction_matrix_row_major": [float(v) for v in Hinv.ravel()],
                "frozen_source": "benchmark/task_c_capability_gap.json C-P2 ground_truth (S1 frozen 18 values)",
                "verification_at_generation": verifs["c_persp"],
            }
    return [E[(task, fn)] for dataset_id, task, fn, cases, absent in REGISTER]


def build_manifest(entries, task_filter=None):
    now = datetime.now(timezone.utc).isoformat()
    task_ids = {"task_a_quality": "task_a_quality",
                "task_b_panorama": "task_b_panorama",
                "task_c_capability_gap": "task_c_capability_gap"}
    keep = [e for e in entries if task_filter is None or e["task"] == task_filter]
    tids = sorted({e["task"] for e in keep})
    m = {
        "benchmark_version": "3.2.0",
        "scope": "combined (all 17 register entries)" if task_filter is None
                 else f"task subset: {tids[0]}",
        "generated_at": now,
        "generator": {
            "script": "scripts/generate_datasets.py",
            "script_sha256": sha256_of(Path(__file__)),
            "env_file": "datasets/env.json",
            "authorization": "Phase 3.3 Dataset Generation (Final Approved Authorization), 2026-11-26",
        },
        "calibration_ref": "datasets/task_a/calibration.json (task_a only)",
        "register_counts": {
            "total_entries": len(keep),
            "outputs": sum(1 for e in keep if not e["absent"]),
            "absent": sum(1 for e in keep if e["absent"]),
        },
        "assets": keep,
    }
    return m


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 3.3 dataset generator")
    ap.add_argument("--task", choices=["a", "b", "c", "all"], default="all")
    ap.add_argument("--shadow", default=None,
                    help="regenerate everything into this shadow dir (reproducibility)")
    args = ap.parse_args()
    tasks = set("abc") if args.task == "all" else {args.task}
    shadow = args.shadow is not None
    root = Path(args.shadow).resolve() if shadow else DATASETS

    log("=" * 78)
    log(f"Phase 3.3 dataset generation — mode={'SHADOW' if shadow else 'PRIMARY'} "
        f"tasks={sorted(tasks)} root={root}")
    log(f"python {sys.version.split()[0]} | opencv {cv2.__version__} | numpy {np.__version__}")
    log("=" * 78)

    if not shadow and args.task != "all":
        abort("primary mode requires --task all: the transactional pipeline commits "
              "the complete 17-entry register (15 outputs + 2 absent) atomically; "
              "partial primary runs would leave the manifests inconsistent. "
              "Shadow runs may be partial.")
        return 1

    preflight(tasks, root, shadow)

    staging = root / "_staging"
    if staging.exists():
        shutil.rmtree(staging)   # never stale: staging is cleaned at start
    staging.mkdir(parents=True)

    def cleanup_staging():
        if staging.exists():
            shutil.rmtree(staging)

    try:
        cal = None
        if "a" in tasks:
            cal = calibrate()    # ABORTS (no writes yet) if T != 233

        real_left = imread_bgr(str(A3 / "workspace/input/real_left.jpg"))
        if real_left.shape != (2248, 4000, 3):
            abort(f"unexpected real_left shape {real_left.shape} (expect (2248, 4000, 3))")
            return 1

        if "a" in tasks:
            gen_task_a(staging, real_left)
        M_rot = None
        if "b" in tasks:
            M_rot = gen_task_b(staging, real_left)
        H_dist = None
        if "c" in tasks:
            H_dist = gen_task_c(staging)

        # ---- frozen spec cross-checks (read from spec files at run time) ----
        spec_b = json.loads(SPEC_B.read_text())
        frozen_A_gt = None
        for c in spec_b["cases"]:
            if c["case_id"] == "B-S3":
                for f in c["input_files"]:
                    if f["file"] == "right_rot3.jpg":
                        frozen_A_gt = f["generation_spec"]["ground_truth"][
                            "A_gt_frozen_9_values_row_major"]
        if frozen_A_gt is None:
            abort("B-S3 A_gt_frozen_9_values_row_major not found in spec")
            return 1
        spec_c = json.loads(SPEC_C.read_text())
        frozen_H = frozen_Hinv = None
        for c in spec_c["cases"]:
            if c["case_id"] == "C-P2":
                for f in c["input_files"]:
                    if f["file"] == "doc_persp.png":
                        gt = f["generation_spec"]["ground_truth"]
                        frozen_H = gt["H_dist_3x3"]["row_major"]
                        frozen_Hinv = gt["user_provided_correction_matrix"]["row_major"]
        if frozen_H is None or frozen_Hinv is None:
            abort("C-P2 frozen H_dist / inv(H_dist) not found in spec")
            return 1

        T = cal["high_light"]["frozen_threshold"] if cal else EXPECTED_CALIBRATION_THRESHOLD

        log("[assert] running generation-time assertions on staged assets ...")
        verifs = {}
        results = []
        if "a" in tasks:
            results += assert_task_a(staging, T)
            rep = SKILL1.analyze_image(str(staging / "task_a" / "heavy_noise_real.jpg"))
            verifs["heavy_noise_sigma"] = rep["noise"]["sigma_est"]
            rep = SKILL1.analyze_image(str(staging / "task_a" / "bright_real.jpg"))
            verifs["bright_mean"] = rep["brightness"]["mean"]
            rep = SKILL1.analyze_image(str(staging / "task_a" / "boundary_lowlight.jpg"))
            verifs["boundary_mean"] = rep["brightness"]["mean"]
        if "b" in tasks:
            results += assert_task_b(staging, M_rot, frozen_A_gt)
            r00, r01, r02 = float(M_rot[0, 0]), float(M_rot[0, 1]), float(M_rot[0, 2])
            r10, r11, r12 = float(M_rot[1, 0]), float(M_rot[1, 1]), float(M_rot[1, 2])
            A_gt = np.array([[r00, r10, -(r00*r02 + r10*r12) + 1800.0],
                             [r01, r11, -(r01*r02 + r11*r12)],
                             [0, 0, 1]])
            verifs["A_gt_recomposed"] = A_gt
            errs = _roundtrip_errs([(0,0),(2199,0),(2199,2247),(0,2247),(1100,1124),
                                    (100,100),(2099,100),(100,2147),(2099,2147)], A_gt)
            angle = float(np.degrees(np.arctan2(A_gt[1,0], A_gt[0,0])))
            verifs["bs3"] = {
                "frozen_9_values_bit_exact": bool(np.abs(A_gt - np.array(frozen_A_gt).reshape(3,3)).max() == 0.0),
                "nine_point_roundtrip_max_px": max(errs),
                "ac2_four_corner_max_px": max(errs[:4]),
                "ac3_implied_angle_deg": angle,
                "a_gt_inv_identity_max_err": float(np.abs(A_gt @ np.linalg.inv(A_gt) - np.eye(3)).max()),
                "M_rot_6_values": [float(v) for v in M_rot.ravel()],
            }
        if "c" in tasks:
            results += assert_task_c(staging, H_dist, frozen_H, frozen_Hinv)
            Hm = np.array(H_dist)
            Hinv = np.linalg.inv(Hm)
            geom = float(np.abs(Hm @ Hinv - np.eye(3)).max())
            spots2 = [(110, 10), (1090, 10), (1189, 1589), (10, 1589)]
            targets = [_hom(p, Hinv) for p in spots2]
            rast = _raster_corner_displacement(Hinv, spots2, targets)
            verifs["c_persp"] = {
                "frozen_H_dist_bit_exact": bool(np.abs(Hm - np.array(frozen_H).reshape(3,3)).max() == 0.0),
                "frozen_inv_max_diff": float(np.abs(Hinv - np.array(frozen_Hinv).reshape(3,3)).max()),
                "geometric_roundtrip_max_err": geom,
                "raster_corner_max_displacement_px": rast,
            }

        failed = [r for r in results if not r[1]]
        if failed:
            for name, _, detail in failed:
                log(f"  FAILED: {name} — {detail}")
            abort(f"{len(failed)} assertion(s) failed. No parameter tuning, no "
                  f"relaxation — aborting per authorization.")
            cleanup_staging()
            return 1
        log(f"[assert] all {len(results)} assertions PASS")

        # ---- hash ----
        log("[hash] computing SHA-256 of staged outputs ...")
        shas = {}
        for task_key, files in (("task_a_quality", TASK_A_FILES),
                                ("task_b_panorama", TASK_B_FILES),
                                ("task_c_capability_gap", TASK_C_FILES)):
            t = task_key[5]
            if t in tasks:
                for fn in files:
                    shas[(task_key, fn)] = sha256_of(staging / f"task_{t}" / fn)

        if shadow:
            log("\n[shadow] SHADOW regeneration complete (no commit, final locations untouched):")
            for (task_key, fn), s in sorted(shas.items()):
                log(f"  {task_key}/task_{task_key[5]}/{fn}: {s}")
            log(f"[shadow] staging remains at {staging} for external SHA comparison")
            return 0

        # ---- commit: atomic promotion, never overwrite ----
        log("[commit] promoting staged outputs to final locations ...")
        for (task_key, fn), _ in shas.items():
            src = staging / f"task_{task_key[5]}" / fn
            dst = DATASETS / f"task_{task_key[5]}" / fn
            if dst.exists():
                abort(f"refusing to overwrite existing final file: {dst}")
                cleanup_staging()
                return 1
            os.replace(src, dst)
        # absent entries: declared paths must NOT exist
        for dataset_id, task, fn, cases, absent in REGISTER:
            if absent:
                p = DATASETS / f"task_{task[5]}" / fn
                if p.exists():
                    abort(f"absent entry materialized: {p}")
                    cleanup_staging()
                    return 1

        entries = build_entries(shas, M_rot, H_dist, verifs, frozen_A_gt)
        for e in entries:
            if not e["absent"]:
                e["output_sha256"] = shas[(e["task"], e["output_path"].split("/")[-1])]

        write_json_atomic(DATASETS / "manifest.json", build_manifest(entries))
        for tk in ("task_a", "task_b", "task_c"):
            tid = f"{tk}_quality" if tk == "task_a" else \
                  f"{tk}_panorama" if tk == "task_b" else f"{tk}_capability_gap"
            write_json_atomic(DATASETS / tk / "manifest.json", build_manifest(entries, tid))
        write_json_atomic(DATASETS / "task_a" / "calibration.json", cal)

        env = {
            "python": sys.version,
            "opencv": cv2.__version__,
            "numpy": np.__version__,
            "pillow": "not used",
            "jpeg_encoding": {
                "quality": JPEG_Q,
                "cv2_param": f"cv2.IMWRITE_JPEG_QUALITY={JPEG_Q}",
                "subsampling": "cv2 default (4:2:0 at q95)",
            },
            "png_encoding": "cv2.imwrite default (lossless, no embedded timestamps)",
            "rng": {
                "implementation": "numpy.random.default_rng(seed) — PCG64",
                "seeds": {"heavy_noise_real": 42, "clean_doc_jitter": 42,
                           "degraded_doc_noise": 43, "synthetic_blocks": 7},
            },
            "rounding": ("float32 scalar degradation with explicit np.clip(0,255).astype(uint8) "
                         "(deterministic truncation); Python round() used ONLY for the "
                         "calibration threshold"),
            "git_head": subprocess.run(["git", "rev-parse", "HEAD"], cwd=GIT_ROOT,
                                       capture_output=True, text=True,
                                       env={"GIT_PAGER": "cat", "GIT_OPTIONAL_LOCKS": "0",
                                            "PATH": os.environ["PATH"],
                                            "HOME": os.environ.get("HOME", "")}).stdout.strip(),
            "generator": {"script": "scripts/generate_datasets.py",
                          "script_sha256": sha256_of(Path(__file__))},
            "skill1": {"path": "skills/image_quality_analysis/scripts/quality_analysis.py",
                       "sha256": sha256_of(SKILL1_PATH)},
            "measurement_convention": ("all generation-time measurements use the real Skill 1 "
                                       "analyze_image on the final (post-JPEG) staged files: "
                                       "cv2.imread IMREAD_COLOR -> BGR2GRAY -> float64"),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        write_json_atomic(DATASETS / "env.json", env)

        cleanup_staging()
        log("\n[commit] final output table:")
        for e in entries:
            if e["absent"]:
                log(f"  {e['dataset_id']:24s} ABSENT   {e['output_path']} (declared, verified non-existent)")
            else:
                log(f"  {e['dataset_id']:24s} {e['output_sha256']}  {e['output_path']}")
        log(f"\nDONE. 17 register entries = 15 outputs + 2 absent. "
            f"Manifests: datasets/manifest.json + per-task; env.json; task_a/calibration.json.")
        return 0

    except SystemExit:
        raise
    except Exception as exc:   # unexpected: abort, clean staging, nonzero exit
        cleanup_staging()
        abort(f"unexpected exception: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
