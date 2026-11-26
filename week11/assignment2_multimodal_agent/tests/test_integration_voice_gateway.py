"""EriXNet Phase 7.5 — Voice Integration Gateway tests.

Covers spec §六 A–F (G is a manual real-voice smoke test, NOT part of
this automated suite — every test here runs offline, without a
microphone, network, or real speech model):

  A. STT            (a1–a9)   via process_voice_file / process_microphone
  B. UnifiedRequest (b1–b8)
  C. Orchestrator   (c1–c10)  real EriXNetOrchestrator, real registry chain
  D. Formatter      (d1–d9)   VoiceResponseFormatter units
  E. TTS            (e1–e7)
  F. Fake E2E       (f1)      FakeSTT + FakeTTS + real ReActAgent + real
                              image tools + real cache + real JSONL logger
  S. State/cancel   (s1–s3)   TaskStateMachine legality + cancel_event

All artifacts live under pytest ``tmp_path``.  Frozen Phase 1–7.4 files
are only IMPORTED, never modified.
"""

from __future__ import annotations

import copy
import json
import os
import threading

import cv2
import numpy as np
import pytest
import soundfile as sf

from src.audio.audio_io import AudioIO
from src.audio.stt.stt_engine import FakeSTT
from src.cache.cache_executor import CachedToolRegistry
from src.cache.cache_manager import CacheManager
from src.integration.image_context import ImageContextManager
from src.integration.orchestrator import (
    EriXNetOrchestrator,
    OrchestratorResult,
)
from src.integration.response_formatter import VoiceResponseFormatter
from src.integration.task_logger import TaskLogger
from src.integration.task_state import ErrorCode, TaskError
from src.integration.cache_validation import ValidatingCachedToolRegistry
from src.integration.voice_gateway import (
    VoiceGateway,
    VoiceTaskResult,
    make_default_tts_factory,
)

ZH_TASK = "請幫我拼接這兩張圖片"
ZH_TASK_EVAL = "請幫我拼接這兩張圖片，並評估結果"
EN_TASK = "Please stitch these two images"

IDENTITY_3X3 = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def write_png(path, w=96, h=128):
    img = np.full((h, w, 3), 128, dtype=np.uint8)
    assert cv2.imwrite(str(path), img)
    return str(path)


