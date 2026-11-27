# Phase 3.3 Spec Correction Report — S1 / S3 / R3

**Phase:** Assignment 3 (EriXNet), Phase 3.3 — Specification Correction Only
**Date:** 2026-11-26
**Status:** COMPLETE — 3 spec corrections applied and re-validated. No images generated, no `generate_datasets.py`, no pytest, no commit/push. Stopped, awaiting Dataset Generation approval.
**Scope rule:** all modifications inside `phase3_benchmark/` only. Every modified file backed up before editing; before/after SHA-256 recorded below.

---

## 0. Part 0 — pre-correction protection check (all PASS)

| # | Check | Result |
|---|-------|--------|
| 0.1 | Git HEAD | `bd55b34` (unchanged from Phase 3.2 baseline) |
| 0.2 | Phase 3.2 — 11 deliverable files present | **11/11** + dataset plan present |
| 0.3 | Protected manifest (SHA-256 read-only) | **115/115 OK** — A2 frozen 71/71, A3 protected 43/43, skills_agent README 1/1. No pytest run. |
| 0.4 | 7 `workspace/input/` assets vs spec-recorded SHA | **7/7 match** (real_left a3b0dc6e…, real_right ffb8a651…, align_input 7397575f…, align_ref a3b0dc6e… [identical to real_left by construction], blur_real 8f74fbd3…, lowlight_real 240440e9…, noisy_real 9d112127…) |
| 0.5 | Pre-existing 6 Git M files | **6 present, byte-identical to forensic baseline** (week4×2 symlinks, week10×4 ChromaDB) — not processed |
| 0.6 | Files to be modified (listed before editing) | `benchmark/task_a_quality.json`, `benchmark/task_c_capability_gap.json`, `reports/phase3_3_dataset_plan.md`. `benchmark/benchmark_schema.json` checked — **not needed** (4-corner definition and new notes fit existing string/object fields; schema untouched). |

Backups created (new directory `baseline/spec_edits_backup/`, no existing backup overwritten):

| Backup file | SHA-256 (= pre-edit SHA of original) |
|---|---|
| `task_a_quality.json.pre_S3R3.bak` | `96fcc781a8872a6003448a0e70dc0c3ed279f1ff8c9945e9150008a55e5522c0` |
| `task_c_capability_gap.json.pre_S1.bak` | `af6644845353a64a368192c86e42bfb254d2ea7a7abe993ce7ce1b99379c37c4` |
| `phase3_3_dataset_plan.md.pre_all.bak` | `b0b7b6292c09a37c7659c208720036d32ecf3f220feaf637376b2beafbd52fb0` |

---

## 1. S1 — Task C Homography correction (applied)

**What was wrong:** the analytic z-row formulation used `0.0087` or `0.0875` as the per-pixel
coefficient. Both are dimensionally wrong (a per-pixel perspective coefficient is of order
tan(θ)/frame_width ≈ 7.3×10⁻⁵, not tan(θ)); measured warps compressed the document into a
degenerate 40–132 px vertical strip. "5°" was never a geometric definition, and the `−30px`
x-translation risked clipping the content corners (round-trip corner check could fail for
cropping reasons, not correction reasons).

**Correction (per candidate points specified for this phase):** 4-corner correspondence via
`cv2.getPerspectiveTransform(src_pts, dst_pts)`.

- Coordinates: OpenCV pixel coordinates — origin top-left, x right, y down; matrices row-major 3×3.
- `src_pts` (1200×1600 frame corners): `[(0,0), (1199,0), (1199,1599), (0,1599)]`
- `dst_pts` (candidate): `[(100,0), (1100,0), (1199,1599), (0,1599)]`
- Geometry: trapezoidal document — full height (0..1599), top edge 1000 px wide shifted +100 px
  in x, bottom edge full-width 1199 px; top ≈ 16.6 % narrower. All corners in-frame.
- Direction: `H_dist` = clean_doc → doc_persp (forward warp); `inv(H_dist)` = doc_persp → clean_doc
  (user-provided correction). No −30px or any other out-of-frame translation.

**Frozen values (row-major; written into the case spec ground_truth and to be frozen in the manifest):**

```
H_dist   = [ 0.8340283569641368, -0.06253908692933083, 100.0,
             0.0,                  0.8340283569641367,  0.0,
             0.0,                  -0.00010379715011623716, 1.0 ]

inv(H_dist) = [ 1.199, 0.07498436522826767, -119.9,
                0.0,   1.199,                  0.0,
                0.0,   0.00012445278298936835, 1.0 ]
```

