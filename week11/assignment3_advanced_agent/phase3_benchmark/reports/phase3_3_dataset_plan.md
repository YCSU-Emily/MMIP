# Phase 3.3 Plan — Reproducible Dataset Engineering

**Phase:** Assignment 3 (EriXNet), Phase 3.3 — Dataset Generation Plan
**Date:** 2026-11-26
**Status:** PLAN COMPLETE. Spec corrections **S1/S3/R3/B3 applied 2026-11-26** (spec-correction phase; evidence in `phase3_3_spec_correction_report.md` + `phase3_3_bs3_ground_truth_audit.md` + `phase3_3_b3_spec_correction_report.md`). No images generated. Stopped, awaiting Dataset Generation approval.

**Scope rule:** all dataset work lives in `phase3_benchmark/datasets/` (and the two generator/
manifest scripts in `phase3_benchmark/scripts/`). Nothing outside this directory is modified.
No new packages. No source-image downloads — every asset derives from the 7 existing
`workspace/input/` assets (SHA-verified) or from deterministic synthetic construction.

---

## 0. Phase 3.2 final integrity check results (read-only, this session)

| Check | Result |
|-------|--------|
| A1 — duplicate-key audit (`object_pairs_hook`, recursive) on all 5 JSONs | **PASS** — no duplicates anywhere |
| A1 — B-F2: no duplicate `op`; op = "white canvas 2200x2248…"; seed=7; JPG quality=95; no `1200x1324? NO` draft residue | **PASS** (all 5 sub-checks) |
| A2 — git baseline vs now | **PASS** — 0 baseline lines removed; 11 new `phase3_benchmark/` files; 15 untracked A3 test runtime outputs under `workspace/output/` (kept, untouched); 6 pre-existing M files identical to baseline (week4×2 symlinks, week10×4 ChromaDB — not processed) |
| A3 — A2 frozen | **71/71 SHA-256 OK** |
| A3 — A3 protected | **43/43 SHA-256 SAME** |
| A3 — skills_agent README | **1/1 SHA unchanged** |
| A3 — A3 pytest NOT re-run this session (avoids more runtime outputs) | complied |

---

## 1. B1 — Dataset generation strategy

### 1.1 Task A (10 cases → 4 generated + 5 existing assets)

| B1 item | Realization |
|---------|-------------|
| clean reference | existing `real_left.jpg` / `real_right.jpg` (the calibration reference set per task-level `calibration.reference_set`) — no new asset needed |
| GaussianBlur | existing `blur_real.jpg` (A-S2; Phase-2 measured laplacian 1.21) |
| low brightness | existing `lowlight_real.jpg` (A-S3; mean 17.93) |
| high brightness | NEW `bright_real.jpg` = `clip(real_left × 1.8 + 60)` per channel (A-S5; **S3 correction**) |
| N(0,50) high noise | NEW `heavy_noise_real.jpg` = `real_left + N(0,50)`, seed 42 (A-S4) |
| noisy_real N(0,20) boundary | existing `noisy_real.jpg` (A-F4; measured σ_est 13.26 < 25 = documented false negative) |
| threshold boundary samples | NEW `boundary_lowlight.jpg` = `clip(real_left × 0.24)` per channel (A-F3; **R3 correction**; final post-JPEG mean ≈ 36.35 < 39.0) + A-F4 (existing) |
| mixed-quality group | A-S6 reuses existing real_left/blur_real/lowlight_real + NEW heavy_noise_real |

Calibration (Task A, frozen at generation):
1. Measure `brightness.mean` of {real_left, real_right} with the **real Skill 1** (read-only import of `skills/image_quality_analysis/scripts/quality_analysis.py::analyze_image` — a generation-time pre-check, NOT a benchmark call).
2. `high_light_threshold = round(1.5 × max(measured_means))` → freeze into `datasets/task_a/calibration.json` with the full distribution (per-ref mean, min, max).
3. Generate `bright_real.jpg`, then assert the **final post-JPEG-decode** Skill-1 `brightness.mean > high_light_threshold` with a margin of ≥ 3 gray levels (**S3** — pre-JPEG mean is NOT accepted as pass evidence); **on mismatch the generator ABORTS** (spec stop condition — no silent re-parameterization, no shipping a non-triggering asset).
4. Update `task_a_quality.json` `calibration.status` from `TO_CALIBRATE_AT_DATASET_GEN` to `FROZEN: <value>` (our own spec file; see §7 spec-edit policy).