def write_wav(path, sr=16000, dur=1.0, freq=440.0):
    n = int(sr * dur)
    t = np.arange(n) / float(sr)
    wav = (0.2 * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    sf.write(str(path), wav, sr, subtype="PCM_16")
    return str(path)


def _sine(sr=16000, dur=1.0):
    t = np.arange(int(sr * dur)) / float(sr)
    return (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def make_images(tmp_path):
    """Two related textured images: image2 is image1 shifted 12 px, so
    F4 matching has genuine overlap (drives the real F1–F7 pipeline).

    Size 96x128 is a floor: 48x64 images yield 0 ORB keypoints with the
    Phase 2 detector defaults, which aborts the F3→F4→F5 chain.
    """
    rng = np.random.default_rng(7)
    base = rng.integers(0, 255, (128, 96, 3), dtype=np.uint8)
    p1 = tmp_path / "a.png"
    p2 = tmp_path / "b.png"
    assert cv2.imwrite(str(p1), base)
    assert cv2.imwrite(str(p2), np.roll(base, shift=12, axis=1))
    return str(p1), str(p2)


def ok_trace(answer="拼接完成，panorama 已儲存", artifacts=()):
    return {"success": True, "task": ZH_TASK, "planner": "rule",
            "intent": "stitch", "max_steps": 15, "steps": [],
            "final_answer": answer, "artifacts": list(artifacts),
            "error": None}


def fail_trace(error="stitch failed: the images do not overlap",
               intent="stitch"):
    return {"success": False, "task": ZH_TASK, "planner": "rule",
            "intent": intent, "max_steps": 15, "steps": [],
            "final_answer": None, "artifacts": [], "error": error}


class FakeOrchestrator:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def run(self, request):
        self.calls.append(request)
        return self.result


class CountingAgent:
    """Duck-typed agent: records calls, returns a fixed trace."""

    def __init__(self, trace):
        self.trace = trace
        self.runs = 0
        self.last_args = None

    def run(self, task, known_inputs=None):
        self.runs += 1
        self.last_args = (task, dict(known_inputs or {}))
        return self.trace


class RegistryAgent:
    """Duck-typed agent that performs ONE real tool call through the
    injected registry (for tool-logging assertions)."""

    def __init__(self, registry, trace):
        self.registry = registry
        self.trace = trace
        self.runs = 0

    def run(self, task, known_inputs=None):
        self.runs += 1
        ki = dict(known_inputs or {})
        self.registry.execute_tool("stitch_images", {
            "image1": ki["image1"], "image2": ki["image2"],
            "homography": IDENTITY_3X3,
            "save_path": os.path.join(os.path.dirname(ki["image1"]),
                                      "agent_panorama_c8.png")})
        return self.trace


class CrashSTT:
    name = "crash"

    def transcribe(self, audio_data, sample_rate, language=None):
        raise RuntimeError("simulated STT backend crash")


class FixedDictSTT:
    """Returns the SAME dict object every call (mutation checks)."""

    def __init__(self, result):
        self._result = result
        self.calls = 0

    def transcribe(self, audio_data, sample_rate, language=None):
        self.calls += 1
        return self._result


class FailingTTS:
    name = "failing"

    def __init__(self, mode="raise"):
        self.mode = mode
        self.calls = 0

    def is_available(self):
        return True

    def synthesize(self, text, output_path=None):
        self.calls += 1
        if self.mode == "raise":
            raise OSError("simulated TTS backend crash")
        return {"success": False, "audio_path": None, "sample_rate": None,
                "duration": 0.0, "backend": self.name,
                "error": "simulated espeak failure"}


def real_orch(tmp_path, agent, input_dir=None, log_dir=None):
    icm = ImageContextManager(input_dir=input_dir, base_dir=str(tmp_path))
    logger = TaskLogger(str(log_dir or (tmp_path / "logs")))
    orch = EriXNetOrchestrator(agent, icm, logger)
    return orch, logger


def voice_file_gateway(orch, tmp_path, stt=None, tts_dir=None,
                       task_logger=None):
    tts_dir = tts_dir or (tmp_path / "tts")
    return VoiceGateway(
        orch,
        audio_io=AudioIO(),
        stt_engine=stt or FakeSTT(text=ZH_TASK, language="zh"),
        tts_factory=make_default_tts_factory(backend="fake",
                                             output_dir=str(tts_dir)),
        task_logger=task_logger,
    )


def mic_gateway(orch, tmp_path, stt=None, recorder=None):
    rec = recorder or (lambda duration, device: (_sine(), 16000))
    return VoiceGateway(
        orch,
        audio_io=AudioIO(recorder=rec),
        stt_engine=stt or FakeSTT(text=ZH_TASK, language="zh"),
        tts_factory=make_default_tts_factory(
            backend="fake", output_dir=str(tmp_path / "tts")),
    )


def ok_result(task_id="t1", answer="拼接完成", artifacts=(),
              state="COMPLETED"):
    return OrchestratorResult(
        success=True, task_id=task_id, task_state=state,
        agent_result=ok_trace(answer=answer, artifacts=artifacts),
        image_paths=["/a.png", "/b.png"])


def fail_result(task_id="t2", code=ErrorCode.E_STITCH_FAIL,
                message="agent reported failure: stitch failed",
                stage="executing"):
    return OrchestratorResult(
        success=False, task_id=task_id, task_state="FAILED",
        agent_result=fail_trace(),
        error=TaskError(code=code, message=message, stage=stage,
                        retryable=True))


# ---------------------------------------------------------------------------
# A. STT
# ---------------------------------------------------------------------------
class TestSTT:
    def test_a1_normal_chinese(self, tmp_path):
        wav = write_wav(tmp_path / "v.wav")
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path)
        r = gw.process_voice_file(wav, known_inputs={})
        assert r.stt_success is True
        assert r.transcription == ZH_TASK
        assert r.language == "zh"
        assert r.request.source == "voice_file"
        assert r.task_success is True

    def test_a2_normal_english(self, tmp_path):
        wav = write_wav(tmp_path / "v.wav")
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(
            orch, tmp_path, stt=FakeSTT(text=EN_TASK, language="en"))
        r = gw.process_voice_file(wav, known_inputs={})
        assert r.transcription == EN_TASK
        assert r.language == "en"
        assert r.request.task_text == EN_TASK  # verbatim

    def test_a3_empty_recognition(self, tmp_path):
        wav = write_wav(tmp_path / "v.wav")
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(
            orch, tmp_path, stt=FakeSTT(text="   ", language="zh"))
        r = gw.process_voice_file(wav, known_inputs={})
        assert r.stt_success is False
        assert r.task_success is False
        assert r.error is not None
        assert r.error.code is ErrorCode.E_STT_EMPTY
        assert r.orchestrator_result is None
        assert orch.calls == []  # agent never reached

    def test_a4_stt_exception_structured(self, tmp_path):
        wav = write_wav(tmp_path / "v.wav")
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path, stt=CrashSTT())
        r = gw.process_voice_file(wav, known_inputs={})  # must not raise
        assert r.stt_success is False
        assert r.task_success is False
        assert r.error.code is ErrorCode.E_STT_FAIL
        assert "RuntimeError" in r.error.message
        assert "simulated STT backend crash" in r.error.details["raw_error"]
        assert orch.calls == []

    def test_a5_audio_file_missing(self, tmp_path):
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path)
        r = gw.process_voice_file(str(tmp_path / "nope.wav"),
                                  known_inputs={})
        assert r.stt_success is False
        assert r.error.code is ErrorCode.E_WAV_LOAD
        assert r.orchestrator_result is None

    def test_a6_unsupported_audio_format(self, tmp_path):
        bad = tmp_path / "bad.wav"
        bad.write_bytes(b"this is definitely not a wav file")
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path)
        r = gw.process_voice_file(str(bad), known_inputs={})
        assert r.stt_success is False
        assert r.error.code is ErrorCode.E_WAV_LOAD
        assert "undecodable" in r.error.details.get("reason", "")

    def test_a7_fake_stt_injection_labelled(self, tmp_path):
        wav = write_wav(tmp_path / "v.wav")
        stt = FakeSTT(text=ZH_TASK, language="zh")
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path, stt=stt)
        r = gw.process_voice_file(wav, known_inputs={})
        assert stt.calls == 1
        assert r.request.metadata["stt"]["backend"] == "fake"

    def test_a8_stt_failure_agent_never_runs(self, tmp_path):
        """Stronger form: REAL orchestrator + counting agent."""
        wav = write_wav(tmp_path / "v.wav")
        agent = CountingAgent(ok_trace())
        orch, _ = real_orch(tmp_path, agent)
        gw = voice_file_gateway(
            orch, tmp_path, stt=FakeSTT(text="", language="zh"))
        r = gw.process_voice_file(wav, known_inputs={})
        assert r.task_success is False
        assert r.error.code is ErrorCode.E_STT_EMPTY
        assert agent.runs == 0

    def test_a9_microphone_unavailable_clear_error(self, tmp_path):
        orch = FakeOrchestrator(ok_result())

        def bad_recorder(duration, device):
            raise RuntimeError("no input device")

        gw = mic_gateway(orch, tmp_path, recorder=bad_recorder)
        r = gw.process_microphone(duration=1.0)  # must not raise
        assert r.stt_success is False
        assert r.task_success is False
        assert r.error.code is ErrorCode.E_REC_FAIL
        assert "no input device" in r.error.details["raw_error"]


