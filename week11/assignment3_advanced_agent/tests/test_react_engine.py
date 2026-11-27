"""ReAct engine tests (Stage 2-A Step 1: SKELETON SMOKE only).

These smoke tests verify the Step-1 skeleton: imports, public surface,
fixed parameter values (design §0), the frozen CODEGEN_PENDING contract,
interface boundaries (NotImplementedError), and the Phase 1 safety rule
that no generated-code execution path exists in the new modules.

They are ADDITIONAL to the Stage 2-C targets (29 unit + 4 integration,
per approved Q-C1.5). The 29/4 arrive with the implementation steps.
No LLM is used; no evidence/ is written; out-of-test writes: none.
"""

from __future__ import annotations

import dataclasses
import inspect
import pathlib

import pytest

REACT_SRC = (
    pathlib.Path(__file__).resolve().parent.parent
    / "erixnet_a3"
    / "react"
)


class TestS2AStep1SkeletonSmoke:
    def test_subpackage_imports(self):
        import erixnet_a3.react as react  # noqa: F401

        assert hasattr(react, "run_react_task")
        assert hasattr(react, "AdvancedAgent")

    def test_public_exports_present(self):
        import erixnet_a3.react as react

        for name in react.__all__:
            assert hasattr(react, name), f"missing public export: {name}"

    def test_design_section1_q10_path_alias(self):
        # Q10-approved path: erixnet_a3.react.advanced_agent.run_react_task
        from erixnet_a3.react.advanced_agent import (  # noqa: F401
            run_react_task,
        )

    def test_candidate_id_enum_alignment(self):
        import json

        from erixnet_a3.react.capability_matcher import CANDIDATE_IDS

        schema = json.loads(
            (REACT_SRC.parent.parent / "docs" / "decision_record_schema.json")
            .resolve()
            .read_text(encoding="utf-8")
        )
        frozen = schema["properties"]["candidates"]["items"]["properties"]["id"]["enum"]
        assert set(CANDIDATE_IDS) == set(frozen)
        assert len(CANDIDATE_IDS) == 14 == len(set(CANDIDATE_IDS))

    def test_config_defaults_match_design_section0(self):
        from erixnet_a3.react.react_agent import ReactConfig

        c = ReactConfig()
        assert (c.max_rounds, c.calls_per_round_max, c.llm_budget_per_task, c.skill_timeout_s) == (
            12, 3, 40, 300
        )

    def test_codegen_pending_frozen_contract(self):
        from erixnet_a3.react.react_executor import CODEGEN_PENDING_RESULT

        assert CODEGEN_PENDING_RESULT == {
            "status": "codegen_pending",
            "deferred_to": "codegen_phase",
        }

    def test_candidate_score_shape(self):
        from erixnet_a3.react.capability_matcher import (
            CandidateRuntimeStatus,
            CandidateScore,
        )

        cs = CandidateScore(
            id="self_code_generation",
            type="self_code",
            verified=False,
            base=0,
            gates=[],
            final=0,
            reason="",
            runtime_status=CandidateRuntimeStatus(
                runtime_importable=True,
                runtime_available=True,
                unavailable_reason=None,
                current_execution_status="pending",
            ),
        )
        assert [f.name for f in dataclasses.fields(CandidateScore)] == [
            "id", "type", "verified", "base", "gates", "final", "reason", "runtime_status",
        ]
        assert [f.name for f in dataclasses.fields(CandidateRuntimeStatus)] == [
            "runtime_importable", "runtime_available",
            "unavailable_reason", "current_execution_status",
        ]

    # Step 5 note (2026-11-27): the AdvancedAgent.run() NotImplementedError
    # assertion (the final transitional interface assertion) was removed
    # here — the ReAct main loop is now implemented per the Step 5
    # authorization (same transitional handling as Steps 2/3/4; backups at
    # reports/stage2_a/backups/*.pre-step5). Exact diff recorded in
    # reports/stage2_a/s2a_step5_advanced_agent_report.md. With it, all
    # Step-1 skeleton interface assertions are spent; the remaining smoke
    # tests (imports, exports, config, frozen contract, safety scan)
    # unchanged.

    def test_no_generated_code_execution_path(self):
        # Part D.6–D.9: Phase 1 must contain no eval/exec/dynamic-import/
        # subprocess-exec-of-generated-code path in the new modules.
        for py in REACT_SRC.glob("*.py"):
            src = py.read_text(encoding="utf-8")
            assert "eval(" not in src, py.name
            assert "exec(" not in src, py.name
            assert "__import__(" not in src, py.name
            assert "os.system(" not in src, py.name


# ---------------------------------------------------------------------------
# Stage 2-A Step 2 — CapabilityMatcher (IMPLEMENTED) deterministic tests.
# Coverage per Step 2 authorization §4 (items 1–17). All expectations are
# computed from the frozen rules (architecture §5, audits 07/08) and are
# asserted EXACTLY — no tolerance, no LLM, no evidence writes.
# ---------------------------------------------------------------------------

TASK_S0 = "請幫我處理一下這個檔案"          # no lexicon L hit -> D(task)=∅
TASK_S2 = "檢查這兩張照片的影像品質"        # D={image_quality}, gap=∅
TASK_S3 = "移除這兩張照片上的周期性網紋（Moiré）"  # D={frequency_domain}, gap≠∅
TASK_AUDIO = "錄下現場的環境音"             # D={audio_recording}
ST_IMAGES = {"input_images": ["a.jpg", "b.jpg"]}


def _make_matcher(task: str, state: dict | None = None):
    from erixnet_a3.function_registry import get_registry
    from erixnet_a3.react.capability_matcher import CapabilityMatcher
    from erixnet_a3.skill_registry import SkillRegistry

    return CapabilityMatcher(task, dict(state or {}), get_registry(), SkillRegistry())


def _row(rows, cid: str):
    return next(r for r in rows if r.id == cid)


def _schema():
    import json

    return json.loads(
        (REACT_SRC.parent.parent / "docs" / "decision_record_schema.json")
        .resolve()
        .read_text(encoding="utf-8")
    )


