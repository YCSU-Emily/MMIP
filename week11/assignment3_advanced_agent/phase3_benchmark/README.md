# EriXNet Phase 3 — Benchmark & Capability Gap Engineering

**Status: Phase 3.2 (benchmark specification design) — design complete, execution NOT started.**
Per the Phase-3 constraints this directory contains **specifications only**: no datasets are
generated here, no pipeline is run here, and no new Function / ReAct / Code Generator is
implemented here. All Phase-3 content lives in this directory and touches **nothing** outside it.

## What this is

A reproducible, machine-verifiable benchmark for the three user scenarios defined in the
Assignment-3 spec, built on the **real** Phase-2 capability set (11 Functions + 2 Skills, all
evidence-verified):

| Task | Spec file | Cases | Minimum required |
|------|-----------|-------|------------------|
| A — Multi-Image Quality Inspection | `benchmark/task_a_quality.json` | 10 (6 success, 2 failure, 2 boundary) | 3 success + 2 failure/boundary |
| B — Multi-Image Panorama Stitching | `benchmark/task_b_panorama.json` | 9 (4 success, 5 failure/boundary) | 3 success + 2 failure/boundary |
| C — Advanced Restoration / OCR (capability gap) | `benchmark/task_c_capability_gap.json` | 5 (2 partial, 3 gap) | 2 partial + 2 gap |

Total: **24 cases**, all with unique IDs, full acceptance criteria, real-input mapping, and
reproducibility notes.

## Directory layout

```
phase3_benchmark/
├── README.md                     # this file
├── capability_inventory.json     # Phase-3.1 capability inventory (machine-readable)
├── capability_inventory.md       # same, human-readable
├── baseline/
│   └── protected_files.sha256    # 115-file SHA-256 manifest (71 A2 + 43 A3 + 1 skills_agent README)
├── benchmark/
│   ├── benchmark_schema.json     # JSON Schema (draft-07) for all task spec documents
│   ├── task_a_quality.json       # 10 cases
│   ├── task_b_panorama.json      # 9 cases (full GT matrices recorded)
│   └── task_c_capability_gap.json# 5 cases (capability-gap verification)
├── datasets/                     # (empty until Phase 3.3) task_a/ task_b/ task_c/ + manifests
├── expected/                     # (empty until Phase 3.3/3.5) task_a/ task_b/ task_c/
├── scripts/                      # (Phase 3.3+ data generation, harness, gap-report tools)
├── tests/                        # (Phase 3.4+ pytest acceptance suite)
└── reports/
    └── phase3_2_design_report.md # this phase's design report
```

## How the benchmark will be executed (future phases, NOT done here)

1. **Phase 3.3 — dataset generation** (`scripts/` + `datasets/*/manifest.json`):
   - Generate synthetic assets with frozen seeds and the exact `generation_spec` recorded in
     each case (e.g. `cv2.warpAffine` with explicit `borderMode`/`borderValue`; NO `np.roll`
     wraparound for new translation assets; rotation stores the **complete** matrix).
   - Calibrate the Task A high-light threshold from the clean-reference distribution and **freeze**
     it (replacing `TO_CALIBRATE_AT_DATASET_GEN`).
   - Record every generated file's SHA-256 in `datasets/*/manifest.json`.
   - Replace every `PENDING_DATASET_GEN` placeholder in the task specs with the real SHA.
2. **Phase 3.4 — harness + first run** (`scripts/harness.py`):
   - The harness drives the agent + Function/Skill layer per case, logs every tool call
     (name, args hash, duration, result summary) into `evidence/benchmark_run_log.json`.
   - First verified run freezes `expected/task_*/<case>_expected.json` (deterministic machine).
   - Gap-report tooling produces the structured capability-gap report for Task C.
3. **Phase 3.5 — acceptance + verification** (`tests/`):
   - pytest suite evaluates every `acceptance_criteria` check; reports pass/fail per case,
     per task, and overall, with capability-coverage metrics.
   - Re-run of the 9-point verification below (schema, IDs, registry names, A2/A3 SHAs, git).

## Task spec schema (summary)