# ---------------------------------------------------------------------------
# B. UnifiedRequest
# ---------------------------------------------------------------------------
class TestUnifiedRequest:
    def _run(self, tmp_path, **kw):
        wav = write_wav(tmp_path / "v.wav")
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path)
        return gw.process_voice_file(wav, **kw)

    def test_b1_normal_voice_request(self, tmp_path):
        r = self._run(tmp_path)
        req = r.request
        assert req.source == "voice_file"
        assert req.task_text == ZH_TASK
        assert req.task_id  # non-empty
        assert req.created_at  # ISO-8601
        assert isinstance(req.known_inputs, dict)
        assert isinstance(req.metadata, dict)

    def test_b2_recognized_text_verbatim(self, tmp_path):
        r = self._run(tmp_path)
        assert r.request.recognized_text == ZH_TASK
        assert r.request.task_text == r.request.recognized_text

    def test_b3_language_preserved(self, tmp_path):
        r = self._run(tmp_path)
        assert r.request.language == "zh"

    def test_b4_input_file_preserved(self, tmp_path):
        wav = write_wav(tmp_path / "v.wav")
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path)
        r = gw.process_voice_file(wav, known_inputs={})
        assert r.request.input_file == str(wav)

    def test_b5_metadata_preserved(self, tmp_path):
        r = self._run(tmp_path, metadata={"user": "alice", "n": 1})
        assert r.request.metadata["user"] == "alice"
        assert r.request.metadata["n"] == 1
        assert r.request.metadata["stt"]["backend"] == "fake"

    def test_b6_known_inputs_preserved(self, tmp_path):
        p1, p2 = make_images(tmp_path)
        r = self._run(tmp_path, known_inputs={"image1": p1, "image2": p2})
        assert r.request.known_inputs == {"image1": p1, "image2": p2}

    def test_b7_task_id_respected(self, tmp_path):
        r = self._run(tmp_path, task_id="fixed-voice-id-42")
        assert r.request.task_id == "fixed-voice-id-42"

    def test_b8_original_stt_result_not_mutated(self, tmp_path):
        wav = write_wav(tmp_path / "v.wav")
        stt_result = {"success": True, "text": ZH_TASK, "language": "zh",
                      "duration": 1.0, "backend": "fake", "error": None,
                      "synthetic_probe": False}
        snapshot = copy.deepcopy(stt_result)
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path, stt=FixedDictSTT(stt_result))
        r = gw.process_voice_file(wav, known_inputs={})
        assert r.task_success is True
        assert stt_result == snapshot  # untouched


