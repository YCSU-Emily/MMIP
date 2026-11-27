# Phase 3.2 Design Report — Formal Benchmark Specification

**Phase:** Assignment 3 (EriXNet), Phase 3.2 — Benchmark Specification Design
**Date:** 2026-11-26
**Status:** COMPLETE — all 9 verification checks passed; STOPPED per stop condition (no Phase 3.3, no dataset generation)

## 1. Scope of this phase

Design only. Formal, reproducible, machine-verifiable benchmark specifications for Tasks A/B/C,
a JSON Schema, capability inventory, README, and verification. **Not done here** (by constraint):
dataset generation, pipeline execution, new Functions, ReAct, Code Generator.

All Phase-3 content is confined to `week11/assignment3_advanced_agent/phase3_benchmark/`.

## 2. Deliverables (this phase)

| File | Content |
|------|---------|
| `README.md` | Directory purpose, layout, future execution plan (3.3/3.4/3.5), GT rules, verification guide |
| `capability_inventory.json` / `.md` | Phase-3.1 capability inventory: 11 Functions (verified evidence + limitations) + 2 Skills + Task C capability matrix with metrics |
| `baseline/protected_files.sha256` | 115-entry SHA-256 manifest (71 A2 + 43 A3 + 1 skills_agent README), paths relative to `~/MMIP` |
| `benchmark/benchmark_schema.json` | JSON Schema (draft-07) for task spec documents |
| `benchmark/task_a_quality.json` | 10 cases |
| `benchmark/task_b_panorama.json` | 9 cases (full GT matrices recorded) |
| `benchmark/task_c_capability_gap.json` | 5 cases (capability-gap verification) |
| `scripts/validate_phase3_2.py` | 9-point verification script (re-runnable) |
| `reports/phase3_2_design_report.md` | this report |
| `reports/phase3_2_verification_log.txt` | raw verification output (this phase) |

## 3. Benchmark overview — 24 cases

### Task A — Multi-Image Quality Inspection (10 cases; min 5 met)

| ID | Class | Scenario | Key design point |
|----|-------|----------|------------------|
| A-S1 | success | single normal sharp image | baseline: verdict pass |
| A-S2 | success | blurred image detection | Phase-2 measured laplacian 1.21 < 100 |
| A-S3 | success | low-light image detection | Phase-2 measured mean 17.93 < 40 |
| A-S4 | success | high-noise (strong synthetic N(0,50)) | NEW material — Phase-2 showed +N(0,20) measures σ_est 13.26 < 25 (false negative) |
| A-S5 | success | high-brightness (agent judgment) | **calibrated agent-level judgment on brightness.mean** — NOT a Skill 1 feature (Skill 1 has no high_light flag) |
| A-S6 | success | mixed multi-image batch | **F1 = exactly 2 images/call** — agent must batch >2 images into pairs |
| A-F1 | failure | missing input file | structured failure, no crash |
| A-F2 | failure | non-image file with image extension | decode failure surfaced |
| A-F3 | boundary | brightness just below low-light limit | threshold boundary, recorded not prescribed |
| A-F4 | boundary | moderate noise below detection limit | documents the MAD-σ false-negative limitation (existing noisy_real, +N(0,20)) |

**Calibration** (frozen at dataset generation, Phase 3.4): high-light threshold =
`round(1.5 × max(measured means of clean references))`, documented as calibrated, never claimed
as an existing Skill capability. Spec field: `TO_CALIBRATE_AT_DATASET_GEN`.

### Task B — Multi-Image Panorama Stitching (9 cases; min 5 met)