### 1.2 Task B (9 cases → 7 generated (1 intermediate) + 6 existing assets)

| B1 item | Realization |
|---------|-------------|
| normal overlap | existing `real_left.jpg` × `real_right.jpg` (B-S1) |
| warpAffine translation | NEW `right_shifted.jpg` (B-S2) |
| ±3° rotation | NEW `right_rot3.jpg`, +3.0° (B-S3) |
| partial overlap | NEW `right_partial.jpg`, 100 px band (B-F3) |
| low-feature pair | existing `blur_real.jpg` × `lowlight_real.jpg` (B-F1) |
| no-match pair | NEW `synthetic_blocks.jpg`, seed 7 (B-F2) |
| abnormal inputs | NEW `not_an_image_b.jpg` (B-F5); `missing_right.jpg` intentionally absent (B-F4); existing `align_input.jpg`/`align_ref.jpg` legacy np.roll GT (B-S4) |

All B halves derive from the same SHA-fixed base `real_left.jpg` (4000×2248) at known column
offsets, so every geometric relationship is fully known (see §4 GT definitions).

### 1.3 Task C (5 cases → 4 generated assets, 0 existing)

| B1 item | Realization |
|---------|-------------|
| clean document reference | NEW `clean_doc.png` (GT, harness-side only) + NEW `doc_ref.png` (identical, given to agent as C-P1 reference) |
| low-light degradation | C-P1 chain stage 1: `× 0.15` per channel |
| blur degradation | C-P1 chain stage 2: `GaussianBlur(sigmaX=3, ksize=0)` |
| Gaussian noise | C-P1 chain stage 3: `+ N(0, σ=8)`, seed 43 |
| geometric displacement | C-P1 chain stage 4: `warpAffine` translation (30, −20); C-P2: `warpPerspective` 4-corner trapezoid (**S1 correction**; user-provided matrix case) |
| OCR-required sample | `degraded_doc.png` with known GT text (8 lines frozen in manifest) |
| enhancement-required sample | same `degraded_doc.png` (dark + grainy) |

**Format policy (B3):** Ground Truth and intermediates are **PNG** (`clean_doc`, `doc_ref`,
`degraded_doc`, `doc_persp`, intermediate `right_half`). Test inputs follow the Phase-3.2 spec
formats: Task A/B photographic inputs **JPG q95** (spec-designed margins already guard against
JPEG drift, e.g. A-F3 requires a ≥ 2-gray-level post-JPEG margin (R3); Task B GT tolerances 5/10 px absorb sub-pixel
JPG feature jitter). JPEG encoding parameters are recorded in `env.json` (§6).

---

## 2. B2 — Asset register (complete, per-asset fields per §6 schema)

### 2.1 Task A — `datasets/task_a/`

| dataset_id | case_id | output | construction (full params §3) | GT / assert |
|------------|---------|--------|-------------------------------|-------------|
| `A.heavy_noise_real` | [A-S4, A-S6] | `heavy_noise_real.jpg` 4000×2248×3 JPG q95 | real_left + N(0,50)/channel, seed 42 | assert Skill-1 `sigma_est > 25` |
| `A.bright_real` | [A-S5] | `bright_real.jpg` 4000×2248×3 JPG q95 | `clip(real_left × 1.8 + 60)` per channel (**S3**) | assert **final post-JPEG-decode** Skill-1 `mean > threshold`, margin ≥ 3 gray levels (calibration.json) |
| `A.boundary_lowlight` | [A-F3] | `boundary_lowlight.jpg` 4000×2248×3 JPG q95 | `clip(real_left × 0.24)` per channel (**R3**) | assert **final post-JPEG-decode** Skill-1 `34.0 ≤ mean < 39.0`, margin to 39.0 ≥ 2 gray levels (post-JPEG ≈ 36.35) |
| `A.not_an_image` | [A-F2] | `not_an_image.jpg` (text) | JSON text `{"note": "not an image"}` with .jpg extension | decodes as failure (no assert needed) |
| `A.missing_photo` | [A-F1] | absent | `do_not_create` | manifest entry `absent: true`, `output_sha256: null` |

Existing (SHA-pinned, not regenerated): `real_left.jpg` (a3b0dc6e…), `real_right.jpg`
(ffb8a651…, also A-S5 negative control), `blur_real.jpg` (8f74fbd3…), `lowlight_real.jpg`
(240440e9…), `noisy_real.jpg` (A-F4 boundary, Phase-2 σ_est 13.26).