Full definition: `benchmark/benchmark_schema.json` (draft-07). Each task document has
`benchmark_version`, `task_id`, `task_name`, `description`, `capabilities_used`,
`calibration`, `dataset_manifest_ref`, and a `cases` array. Every case carries:

- `case_id` (unique across the whole benchmark: `A-S*`, `A-F*`, `A-B*`, `B-S*`, `B-F*`, `C-P*`, `C-M*`)
- `scenario_name`, `user_request`
- `input_files[]` (source: `existing` | `generated`, role, generation spec for generated assets)
- `input_sha256` (existing assets pre-filled with real SHAs; generated assets `PENDING_DATASET_GEN`)
- `required_capabilities`, `candidate_functions`, `candidate_skills` (registry-verified names only)
- `expected_tool_sequence` (agent-decided, harness-verified — not a hard script)
- `expected_operations`, `expected_output`
- `acceptance_criteria[]` (id + description + executable check)
- `failure_conditions[]`, `known_limitations[]`, `reproducibility_notes`, `case_class`
  (`success` | `failure` | `boundary` | `partial` | `gap`)

## Ground-truth rules (Task B)

- New translation assets use `cv2.warpAffine` with explicit `borderMode=BORDER_CONSTANT` and
  `borderValue` — **no** `np.roll` wraparound. The legacy `np.roll` pair (`align_input`/
  `align_ref`) is retained as **one of several** translation GTs (B-S4), never the sole one.
- Rotation assets store the **complete** geometry: rotation center, angle, expand flag, the exact
  `getRotationMatrix2D` output (all 6 values), and the composed 3×3 GT — frozen in
  `datasets/task_b/manifest.json` at generation.
- Homography acceptance compares the **full coordinate transform** (4-corner reprojection),
  never rotation angle alone (angle is only a secondary cross-check).
- GT convention: `p_image1 = A_gt · p_image2` (maps image2 into image1's frame — the direction
  stitching needs); the harness also tests the inverse convention (F5's internal `findHomography`
  argument order decides which one applies).

## Task A calibration rules

- The high-light threshold is **not** a Skill 1 feature (Skill 1 has no `high_light` flag). It is
  an **agent-level judgment** on `brightness.mean`, calibrated at dataset generation from the
  clean-reference distribution (`round(1.5 × max(measured means))`, frozen), and **documented as
  calibrated**, never presented as an existing Skill capability.
- F1 supports **exactly 2 images per call**; all >2-image cases exercise the agent's batching
  strategy (never assume F1 takes 4).
- Noisy reference: added N(0,50) (new material) for the failure case; the existing
  `noisy_real` (+N(0,20)) is kept as a documented **false-negative boundary** (measured
  σ_est = 13.26 < 25 → Skill 1 says "pass").

## Task C hard rules

- A successful geometric correction is reported **PARTIAL**, never as a complete restoration.
- Missing capabilities must be named with **registry evidence** (e.g. "Skill 2 align requires
  `--ref`; no single-image estimator exists in the registry").
- No new Function may be implemented in Phase 3; gaps are recorded as Phase-5 candidates.

## Verification status (Phase 3.2, this phase)

Run `python3 scripts/validate_phase3_2.py` (or see `reports/phase3_2_design_report.md`) — it
checks, in order:

1. All task docs validate against `benchmark_schema.json`
2. Case IDs unique across all 3 tasks
3. Every case has ≥1 acceptance criterion (all have 3–7)
4. Every `candidate_function` / `candidate_skill` / pipeline reference resolves to the real
   registry (11 Functions + 2 Skills from `erixnet_a3`)
5. Every case maps to real, existing inputs (existing assets SHA-verified; generated assets have
   complete generation specs)
6. A2 protected files: 71/71 SHA-256 OK
7. A3 protected files: 43/43 SHA-256 SAME
8. `skills_agent` README unchanged
9. Git status matches the forensic baseline (no unexpected changes outside `phase3_benchmark/`)

## Out of scope (explicitly NOT done in this phase)

- No dataset generation, no `PENDING_DATASET_GEN` resolution (Phase 3.3)
- No harness, no agent runs, no execution logs (Phase 3.4)
- No new Function, no ReAct, no Code Generator (Phase 5)
- No modifications outside this directory; no git operations; no overwrites of any protected file