class TestS2AStep2CapabilityMatcher:
    # 1. 14-candidate completeness + R2(a) ids vs Frozen Schema enum.
    def test_14_candidate_ids_complete(self):
        from erixnet_a3.react.capability_matcher import CANDIDATE_IDS

        rows = _make_matcher(TASK_S2, ST_IMAGES).match()
        assert len(rows) == 14
        assert [r.id for r in rows] == list(CANDIDATE_IDS)
        assert len({r.id for r in rows}) == 14
        enum = _schema()["properties"]["candidates"]["items"]["properties"]["id"]["enum"]
        assert set(r.id for r in rows) == set(enum)

    # 3. Frozen capability vocabulary L is pinned (Q-C1.3: change = new approval).
    def test_frozen_capability_lexicon_L(self):
        from erixnet_a3.react.capability_matcher import (
            CAPABILITY_LEXICON,
            PROVIDED_DOMAIN_UNION,
        )

        assert set(CAPABILITY_LEXICON) == {
            "frequency_domain", "image_quality", "geometry_transform",
            "keypoint_detection", "feature_matching", "homography",
            "stitching", "stitch_evaluation", "image_acquisition",
            "artifact_saving", "stt", "tts", "audio_recording",
        }
        assert "fft" in CAPABILITY_LEXICON["frequency_domain"]
        assert "網紋" in CAPABILITY_LEXICON["frequency_domain"]
        # frequency_domain is NOT provided by any of the 13 tools (T4 basis).
        assert "frequency_domain" not in PROVIDED_DOMAIN_UNION

    # 2. G1 on all 13 tools for a non-provided-domain task (architecture §5.2/T4).
    def test_g1_applies_to_thirteen_tools_on_moire(self):
        rows = _make_matcher(TASK_S3).match()
        from erixnet_a3.react.capability_matcher import CANDIDATE_IDS

        for cid in CANDIDATE_IDS[:13]:
            r = _row(rows, cid)
            assert "G1" in r.gates, cid
            assert r.final <= 1, cid
            assert r.base == 0, cid

    # 2/4. Base score from ORIGINAL task text (authoritative input) — exact.
    def test_quality_task_exact_tool_scores(self):
        rows = _make_matcher(TASK_S2, ST_IMAGES).match()
        for cid in ("inspect_image", "image_quality_analysis"):
            r = _row(rows, cid)
            assert r.base == 5 and r.final == 5 and r.gates == [], cid
        r = _row(rows, "detect_keypoints")
        assert r.base == 0 and r.final == 0 and "G1" not in r.gates

    # 2. G2 — prerequisite missing from state.
    def test_g2_missing_prerequisite(self):
        rows = _make_matcher(TASK_S2, {}).match()
        for cid in ("inspect_image", "image_quality_analysis"):
            r = _row(rows, cid)
            assert "G2" in r.gates and r.final <= 1, cid

    # 2. G3 — unverified candidate (synthetic ledger via monkeypatch).
    def test_g3_unverified_caps_at_2(self, monkeypatch):
        import erixnet_a3.react.capability_matcher as cm

        monkeypatch.setattr(  # type: ignore[arg-type]
            cm,
            "VERIFIED_LEDGER",
            {c: False for c in cm.CANDIDATE_IDS if cm.CANDIDATE_TYPE[c] != "codegen"},
        )
        rows = _make_matcher(TASK_S2, ST_IMAGES).match()
        r = _row(rows, "inspect_image")
        assert "G3" in r.gates and r.base == 5 and r.final == 2

    # 2. G4 — audio_record without consent = 0.
    def test_g4_audio_consent(self):
        rows = _make_matcher(TASK_AUDIO, {}).match()
        r = _row(rows, "audio_record")
        assert "G4" in r.gates and r.final == 0
        rows2 = _make_matcher(TASK_AUDIO, {"consent": True}).match()
        r2 = _row(rows2, "audio_record")
        assert "G4" not in r2.gates and r2.base == 5 and r2.final == 5

    # 2. G5 — equivalent artifact already present = 0.
    def test_g5_equivalent_artifact_present(self):
        st = dict(ST_IMAGES)
        st["inspection"] = {"ok": True}
        rows = _make_matcher(TASK_S2, st).match()
        for cid in ("inspect_image", "image_quality_analysis"):
            r = _row(rows, cid)
            assert "G5" in r.gates and r.final == 0, cid

    # 5. S0: D(task) = ∅.
    def test_s0_no_domain(self):
        m = _make_matcher(TASK_S0)
        from erixnet_a3.react.capability_matcher import CANDIDATE_IDS

        assert m.codegen_state == "S0"
        rows = m.match()
        assert (_row(rows, "self_code_generation").base,
                _row(rows, "self_code_generation").final) == (0, 0)
        assert all(_row(rows, c).base == 0 for c in CANDIDATE_IDS[:13])

    # 6. S2: D(task) ≠ ∅ ∧ gap = ∅.
    def test_s2_coverable(self):
        m = _make_matcher(TASK_S2, ST_IMAGES)
        assert m.codegen_state == "S2"
        r = _row(m.match(), "self_code_generation")
        assert (r.base, r.final) == (2, 2)

    # 7. S3: gap(task) ≠ ∅ (eligibility).
    def test_s3_gap(self):
        m = _make_matcher(TASK_S3)
        assert m.codegen_state == "S3"
        r = _row(m.match(), "self_code_generation")
        assert (r.base, r.final) == (3, 3)

    # 8. S3 feasibility not met (gap empty) -> no upgrade, even with a
    #    LLM custom_algorithm claim (counter-example 2 of audit 07).
    def test_s3_not_upgradable_when_gap_empty(self):
        m = _make_matcher(TASK_S2, ST_IMAGES)
        assert m.codegen_state == "S2"
        r = _row(m.match(), "self_code_generation")
        assert r.final == 2
        from erixnet_a3.react.capability_matcher import CapabilityMatcher

        assert CapabilityMatcher.is_codegen_claim_mismatch(
            "custom_algorithm", m.codegen_state) is True

    # 9. subgoal_type is never a score input (structural + determinism).
    def test_subgoal_type_not_a_score_input(self):
        from erixnet_a3.react.capability_matcher import CapabilityMatcher

        params = set(inspect.signature(CapabilityMatcher.__init__).parameters)
        assert params == {
            "self", "task", "state", "function_registry", "skill_registry",
        }
        a = _make_matcher(TASK_S2, ST_IMAGES).match()
        b = _make_matcher(TASK_S2, ST_IMAGES).match()
        assert [(r.id, r.base, tuple(r.gates), r.final) for r in a] == \
               [(r.id, r.base, tuple(r.gates), r.final) for r in b]

    # 10. LLM-forged candidate scores cannot enter the authoritative rows.
    def test_llm_forged_scores_cannot_enter(self):
        from erixnet_a3.react.capability_matcher import CandidateScore

        fields = {f.name for f in dataclasses.fields(CandidateScore)}
        assert "llm_score" not in fields and "claimed_score" not in fields
        # LLM might claim 5; authoritative S3 final is exactly 3.
        r = _row(_make_matcher(TASK_S3).match(), "self_code_generation")
        assert r.final == 3

    # 11. codegen_claim_mismatch flag (Q-C1.4 / audit 07 §4).
    def test_codegen_claim_mismatch(self):
        from erixnet_a3.react.capability_matcher import CapabilityMatcher

        f = CapabilityMatcher.is_codegen_claim_mismatch
        assert f("custom_algorithm", "S2") is True
        assert f("custom_algorithm", "S0") is True
        assert f("custom_algorithm", "S3") is False
        assert f("image_quality", "S3") is False

    # 12/13. CodeGen gates=[] and final==base in ALL states (Option B).
    def test_codegen_gates_empty_and_final_equals_base(self):
        for task, st in ((TASK_S0, {}), (TASK_S2, ST_IMAGES), (TASK_S3, {})):
            m = _make_matcher(task, st)
            r = _row(m.match(), "self_code_generation")
            assert r.gates == [], m.codegen_state
            assert r.final == r.base, m.codegen_state

    # 14. R2(a): candidate ids == Frozen Schema enum (14, unique).
    def test_r2a_ids_match_schema_enum(self):
        from erixnet_a3.react.capability_matcher import CANDIDATE_IDS, CANDIDATE_TYPE

        enum = _schema()["properties"]["candidates"]["items"]["properties"]["id"]["enum"]
        assert set(CANDIDATE_IDS) == set(enum)
        assert len(enum) == 14 and len(set(enum)) == 14
        type_enum = _schema()["properties"]["candidates"]["items"]["properties"]["type"]["enum"]
        assert set(CANDIDATE_TYPE.values()) <= set(type_enum)
        assert CANDIDATE_TYPE["self_code_generation"] == "codegen"

    # 15. R2(b): structural check only — subgoal_type appears in no scoring
    #     path; human semantic review remains a design §6.2(b) boundary.
    def test_r2b_structure_human_boundary(self):
        from erixnet_a3.react.capability_matcher import CapabilityMatcher

        for method in (CapabilityMatcher.match, CapabilityMatcher._tool_row,
                       CapabilityMatcher._codegen_row):
            assert "subgoal_type" not in inspect.getsource(method), method.__name__

    # 16. R2(c): authoritative final >= 3 iff S3.
    def test_r2c_authoritative_final(self):
        s3 = _row(_make_matcher(TASK_S3).match(), "self_code_generation")
        assert s3.final >= 3
        s2 = _row(_make_matcher(TASK_S2, ST_IMAGES).match(), "self_code_generation")
        assert s2.final < 3
        s0 = _row(_make_matcher(TASK_S0).match(), "self_code_generation")
        assert s0.final < 3

    # 17. SELF_WRITE_CODE never executed here: no execution path in the
    #     matcher source; codegen row stays pending (CODEGEN_PENDING is the
    #     executor's frozen contract, verified in Step 1).
    def test_self_code_never_executed_here(self):
        import erixnet_a3.react.capability_matcher as cm

        src = pathlib.Path(cm.__file__).read_text(encoding="utf-8")
        for token in ("eval(", "exec(", "subprocess", "import_module", "compile("):
            assert token not in src
        r = _row(_make_matcher(TASK_S3).match(), "self_code_generation")
        assert r.runtime_status is not None
        assert r.runtime_status.current_execution_status == "pending"

    # Row shape for every candidate: schema-valid frozen fields + 4-state
    # runtime status (design §2).
    def test_all_rows_schema_shape(self):
        rows = _make_matcher(TASK_S2, ST_IMAGES).match()
        assert len(rows) == 14
        for r in rows:
            assert 0 <= r.base <= 5 and 0 <= r.final <= 5
            assert set(r.gates) <= {"G1", "G2", "G3", "G4", "G5"}
            assert len(r.reason) >= 1
            assert r.type in {"function", "skill", "codegen"}
            rs = r.runtime_status
            assert rs is not None
            assert isinstance(rs.runtime_importable, bool)
            assert isinstance(rs.runtime_available, bool)
            assert rs.current_execution_status in {
                "pending", "success", "error", "refused",
                "codegen_pending", "not_executed",
            }


# ---------------------------------------------------------------------------
# Stage 2-A Step 3 — LLM Decision Parser (IMPLEMENTED) deterministic tests.
# Coverage per Step 3 authorization §測試 (13 minimum items) + R1–R4 parser
# responsibility cases. All expectations computed from the FROZEN schema and
# design §3/§6/§7 — exact assertions, no LLM, no evidence/ writes (logger
# test uses pytest tmp_path only).
# ---------------------------------------------------------------------------

from dataclasses import asdict  # noqa: E402

import json as _json  # noqa: E402

from erixnet_a3.react.decision_logger import (  # noqa: E402
    CODEGEN_ID,
    DecisionLogger,
    DecisionValidator,
    PromptAssemblyError,
    PromptAssembler,
    RecordBuildError,
    RecordBuilder,
    VALIDATION_CHAIN,
    parse_llm_content,
    resolve_args,
)
from erixnet_a3.react.capability_matcher import CANDIDATE_IDS  # noqa: E402

VALID_JUSTIFICATION = "No existing candidate covers the named capability gap."
VALID_GAP = {
    "capability": "moire_frequency_filter",
    "gap_statement": "No tool performs frequency-domain moiré removal.",
}


def _valid_llm(chosen="inspect_image", subgoal_type="image_quality",
               with_justification=False):
    """A fully valid LLM decision dict (14 considerations, schema fields)."""
    cons = [
        {
            "id": cid,
            "considered": True,
            "applicability": f"{cid} evaluated against the subgoal.",
            "unavailable_reason": None,
        }
        for cid in CANDIDATE_IDS
    ]
    llm = {
        "subgoal": "inspect the image quality of the pair",
        "subgoal_type": subgoal_type,
        "candidate_considerations": cons,
        "chosen": chosen,
        "confidence": "high",
        "args": {},
        "decision_reason": "quality subgoal directly covered",
    }
    if with_justification:
        llm["self_code_justification"] = VALID_JUSTIFICATION
        llm["self_code_gap"] = VALID_GAP
    return llm


