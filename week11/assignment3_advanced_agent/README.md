# EriXNet — Assignment 3: A More Capable AI Agent

> **Status (2026-11-27, Final)** — Stage 1 ✅ ｜ Stage 2-A ✅ accepted ｜ Stage 2-B ✅ accepted ｜ Stage 2-C ✅ accepted
> Self-Code formal status: **CODE_GENERATED PASS ｜ CODE_VALIDATED PASS ｜ CODE_EXECUTED NOT VERIFIED (3× seccomp errno=22) ｜ CODE_VERIFIED NOT VERIFIED (Stage 10 SKIPPED)**.
> This README describes only what is actually verified. Incomplete items are stated explicitly in §16 and are never mixed into completion claims.

---

## 1. Project Overview

EriXNet A3 extends the frozen Assignment 2 (A2) codebase **by reuse, not rework** (no re-implementation of the 2 Skills or 11 Functions). The core addition is a **ReAct decision engine** in which the agent, on **every single round**, selects from a candidate pool of exactly **14 capabilities**:

| Candidate pool | Count | Source |
|---|---:|---|
| Agent Skills | 2 | `image_quality_analysis`, `image_geometry_transform` (this assignment) |
| Functions | 11 | 8 A2 vision functions (read-only reuse) + 3 A2 audio wrappers |
| Self-Code | 1 | `self_code_generation` (capability-gap code generation) |

Each round: the **CapabilityMatcher** scores all 14 candidates objectively (base score + gates G1–G5 → final), the LLM proposes a decision with 14 `candidate_considerations`, a four-layer **Validator** chain (jsonschema → R1 → R2 → R3 → R4) accepts or rejects it (rejection = verbatim error fed back, ≤3 repair attempts), and only a validated decision is dispatched by the **ReactExecutor**. The execution outcome (success, verbatim error, or environment limitation) becomes the `[STATE]` observation for the next round's prompt.

Headline results:

| Item | Value | Evidence |
|---|---:|---|
| Agent Skills designed & agent-tested | 2 | §5; `evidence/p1b_agent_skill_test/` |
| Functions in the candidate pool | 11 | §9; `evidence/function_registry_list.json` |
| Test suite | **178 passed + 3 skipped** (181 collected; skips = local LLM unreachable) | §11; `reports/stage2_a/stage2c_integration_report.md` |
| Multi-round integration tests (real components) | 4 (A–D) | `tests/test_react_engine.py::TestS2CIntegration` |
| Real-LLM ReAct runs (unscripted natural-language tasks) | 3 (Run 1–3, all failures preserved) | §8.4; `workspace/output/react_demo/demo_report.md` |
| Self-Code: LLM generation / AST / sandbox execution | 2 generations / 2× AST pass / **3× seccomp errno=22 — NOT VERIFIED** | §7 |

## 2. Project Motivation

A2's agent could call tools, but each tool had to be chosen by a fixed controller. The assignment asks for a *more capable* agent, and the two concrete capability gaps this project targets are:

1. **Transparent multi-round decision making** — every action must be traceable to an explicit Thought (14 candidate considerations + objective matcher scores), an Action (validated choice), and an Observation (real execution outcome) that drives the next decision. This is the ReAct expansion (Part 2).
2. **Self-Code** — when no Skill, Function, or existing capability covers the task (e.g., frequency-domain moiré removal), the agent must *detect the gap*, *decide* that self-written code is required, have an LLM *generate* Python, and run it under a *kernel-enforced sandbox* with independent result verification. This is the 10-point Self-Code item (Part 1, §7).

The engineering stance throughout: **honest status over polished status**. Every failed run (Run 1 token exhaustion, Run 2 parameter-guessing loop, all three sandbox failures) is preserved verbatim in the evidence tree and cited below, because a defensible submission is worth more than a fabricated pass.

## 3. Assignment Requirements & Achievement

| # | Rubric item (points) | Status | Implementation | Evidence |
|---|---|---|---|---|
| 1 | Two Agent Skills, tested with a commercial/open-source AI agent, purposes explained (6) | **VERIFIED** | §5 | `evidence/p1b_agent_skill_test/` (A/B/E: real LLM + real skill execution); `reports/assignment3_skills_image_presentation.md` |
| 2 | Image-processing task using ≥1 Skill, demonstrable operation & results (4) | **VERIFIED** | §6 | `evidence/skill1_outputs/` (4 reports), `evidence/skill2_outputs/` (5 images), P1-B task outputs, screenshots 01–06 |
| 3 | Self-Code mechanism: read skills → detect gap → decide → LLM-generate Python → use for own image task (10) | **PARTIAL** | §7 | Code generation & AST validation **PASS**; sandbox execution **NOT VERIFIED** (3× errno=22); Stage 10 **SKIPPED** |
| 4 | ReAct expansion: every decision chosen from 2 Skills + 11 Functions + Self-Code (5) | **VERIFIED** | §8 | `workspace/output/react_demo/run2_*/react_*.jsonl` (12 rounds × 14 candidates), `run3_*/react_*.jsonl` (14 candidates, Self-Code actually chosen); `reports/assignment3_react_decision_evidence.md` |
| 5 | Decision evidence: candidates, choice, reason, action, observation, next decision (5) | **VERIFIED** | §8 | Per-round decision records (candidates/decision/outcome/raw LLM content) + verbatim LLM traces in all three runs |

Status definitions and the full per-item evidence matrix: `reports/assignment3_final_evidence_index.md`. Final freeze audit: `reports/assignment3_submission_freeze_audit.md`. Rubric audit: `reports/assignment3_final_rubric_audit.md`.

## 4. System Architecture

```mermaid
flowchart TD
    U["User task + assets"] --> AG["AdvancedAgent main loop<br/>(erixnet_a3/react/react_agent.py)"]
    AG --> MT["CapabilityMatcher<br/>capability_matcher.py<br/>14 candidates: base -> gates G1-G5 -> final (objective)"]
    MT --> PR["PromptAssembler<br/>[TASK] + [STATE] (real observation) + 14-candidate table"]
    PR --> LLM["LLM (local open-source llama-server,<br/>or ScriptedLLMClient test double)"]
    LLM --> VP["Decision Parser + Validator<br/>decision_logger.py<br/>jsonschema -> R1 -> R2 -> R3 -> R4 (<=3 repair attempts)"]
    VP -- "rejected: verbatim error fed back" --> LLM
    VP -- accepted --> EX["ReactExecutor<br/>react_executor.py<br/>single dispatch + safe failure"]
    EX --> FR["FunctionRegistry (11 Functions, A2 read-only reuse)"]
    EX --> SE["SkillExecutor (2 Skills, python subprocess, 300s)"]
    EX -- "chosen = self_code_generation" --> CG["CODEGEN_PENDING frozen result<br/>(production boundary: zero generation, zero execution)"]
    FR --> OB["Observation -> state.known / last_observation"]
    SE --> OB
    CG --> FIN["termination = codegen_pending"]
    OB -- "next round prompt" --> MT
```

