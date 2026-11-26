"""EriXNet Phase 7.6 — Final End-to-End Validation.

Spec §四–§七.  Everything runs offline in pytest ``tmp_path``; the two
repo demo images (``data/demo_input/``, explicitly marked SYNTHETIC in
``provenance.json``) are only READ, never modified.  Real-voice items
that require a human voice sample NOT PRESENT in the repo are marked
NOT RUN via ``pytest.skip`` with an explicit reason — never faked.

Layout:
  A. Real-Image E2E (synthetic demo images, marked)      a1–a2
  B. Real-voice acceptance (Whisper standalone + guard)  b1–b2
  C. Failure scenarios (input / agent-tool / voice-out)  c1–c23
  D. Stability & isolation (spec §七)                    d1–d10
"""

from __future__ import annotations

import glob
import json
import os
import sys
import time

import cv2
import numpy as np
import pytest
import soundfile as sf

from src.audio.audio_io import AudioIO
from src.audio.stt.stt_engine import FakeSTT, STTEngine
from src.agent import ReActAgent
from src.cache.cache_executor import CachedToolRegistry
from src.cache.cache_manager import CacheManager
from src.integration.image_context import ImageContextManager
from src.integration.orchestrator import LoggingToolRegistry
from src.integration.task_logger import TaskLogger
from src.integration.task_state import ErrorCode
from src.integration.cache_validation import ValidatingCachedToolRegistry
from src.integration.voice_gateway import (
    VoiceGateway,
    build_voice_gateway,
    make_default_tts_factory,
)
from src.tool_registry import ToolRegistry

PROJ = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
DEMO_DIR = os.path.join(PROJ, "data", "demo_input")
DEMO_LEFT = os.path.join(DEMO_DIR, "synthetic_left.png")
DEMO_RIGHT = os.path.join(DEMO_DIR, "synthetic_right.png")

TEXT_TASK = "請幫我拼接這兩張圖片，並評估拼接結果。"
VOICE_TASK = "請幫我拼接這兩張圖片，並評估結果"

RECORDINGS = (
    "outputs/audio/record_20261126_125304.wav",
    "outputs/audio/record_20261126_125946.wav",
)


@pytest.fixture(scope="module", autouse=True)
def _purge_whisper_after_module():
    """Test isolation: this module's b1/b2 load faster_whisper into
    sys.modules.  A frozen Phase 7.1 test asserts the bare
    `import src.integration` is side-effect-free, i.e. faster_whisper is
    NOT in sys.modules — and pytest collects this module (tests/e2e)
    alphabetically before tests/test_integration_request.py.  Purge the
    lazy inference package after this module's tests finish so suite
    order cannot flip a frozen green test to red."""
    yield
    for mod in [m for m in sys.modules
                if m == "faster_whisper"
                or m.startswith("faster_whisper.")]:
        del sys.modules[mod]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def demo_images():
    assert os.path.isfile(DEMO_LEFT) and os.path.isfile(DEMO_RIGHT)
    prov = json.load(open(os.path.join(DEMO_DIR, "provenance.json"),
                          encoding="utf-8"))
    assert prov["type"] == "synthetic"  # must stay honestly marked
    return DEMO_LEFT, DEMO_RIGHT


