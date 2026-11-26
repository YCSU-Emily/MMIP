"""EriXNet Phase 7.1 — tests: UnifiedRequest + TaskState/ErrorCode/TaskError.

Covers the 30 required spec items plus extra edge cases.  All filesystem
activity happens in pytest tmp_path; cache_data/, outputs/, data/, logs/
are never touched.  STT uses the FROZEN Phase 6 FakeSTT (deterministic,
labelled backend="fake") — these tests verify data-flow correctness only
and do NOT constitute real speech-recognition results.
"""

import copy
import hashlib
import os
import sys
from datetime import datetime

import numpy as np
import pytest

from src.audio import AudioIO
from src.audio.stt import FakeSTT
from src.audio.stt.stt_engine import STTEngine
from src.audio.voice_adapter import VoiceRequestAdapter
from src.integration import (
    ErrorCode,
    InvalidTransitionError,
    RequestBuildError,
    TaskError,
    TaskState,
    TaskStateMachine,
    TERMINAL_STATES,
    UnifiedRequest,
    voice_file_request,
)

SILENCE = np.zeros(16000, dtype=np.float32)  # 1 s of silence @ 16 kHz
FIXED_TS = "2026-11-26T05:00:00+00:00"


def _fake_stt(text="請幫我拼接這兩張照片", language="zh"):
    return FakeSTT(text=text, language=language)


def _stt_success(text="請幫我拼接這兩張照片", language="zh",
                 backend="fake", synthetic_probe=False):
    """A well-formed unified STT result dict (Phase 6 shape)."""
    return {
        "success": True,
        "text": text,
        "language": language,
        "segments": [],
        "duration": 1.0,
        "backend": backend,
        "error": None,
        "synthetic_probe": synthetic_probe,
    }