The Self-Code generation/execution loop is **not** inside the production agent (by accepted design); it is carried by the independent **Experimental CodeGen Pipeline** in `codegen_pipeline/` (§7.5). Production and experimental code paths are strictly separated.

Production modules (SHA-256, first 16 hex, 2026-11-27 inventory):

| Module | Path | SHA |
|---|---|---|
| Main loop + facade | `erixnet_a3/react/react_agent.py` | `cfb0229dd86b0755` |
| Objective matcher | `erixnet_a3/react/capability_matcher.py` | `fe33c3e6253da958` |
| Parser / Validator / Logger | `erixnet_a3/react/decision_logger.py` | `c8a52c8bbd522a75` |
| Executor | `erixnet_a3/react/react_executor.py` | `e50c3b66d04e43a8` |
| Function registry (11) | `erixnet_a3/function_registry.py` | `e51a16b54a00efa0` |
| Skill registry (2) | `erixnet_a3/skill_registry.py` | `6e8a4356800314d9` |
| A2 read-only bridge | `erixnet_a3/a2_compat.py` | `62336b926f040b2f` |
| Agent / LLM controller | `erixnet_a3/agent_controller.py` | `59bcb68e0776a7e7` |

## 5. Agent Skills Design

### 5.1 Skill 1 — `image_quality_analysis`

- **Purpose / use**: objective image-quality analysis — resolution, brightness, contrast, sharpness (Laplacian variance), noise estimate (Immerkaer MAD), blur assessment — producing a reproducible JSON report. Used as a pre-stitching quality gate and for objective numbers in reports.
- **Input**: `image` (required, image path; JPG/PNG/BMP/TIFF, gray or BGR); `output_json` (optional report path; **refuses to overwrite** an existing file).
- **Processing**: all metrics computed from actual pixels (Laplacian variance + MAD noise estimator — no fixed dummy values); thresholded verdict with named issues (`blur` / `low light` / `low contrast` / `high noise`).
- **Output**: JSON report (`status`, `resolution`, `brightness`, `contrast`, `sharpness`, `noise`, `verdict`, `thresholds`). Exit codes: 0 ok / 1 analysis error / 2 usage error.
- **Files**: `skills/image_quality_analysis/SKILL.md` (SHA `8ed50b48a5b8dab0`), `scripts/quality_analysis.py` (SHA `0ecd0403fda6e1f1`).
- **When NOT to use** (documented in SKILL.md): two-image stitch evaluation → Function `evaluate_stitch`; basic shape/channels → `inspect_image`; image repair → out of scope (analyze-only).

### 5.2 Skill 2 — `image_geometry_transform`

- **Purpose / use**: single-image geometric operations — `resize`, `crop`, `rotate`, `perspective` (custom 3×3 matrix), `align` (phase-correlation translational alignment) — producing the transformed image plus a parameter/result JSON. Used for size/orientation normalization and coarse pre-alignment.
- **Input**: `image` (required), `op` (required enum), `output` (required; must differ from input; refuses to overwrite) + per-op params (`width`/`height`, `box`, `angle`, `matrix`, `ref`).
- **Processing**: deterministic operations; `align` measures the actual translation (dx/dy) — verifiable against known offsets.
- **Output**: output image + result JSON (`status`, `op`, `before`/`after` sizes, `params`, `translation` for align).
- **Hard safety contract** (documented in SKILL.md): input is **never modified**; output overwrite is refused; all illegal parameters (bad sizes, out-of-bounds box, singular/NaN matrix) return structured error JSON instead of crashing.
- **Files**: `skills/image_geometry_transform/SKILL.md` (SHA `7fa2f06d5ee19081`), `scripts/geometry_transform.py` (SHA `b536abb16cf5940b`).

### 5.3 How the agent reads and uses Skills

Skills are first-class candidates in the 14-candidate pool. Each SKILL.md carries a machine-readable frontmatter (name, entrypoint, inputs, outputs) plus natural-language **when-to-use / when-NOT-to-use** sections, so the LLM sees the skill's usage conditions in the candidate table. On a chosen skill, the `SkillExecutor` launches the entrypoint as an **independent python subprocess** (300 s timeout, isolated workdir) and returns a standardized record (`skill`, `params`, `entrypoint`, `argv`, `result`, `status`, `duration_s`). The production entry point is `scripts/run_erixnet_agent.py` (SHA `896cfc0fcff0206b`).

### 5.4 Commercial / open-source agent testing (P1-B official evidence run, 2026-11-27 00:40)

The project deliberately uses the **open-source route**: the agent (EriXNet `AdvancedAgent`) is driven by a **local open-source LLM, `Qwen3.8-27B-UD-Q4_K_M`**, served by a local `llama-server` (endpoint recorded per run; the evidence file explicitly notes "NOT Qwen2.5-3B-Instruct"). Rationale: endpoint, model, and token counts are fully auditable. No commercial GPT/Claude API was used.

Five test groups (`evidence/p1b_agent_skill_test/`, `summary.json` `all_pass: true`):

| Test | Mode (verbatim from `summary.json`) | Result |
|---|---|---|
| A `quality_selection` | **REAL LLM + REAL skill execution** | PASS |
| B `geometry_selection` | **REAL LLM + REAL skill execution** | PASS |
| E `execution_failure` | **REAL LLM + REAL skill execution** (failure honestly reported by agent) | PASS |
| C `invalid_skill` | SIMULATED LLM (ScriptedLLMClient test double) + real registry validation | PASS (simulation, labeled as such) |
| D `invalid_json` | SIMULATED LLM (scripted double) + real registry validation | PASS (simulation, labeled as such) |