# ---------------------------------------------------------------------------
# C. Orchestrator integration
# ---------------------------------------------------------------------------
class TestOrchestratorIntegration:
    def test_c1_voice_success_calls_orchestrator(self, tmp_path):
        p1, p2 = make_images(tmp_path)
        agent = CountingAgent(ok_trace())
        orch, _ = real_orch(tmp_path, agent)
        gw = voice_file_gateway(orch, tmp_path)
        wav = write_wav(tmp_path / "v.wav")
        r = gw.process_voice_file(wav,
                                  known_inputs={"image1": p1, "image2": p2})
        assert r.task_success is True
        assert agent.runs == 1
        task, ki = agent.last_args
        assert task == ZH_TASK
        assert ki == {"image1": p1, "image2": p2}

    def test_c2_text_task_skips_stt(self, tmp_path):
        stt = FakeSTT(text=ZH_TASK, language="zh")
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path, stt=stt)
        r = gw.process_text("拼接", known_inputs={})
        assert stt.calls == 0
        assert r.stt_success is True
        assert r.metadata["stt"] == "skipped"

    def test_c3_voice_source_preserved(self, tmp_path):
        p1, p2 = make_images(tmp_path)
        agent = CountingAgent(ok_trace())
        orch, _ = real_orch(tmp_path, agent)
        gw = voice_file_gateway(orch, tmp_path)
        wav = write_wav(tmp_path / "v.wav")
        r = gw.process_voice_file(wav,
                                  known_inputs={"image1": p1, "image2": p2})
        assert r.orchestrator_result.metadata["request_source"] == \
            "voice_file"

    def test_c4_image_inputs_passed(self, tmp_path):
        p1, p2 = make_images(tmp_path)
        agent = CountingAgent(ok_trace())
        orch, _ = real_orch(tmp_path, agent)
        gw = voice_file_gateway(orch, tmp_path)
        wav = write_wav(tmp_path / "v.wav")
        r = gw.process_voice_file(wav,
                                  known_inputs={"image1": p1, "image2": p2})
        assert r.orchestrator_result.image_paths == [p1, p2]

    def test_c5_no_images_agent_not_called(self, tmp_path):
        agent = CountingAgent(ok_trace())
        orch, _ = real_orch(tmp_path, agent, input_dir=None)
        gw = voice_file_gateway(orch, tmp_path)
        wav = write_wav(tmp_path / "v.wav")
        r = gw.process_voice_file(wav, known_inputs={})
        assert r.task_success is False
        assert r.error.code is ErrorCode.E_NO_IMAGE
        assert agent.runs == 0
        assert r.orchestrator_result.agent_result is None
        assert "找不到" in r.speech_text

    def test_c6_agent_failure_reported(self, tmp_path):
        p1, p2 = make_images(tmp_path)
        agent = CountingAgent(fail_trace())
        orch, _ = real_orch(tmp_path, agent)
        gw = voice_file_gateway(orch, tmp_path)
        wav = write_wav(tmp_path / "v.wav")
        r = gw.process_voice_file(wav,
                                  known_inputs={"image1": p1, "image2": p2})
        assert r.task_success is False
        assert r.error.code is ErrorCode.E_STITCH_FAIL
        assert r.orchestrator_result is not None
        assert r.orchestrator_result.agent_result is not None
        assert r.speech_text.startswith("圖片拼接失敗")
        assert r.final_state == "FAILED"

    def test_c7_f6_stale_adapter_enabled_in_formal_chain(self, tmp_path):
        """The formal registry chain carries the Phase 7.4 adapter, and
        the chain FUNCTIONALLY re-executes a stale F6 HIT."""
        from src.agent import ReActAgent
        from src.integration.orchestrator import LoggingToolRegistry
        from src.tool_registry import ToolRegistry

        p1, p2 = make_images(tmp_path)
        tool_reg = ToolRegistry()
        cmgr = CacheManager(cache_dir=str(tmp_path / "cache"))
        cached = CachedToolRegistry(tool_reg, cmgr)
        validating = ValidatingCachedToolRegistry(cached,
                                                  base_dir=str(tmp_path))
        logger = TaskLogger(str(tmp_path / "logs"))
        logging_reg = LoggingToolRegistry(validating, logger)
        agent = ReActAgent(registry=logging_reg,
                           work_dir=str(tmp_path / "work"))

        # chain types, outermost -> innermost
        assert isinstance(agent.registry, LoggingToolRegistry)
        assert agent.registry.inner is validating
        assert validating._inner is cached
        assert cached._registry is tool_reg

        # functional: stale F6 HIT through the FULL chain
        save = tmp_path / "f6_fixed.png"
        args = {"image1": p1, "image2": p2, "homography": IDENTITY_3X3,
                "save_path": str(save)}
        e1 = agent.registry.execute_tool("stitch_images", args)
        assert e1["success"] is True
        assert e1["cache"]["status"] == "miss"
        assert save.is_file()
        save.unlink()  # make the cached HIT stale
        e2 = agent.registry.execute_tool("stitch_images", args)
        assert e2["success"] is True
        assert e2["cache"]["status"] == "miss"
        assert "invalidated" in e2["cache"].get("note", "")
        assert save.is_file()  # fresh panorama re-created

    def test_c8_logging_records_tool_execution(self, tmp_path):
        from src.integration.orchestrator import LoggingToolRegistry
        from src.tool_registry import ToolRegistry

        p1, p2 = make_images(tmp_path)
        tool_reg = ToolRegistry()
        logger = TaskLogger(str(tmp_path / "logs"))
        logging_reg = LoggingToolRegistry(tool_reg, logger)
        agent = RegistryAgent(logging_reg, ok_trace())
        orch = EriXNetOrchestrator(agent,
                                   ImageContextManager(input_dir=None,
                                                       base_dir=str(tmp_path)),
                                   logger)
        gw = voice_file_gateway(orch, tmp_path, task_logger=logger)
        wav = write_wav(tmp_path / "v.wav")
        r = gw.process_voice_file(wav,
                                  known_inputs={"image1": p1, "image2": p2})
        assert r.task_success is True
        logf = logger.file_for(r.request.task_id)
        assert logf.is_file()
        events = [json.loads(line)["event"]
                  for line in logf.read_text().splitlines()]
        assert "tool_execution" in events
        tools = [json.loads(line)["tool_name"]
                 for line in logf.read_text().splitlines()
                 if json.loads(line)["event"] == "tool_execution"]
        assert "stitch_images" in tools
        assert "voice_stage" in events  # gateway-level stage log

    def test_c9_no_duplicate_task_id(self, tmp_path):
        p1, p2 = make_images(tmp_path)
        agent = CountingAgent(ok_trace())
        orch, logger = real_orch(tmp_path, agent)
        gw = voice_file_gateway(orch, tmp_path)
        wav = write_wav(tmp_path / "v.wav")
        r1 = gw.process_voice_file(wav,
                                   known_inputs={"image1": p1,
                                                 "image2": p2})
        r2 = gw.process_voice_file(wav,
                                   known_inputs={"image1": p1,
                                                 "image2": p2})
        assert r1.request.task_id != r2.request.task_id
        files = {logger.file_for(r1.request.task_id),
                 logger.file_for(r2.request.task_id)}
        assert len(files) == 2

    def test_c10_no_duplicate_execution(self, tmp_path):
        p1, p2 = make_images(tmp_path)
        agent = CountingAgent(ok_trace())
        orch, _ = real_orch(tmp_path, agent)
        gw = voice_file_gateway(orch, tmp_path)
        wav = write_wav(tmp_path / "v.wav")
        r = gw.process_voice_file(wav,
                                  known_inputs={"image1": p1, "image2": p2})
        assert r.task_success is True
        assert agent.runs == 1  # exactly one agent run per task