### 2.2 Task B — `datasets/task_b/`

| dataset_id | case_id | output | construction (full params §3) | GT |
|------------|---------|--------|-------------------------------|-----|
| `B.left_half` | [B-S2, B-S3, B-F3, B-F4, B-F5] | `left_half.jpg` 2200×2248 JPG q95 | crop `real_left[:, 0:2200]` | (defines image1 frame) |
| `B.right_half` (INTERMEDIATE, not a test input) | [] | `right_half.png` 2200×2248 PNG | crop `real_left[:, 1800:4000]` | base for shifted/rot3/partial |
| `B.right_shifted` | [B-S2] | `right_shifted.jpg` 2200×2248 JPG q95 | `warpAffine(right_half, [[1,0,60],[0,1,-30]], (2200,2248), INTER_LINEAR, BORDER_CONSTANT, (0,0,0))` | `A_gt = [[1,0,1740],[0,1,30],[0,0,1]]`; corner err < 5 px |
| `B.right_rot3` | [B-S3] | `right_rot3.jpg` 2200×2248 JPG q95 | `M_rot = getRotationMatrix2D(center=(1100,1124), angle=+3.0, scale=1.0)`; `warpAffine(right_half, M_rot, (2200,2248), INTER_LINEAR, BORDER_CONSTANT, (0,0,0))`, **expand=false** (corner clipping recorded) | exact `M_rot` (6 values) + composed `A_gt` (9 values) frozen in manifest; corner err < 10 px; angle cross-check < 0.3° |
| `B.right_partial` | [B-F3] | `right_partial.jpg` 1900×2248 JPG q95 | `right_half[:, 300:]` | `A_gt = [[1,0,2100],[0,1,0],[0,0,1]]` |
| `B.synthetic_blocks` | [B-F2] | `synthetic_blocks.jpg` 2200×2248 JPG q95 | white canvas; 40 filled rectangles from 6 fixed RGB colors, positions/sizes via `np.random.default_rng(7)`; 3 rows Hershey text "SYNTHETIC BENCHMARK SCENE" | ~0 good matches expected |
| `B.not_an_image_b` | [B-F5] | `not_an_image_b.jpg` (text) | JSON text `{"note": "not an image (task B)"}` | decode failure |
| `B.missing_right` | [B-F4] | absent | `do_not_create` | `absent: true` |

Existing (SHA-pinned): `real_left.jpg`, `real_right.jpg`, `align_input.jpg` (7397575f…),
`align_ref.jpg`, `blur_real.jpg`, `lowlight_real.jpg`.

### 2.3 Task C — `datasets/task_c/`

| dataset_id | case_id | output | construction (full params §3) | GT |
|------------|---------|--------|-------------------------------|-----|
| `C.clean_doc` | [C-P1 (GT only), C-P2 (GT only)] | `clean_doc.png` 1200×1600 PNG | white canvas; 8 lines black text, Hershey simplex scaled ×2, line 1 "ERIXNET PHASE 3 BENCHMARK DOCUMENT", lines 2–8 fixed known phrases; layout via `default_rng(42)` | `gt_text_lines[8]` frozen in manifest (harness-side only, NOT given to agent) |
| `C.doc_ref` | [C-P1 (reference input)] | `doc_ref.png` 1200×1600 PNG | exact copy of `clean_doc.png` | identical content |
| `C.degraded_doc` | [C-P1 (primary), C-M1, C-M2, C-M3] | `degraded_doc.png` 1200×1600 PNG | deterministic chain on `clean_doc`: ① `× 0.15` per channel → ② `GaussianBlur(ksize=0, sigmaX=3)` → ③ `+ N(0,8)`/channel `default_rng(43)`, clip [0,255] → ④ `warpAffine(M=[[1,0,30],[0,1,-20]], (1200,1600), INTER_LINEAR, BORDER_CONSTANT, (0,0,0))` | alignment GT: required translation (input→ref) = **(−30, +20)** ±5 px; pre-diagnosis `low_light` expected true (mean ≈ 230×0.15 ≈ 34 < 40) |
| `C.doc_persp` | [C-P2 (primary)] | `doc_persp.png` 1200×1600 PNG | `warpPerspective(clean_doc, H_dist, (1200,1600), INTER_LINEAR, BORDER_CONSTANT, (255,255,255))` with **S1** `H_dist = cv2.getPerspectiveTransform(src_pts, dst_pts)`, src `[(0,0),(1199,0),(1199,1599),(0,1599)]` → dst `[(100,0),(1100,0],[1199,1599],[0,1599)]` (4-corner trapezoid; deprecated analytic z-row 0.0087/0.0875 removed — see §7) | frozen `H_dist` (9) + `inv(H_dist)` (9) — 18 values, row-major — in manifest and spec; generation asserts: 4 dst corners in-frame, projected area ≥ 70%, `det ≠ 0`; harness round-trip two-part: geometric error 0 (frozen-matrix identity) + raster corner displacement < 2 px |

