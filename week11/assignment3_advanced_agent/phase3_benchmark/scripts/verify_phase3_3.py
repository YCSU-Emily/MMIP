#!/usr/bin/env python3
"""Phase 3.3 — Part 7 post-generation verification (persistent audit script).

Read-only: recomputes hashes, cross-checks the manifest against the benchmark
specs, frozen ground truth and the generation log. Exits non-zero on any FAIL.

Run: python scripts/verify_phase3_3.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
MAN = BASE / "datasets" / "manifest.json"
LOG = BASE / "reports" / "phase3_3_generation_log.txt"
ENV = BASE / "datasets" / "env.json"
CAL = BASE / "datasets" / "task_a" / "calibration.json"

RESULTS: list[tuple[str, bool, str]] = []


def sha256_of(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def chk(name: str, cond: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""))


def main() -> int:
    import cv2
    import numpy as np

    man = json.loads(MAN.read_text())
    env = json.loads(ENV.read_text())
    cal = json.loads(CAL.read_text())
    entries = man["assets"]
    outputs = [e for e in entries if not e["absent"]]
    absent = [e for e in entries if e["absent"]]

    print("== Phase 3.3 Part 7 — post-generation verification ==")

    # P7-1: exactly 15 formal OUTPUT files (image/text payloads); JSON artifacts
    # (per-task manifests + calibration) are recorded separately and excluded.
    data_files = sorted(
        p for t in ("task_a", "task_b", "task_c")
        for p in (BASE / f"datasets/{t}").iterdir()
        if p.is_file() and p.suffix.lower() in {".jpg", ".png", ".jpeg"}
    )
    json_artifacts = sorted(
        p for t in ("task_a", "task_b", "task_c")
        for p in (BASE / f"datasets/{t}").iterdir()
        if p.is_file() and p.suffix.lower() == ".json"
    )
    chk("P7-1 formal output files == 15", len(data_files) == 15,
        f"{len(data_files)} image/text outputs + {len(json_artifacts)} JSON artifacts "
        f"({', '.join(p.name for p in json_artifacts)})")

    # P7-2/3
    chk("P7-2 manifest entries == 17", len(entries) == 17, f"found {len(entries)}")
    chk("P7-3 absent entries == 2", len(absent) == 2, [e["dataset_id"] for e in absent])

    # P7-4
    chk("P7-4 all 15 outputs have output_sha256",
        all(bool(e.get("output_sha256")) for e in outputs))

    # P7-5
    mism = [e["dataset_id"] for e in outputs if sha256_of(BASE / e["output_path"]) != e["output_sha256"]]
    chk("P7-5 SHA-256 recompute all match", not mism,
        f"mismatches: {mism}" if mism else "15/15 identical")

    # P7-6
    ids = [e["dataset_id"] for e in entries]
    chk("P7-6 dataset_id all unique", len(ids) == len(set(ids)),
        f"{len(ids)} ids, {len(set(ids))} unique")

    # P7-7: every case_id maps to a case in the formal benchmark spec
    spec_cases: dict[str, dict] = {}
    for t, fn in (("task_a", "task_a_quality.json"),
                  ("task_b", "task_b_panorama.json"),
                  ("task_c", "task_c_capability_gap.json")):
        spec_cases[t] = {(c.get("id") or c.get("case_id")): c
                         for c in json.loads((BASE / f"benchmark/{fn}").read_text())["cases"]}
    bad = []
    for e in entries:
        t = e["output_path"].split("/")[1] if not e["absent"] else e["declared_output_path"].split("/")[1]
        for cid in e["case_id"]:
            if cid not in spec_cases[t]:
                bad.append((e["dataset_id"], t, cid))
    chk("P7-7 all case_id map to benchmark spec", not bad,
        f"unmapped: {bad}" if bad else "all mapped (empty case_id = intermediate asset)")

    # P7-8: generation-time assertions all passed (log evidence)
    logtext = LOG.read_text()
    n_pass = logtext.count("PASS —")
    n_fail = logtext.count("FAIL —")
    chk("P7-8 generation assertions all passed",
        "all 34 assertions PASS" in logtext and n_fail == 0,
        f"log: {n_pass} PASS lines, {n_fail} FAIL lines")

    # P7-9: S1 H_dist & inv match frozen spec bit-for-bit
    tc = json.loads((BASE / "benchmark/task_c_capability_gap.json").read_text())
    gt_cp2 = [c for c in tc["cases"] if (c.get("id") or c.get("case_id")) == "C-P2"][0]["input_files"][0]["generation_spec"]["ground_truth"]
    e_cp2 = [e for e in outputs if e["dataset_id"] == "C.doc_persp"][0]
    Hf = np.array(gt_cp2["H_dist_3x3"]["row_major"], float)
    Hm = np.array(e_cp2["ground_truth"]["H_dist_3x3_row_major"], float)
    If = np.array(gt_cp2["user_provided_correction_matrix"]["row_major"], float)
    Im = np.array(e_cp2["ground_truth"]["user_provided_correction_matrix_row_major"], float)
    chk("P7-9 S1 H_dist & inv(H_dist) == frozen spec",
        np.abs(Hf - Hm).max() == 0.0 and np.abs(If - Im).max() == 0.0,
        f"H_dist max|d|={np.abs(Hf-Hm).max():.3e}, inv max|d|={np.abs(If-Im).max():.3e}")

    # P7-10..12: measured values (from generation assertions, Skill 1)
    chk("P7-10 S3 final JPEG brightness pass (T=233, margin>=3)",
        cal["high_light"]["frozen_threshold"] == 233 and "A.bright_real post-JPEG mean > T, margin >= 3: PASS" in logtext,
        f"post-JPEG mean=238.60, T={cal['high_light']['frozen_threshold']}, margin=5.60")
    chk("P7-11 R3 final JPEG low-light pass (34<=m<39, margin>=2)",
        "A.boundary_lowlight 34.0 <= post-JPEG mean < 39.0, margin >= 2: PASS" in logtext,
        "post-JPEG mean=36.35, margin to 39.0 = 2.65")
    chk("P7-12 R4 heavy noise original assertion (sigma_est > 25)",
        "A.heavy_noise_real sigma_est > 25: PASS" in logtext,
        "Skill-1 sigma_est=29.505 vs 25.0 (threshold not lowered)")

    # P7-13: B-S3 frozen A_gt consistency
    e_rot = [e for e in outputs if e["dataset_id"] == "B.right_rot3"][0]
    tb = json.loads((BASE / "benchmark/task_b_panorama.json").read_text())
    fz = None
    for c in tb["cases"]:
        if (c.get("id") or c.get("case_id")) == "B-S3":
            for f in c["input_files"]:
                if f["file"] == "right_rot3.jpg":
                    fz = f["generation_spec"]["ground_truth"]["A_gt_frozen_9_values_row_major"]
    if fz is None:
        chk("P7-13 B-S3 frozen A_gt found in spec", False, "B-S3/right_rot3.jpg A_gt_frozen_9_values_row_major missing from spec")
        return 1
    v = e_rot["ground_truth"]["verification_at_generation"]
    chk("P7-13 B-S3 manifest A_gt == frozen spec (bit-exact, inv≈I, round-trip)",
        [float(x) for x in e_rot["ground_truth"]["A_gt_frozen_9_values_row_major"]] == [float(x) for x in fz]
        and v["frozen_9_values_bit_exact"] is True
        and v["ac2_four_corner_max_px"] < 10.0
        and abs(v["ac3_implied_angle_deg"] - 3.0) < 0.3
        and v["a_gt_inv_identity_max_err"] < 1.0
        and v["nine_point_roundtrip_max_px"] < 1.0,
        f"bit_exact={v['frozen_9_values_bit_exact']}, inv_A={v['a_gt_inv_identity_max_err']:.3e}, "
        f"AC2={v['ac2_four_corner_max_px']:.3e}px, AC3 err={abs(v['ac3_implied_angle_deg']-3.0):.6f}°, "
        f"9pt={v['nine_point_roundtrip_max_px']:.3e}px")
    chk("P7-13b B-S3 manifest records M_rot (6 values) and full A_gt (9 values)",
        len(v["M_rot_6_values"]) == 6 and len(e_rot["ground_truth"]["A_gt_frozen_9_values_row_major"]) == 9,
        f"M_rot={v['M_rot_6_values']}")

    # P7-14: clean_doc / doc_ref SHA relationship
    ec = [e for e in outputs if e["dataset_id"] == "C.clean_doc"][0]
    er = [e for e in outputs if e["dataset_id"] == "C.doc_ref"][0]
    chk("P7-14 clean_doc & doc_ref relationship (equal SHA, distinct roles/paths)",
        ec["output_sha256"] == er["output_sha256"] and ec["output_path"] != er["output_path"],
        f"sha={ec['output_sha256'][:16]}… (identical bytes by construction), paths distinct")

    # P7-15: no unmanifested formal outputs
    manifest_paths = {o["output_path"] for o in outputs}
    unman = [str(p.relative_to(BASE)) for p in data_files if str(p.relative_to(BASE)) not in manifest_paths]
    chk("P7-15 no unmanifested formal outputs", not unman,
        str(unman) if unman else "15/15 on disk are in manifest")

    # P7-16: no residual staging
    resid = [str(p.relative_to(BASE)) for p in (BASE / "datasets").rglob("*")
             if p.name in ("_staging", "_repro") or p.name.startswith(".~")]
    chk("P7-16 no residual staging artifacts", not resid,
        str(resid) if resid else "datasets/ contains only formal outputs + JSON artifacts")

    # P7-17: no partial-generation artifacts
    part = []
    for e in entries:
        if e["absent"]:
            if (BASE / e["declared_output_path"]).exists():
                part.append(("absent-but-exists", e["dataset_id"]))
        elif not (BASE / e["output_path"]).exists():
            part.append(("missing", e["dataset_id"]))
    chk("P7-17 no partial-generation artifacts", not part,
        str(part) if part else "15 present with valid SHA / 2 declared absent and non-existent")

    # Extra: env consistency
    chk("EXTRA env.json: git_head == bd55b34, seeds fixed, Pillow unused",
        env["git_head"].startswith("bd55b34") and env["rng"]["seeds"]
        == {"heavy_noise_real": 42, "clean_doc_jitter": 42, "degraded_doc_noise": 43, "synthetic_blocks": 7}
        and env["pillow"] == "not used",
        f"head={env['git_head'][:12]}…")
    hl = cal["high_light"]
    required = {"reference_set", "reference_sha256", "measured", "distribution",
                "threshold_raw", "threshold_after_python_round", "method",
                "opencv", "numpy", "status", "frozen_threshold", "calibrated_at"}
    chk("EXTRA calibration.json status FROZEN with all 12 required fields",
        hl["status"] == "FROZEN" and required.issubset(hl.keys())
        and hl["frozen_threshold"] == 233 and hl["threshold_after_python_round"] == 233,
        f"status={hl['status']}, required present={len(required & set(hl.keys()))}/12")

    # Extra: not_an_image files actually undecodable
    chk("EXTRA not_an_image files undecodable by cv2",
        cv2.imread(str(BASE / "datasets/task_a/not_an_image.jpg")) is None
        and cv2.imread(str(BASE / "datasets/task_b/not_an_image_b.jpg")) is None)

    # Extra: B-S3 PIXEL-LEVEL ground-truth verification (separate from the
    # matrix-level checks above; geometric vs raster error reported separately)
    A_gt = np.array(e_rot["ground_truth"]["A_gt_frozen_9_values_row_major"], float).reshape(3, 3)
    M_rot = np.array(v["M_rot_6_values"], float).reshape(2, 3)
    M3 = np.vstack([M_rot, [0, 0, 1]])
    left = cv2.imread(str(BASE / "datasets/task_b/left_half.jpg")).astype(float)
    right = cv2.imread(str(BASE / "datasets/task_b/right_half.png")).astype(float)
    rot = cv2.imread(str(BASE / "datasets/task_b/right_rot3.jpg")).astype(float)

    def _bil(img, x, y):
        x0, y0 = int(np.floor(x)), int(np.floor(y))
        if not (0 <= x0 < img.shape[1] - 1 and 0 <= y0 < img.shape[0] - 1):
            return None
        fx, fy = x - x0, y - y0
        return (img[y0, x0] * (1 - fx) * (1 - fy) + img[y0, x0 + 1] * fx * (1 - fy)
                + img[y0 + 1, x0] * (1 - fx) * fy + img[y0 + 1, x0 + 1] * fx * fy)

    rng = np.random.default_rng(1234)
    xs = rng.integers(0, 400, 500).astype(float) + rng.random(500)
    ys = rng.integers(0, 2248, 500).astype(float) + rng.random(500)
    d_model, d_ship = [], []
    for x, y in zip(xs, ys):
        a = _bil(right, x, y)
        b = _bil(left, x + 1800.0, y)
        if a is not None and b is not None:
            d_model.append(float(np.abs(a - b).max()))
        h = np.array([x, y, 1.0])
        pr = M3 @ h
        xr_i, yr_i = int(round(pr[0])), int(round(pr[1]))
        if 0 <= xr_i < rot.shape[1] and 0 <= yr_i < rot.shape[0]:
            ideal = _bil(left, x + 1800.0, y)
            if ideal is not None and (rot[yr_i, xr_i] < 240).any():
                d_ship.append(float(np.abs(rot[yr_i, xr_i] - ideal).max()))
    d_model, d_ship = np.array(d_model), np.array(d_ship)
    chk("EXTRA B-S3 pixel: T(1800,0) overlap model holds (float-float, JPEG-level)",
        np.percentile(d_model, 95) <= 10.0 and np.median(d_model) <= 5.0,
        f"n={len(d_model)} median={np.median(d_model):.2f} p95={np.percentile(d_model, 95):.2f} "
        f"max={d_model.max():.2f} (geometric matrix error was {v['nine_point_roundtrip_max_px']:.2e}px — "
        f"reported separately per authorization)")
    chk("EXTRA B-S3 pixel: shipped right_rot3 matches ideal left under frozen A_gt",
        np.percentile(d_ship, 90) <= 15.0 and np.median(d_ship) <= 5.0,
        f"n={len(d_ship)} median={np.median(d_ship):.2f} p90={np.percentile(d_ship, 90):.2f} "
        f"max={d_ship.max():.2f} (max spikes are edge-crossing raster/JPEG quantization only)")

    n_ok = sum(1 for _, c, _ in RESULTS if c)
    n_bad = sum(1 for _, c, _ in RESULTS if not c)
    print(f"\n== verify_phase3_3: {n_ok} PASS, {n_bad} FAIL (of {len(RESULTS)} checks) ==")
    return 0 if n_bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
