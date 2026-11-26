# EriXNet Phase 7.6 — Final End-to-End Validation

**Date:** 2026-11-26 · **Baseline:** Phase 1–7.5 (637 tests, 71 frozen files)
**New tests:** 37 (`tests/e2e/test_phase7_6_final_e2e.py`) · **Full regression: 673 passed, 1 skipped, 0 failed**

## 1. Test-class taxonomy (levels kept strictly separate)

| Test type | Where | What it proves |
|---|---|---|
| Unit | Phases 1–6 suites (333) | single-module behavior |
| Integration | Phases 7.1–7.5 suites (304) | multi-module wiring |
| Fake E2E | 7.5 `f01` (in regression) | FakeSTT/FakeTTS + real agent, full voice loop |
| Real Image E2E | `tests/e2e` **A** (a1–a2) | real images + real agent, F1–F7 |
| Real Voice E2E | `tests/e2e` **B** (b1–b2) | Whisper standalone metrics; full voice E2E = **NOT RUN** (no human task sample) |
| Reliability | `tests/e2e` **C** (c1–c23) + **D** (d1–d10) | failure scenarios, repeat, isolation, recovery |

## 2. Demo input data (honestly marked)

- `data/demo_input/synthetic_left.png` / `synthetic_right.png` — 128×96 seeded
  noise, 12 px shift, genuine overlap. **Marked `synthetic`** in
  `data/demo_input/provenance.json` (type=synthetic, user_data=false).
- No network downloads, no modification of `data/input/` (empty) or `images/` (empty).
- Real user photos, when provided, drop into the same flow unchanged.

## 3. Real-Image E2E (a1: measured live run)

Task: `請幫我拼接這兩張圖片，並評估拼接結果。` (F1–F7, wants_eval=true)

| Stage | Measured |
|---|---|
| Tool sequence | inspect ×2 → detect_keypoints ×2 → match → homography → stitch → evaluate |
| F3 keypoints | left **284**, right **278** |
| F4 good matches | **162** |
| F5 inliers | **161**, homography success |
| F6 panorama | 108×128, **decodable** (128, 108, 3) |
| F7 | quality_pass=**True**, panorama_valid=**True**, 13 824 px, inlier_ratio 1.0, coverage 0.961 |
| Final state | COMPLETED · JSONL: 18 events, complete |

a2 repeats the identical flow on a second tmp_path: same outcome.

## 4. Real Voice — separation of "model runs" vs "model recognizes"

`b2` measured both existing recordings with the real WhisperSTT (small, CPU int8):

| File | dur | peak | RMS | ok | text | lang | time |
|---|---|---|---|---|---|---|---|
| record_20261126_125304.wav | 5.00 s | 0.0000 | 0.00000 | False | '' | nn (no speech) | 47.3 s |
| record_20261126_125946.wav | 5.00 s | 1.0000 | 0.15268 | True | 'you' | en | 2.4 s |

- **Model runs: PASS** (load, inference, language detection, no-speech detection).
- **Model recognizes a usable task: FAIL on available samples** — one is pure
  silence; the other yields "you" (en), not a stitch task. Texts are recorded
  verbatim; nothing hand-edited.
- `b1` (full Real Voice E2E): **NOT RUN** — skipped by design; no human voice
  sample containing the task exists. FakeSTT/eSpeak are **not** substitutes.

### Recording spec for the user (to unblock b1)

WAV · mono · 16 kHz · PCM · 5–15 s · normal speaking volume · no background
music · no long silence. Suggested content (zh):
**「請幫我拼接這兩張圖片，並評估拼接結果。」** or (en):
"Please stitch these two images and evaluate the result."
Drop the file into `data/voice_samples/` (or any path) and tell me the path —
`b1` auto-discovers `data/voice_samples/*.wav`.

## 5. Failure scenarios (C, 23/23 pass) — observed behavior

Input (c1–c10): no image → E_NO_IMAGE; one image → E_IMG_NOT_FOUND (missing_or_invalid=["image2"]); missing path → E_IMG_NOT_FOUND; bad extension → E_IMG_FORMAT; undecodable bytes → E_IMG_FORMAT; missing audio → E_AUDIO_MISSING; unsupported audio format → E_AUDIO_FORMAT; real silence WAV through real Whisper → no-speech → E_STT_EMPTY (agent **never** runs); STT empty → E_STT_EMPTY; STT exception → E_STT_FAIL. Every case: correct error, no success message, no spurious agent run, JSONL recorded, no residue.

