#!/usr/bin/env python3
"""Explicit evidence generation script — P1-B.1.

Updates the FORMAL evidence file
``evidence/function_execution_evidence.json``.

AUTHORIZATION (P1-B.1):
* This script may be run ONLY by an explicit human action.
* It is NEVER called by pytest (it lives in scripts/, not tests/).
* Default mode is DRY-RUN: it executes the real vision pipeline,
  builds + validates the candidate JSON, shows before/after SHAs and
  writes the candidate to workspace/output/evidence_update/<run_id>/,
  but does NOT touch the formal evidence.
* The formal evidence is updated ONLY with an explicit ``--apply``
  flag (the user's explicit confirmation).
* Newly generated timing data is explicitly labeled as coming from
  THIS run (generated_at / source / run_id) — never presented as the
  historical Phase 2 original data.
* Every run appends a log line (ts, run_id, mode, before/after SHA)
  to evidence/p1b1_audit/update_log.txt (append-only, additive).

Exit codes: 0 = ok (dry-run or applied), 1 = validation failure,
2 = pipeline execution failure.
"""

import argparse
import datetime
import hashlib
import json
import os
import sys
import time
from pathlib import Path

A3 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(A3))

from erixnet_a3.function_registry import FunctionRegistry  # noqa: E402

INPUT = A3 / "workspace" / "input"
FORMAL = A3 / "evidence" / "function_execution_evidence.json"
AUDIT_DIR = A3 / "evidence" / "p1b1_audit"
UPDATE_LOG = AUDIT_DIR / "update_log.txt"
OUTPUT_ROOT = A3 / "workspace" / "output" / "evidence_update"