# ---------------------------------------------------------------------------
# D. Formatter
# ---------------------------------------------------------------------------
class TestFormatter:
    def setup_method(self):
        self.f = VoiceResponseFormatter()

    def test_d1_success(self):
        r = self.f.format(orchestrator_result=ok_result(
            answer="兩張圖片已完成拼接",
            artifacts=["/tmp/run/pano.png", "/tmp/run/report.json"]))
        assert r["success"] is True
        assert r["case"] == "task_success"
        assert "已完成" in r["speech_text"]
        assert "pano.png" in r["speech_text"]
        assert "/tmp/run/pano.png" not in r["speech_text"]  # speech-safe
        assert r["paths"] == ["/tmp/run/pano.png", "/tmp/run/report.json"]

    def test_d2_failure(self):
        r = self.f.format(orchestrator_result=fail_result(
            code=ErrorCode.E_STITCH_FAIL,
            message="agent reported failure: stitch failed: no overlap"))
        assert r["success"] is False
        assert "拼接失敗" in r["speech_text"]
        assert "失敗" in r["full_text"]

    def test_d3_no_image(self):
        r = self.f.format(orchestrator_result=fail_result(
            code=ErrorCode.E_NO_IMAGE,
            message="No images provided (no known_inputs, no explicit "
                    "path in task text, no input_dir configured)"))
        assert r["success"] is False
        assert r["case"] == "no_image"
        assert "找不到" in r["speech_text"]

    def test_d4_f6_stitch_failure(self):
        r = self.f.format(orchestrator_result=fail_result(
            code=ErrorCode.E_STITCH_FAIL,
            message="agent reported failure: stitch failed: canvas too "
                    "large"))
        assert r["case"] == "stitch_failed"
        assert r["success"] is False
        assert "canvas too large" in r["speech_text"]

    def test_d5_f7_evaluation_failure(self):
        r = self.f.format(orchestrator_result=fail_result(
            code=ErrorCode.E_EVAL_FAIL,
            message="agent reported failure: quality gate failed"))
        assert r["case"] == "evaluation_failed"
        assert "評估失敗" in r["speech_text"]
        assert r["success"] is False

    def test_d6_stt_failure(self):
        err = TaskError(code=ErrorCode.E_STT_EMPTY,
                        message="recognized text is empty — nothing to "
                                "execute",
                        stage="transcribing", retryable=True)
        r = self.f.format(stt_error=err)
        assert r["case"] == "stt_failed"
        assert r["success"] is False
        assert "辨識" in r["speech_text"]
        assert "已完成" not in r["speech_text"]
        assert "Agent 未執行" in r["full_text"]

    def test_d7_tts_failure_keeps_task_success(self):
        tts_err = TaskError(code=ErrorCode.E_TTS_FAIL,
                            message="TTS synthesis failed: espeak error",
                            stage="saving", retryable=True)
        r = self.f.format(orchestrator_result=ok_result(), tts_error=tts_err)
        assert r["success"] is True
        assert r["case"] == "task_success"
        assert "語音合成失敗" in r["full_text"]
        assert "語音合成失敗" not in r["speech_text"]  # not read aloud

    def test_d8_failures_never_formatted_as_success(self):
        for orch in (fail_result(), fail_result(code=ErrorCode.E_NO_IMAGE),
                     fail_result(code=ErrorCode.E_STITCH_FAIL),
                     fail_result(code=ErrorCode.E_EVAL_FAIL)):
            r = self.f.format(orchestrator_result=orch)
            assert r["success"] is False
            assert "已完成" not in r["speech_text"]
            assert "任務狀態：失敗" in r["full_text"]
        r = self.f.format(stt_error=TaskError(
            code=ErrorCode.E_STT_FAIL, message="boom",
            stage="transcribing", retryable=True))
        assert r["success"] is False
        assert "已完成" not in r["speech_text"]

    def test_d9_traceback_never_in_speech(self):
        tb = ("agent reported failure: stitch failed\n"
              "Traceback (most recent call last):\n"
              '  File "/a/b/c.py", line 9, in <module>\n'
              "    boom()\nValueError: oops")
        r = self.f.format(orchestrator_result=fail_result(
            code=ErrorCode.E_STITCH_FAIL, message=tb))
        assert "Traceback" not in r["speech_text"]
        assert "/a/b/c.py" not in r["speech_text"]
        assert "stitch failed" in r["speech_text"]
        assert "Traceback" in r["full_text"]  # verbatim for humans