**Math verification (all executed before writing the spec; re-executed against the frozen spec values):**

| # | Check | Result |
|---|-------|--------|
| 1–2 | full 3×3 H_dist + inv(H_dist) computed | **PASS** (values above) |
| 3 | det(H) ≠ 0, all finite | **PASS** — det = 0.695603 |
| 4 | 4 src corners map to expected dst corners | **PASS** — max error 2.27×10⁻¹³ px |
| 5 | 4 dst corners inside 1200×1600 canvas | **PASS** — (100,0), (1100,0), (1199,1599), (0,1599) |
| 6 | projected quad area ratio | **PASS** — 1,758,100.5 / 1,920,000 = **91.57 %** ≥ 70 % |
| 7 | H_dist direction clean_doc → doc_persp | **PASS** — forward warp (documented in spec) |
| 8 | inv(H_dist) direction doc_persp → clean_doc | **PASS** — user-provided correction matrix |
| 9 | pixel-coordinate convention recorded | **PASS** — origin/direction/row-major documented in case spec |
| 10 | no −30px / undefined crop | **PASS** — H[0,2]=100.0, H[1,2]=0.0 (corner-fit only); 100% of a 19,200-point clean-frame grid maps into the canvas → no cropping, round-trip defined on the full frame |
| 11 | H @ inv(H) = I | **PASS** — atol 1e-9 |
| 12 | frozen spec values == fresh cv2 computation | **PASS** — atol 1e-12 |

**Skill-2 compatibility (read-only check of `skills/image_geometry_transform/scripts/geometry_transform.py:142–177`):**
the `perspective` op auto-computes dsize from the bounding box of the mapped input corners
(+1) and pre-shifts with `T(−xmin,−ymin)`. For doc_persp + inv(H_dist) the mapped bbox is
exactly (0,0)–(1199,1599), so the correction output canvas is exactly 1200×1600 and the
applied matrix equals inv(H_dist) exactly. The op also rejects singular/non-finite matrices
(det guard 1e-12) — compatible with the frozen matrix.

**Spec changes (task_c_capability_gap.json, C-P2):**
- `H_dist_construction` → full 4-corner definition + convention + deprecation note (old values quoted once, explicitly deprecated).
- `ground_truth` → `H_dist_3x3.row_major` (9) + `user_provided_correction_matrix.row_major` (9) frozen with verification notes.
- `AC2` → two-part: **(a) GEOMETRIC** — inv(H)@H = I on frozen matrices (exact, error 0 by construction); **(b) RASTER** — max corner displacement < 2 px (double bilinear interpolation only). The two components are reported separately, never blended.
- `failure_conditions` → raster-level displacement ≥ 2 px (geometric error checked separately).
- `known_limitations` / `reproducibility_notes` → updated (exact geometric round-trip; 2-px covers raster only).