def _make_wav(path, sr=16000):
    """Write a 1 s 440 Hz sine WAV via the frozen Phase 6 AudioIO.save
    (PCM16, never overwrites).  Returns the absolute path written."""
    t = np.arange(sr, dtype=np.float32) / sr
    samples = (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    return AudioIO().save(samples, str(path), sample_rate=sr)


# ============================================================ UnifiedRequest
class TestUnifiedRequest:
    def test_from_text_basic(self):
        req = UnifiedRequest.from_text("請幫我拼接這兩張照片")
        assert req.source == "text"
        assert req.task_text == "請幫我拼接這兩張照片"
        assert req.recognized_text is None
        assert req.language is None
        assert req.input_file is None
        assert req.known_inputs == {}
        assert req.metadata == {}

    def test_from_voice_basic(self):
        stt_result = _fake_stt().transcribe(SILENCE, 16000)
        req = UnifiedRequest.from_voice(stt_result)
        assert req.source == "voice"
        assert req.task_text == "請幫我拼接這兩張照片"
        assert req.recognized_text == "請幫我拼接這兩張照片"
        assert req.language == "zh"
        assert req.input_file is None

    def test_from_voice_file_basic(self, tmp_path):
        wav = _make_wav(tmp_path / "voice.wav")
        req = voice_file_request(wav, AudioIO(), _fake_stt())
        assert req.source == "voice_file"
        assert req.input_file == wav
        assert req.task_text == "請幫我拼接這兩張照片"
        assert req.recognized_text == "請幫我拼接這兩張照片"
        assert os.path.isfile(req.input_file)

    def test_task_id_unique(self):
        ids = [UnifiedRequest.from_text("同一個任務").task_id for _ in range(10)]
        assert len(set(ids)) == 10
        assert all(isinstance(i, str) and len(i) == 32 for i in ids)

    def test_task_id_can_be_explicit(self):
        req = UnifiedRequest.from_text("t", task_id="fixed-id-123")
        assert req.task_id == "fixed-id-123"
        with pytest.raises(ValueError):
            UnifiedRequest.from_text("t", task_id="")

    def test_created_at_iso8601(self):
        req = UnifiedRequest.from_text("t")
        parsed = datetime.fromisoformat(req.created_at)
        assert parsed.tzinfo is not None  # timezone-aware
        req2 = UnifiedRequest.from_text("t", created_at=FIXED_TS)
        assert req2.created_at == FIXED_TS
        with pytest.raises(ValueError):
            UnifiedRequest.from_text("t", created_at="not-a-date")

    def test_invalid_source_rejected(self):
        kwargs = dict(task_id="x", source="audio", task_text="t",
                      recognized_text=None, language=None, input_file=None,
                      created_at=FIXED_TS)
        with pytest.raises(ValueError):
            UnifiedRequest(**kwargs)

    def test_blank_task_text_rejected(self):
        with pytest.raises(ValueError):
            UnifiedRequest.from_text("")
        with pytest.raises(ValueError):
            UnifiedRequest.from_text("   ")
        with pytest.raises(ValueError):
            UnifiedRequest.from_text(123)
        with pytest.raises(ValueError):
            UnifiedRequest(task_id="x", source="text", task_text="   ",
                           recognized_text=None, language=None,
                           input_file=None, created_at=FIXED_TS)

    def test_known_inputs_not_shared(self):
        a = UnifiedRequest.from_text("t", known_inputs={"image1": "a.png"})
        b = UnifiedRequest.from_text("t", known_inputs={"image1": "a.png"})
        assert a.known_inputs == b.known_inputs
        assert a.known_inputs is not b.known_inputs
        a.known_inputs["image1"] = "changed.png"
        assert b.known_inputs["image1"] == "a.png"
        c = UnifiedRequest.from_text("t")
        d = UnifiedRequest.from_text("t")
        assert c.known_inputs is not d.known_inputs

    def test_metadata_not_shared(self):
        a = UnifiedRequest.from_text("t", metadata={"k": [1, 2]})
        b = UnifiedRequest.from_text("t", metadata={"k": [1, 2]})
        assert a.metadata is not b.metadata
        a.metadata["k"].append(3)
        assert b.metadata["k"] == [1, 2]
        c = UnifiedRequest.from_text("t")
        d = UnifiedRequest.from_text("t")
        assert c.metadata is not d.metadata

    def test_recognized_text_verbatim_and_original_preserved(self):
        stt_result = _stt_success(text="拼接 a.png 和 b.png 並評估品質")
        snapshot = copy.deepcopy(stt_result)
        req = UnifiedRequest.from_voice(stt_result)
        assert req.recognized_text == "拼接 a.png 和 b.png 並評估品質"
        # the adapter copies the text verbatim — no rewriting
        assert req.task_text == "拼接 a.png 和 b.png 並評估品質"
        # the original STT result dict is untouched
        assert stt_result == snapshot

    def test_input_file_only_for_voice_file(self):
        with pytest.raises(ValueError):
            UnifiedRequest(task_id="x", source="text", task_text="t",
                           recognized_text=None, language=None,
                           input_file="a.wav", created_at=FIXED_TS)
        with pytest.raises(ValueError):
            UnifiedRequest(task_id="x", source="voice", task_text="t",
                           recognized_text="t", language="zh",
                           input_file="a.wav", created_at=FIXED_TS)
        with pytest.raises(ValueError):
            UnifiedRequest(task_id="x", source="voice_file", task_text="t",
                           recognized_text="t", language="zh",
                           input_file=None, created_at=FIXED_TS)


# ======================================================= STT Integration
class TestSTTIntegration:
    def test_fake_stt_produces_valid_request(self):
        engine = STTEngine(backend="fake")  # frozen Phase 6 facade
        stt_result = engine.transcribe(SILENCE, 16000)
        req = UnifiedRequest.from_voice(stt_result)
        assert req.source == "voice"
        assert req.task_text == "這是假辨識結果"  # FakeSTT default text
        assert req.metadata["stt"]["backend"] == "fake"

    def test_adapter_task_text_conversion(self):
        stt_result = _stt_success(text="檢查這張照片")
        req = UnifiedRequest.from_voice(stt_result)
        expected = VoiceRequestAdapter().build_task(stt_result)
        assert req.task_text == expected["task_text"]

    def test_stt_failure_maps_to_e_stt_fail(self):
        stt_result = {"success": False, "text": "", "language": None,
                      "segments": [], "duration": 0.0, "backend": "whisper",
                      "error": "whisper model is not available (load failed)",
                      "synthetic_probe": False}
        with pytest.raises(RequestBuildError) as exc_info:
            UnifiedRequest.from_voice(stt_result)
        err = exc_info.value.task_error
        assert err.code is ErrorCode.E_STT_FAIL
        assert err.stage == "transcribing"
        assert "whisper model is not available" in err.message
        # the original error is preserved, not dropped
        assert err.details["stt_error"] == \
            "whisper model is not available (load failed)"

    def test_stt_non_dict_maps_to_e_stt_fail(self):
        with pytest.raises(RequestBuildError) as exc_info:
            UnifiedRequest.from_voice("not a dict")
        assert exc_info.value.task_error.code is ErrorCode.E_STT_FAIL

    def test_stt_empty_text_maps_to_e_stt_empty(self):
        with pytest.raises(RequestBuildError) as exc_info:
            UnifiedRequest.from_voice(_stt_success(text="   "))
        assert exc_info.value.task_error.code is ErrorCode.E_STT_EMPTY

    def test_adapter_failure_preserves_error(self):
        # Zero-width spaces pass a naive str.strip() but ARE blank under
        # the frozen adapter's unicodedata rule — so the adapter itself
        # rejects the result, and its original error must be preserved.
        stt_result = _stt_success(text="\u200b\u200b")
        with pytest.raises(RequestBuildError) as exc_info:
            UnifiedRequest.from_voice(stt_result)
        err = exc_info.value.task_error
        assert err.code is ErrorCode.E_STT_EMPTY
        assert "empty" in err.details["adapter_error"]

    def test_synthetic_probe_marker_preserved_verbatim(self):
        # Discrepancy D-1 (see Phase 7.1 report): the frozen Phase 6
        # FakeSTT reports synthetic_probe=False on its success path and
        # identifies itself via backend="fake".  The marker is preserved
        # VERBATIM — never invented.  A result that reports True (explicit
        # probe audio, per src/audio/stt/base.py docstring) is preserved
        # too, proving the preservation is value-agnostic.
        fake = _fake_stt().transcribe(SILENCE, 16000)
        assert fake["synthetic_probe"] is False  # the actual frozen value
        req = UnifiedRequest.from_voice(fake)
        assert req.metadata["stt"]["synthetic_probe"] is fake["synthetic_probe"]
        assert req.metadata["stt"]["backend"] == "fake"

        probe = _stt_success(backend="whisper", synthetic_probe=True)
        req2 = UnifiedRequest.from_voice(probe)
        assert req2.metadata["stt"]["synthetic_probe"] is True


# ============================================================= WAV input
class TestWAVInput:
    def test_wav_full_flow(self, tmp_path):
        wav = _make_wav(tmp_path / "voice.wav")
        req = voice_file_request(wav, AudioIO(),
                                 _fake_stt(text="拼接 a 和 b"))
        assert req.source == "voice_file"
        assert req.input_file == wav
        assert req.task_text == "拼接 a 和 b"
        assert req.recognized_text == "拼接 a 和 b"

    def test_wav_missing_path_fails_explicitly(self, tmp_path):
        missing = str(tmp_path / "nope.wav")
        with pytest.raises(RequestBuildError) as exc_info:
            voice_file_request(missing, AudioIO(), _fake_stt())
        err = exc_info.value.task_error
        assert err.code is ErrorCode.E_WAV_LOAD
        assert err.details["reason"] == "file_not_found"
        # direct from_voice_file also refuses a non-existent path
        with pytest.raises(RequestBuildError):
            UnifiedRequest.from_voice_file(missing, _stt_success())

    def test_wav_undecodable_file_fails_explicitly(self, tmp_path):
        bad = tmp_path / "garbage.wav"
        bad.write_bytes(b"this is not a wav file at all")
        with pytest.raises(RequestBuildError) as exc_info:
            voice_file_request(str(bad), AudioIO(), _fake_stt())
        assert exc_info.value.task_error.code is ErrorCode.E_WAV_LOAD
        assert exc_info.value.task_error.details["reason"] == "undecodable"

    def test_wav_input_file_path_preserved(self, tmp_path):
        wav = _make_wav(tmp_path / "voice.wav")
        given = os.path.abspath(wav)
        req = voice_file_request(given, AudioIO(), _fake_stt())
        assert req.input_file == given

    def test_wav_not_modified(self, tmp_path):
        wav = _make_wav(tmp_path / "voice.wav")
        with open(wav, "rb") as f:
            before = hashlib.sha256(f.read()).hexdigest()
        voice_file_request(wav, AudioIO(), _fake_stt())
        with open(wav, "rb") as f:
            after = hashlib.sha256(f.read()).hexdigest()
        assert before == after

    def test_wav_stt_failure_propagates(self, tmp_path):
        wav = _make_wav(tmp_path / "voice.wav")

        class FailingSTT:
            name = "fake"

            def transcribe(self, audio_data, sample_rate, language=None):
                return {"success": False, "text": "", "language": None,
                        "segments": [], "duration": 0.0, "backend": "fake",
                        "error": "simulated STT failure",
                        "synthetic_probe": False}

        with pytest.raises(RequestBuildError) as exc_info:
            voice_file_request(wav, AudioIO(), FailingSTT())
        err = exc_info.value.task_error
        assert err.code is ErrorCode.E_STT_FAIL
        assert err.details["stt_error"] == "simulated STT failure"


# ======================================================== TaskState machine
TEXT_FLOW = ["RECEIVED", "PLANNING", "EXECUTING",
             "EVALUATING", "SAVING", "COMPLETED"]
VOICE_FLOW = ["RECEIVED", "TRANSCRIBING", "PLANNING", "EXECUTING",
              "EVALUATING", "SAVING", "COMPLETED"]


class TestTaskStateMachine:
    def test_default_state_is_idle(self):
        sm = TaskStateMachine()
        assert sm.current_state is TaskState.IDLE
        assert not sm.is_terminal
        assert sm.history == []

    def test_text_task_legal_flow(self):
        sm = TaskStateMachine()
        for target in TEXT_FLOW:
            assert sm.can_transition(target)
            sm.transition(target, reason="test")
        assert sm.current_state is TaskState.COMPLETED
        assert sm.is_terminal

    def test_voice_task_legal_flow(self):
        sm = TaskStateMachine()
        for target in VOICE_FLOW:
            sm.transition(target, reason="test")
        assert sm.current_state is TaskState.COMPLETED

    def test_optional_stages_may_be_skipped(self):
        # no evaluation, no save: EXECUTING -> COMPLETED directly
        sm = TaskStateMachine()
        sm.transition("RECEIVED")
        sm.transition("PLANNING")
        sm.transition("EXECUTING")
        sm.transition("COMPLETED")
        assert sm.current_state is TaskState.COMPLETED

    def test_illegal_transitions_rejected(self):
        sm = TaskStateMachine()
        for bad in ("EXECUTING", "COMPLETED", "SAVING", "TRANSCRIBING"):
            assert not sm.can_transition(bad)
            with pytest.raises(InvalidTransitionError):
                sm.transition(bad)
        with pytest.raises(ValueError):
            sm.transition("NOT_A_STATE")
        # state and history unchanged after rejected attempts
        assert sm.current_state is TaskState.IDLE
        assert sm.history == []

    def test_backwards_transitions_rejected(self):
        sm = TaskStateMachine()
        sm.transition("RECEIVED")
        sm.transition("PLANNING")
        with pytest.raises(InvalidTransitionError):
            sm.transition("RECEIVED")  # no going backwards

    def test_terminal_states_cannot_recover(self):
        paths = {
            "COMPLETED": TEXT_FLOW,
            "FAILED": ["RECEIVED"],
            "CANCELLED": ["RECEIVED"],
        }
        for terminal, path in paths.items():
            sm = TaskStateMachine()
            for step in path:
                sm.transition(step)
            if terminal == "FAILED":
                sm.transition("FAILED")
            elif terminal == "CANCELLED":
                sm.transition("CANCELLED")
            assert sm.is_terminal
            for other in TaskState:
                assert not sm.can_transition(other)
                with pytest.raises(InvalidTransitionError):
                    sm.transition(other)

    def test_history_records_every_transition(self):
        sm = TaskStateMachine()
        for i, target in enumerate(TEXT_FLOW):
            sm.transition(target, reason="step-%d" % i)
        h = sm.history
        assert len(h) == len(TEXT_FLOW)
        assert h[0]["previous_state"] == "IDLE"
        assert h[0]["new_state"] == "RECEIVED"
        expected_prev = ["IDLE"] + TEXT_FLOW[:-1]
        for prev, entry in zip(expected_prev, h):
            assert entry["previous_state"] == prev
        assert h[-1]["new_state"] == "COMPLETED"

    def test_history_entries_carry_timestamp_and_reason(self):
        sm = TaskStateMachine()
        sm.transition("RECEIVED", reason="user request arrived")
        sm.transition("PLANNING", reason=None)
        h = sm.history
        assert h[0]["reason"] == "user request arrived"
        assert h[1]["reason"] is None
        for entry in h:
            parsed = datetime.fromisoformat(entry["timestamp"])
            assert parsed.tzinfo is not None

    def test_history_is_protected_copy(self):
        sm = TaskStateMachine()
        sm.transition("RECEIVED")
        h = sm.history
        h[0]["new_state"] = "TAMPERED"
        h.append({"previous_state": "x", "new_state": "y",
                  "timestamp": "t", "reason": "z"})
        assert sm.history[0]["new_state"] == "RECEIVED"
        assert len(sm.history) == 1

    def test_transition_accepts_state_objects(self):
        sm = TaskStateMachine()
        sm.transition(TaskState.RECEIVED)
        assert sm.current_state is TaskState.RECEIVED


# ===================================================== ErrorCode & TaskError
REQUIRED_CODES = ["E_REC_FAIL", "E_STT_FAIL", "E_STT_EMPTY", "E_NO_IMAGE",
                  "E_IMG_NOT_FOUND", "E_IMG_FORMAT", "E_MATCH_FAIL",
                  "E_HOMO_FAIL", "E_STITCH_FAIL", "E_EVAL_FAIL",
                  "E_CACHE_STALE", "E_SAVE_FAIL", "E_TTS_FAIL"]


class TestErrorCodeAndTaskError:
    def test_all_required_codes_exist(self):
        for name in REQUIRED_CODES:
            code = ErrorCode[name]
            assert code.value == name

    def test_error_code_is_string_enum(self):
        assert ErrorCode.E_STT_FAIL == "E_STT_FAIL"
        assert ErrorCode("E_MATCH_FAIL") is ErrorCode.E_MATCH_FAIL
        with pytest.raises(ValueError):
            ErrorCode("E_NOT_A_REAL_CODE")

    def test_taskerror_carries_all_fields(self):
        err = TaskError(code=ErrorCode.E_STITCH_FAIL,
                        message="stitching failed: canvas too large",
                        stage="executing", retryable=False,
                        details={"max_canvas_pixels": 40_000_000,
                                 "raw_error": "cv2.error: canvas exceeds limit"})
        assert err.code is ErrorCode.E_STITCH_FAIL
        assert err.message == "stitching failed: canvas too large"
        assert err.stage == "executing"
        assert err.retryable is False
        assert err.details["max_canvas_pixels"] == 40_000_000
        assert "cv2.error" in err.details["raw_error"]

    def test_taskerror_to_dict_roundtrip(self):
        err = TaskError(ErrorCode.E_TTS_FAIL, "espeak-ng failed",
                        "saving", True, {"raw_error": "subprocess exited 1"})
        assert err.to_dict() == {
            "code": "E_TTS_FAIL",
            "message": "espeak-ng failed",
            "stage": "saving",
            "retryable": True,
            "details": {"raw_error": "subprocess exited 1"},
        }

    def test_taskerror_accepts_string_code(self):
        err = TaskError("E_SAVE_FAIL", "disk full", "saving", False)
        assert err.code is ErrorCode.E_SAVE_FAIL
        assert err.details == {}

    def test_taskerror_rejects_invalid_fields(self):
        with pytest.raises(ValueError):
            TaskError(ErrorCode.E_TTS_FAIL, "   ", "saving", True)
        with pytest.raises(ValueError):
            TaskError(ErrorCode.E_TTS_FAIL, "m", "", True)
        with pytest.raises(ValueError):
            TaskError(ErrorCode.E_TTS_FAIL, "m", "saving", "yes")
        with pytest.raises(ValueError):
            TaskError("NOT_A_CODE", "m", "saving", True)
        with pytest.raises(ValueError):
            TaskError(ErrorCode.E_TTS_FAIL, "m", "saving", True, details="x")

    def test_taskerror_details_not_shared_between_instances(self):
        a = TaskError(ErrorCode.E_STT_FAIL, "m1", "transcribing", True)
        b = TaskError(ErrorCode.E_STT_FAIL, "m2", "transcribing", True)
        assert a.details is not b.details
        a.details["extra"] = 1
        assert b.details == {}

    def test_request_build_error_carries_task_error(self):
        with pytest.raises(RequestBuildError) as exc_info:
            UnifiedRequest.from_voice({"success": False, "text": "",
                                       "error": "boom"})
        err = exc_info.value.task_error
        assert err.code is ErrorCode.E_STT_FAIL
        assert err.details["stt_error"] == "boom"
        assert "E_STT_FAIL" in str(exc_info.value)


# =================================================================== safety
def test_integration_import_is_side_effect_free():
    # importing src.integration (done at module import above) must not have
    # loaded the whisper model or any heavy inference dependency
    assert "faster_whisper" not in sys.modules