# ---------------------------------------------------------------------------
# E. TTS
# ---------------------------------------------------------------------------
class TestTTS:
    def _wav(self, tmp_path):
        return write_wav(tmp_path / "v.wav")

    def test_e1_chinese_tts(self, tmp_path):
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path)
        r = gw.process_voice_file(self._wav(tmp_path), known_inputs={})
        assert r.tts_success is True
        assert r.audio_output_path is not None
        assert os.path.isfile(r.audio_output_path)
        assert r.audio_output_path.startswith(str(tmp_path))

    def test_e2_english_tts(self, tmp_path):
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(
            orch, tmp_path, stt=FakeSTT(text=EN_TASK, language="en"))
        r = gw.process_voice_file(self._wav(tmp_path), known_inputs={})
        assert r.tts_success is True
        assert os.path.isfile(r.audio_output_path)

    def test_e3_tts_exception_structured(self, tmp_path):
        orch = FakeOrchestrator(ok_result())
        gw = VoiceGateway(
            orch, audio_io=AudioIO(),
            stt_engine=FakeSTT(text=ZH_TASK, language="zh"),
            tts_factory=lambda lang: FailingTTS(mode="raise"))
        r = gw.process_voice_file(self._wav(tmp_path), known_inputs={})
        assert r.task_success is True  # task outcome unchanged
        assert r.tts_success is False
        assert r.error is not None
        assert r.error.code is ErrorCode.E_TTS_FAIL
        assert r.audio_output_path is None
        assert "拼接完成" in r.speech_text  # task text preserved
        assert "任務狀態：成功" in r.response_text

    def test_e4_output_file_exists(self, tmp_path):
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path)
        r = gw.process_voice_file(self._wav(tmp_path), known_inputs={})
        assert os.path.isfile(r.audio_output_path)
        assert os.path.getsize(r.audio_output_path) > 0

    def test_e5_output_decodable(self, tmp_path):
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path)
        r = gw.process_voice_file(self._wav(tmp_path), known_inputs={})
        data, sr = sf.read(r.audio_output_path, dtype="float32",
                           always_2d=False)
        assert len(data) > 0
        assert int(sr) > 0
        rms = float(np.sqrt(np.mean(np.square(data, dtype=np.float64))))
        assert rms > 0.001  # non-silent (FakeTTS writes a 440 Hz tone)

    def test_e6_tts_failure_does_not_flip_task_success(self, tmp_path):
        orch = FakeOrchestrator(ok_result())
        gw = VoiceGateway(
            orch, audio_io=AudioIO(),
            stt_engine=FakeSTT(text=ZH_TASK, language="zh"),
            tts_factory=lambda lang: FailingTTS(mode="return_fail"))
        r = gw.process_voice_file(self._wav(tmp_path), known_inputs={})
        assert r.task_success is True
        assert r.tts_success is False
        assert r.error.code is ErrorCode.E_TTS_FAIL
        assert r.final_state == "COMPLETED"  # E_TTS_FAIL enters COMPLETED

    def test_e7_fake_tts_injection_and_language_caching(self, tmp_path):
        factory = make_default_tts_factory(backend="fake",
                                           output_dir=str(tmp_path / "tts"))
        zh1 = factory("zh")
        zh2 = factory("zh")
        en = factory("en")
        assert zh1 is zh2  # cached per language
        assert en is not zh1
        assert zh1.backend.name == "fake"
        orch = FakeOrchestrator(ok_result())
        gw = VoiceGateway(orch, audio_io=AudioIO(),
                          stt_engine=FakeSTT(text=ZH_TASK, language="zh"),
                          tts_factory=factory)
        r = gw.process_voice_file(self._wav(tmp_path), known_inputs={})
        assert r.tts_success is True
        assert r.audio_output_path.startswith(str(tmp_path / "tts"))


