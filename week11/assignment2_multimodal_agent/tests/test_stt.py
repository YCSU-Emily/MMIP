"""Phase 6 — STT tests.

Real-model policy:
* Unit tests use FakeSTT / model-missing paths — NO model load, NO network,
  NO download, runnable in CI.
* "Whisper is truly usable" is verified separately with a real run
  (see report), never faked here.
"""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.audio.stt import FakeSTT, STTEngine  # noqa: E402
from src.audio.stt.whisper_stt import WhisperSTT  # noqa: E402


def tone(freq=440.0, seconds=1.0, sr=16000, amp=0.3):
    t = np.arange(int(sr * seconds)) / float(sr)
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


class TestSTTInit(unittest.TestCase):
    def test_whisper_engine_init_no_model_load(self):
        stt = STTEngine(backend="whisper", language="zh")
        self.assertIsNone(stt.backend._model)
        self.assertEqual(stt.backend.device, "cpu")

    def test_fake_engine_init(self):
        stt = STTEngine(backend="fake")
        self.assertIsInstance(stt.backend, FakeSTT)

    def test_unknown_backend_rejected(self):
        with self.assertRaises(ValueError):
            STTEngine(backend="nonexistent")

    def test_whisper_refuses_gpu(self):
        with self.assertRaises(ValueError):
            WhisperSTT(device="cuda")

    def test_whisper_available_check_does_not_load(self):
        w = WhisperSTT(model_size="small")
        avail = w.is_available()
        self.assertIsInstance(avail, bool)
        self.assertIsNone(w._model)  # is_available must not load


class TestFakeSTT(unittest.TestCase):
    def test_success(self):
        stt = STTEngine(backend="fake", language="zh")
        r = stt.transcribe(tone(), 16000)
        self.assertTrue(r["success"])
        self.assertEqual(r["backend"], "fake")
        self.assertEqual(r["language"], "zh")
        self.assertAlmostEqual(r["duration"], 1.0, places=2)
        self.assertIsNone(r["error"])

    def test_text_verbatim_preserved(self):
        """Chinese/English text must come back byte-identical."""
        for text in ("請幫我拼接這兩張照片",
                     "please stitch these two photos together",
                     "把 a.png 和 b.png 拼接起來"):
            stt = STTEngine(backend="fake")
            stt.backend.fake_text = text
            r = stt.transcribe(tone(), 16000)
            self.assertEqual(r["text"], text, repr(text))

    def test_language_code_respected(self):
        stt = STTEngine(backend="fake", language="en")
        r = stt.transcribe(tone(), 16000)
        self.assertEqual(r["language"], "en")
        r2 = stt.transcribe(tone(), 16000, language="zh")
        self.assertEqual(r2["language"], "zh")

    def test_calls_counted(self):
        stt = STTEngine(backend="fake")
        stt.transcribe(tone(), 16000)
        stt.transcribe(tone(), 16000)
        self.assertEqual(stt.backend.calls, 2)


class TestSTTValidation(unittest.TestCase):
    def setUp(self):
        self.stt = STTEngine(backend="fake")

    def test_empty_audio_rejected(self):
        r = self.stt.transcribe(np.array([], np.float32), 16000)
        self.assertFalse(r["success"])
        self.assertEqual(r["text"], "")

    def test_bad_sample_rate_rejected(self):
        for bad in (0, -16000, "16000", None):
            r = self.stt.transcribe(tone(), bad)
            self.assertFalse(r["success"], repr(bad))
            self.assertIn("error", r)
            self.assertTrue(r["error"])

    def test_nan_rejected(self):
        bad = tone()
        bad[0] = np.nan
        r = self.stt.transcribe(bad, 16000)
        self.assertFalse(r["success"])

    def test_non_string_input_rejected(self):
        r = self.stt.transcribe(12345, 16000)  # int is not audio
        self.assertFalse(r["success"])

    def test_empty_success_is_not_success(self):
        """A backend that 'succeeds' with empty text must be demoted to
        failure by the engine — never reported as a real recognition."""
        stt = STTEngine(backend="fake")
        stt.backend.fake_text = "   "
        r = stt.transcribe(tone(), 16000)
        self.assertFalse(r["success"])
        self.assertIn("no text", r["error"])


class TestWhisperNoFakeSuccess(unittest.TestCase):
    """With a model that is NOT in the local cache, WhisperSTT must give a
    clear error — it must NEVER fake success, and it must not download."""

    def test_missing_model_clear_error(self):
        w = WhisperSTT(model_size="not-cached-in-this-env-9999")
        self.assertFalse(w.is_available())
        r = w.transcribe(tone(), 16000)
        self.assertFalse(r["success"])
        self.assertEqual(r["text"], "")
        self.assertIn("not in the local HF cache", r["error"])
        self.assertIn("authorization", r["error"])

    def test_missing_model_error_sticky(self):
        w = WhisperSTT(model_size="not-cached-in-this-env-9999")
        r1 = w.transcribe(tone(), 16000)
        r2 = w.transcribe(tone(), 16000)
        self.assertFalse(r1["success"])
        self.assertFalse(r2["success"])
        self.assertEqual(r1["error"], r2["error"])

    def test_import_never_loaded_model(self):
        """Fresh module import must leave the backend without a model."""
        w = WhisperSTT(model_size="small")
        self.assertIsNone(w._model)


if __name__ == "__main__":
    unittest.main()