def write_wav(path, sr=16000, dur=1.0, freq=440.0, amp=0.2):
    n = int(sr * dur)
    t = np.arange(n) / float(sr)
    wav = (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    sf.write(str(path), wav, sr, subtype="PCM_16")
    return str(path)


def write_solid_png(path, w=48, h=64, value=100):
    img = np.full((h, w, 3), value, dtype=np.uint8)
    assert cv2.imwrite(str(path), img)
    return str(path)


def write_noise_png(path, seed, w=96, h=128, shift=0):
    rng = np.random.default_rng(seed)
    img = rng.integers(0, 255, (h, w, 3), dtype=np.uint8)
    if shift:
        img = np.roll(img, shift=shift, axis=1)
    assert cv2.imwrite(str(path), img)
    return str(path)


def formal_stack(root, stt=None, tts_factory=None, agent=None,
                 input_dir=None):
    """The formal registry chain exactly as spec §四 功能 5 requires:
    ReActAgent -> LoggingToolRegistry -> ValidatingCachedToolRegistry ->
    CachedToolRegistry -> ToolRegistry."""
    base = root
    base.mkdir(parents=True, exist_ok=True)
    tool_reg = ToolRegistry()
    cmgr = CacheManager(cache_dir=str(base / "cache"))
    cached = CachedToolRegistry(tool_reg, cmgr)
    validating = ValidatingCachedToolRegistry(cached,
                                              base_dir=str(base))
    logger = TaskLogger(str(base / "logs"))
    logging_reg = LoggingToolRegistry(validating, logger)
    ag = agent if agent is not None else ReActAgent(
        registry=logging_reg, work_dir=str(base / "work"))
    icm = ImageContextManager(input_dir=input_dir, base_dir=str(base))
    from src.integration.orchestrator import EriXNetOrchestrator
    orch = EriXNetOrchestrator(ag, icm, logger)
    if tts_factory is None:
        tts_factory = make_default_tts_factory(
            backend="fake", output_dir=str(base / "tts"))
    if stt is None:
        stt = FakeSTT(text=VOICE_TASK, language="zh")
    gw = VoiceGateway(orch, audio_io=AudioIO(), stt_engine=stt,
                      tts_factory=tts_factory, task_logger=logger)
    return gw, ag, logger, base, validating, cached


def events_of(logger, task_id):
    f = logger.file_for(task_id)
    if not f.is_file():
        return []
    return [json.loads(line) for line in f.read_text().splitlines()]


def step_tools(trace):
    return [s["action"]["tool"] for s in trace["steps"]]


def step_by_tool(trace, tool):
    return [s for s in trace["steps"] if s["action"]["tool"] == tool]


class CrashSTT:
    def transcribe(self, audio_data, sample_rate, language=None):
        raise RuntimeError("simulated STT backend crash")


class EmptySTT:
    """success=True but empty text (STT 回傳空白)."""

    def transcribe(self, audio_data, sample_rate, language=None):
        return {"success": True, "text": "", "language": "zh",
                "duration": 1.0, "backend": "fake", "error": None,
                "synthetic_probe": False}


class NoLangSTT:
    """success=True, valid text, language=None (language fallback test)."""

    def transcribe(self, audio_data, sample_rate, language=None):
        return {"success": True, "text": VOICE_TASK, "language": None,
                "duration": 1.0, "backend": "fake", "error": None,
                "synthetic_probe": False}


class GarbageTTS:
    """synthesizes 'successfully' but writes undecodable bytes."""

    def __init__(self, payload=b"THIS IS NOT A WAV FILE"):
        self._payload = payload
        self.calls = 0
        self.name = "garbage"

    def is_available(self):
        return True

    def synthesize(self, text, output_path=None):
        self.calls += 1
        if output_path is None:
            output_path = "garbage_out.wav"
        with open(output_path, "wb") as f:
            f.write(self._payload)
        return {"success": True, "audio_path": output_path,
                "sample_rate": 22050, "duration": 0.5,
                "backend": self.name, "error": None}


class FailingTTS:
    def __init__(self, mode="raise"):
        self.mode = mode
        self.calls = 0
        self.name = "failing"

    def is_available(self):
        return True

    def synthesize(self, text, output_path=None):
        self.calls += 1
        if self.mode == "raise":
            raise OSError("simulated espeak crash")
        return {"success": False, "audio_path": None, "sample_rate": None,
                "duration": 0.0, "backend": self.name,
                "error": "simulated espeak failure"}


def make_tts(mode):
    if mode == "raise":
        return lambda lang: FailingTTS(mode="raise")
    if mode == "return_fail":
        return lambda lang: FailingTTS(mode="return_fail")
    if mode == "garbage":
        return lambda lang: GarbageTTS(b"NOT A WAV")
    if mode == "empty":
        return lambda lang: GarbageTTS(b"")
    raise ValueError("unknown TTS mode %r" % mode)


class CountingAgent:
    def __init__(self, trace):
        self.trace = trace
        self.runs = 0

    def run(self, task, known_inputs=None):
        self.runs += 1
        return self.trace


def ok_trace(answer="拼接完成，panorama 已儲存"):
    return {"success": True, "task": TEXT_TASK, "planner": "rule",
            "intent": "stitch", "max_steps": 15, "steps": [],
            "final_answer": answer, "artifacts": [], "error": None}


@pytest.fixture(scope="module")
def whisper():
    """One real WhisperSTT (small, CPU int8, offline) shared by all
    real-STT tests in this module."""
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    return STTEngine(backend="whisper", model_size="small")


# ===========================================================================
# A. Real-Image E2E (synthetic demo images — honestly marked)
# ===========================================================================
class TestRealImageE2E:
    def test_a1_text_e2e_full_flow(self, tmp_path):
        p1, p2 = demo_images()
        gw, agent, logger, base, *_ = formal_stack(
            tmp_path, stt=FakeSTT(text=TEXT_TASK, language="zh"))
        r = gw.process_text(TEXT_TASK,
                            known_inputs={"image1": p1, "image2": p2})

        # task + agent level
        assert r.task_success is True
        assert r.error is None
        trace = r.orchestrator_result.agent_result
        assert trace["success"] is True
        tools = step_tools(trace)
        # F1–F7 actually executed, in pipeline order
        assert tools.count("inspect_image") == 2
        assert tools.count("detect_keypoints") == 2
        for t in ("match_features", "estimate_homography",
                  "stitch_images", "evaluate_stitch"):
            assert t in tools
        assert tools.index("stitch_images") < \
            tools.index("evaluate_stitch")

        # F6 panorama exists + decodable
        f6 = step_by_tool(trace, "stitch_images")[0]
        res6 = f6["observation"]["result"]
        pano = res6["panorama_path"]
        assert os.path.isfile(pano)
        img = cv2.imread(pano, cv2.IMREAD_UNCHANGED)
        assert img is not None and img.size > 0
        assert res6["panorama_width"] == int(img.shape[1])
        assert res6["panorama_height"] == int(img.shape[0])

        # F7 read the NEW panorama; metrics present
        f7 = step_by_tool(trace, "evaluate_stitch")[0]
        res7 = f7["observation"]["result"]
        assert res7["success"] is True
        assert res7["metrics"]["panorama_valid"] is True
        assert "good_match_count" in res7["metrics"]
        assert "panorama_pixels" in res7["metrics"]

        # JSONL complete
        ev = events_of(logger, r.request.task_id)
        kinds = {e["event"] for e in ev}
        assert {"state_transition", "tool_execution", "task_result",
                "voice_stage"} <= kinds
        assert all(e["task_id"] == r.request.task_id for e in ev)

        # terminal state correct
        states = [e["new_state"] for e in r.state_history]
        assert states[-1] == "COMPLETED"
        assert r.final_state == "COMPLETED"

        # spec §四 A measurements, recorded verbatim
        kp = {s["action"]["arguments"]["image"]:
              s["observation"]["result"]["keypoint_count"]
              for s in step_by_tool(trace, "detect_keypoints")}
        match = step_by_tool(trace, "match_features")[0] \
            ["observation"]["result"]
        homo = step_by_tool(trace, "estimate_homography")[0] \
            ["observation"]["result"]
        measurements = {
            "provenance": "data/demo_input (SYNTHETIC, marked)",
            "images": {
                "left": {"width": int(img2_w(p1)), "height": int(img2_h(p1)),
                         "format": "png",
                         "file_size_bytes": os.path.getsize(p1),
                         "orb_keypoint_count": int(kp[p1])},
                "right": {"width": int(img2_w(p2)), "height": int(img2_h(p2)),
                          "format": "png",
                          "file_size_bytes": os.path.getsize(p2),
                          "orb_keypoint_count": int(kp[p2])},
            },
            "good_match_count": int(match["good_match_count"]),
            "homography": {"success": bool(homo["success"]),
                           "inlier_count": int(homo["inlier_count"]),
                           "inlier_ratio": float(homo["inlier_ratio"])},
            "panorama": {"width": int(res6["panorama_width"]),
                         "height": int(res6["panorama_height"])},
            "f7_metrics": {k: (int(v) if isinstance(v, float) else v)
                           for k, v in res7["metrics"].items()},
        }
        out = tmp_path / "a1_measurements.json"
        out.write_text(json.dumps(measurements, ensure_ascii=False,
                                  indent=2), encoding="utf-8")
        assert measurements["homography"]["success"] is True

    def test_a2_text_e2e_repeat_success(self, tmp_path):
        p1, p2 = demo_images()
        gw, agent, logger, base, *_ = formal_stack(
            tmp_path, stt=FakeSTT(text=TEXT_TASK, language="zh"))
        results = []
        for i in range(2):
            r = gw.process_text(TEXT_TASK,
                                known_inputs={"image1": p1,
                                              "image2": p2})
            results.append(r)
        assert all(x.task_success for x in results)
        assert results[0].request.task_id != results[1].request.task_id
        for x in results:
            pano = step_by_tool(
                x.orchestrator_result.agent_result,
                "stitch_images")[0]["observation"]["result"] \
                ["panorama_path"]
            assert cv2.imread(pano) is not None


def img2_w(p):
    return cv2.imread(p).shape[1]


def img2_h(p):
    return cv2.imread(p).shape[0]


# ===========================================================================
# B. Real-voice acceptance (separates "model runs" from "model recognises")
# ===========================================================================
class TestRealVoice:
    def test_b1_real_voice_e2e_needs_human_sample(self, tmp_path, whisper):
        """Real Voice E2E (spec §五 C) requires a REAL HUMAN voice WAV.
        None exists in the repo — eSpeak output and FakeSTT are
        explicitly NOT substitutes.  NOT RUN, with the recording spec
        for the user in docs/phase7_6_final_validation.md."""
        sample_env = os.environ.get("ERIXNET_P76_VOICE_WAV")
        samples = glob.glob(os.path.join(PROJ, "data", "voice_samples",
                                         "*.wav"))
        if not sample_env and not samples:
            pytest.skip(
                "NOT RUN: no real human voice sample available. "
                "Recording spec (WAV mono 16 kHz PCM 5–15 s, e.g. "
                "「請幫我拼接這兩張圖片，並評估拼接結果。」) is documented in "
                "docs/phase7_6_final_validation.md; place the file in "
                "data/voice_samples/ or set ERIXNET_P76_VOICE_WAV and "
                "re-run this test.")
        wav = sample_env or samples[0]
        assert os.path.isfile(wav)

        p1, p2 = demo_images()
        tts_dir = tmp_path / "tts"
        tts_dir.mkdir()
        gw, agent, logger, base, *_ = formal_stack(
            tmp_path, stt=whisper,
            tts_factory=make_default_tts_factory(
                backend="espeak", output_dir=str(tts_dir)))
        r = gw.process_voice_file(wav,
                                  known_inputs={"image1": p1,
                                                "image2": p2})
        assert r.stt_success is True
        assert r.transcription.strip()  # usable text
        assert r.task_success is True
        assert r.tts_success is True
        assert os.path.isfile(r.audio_output_path)
        data, _ = sf.read(r.audio_output_path)
        assert len(data) > 0
        assert r.final_state == "COMPLETED"
        ev = events_of(logger, r.request.task_id)
        assert {e["event"] for e in ev} >= {"state_transition",
                                            "tool_execution",
                                            "task_result"}

    def test_b2_whisper_standalone_metrics(self, tmp_path, whisper):
        """Spec §五 B: measure the REAL WhisperSTT on the two existing
        recordings.  Records the model's ACTUAL output verbatim — the
        current recordings contain no transcribable speech (one is fully
        silent), so success=False is the honest, expected result here.
        This validates 'the model runs', not 'the model recognises'."""
        engine = whisper
        metrics = []
        for rel in RECORDINGS:
            path = os.path.join(PROJ, rel)
            assert os.path.isfile(path)  # read-only use
            audio, sr = sf.read(path, dtype="float32", always_2d=False)
            t0 = time.time()
            res = engine.transcribe(audio, sr)
            dt = time.time() - t0
            inner = getattr(engine, "_backend", None)  # set post-load
            m = {
                "file": rel,
                "backend": res.get("backend"),
                "model_size": getattr(engine, "model_size", None)
                                 or getattr(inner, "model_size", None),
                "device": getattr(inner, "device", "cpu"),
                "compute_type": getattr(inner, "compute_type", "int8"),
                "sample_rate": int(sr),
                "audio_duration_s": round(float(len(audio)) / sr, 3),
                "peak_amplitude": round(float(np.max(np.abs(audio))), 6),
                "rms": round(float(np.sqrt(np.mean(np.square(
                    audio, dtype=np.float64)))), 6),
                "transcription_success": bool(res.get("success")),
                "recognized_text": res.get("text"),
                "detected_language": res.get("language"),
                "inference_duration_s": round(dt, 2),
                "error": res.get("error"),
            }
            metrics.append(m)
        out = tmp_path / "b2_whisper_metrics.json"
        out.write_text(json.dumps(metrics, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        # both files: structured result, no crash, no fake success
        for m in metrics:
            assert m["backend"] == "whisper"
            assert m["transcription_success"] is False
            assert m["recognized_text"] == ""
            assert m["error"]
        # the first recording is measurably silent
        assert metrics[0]["peak_amplitude"] == 0.0


# ===========================================================================
# C. Failure scenarios (spec §六)
# ===========================================================================
class TestFailuresInput:
    def test_c1_no_image(self, tmp_path):
        agent = CountingAgent(ok_trace())
        gw, _, logger, _, *_ = formal_stack(
            tmp_path, agent=agent)  # real orchestrator, counting agent
        r = gw.process_text(TEXT_TASK, known_inputs={})
        assert r.task_success is False
        assert r.error.code is ErrorCode.E_NO_IMAGE
        assert agent.runs == 0
        assert r.speech_text  # user-facing message exists
        assert "找不到" in r.speech_text

    def test_c2_single_image(self, tmp_path):
        p1, _ = demo_images()
        agent = CountingAgent(ok_trace())
        gw, _, _, _, *_ = formal_stack(tmp_path, agent=agent)
        r = gw.process_text(TEXT_TASK, known_inputs={"image1": p1})
        assert r.task_success is False
        # ICM: one of the two required inputs missing -> E_IMG_NOT_FOUND
        assert r.error.code is ErrorCode.E_IMG_NOT_FOUND
        assert "image2" in r.error.details.get("missing_or_invalid", [])
        assert agent.runs == 0  # rejected before the agent

    def test_c3_image_path_missing(self, tmp_path):
        gw, _, _, _, *_ = formal_stack(tmp_path)
        r = gw.process_text(
            TEXT_TASK, known_inputs={
                "image1": str(tmp_path / "nope.png"),
                "image2": str(tmp_path / "nope2.png")})
        assert r.task_success is False
        assert r.error.code is ErrorCode.E_IMG_NOT_FOUND

    def test_c4_bad_image_extension(self, tmp_path):
        txt = tmp_path / "photo.txt"
        txt.write_text("not an image")
        gw, _, _, _, *_ = formal_stack(tmp_path)
        r = gw.process_text(
            TEXT_TASK, known_inputs={
                "image1": str(txt), "image2": str(txt)})
        assert r.task_success is False
        assert r.error.code is ErrorCode.E_IMG_FORMAT
        assert ".txt" in r.error.message

    def test_c5_undecodable_image(self, tmp_path):
        bad = tmp_path / "x.png"
        bad.write_bytes(b"this is definitely not a png")
        gw, _, _, _, *_ = formal_stack(tmp_path)
        r = gw.process_text(
            TEXT_TASK, known_inputs={"image1": str(bad),
                                     "image2": str(bad)})
        assert r.task_success is False
        assert r.error.code is ErrorCode.E_IMG_FORMAT
        assert "decode" in r.error.message.lower()

    def test_c6_audio_missing(self, tmp_path):
        agent = CountingAgent(ok_trace())
        gw, _, _, _, *_ = formal_stack(tmp_path, agent=agent)
        r = gw.process_voice_file(str(tmp_path / "ghost.wav"),
                                  known_inputs={})
        assert r.stt_success is False
        assert r.error.code is ErrorCode.E_WAV_LOAD
        assert agent.runs == 0

    def test_c7_unsupported_audio(self, tmp_path):
        bad = tmp_path / "bad.wav"
        bad.write_bytes(b"not a wav at all")
        agent = CountingAgent(ok_trace())
        gw, _, _, _, *_ = formal_stack(tmp_path, agent=agent)
        r = gw.process_voice_file(str(bad), known_inputs={})
        assert r.stt_success is False
        assert r.error.code is ErrorCode.E_WAV_LOAD
        assert agent.runs == 0

    def test_c8_silence_real_whisper(self, tmp_path, whisper):
        """Silent audio through the REAL whisper engine: structured
        failure, agent never called, no crash."""
        wav = write_wav(tmp_path / "silence.wav", dur=2.0, amp=0.0)
        agent = CountingAgent(ok_trace())
        gw, _, _, _, *_ = formal_stack(tmp_path, stt=whisper,
                                       agent=agent)
        r = gw.process_voice_file(wav, known_inputs={})
        assert r.stt_success is False
        assert r.task_success is False
        assert r.error.code in (ErrorCode.E_STT_FAIL,
                                ErrorCode.E_STT_EMPTY)
        assert agent.runs == 0

    def test_c9_stt_empty(self, tmp_path):
        wav = write_wav(tmp_path / "v.wav")
        agent = CountingAgent(ok_trace())
        gw, _, _, _, *_ = formal_stack(tmp_path, stt=EmptySTT(),
                                       agent=agent)
        r = gw.process_voice_file(wav, known_inputs={})
        assert r.stt_success is False
        assert r.error.code is ErrorCode.E_STT_EMPTY
        assert agent.runs == 0

    def test_c10_stt_exception(self, tmp_path):
        wav = write_wav(tmp_path / "v.wav")
        agent = CountingAgent(ok_trace())
        gw, _, _, _, *_ = formal_stack(tmp_path, stt=CrashSTT(),
                                       agent=agent)
        r = gw.process_voice_file(wav, known_inputs={})  # must not raise
        assert r.stt_success is False
        assert r.error.code is ErrorCode.E_STT_FAIL
        assert "RuntimeError" in r.error.message
        assert agent.runs == 0
        assert "已完成" not in r.speech_text


class TestFailuresAgentTools:
    def test_c11_unknown_intent(self, tmp_path):
        p1, p2 = demo_images()
        agent = CountingAgent({"success": False, "task": "今天天氣如何",
                               "planner": "rule", "intent": None,
                               "max_steps": 15, "steps": [],
                               "final_answer": "無法判斷任務類型（未找到拼接/"
                                                "檢查/評估相關指示）。",
                               "artifacts": [],
                               "error": "unrecognized task intent"})
        gw, _, logger, _, *_ = formal_stack(tmp_path, agent=agent)
        r = gw.process_text("今天天氣如何",
                            known_inputs={"image1": p1, "image2": p2})
        assert r.task_success is False
        assert "unrecognized task intent" in \
            r.orchestrator_result.agent_result["error"]
        assert "已完成" not in r.speech_text
        ev = events_of(logger, r.request.task_id)
        assert any(e["event"] == "task_result" for e in ev)

    def test_c12_f3_no_keypoints(self, tmp_path):
        p1 = write_solid_png(tmp_path / "s1.png")
        p2 = write_solid_png(tmp_path / "s2.png")
        gw, agent, logger, _, *_ = formal_stack(tmp_path)  # real agent
        r = gw.process_text(TEXT_TASK,
                            known_inputs={"image1": p1, "image2": p2})
        assert r.task_success is False
        trace = r.orchestrator_result.agent_result
        assert len(trace["steps"]) == 4  # F1, F1, F3, F3 then stop
        assert trace["error"] == "no keypoints detected in image1"
        assert r.speech_text
        assert "已完成" not in r.speech_text  # never formatted as success

    def test_c13_f4_matching_failure(self, tmp_path):
        p1 = write_noise_png(tmp_path / "n1.png", seed=7)
        p2 = write_noise_png(tmp_path / "n2.png", seed=99)
        gw, agent, _, _, *_ = formal_stack(tmp_path)  # real agent
        r = gw.process_text(TEXT_TASK,
                            known_inputs={"image1": p1, "image2": p2})
        assert r.task_success is False
        trace = r.orchestrator_result.agent_result
        assert "insufficient good matches" in trace["error"]
        assert "已完成" not in r.speech_text

    def test_c14_f5_homography_failure(self, tmp_path):
        from src.tools.homography import estimate_homography
        kp1 = [[0.0, 0.0, 8], [10.0, 0.0, 8], [0.0, 10.0, 8],
               [10.0, 10.0, 8]]
        kp2 = [[1.0, 1.0, 8], [11.0, 1.0, 8], [1.0, 11.0, 8],
               [11.0, 11.0, 8]]
        # only 3 pairs -> below the 4-pair RANSAC minimum
        res = estimate_homography(kp1, kp2, [[0, 0, 1.0], [1, 1, 1.0],
                                             [2, 2, 1.0]])
        assert res["success"] is False
        assert res["homography_matrix"] is None  # never faked
        assert res["error"]

    def test_c15_f6_stitch_failure(self, tmp_path):
        from src.tools.stitching import stitch_images
        p1 = write_noise_png(tmp_path / "f1.png", seed=7)
        p2 = write_noise_png(tmp_path / "f2.png", seed=7, shift=12)
        res = stitch_images(p1, p2, [[1.0, 0.0], [0.0, 1.0]])  # 2x2
        assert res["success"] is False
        assert "panorama_path" not in res or not res.get("panorama_path")
        assert res["error"]

    def test_c16_f7_evaluation_failure_no_panorama(self):
        from src.tools.evaluation import evaluate_stitch
        res = evaluate_stitch({"success": True})  # no panorama anywhere
        # F7 contract: success = the evaluation ran; the verdict is
        # quality_pass + metrics (error stays None in this path)
        assert res["success"] is True
        assert res["quality_pass"] is False
        assert res["metrics"]["panorama_valid"] is False
        assert res["metrics"]["panorama_width"] is None

    def test_c17_f7_missing_output_file(self):
        from src.tools.evaluation import evaluate_stitch
        res = evaluate_stitch("/definitely/not/here/pano.png")
        assert res["success"] is True
        assert res["quality_pass"] is False
        assert res["metrics"]["panorama_valid"] is False
        assert res["metrics"]["panorama_pixels"] == 0

    def test_c18_f6_stale_path_formal_chain(self, tmp_path):
        """F6 stale-path protection ACTIVE in the formal chain:
        delete the cached panorama, re-run -> forced re-execution."""
        p1, p2 = demo_images()
        gw, agent, logger, base, validating, cached = formal_stack(
            tmp_path)
        tool_reg = cached._registry
        r1 = gw.process_text(TEXT_TASK,
                             known_inputs={"image1": p1, "image2": p2})
        assert r1.task_success is True
        f6a = step_by_tool(r1.orchestrator_result.agent_result,
                           "stitch_images")[0]
        args = f6a["action"]["arguments"]
        pano1 = f6a["observation"]["result"]["panorama_path"]
        assert os.path.isfile(pano1)
        # registry-level, same args: first call re-anchors the key
        # (absent-file key at store time -> present-file content key),
        # so the SECOND call is the stable HIT
        e1 = validating.execute_tool("stitch_images", args)
        assert e1["success"] is True
        e2 = validating.execute_tool("stitch_images", args)
        assert e2["success"] is True
        assert e2["cache"]["status"] == "hit"
        # make it stale -> must re-execute (MISS) and recreate the file
        os.unlink(pano1)
        e3 = validating.execute_tool("stitch_images", args)
        assert e3["success"] is True
        assert e3["cache"]["status"] == "miss"
        assert "invalidated" in e3["cache"].get("note", "")
        assert os.path.isfile(pano1)
        assert cv2.imread(pano1) is not None


class TestFailuresVoiceOut:
    def _wav(self, tmp_path):
        return write_wav(tmp_path / "v.wav")

    def test_c19_tts_exception_task_preserved(self, tmp_path):
        p1, p2 = demo_images()
        gw, agent, _, _, *_ = formal_stack(
            tmp_path, tts_factory=make_tts("raise"))
        r = gw.process_voice_file(self._wav(tmp_path),
                                  known_inputs={"image1": p1,
                                                "image2": p2})
        assert r.task_success is True      # image task outcome unchanged
        assert r.tts_success is False
        assert r.error.code is ErrorCode.E_TTS_FAIL
        assert r.final_state == "COMPLETED"
        assert r.audio_output_path is None
        assert "拼接完成" in r.speech_text

    def test_c20_tts_garbage_output_recorded(self, tmp_path):
        """A TTS engine that lies (success=True + undecodable bytes):
        the gateway records what the engine reported and does not crash.
        (Gateway does NOT re-decode TTS output — Phase 6 contract is
        trusted; documented as a limitation in the report.)"""
        p1, p2 = demo_images()
        base_tts = tmp_path / "tts"
        base_tts.mkdir()
        tts = GarbageTTS(b"NOT A WAV")
        gw, _, _, _, *_ = formal_stack(
            tmp_path, tts_factory=lambda lang: tts)
        r = gw.process_voice_file(self._wav(tmp_path),
                                  known_inputs={"image1": p1,
                                                "image2": p2})
        assert r.task_success is True
        assert r.tts_success is True  # engine claimed success
        assert os.path.isfile(r.audio_output_path)
        with open(r.audio_output_path, "rb") as f:
            assert f.read() == b"NOT A WAV"
        with pytest.raises(Exception):
            sf.read(r.audio_output_path)  # undecodable as audio
        assert tts.calls == 1

    def test_c21_tts_empty_output(self, tmp_path):
        p1, p2 = demo_images()
        tts = GarbageTTS(b"")
        gw, _, _, _, *_ = formal_stack(
            tmp_path, tts_factory=lambda lang: tts)
        r = gw.process_voice_file(self._wav(tmp_path),
                                  known_inputs={"image1": p1,
                                                "image2": p2})
        assert r.task_success is True
        assert r.tts_success is True
        assert os.path.isfile(r.audio_output_path)
        assert os.path.getsize(r.audio_output_path) == 0

    def test_c22_tts_structured_failure_completes(self, tmp_path):
        p1, p2 = demo_images()
        gw, _, _, _, *_ = formal_stack(
            tmp_path, tts_factory=make_tts("return_fail"))
        r = gw.process_voice_file(self._wav(tmp_path),
                                  known_inputs={"image1": p1,
                                                "image2": p2})
        assert r.task_success is True
        assert r.tts_success is False
        assert r.error.code is ErrorCode.E_TTS_FAIL
        assert r.final_state == "COMPLETED"

    def test_c23_stt_language_none_fallback(self, tmp_path):
        wav = self._wav(tmp_path)
        p1, p2 = demo_images()
        seen_langs = []
        base_factory = make_default_tts_factory(
            backend="fake", output_dir=str(tmp_path / "tts"))

        def spy_factory(language):
            seen_langs.append(language)
            return base_factory(language)

        gw, _, _, base, *_ = formal_stack(
            tmp_path, stt=NoLangSTT(), tts_factory=spy_factory)
        r = gw.process_voice_file(wav,
                                  known_inputs={"image1": p1,
                                                "image2": p2})
        assert r.stt_success is True
        assert r.language is None  # what STT actually reported
        assert r.request.language is None
        # fallback applied: the TTS engine received the default language
        assert seen_langs and seen_langs[-1] == "zh"
        assert r.tts_success is True
        assert os.path.isfile(r.audio_output_path)


# ===========================================================================
# D. Stability & isolation (spec §七)
# ===========================================================================
class TestStability:
    def _run_stitch(self, gw, p1, p2):
        return gw.process_text(TEXT_TASK,
                               known_inputs={"image1": p1, "image2": p2})

    def test_d1_same_images_three_runs(self, tmp_path):
        p1, p2 = demo_images()
        gw, _, logger, _, *_ = formal_stack(tmp_path)
        rs = [self._run_stitch(gw, p1, p2) for _ in range(3)]
        for i, r in enumerate(rs):
            assert r.task_success is True, "run %d failed" % (i + 1)
            assert len(r.orchestrator_result.agent_result["steps"]) > 0
        # three independent JSONL logs
        ids = [r.request.task_id for r in rs]
        assert len(set(ids)) == 3
        for tid in ids:
            assert logger.file_for(tid).is_file()

    def test_d2_task_id_isolation(self, tmp_path):
        p1, p2 = demo_images()
        gw, _, logger, _, *_ = formal_stack(tmp_path)
        r1 = self._run_stitch(gw, p1, p2)
        r2 = self._run_stitch(gw, p1, p2)
        assert r1.request.task_id != r2.request.task_id
        assert logger.file_for(r1.request.task_id) != \
            logger.file_for(r2.request.task_id)
        for r in (r1, r2):
            ev = events_of(logger, r.request.task_id)
            assert all(e["task_id"] == r.request.task_id for e in ev)

    def test_d3_two_tasks_sequential(self, tmp_path):
        a1 = write_noise_png(tmp_path / "a1.png", seed=7)
        a2 = write_noise_png(tmp_path / "a2.png", seed=7, shift=12)
        b1 = write_noise_png(tmp_path / "b1.png", seed=11)
        b2 = write_noise_png(tmp_path / "b2.png", seed=11, shift=20)
        gw, _, _, _, *_ = formal_stack(tmp_path)
        r1 = self._run_stitch(gw, a1, a2)
        r2 = self._run_stitch(gw, b1, b2)
        assert r1.task_success is True
        assert r2.task_success is True
        # both tasks ran the real pipeline
        for r in (r1, r2):
            tools = step_tools(r.orchestrator_result.agent_result)
            assert "stitch_images" in tools and "evaluate_stitch" in tools

    def test_d4_failure_then_success(self, tmp_path):
        bad1 = write_noise_png(tmp_path / "x1.png", seed=7)
        bad2 = write_noise_png(tmp_path / "x2.png", seed=99)  # no overlap
        p1, p2 = demo_images()
        gw, agent, _, _, *_ = formal_stack(tmp_path)
        r1 = self._run_stitch(gw, bad1, bad2)
        assert r1.task_success is False
        r2 = self._run_stitch(gw, p1, p2)
        assert r2.task_success is True
        assert r2.final_state == "COMPLETED"

    def test_d5_tts_failure_then_success(self, tmp_path):
        p1, p2 = demo_images()
        wav = write_wav(tmp_path / "v.wav")
        gw1, _, _, base1, *_ = formal_stack(
            tmp_path / "g1", tts_factory=make_tts("raise"))
        r1 = gw1.process_voice_file(wav,
                                    known_inputs={"image1": p1,
                                                  "image2": p2})
        assert r1.task_success is True
        assert r1.tts_success is False
        gw2, _, _, base2, *_ = formal_stack(tmp_path / "g2")
        r2 = gw2.process_voice_file(wav,
                                    known_inputs={"image1": p1,
                                                  "image2": p2})
        assert r2.task_success is True
        assert r2.tts_success is True

    def test_d6_cache_hit(self, tmp_path):
        """Cache HIT at the formal-chain registry level (identical
        arguments).  Agent-level F6 uses a per-run save_path (unique
        run_id), so cross-run agent E2E runs are MISS by design of the
        frozen cache keying — the HIT path is proven here."""
        p1, p2 = demo_images()
        gw, agent, _, base, validating, cached = formal_stack(tmp_path)
        r1 = self._run_stitch(gw, p1, p2)
        assert r1.task_success is True
        args = step_by_tool(r1.orchestrator_result.agent_result,
                            "stitch_images")[0]["action"]["arguments"]
        # key re-anchoring: first registry call after the agent run
        # re-keys the entry (string path key -> content key); the second
        # call is the stable HIT
        e1 = validating.execute_tool("stitch_images", args)
        assert e1["success"] is True
        e2 = validating.execute_tool("stitch_images", args)
        assert e2["cache"]["status"] == "hit"
        # same panorama both times, decodable
        assert e1["result"]["panorama_path"] == \
            e2["result"]["panorama_path"]
        assert cv2.imread(e1["result"]["panorama_path"]) is not None

    def test_d7_stale_repair_flow(self, tmp_path):
        p1, p2 = demo_images()
        gw, agent, _, base, validating, cached = formal_stack(tmp_path)
        r1 = self._run_stitch(gw, p1, p2)
        args = step_by_tool(r1.orchestrator_result.agent_result,
                            "stitch_images")[0]["action"]["arguments"]
        pano = args["save_path"]  # absolute path in the agent work dir
        # force stale at registry level
        os.unlink(pano)
        e = validating.execute_tool("stitch_images", args)
        assert e["cache"]["status"] == "miss"
        assert e["success"] is True
        assert os.path.isfile(pano)
        # and a fresh full run afterwards still succeeds
        r2 = self._run_stitch(gw, p1, p2)
        assert r2.task_success is True

    def test_d8_independent_jsonl_per_task(self, tmp_path):
        p1, p2 = demo_images()
        gw, _, logger, base, *_ = formal_stack(tmp_path)
        rs = [self._run_stitch(gw, p1, p2) for _ in range(3)]
        ids = [r.request.task_id for r in rs]
        assert len(set(ids)) == 3
        for tid in ids:
            f = logger.file_for(tid)
            assert f.is_file()
            lines = f.read_text().splitlines()
            assert lines
            assert all(json.loads(l)["task_id"] == tid for l in lines)
        # exactly 3 task files in the log dir
        assert len(list((base / "logs").glob("task_*.jsonl"))) == 3

    def test_d9_no_duplicate_agent_runs(self, tmp_path):
        p1, p2 = demo_images()
        agent = CountingAgent(ok_trace())
        gw, _, _, _, *_ = formal_stack(tmp_path, agent=agent)
        for i in range(3):
            r = self._run_stitch(gw, p1, p2)
            assert r.task_success is True
            assert agent.runs == i + 1  # exactly one run per task

    def test_d10_no_output_overwrite(self, tmp_path):
        p1, p2 = demo_images()
        gw, agent, _, base, *_ = formal_stack(tmp_path)
        panos = []
        for _ in range(3):
            r = self._run_stitch(gw, p1, p2)
            p = step_by_tool(r.orchestrator_result.agent_result,
                             "stitch_images")[0] \
                ["observation"]["result"]["panorama_path"]
            panos.append(p)
        assert len(set(panos)) == 3  # unique per run (run_id)
        for p in panos:
            assert os.path.isfile(p)
            assert cv2.imread(p) is not None