# ---------------------------------------------------------------------------
# F. Fake E2E (spec §六 F — NOT a real-microphone claim)
# ---------------------------------------------------------------------------
class TestFakeE2E:
    def test_f01_full_fake_voice_pipeline(self, tmp_path):
        from src.agent import ReActAgent
        from src.integration.orchestrator import LoggingToolRegistry
        from src.tool_registry import ToolRegistry

        # 1) two synthetic images + one synthetic voice file
        p1, p2 = make_images(tmp_path)
        wav = write_wav(tmp_path / "voice.wav", dur=1.0)
        base = tmp_path / "proj"
        base.mkdir()

        # formal registry chain (spec §四 功能 5 order)
        tool_reg = ToolRegistry()
        cmgr = CacheManager(cache_dir=str(base / "cache"))
        cached = CachedToolRegistry(tool_reg, cmgr)
        validating = ValidatingCachedToolRegistry(cached,
                                                  base_dir=str(base))
        logger = TaskLogger(str(base / "logs"))
        logging_reg = LoggingToolRegistry(validating, logger)
        agent = ReActAgent(registry=logging_reg,
                           work_dir=str(base / "work"))
        icm = ImageContextManager(input_dir=None, base_dir=str(base))
        orch = EriXNetOrchestrator(agent, icm, logger)
        gw = VoiceGateway(
            orch,
            audio_io=AudioIO(),
            stt_engine=FakeSTT(text=ZH_TASK_EVAL, language="zh"),
            tts_factory=make_default_tts_factory(
                backend="fake", output_dir=str(base / "tts")),
            task_logger=logger)

        # 3–6) voice in -> STT -> UnifiedRequest -> orchestrator
        r = gw.process_voice_file(wav,
                                  known_inputs={"image1": p1,
                                                "image2": p2})

        # 12) all results correct
        # task + STT + TTS axes
        assert r.task_success is True
        assert r.stt_success is True
        assert r.tts_success is True
        assert r.cancelled is False
        assert r.error is None
        # STT text (fake, honestly labelled)
        assert r.transcription == ZH_TASK_EVAL
        assert r.request.task_text == ZH_TASK_EVAL
        assert r.request.metadata["stt"]["backend"] == "fake"
        # 7–8) agent ran the real image tools; F6 produced a panorama
        trace = r.orchestrator_result.agent_result
        assert trace["success"] is True
        tools = [s["action"]["tool"] for s in trace["steps"]]
        assert "stitch_images" in tools
        f6 = next(s for s in trace["steps"]
                  if s["action"]["tool"] == "stitch_images")
        pano = f6["observation"]["result"]["panorama_path"]
        assert os.path.isfile(pano)  # panorama exists
        img = cv2.imread(pano, cv2.IMREAD_UNCHANGED)
        assert img is not None and img.size > 0  # OpenCV-decodable
        # 9) F7 actually read the NEW panorama from disk
        assert "evaluate_stitch" in tools
        f7 = next(s for s in trace["steps"]
                  if s["action"]["tool"] == "evaluate_stitch")
        assert trace["steps"].index(f6) < trace["steps"].index(f7)
        assert f7["observation"]["result"]["metrics"]["panorama_valid"] \
            is True
        # 11) TTS output correct (decodable, non-silent, under proj)
        assert r.audio_output_path is not None
        assert os.path.isfile(r.audio_output_path)
        assert r.audio_output_path.startswith(str(base / "tts"))
        data, sr = sf.read(r.audio_output_path, dtype="float32",
                           always_2d=False)
        assert len(data) > 0
        # 10) formatter text
        assert "已完成" in r.speech_text
        # JSONL log exists with all event kinds
        logf = logger.file_for(r.request.task_id)
        assert logf.is_file()
        events = [json.loads(line)["event"]
                  for line in logf.read_text().splitlines()]
        for needed in ("state_transition", "tool_execution", "task_result",
                       "voice_stage"):
            assert needed in events
        # TaskStateMachine final state correct (voice path: TRANSCRIBING)
        states = [e["new_state"] for e in r.state_history]
        assert "TRANSCRIBING" in states
        assert states[-1] == "COMPLETED"
        assert r.final_state == "COMPLETED"