Agent/tools (c11–c18): unknown intent → planner error, 0 tool runs; F3 no keypoints (48×64 solid) → clean stop, steps logged; F4 insufficient matches → clean stop; F5 homography failure → error surfaced; F6 stitch failure → error surfaced; F7 without panorama → `success=True` (evaluation ran) + `quality_pass=False`, `panorama_valid=False`; F7 missing file → same verdict; F6 stale path in the **formal chain** → invalidation note + re-execution + file recreated + decodable.

Voice out (c19–c23): TTS exception → task result preserved (TTS-stage error only); TTS garbage (undecodable WAV) → E_TTS_FAIL, failure recorded; TTS empty file → E_TTS_FAIL; TTS structured `success=False` → completes as task-success-with-TTS-error; STT language=None → TTS engine received the **default "zh"** (spy-verified on the factory call).

## 6. Stability & isolation (D, 10/10 pass)

d1 same images ×3: 3× success, 3 distinct task_ids, 3 independent JSONL.
d2 task_id isolation: logs/panoramas/caches per task, no cross-read.
d3 sequential tasks (different image sets): both full F1–F7.
d4 failed task → next task unaffected. d5 TTS-failed task → next TTS works.
d6 cache HIT: registry-level, identical args — **key re-anchoring** observed
(absent-file path key at store → present-file content key): 1st post-agent call
MISS (re-key), 2nd call **HIT**, identical panorama, decodable.
d7 stale repair: unlink panorama → MISS + `invalidated` note → recreated, decodable.
d8 one JSONL per task, all parseable. d9 no duplicate agent runs.
d10 per-task output names, no overwrite (3 runs, 3 distinct panorama files).

> Thread safety was **not** verified — concurrent tasks are not claimed.

## 7. Fake E2E (regression)

7.5 `f01` (FakeSTT + FakeTTS + real agent, full F1–F7 + voice loop) passes in
every full regression run (part of the 673).

## 8. Integrity

- Full regression: **673 passed, 1 skipped (b1, by design), 0 failed** (= 637 + 37).
- SHA-256: **71/71 frozen files OK** (`backup_phase76/phase76_baseline.sha256`).
- Git: `week11/assignment2_multimodal_agent/` untracked; **0 tracked A2 files modified**; no commit/branch/stash.
- Pollution: `data/input/` 0 files, `images/` 0 files, `cache_data/` empty,
  `outputs/audio/` unchanged (2 recordings + 2 Phase-7.5 response WAVs); all
  7.6 test I/O went to tmp_path; original recordings' hashes recorded
  (125304: 262d1f34…, 125946: d79d6511…).

## 9. Findings & notes (no frozen code modified)

1. **F7 error semantics** (observation, Phase 4 frozen): on missing/invalid
   panorama, `evaluate_stitch` returns `success=True` (the evaluation ran) with
   `quality_pass=False` and `metrics.panorama_valid=False`; `error` stays `None`.
   Consumers must gate on `quality_pass`/metrics, not `success`. Tests assert the
   actual contract.
2. **Cache key re-anchoring** (Phase 5 frozen behavior): when the panorama file
   did not exist at store time, the key is the path string; once the file exists,
   the key becomes content-based — the first registry call after an agent run is
   therefore MISS (re-key), the next is HIT. Expected, documented in d6/c18.
3. **Gateway metadata** (Phase 7.5 frozen): `VoiceTaskResult.metadata["tts"]`
   records `language_used: None` always; the effective language fallback happens
   in `_speak` via `_map_tts_language`. c23 verifies the fallback by spying the
   factory call instead.
4. **ICM single image** (Phase 7.2 frozen): one of two required inputs missing
   → `E_IMG_NOT_FOUND` with `missing_or_invalid` detail (not `E_NO_IMAGE`).

## 10. Verdict

| Level | Result |
|---|---|
| Unit | **PASS** (333, regression) |
| Integration | **PASS** (304, regression) |
| Fake E2E | **PASS** (7.5 f01 in regression) |
| Real Image E2E | **PASS** (a1–a2, measured F1–F7) |
| Real Voice E2E | **NOT RUN** (no human task sample; model-runs proven in b2) |
| Reliability | **PASS** (C 23/23, D 10/10) |

Phase 7.6 stopped here, per spec. No Phase 8, no UI, no frozen-core changes.
Pending: human voice sample to complete Real Voice E2E (spec §五 A).