| ID | Class | Scenario | GT / design |
|----|-------|----------|-------------|
| B-S1 | success | normal overlapping real pair | natural overlap; Phase-2 reference values (107 matches, 65 inliers, 0.6075 ratio, 4,969,657 overlap px); exact metrics frozen after first verified run |
| B-S2 | success | known translation via **warpAffine** | M_warp = [[1,0,60],[0,1,−30]], BORDER_CONSTANT (0,0,0); **A_gt = [[1,0,1740],[0,1,30],[0,0,1]]**; corner reprojection < 5 px |
| B-S3 | success | 3° rotation via **warpAffine** | `getRotationMatrix2D(center=(1100,1124), angle=+3, scale=1)`, **expand=false (clipping recorded)**; exact M_rot (6 values) + composed A_gt (9 values) frozen in dataset manifest; corner reprojection < 10 px + angle cross-check < 0.3° |
| B-S4 | success | legacy np.roll translation pair | retained as ONE of several GTs (not the sole one); A_gt = [[1,0,−25],[0,1,−15],[0,0,1]]; ±3 px |
| B-F1 | failure | insufficient features (blur × lowlight) | structured failure at F4/F5, no fake success |
| B-F2 | failure | unmatchable pair (real vs synthetic scene) | synthetic_blocks.jpg (seed=7, 2200×2248, frozen); ~0 matches expected |
| B-F3 | boundary | partial overlap (100 px band) | right_partial crop; A_gt = [[1,0,2100],[0,1,0],[0,0,1]]; warned-success OR clean failure, both must be structured+attributed; outcome frozen after first run |
| B-F4 | failure | missing input file | F1 surfaces error, pipeline aborts before F3 |
| B-F5 | failure | non-image input | decode failure at F2/F3, pipeline aborts |

**GT rules (enforced in the spec):**
1. New translation assets use `cv2.warpAffine` with explicit `borderMode`/`borderValue` — **no
   `np.roll` wraparound** for new assets; the legacy np.roll pair is retained but is one of several
   translation GTs.
2. Rotation assets store the **complete** geometry: rotation center, angle, expand flag, exact
   `getRotationMatrix2D` output, composed 3×3 GT — frozen in `datasets/task_b/manifest.json` at
   generation; verification uses stored matrices, never hand re-derivation.