# ---------------------------------------------------------------------------
# S. State machine & cancellation
# ---------------------------------------------------------------------------
class TestStateAndCancel:
    def test_s1_voice_states_incl_transcribing_text_skips(self, tmp_path):
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path)
        wav = write_wav(tmp_path / "v.wav")
        rv = gw.process_voice_file(wav, known_inputs={})
        sv = [e["new_state"] for e in rv.state_history]
        assert "TRANSCRIBING" in sv
        assert sv[-1] == "COMPLETED"

        rt = gw.process_text("拼接", known_inputs={})
        st = [e["new_state"] for e in rt.state_history]
        assert "TRANSCRIBING" not in st  # text skips it (legal per table)
        assert st[-1] == "COMPLETED"

    def test_s2_cancel_before_execution(self, tmp_path):
        orch = FakeOrchestrator(ok_result())
        gw = voice_file_gateway(orch, tmp_path)
        wav = write_wav(tmp_path / "v.wav")
        ev = threading.Event()
        ev.set()
        r = gw.process_voice_file(wav, known_inputs={}, cancel_event=ev)
        assert r.cancelled is True
        assert r.task_success is False
        assert r.error is None
        assert r.final_state == "CANCELLED"
        assert orch.calls == []  # agent/orchestrator never ran
        assert r.speech_text == "任務已取消。"
        # every transition was legal (machine would have raised otherwise)
        states = [e["new_state"] for e in r.state_history]
        assert states[-1] == "CANCELLED"

    def test_s3_microphone_success_path(self, tmp_path):
        orch = FakeOrchestrator(ok_result())
        gw = mic_gateway(orch, tmp_path,
                         stt=FakeSTT(text=ZH_TASK, language="zh"))
        r = gw.process_microphone(duration=1.0)
        assert r.stt_success is True
        assert r.transcription == ZH_TASK
        assert r.task_success is True
        rec = r.request.metadata["recording"]
        assert rec["sample_rate"] == 16000
        assert rec["resampled"] is False
        sv = [e["new_state"] for e in r.state_history]
        assert "TRANSCRIBING" in sv


# ---------------------------------------------------------------------------
# constructor contract
# ---------------------------------------------------------------------------
class TestConstructor:
    def test_orchestrator_without_run_rejected(self):
        with pytest.raises(ValueError):
            VoiceGateway(object())

    def test_result_invariants(self):
        with pytest.raises(ValueError):
            VoiceTaskResult(
                request=None, transcription=None, language=None,
                orchestrator_result=None, response_text="",
                speech_text="", audio_output_path=None,
                task_success=True, stt_success=True, tts_success=True,
                cancelled=False,
                error=TaskError(code=ErrorCode.E_STITCH_FAIL,
                                message="x", stage="executing",
                                retryable=True),
                final_state="FAILED")
