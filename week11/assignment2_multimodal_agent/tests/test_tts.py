"""Phase 6 — TTS tests.

* FakeTTS: deterministic sine WAV, CI-safe.
* Real espeak-ng: only when the system binary exists (it does in this env —
  Stage-0 verified); skipped elsewhere. A real synthesis here means the
  system espeak-ng binary actually ran and the WAV was verified by reading
  it back — not a mock.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.audio.tts import FakeTTS, TTSEngine  # noqa: E402
from src.audio.tts.espeak_tts import EspeakTTS  # noqa: E402

HAS_EESPEAK = (subprocess.run(["which", "espeak-ng"], capture_output=True)
               .returncode == 0)


def tone(freq=440.0, seconds=1.0, sr=16000, amp=0.3):
    t = np.arange(int(sr * seconds)) / float(sr)
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


class TestTTSInit(unittest.TestCase):
    def test_espeak_zh(self):
        tts = TTSEngine(backend="espeak", language="zh")
        self.assertEqual(tts.backend.voice, "cmn")
        self.assertIsInstance(tts.backend, EspeakTTS)

    def test_espeak_en(self):
        tts = TTSEngine(backend="espeak", language="en")
        self.assertEqual(tts.backend.voice, "en")

    def test_unsupported_language_rejected(self):
        """No faking: an unsupported language is a clear error, not a
        fallback to English pretending to be that language."""
        with self.assertRaises(ValueError):
            TTSEngine(backend="espeak", language="ja")

    def test_fake_engine_init(self):
        tts = TTSEngine(backend="fake")
        self.assertIsInstance(tts.backend, FakeTTS)

    def test_unknown_backend_rejected(self):
        with self.assertRaises(ValueError):
            TTSEngine(backend="nonexistent")

    def test_bad_speed_rejected(self):
        with self.assertRaises(ValueError):
            EspeakTTS(language="zh", speed=0)


class TestFakeTTS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="erixnet_tts_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        self.tts = TTSEngine(backend="fake",
                             output_dir=self.dir)

    def test_success(self):
        r = self.tts.synthesize("照片拼接已經完成。")
        self.assertTrue(r["success"])
        self.assertEqual(r["backend"], "fake")
        self.assertTrue(os.path.isfile(r["audio_path"]))
        self.assertGreater(r["duration"], 0)
        self.assertIsNone(r["error"])

    def test_output_wav_re_readable(self):
        r = self.tts.synthesize("test")
        data, sr = sf.read(r["audio_path"], dtype="float32")
        self.assertEqual(int(sr), 22050)
        self.assertGreater(len(data), 0)
        self.assertTrue(np.all(np.isfinite(data)))

    def test_output_sample_rate(self):
        r = self.tts.synthesize("test")
        self.assertEqual(r["sample_rate"], 22050)
        self.assertEqual(sf.info(r["audio_path"]).samplerate, 22050)

    def test_empty_text(self):
        for bad in ("", "   ", None, 42):
            r = self.tts.synthesize(bad)
            self.assertFalse(r["success"], repr(bad))
            self.assertIsNone(r["audio_path"])

    def test_explicit_path(self):
        p = os.path.join(self.dir, "my_out.wav")
        r = self.tts.synthesize("test", output_path=p)
        self.assertTrue(r["success"])
        self.assertEqual(os.path.realpath(r["audio_path"]),
                         os.path.realpath(p))

    def test_never_overwrites(self):
        p = os.path.join(self.dir, "keep.wav")
        r1 = self.tts.synthesize("one", output_path=p)
        self.assertTrue(r1["success"])
        original = open(p, "rb").read()
        r2 = self.tts.synthesize("two", output_path=p)
        self.assertFalse(r2["success"])
        self.assertIn("overwrite", r2["error"])
        self.assertEqual(open(p, "rb").read(), original)

    def test_auto_paths_unique(self):
        r1 = self.tts.synthesize("a")
        r2 = self.tts.synthesize("b")
        self.assertNotEqual(r1["audio_path"], r2["audio_path"])
        self.assertTrue(os.path.isfile(r1["audio_path"]))
        self.assertTrue(os.path.isfile(r2["audio_path"]))

    def test_output_dir_auto_created(self):
        deep = os.path.join(self.dir, "new", "dir")
        tts = TTSEngine(backend="fake", output_dir=deep)
        r = tts.synthesize("x")
        self.assertTrue(r["success"])
        self.assertTrue(os.path.isdir(deep))


class TestEspeakTTS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="erixnet_espeak_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_binary_detection(self):
        self.assertEqual(EspeakTTS(language="zh").is_available(),
                         HAS_EESPEAK)

    @unittest.skipUnless(HAS_EESPEAK, "espeak-ng not installed")
    def test_real_zh_synthesis(self):
        """REAL espeak-ng run (system binary, offline). The WAV is verified
        by reading it back — exit code alone is not proof."""
        tts = EspeakTTS(language="zh", output_dir=self.dir)
        p = os.path.join(self.dir, "zh_test.wav")
        r = tts.synthesize("照片拼接已經完成。", output_path=p)
        self.assertTrue(r["success"], r["error"])
        self.assertEqual(r["backend"], "espeak")
        self.assertEqual(r["voice"], "cmn")
        self.assertTrue(os.path.isfile(r["audio_path"]))
        data, sr = sf.read(r["audio_path"], dtype="float32")
        self.assertGreater(len(data), 0)
        self.assertGreater(r["duration"], 0.3)
        rms = float(np.sqrt(np.mean(np.square(data, dtype=np.float64))))
        self.assertGreater(rms, 0.001)  # non-silent
        self.assertEqual(int(sr), r["sample_rate"])

    @unittest.skipUnless(HAS_EESPEAK, "espeak-ng not installed")
    def test_real_en_synthesis(self):
        tts = EspeakTTS(language="en", output_dir=self.dir)
        r = tts.synthesize("Photo stitching is complete.")
        self.assertTrue(r["success"], r["error"])
        self.assertEqual(r["voice"], "en")
        self.assertGreater(r["duration"], 0.3)

    def test_missing_binary_clear_error(self):
        """Simulate a machine without espeak-ng: clear error, no crash,
        no fake success."""
        original = EspeakTTS.__dict__["_binary"]  # the staticmethod object
        EspeakTTS._binary = staticmethod(lambda: None)
        try:
            tts = EspeakTTS(language="zh", output_dir=self.dir)
            self.assertFalse(tts.is_available())
            r = tts.synthesize("test")
            self.assertFalse(r["success"])
            self.assertIsNone(r["audio_path"])
            self.assertIn("not installed", r["error"])
            self.assertIn("authorization", r["error"])
        finally:
            EspeakTTS._binary = original  # restore the staticmethod object

    @unittest.skipUnless(HAS_EESPEAK, "espeak-ng not installed")
    def test_empty_text(self):
        tts = EspeakTTS(language="zh", output_dir=self.dir)
        for bad in ("", "   "):
            r = tts.synthesize(bad)
            self.assertFalse(r["success"], repr(bad))
            self.assertIsNone(r["audio_path"])

    @unittest.skipUnless(HAS_EESPEAK, "espeak-ng not installed")
    def test_too_long_text(self):
        tts = EspeakTTS(language="zh", output_dir=self.dir)
        r = tts.synthesize("長" * (EspeakTTS.MAX_TEXT_CHARS + 10))
        self.assertFalse(r["success"])
        self.assertIn("too long", r["error"])

    @unittest.skipUnless(HAS_EESPEAK, "espeak-ng not installed")
    def test_never_overwrites(self):
        tts = EspeakTTS(language="zh", output_dir=self.dir)
        p = os.path.join(self.dir, "keep.wav")
        r1 = tts.synthesize("一", output_path=p)
        self.assertTrue(r1["success"])
        original = open(p, "rb").read()
        r2 = tts.synthesize("二", output_path=p)
        self.assertFalse(r2["success"])
        self.assertIn("overwrite", r2["error"])
        self.assertEqual(open(p, "rb").read(), original)


if __name__ == "__main__":
    unittest.main()