def _build_record(task=TASK_S2, known=None, llm=None, rows=None,
                  raw=None, task_id="s3-test", round_no=1,
                  outcome=None):
    """Build a formal record from real matcher output + given LLM dict."""
    if rows is None:
        rows = _make_matcher(task, known if known is not None else ST_IMAGES).match()
    if known is None:
        known = dict(ST_IMAGES)
    if llm is None:
        llm = _valid_llm()
    # R3 requires unavailable_reason for matcher-unavailable candidates.
    for c in rows:
        if c.runtime_status is not None and c.runtime_status.runtime_available is False:
            next(x for x in llm["candidate_considerations"] if x["id"] == c.id)[
                "unavailable_reason"
            ] = "matcher reported candidate unavailable"
    if raw is None:
        raw = _json.dumps(llm, ensure_ascii=False)
    if outcome is None:
        outcome = {"status": "aborted", "summary": "step3 test outcome"}
    return RecordBuilder().build(
        task_id, round_no,
        {"original": task},
        {"known": known, "last_observation": None},
        rows, llm, raw, outcome,
    )


def _validate(record):
    v = DecisionValidator()
    passed, failures = v.validate(record)
    return passed, failures, v


class TestS2AStep3DecisionParser:
    # --- LLM JSON parsing (design §7.1 parse step) -------------------------
    def test_parse_valid_json(self):
        parsed, err = parse_llm_content(_json.dumps(_valid_llm()))
        assert err is None
        assert parsed is not None and parsed["chosen"] == "inspect_image"

    def test_parse_markdown_fenced_json(self):
        # Design does not forbid fences; raw text is preserved either way.
        raw = "here is the decision:\n```json\n" + _json.dumps(
            _valid_llm()) + "\n```\nend of message"
        parsed, err = parse_llm_content(raw)
        assert err is None
        assert parsed["chosen"] == "inspect_image"

    def test_parse_malformed_json(self):
        parsed, err = parse_llm_content("not json at all {")
        assert parsed is None and "JSON parse failed" in err

    def test_parse_non_object_json(self):
        parsed, err = parse_llm_content("[1, 2, 3]")
        assert parsed is None and err is not None

    def test_parse_empty_content(self):
        parsed, err = parse_llm_content("   ")
        assert parsed is None and err == "empty LLM content"

    # --- Full-chain acceptance (jsonschema -> R1 -> R2 -> R3 -> R4) --------
    def test_valid_record_full_chain_pass(self):
        rec = _build_record()
        passed, failures, _ = _validate(rec)
        assert (passed, failures) is not None
        assert passed is True and failures == []

    def test_finish_chosen_null_pass(self):
        llm = _valid_llm(chosen=None)
        llm["decision_reason"] = "subgoal complete, finishing"
        rec = _build_record(llm=llm)
        assert rec["decision"]["chosen"] is None
        passed, failures, _ = _validate(rec)
        assert passed is True and failures == []

    def test_validate_empty_record_fails_jsonschema(self):
        passed, failures, _ = _validate({})
        assert passed is False
        assert failures and failures[0].startswith("jsonschema")

    def test_type_error_confidence_rejected(self):
        llm = _valid_llm()
        llm["confidence"] = 5  # must be "high"|"medium"|"low"
        rec = _build_record(llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert any("confidence" in f for f in failures)

    def test_illegal_subgoal_rejected(self):
        llm = _valid_llm()
        del llm["subgoal"]  # required string
        rec = _build_record(llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is False and failures[0].startswith("jsonschema")

    def test_illegal_subgoal_type_rejected(self):
        llm = _valid_llm(subgoal_type="bogus_type")
        rec = _build_record(llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert any("subgoal_type" in f for f in failures)

    def test_illegal_chosen_id_rejected(self):
        # Frozen schema has no chosen-enum; parser-side R1 enforces the 14.
        llm = _valid_llm(chosen="nonexistent_tool")
        rec = _build_record(llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert any(f.startswith("R1") and "nonexistent_tool" in f
                   for f in failures)

    # --- R1: candidate id set ------------------------------------------------
    def test_r1_missing_candidate_jsonschema_first(self):
        rec = _build_record()
        rec["candidates"] = rec["candidates"][:13]  # 13 rows
        passed, failures, _ = _validate(rec)
        # Chain order: schema minItems=14 fires BEFORE R1 (design §7.1).
        assert passed is False and failures[0].startswith("jsonschema")

    def test_r1_duplicate_candidate_id(self):
        rec = _build_record()
        rec["candidates"][0]["id"] = "inspect_image"  # duplicate + 1 missing
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert any(f.startswith("R1") and "duplicate" in f for f in failures)

    # --- R2: self_code_generation admission (design §6) ----------------------
    _USE_DEFAULT = object()

    def _codegen_llm(self, just=_USE_DEFAULT, gap=_USE_DEFAULT, with_gap=True):
        llm = _valid_llm(chosen=CODEGEN_ID, subgoal_type="custom_algorithm")
        llm["self_code_justification"] = (
            VALID_JUSTIFICATION if just is self._USE_DEFAULT else just)
        if with_gap:
            llm["self_code_gap"] = VALID_GAP if gap is self._USE_DEFAULT else gap
        return llm

    def test_r2a_existing_final_too_high(self):
        # S2: inspect_image final=5 > 2.
        rec = _build_record(llm=self._codegen_llm())
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert any(f.startswith("R2a") for f in failures)

    def test_r2b_justification_missing(self):
        # S3: existing <= 1 (R2a ok), codegen final 3 (R2c ok) -> only R2b.
        llm = self._codegen_llm(just=None)
        rec = _build_record(task=TASK_S3, known={}, llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert failures and all(f.startswith("R2b") for f in failures)

    def test_r2b_gap_invalid(self):
        llm = self._codegen_llm(gap=None, with_gap=False)
        rec = _build_record(task=TASK_S3, known={}, llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert any("self_code_gap" in f for f in failures)

    def test_r2c_codegen_final_below_3(self):
        # S0: all finals 0 -> R2a ok, R2b ok, only R2c.
        llm = self._codegen_llm()
        rec = _build_record(task=TASK_S0, known={}, llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert failures and all(f.startswith("R2c") for f in failures)

    def test_r2_all_pass_s3(self):
        # S3: 13 tools G1-capped (<=1), codegen final 3, valid R2b fields.
        llm = self._codegen_llm()
        rec = _build_record(task=TASK_S3, known={}, llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is True and failures == []

    def test_r2_anomaly_non_blocking(self):
        llm = _valid_llm(chosen="inspect_image")
        llm["self_code_justification"] = VALID_JUSTIFICATION  # anomalous
        rec = _build_record(llm=llm)
        passed, failures, v = _validate(rec)
        assert passed is True and failures == []
        assert any("anomaly" in a for a in v.last_anomalies)

    # --- R3: candidate_considerations (design §6) ----------------------------
    def test_r3_wrong_count(self):
        llm = _valid_llm()
        llm["candidate_considerations"] = llm["candidate_considerations"][:13]
        rec = _build_record(llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert any(f.startswith("R3") and "14" in f for f in failures)

    def test_r3_considered_false_or_short_applicability(self):
        llm = _valid_llm()
        llm["candidate_considerations"][0]["considered"] = False
        llm["candidate_considerations"][1]["applicability"] = "abc"  # < 5
        rec = _build_record(llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert sum(1 for f in failures if f.startswith("R3")) == 2

    def test_r3_unavailable_reason_required(self):
        from dataclasses import replace

        rows = _make_matcher(TASK_S2, ST_IMAGES).match()
        # Simulate matcher marking one candidate unavailable at runtime.
        # (Dataclasses are frozen: rebuild via replace, never assign.)
        rows[1] = replace(
            rows[1],
            runtime_status=replace(rows[1].runtime_status, runtime_available=False),
        )
        llm = _valid_llm()
        rec_ok = _build_record(rows=rows, llm=llm)  # helper adds the reason
        assert rec_ok["decision"]["chosen"] == "inspect_image"
        passed, failures, _ = _validate(rec_ok)
        assert passed is True
        # Without the reason, R3 must fail (no completion by the parser).
        rec_bad = _build_record(rows=rows, llm=_valid_llm())
        target = next(c for c in rec_bad["candidate_considerations"]
                      if c["id"] == rows[1].id)  # the unavailable candidate
        target["unavailable_reason"] = None
        passed, failures, _ = _validate(rec_bad)
        assert passed is False
        assert any(f.startswith("R3") and "unavailable_reason" in f
                   for f in failures)

    # --- R4: hard-block refusal (design §6) ----------------------------------
    def test_r4_g4_hard_block(self):
        # audio_record without consent: G4, final 0.
        rows = _make_matcher(TASK_AUDIO, {}).match()
        llm = _valid_llm(chosen="audio_record", subgoal_type="recording")
        rec = _build_record(task=TASK_AUDIO, known={}, rows=rows, llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert any(f.startswith("R4") and "G4" in f for f in failures)

    def test_r4_g2_hard_block(self):
        # TASK_S2 with EMPTY state: inspect_image G2.
        rows = _make_matcher(TASK_S2, {}).match()
        llm = _valid_llm(chosen="inspect_image")
        rec = _build_record(known={}, rows=rows, llm=llm)
        passed, failures, _ = _validate(rec)
        assert passed is False
        assert any(f.startswith("R4") and "G2" in f for f in failures)

    # --- T-B1 / raw preservation --------------------------------------------
    def test_raw_llm_content_preserved_verbatim(self):
        raw = '原文保留：{"chosen": "inspect_image"}\n含換行與符號 <>&"\n第3行'
        rec = _build_record(raw=raw)
        assert rec["raw_llm_content"] == raw
        # The parsed view alone is never the only copy.
        assert "inspect_image" in rec["raw_llm_content"]

    def test_llm_forged_scores_cannot_alter_record(self):
        llm = _valid_llm()
        llm["candidate_scores"] = {CODEGEN_ID: {"final": 5, "base": 5}}  # forged
        rows = _make_matcher(TASK_S2, ST_IMAGES).match()
        rec = _build_record(rows=rows, llm=llm)
        # Candidate rows are EXACTLY the authoritative matcher rows (T-B1).
        assert rec["candidates"] == [asdict(r) for r in rows]
        for row in rec["candidates"]:
            assert set(row) == {
                "id", "type", "verified", "base", "gates", "final",
                "reason", "runtime_status",
            }
        # Forged root key never enters the record.
        assert "candidate_scores" not in rec
        assert not any("llm" in k for k in rec["decision"])

    def test_args_resolved_state_refs(self):
        llm = _valid_llm()
        llm["args"] = {"pair": "$input_images", "quality": "high"}
        rec = _build_record(llm=llm)  # known = ST_IMAGES
        assert rec["decision"]["args_resolved"] == {
            "pair": ["a.jpg", "b.jpg"], "quality": "high",
        }

    def test_args_unresolvable_ref_build_error(self):
        llm = _valid_llm()
        llm["args"] = {"x": "$does_not_exist"}
        with pytest.raises(RecordBuildError):
            _build_record(llm=llm)

    # --- PromptAssembler C1 self-check ---------------------------------------
    def test_prompt_assemble_c1_ok(self):
        rows = _make_matcher(TASK_S2, ST_IMAGES).match()
        prompt = PromptAssembler().assemble("品質檢查任務", dict(ST_IMAGES), rows)
        for cid in CANDIDATE_IDS:
            assert f"[{cid}]" in prompt
        # The 13 authoritative finals appear verbatim (no LLM influence).
        for r in rows:
            assert f"final={r.final}" in prompt

    def test_prompt_assemble_c1_fail_closed(self):
        rows = _make_matcher(TASK_S2, ST_IMAGES).match()
        with pytest.raises(PromptAssemblyError):
            PromptAssembler().assemble("t", {}, rows[:13])

    # --- DecisionLogger T-B2 ---------------------------------------------------
    def test_decision_logger_append_jsonl(self, tmp_path):
        logger = DecisionLogger(tmp_path, "s3-task")
        rec = _build_record(task_id="s3-task")
        passed, failures, _ = _validate(rec)
        assert passed is True
        p1 = logger.append(rec)
        p2 = logger.append(rec)
        assert p1 == p2 == tmp_path / "decisions" / "s3-task.jsonl"
        lines = p1.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 2
        for line in lines:
            assert _json.loads(line) == _json.loads(
                _json.dumps(rec, ensure_ascii=False, separators=(",", ":")))

    # --- Contract pins ----------------------------------------------------------
    def test_validation_chain_order_constant(self):
        assert VALIDATION_CHAIN == ("jsonschema", "R1", "R2", "R3", "R4")

    def test_validator_reads_original_frozen_schema(self):
        from erixnet_a3.react.decision_logger import SCHEMA_PATH

        expected = REACT_SRC.parent.parent / "docs" / "decision_record_schema.json"
        assert SCHEMA_PATH.resolve() == expected.resolve()
        assert DecisionValidator()._load_schema() == _json.loads(
            expected.read_text(encoding="utf-8"))

    def test_resolve_args_literals_pass_through(self):
        resolved, err = resolve_args({"a": 1, "b": "x", "c": None}, {})
        assert err is None and resolved == {"a": 1, "b": "x", "c": None}
        resolved, err = resolve_args({"a": 1}, None)
        assert err is None and resolved == {"a": 1}
        resolved, err = resolve_args("not-a-dict", {})
        assert err is not None and resolved == {}


# ---------------------------------------------------------------------------
# Stage 2-A Step 4 — ReactExecutor (IMPLEMENTED) deterministic tests.
# Coverage per Step 4 authorization §三 (9 minimum items). Real behavior
# assertions on returned outcome dicts; fake registries for dispatch/error
# paths, REAL FunctionRegistry for the real-execution paths (read-only image
# inspection + consent refusal — no hardware touched). No LLM, no evidence/.
# ---------------------------------------------------------------------------

from erixnet_a3.react.react_executor import (  # noqa: E402
    CODEGEN_PENDING_RESULT as EXEC_CODEGEN_PENDING,
    ReactExecutor,
)

OUTCOME_STATUS_ENUM = {"success", "error", "aborted", "environment_limited"}


class _FakeFunctionRegistry:
    """Duck-type of FunctionRegistry: canned results + call audit."""

    def __init__(self, results=None, ids=None):
        self.results = results or {}
        self.ids = list(ids or ["inspect_image", "save_artifacts",
                                "audio_record"])
        self.calls = []

    def list_ids(self):
        return list(self.ids)

    def call(self, fid, args):
        self.calls.append((fid, dict(args)))
        r = self.results.get(fid)
        if r is None:
            return {"function_id": fid, "status": "error", "result": None,
                    "error": "boom: injected failure", "duration_s": 0.01}
        return dict(r)


class _FakeSkillExecutor:
    """Duck-type of SkillExecutor: canned recs + call audit."""

    def __init__(self, recs=None):
        self.recs = recs or {}
        self.calls = []
        self.registry = type("_R", (), {
            "names": lambda self: ["image_quality_analysis",
                                   "image_geometry_transform"],
        })()

    def execute(self, name, params):
        self.calls.append((name, dict(params)))
        r = self.recs.get(name)
        if r is None:
            return {"skill": name, "params": params, "status": "ok",
                    "exit_code": 0, "result": {"status": "ok"},
                    "duration_s": 0.05}
        return dict(r)


def _executor(results=None, recs=None):
    fr = _FakeFunctionRegistry(results)
    se = _FakeSkillExecutor(recs)
    return ReactExecutor(fr, se, {}), fr, se  # type: ignore[arg-type]


class TestS2AStep4ReactExecutor:
    # --- 合法決策正確派送 -----------------------------------------------------
    def test_dispatch_function_success(self):
        rec = {"function_id": "inspect_image", "status": "ok",
               "result": {"shape": [480, 640, 3]}, "error": None,
               "duration_s": 0.2}
        ex, fr, se = _executor(results={"inspect_image": rec})
        out = ex.execute("inspect_image", {"image": "a.jpg"}, {})
        assert out["status"] == "success"
        assert out["candidate"] == "inspect_image"
        assert out["detail"] == rec
        assert out["error"] is None
        assert out["duration_s"] == 0.2
        assert out["summary"]
        assert fr.calls == [("inspect_image", {"image": "a.jpg"})]
        assert se.calls == []

    def test_dispatch_skill_success(self):
        rec = {"skill": "image_quality_analysis", "status": "ok",
               "exit_code": 0, "result": {"status": "ok", "score": 4},
               "duration_s": 1.5}
        ex, fr, se = _executor(recs={"image_quality_analysis": rec})
        out = ex.execute("image_quality_analysis", {"image": "a.jpg"}, {})
        assert out["status"] == "success"
        assert out["detail"]["exit_code"] == 0
        assert fr.calls == [] and len(se.calls) == 1

    # --- 結果轉 Observation（schema-ready outcome） -----------------------------
    def test_outcome_shape_schema_ready(self):
        ex, _, _ = _executor(results={
            "inspect_image": {"status": "ok", "result": {}, "duration_s": 0.1}})
        out = ex.execute("inspect_image", {}, {})
        # Frozen-schema outcome contract: status enum + non-empty summary.
        assert out["status"] in OUTCOME_STATUS_ENUM
        assert isinstance(out["summary"], str) and out["summary"]
        assert isinstance(out["detail"], dict)

    def test_artifacts_passthrough(self):
        rec = {"status": "ok",
               "result": {"saved_files": ["pano.png", "eval.json"]},
               "duration_s": 0.3}
        ex, _, _ = _executor(results={"save_artifacts": rec})
        out = ex.execute("save_artifacts", {"output_dir": "x"}, {})
        assert out["artifacts"] == ["pano.png", "eval.json"]

    # --- 失敗與例外（真實錯誤原文保留） ----------------------------------------
    def test_function_error_verbatim_no_retry(self):
        ex, fr, _ = _executor()  # default: injected failure
        out = ex.execute("inspect_image", {}, {})
        assert out["status"] == "error"
        assert out["error"] == "boom: injected failure"  # verbatim
        assert out["detail"]["status"] == "error"
        assert len(fr.calls) == 1  # EXACTLY one dispatch, no retry

    def test_skill_error_exit_nonzero_uses_stderr(self):
        rec = {"skill": "image_quality_analysis", "status": "skill_error",
               "exit_code": 2, "stderr": "Traceback: line 3 boom",
               "result": None, "duration_s": 0.4}
        ex, _, se = _executor(recs={"image_quality_analysis": rec})
        out = ex.execute("image_quality_analysis", {}, {})
        assert out["status"] == "error"
        assert out["error"] == "Traceback: line 3 boom"

    def test_skill_harness_timeout_reported(self):
        rec = {"skill": "image_quality_analysis", "status": "harness_error",
               "error": "skill subprocess timed out after 300s",
               "duration_s": 300.1}
        ex, _, _ = _executor(recs={"image_quality_analysis": rec})
        out = ex.execute("image_quality_analysis", {}, {})
        assert out["status"] == "error"
        assert "timed out after 300s" in out["error"]

    def test_hardware_unavailable_maps_to_environment_limited(self):
        rec = {"status": "HARDWARE_UNAVAILABLE", "result": None,
               "error": "no microphone", "duration_s": 0.0}
        ex, _, _ = _executor(results={"audio_record": rec})
        out = ex.execute("audio_record", {"consent": True}, {})
        assert out["status"] == "environment_limited"

    # --- 未知候選 / 不合法決策：安全失敗、零執行 ---------------------------------
    def test_unknown_candidate_refused(self):
        ex, fr, se = _executor()
        out = ex.execute("nonexistent_tool", {}, {})
        assert out["status"] == "aborted"  # refused: nothing dispatched
        assert "unknown candidate" in out["error"]
        assert fr.calls == [] and se.calls == []  # nothing dispatched

    def test_chosen_none_raises_not_executed(self):
        ex, fr, se = _executor()
        with pytest.raises(ValueError):
            ex.execute(None, {}, {})
        assert fr.calls == [] and se.calls == []

    def test_chosen_non_string_refused(self):
        ex, fr, se = _executor()
        out = ex.execute({"chosen": "inspect_image"}, {}, {})  # type: ignore[arg-type]
        assert out["status"] == "aborted" and "refused" in out["summary"]
        assert fr.calls == [] and se.calls == []

    def test_args_not_dict_refused(self):
        ex, fr, se = _executor()
        out = ex.execute("inspect_image", "not-an-object", {})
        assert out["status"] == "aborted"
        assert "args must be a JSON object" in out["error"]
        assert fr.calls == [] and se.calls == []

    def test_unresolved_ref_refused(self):
        ex, fr, se = _executor()
        out = ex.execute("inspect_image", {"pair": "$input_images"}, {})
        assert out["status"] == "aborted"
        assert "unresolved" in out["error"]
        assert fr.calls == [] and se.calls == []

    # --- SELF_WRITE_CODE：只回 CODEGEN_PENDING，零執行 ---------------------------
    def test_codegen_returns_frozen_pending_only(self):
        ex, fr, se = _executor()
        out = ex.execute("self_code_generation",
                         {"code": "print('never run')"}, {})
        assert out == EXEC_CODEGEN_PENDING == {
            "status": "codegen_pending", "deferred_to": "codegen_phase"}
        assert fr.calls == [] and se.calls == []  # NO code executed

    def test_codegen_with_forged_scores_still_pending(self):
        ex, _, _ = _executor()
        out = ex.execute("self_code_generation",
                         {"candidate_scores": {"self_code_generation":
                                               {"final": 5}}}, {})
        assert out == EXEC_CODEGEN_PENDING  # LLM scores have no authority

    # --- 不得繞過 Parser / DecisionValidator ------------------------------------
    def test_no_bypass_surface(self):
        import inspect as _inspect

        # Structural: execute() takes only (chosen, args, state) — there is
        # no raw-LLM-content / score input the executor could trust.
        params = set(_inspect.signature(ReactExecutor.execute).parameters)
        assert params == {"self", "chosen", "args", "state"}
        ex, fr, se = _executor()
        # A raw unvalidated LLM blob as `chosen` is refused, not executed.
        llm_blob = {"chosen": "inspect_image", "subgoal_type": "image_quality",
                    "candidate_scores": {"self_code_generation": {"final": 5}}}
        out = ex.execute(llm_blob, {}, {})  # type: ignore[arg-type]
        assert out["status"] == "aborted"
        assert fr.calls == [] and se.calls == []

    # --- 缺必要參數：安全失敗（真實 registry） -----------------------------------
    def test_missing_required_param_real_registry(self):
        from erixnet_a3.function_registry import get_registry

        ex = ReactExecutor(get_registry(), _FakeSkillExecutor(), {})  # type: ignore[arg-type]
        out = ex.execute("inspect_image", {}, {})  # 'image' missing
        assert out["status"] == "error"
        assert out["error"] is not None
        assert "image" in out["error"]  # real TypeError text preserved
        assert out["detail"]["result"] is None  # no fake success

    def test_real_function_success_on_input_image(self):
        from erixnet_a3.function_registry import get_registry

        img = pathlib.Path(__file__).resolve().parent.parent / \
            "workspace" / "input" / "blur_real.jpg"
        assert img.exists()
        ex = ReactExecutor(get_registry(), _FakeSkillExecutor(), {})  # type: ignore[arg-type]
        out = ex.execute("inspect_image", {"image": str(img)}, {})
        assert out["status"] == "success"
        assert out["detail"]["status"] == "ok"
        assert out["detail"]["result"] is not None
        assert out["error"] is None

    def test_real_consent_refusal_maps_to_aborted(self):
        from erixnet_a3.function_registry import get_registry

        ex = ReactExecutor(get_registry(), _FakeSkillExecutor(), {})  # type: ignore[arg-type]
        out = ex.execute("audio_record", {}, {})  # no consent
        assert out["status"] == "aborted"
        result = out["detail"].get("result")
        if isinstance(result, dict) and "recorder_touched" in result:
            assert result["recorder_touched"] is False


# ---------------------------------------------------------------------------
# Stage 2-A Step 5 — AdvancedAgent main loop (IMPLEMENTED) tests.
# Coverage per Step 5 authorization §六 (12 items) + design §8/§9 engine
# behaviors. Trust boundary is asserted through ACTUAL call counts: the
# ScriptedLLMClient + fake registries record every chat()/call() — a
# validator failure must leave zero dispatch records. Real matcher rows
# (deterministic), fake dispatch layer (auditable). No LLM, no evidence/.
# ---------------------------------------------------------------------------

from jsonschema import Draft7Validator  # noqa: E402

from erixnet_a3.agent_controller import ScriptedLLMClient  # noqa: E402
from erixnet_a3.function_registry import get_registry  # noqa: E402
from erixnet_a3.react.capability_matcher import CapabilityMatcher  # noqa: E402
from erixnet_a3.react.react_agent import (  # noqa: E402
    AdvancedAgent,
    ReactConfig,
    TaskResult,
)
from erixnet_a3.skill_registry import SkillRegistry  # noqa: E402


def _s5_llm_json(task, state, chosen, args=None, subgoal_type="image_quality",
                 just=None, gap=None, extra=None):
    """A full LLM decision JSON for the agent loop (14 considerations)."""
    rows = _make_matcher(task, state).match()
    llm = _valid_llm(chosen=chosen, subgoal_type=subgoal_type)
    for c in rows:
        if (c.runtime_status is not None
                and c.runtime_status.runtime_available is False):
            next(x for x in llm["candidate_considerations"] if x["id"] == c.id)[
                "unavailable_reason"] = "matcher reported candidate unavailable"
    if args is not None:
        llm["args"] = args
    if just is not None:
        llm["self_code_justification"] = just
    if gap is not None:
        llm["self_code_gap"] = gap
    if extra:
        llm.update(extra)
    return _json.dumps(llm, ensure_ascii=False)


class _PromptCapturingLLM:
    """Duck-type wrapper: records every prompt, delegates to a double."""

    def __init__(self, inner):
        self.inner = inner
        self.prompts: list[str] = []

    def chat(self, messages):
        self.prompts.append(messages[0]["content"])
        return self.inner.chat(messages)


def _s5_summary(res: TaskResult) -> dict:
    """Parse the agent's task summary (traceable result of run())."""
    assert res.summary_path is not None
    return _json.loads(pathlib.Path(res.summary_path).read_text(
        encoding="utf-8"))


class _S5Agent(AdvancedAgent):
    """Agent under test: REAL matcher (deterministic), FAKE dispatch layer
    (call-audited). The public constructor/run interface is unchanged."""

    def __init__(self, llm, out_dir, fr, se, config=None, matcher_override=None,
                 assets=None):
        super().__init__(llm, dict(assets or {}), out_dir, config)
        self._fake_fr = fr
        self._fake_se = se
        self._matcher_override = matcher_override

    def _build_function_registry(self):  # dispatch layer: fake, audited
        return self._fake_fr

    def _build_skill_executor(self, skill_registry):  # dispatch: fake
        return self._fake_se

    def _build_matcher(self, task, state, function_registry, skill_registry):
        # matcher: REAL registries (deterministic scoring, T-B1 source)
        m = CapabilityMatcher(task, state, get_registry(), SkillRegistry())
        if self._matcher_override is not None:
            return self._matcher_override(m)  # type: ignore[return-value]
        return m


class TestS2AStep5AdvancedAgent:
    # --- 5. Validator 通過 → Executor 恰好呼叫一次 + finish ------------------
    def test_valid_decision_dispatched_exactly_once_then_finish(self, tmp_path):
        fr = _FakeFunctionRegistry(results={"inspect_image": {
            "status": "ok", "result": {"shape": [4, 6, 3]},
            "error": None, "duration_s": 0.1}})
        se = _FakeSkillExecutor()
        llm = ScriptedLLMClient([
            _s5_llm_json(TASK_S2, ST_IMAGES, "inspect_image",
                         args={"image": "a.jpg"}),
            _s5_llm_json(TASK_S2, ST_IMAGES, None,
                         args={"final_answer": "done: image inspected"}),
        ])
        res = _S5Agent(llm, tmp_path, fr, se, assets=ST_IMAGES).run(TASK_S2)
        assert isinstance(res, TaskResult)
        assert res.termination == "finished"
        assert res.rounds == 2 and res.llm_calls == 2
        # EXACTLY ONE dispatch of the validated choice; nothing else.
        assert fr.calls == [("inspect_image", {"image": "a.jpg"})]
        assert se.calls == []
        assert res.summary_path is not None
        assert pathlib.Path(res.summary_path).exists()
        decisions = tmp_path / "decisions" / f"{res.task_id}.jsonl"
        lines = [_json.loads(x) for x in decisions.read_text(
            encoding="utf-8").splitlines()]
        assert len(lines) == 2
        assert lines[0]["outcome"]["status"] == "success"
        assert lines[1]["decision"]["chosen"] is None
        assert "done: image inspected" in lines[1]["outcome"]["summary"]

    # --- 1. Parser 失敗 → Executor 零呼叫（錯誤原文入 summary） --------------
    def test_parser_failure_zero_dispatch_error_logged(self, tmp_path):
        fr, se = _FakeFunctionRegistry(), _FakeSkillExecutor()
        llm = ScriptedLLMClient(["not json at all {"] * 3)
        res = _S5Agent(llm, tmp_path, fr, se, assets=ST_IMAGES).run(TASK_S2)
        assert res.termination == "llm_invalid_exhausted"
        assert res.rounds == 1 and res.llm_calls == 3
        assert fr.calls == [] and se.calls == []  # ZERO dispatch
        summary = _s5_summary(res)
        assert any("parse failed: JSON parse failed" in e
                   for e in summary["error_log"])
        assert not (tmp_path / "decisions" / f"{res.task_id}.jsonl").exists()

    # --- 2. R1 驗證失敗 → Executor 零呼叫 -----------------------------------
    def test_r1_unknown_chosen_zero_dispatch(self, tmp_path):
        fr, se = _FakeFunctionRegistry(), _FakeSkillExecutor()
        llm = ScriptedLLMClient([
            _s5_llm_json(TASK_S2, ST_IMAGES, "nonexistent_tool")] * 3)
        res = _S5Agent(llm, tmp_path, fr, se, assets=ST_IMAGES).run(TASK_S2)
        assert res.termination == "llm_invalid_exhausted"
        assert fr.calls == [] and se.calls == []
        summary = _s5_summary(res)
        assert any("R1" in e and "nonexistent_tool" in e
                   for e in summary["error_log"])

    # --- 3. R4 硬阻斷（G4）→ Executor 零呼叫 --------------------------------
    def test_r4_g4_hard_block_zero_dispatch(self, tmp_path):
        fr, se = _FakeFunctionRegistry(), _FakeSkillExecutor()
        llm = ScriptedLLMClient([
            _s5_llm_json(TASK_AUDIO, {}, "audio_record",
                         subgoal_type="recording")] * 3)
        res = _S5Agent(llm, tmp_path, fr, se, assets={}).run(TASK_AUDIO)
        assert res.termination == "llm_invalid_exhausted"
        assert fr.calls == [] and se.calls == []
        summary = _s5_summary(res)
        assert any("R4" in e and "G4" in e for e in summary["error_log"])

    # --- 4. forged score 不得繞過 Validator ---------------------------------
    def test_r2_forged_score_cannot_bypass_validator(self, tmp_path):
        # TASK_S2: inspect_image final=5 -> R2a must fail even though the
        # LLM forges candidate_scores claiming codegen final=5.
        forged = {"candidate_scores":
                  {"self_code_generation": {"final": 5, "base": 5}}}
        llm = ScriptedLLMClient([
            _s5_llm_json(TASK_S2, ST_IMAGES, "self_code_generation",
                         subgoal_type="custom_algorithm",
                         just=VALID_JUSTIFICATION, gap=VALID_GAP,
                         extra=forged)] * 3)
        res = _S5Agent(llm, tmp_path, _FakeFunctionRegistry(),
                       _FakeSkillExecutor(), assets=ST_IMAGES).run(TASK_S2)
        assert res.termination == "llm_invalid_exhausted"
        assert res.llm_calls == 3
        summary = _s5_summary(res)
        assert any("R2a" in e for e in summary["error_log"])
        # No round was ever written (validation precedes the JSONL write).
        assert not (tmp_path / "decisions" / f"{res.task_id}.jsonl").exists()

    # --- 6. chosen=None → Finish，不呼叫 Executor ----------------------------
    def test_finish_null_no_executor_call(self, tmp_path):
        fr, se = _FakeFunctionRegistry(), _FakeSkillExecutor()
        llm = ScriptedLLMClient([
            _s5_llm_json(TASK_S2, ST_IMAGES, None,
                         args={"final_answer": "quality analyzed: sharp"})])
        res = _S5Agent(llm, tmp_path, fr, se, assets=ST_IMAGES).run(TASK_S2)
        assert res.termination == "finished"
        assert res.rounds == 1 and res.llm_calls == 1
        assert fr.calls == [] and se.calls == []  # finish never dispatches
        lines = [_json.loads(x) for x in (
            tmp_path / "decisions" / f"{res.task_id}.jsonl"
        ).read_text(encoding="utf-8").splitlines()]
        assert len(lines) == 1
        assert lines[0]["decision"]["chosen"] is None

    # --- SELF_WRITE_CODE → CODEGEN_PENDING，零生成、零執行 ---------------------
    def test_codegen_round_pending_termination(self, tmp_path):
        fr, se = _FakeFunctionRegistry(), _FakeSkillExecutor()
        llm = ScriptedLLMClient([
            _s5_llm_json(TASK_S3, {}, "self_code_generation",
                         subgoal_type="custom_algorithm",
                         just=VALID_JUSTIFICATION, gap=VALID_GAP)])
        res = _S5Agent(llm, tmp_path, fr, se, assets={}).run(TASK_S3)
        assert res.termination == "codegen_pending"
        assert res.rounds == 1 and res.llm_calls == 1
        assert fr.calls == [] and se.calls == []  # NO code generated/run
        lines = [_json.loads(x) for x in (
            tmp_path / "decisions" / f"{res.task_id}.jsonl"
        ).read_text(encoding="utf-8").splitlines()]
        assert len(lines) == 1
        assert lines[0]["outcome"]["status"] == "aborted"
        assert lines[0]["outcome"]["summary"].startswith("CODEGEN_PENDING")
        summary = _s5_summary(res)
        assert summary["termination"] == "codegen_pending"

    # --- 7/11. Tool success → Observation 進入下一輪 Prompt -------------------
    def test_tool_success_observation_in_next_round_prompt(self, tmp_path):
        fr = _FakeFunctionRegistry(results={"inspect_image": {
            "status": "ok", "result": {"laplacian_var": 120.0},
            "error": None, "duration_s": 0.1}})
        se = _FakeSkillExecutor()
        inner = ScriptedLLMClient([
            _s5_llm_json(TASK_S2, ST_IMAGES, "inspect_image",
                         args={"image": "a.jpg"}),
            _s5_llm_json(TASK_S2, ST_IMAGES, None,
                         args={"final_answer": "done"})])
        llm = _PromptCapturingLLM(inner)
        res = _S5Agent(llm, tmp_path, fr, se, assets=ST_IMAGES).run(TASK_S2)
        assert res.termination == "finished" and len(llm.prompts) == 2
        # Round-2 prompt [STATE] must carry the round-1 REAL observation.
        assert "inspect_image: success" in llm.prompts[1]
        assert "laplacian_var" in llm.prompts[1]  # state carried forward

    # --- 8. Tool error → 保留錯誤 Observation（原文） --------------------------
    def test_tool_error_verbatim_preserved(self, tmp_path):
        fr = _FakeFunctionRegistry()  # default: "boom: injected failure"
        se = _FakeSkillExecutor()
        inner = ScriptedLLMClient([
            _s5_llm_json(TASK_S2, ST_IMAGES, "inspect_image",
                         args={"image": "a.jpg"}),
            _s5_llm_json(TASK_S2, ST_IMAGES, None,
                         args={"final_answer": "done"})])
        llm = _PromptCapturingLLM(inner)
        res = _S5Agent(llm, tmp_path, fr, se, assets=ST_IMAGES).run(TASK_S2)
        lines = [_json.loads(x) for x in (
            tmp_path / "decisions" / f"{res.task_id}.jsonl"
        ).read_text(encoding="utf-8").splitlines()]
        assert lines[0]["outcome"]["status"] == "error"
        assert lines[0]["outcome"]["error"] == "boom: injected failure"
        # The REAL error is visible to the next round (no fake success).
        assert "boom: injected failure" in llm.prompts[1]
        assert len(fr.calls) == 1  # no automatic retry

    # --- 9. Environment limited → 保留環境限制 --------------------------------
    def test_environment_limited_preserved(self, tmp_path):
        fr = _FakeFunctionRegistry(results={"audio_record": {
            "status": "HARDWARE_UNAVAILABLE", "result": None,
            "error": "no microphone", "duration_s": 0.0}})
        se = _FakeSkillExecutor()
        inner = ScriptedLLMClient([
            _s5_llm_json(TASK_AUDIO, {"consent": True}, "audio_record",
                         subgoal_type="recording", args={"consent": True}),
            _s5_llm_json(TASK_AUDIO, {"consent": True}, None,
                         args={"final_answer": "done"})])
        llm = _PromptCapturingLLM(inner)
        res = _S5Agent(llm, tmp_path, fr, se,
                       assets={"consent": True}).run(TASK_AUDIO)
        lines = [_json.loads(x) for x in (
            tmp_path / "decisions" / f"{res.task_id}.jsonl"
        ).read_text(encoding="utf-8").splitlines()]
        assert lines[0]["outcome"]["status"] == "environment_limited"
        assert "no microphone" in lines[0]["outcome"]["error"]
        assert "no microphone" in llm.prompts[1]  # carried to next round

    # --- 10. Aborted → 保留拒絕原因 -------------------------------------------
    def test_aborted_refusal_reason_preserved(self, tmp_path):
        fr = _FakeFunctionRegistry()  # ids: inspect/save/audio — no stt
        se = _FakeSkillExecutor()  # names: 2 skills — no stt
        inner = ScriptedLLMClient([
            _s5_llm_json(TASK_S2, ST_IMAGES, "stt_transcribe"),
            _s5_llm_json(TASK_S2, ST_IMAGES, None,
                         args={"final_answer": "done"})])
        llm = _PromptCapturingLLM(inner)
        res = _S5Agent(llm, tmp_path, fr, se, assets=ST_IMAGES).run(TASK_S2)
        lines = [_json.loads(x) for x in (
            tmp_path / "decisions" / f"{res.task_id}.jsonl"
        ).read_text(encoding="utf-8").splitlines()]
        assert lines[0]["outcome"]["status"] == "aborted"
        assert "unknown candidate" in lines[0]["outcome"]["summary"]
        assert "unknown candidate" in llm.prompts[1]  # reason preserved

    # --- 12. 最大迴圈次數阻止無限執行 ------------------------------------------
    def test_max_rounds_hard_stop(self, tmp_path):
        fr = _FakeFunctionRegistry(results={"inspect_image": {
            "status": "ok", "result": {}, "error": None, "duration_s": 0.1}})
        se = _FakeSkillExecutor()
        llm = ScriptedLLMClient([
            _s5_llm_json(TASK_S2, ST_IMAGES, "inspect_image",
                         args={"image": "a.jpg"})] * 12)
        res = _S5Agent(llm, tmp_path, fr, se, assets=ST_IMAGES).run(TASK_S2)
        assert res.termination == "max_rounds"
        assert res.rounds == 12 and res.llm_calls == 12
        assert len(fr.calls) == 12  # one dispatch per round, no more
        lines = (tmp_path / "decisions" / f"{res.task_id}.jsonl"
                 ).read_text(encoding="utf-8").splitlines()
        assert len(lines) == 12

    # --- 全域預算（Q13）：超過即中斷 ------------------------------------------
    def test_budget_exhausted_with_custom_config(self, tmp_path):
        fr = _FakeFunctionRegistry(results={"inspect_image": {
            "status": "ok", "result": {}, "error": None, "duration_s": 0.1}})
        se = _FakeSkillExecutor()
        tool = _s5_llm_json(TASK_S2, ST_IMAGES, "inspect_image",
                            args={"image": "a.jpg"})
        llm = ScriptedLLMClient(["bad {", "bad {", tool, "bad {"])
        cfg = ReactConfig(max_rounds=12, calls_per_round_max=3,
                          llm_budget_per_task=4, skill_timeout_s=300)
        res = _S5Agent(llm, tmp_path, fr, se, config=cfg,
                       assets=ST_IMAGES).run(TASK_S2)
        # round 1: 2 parse failures + 1 valid (3 calls); round 2: 1 more
        # call (4th), then the budget gate stops before call #5.
        assert res.termination == "budget_exhausted"
        assert res.llm_calls == 4 and res.rounds == 2
        assert len(fr.calls) == 1  # round 1 only
        summary = _s5_summary(res)
        assert any("budget exhausted" in e for e in summary["error_log"])

    # --- 落盤 JSONL 每行通過 Frozen jsonschema + raw 原文保留 ------------------
    def test_jsonl_lines_pass_frozen_jsonschema(self, tmp_path):
        fr = _FakeFunctionRegistry(results={"inspect_image": {
            "status": "ok", "result": {}, "error": None, "duration_s": 0.1}})
        se = _FakeSkillExecutor()
        first = _s5_llm_json(TASK_S2, ST_IMAGES, "inspect_image",
                             args={"image": "a.jpg"})
        llm = ScriptedLLMClient([
            first,
            _s5_llm_json(TASK_S2, ST_IMAGES, None,
                         args={"final_answer": "done"})])
        res = _S5Agent(llm, tmp_path, fr, se, assets=ST_IMAGES).run(TASK_S2)
        schema = _json.loads((REACT_SRC.parent.parent / "docs"
                              / "decision_record_schema.json")
                             .read_text(encoding="utf-8"))
        validator = Draft7Validator(schema)
        lines = [_json.loads(x) for x in (
            tmp_path / "decisions" / f"{res.task_id}.jsonl"
        ).read_text(encoding="utf-8").splitlines()]
        assert len(lines) == 2
        for line in lines:
            assert list(validator.iter_errors(line)) == []
            # raw LLM content preserved verbatim at the record root.
            assert line["raw_llm_content"] in (first,) or (
                "final_answer" in line["raw_llm_content"])
            assert sorted(c["id"] for c in line["candidates"]) == \
                sorted(CANDIDATE_IDS)
            assert len(line["candidates"]) == 14

    # --- C1 fail-closed：prompt 組裝失敗 → LLM 零呼叫 ---------------------------
    def test_prompt_assembly_fail_closed_no_llm_call(self, tmp_path):
        class _ThirteenRowMatcher:
            def __init__(self, inner):
                self.inner = inner

            def match(self):
                return self.inner.match()[:13]

        fr, se = _FakeFunctionRegistry(), _FakeSkillExecutor()
        llm = ScriptedLLMClient([
            _s5_llm_json(TASK_S2, ST_IMAGES, "inspect_image")])
        agent = _S5Agent(llm, tmp_path, fr, se,
                         matcher_override=_ThirteenRowMatcher,
                         assets=ST_IMAGES)
        res = agent.run(TASK_S2)
        assert res.termination == "llm_invalid_exhausted"
        assert res.llm_calls == 0  # fail-closed: LLM was never called
        assert fr.calls == [] and se.calls == []
        summary = _s5_summary(res)
        assert any("prompt assembly failed" in e for e in summary["error_log"])


# ---------------------------------------------------------------------------
# Stage 2-B — official CLI entry + run_react_task facade (Q10, design §1).
# Unit 23 (design §9): run_erixnet_agent.py --help runnable + run_react_task
# importable — NO LLM required. All tests below are fully offline: the CLI
# --help path and the import path never touch the network, and the wiring
# test points the facade at a closed loopback port (instant
# connection-refused, no LLM call can succeed, zero dispatch).
# ---------------------------------------------------------------------------

CLI_PATH = REACT_SRC.parent.parent / "scripts" / "run_erixnet_agent.py"


class TestS2BStage2BCliFacade:
    def test_unit23_cli_help_exit_zero_no_llm(self):
        import subprocess
        import sys as _sys

        assert CLI_PATH.is_file()
        proc = subprocess.run(
            [_sys.executable, str(CLI_PATH), "--help"],
            capture_output=True, text=True, timeout=60,
        )
        assert proc.returncode == 0
        # design §1 parameter surface, exactly
        for flag in ("--task", "--input", "--out-dir"):
            assert flag in proc.stdout, flag

    def test_unit23_run_react_task_importable_both_approved_paths(self):
        # Q10 path + package export resolve to the SAME function.
        from erixnet_a3.react import run_react_task as f_pkg
        # runtime alias registered by erixnet_a3.react.__init__ (not a file)
        from erixnet_a3.react.advanced_agent import run_react_task as f_q10  # type: ignore[import-not-found]

        assert f_q10 is f_pkg
        sig = inspect.signature(f_q10)
        assert list(sig.parameters) == ["task", "assets", "llm_cfg"]

    def test_facade_wires_llm_cfg_and_out_dir_offline(self, tmp_path):
        # LLM endpoint = closed loopback port: every chat() is a structured
        # transport failure (ok=False) — 3 attempts, all verbatim-logged,
        # task aborts llm_invalid_exhausted, ZERO dispatch, summary lands in
        # the caller-supplied out_dir. No real LLM call can succeed here.
        from erixnet_a3.react import run_react_task

        res = run_react_task(
            TASK_S2,
            ST_IMAGES,
            {
                "base_url": "http://127.0.0.1:1",
                "timeout": 5,
                "out_dir": str(tmp_path),
            },
        )
        assert res.termination == "llm_invalid_exhausted"
        assert res.llm_calls == 3  # 1 + 2 repairs, all transport-failed
        assert res.rounds == 1
        assert res.summary_path is not None
        assert pathlib.Path(res.summary_path).parent == tmp_path
        summary = _s5_summary(res)
        assert summary["config"]["max_rounds"] == 12  # defaults intact
        assert any("transport" in e for e in summary["error_log"])


# ---------------------------------------------------------------------------
# Stage 2-C — missing counterexample closure (Q-C1.4, audit 07 §6 #5).
#
# audit 07 #5: on a task with D(task)=∅ (S2), the LLM persistently claims
# self_code_generation is available (valid justification text). The MATCHER
# is authoritative: codegen final = 2 < 3 -> every attempt fails R2c ->
# invalid round; the verbatim R2c error (with the objective scores) is fed
# back into the next repair prompt; after 3 attempts the engine must stop
# with llm_invalid_exhausted. ZERO dispatch, ZERO records written.
# (#1/#2 are already covered at matcher/validator level by
#  test_s3_not_upgradable_when_gap_empty / test_r2a_existing_final_too_high /
#  test_r2c_codegen_final_below_3 — not duplicated here.)
# ---------------------------------------------------------------------------

class TestS2CCounterexampleClosure:
    """Q-C1.4 #5 — persistent false codegen claim on an S2 task (loop level)."""

    def test_ce5_persistent_codegen_claim_exhausts_invalid_rounds(self, tmp_path):
        fr, se = _FakeFunctionRegistry(), _FakeSkillExecutor()
        bogus = _s5_llm_json(
            TASK_S2, ST_IMAGES, "self_code_generation",
            subgoal_type="custom_algorithm",
            just=VALID_JUSTIFICATION, gap=VALID_GAP,
        )
        llm = _PromptCapturingLLM(ScriptedLLMClient([bogus, bogus, bogus]))
        res = _S5Agent(llm, tmp_path, fr, se, assets=ST_IMAGES).run(TASK_S2)

        assert res.termination == "llm_invalid_exhausted"
        assert res.rounds == 1 and res.llm_calls == 3
        assert fr.calls == [] and se.calls == []  # nothing was ever dispatched

        # Verbatim R2c error WITH objective scores in every repair prompt.
        for p in llm.prompts[1:]:
            assert "REJECTED by the engine" in p
            assert "R2c: authoritative self_code_generation final 2 < 3" in p

        # Nothing passed validation -> NO round record was ever appended.
        dfile = tmp_path / "decisions" / f"{res.task_id}.jsonl"
        assert not dfile.exists()


# ---------------------------------------------------------------------------
# Stage 2-C — Integration A–D (design §9, user spec 2026-11-27).
#
# REAL components throughout: real FunctionRegistry (get_registry()), real
# SkillRegistry + SkillExecutor (real python subprocess per skill), real
# CapabilityMatcher, real DecisionValidator, real DecisionLogger. ONLY the
# LLM is scripted — and it is PROMPT-DRIVEN: every decision is made by
# parsing [TASK] and [STATE] (the real prior observations) out of the exact
# prompt string the engine sent. No round-index branching anywhere.
#
# All writes go to pytest tmp_path (out_dir); no evidence/ touch; real input
# images come from workspace/input/ and are never modified.
# ---------------------------------------------------------------------------

class _PromptDrivenLLM:
    """Scripted LLM that decides from the prompt's [TASK] + [STATE] content."""

    def __init__(self, decide):
        self.decide = decide  # (task, state) -> (chosen, args, extra_kw)
        self.prompts: list[str] = []
        self.finish_args: dict | None = None

    def chat(self, messages: list[dict]) -> dict:
        import json as _j
        import re as _re
        p = messages[-1]["content"]
        self.prompts.append(p)
        m_t = _re.search(r"\[TASK\]\n(.*)\n\n\[STATE\]", p)
        m_s = _re.search(r"\[STATE\]\n(\{.*\n\})\n\n\[CANDIDATES", p, _re.S)
        task, state = m_t.group(1), _j.loads(m_s.group(1))
        chosen, args, kw = self.decide(task, state)
        if chosen is None:
            self.finish_args = args
        return {"ok": True,
                "content": _s5_llm_json(task, state, chosen, args=args, **kw)}


def _first_num(v):
    """First numeric leaf of a (possibly nested) result structure."""
    if isinstance(v, dict):
        for x in v.values():
            r = _first_num(x)
            if r is not None:
                return r
    elif isinstance(v, list):
        for x in v:
            r = _first_num(x)
            if r is not None:
                return r
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    return None


def _quality_chain_decide(img: "pathlib.Path", report_path: "pathlib.Path"):
    """decide() for A/C: inspect -> (real) quality skill -> finish."""
    def decide(task, st):
        obs = st.get("last_observation") or ""
        if obs.startswith("image_quality_analysis: success"):
            num = _first_num(st["known"].get("last_result"))
            assert num is not None  # real skill result must carry a metric
            return None, {"final_answer": f"品質分析完成（真實觀察）{num}"}, {}
        if obs.startswith("inspect_image: success"):
            return ("image_quality_analysis",
                    {"image": str(img), "output_json": str(report_path)},
                    {"subgoal_type": "image_quality"})
        return "inspect_image", {"image": str(img)}, {"subgoal_type": "inspect"}
    return decide


class TestS2CIntegration:
    """Design §9 integration A–D: real Function/Skill execution; only the LLM
    is scripted, and it decides from the [TASK]/[STATE] prompt content."""

    A3_IN = pathlib.Path(__file__).resolve().parent.parent / "workspace" / "input"

    def test_integration_a_inspect_then_real_quality_skill(self, tmp_path):
        img = self.A3_IN / "blur_real.jpg"
        assert img.exists()
        report = tmp_path / "a_quality_report.json"
        llm = _PromptDrivenLLM(_quality_chain_decide(img, report))
        agent = AdvancedAgent(llm, {"input_images": [str(img)]}, str(tmp_path))
        res = agent.run("檢查這張照片的影像品質")

        assert res.termination == "finished"
        assert res.rounds == 3 and res.llm_calls == 3
        decisions = tmp_path / "decisions" / f"{res.task_id}.jsonl"
        lines = [_json.loads(x) for x in decisions.read_text().splitlines()]
        assert [l["decision"]["chosen"] for l in lines] == \
            ["inspect_image", "image_quality_analysis", None]
        # round 1: REAL function result (status ok + structured summary dict)
        s1 = lines[0]["outcome"]["detail"]["result"]
        assert s1["status"] == "ok"
        assert isinstance(s1["summary"], dict)
        assert s1["summary"]["width"] > 0 and s1["summary"]["height"] > 0
        # round 2: REAL subprocess record (argv + entrypoint, not a mock)
        d2 = lines[1]["outcome"]["detail"]
        assert d2["skill"] == "image_quality_analysis"
        assert d2["entrypoint"].endswith("quality_analysis.py") and d2["argv"]
        # the skill really wrote its report into tmp_path
        assert report.is_file()
        # observation round-trip: the finish answer embeds a token of the REAL
        # skill result, and that token appears only because the engine put the
        # real observation into the round-3 prompt
        tok = llm.finish_args["final_answer"][len("品質分析完成（真實觀察）"):]
        assert tok and tok in llm.prompts[-1]

    def test_integration_b_inspect_rotate_inspect_finish(self, tmp_path):
        import cv2
        img = self.A3_IN / "real_left.jpg"
        assert img.exists()
        h0, w0 = cv2.imread(str(img)).shape[:2]
        rot = tmp_path / "rotated.jpg"

        def decide(task, st):
            obs = st.get("last_observation") or ""
            lr = st["known"].get("last_result") or {}
            if obs.startswith("image_geometry_transform: success"):
                return "inspect_image", {"image": str(rot)}, {"subgoal_type": "inspect"}
            if obs.startswith("inspect_image: success"):
                summ = lr.get("summary") or {}
                if summ.get("width") == h0:  # dims swapped -> verified
                    num = _first_num(lr)
                    assert num is not None
                    return (None,
                            {"final_answer": f"旋轉輸出已驗證（真實觀察）{num}"},
                            {})
                return ("image_geometry_transform",
                        {"image": str(img), "op": "rotate", "angle": 90,
                         "output": str(rot)},
                        {"subgoal_type": "geometry_transform"})
            return "inspect_image", {"image": str(img)}, {"subgoal_type": "inspect"}

        llm = _PromptDrivenLLM(decide)
        agent = AdvancedAgent(llm, {"input_images": [str(img)]}, str(tmp_path))
        res = agent.run("把這張照片旋轉 90 度，然後檢查輸出照片的尺寸")

        assert res.termination == "finished"
        assert res.rounds == 4 and res.llm_calls == 4
        decisions = tmp_path / "decisions" / f"{res.task_id}.jsonl"
        lines = [_json.loads(x) for x in decisions.read_text().splitlines()]
        assert [l["decision"]["chosen"] for l in lines] == \
            ["inspect_image", "image_geometry_transform", "inspect_image", None]
        # the real rotation artifact was produced (by the skill subprocess)
        assert rot.is_file()
        d2 = lines[1]["outcome"]["detail"]
        assert d2["skill"] == "image_geometry_transform" and d2["argv"]
        assert d2["params"]["op"] == "rotate" and d2["params"]["angle"] == 90
        # round 3 really inspected the ROTATED file with swapped dimensions
        s3 = lines[2]["outcome"]["detail"]["result"]["summary"]
        assert (s3["width"], s3["height"]) == (h0, w0)
        assert lines[2]["decision"]["args"]["image"] == str(rot)
        tok = llm.finish_args["final_answer"][len("旋轉輸出已驗證（真實觀察）"):]
        assert tok and tok in llm.prompts[-1]

    def test_integration_c_noisy_image_quality_report_saved(self, tmp_path):
        img = self.A3_IN / "noisy_real.jpg"
        assert img.exists()
        report = tmp_path / "c_noise_report.json"
        llm = _PromptDrivenLLM(_quality_chain_decide(img, report))
        agent = AdvancedAgent(llm, {"input_images": [str(img)]}, str(tmp_path))
        res = agent.run("評估這張照片的雜訊與整體品質")

        assert res.termination == "finished"
        assert res.rounds == 3 and res.llm_calls == 3
        decisions = tmp_path / "decisions" / f"{res.task_id}.jsonl"
        lines = [_json.loads(x) for x in decisions.read_text().splitlines()]
        assert [l["decision"]["chosen"] for l in lines] == \
            ["inspect_image", "image_quality_analysis", None]
        d2 = lines[1]["outcome"]["detail"]
        assert d2["skill"] == "image_quality_analysis" and d2["argv"]
        # the real skill report exists in tmp_path and is a non-empty JSON object
        assert report.is_file()
        rep = _json.loads(report.read_text())
        assert isinstance(rep, dict) and rep
        tok = llm.finish_args["final_answer"][len("品質分析完成（真實觀察）"):]
        assert tok and tok in llm.prompts[-1]

    def test_integration_d_moire_codegen_pending_no_code(self, tmp_path):
        imgs = [self.A3_IN / "real_left.jpg", self.A3_IN / "real_right.jpg"]
        for im in imgs:
            assert im.exists()

        def decide(task, st):
            if "網紋" in task or "Moiré" in task:  # branch on [TASK] content
                return ("self_code_generation", {},
                        {"subgoal_type": "custom_algorithm",
                         "just": VALID_JUSTIFICATION, "gap": VALID_GAP,
                         "extra": {"subgoal":
                                   "estimate and remove moiré spatial frequency"}})
            return None, {"final_answer": "no actionable task"}, {}

        llm = _PromptDrivenLLM(decide)
        agent = AdvancedAgent(llm, {"input_images": [str(i) for i in imgs]},
                              str(tmp_path))
        res = agent.run(TASK_S3)

        assert res.termination == "codegen_pending"
        assert res.rounds == 1 and res.llm_calls == 1
        decisions = tmp_path / "decisions" / f"{res.task_id}.jsonl"
        lines = [_json.loads(x) for x in decisions.read_text().splitlines()]
        assert len(lines) == 1
        assert lines[0]["decision"]["chosen"] == "self_code_generation"
        assert lines[0]["outcome"]["status"] == "aborted"
        assert lines[0]["outcome"]["summary"].startswith("CODEGEN_PENDING")
        # NO code was ever generated (Stage 2 scope: no CodeGen executor)
        assert not list(tmp_path.rglob("*.py"))
        # the OBJECTIVE matcher drove the decision: in the round-1 prompt at
        # most one of the 14 candidate rows has final > 1, and the
        # self_code_generation row itself scores final=3 (S3: gap non-empty)
        import re as _re
        finals = _re.findall(r"final=(\S+)$", llm.prompts[0], _re.M)
        assert len(finals) == 14
        assert sum(1 for v in finals if float(v) > 1) <= 1
        cg = [ln for ln in llm.prompts[0].splitlines()
              if "[self_code_generation]" in ln][0]
        assert "final=3" in cg
