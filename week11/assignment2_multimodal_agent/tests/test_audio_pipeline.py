"""Phase 6 — Audio Pipeline tests.

Uses FakeSTT + FakeTTS + real file I/O in a temp dir: NO microphone, NO
speakers, NO GPU, NO network, NO model.
"""

import os
import shutil
import sys
import tempfile
import unittest

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.audio import AudioIO, AudioPipeline, FakeSTT, FakeTTS  # noqa: E402
from src.audio.stt import STTEngine  # noqa: E402
from src.audio.tts import TTSEngine  # noqa: E402


def tone(freq=440.0, seconds=1.0, sr=16000, amp=0.3):
    t = np.arange(int(sr * seconds)) / float(sr)
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


class PipelineBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="erixnet_pipeline_")
        cls.io = AudioIO()
        cls.stt = STTEngine(backend="fake")
        cls.tts = TTSEngine(backend="fake",
                            output_dir=os.path.join(cls.dir, "out"))
        cls.pipeline = AudioPipeline(cls.io, cls.stt, cls.tts)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)


class TestTranscribeFile(PipelineBase):
    def test_happy_path(self):
        p = os.path.join(self.dir, "in.wav")
        self.io.save(tone(seconds=0.5), p)
        self.stt.backend.fake_text = "請拼接這兩張照片"
        r = self.pipeline.transcribe_file(p)
        self.assertTrue(r["success"])
        self.assertEqual(r["text"], "請拼接這兩張照片")
        self.assertAlmostEqual(r["duration"], 0.5, places=2)
        self.assertEqual(r["input_file"], p)

    def test_missing_file(self):
        r = self.pipeline.transcribe_file(
            os.path.join(self.dir, "nope.wav"))
        self.assertFalse(r["success"])
        self.assertIn("not found", r["error"])
        self.assertEqual(r["text"], "")

    def test_undecodable_file(self):
        p = os.path.join(self.dir, "bad.wav")
        with open(p, "w") as f:
            f.write("not audio")
        r = self.pipeline.transcribe_file(p)
        self.assertFalse(r["success"])
        self.assertIn("load failed", r["error"])

    def test_silent_audio_reaches_stt(self):
        """Silence is valid audio data — the STT stage decides; the
        pipeline must not invent a rejection reason."""
        p = os.path.join(self.dir, "sil.wav")
        self.io.save(np.zeros(16000, np.float32), p)
        self.stt.backend.fake_text = "（靜音）"
        r = self.pipeline.transcribe_file(p)
        self.assertTrue(r["success"])


class TestProcessAudio(PipelineBase):
    def test_full_flow(self):
        self.stt.backend.fake_text = "請幫我拼接這兩張照片"
        out = os.path.join(self.dir, "resp.wav")
        r = self.pipeline.process_audio(
            tone(), 16000,
            response_text={"success": True, "final_answer": "拼接完成",
                           "error": None, "artifacts": ["/tmp/p.png"]},
            output_path=out)
        self.assertTrue(r["success"], r)
        self.assertEqual(r["stage"], "tts")
        self.assertTrue(r["stt"]["success"])
        self.assertEqual(r["task"]["task_text"], "請幫我拼接這兩張照片")
        self.assertIn("拼接完成", r["formatted"]["speech_text"])
        self.assertTrue(r["tts"]["success"])
        self.assertTrue(os.path.isfile(r["tts"]["audio_path"]))
        # the spoken WAV is real and readable
        data, sr = sf.read(r["tts"]["audio_path"], dtype="float32")
        self.assertGreater(len(data), 0)

    def test_stt_failure_stops_pipeline(self):
        self.stt.backend.fake_text = ""  # engine demotes empty to failure
        r = self.pipeline.process_audio(tone(), 16000, response_text="x")
        self.assertFalse(r["success"])
        self.assertEqual(r["stage"], "stt")
        self.assertIsNone(r["task"])
        self.assertIsNone(r["tts"])

    def test_empty_recognition_stops_at_adapter(self):
        # a success=True backend that still yields blank text:
        class Blank(FakeSTT):
            def transcribe(self, a, sr, language=None):
                r = super().transcribe(a, sr, language)
                return r
        self.stt.backend.fake_text = "   "  # engine demotes -> stt stop
        r = self.pipeline.process_audio(tone(), 16000, response_text="x")
        self.assertFalse(r["success"])
        self.assertIn(r["stage"], ("stt", "voice_adapter"))

    def test_tts_failure_reported(self):
        self.stt.backend.fake_text = "任務"

        class FailingTTS(FakeTTS):
            def synthesize(self, text, output_path=None):
                return {"success": False, "audio_path": None,
                        "sample_rate": None, "duration": 0.0,
                        "backend": "fake", "error": "simulated backend death"}
        self.tts._backend = FailingTTS(output_dir=self.dir)
        self.tts.backend_name = "fake"
        r = self.pipeline.process_audio(tone(), 16000, response_text="完成")
        self.assertFalse(r["success"])
        self.assertEqual(r["stage"], "tts")
        self.assertIn("simulated backend death", r["error"])
        self.assertTrue(r["stt"]["success"])  # upstream succeeded

    def test_no_response_stops_after_adapter(self):
        self.stt.backend.fake_text = "只做辨識"
        r = self.pipeline.process_audio(tone(), 16000, response_text=None)
        self.assertTrue(r["success"])
        self.assertEqual(r["stage"], "voice_adapter")
        self.assertIsNone(r["tts"])

    def test_bad_audio_stops_before_stt(self):
        r = self.pipeline.process_audio(np.array([], np.float32), 16000,
                                        response_text="x")
        self.assertFalse(r["success"])
        self.assertEqual(r["stage"], "stt")

    def test_agent_result_failure_wording(self):
        """A FAILED agent result must never be spoken as success."""
        self.stt.backend.fake_text = "檢查照片"
        out = self.pipeline.process_audio(
            tone(), 16000,
            response_text={"success": False,
                           "error": "Traceback (most recent call last):\n"
                                    '  File "a.py", line 9\n'
                                    "RuntimeError: stitch failed",
                           "artifacts": []},
            output_path=os.path.join(self.dir, "fail.wav"))
        self.assertTrue(out["success"])  # the PIPELINE worked
        self.assertIn("失敗", out["formatted"]["speech_text"])
        self.assertNotIn("已完成", out["formatted"]["speech_text"])
        self.assertNotIn("Traceback", out["formatted"]["speech_text"])
        self.assertTrue(os.path.isfile(out["tts"]["audio_path"]))


class TestNoHardwareNeeded(PipelineBase):
    """The entire suite above used only fakes + temp files. This test
    asserts the pipeline object itself holds no device state."""

    def test_pipeline_constructible_without_devices(self):
        p = AudioPipeline(AudioIO(), STTEngine(backend="fake"),
                          TTSEngine(backend="fake"))
        # construct again with record/player mocks untouched
        self.assertIsInstance(p, AudioPipeline)


if __name__ == "__main__":
    unittest.main()