# required fields: name -> accepted python type(s)
REQUIRED_FIELDS = {
    "generated_at": str,
    "source": str,
    "run_id": str,
    "acquire": list,
    "inspect": dict,
    "keypoints": dict,
    "match_good_count": int,
    "homography_inliers": int,
    "stitch_overlap_pixels": (int, type(None)),
    "evaluate_quality_pass": bool,
    "save_artifacts_saved_files": list,
    "durations_s": dict,
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def log_line(msg: str) -> None:
    line = "%s %s" % (datetime.datetime.now().isoformat(), msg)
    print(line)
    UPDATE_LOG.open("a", encoding="utf-8").write(line + "\n")


def run_pipeline(run_id: str) -> dict:
    """Execute the 8 vision functions end-to-end (real execution).

    Returns the candidate summary dict. Raises on any pipeline step
    that is not status=ok — the formal evidence must never receive a
    candidate built from a failed run.
    """
    left = INPUT / "real_left.jpg"
    right = INPUT / "real_right.jpg"
    for p in (left, right):
        if not p.is_file():
            raise SystemExit(2)
    out_dir = OUTPUT_ROOT / run_id
    (out_dir / "acquired").mkdir(parents=True, exist_ok=True)

    reg = FunctionRegistry()
    acq = reg.call("acquire_photo_pair",
                   {"sources": [str(left), str(right)],
                    "output_dir": str(out_dir / "acquired")})
    if acq["status"] != "ok":
        raise SystemExit("acquire_photo_pair failed: %s" % acq["error"])
    paths = [r["file_path"] for r in acq["result"]["images"]]
    pl, pr = paths[0], paths[1]

    ins = reg.call("inspect_image", {"image": pl})
    if ins["status"] != "ok":
        raise SystemExit("inspect_image failed: %s" % ins["error"])
    kp1 = reg.call("detect_keypoints", {"image": pl})
    kp2 = reg.call("detect_keypoints", {"image": pr})
    if kp1["status"] != "ok" or kp2["status"] != "ok":
        raise SystemExit("detect_keypoints failed")
    mat = reg.call("match_features",
                   {"descriptors1": kp1["result"]["descriptors"],
                    "descriptors2": kp2["result"]["descriptors"]})
    if mat["status"] != "ok":
        raise SystemExit("match_features failed")
    hom = reg.call("estimate_homography",
                   {"keypoints1": kp1["result"]["keypoints"],
                    "keypoints2": kp2["result"]["keypoints"],
                    "good_matches": mat["result"]["good_matches"]})
    if hom["status"] != "ok":
        raise SystemExit("estimate_homography failed: %s" % hom["error"])
    st = reg.call("stitch_images",
                  {"image1": pl, "image2": pr,
                   "homography": hom["result"]["homography_matrix"]})
    if st["status"] != "ok":
        raise SystemExit("stitch_images failed: %s" % st["error"])
    ev = reg.call("evaluate_stitch",
                  {"stitch_result": st["result"],
                   "homography_result": hom["result"],
                   "matching_result": mat["result"]})
    if ev["status"] != "ok":
        raise SystemExit("evaluate_stitch failed: %s" % ev["error"])
    sv = reg.call("save_artifacts",
                  {"panorama": st["result"], "image1": pl, "image2": pr,
                   "output_dir": str(out_dir / "artifacts"),
                   "prefix": "evidence_update"})
    if sv["status"] != "ok":
        raise SystemExit("save_artifacts failed: %s" % sv["error"])

    return {
        # explicit provenance: THIS run's data, never historical
        "generated_at": datetime.datetime.now().isoformat(),
        "source": "scripts/update_function_execution_evidence.py",
        "run_id": run_id,
        "note": "Regenerated by explicit manual execution of the "
                "evidence update script. durations_s and file paths "
                "belong to THIS run, not to the original Phase 2 run.",
        "acquire": acq["result"]["images"],
        "inspect": ins["result"]["summary"],
        "keypoints": {"left": kp1["result"]["keypoint_count"],
                      "right": kp2["result"]["keypoint_count"]},
        "match_good_count": mat["result"]["good_match_count"],
        "homography_inliers": hom["result"]["inlier_count"],
        "stitch_overlap_pixels": st["result"].get("overlap_pixels"),
        "evaluate_quality_pass": ev["result"]["quality_pass"],
        "save_artifacts_saved_files": sv["result"].get("saved_files"),
        "durations_s": {"acquire": acq["duration_s"],
                        "stitch": st["duration_s"]},
    }


def validate_candidate(candidate: dict) -> list:
    """Schema validation: required fields present with right types."""
    errors = []
    for name, types in REQUIRED_FIELDS.items():
        if name not in candidate:
            errors.append("missing required field %r" % name)
            continue
        v = candidate[name]
        try:
            ok = isinstance(v, types)
        except TypeError:
            ok = False
        if not ok:
            errors.append("field %r has wrong type %s (expected %s)"
                          % (name, type(v).__name__,
                             tuple(t.__name__ for t in types)
                             if isinstance(types, tuple) else types.__name__))
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(
        description=(__doc__ or "").splitlines()[0]
        or "Explicit evidence generation script (P1-B.1).")
    ap.add_argument("--apply", action="store_true",
                    help="explicit confirmation: actually update the "
                         "FORMAL evidence file. Default is dry-run.")
    args = ap.parse_args()

    run_id = time.strftime("%Y%m%d_%H%M%S") + "_" + os.urandom(2).hex()
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    before_sha = sha256_file(FORMAL) if FORMAL.is_file() else None
    log_line("run_id=%s mode=%s before_sha=%s"
             % (run_id, "apply" if args.apply else "dry-run",
                before_sha or "<absent>"))

    # 1) real pipeline execution -> candidate
    try:
        candidate = run_pipeline(run_id)
    except SystemExit as e:
        log_line("run_id=%s ABORT: pipeline failure: %s" % (run_id, e))
        return 2

    # 2) validation (schema + required fields) BEFORE any write
    errs = validate_candidate(candidate)
    if errs:
        for e in errs:
            print("VALIDATION ERROR: %s" % e)
        log_line("run_id=%s ABORT: validation failed (%d errors); "
                 "formal evidence untouched" % (run_id, len(errs)))
        return 1

    cand_text = json.dumps(candidate, ensure_ascii=False, indent=2)
    cand_sha = hashlib.sha256(cand_text.encode("utf-8")).hexdigest()

    # 3) show before/candidate
    print("== candidate generated (validated) ==")
    print("run_id:          %s" % run_id)
    print("formal before:   %s" % (before_sha or "<absent>"))
    print("candidate sha256: %s" % cand_sha)
    print(json.dumps({k: candidate[k] for k in
                      ("keypoints", "match_good_count", "homography_inliers",
                       "stitch_overlap_pixels", "evaluate_quality_pass",
                       "durations_s")}, ensure_ascii=False, indent=2))

    out_dir = OUTPUT_ROOT / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    cand_path = out_dir / "candidate.json"
    cand_path.write_text(cand_text, encoding="utf-8")
    print("candidate saved: %s" % cand_path)

    if not args.apply:
        log_line("run_id=%s DRY-RUN complete: candidate sha=%s; "
                 "formal evidence NOT modified" % (run_id, cand_sha))
        print("DRY-RUN: formal evidence NOT modified. Re-run with "
              "--apply after explicit confirmation to update it.")
        return 0

    # 4) explicit apply: update formal evidence + record after SHA
    FORMAL.write_text(cand_text, encoding="utf-8")
    after_sha = sha256_file(FORMAL)
    log_line("run_id=%s APPLIED: before_sha=%s after_sha=%s"
             % (run_id, before_sha or "<absent>", after_sha))
    print("FORMAL evidence updated. before=%s after=%s"
          % (before_sha, after_sha))
    return 0


if __name__ == "__main__":
    sys.exit(main())