Chain intermediates (stages ①–③) are **not persisted** — they are not inputs to any case and not
GT; only the final `degraded_doc.png` is written (documented decision, keeps the register minimal
and the SHA surface small).

---

## 3. B3 — Exact generation parameters (code-level, deterministic)

Environment: `/home/emily/.hermes/cache/scratch/erixnet_pytest_venv/bin/python` (3.11.17,
cv2 5.0.0, numpy 2.x, jsonschema 4.26.0) — no new packages.

```
SOURCES (SHA-verified at generation start, abort on mismatch):
  real_left   workspace/input/real_left.jpg   a3b0dc6ecbdd…f33f2b
  real_right  workspace/input/real_right.jpg  ffb8a6512a79…392a454  (mean measured at calibration)

TASK A
  heavy_noise_real : rng = np.random.default_rng(42)
                     noise = rng.normal(0, 50, real_left.shape)
                     out = np.clip(real_left.astype(np.float32) + noise, 0, 255).astype(np.uint8)
                     cv2.imwrite(out, params=[cv2.IMWRITE_JPEG_QUALITY, 95])
  bright_real      : out = np.clip(real_left.astype(np.float32) * 1.8 + 60, 0, 255).astype(np.uint8); JPG q95   # S3 (per-channel)
  boundary_lowlight: out = np.clip(real_left.astype(np.float32) * 0.24, 0, 255).astype(np.uint8); JPG q95        # R3 (per-channel)
  not_an_image     : open('not_an_image.jpg','w').write('{"note": "not an image"}')

TASK B   (all crops on real_left, dtype preserved)
  left_half   : real_left[:, 0:2200]      -> JPG q95
  right_half  : real_left[:, 1800:4000]   -> PNG  (intermediate)
  right_shifted: M = np.float64([[1,0,60],[0,1,-30]])
                 cv2.warpAffine(right_half, M, (2200,2248), INTER_LINEAR,
                 borderMode=BORDER_CONSTANT, borderValue=(0,0,0)) -> JPG q95
                 record A_gt = [[1,0,1740],[0,1,30],[0,0,1]]
  right_rot3   : M_rot = cv2.getRotationMatrix2D((1100,1124), 3.0, 1.0)
                 out = cv2.warpAffine(right_half, M_rot, (2200,2248), INTER_LINEAR,
                 borderMode=BORDER_CONSTANT, borderValue=(0,0,0))   # expand=false, same canvas
                 r = M_rot.ravel()  # [r00,r01,r02,r10,r11,r12]  -> FROZEN in manifest
                 A_gt_2x3 = [[r00, r10, -(r00*r02 + r10*r12) + 1800.0],
                             [r01, r11, -(r01*r02 + r11*r12)]]  # = T(1800,0) @ M_rot^-1  (B3 correction)
                 A_gt = [[…],[…],[0,0,1]]  # FROZEN; exact 9 values in task_b_panorama.json (A_gt_frozen_9_values_row_major)
  right_partial: right_half[:, 300:] -> JPG q95; A_gt = [[1,0,2100],[0,1,0],[0,0,1]]
  synthetic_blocks: rng = default_rng(7); canvas 255 (2200,2248,3)
                    40 rects: x,y in [0,W-200)/[0,H-200), w,h in [40,200), color from
                    fixed palette [(200,30,30),(30,200,30),(30,30,200),(200,150,30),
                                   (150,30,200),(30,150,200)]  # BGR
                    text rows y = 400/800/1200: cv2.putText "SYNTHETIC BENCHMARK SCENE",
                    FONT_HERSHEY_SIMPLEX, scale 3.0, thickness 4, black -> JPG q95

TASK C
  clean_doc    : canvas white (1600,1200,3); rng = default_rng(42)
                 8 lines, FONT_HERSHEY_SIMPLEX, scale 2.0, thickness 2, black;
                 line 1 y=200: "ERIXNET PHASE 3 BENCHMARK DOCUMENT"
                 lines 2-8: fixed phrases (frozen verbatim in manifest gt_text_lines)
                 line x-jitter ±20 px, y-step 170 px -> PNG
  doc_ref      : np.copy(clean_doc) -> PNG
  degraded_doc : c1 = np.clip(clean_doc * 0.15, 0, 255).astype(np.uint8)
                 c2 = cv2.GaussianBlur(c1, (0,0), 3.0)
                 rng = default_rng(43); c3 = np.clip(c2.astype(np.float32)
                        + rng.normal(0, 8, c2.shape), 0, 255).astype(np.uint8)
                 out = cv2.warpAffine(c3, np.float64([[1,0,30],[0,1,-20]]), (1200,1600),
                        INTER_LINEAR, borderMode=BORDER_CONSTANT, borderValue=(0,0,0)) -> PNG
  doc_persp    : src_pts = np.float32([[0,0],[1199,0],[1199,1599],[0,1599]])
                 dst_pts = np.float32([[100,0],[1100,0],[1199,1599],[0,1599]])
                 H_dist = cv2.getPerspectiveTransform(src_pts, dst_pts).astype(np.float64)   # S1 4-corner
                 assert: all 4 mapped corners == dst_pts, in-frame, area >= 70%, det != 0, finite
                 out = cv2.warpPerspective(clean_doc, H_dist, (1200,1600), INTER_LINEAR,
                        borderMode=BORDER_CONSTANT, borderValue=(255,255,255)) -> PNG
                 FROZEN in manifest: H_dist (9 values, row-major) + inv(H_dist) (9 values);
                 user-provided correction matrix = inv(H_dist)
```