Totals (from `summary.json`): **6 real LLM calls (12,970 tokens) + 3 real skill executions**; C/D are simulations and are **not** claimed as real-LLM tests. Verbatim terminal log: `run_log.txt` (SHA `eb374f667cf3855b`). LLM decision traces for A/B: screenshots 01–02. Acceptance guide + reproduction: `reports/assignment3_skills_image_presentation.md`.

**Status distinctions (kept separate in the evidence)**: Skills designed ✅ → read by the agent (registry, frontmatter) ✅ → actually used by the agent (A/B/E real executions, Run 2 round-2 real subprocess success) ✅ → test results recorded ✅. A plain import or file read is never claimed as a functional test.

## 6. Image Processing Task

### 6.1 Task description & rationale

The demonstrable image-processing task is a **three-step inspection-and-correction workflow** on real photographs (natural-language task, no hardcoded tool names):

1. Analyze the photo's image quality and produce an objective quality report (→ Skill 1);
2. Rotate the image 90° clockwise and save a new file (→ Skill 2);
3. Remove periodic moiré-pattern interference while preserving main image structure (→ no existing capability; this is exactly the gap that motivates the Self-Code mechanism, §7).

The task is intentionally designed so that (a) real agent-driven skill use is demonstrable on steps 1–2, and (b) step 3 is a genuine capability gap (frequency-domain processing) that no Skill/Function covers — which makes the Self-Code decision path an *actually exercised* path, not a hypothetical one (see Run 3, §8.4).

### 6.2 Processing pipeline & skill integration

```mermaid
flowchart LR
    A["real photo (e.g. blur_real.jpg / real_left.jpg)"] --> B["Agent round N: matcher scores 14 candidates"]
    B --> C["LLM chooses a Skill + args (validated)"]
    C --> D["SkillExecutor: independent subprocess"]
    D --> E["Skill 1: objective JSON quality report<br/>or Skill 2: transformed image + params JSON"]
    E --> F["Observation -> state -> next-round prompt"]
    F --> G["Agent reasons from the objective numbers<br/>(e.g. 'too blurry to stitch directly')"]
```

- **Skill 1 integration**: the agent reads the JSON report's objective indicators (sharpness/blur etc.) and states processing limitations in natural language — the decision is grounded in skill-returned data, not guesswork (P1-B task A).
- **Skill 2 integration**: the agent issues the rotate operation with arguments and receives the new file + before/after sizes (P1-B task B; Run 2 round 2 in the ReAct demo).
- **Observation round-trip**: skill results are written to `state.known.last_result` and asserted to reappear in the next round's prompt (Integration A/B token round-trip tests).

### 6.3 Experimental results (all real outputs, no fabricated data)

| Result set | Content | Path |
|---|---|---|
| 4 quality reports | `blur_real`, `lowlight_real`, `noisy_real`, `real_left` (4000×2248 class real photos; real pixel-computed metrics) | `evidence/skill1_outputs/*.json` |
| 5 geometry outputs | `resize_1024`, `crop_1500x1000`, `rotate_90`, `perspective_shear`, `aligned` | `evidence/skill2_outputs/*.jpg` |
| P1-B agent task outputs | quality report (task A) + rotated 90° image (task B) | `workspace/output/pytest/p1b_20261127_004010_d713/` |
| Run 2 round-2 live quality report | 4000×2248, brightness.mean=153.46, contrast.std=63.39, sharpness.laplacian_var=215.39, noise.sigma_est=0.663, verdict.pass=true | `workspace/output/react_demo/run2_max_rounds_param_guessing/react_20261127T172119.jsonl` |

### 6.4 Quality verification

- Every quality number is computed from pixels (Laplacian variance, MAD noise estimator) with documented thresholds — verifiable by re-running the skill on the same input.
- `align` outputs the *measured* translation (dx/dy), comparable against the known synthetic offset.
- Skills are unit-tested (12 + 19 tests) and exercised through the agent (P1-B + Run 2); acceptance read-through: `reports/assignment3_skills_image_presentation.md`.
- Demo evidence: screenshots 01–06 (SHA-annotated where recorded).

## 7. Self-Code Mechanism (10 pts)

**Formal acceptance status (invariant; do not read further status from this README):**

| Stage | Status |
|---|---|
| CODE_GENERATED (LLM code generation) | **PASS** (2 attempts, 2 unique code versions, full SHA chain) |
| CODE_VALIDATED (AST static security check) | **PASS** (2 × 0 violations) |
| CODE_EXECUTED (sandbox execution) | **NOT VERIFIED** (3 × seccomp install failure, errno=22, fail-closed, zero execution) |
| CODE_VERIFIED (independent result verification) | **NOT VERIFIED** |
| Stage 10 | **SKIPPED** (no output to verify) |

> **PARTIAL — Code Generation and AST Validation Passed; Sandbox Execution Not Verified.**
> Generation/AST pass does **not** constitute successful execution. No failure record is hidden, no SKIPPED is written as PASS, and no security limit was relaxed to obtain a pass.

### 7.1 Capability gap detection (how the agent discovers "existing capabilities are insufficient")

1. **Task intake** — Stage 1 records the task: *remove periodic moiré interference from an image while preserving main structure* (self-designed test image: 960×540 real-photo crop + two documented synthetic periodic overlays — vertical grid u=0, v≈0.1429, amp=20; diagonal grid u=0.06, v=0.06, amp=14, phase=0.785 — with a pre-defined ground-truth clean reference and pre-defined verification thresholds).
2. **Read the existing Skills** — Stage 2 loads both SKILL.md files (SHAs recorded); their usage conditions show neither covers frequency-domain processing.
3. **Inspect the 11 Functions** — Stage 3: all 11 checked; none provides FFT/spectral filtering.
4. **Objective matching** — Stage 4: the CapabilityMatcher scores all **14 candidates** — 2 Skills + 11 Functions all `final=0` (G1 domain gate: task requires `frequency_domain`), `self_code_generation` `base=3, final=3` (S3 gap eligibility). `gap=True` is a matcher fact, **not** an LLM self-claim.
5. **Decision** — `chosen=self_code_generation` is dispatched only when the R2 gate passes: (a) existing candidates' max final ≤ 2, (b) structurally complete `self_code_justification` + `self_code_gap`, (c) matcher-authorized codegen final ≥ 3. LLM self-reported scores are structurally excluded from the record (forged-score test).