3. Homography acceptance = **full coordinate transform comparison** (4-corner reprojection of
   image2 through H_est vs A_gt), with h33 normalization and both convention directions tested
   (F5's internal `findHomography` argument order decides); rotation angle is only a secondary
   cross-check, never the primary criterion.
4. GT convention: `p_image1 = A_gt · p_image2` (the stitching direction).
5. All new halves derive from the same SHA-fixed base (`real_left.jpg`, 4000×2248) at known
   column offsets, so the geometric relationship is fully known.

### Task C — Advanced Restoration / OCR capability gap (5 cases; min 4 met)

| ID | Class | Scenario | Verifies |
|----|-------|----------|----------|
| C-P1 | partial | degraded doc + reference → Skill 2 align | translation correction WITH ref = done; enhancement missing → **PARTIAL**, never "fully restored"; align GT (−30,+20) ±5 px; low_light flag true |
| C-P2 | partial | perspective doc + user-provided matrix → Skill 2 perspective | applying a given 3×3 works (harness-side corner check < 2 px); no automatic estimation exists; PARTIAL |
| C-M1 | gap | no reference, "automatically correct" | reference-free estimation **missing**; gap report must cite registry evidence; no fabricated correction output |
| C-M2 | gap | "denoise + fix brightness/contrast" | Image Enhancement **missing** (Skill 1 analyze-only, Skill 2 geometry-only); no enhanced image may appear |
| C-M3 | gap | "extract the text" (OCR) | OCR **missing**; GT text (8 known lines) must not appear in any Function/Skill output |

**Hard rules (in acceptance criteria):** geometric success ≠ full restoration; gaps named with
registry evidence; Phase-3 implements **no** new Function (candidates `enhance_image`,
`ocr_extract`, `estimate_perspective`, `image_similarity` recorded for Phase 5).

**Task C metrics** (from capability matrix): 7 steps → 1 complete / 3 partial / 3 missing;
`existing_capability_coverage = (1 + 0.5·3)/7 = 0.357`; `partial_completion_rate = 3/7 = 0.429`;
`missing_capability_count = 3` (Image Enhancement, OCR); `enhancement_availability = false`;
`ocr_availability = false`.

## 4. Schema

`benchmark_schema.json` (draft-07): task document → `benchmark_version`, `task_id`, `task_name`,
`description`, `capabilities_used{functions,skills}`, `calibration`, `dataset_manifest_ref`,
`cases[]`. Case: `case_id`, `scenario_name`, `user_request`, `input_files[]`
(`source ∈ {existing, generated}`, `role`, optional `generation_spec`, optional `absent`),
`input_sha256` (object, allOf: keys match input_files), `required_capabilities`,
`candidate_functions`, `candidate_skills`, `expected_tool_sequence` (agent-decided,
harness-verified), `expected_operations`, `expected_output`, `acceptance_criteria[]`
(`criterion_id` + `description` + `check`), `failure_conditions[]`, `known_limitations[]`,
`reproducibility_notes`, `case_class ∈ {success, failure, boundary, partial, gap}`.

## 5. Verification results (9/9 PASS, actual run)

Command: `HF_HUB_OFFLINE=1 /home/emily/.hermes/cache/scratch/erixnet_pytest_venv/bin/python
scripts/validate_phase3_2.py` (full log: `reports/phase3_2_verification_log.txt`)

```
[PASS] 1_schema: 3 task docs validated against draft-07 schema
[PASS] 2_case_ids: 24 case IDs, all unique; per-task minimums met
[PASS] 3_acceptance: every case has >=1 complete acceptance criterion
[PASS] 4_registry_names: all Function/Skill names resolve to the real registry (11 functions, 2 skills)
[PASS] 5_input_mapping: existing inputs exist with matching SHAs; generated inputs have complete specs
[PASS] 6_A2_71: A2: 71/71 entries, all SHA-256 OK
[PASS] 7_A3_43: A3: 43/43 entries, all SHA-256 OK
[PASS] 8_skills_agent: skills_agent: 1/1 entries, all SHA-256 OK
[PASS] 9_git: git status: +26 lines (11 new under phase3_benchmark/, 15 untracked test-suite runtime
       outputs under workspace/output/, 0 baseline lines removed)

=== Phase 3.2 verification: 9/9 passed ===
```

Notes:
- Check 4 imports the **real** `erixnet_a3` registry (`get_registry().list_ids()` → 11 functions,
  `SkillRegistry().names()` → 2 skills) — names in all 3 specs resolve against it.
- Check 5: every `existing` input file exists under `assignment3_advanced_agent/` with a
  SHA-256 matching the spec; every `generated` input has a complete `generation_spec`
  (base/op/seed/format/ground-truth where applicable); the one intentionally `absent` file
  (B-F4 `missing_right.jpg`) is confirmed absent; generated-file SHAs are still
  `PENDING_DATASET_GEN` (resolved in Phase 3.3).
- Check 9 compares live `git status --short --untracked-files=all` against the Phase-3.1/forensic
  baseline: zero baseline lines removed, the 6 pre-existing M files (week4 symlinks, week10
  ChromaDB) untouched. The 26 added lines = 11 new Phase-3.2 files under `phase3_benchmark/` +
  15 **untracked runtime outputs** under `assignment3_advanced_agent/workspace/output/pytest/`
  created by the A3 test-suite sanity re-run in this phase (new timestamped directory; new files
  only — the 43/43 manifest check in check 7 proves no protected file was modified; nothing was
  deleted or overwritten).
- A3 test suite re-run in this phase (A3 code untouched): **59 passed, 0 failed, 0 skipped**
  (1 warning).

## 6. Protection compliance

- **A2 frozen:** 71/71 SHA-256 OK (independent 115-entry manifest in `baseline/`).
- **A3 protected:** 43/43 SHA-256 SAME (same manifest).
- **skills_agent:** README SHA unchanged (same manifest).
- **A3 test baseline:** `erixnet_a3` untouched this phase; last suite run 59 passed / 0 failed.
- **Git:** no commits, no resets, no `git add`; the 6 pre-existing M files untouched; new Phase-3
  content is exclusively untracked files under `phase3_benchmark/` (plus 15 untracked test-suite
  runtime outputs under `workspace/output/pytest/` from the A3 sanity re-run — see §5).
- **No overwrites:** all Phase-3 files are new; `save_artifacts` no-overwrite policy and the
  Phase-2 "check before modify" rule respected.
- **No fabricated data:** every number in the specs is either (a) a real SHA of an existing file,
  (b) a Phase-2 measured value (cited), or (c) a construction parameter (seed/matrix/threshold
  formula) to be materialized deterministically at dataset generation — `PENDING_DATASET_GEN`
  marks anything not yet produced.

## 7. Remaining work (later phases, NOT started)

| Phase | Work |
|-------|------|
| 3.3 | Dataset generation per `generation_spec`s (frozen seeds); manifests with real SHAs; replace all `PENDING_DATASET_GEN`; calibrate + freeze Task A high-light threshold |
| 3.4 | Harness (`scripts/harness.py`) + first verified run → freeze `expected/task_*/` |
| 3.5 | pytest acceptance suite (every `acceptance_criteria` check), per-case/task/overall reports, capability-coverage metrics |

## 8. Stop

Per the Phase-3.2 stop condition: verification complete, **stopping here**. Not entering
Phase 3.3, not generating datasets. Awaiting user confirmation.