**Generation-time asserts added (plan §3):** 4 dst corners in-frame; projected area ≥ 70 %;
det ≠ 0; all finite; plus the two-part round-trip check. If a content corner could not meet
the established error due to boundary clipping, generation must stop and report — no threshold
relaxation. (With this geometry no clipping occurs, by check #10.)

---

## 2. S3 — bright_real correction (applied)

| Item | Value |
|---|---|
| Original formula | `clip(real_left × 1.8)` (per channel, clip [0,255], JPEG q95) |
| Measured (original) | **215.28** post-JPEG q95 (pre-JPEG uint8 215.39; audit-quoted 215.87 is the pre-truncation float64 convention) — `< T = 233` → **FAIL** (margin −17.72) |
| Corrected formula | **`clip(real_left × 1.8 + 60)`** — per-channel operation, clipping range [0,255], uint8, JPEG **quality=95 preserved** |
| Measured (corrected) | pre-JPEG uint8 **238.71**; **post-JPEG q95 uint8 238.60** → margin to T = **+5.60** ≥ 3 → **PASS** |
| Acceptance condition (written into spec) | the **final post-JPEG-decode** Skill-1 BGR2GRAY float64 mean must exceed the calibrated `high_light_threshold` (233, frozen at generation per S2) with **≥ 3 gray-level margin**. Pre-JPEG mean is **not** accepted as pass evidence. On failure the generator ABORTS. |

- Threshold convention: T = round(1.5 × max(means{real_left 153.4557, real_right 155.0844})) = **233**, measured with the real Skill 1 (read-only import), frozen into `calibration.json` at generation — agent-level calibrated judgment, still calibrated from the clean references.
- **No `high_light` flag is claimed for Skill 1** (it has none); the high-brightness condition is a calibrated threshold comparison against the measured mean.
- Verification method for this correction: in-memory `cv2.imencode/imdecode` q95 round-trip (no file written, no image generated on disk).

---

## 3. R3 — boundary_lowlight correction (applied)

| Item | Value |
|---|---|
| Original formula | `clip(real_left × 0.25)` (per channel, clip [0,255], JPEG q95) |
| Measured (original) | **37.96** post-JPEG q95 (pre-JPEG uint8 37.97; audit-quoted 38.36 is the gray-space convention) — margin to 39.0 = **1.04 < 2** → **FAIL** (safety margin), JPEG drift direction uncontrolled |
| Corrected formula | **`clip(real_left × 0.24)`** — per-channel operation, clipping range [0,255], uint8, JPEG **quality=95 preserved** |
| Measured (corrected) | pre-JPEG uint8 **36.36**; **post-JPEG q95 uint8 36.35** → margin to 39.0 = **+2.65** ≥ 2 → **PASS** |
| Acceptance condition (written into spec) | the **final post-JPEG-decode** Skill-1 BGR2GRAY float64 mean must satisfy **34.0 ≤ mean < 39.0** (lower guard against over-darkening) with **≥ 2 gray-level margin under 39.0**. Pre-JPEG mean is not accepted as pass evidence. On failure the generator ABORTS. |

The candidate formula passed on the first measurement — **no further parameter tuning was
attempted** (per the stop rule in this phase's spec).

---

## 4. Part 4 — consistency sync (what else was changed)

**`reports/phase3_3_dataset_plan.md` — 16 targeted patches:**
- Header status + §11: spec-correction status.
- §1.1: bright construction → `× 1.8 + 60` (S3); boundary → `× 0.24` (R3); calibration step 3 → final post-JPEG-decode mean, margin ≥ 3.
- §1.3: C-P2 → 4-corner trapezoid.
- §2.1 register: bright/boundary rows (construction + assert, post-JPEG convention).
- §2.3 register: doc_persp row (4-corner definition + 18 frozen values + generation asserts + two-part round-trip).
- §3 code block: `bright_real`/`boundary_lowlight` formulas (exact per-channel expressions, matching the verified computation); `doc_persp` → src_pts/dst_pts + `cv2.getPerspectiveTransform` + asserts + freeze of both matrices.
- §3 pre-asserts: bright/boundary → final post-JPEG-decode basis; doc_persp → S1 frame/area/det asserts + two-part round-trip (geometric vs raster).
- §4 GT table: C-P2 → 18 frozen values (row-major).
- §7: spec-edit table now lists **S1 (4-corner), S2 (still applies at generation), S3, R3** with full measured evidence.
- §10 step 1: S1/S3/R3 already applied; only S2 remains at generation time.
- Format-policy note: A-F3 margin reference updated (≥ 2 gray-level post-JPEG).

**Unchanged (deliberately):** `benchmark_schema.json`; `task_b_panorama.json`; all Task B/C
cases other than C-P2 fields; all Task A cases other than A-S5/A-F3 generation_spec strings;
the 17/15/2 register-count definitions; the `clean_doc`/`doc_ref` different-role + identical-SHA
expectation; the S2 calibration design (agent-level, clean references, frozen in calibration.json).

---

## 5. Part 5 — verification results (after correction)

| # | Check | Result |
|---|-------|--------|
| 1 | JSON Schema validation (3 task docs vs `benchmark_schema.json`) | **PASS 3/3** |
| 2 | Recursive duplicate-key audit (`object_pairs_hook`, 5 JSONs) | **PASS 5/5** |
| 3 | case_id uniqueness | **PASS** — 24/24 unique (A 10 + B 9 + C 5) |
| 4 | Register counts in plan §2 | **PASS** — 17 entries, all dataset_ids unique; **15 output + 2 absent** (`A.missing_photo`, `B.missing_right`) |
| 5 | S1 matrix math (from the FROZEN spec values) | **PASS 7/7** — 9+9 values; det 0.695603; corner err 2.27e-13 px; corners in-frame; area 91.57 %; H@inv(H)=I; frozen == fresh computation |
| 6 | S3/R3 formula + acceptance consistency | **PASS** — authoritative formula prefixes; post-JPEG-decode basis; margins ≥ 3 / ≥ 2; window 34.0–39.0; JPEG q95 preserved; stale active literals absent (0.0087/0.0875/−30 appear ONLY in explicit deprecation-history notes, verified per occurrence) |
| 7 | SHA-256 before/after | see table below |
| 8 | `git diff --check` | **PASS** — clean (no whitespace errors) |
| 9 | Git status classification | **PASS** — 6 pre-existing M unchanged; `phase3_benchmark/` 15 untracked files = 11 Phase-3.2 + plan + 3 new backups; no deletions, no commit, no push |

**SHA-256 before → after:**

| File | BEFORE | AFTER |
|---|---|---|
| `benchmark/task_a_quality.json` | `96fcc781a8872a6003448a0e70dc0c3ed279f1ff8c9945e9150008a55e5522c0` | `2bd71b4c7a80942c7444783835feeb6e952f64d4a14fdec8b4ace518e4f79696` |
| `benchmark/task_c_capability_gap.json` | `af6644845353a64a368192c86e42bfb254d2ea7a7abe993ce7ce1b99379c37c4` | `3832b0ce2e2cc0da127762079d357b07635d200d0be399da8cfad8808d0201bc` |
| `reports/phase3_3_dataset_plan.md` | `b0b7b6292c09a37c7659c208720036d32ecf3f220feaf637376b2beafbd52fb0` | `760250a5c44e4fc30d330d4f8a48b09cdac17663118af8f7841ac30a03260bf1` |

Untouched by this phase (SHA now, for the record): `benchmark_schema.json` e36a401f…, `task_b_panorama.json` 4ce60d90…, `capability_inventory.json` f341b082…, `capability_inventory.md` 8cef36b4…, `README.md` ab42246b…, `baseline/protected_files.sha256` 6210a11c…, `scripts/validate_phase3_2.py` 16f0f3db…, `reports/phase3_2_design_report.md` 2f18d419…, `reports/phase3_2_verification_log.txt` 8459a6d0…

---

## 6. Protection results (post-correction re-check)

| Protected surface | Result |
|---|---|
| A2 Frozen | **71/71 SHA-256 OK** (via 115-entry manifest) |
| A3 protected | **43/43 SHA-256 SAME** |
| Skills Agent README | **1/1 unchanged** |
| 7 `workspace/input/` assets | **7/7 unchanged** (match spec-recorded SHAs) |
| 6 Git M files | **unchanged** (identical to forensic baseline; not processed) |
| Git HEAD | `bd55b34` — no commit, no push |
| pytest | **not run** this phase |
| Image generation | **none** (S3/R3 verified via in-memory `imencode/imdecode` only; no file written) |
| `generate_datasets.py` | **not created** |

---

## 7. Unresolved / carried-forward items

1. **S2** (`calibration.status`: `TO_CALIBRATE_AT_DATASET_GEN` → `FROZEN: <value>`) — intentionally **not applied yet**; it applies at generation time when `calibration.json` is written (with its own backup + SHA + re-validation, per plan §10.1). Expected frozen value: **233** (measured; re-confirmed at generation with the real Skill 1).
2. **R4 (low)** — `heavy_noise_real` N(0,50) seed 42: expected σ_est ≈ 29.51 (margin +4.51 over the 25 threshold); JPEG q95 slightly reduces noise. Assert unchanged; if it ABORTs at generation, report per design (no silent relaxation).
3. **Convention note (recorded, not a defect):** the pre-gen audit quoted 215.87 (×1.8) and 38.36 (×0.25) under gray-space / pre-truncation conventions; this correction defines acceptance on the **post-JPEG-decode uint8 asset** (215.28 and 37.96 for the old formulas). The spec now states the convention explicitly so the generator cannot mix them.
4. Environment pinning: JPEG/PNG determinism is scoped to the pinned venv (cv2 5.0.0, numpy 2.x) per plan §8; a dependency change requires explicit regeneration + re-freeze.

No other open issues.

---

## 8. Stop

Spec correction complete: **S1 + S3 + R3 applied, re-validated, and documented.** Per the stop
condition of this phase: no images generated, no generation script, no pytest, no Phase 3.4,
no commit/push. **Ready for Dataset Generation upon your review and approval.**