Live production evidence of this exact path: **Run 3** (§8.4) — the real LLM chose `self_code_generation` with justification *"No existing skill covers frequency-domain (FFT) filtering; moiré removal requires custom spectral notch/band-stop code"*, and the production agent honestly terminated `codegen_pending` (generation/execution live in the experimental pipeline by design).

### 7.2 LLM code generation

Real LLM (`Qwen3.8-27B-UD-Q4_K_M`, local, temperature 0.0, max_tokens 16384 — the model is a thinking model, so reasoning + code share the completion budget). Two attempts, both prompt + raw response preserved verbatim:

| Attempt | Prompt / completion tokens | Time | Code | Code SHA-256 (first 16) |
|---|---|---|---|---|
| 1 | 305 / 6948 | 39.73 s | 117 lines, adaptive FFT notch filter (DC exclusion, 3-stage adaptive threshold, local-max detection, peak clustering, conjugate-symmetric partners, Gaussian notches) | `ff44bdb5c9a8ba0c` |
| 2 | 381 / 5529 | 30.67 s | 69 lines, FFT notch filter (DC exclusion, percentile/median threshold, separable Gaussian-smoothed notch mask) | `c688547e84bcdd4a` |

Both codes: read `input.png`, process in the frequency domain, write `output.png`, print `{"status": "ok"}` — a genuine, self-contained implementation of exactly the designed task (no stub, no import-only). Stage record: `stages/stage_07_codegen.json` (SHA `814e81685f3a4ba3`); attempts: `codegen_attempt_{1,2}/`.

### 7.3 AST validation

`code_validator.py` allowlists `numpy`/`PIL`/`math` imports, enforces file-API paths to be the literals `input.png`/`output.png` only, and forbids `eval`/`exec`/`open`-with-dynamic-args/`getattr`/dunder access. **Result: 2 × 0 violations** (`stages/stage_08_code_validation.json`, SHA `43908940b7c0b108`).

### 7.4 Sandbox security architecture (kernel-enforced, 9 layers)

`sandbox_executor.py` + `sandbox_guard.py` (child-side, runs *as* the sandbox child, fail-closed):

1. Independent child process (`python -I <guard> <target>` — isolated mode, no user site, no PYTHONPATH).
2. **seccomp-BPF (kernel)**: 142 syscall numbers → `SECCOMP_RET_ERRNO(EPERM)` — all network syscalls, fork/clone/execve/wait, privilege syscalls, namespace/mount ops, ptrace, module load, fs mutation (incl. `chdir`/`fchdir`, which pins the cwd), IPC/pipe family.
3. **seccomp user notification (kernel)**: `openat` (257) → `SECCOMP_RET_USER_NOTIF`; a parent supervisor reads the path from child memory and allows only reads and writes **inside the sandbox workdir** — the write surface is kernel-enforced, not an AST promise.
4. `install_filter()` uses `SECCOMP_FILTER_FLAG_NEW_LISTENER`; **if the filter cannot be installed, the guard exits 77 and the target is NEVER executed** (fail-closed).
5. Filtered env (PATH + BLAS threads=1; no proxy, no secrets), `stdin=DEVNULL`, full stdout/stderr capture.
6. Timeout 120 s (SIGKILL).
7. RLIMITs (no root needed): CPU 90 s, address space 4 GiB, NOFILE 128, FSIZE 50 MiB.
8. Supervisor fail-closed: any supervisor anomaly leaves the child blocked until the timeout kill.
9. `output.png` copied out only on success; every run yields a complete `ExecutionRecord` (exit code, duration, seccomp install result, notification log, rlimits).

Honest limitation (never overclaimed): **no** network namespace / mount namespace / separate low-privilege account in this environment (unprivileged user namespaces are blocked by AppArmor `apparmor_restrict_unprivileged_userns=1`; no sudo; no container runtimes — measured, `workspace/output/codegen_demo/isolation_probe.json`). Network isolation is achieved by the kernel blocking all network syscalls (with test evidence), not by a netns.

### 7.5 Experimental pipeline & actual execution results (the honest part)

Pipeline: `codegen_pipeline/run_phase_c_demo.py` — 10 stages, each with input/output/status/error/timestamp/SHA. **Three** Stage 9 attempts are on record; none is marked as a success:

| Run | Guard used | Result |
|---|---|---|
| 2026-11-27 21:54, attempt 1 & 2 (human-approved degraded-sandbox flag; seccomp guard unchanged) | run-time snapshot, L108 `_BPF_JEQ_K = 0x50` (known-invalid encoding; STEP3-confirmed root-cause class: invalid opcode → kernel rejects with EINVAL) | **exit 77, `prctl(PR_SET_SECCOMP, NEW_LISTENER) failed: errno=22`, zero execution** (`stages/stage_09_sandbox_execution.json`, SHA `f0138298b8918f19`) |
| 2026-11-27 23:18, one-shot **approved rerun** (this session's Stage 3 verification; reused attempt-2 code, existing executor, working-tree guard SHA `3abc0c2ad249af21`, L108 = `0x15` fixed) | working-tree fixed guard | **exit 77, stderr byte-identical to both 21:54 failures** (`workspace/output/codegen_demo/stage9_10_approved_rerun_20261127/`: `stage_09_sandbox_execution.json` SHA `8f410058d57e7e15`, `stage_09_stderr.txt` SHA `99a6d9228e248bd8`, `execution_record.json` SHA `a0ac78e16961a337` — pre/post pipeline SHAs confirm zero pipeline modification) |

Stage 10 was **SKIPPED** in all cases (`skipped_codegen_failed` / `skipped_stage9_failed` — no output image to verify).

**Objective conclusion of the three failures** (full reasoning: `reports/self_code_remediation_plan.md` §6, `reports/assignment3_self_code_safety_assessment.md`):
- Failures 1–2 are consistent with the confirmed 0x50 invalid-encoding root-cause class (STEP3).
- Failure 3 (clean 0x15 encoding) shows the **encoding fix is necessary but not sufficient** in this environment; the "21:54 failures were purely the 0x50 bug" hypothesis is **not** supported by the third record.
- Boundary evidence: synthetic N×JEQ programs (prctl flags=0, **no** NEW_LISTENER) install successfully up to **402 instructions**; the real 147-instruction program **with** NEW_LISTENER is rejected; kernel `actions_avail` lists `user_notif`. The residual difference (NEW_LISTENER/user-notification install path vs. real jt/k content; the clean-147 + flags=0 combination was not tested) is **unlocated and, by ruling, will not be chased**.
- **Environment conditions** for a future successful run (remediation plan §5): any environment in which `prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, <147-instruction filter>, SECCOMP_FILTER_FLAG_NEW_LISTENER)` succeeds — e.g., a different distro/kernel build, or after the residual cause is located. Then the exact same driver (`stage9_10_approved_rerun_20261127/run_stage9_10.py`, SHA `9d373231523ed524`) reruns with zero code changes.
- No bypass, no policy change, no seccomp disabling, no direct execution of generated code, no fabricated success — at any point.

**What is done vs. not done (Self-Code, exact)** — Done: gap detection (objective), self-code decision (objective gate + real LLM choice in Run 3), LLM generation ×2 (real), AST validation ×2 (real), full 9-layer kernel sandbox *implementation*, pre-defined test assets & verification thresholds, complete failure records ×3. **Not done**: a single successful sandbox execution and the independent output verification that follows it — `NOT VERIFIED`, permanently labeled as such until a qualifying environment is approved.

## 8. REACT Agent Architecture

### 8.1 The per-round loop (Thought → Action → Observation → next decision)

```mermaid
flowchart TD
    T["THOUGHT — LLM analyzes [TASK] + [STATE] (real last observation)<br/>and the objective 14-candidate table (matcher scores, gates)"] --> D["emits single JSON: chosen + args + 14 candidate_considerations<br/>+ confidence + (if codegen) justification & gap"]
    D --> V["VALIDATOR chain: jsonschema -> R1 (all 14 ids) -> R2 (self-code gate)<br/>-> R3 (14 considerations) -> R4 (hard gates G2/G4/G5)"]
    V -- "fail: verbatim error, <=3 repair attempts, NEVER dispatched" --> T
    V -- pass --> A["ACTION — ReactExecutor single dispatch:<br/>Function | Skill subprocess | CODEGEN_PENDING (frozen)"]
    A --> O["OBSERVATION — success / verbatim error / environment_limited<br/>-> state.known / last_observation"]
    O -->|"next round: becomes [STATE] in the prompt"| T
    O -->|"stop: finished / max_rounds=12 / budget=40 / llm_invalid_exhausted=3 / codegen_pending"| F["FINAL — honest terminal status + full JSONL record"]
```

Guarantees: the record is persisted **only** after the full validation chain passes (failed rounds live verbatim in the summary `error_log`); LLM self-reported scores cannot enter the record; the executor never auto-retries; every round leaves `candidates` (14 rows with objective base/gates/final), `decision`, `candidate_considerations`, `raw_llm_content` (verbatim), and `outcome`.

### 8.2 Where the 14 candidates are proven per round

Each persisted round record contains **exactly 14 candidates** — verified by parsing the raw JSONL (this audit, 2026-11-27):

| Run | Rounds | Candidates per round | Composition (measured) |
|---|---:|---:|---|
| Run 2 (`run2_max_rounds_param_guessing/react_20261127T172119.jsonl`) | 12 | **14 in every round** | `skill: 2, function: 11, codegen: 1` |
| Run 3 (`run3_moire_codegen_gate/react_20261127T173229.jsonl`) | 1 | **14** | `skill: 2, function: 11, codegen: 1` |

### 8.3 The validator & objective matcher

- **Matcher**: base score from task-capability coverage (S0/S2/S3: codegen gets base 3 only when the gap is non-empty) + gates G1–G5 (domain, hardware, cost, consent, safety) → final. All 14 rows are stored per round — the teacher can see *why* each candidate was (in)eligible, not just the winner.
- **Validator R2 (self-code gate)**: as in §7.1; plus 5 counterexample tests, including *persistent LLM false claims → `llm_invalid_exhausted` with zero dispatch and zero file output*.

### 8.4 Real-LLM Run 1–3 (unscripted natural-language tasks; all failures preserved)

LLM: `Qwen3.8-27B-UD-Q4_K_M` via local llama-server `http://127.0.0.1:36293` (open-source; not a commercial API; not a mock), temperature 0.0. All production components unmodified; the only patch is a logging wrapper that records prompts/responses verbatim. Full report: `workspace/output/react_demo/demo_report.md`.

**Run 1 — honest failure (`llm_invalid_exhausted`)** — `run1_llm_invalid_exhausted_max_tokens_1024/`: 1 round, 3 LLM calls, max_tokens=1024. Call 1: complete JSON but `subgoal_type` outside the 15-value enum → validator rejected. Calls 2–3: truncated at the token limit (`finish=length`) → parse failed. Engine summary verbatim in the JSONL: *"round 1: all 3 attempts failed"*. Root cause: a 27B reasoning model cannot fit reasoning + full 14-candidate JSON in 1024 tokens. **Transparency note (honestly disclosed): the per-round decisions file referenced by Run 1's summary (`decisions/react_20261127T171529.jsonl`) was not persisted — the `decisions/` directory is empty. Run 1's verbatim LLM trace (`react_trace.jsonl`, 3 calls) and summary (`SHA 90283373f44d0941`) are complete; no historical record has been fabricated to fill the gap.**

**Run 2 — 12 rounds × 14 candidates (`max_rounds`)** — `run2_max_rounds_param_guessing/`: max_tokens=4096, 24 LLM calls. Per-round choices (from the decisions JSONL): round 1 chose `image_quality_analysis` with wrong arg name `image_path` → error observation; **round 2 self-corrected to `image` → REAL skill subprocess success (exit 0, 0.91 s; quality report: 4000×2248, laplacian_var=215.39, verdict.pass=true)**; rounds 3–12 chose `image_geometry_transform` with successive arg-name guesses (`rotation_degrees`, `input_image`, `rotation`, `input`+`angle`, …) — the geometry op needs `image`+`op`+`angle` correct simultaneously and the frozen 14-candidate table does not include per-skill parameter schemas, so the guesses never completed → `max_rounds`. This is a documented engine-level observation (prompt design), recorded, not hidden.

**Run 3 — capability gap → Self-Code actually chosen (`codegen_pending`)** — `run3_moire_codegen_gate/`: single-step moiré task, 1 round, 2 LLM calls. Matcher: 13 candidates `final=0` (G1: task requires `frequency_domain`); only `self_code_generation` `final=3` (S3). LLM call 1 rejected (enum), call 2 accepted — decision record verbatim:

```json
{
  "chosen": "self_code_generation",
  "confidence": "high",
  "self_code_justification": "No existing skill covers frequency-domain (FFT) filtering; moiré removal requires custom spectral notch/band-stop code",
  "self_code_gap": {
    "capability": "frequency_domain",
    "gap_statement": "No candidate provides FFT-based periodic artifact suppression; task requires custom frequency-domain filtering code"
  },
  "decision_reason": "Only self_code_generation (final=3) can handle frequency_domain moiré removal."
}
```

Outcome (verbatim): `status: aborted — CODEGEN_PENDING: self_code_generation chosen; code generation & execution deferred to CodeGen phase (not performed)`. The production agent honestly stopped at the accepted design boundary — it did not fake completion. This is the real, observed instance of the agent choosing **Self-Code from the 14 candidates**.

| | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Task | 3-step | 3-step | single-step moiré |
| Rounds / LLM calls | 1 / 3 | 12 / 24 | 1 / 2 |
| Termination | `llm_invalid_exhausted` | `max_rounds` | `codegen_pending` |
| Demonstrated path | validator fail-closed (tokens + enum) | parameter-guess loop; 1 real skill success; self-correction | capability gap → **Self-Code chosen** → CODEGEN_PENDING |
| Failure records | preserved verbatim | preserved verbatim | preserved verbatim |

**Decision-evidence report (5 pts)**: `reports/assignment3_react_decision_evidence.md` (SHA `f56a52771d9b893e`) — per-round tables of the 14-candidate set, choice, reason, action, observation, and next decision, including the real rejection incidents and the observation round-trip.

### 8.5 Testing evidence

106 ReAct-engine tests in `tests/test_react_engine.py` (skeleton 8, matcher 21, parser/validator 35, executor 19, main loop 15, CLI 3, Stage 2-C 5) + Integration A–D (multi-round, real Function/Skill subprocesses, prompt-driven scripted LLM): A inspect→quality→finish; B inspect→rotate→inspect→finish (real rotation file, dimensions swapped as expected); C inspect→quality→finish (real non-empty report); D codegen→`codegen_pending` (zero .py produced, 14-row table with only codegen final=3).

## 9. 11 Functions

| # | Function | Purpose | Use in this project | Evidence |
|---|---|---|---|---|
| 1 | `acquire_photo_pair` | Acquire exactly two images (local paths or URLs) for stitching | A2 pipeline step 1 (read-only reuse) | `evidence/function_execution_evidence.json` |
| 2 | `inspect_image` | Analyze one image (shape, dtype, channels, stats) | Integration A/B/C observation steps | same |
| 3 | `detect_keypoints` | Detect ORB keypoints + descriptors | A2 pipeline | same |
| 4 | `match_features` | Match two descriptor sets (BruteForce + ratio test) | A2 pipeline | same |
| 5 | `estimate_homography` | Estimate 3×3 homography from matches (RANSAC) | A2 pipeline | same |
| 6 | `stitch_images` | Warp + blend two images into a panorama | A2 pipeline | same |
| 7 | `evaluate_stitch` | Gate-based quality evaluation of a stitch result | A2 pipeline | same |
| 8 | `save_artifacts` | Persist panorama + visualizations + evaluation JSON (no overwrite) | A2 pipeline | same |
| 9 | `stt_transcribe` | Speech-to-text via local faster-whisper (real, offline) | audio wrapper via `function_adapters.py` | `evidence/stt_tts_evidence.json` |
| 10 | `tts_synthesize` | Text-to-speech via system espeak-ng (real, offline) | audio wrapper | same (+ `evidence/tts_phase2_evidence.wav`) |
| 11 | `audio_record` | Record N seconds from microphone (consent required; adapter refuses without consent) | audio wrapper | `evidence/stt_tts_evidence.json` |

- **Source**: functions 1–8 are A2 `src/tools/` **read-only reuse** (bridged by `a2_compat.py`; A2 stays frozen, A3 writes nothing into it); 9–11 wrap A2 audio APIs.
- **Registration**: `erixnet_a3/function_registry.py` (SHA `e51a16b54a00efa0`); `importable` ≠ execution success — `verified` is set only from this project's real execution evidence.
- **List evidence**: `evidence/function_registry_list.json` (11 ids). **Execution evidence**: `evidence/function_execution_evidence.json` (8-vision pipeline metrics), `evidence/stt_tts_evidence.json`, `evidence/run_evidence.log`.
- **Use in ReAct**: all 11 appear as `type: function` in the 14-candidate set of **every recorded round** (Run 2 × 12 rounds, Run 3) — see §8.2; the 8-vision pipeline's real execution is demonstrated in `workspace/output/evidence_update/…/artifacts/`.

## 10. Demo Screenshots

All 11 exist in `docs/assignment3/screenshots/` (verified this audit); relative paths work on GitHub:

| # | File | Shows |
|---|---|---|
| 01 | `docs/assignment3/screenshots/01_p1b_real_llm_decision_A.png` | P1-B task A: verbatim real-LLM decision trace + assertions (quality skill) — SHA `3f078f48dff19c80` |
| 02 | `docs/assignment3/screenshots/02_p1b_real_llm_decision_B.png` | P1-B task B: verbatim real-LLM decision trace + assertions (geometry skill) — SHA `36fb0acdce96598c` |
| 03 | `docs/assignment3/screenshots/03_skill1_quality_report.png` | Real quality-report JSON from Skill 1 — SHA `33308bc1d2ed3435` |
| 04 | `docs/assignment3/screenshots/04_skill2_rotate_io.png` | Rotate-90° input/output side-by-side (4000×2248 → 2248×4000, both file SHAs annotated) — SHA `35417f0ff8a71916` |
| 05 | `docs/assignment3/screenshots/05_skill2_five_ops.png` | All five geometry-operation outputs — SHA `a8739dc1d75c8adc` |
| 06 | `docs/assignment3/screenshots/06_skill1_four_reports.png` | Four real quality reports compared — SHA `199c5c438635692e` |
| 07 | `docs/assignment3/screenshots/07_14_candidates_matcher.png` | The 14-candidate matcher table (objective scores + gates) |
| 08 | `docs/assignment3/screenshots/08_react_runs_comparison.png` | Run 1–3 comparison |
| 09 | `docs/assignment3/screenshots/09_run2_self_correction.png` | Run 2 self-correction: wrong arg → error observation → corrected arg → real success |
| 10 | `docs/assignment3/screenshots/10_run3_codegen_pending.png` | Run 3: capability gap → Self-Code chosen → CODEGEN_PENDING (honest stop) |
| 11 | `docs/assignment3/screenshots/11_phase_c_pipeline_state.png` | Phase C pipeline state — faithfully shows the **stop point** (Stage 9 blocked), not a fabricated success |

No screenshot was re-made or altered for this submission; they were generated from the real runs cited in §5–§8.

## 11. Experimental Results & Verification

- **Full regression (2026-11-27, Stage 2-C final)**: `pytest tests/` → **178 passed, 3 skipped** (181 collected; the 3 skips are environment-conditional — local LLM endpoint unreachable — not regressions). No test was modified during the submission phase (17 production-file SHAs identical before/after, per the final acceptance report).
- **ReAct engine**: 106 tests (§8.5) + Integration A–D 5/5 PASSED (3.31 s) — `reports/stage2_a/stage2c_integration_report.md`.
- **Protected assets**: manifest gate 115 = 113 OK + 2 known accepted diffs (`conftest.py`, `test_function_registry.py` — intentional P1-B changes, documented); `evidence/` 41 files, zero changes during submission.
- **Real-LLM ReAct Demo (Run 1–3)**: all three runs fully persisted (decisions JSONL + verbatim traces + summaries + SHAs in `demo_report.md`), including 1 real skill subprocess success (Run 2 round 2) and 1 real CODEGEN_PENDING trigger (Run 3).
- **Experimental CodeGen Pipeline**: Stages 1–8 executed for real (task / 2 Skills read / 11 Functions inspected / 14-candidate matching / gap decision / 2 LLM generations / 2× AST pass); **Stage 9 blocked 3× (exit 77, errno=22 — NOT VERIFIED), Stage 10 SKIPPED** (§7.5). Pipeline self-SHAs: 8/9 identical before/after (the 1 documented difference = the post-run guard encoding fix, backup on file).
- **No performance claims without evidence**: every number above is reproducible from the cited paths; nothing planned is written as delivered.

## 12. Project Directory Structure

```
assignment3_advanced_agent/
├── README.md
├── erixnet_a3/                    # A3 production code (ReAct engine, registries, adapters)
│   ├── react/                     #   react_agent / capability_matcher / decision_logger / react_executor
│   ├── function_registry.py       #   11 Functions
│   ├── skill_registry.py          #   2 Skills
│   ├── function_adapters.py       #   audio wrappers
│   ├── a2_compat.py               #   A2 read-only bridge
│   └── agent_controller.py
├── skills/                        # ★ the 2 Agent Skills (SKILL.md + scripts/)
│   ├── image_quality_analysis/
│   └── image_geometry_transform/
├── codegen_pipeline/              # ★ Experimental CodeGen Pipeline (independent; zero production changes)
│   ├── make_test_asset.py / codegen_generator.py / code_validator.py
│   ├── sandbox_guard.py / sandbox_executor.py / result_verifier.py
│   ├── run_phase_c_demo.py        #   10-stage orchestrator
│   └── seccomp_rseq_experiment/   #   BPF root-cause experiment (STEP1/STEP3 reports)
├── tests/                         # 181 collected (178 passed + 3 skipped), incl. test_react_engine.py
├── scripts/                       # run_erixnet_agent.py (production CLI) + demo helpers
├── docs/
│   ├── assignment3/
│   │   ├── screenshots/           # ★ 11 demo screenshots (01–11)
│   │   └── demo/run_react_demo.py #   ReAct demo driver (standalone, not production code)
│   └── (design docs, decision-record schema, architecture)
├── evidence/                      # ★ 41 evidence files (registry lists, skill outputs, P1-B tests, ...)
├── reports/                       # ★ all stage reports + 8 assignment-3 acceptance/index/audit reports
│   ├── assignment3_final_evidence_index.md
│   ├── assignment3_submission_freeze_audit.md
│   ├── self_code_remediation_plan.md
│   └── ... (stage2_a/, stage2_preimplementation_audit/, backups/)
└── workspace/
    ├── input/                     # real photos (real_left.jpg, blur_real.jpg, ...)
    └── output/
        ├── pytest/p1b_20261127_004010_d713/   # P1-B agent task outputs
        ├── react_demo/            # ★ Run 1–3 (demo_report.md + per-run records)
        └── codegen_demo/
            ├── run_20261127_215446/           # Phase C run: stages 01–10, attempts, sandbox dirs
            └── stage9_10_approved_rerun_20261127/  # ★ approved one-shot rerun (3rd failure record)
```

## 13. How to Run

```bash
# Environment (offline): venv with pytest + jsonschema (rebuild notes: reports/stage2_a/CHECKPOINT.md)

# Full test suite (offline, no LLM needed)
python -m pytest tests/ -v

# Stage 2-C multi-round integration (real Function/Skill subprocesses)
python -m pytest tests/test_react_engine.py -k "S2C" -v

# Production ReAct CLI (needs a local LLM endpoint; override via ERIXNET_LLM_* env)
python scripts/run_erixnet_agent.py --task "檢查這張照片的影像品質" \
    --input workspace/input/blur_real.jpg --out-dir output/react_demo
# exit: 0=finished, 1=other termination, 2=usage

# ReAct demo (real LLM endpoint required; script defaults to the endpoint used for Run 1–3)
python docs/assignment3/demo/run_react_demo.py

# Experimental CodeGen Pipeline (10 stages; stage 6 security gate stops by default)
python codegen_pipeline/run_phase_c_demo.py            # stages 1–5 + gate stop (exit 10)
# A full stage 7–10 run additionally requires an explicit human-approved degraded-sandbox flag
# and — for Stage 9 to succeed — an environment where the NEW_LISTENER seccomp install succeeds (§7.5).
```

Notes: the default CLI endpoint is the frozen production value (33549); the demo script uses the endpoint that served Run 1–3 (36293, `Qwen3.8-27B-UD-Q4_K_M`). Offline tests are fully re-runnable; the three sandbox failures are *expected* in environments where the NEW_LISTENER install is rejected — the guard fail-closes (exit 77) by design.

## 14. Evidence Index

| Report / index | SHA-256 (first 16) | Role |
|---|---|---|
| `reports/assignment3_submission_freeze_audit.md` | `be4b866eb07b0d81` (pre self-reference line) | **Final freeze audit (this submission)** — 8-item read-only check, rubric mapping, pre-commit notes |
| `reports/assignment3_final_evidence_index.md` | `775669872b5c22b0` | Final evidence index — 5-rubric → evidence mapping + SHA master table |
| `reports/assignment3_final_rubric_audit.md` | `5d15e3bd2ffc09be` | Final rubric audit (10 required checks + 5-item matrix) |
| `reports/assignment3_react_decision_evidence.md` | `f56a52771d9b893e` | ReAct 5-pt / decision-evidence 5-pt main evidence (per-round tables) |
| `reports/assignment3_skills_image_presentation.md` | `40ae7542f8fc1e5a` | Skills 6-pt + image 4-pt acceptance file (SHA table + reproduction steps) |
| `reports/assignment3_self_code_safety_assessment.md` | `5b5a8c019bb42eaa` | Self-Code 9-layer security architecture + formal NOT VERIFIED status |
| `reports/assignment3_userns_environment_assessment.md` | `962dc5d146c615e9` | User-namespace feasibility (read-only; AppArmor blocks unprivileged userns) |
| `reports/self_code_remediation_plan.md` | `497be272057cbd6c` | Self-Code evidence inventory (A–G), SHA table, environment requirements (§5) |
| `reports/assignment3_evidence_index.md` | `bc3506e5df01a7b2` | Early index (preserved as history; superseded) |

Key run artifacts: `workspace/output/codegen_demo/run_20261127_215446/` (stages 01–10 JSONs — stage_05 `22c1ff5b49e07ed2`, stage_07 `814e81685f3a4ba3`, stage_08 `43908940b7c0b108`, stage_09 `f0138298b8918f19`, stage_10 `3ee20c16ed818090`, `phase_c_report.json` `25101052e44814f8`) and `stage9_10_approved_rerun_20261127/` (§7.5). ReAct: `workspace/output/react_demo/` (SHA table in `demo_report.md`). Skills/image: §5/§6/§10 paths.

## 15. Assignment Grading Checklist

| Rubric (points) | Where in this README | Primary evidence | Status |
|---|---|---|---|
| 2 Agent Skills + open-source agent test + purposes (6) | §5 | `evidence/p1b_agent_skill_test/` (A/B/E real LLM + real skill), SKILL.md files w/ SHAs | **VERIFIED** |
| Image-processing task using ≥1 Skill (4) | §6 | 4 quality reports + 5 geometry outputs + P1-B agent outputs + screenshots 01–06 | **VERIFIED** |
| Self-Code: read skills → gap → decide → LLM generate → use for image task (10) | §7 | Stage 1–10 JSONs; 2 generations + 2× AST pass; **3× sandbox exit-77 records; Stage 10 skipped** | **PARTIAL** — generation & validation PASS; execution NOT VERIFIED (honestly labeled) |
| ReAct expansion: every decision from 2S + 11F + Self-Code (5) | §8 | Run 2: 12 rounds × 14 candidates (measured); Run 3: 14 candidates, Self-Code chosen | **VERIFIED** |
| Decision evidence: candidates / choice / reason / action / observation / next decision (5) | §8.2, §8.4 | Per-round records (candidates, decision, considerations, raw LLM content, outcome) + `assignment3_react_decision_evidence.md` | **VERIFIED** |

## 16. Limitations & Future Work

| Item | Status | Note / next step |
|---|---|---|
| Self-Code sandbox execution | **NOT VERIFIED** (3× errno=22, incl. approved rerun with fixed guard) | Requires an environment where the NEW_LISTENER install succeeds (remediation plan §5); the same driver reruns with zero code changes. Not chased further by ruling. |
| Self-Code independent verification | **NOT VERIFIED** (Stage 10 SKIPPED — no output) | Follows automatically from the line above. |
| Real-LLM T1–T4 formal test set | NOT EXECUTED (not approved) | Controlled demo Run 1–3 provides multi-round real-behavior evidence; `scripts/run_erixnet_agent.py` is ready. |
| Self-Code inside the Production Agent | Not implemented (explicitly not approved) | Would require a change plan + approval for `ReactExecutor`; production boundary (CODEGEN_PENDING) is the accepted design. |
| Frozen prompt lacks per-skill parameter schemas | Known engine-level limitation (exposed by Run 2) | Changing the frozen prompt = modifying an accepted module → change plan + approval required. |
| Sandbox isolation level | Kernel seccomp (142 syscalls + USER_NOTIF write gating) + process-level + RLIMITs — **not** OS-namespace level | userns blocked by AppArmor in this environment (measured); netns/mount isolation can be enabled where userns is available. Network is kernel-blocked, not netns-isolated. |
| Commercial AI agent testing | Not used | Open-source route chosen deliberately (§5.4, auditable endpoint/model/tokens); a commercial cross-check would be extra work. |
| Run 1 per-round decisions file | Not persisted (referenced file missing; `decisions/` empty) | Disclosed here and in the freeze audit; Run 1's verbatim LLM trace + summary are complete; no record was fabricated. |
| Repo size | 779 MB total, of which `workspace/` ≈ 736 MB (pytest artifacts, incl. many duplicated 12.6 MB panorama PNGs) | **Before committing**: add a `.gitignore` for `workspace/output/pytest/` artifacts (or commit selectively: source + `skills/` + `reports/` + `docs/assignment3/` + `evidence/` + `README.md`). `__pycache__`/`.pytest_cache` are already ignored. |

---

*README history: created 2026-11-27 (Documentation & Evidence Packaging); Final Submission update (evening): Experimental CodeGen Pipeline + security gate; Skills/Image presentation update (late night): screenshots 01–06 + presentation reports; Final Delivery update: Self-Code four-tier honest status (Option 0). **This version (Final Authoring, 2026-11-27): restructured into the 16-section submission layout (English primary), Stage 9 failure count corrected from 2 to 3 per the approved one-shot rerun (`stage9_10_approved_rerun_20261127/`), Run 1 decisions-file gap disclosed, 11-Functions table, grading checklist, and pre-commit notes added. Pre-rewrite backup: `reports/backups/README.md.pre-final-authoring_20261127` (SHA `6e5baae658418b70`). All SHAs, test counts, and paths above are verifiable at the cited locations. Per-item evidence matrix: `reports/assignment3_final_evidence_index.md`; freeze audit: `reports/assignment3_submission_freeze_audit.md`.*