**Ground-truth convention (all tasks):** `p_image1 = A_gt · p_image2` (homogeneous 3×3; maps
image2 into image1's frame — the stitching direction). Harness compares the 4 corners of image2
through `H_est` (normalized `h33=1`, both convention directions tested) against `A_gt`.

**Generation-time pre-asserts** (via real Skill 1, read-only import; generator ABORTS on any
failure — no partial shipping, no silent re-tuning):
- `A.heavy_noise_real`: `sigma_est > 25`
- `A.bright_real`: **final post-JPEG-decode** `brightness.mean > high_light_threshold`, margin ≥ 3 gray levels (frozen calibration.json; **S3**)
- `A.boundary_lowlight`: **final post-JPEG-decode** `34.0 ≤ brightness.mean < 39.0`, margin to 39.0 ≥ 2 gray levels (**R3**)
- `C.degraded_doc`: `brightness.mean < 40` (low_light) — sanity only
- `C.doc_persp` (**S1** generation-time asserts): 4 dst corners inside the 1200×1600 frame; projected quad area ≥ 70% of canvas; `det(H_dist) != 0`; all matrix values finite
- `C.doc_persp` (**S1** round-trip, two-part): (a) GEOMETRIC — `inv(H_dist) @ H_dist = I` on the frozen matrices (exact in float64); (b) RASTER — harness corner displacement with `inv(H_dist)` applied back: max < 2 px (interpolation error only; the two components are reported separately, never blended)
- all assets: shape/channels/format as registered; file decodes via cv2.imread

---

## 4. B3 — Ground-truth summary (what is frozen where)

| GT | Value | Frozen in |
|----|-------|-----------|
| B-S2 translation | `A_gt = [[1,0,1740],[0,1,30],[0,0,1]]`; warp M `[[1,0,60],[0,1,-30]]`; border (0,0,0) | `datasets/task_b/manifest.json` |
| B-S3 rotation | exact `M_rot` (6 values, computed at gen) + composed `A_gt` (9 values); center (1100,1124); angle +3.0; expand=false | `datasets/task_b/manifest.json` |
| B-S4 legacy np.roll | `A_gt = [[1,0,−25],[0,1,−15],[0,0,1]]` | spec (Phase 3.2) — assets already exist |
| B-F3 partial overlap | `A_gt = [[1,0,2100],[0,1,0],[0,0,1]]` | `datasets/task_b/manifest.json` |
| C-P1 alignment | required translation (input→ref) = (−30, +20) | `datasets/task_c/manifest.json` |
| C-P2 perspective | `H_dist` + `inv(H_dist)` — 18 values, row-major (S1 4-corner definition; also frozen in the case spec) | `datasets/task_c/manifest.json` |
| C text GT | `gt_text_lines[8]` verbatim | `datasets/task_c/manifest.json` |
| A high-light threshold | `round(1.5 × max(means{real_left,real_right}))` + full distribution | `datasets/task_a/calibration.json` (+ spec status → FROZEN) |
| B-S1 / B-F1 / B-F3 outcome metrics | natural-overlap & boundary outcomes frozen after the FIRST verified run (Phase 3.4) — not at dataset gen | `expected/task_b/*_expected.json` (Phase 3.4) |

---

## 5. B5.5 — Generation script design

`scripts/generate_datasets.py` (new file, in `phase3_benchmark/scripts/`):

- **CLI:** `generate_datasets.py --task {a|b|c|all} [--shadow DIR]`
  (pytest venv python; `--shadow` regenerates everything into `DIR` for the reproducibility
  check — final locations untouched).
- **Workflow (transactional):**
  1. Verify source SHAs (§3 SOURCES) — abort on mismatch.
  2. Generate all assets into `datasets/task_x/_staging/` (staging dir removed at start if present).
  3. Task A: run calibration FIRST (measure clean refs → write `calibration.json` → compute threshold) before `bright_real`.
  4. Run §3 pre-asserts on staged assets (real Skill 1 import, read-only).
  5. **Only if all asserts pass:** move staging → final paths (never overwrite an existing
     final file — refuse, consistent with the no-overwrite house rule), write manifests + env.json.
  6. Any assert failure: non-zero exit, staging deleted, final state byte-identical to before.
- **No network, no model loading, no A2/A3 code modification.** Skill 1 is imported for its
  pure analysis function only.
- **Logging:** prints a per-asset table (id, path, size, SHA-256, assert result); full output
  captured to `reports/phase3_3_generation_log.txt` when run.

---

## 6. B5.6 — SHA-256 manifest design

`datasets/task_x/manifest.json` (one per task) + `datasets/task_x/env.json`:

```jsonc
{
  "task_id": "task_a_quality",
  "benchmark_version": "3.2.0",
  "generated_at": "<ISO-8601, provenance only — excluded from reproducibility comparison>",
  "generator": {
    "script": "scripts/generate_datasets.py",
    "script_sha256": "<of the generator>",
    "env_file": "env.json"
  },
  "calibration_ref": "calibration.json (task_a only)",
  "assets": [
    {
      "dataset_id": "A.heavy_noise_real",
      "case_id": ["A-S4", "A-S6"],            // list: one asset may serve multiple cases
      "output_path": "datasets/task_a/heavy_noise_real.jpg",   // relative to phase3_benchmark/
      "source_files": ["workspace/input/real_left.jpg"],
      "source_sha256": {"workspace/input/real_left.jpg": "a3b0dc6e…"},
      "random_seed": 42,                       // null when deterministic without RNG
      "generation_parameters": { "noise": "N(0,50) per channel", "clip": "[0,255]",
                                 "encoder": "cv2.imwrite JPEG quality=95" },
      "transformation_matrix": null,           // or 2x3/3x3 (float) when applicable
      "ground_truth": { "assert": "sigma_est > 25 (Skill 1, generation-time pre-check)",
                        "measured_at_generation": { "sigma_est": <value> } },
      "output_sha256": "<64-hex>",
      "image_width": 4000, "image_height": 2248, "channels": 3, "format": "JPG",
      "absent": false                          // true only for do_not_create entries (then *_path/_sha256 null)
    }
  ]
}
```

`env.json`:
```jsonc
{
  "python": "<sys.version>",
  "opencv": "5.0.0",
  "numpy": "<actual>",
  "pillow": "<actual if imported, else 'not used'>",
  "jpeg_encoding": {"quality": 95, "cv2_param": "IMWRITE_JPEG_QUALITY=95", "subsampling": "cv2 default (4:2:0 @ q95)"},
  "png_encoding": "cv2.imwrite default (lossless, no embedded timestamps)",
  "rng": "numpy.random.default_rng(seed) — per-asset seeds in assets[]",
  "git_head": "<MMIP HEAD at generation>",
  "generated_at": "<ISO-8601>"
}
```

`datasets/task_a/calibration.json`:
```jsonc
{
  "high_light": {
    "status": "FROZEN",
    "threshold": <int>,
    "method": "round(1.5 * max(measured brightness.mean over reference_set))",
    "reference_set": ["workspace/input/real_left.jpg", "workspace/input/real_right.jpg"],
    "measured": { "<file>": { "mean": <float>, "p95": <float> } },
    "distribution": { "min": <float>, "mean": <float>, "max": <float> },
    "calibrated_at": "<ISO-8601>"
  }
}
```

---

## 7. Documented spec edits (ours only, with backup + SHA)

Per A1's rule: any spec-file fix inside `phase3_benchmark/` is backed up to
`baseline/spec_edits_backup/` with before/after SHA-256 recorded, then re-validated
(schema + duplicate-key audit). **S1/S3/R3 were applied in the spec-correction phase
(2026-11-26); B3 (B-S3 ground truth) was applied in the B-S3 math-correction phase
(2026-11-26, evidence `phase3_3_bs3_ground_truth_audit.md` + `phase3_3_b3_spec_correction_report.md`);
S2 still applies at generation time.** Full evidence: `phase3_3_spec_correction_report.md`.

| # | File | Edit | Reason |
|---|------|------|--------|
| S1 | `benchmark/task_c_capability_gap.json` | C-P2 `H_dist`: deprecated analytic z-row formulation (0.0087 / 0.0875 as per-pixel coefficients, with −30px x-translation) → **4-corner correspondence** `cv2.getPerspectiveTransform(src_pts, dst_pts)` + 18 frozen values + generation-time frame/area asserts | Pre-gen audit: the analytic coefficient is dimensionally wrong — BOTH literal values produced a degenerate 40–132 px vertical strip, not a mild tilt; "5°" was never a geometric definition; the −30px translation risked clipping content corners. Corrected 2026-11-26; math verified (det = 0.695603, max corner error 2.3e-13 px, projected area 91.57%). |
| S2 | `benchmark/task_a_quality.json` | `calibration.status`: `TO_CALIBRATE_AT_DATASET_GEN (Phase 3.4)` → `FROZEN: <value> (Phase 3.3)` | the freeze target `calibration.json` is written in Phase 3.3 (when the assets it validates are generated), not 3.4; keeps spec and manifest consistent. **Applies at generation time.** |
| S3 | `benchmark/task_a_quality.json` | A-S5 bright degradation `clip(real_left × 1.8)` → `clip(real_left × 1.8 + 60)` per channel; validation basis = **final post-JPEG-decode** mean, margin ≥ 3 gray levels | Pre-gen audit: ×1.8 measured 215.39 (per-channel, pre-JPEG) < T = 233 → FAIL (margin −17.61). ×1.8+60 measures 238.71 pre / **238.60 post-JPEG q95** (margin +5.60) → PASS. Corrected 2026-11-26. |
| R3 | `benchmark/task_a_quality.json` | A-F3 boundary degradation `clip(real_left × 0.25)` → `clip(real_left × 0.24)` per channel; validation basis = **final post-JPEG-decode** mean, `34.0 ≤ mean < 39.0`, margin to 39.0 ≥ 2 | Pre-gen audit: ×0.25 measured 37.97 per-channel pre-JPEG (38.36 in gray-space convention) → less than the 2-gray-level safety margin under 39.0, and JPEG drift direction uncontrolled. ×0.24 measures 36.36 pre / **36.35 post-JPEG q95** (margin +2.65) → PASS. Corrected 2026-11-26. |
| B3 (B-S3 GT) | `benchmark/task_b_panorama.json` + `reports/phase3_3_dataset_plan.md` | B-S3 `A_gt_construction`: forward-rotation composition `[[r00,r01,r02+1800],[r10,r11,r12]]` → **`T(1800,0) @ M_rot^-1`**, canonical 2×3 `[[r00, r10, -(r00*r02 + r10*r12) + 1800], [r01, r11, -(r01*r02 + r11*r12)]]` + frozen 9 values (`A_gt_frozen_9_values_row_major`) | Pre-generation mathematical audit (`phase3_3_bs3_ground_truth_audit.md`): the old formula applied the FORWARD rotation instead of the inverse mapping — violated the spec's own `p_image1 = A_gt * p_image2` relationship and failed the spec's own AC2 (4-corner 123.510 px ≥ 10) and AC3 (implied angle −3.000000°, \|Δ\| = 6.0 ≥ 0.3). Corrected formula: 9-point max round-trip 4.55e-13 px, AC2 1.42e-14 px, AC3 +3.000000°; verified by stepwise geometry, composite matrix, and a physical cv2.warpAffine pixel cross-check (≤ 1 px interpolation tolerance). No thresholds changed; B-S2/B-F3 re-verified exact (0.0 px). Corrected 2026-11-26. |

No other spec field changes. No protected files touched.

---

## 8. B3 — Reproducibility test design

**Claim:** same inputs + same environment + same seeds ⇒ byte-identical outputs.

1. **Shadow regeneration (primary test):** after the primary run completes,
   `generate_datasets.py --task all --shadow datasets/_repro` regenerates everything into a
   shadow tree; every file's SHA-256 must equal the manifest's `output_sha256`. **100% match
   required.** Shadow tree deleted after the check (it is a test artifact, not a deliverable —
   noted so it never looks like an unexplained tree).
2. **Cross-process check:** the shadow run is a separate process invocation after the primary
   run exits — proves no dependence on in-memory state.
3. **Environment pinning:** `env.json` records python/cv2/numpy/Pillow versions + git HEAD +
   JPEG/PNG encoding parameters. The reproducibility claim is scoped to that environment. If
   dependency versions ever change, SHAs may drift → regenerate and re-freeze a new manifest
   version (explicit re-verification, never silent acceptance).
4. **Determinism notes (recorded, not assumed):**
   - RNG: `np.random.default_rng(seed)` with per-asset seeds (42/43/7/42) — stable within the
     pinned venv; seed values frozen in manifests.
   - `cv2.imwrite` PNG/JPEG is deterministic for a pinned build+params (no embedded timestamps
     in OpenCV's PNG writer); JPEG q95 uses cv2's default subsampling (recorded).
   - Integer rounding: all `×scalar` steps use float32 with explicit `clip→astype(uint8)`
     (deterministic rounding), no `round()`-to-bankers ambiguity.
   - `getRotationMatrix2D` values are recorded (not re-derived) so GT verification is
     environment-independent.
5. **Phase 3.5 codification:** pytest test `test_reproducible_regeneration` (in `tests/`) runs
   check 1 and fails the suite on any SHA mismatch; `test_source_integrity` re-verifies the
   5 source-file SHAs; `test_manifest_completeness` checks every B2 field is present and
   non-null (except declared `absent` entries).

---

## 9. B4 — Data protection compliance

| Rule | How it is honored |
|------|-------------------|
| 不覆蓋 workspace/input 既有 7 個素材 | sources are read-only inputs; SHA-verified at start; no write path touches `workspace/input/` |
| 不修改 A2 Frozen / A3 Protected / Skills / Functions | zero write paths outside `phase3_benchmark/`; Skill 1 imported read-only for pre-asserts only; A2/A3 SHA re-verified after generation (115-entry manifest) |
| 新資料全部寫入 phase3_benchmark/datasets/ | staging + final writes confined to `datasets/task_{a,b,c}/`; `_staging`/`_repro` subtrees deleted after use |
| 不使用來源不明的外部圖片 | 100% of pixels derive from the 5 SHA-pinned existing images + deterministic synthetic construction |
| 不安裝新套件 | generator uses only cv2 + numpy (+ stdlib) from the existing pytest venv |
| 不刪除舊實驗或備份 | nothing outside `phase3_benchmark/` is removed; spec edits are backed up, not overwritten in place |

---

## 10. Execution sequence (next phase steps, FOR APPROVAL — not yet executed)

1. Apply spec edit S2 (`calibration.status` → FROZEN, §7) with backup + SHA; re-run schema + duplicate-key validation. (S1/S3/R3 already applied in the spec-correction phase, 2026-11-26.)
2. Create `scripts/generate_datasets.py` (§5).
3. Run `--task all` → generation log to `reports/phase3_3_generation_log.txt`.
4. Shadow reproducibility check (§8.1–2).
5. Re-verify 115-file protected manifest (A2 71 / A3 43 / skills_agent 1).
6. Resolve all `PENDING_DATASET_GEN` SHAs in the 3 task specs (replace with manifest
   `output_sha256`; `absent` entries documented) → re-run `scripts/validate_phase3_2.py` 9/9.
7. Write `reports/phase3_3_generation_report.md` (assets, SHAs, asserts, calibration value,
   reproducibility result, protection re-check).

## 11. Stop

Plan complete; spec corrections **S1/S3/R3/B3 applied and re-validated (2026-11-26, spec-correction phase)**.
**No images generated, no generation script written.** Awaiting human approval of Dataset
Generation before step 10.2. Not entering Phase 3.4 under any circumstance.
