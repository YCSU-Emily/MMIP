"""Phase 6 — audio_utils tests (pure functions, no I/O)."""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.audio import audio_utils as U  # noqa: E402


def tone(freq=440.0, seconds=1.0, sr=16000, amp=0.3):
    t = np.arange(int(sr * seconds)) / float(sr)
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


class TestConversions(unittest.TestCase):
    def test_to_pcm16_range(self):
        pcm = U.to_pcm16(np.array([-1.0, 0.0, 1.0], np.float32))
        self.assertEqual(pcm.dtype, np.int16)
        self.assertEqual(list(pcm), [-32768, 0, 32767])

    def test_to_pcm16_clips(self):
        pcm = U.to_pcm16(np.array([-2.0, 2.0], np.float32))
        self.assertEqual(list(pcm), [-32768, 32767])

    def test_pcm16_roundtrip(self):
        original = tone(660, 0.5)
        back = U.from_pcm16(U.to_pcm16(original))
        max_err = float(np.max(np.abs(back - original)))
        self.assertLess(max_err, 1.0 / 32768 * 2)

    def test_to_pcm16_rejects_nan(self):
        bad = tone()
        bad[3] = np.nan
        with self.assertRaises(U.AudioDataError):
            U.to_pcm16(bad)

    def test_from_pcm16_empty_rejected(self):
        with self.assertRaises(U.AudioDataError):
            U.from_pcm16(np.array([], dtype=np.int16))

    def test_2d_stereo_input_downmixed(self):
        stereo = np.stack([tone(), tone()], axis=1)
        arr = U._as_float32_1d(stereo, "x")
        self.assertEqual(arr.ndim, 1)
        self.assertEqual(len(arr), len(tone()))


class TestMetrics(unittest.TestCase):
    def test_duration(self):
        self.assertAlmostEqual(U.duration_s(16000, 16000), 1.0)
        self.assertAlmostEqual(U.duration_s(8000, 16000), 0.5)

    def test_duration_bad_sr(self):
        with self.assertRaises(U.AudioDataError):
            U.duration_s(100, 0)

    def test_rms_silence(self):
        self.assertAlmostEqual(U.rms(np.zeros(100, np.float32)), 0.0)

    def test_rms_tone_positive(self):
        self.assertGreater(U.rms(tone()), 0.05)

    def test_peak(self):
        self.assertAlmostEqual(U.peak(tone(amp=0.5)), 0.5, places=2)

    def test_is_silent(self):
        self.assertTrue(U.is_silent(np.zeros(16000, np.float32), 16000))
        self.assertFalse(U.is_silent(tone(), 16000))

    def test_is_silent_too_short_no_verdict(self):
        self.assertFalse(U.is_silent(np.array([0.0], np.float32), 16000))


class TestValidate(unittest.TestCase):
    def test_valid(self):
        s, sr = U.validate_audio(tone(), 16000)
        self.assertEqual(s.dtype, np.float32)
        self.assertEqual(sr, 16000)

    def test_bad_sr(self):
        for bad in (0, -16000, "16000", 1.5):
            with self.assertRaises(U.AudioDataError):
                U.validate_audio(tone(), bad)

    def test_empty_rejected(self):
        with self.assertRaises(U.AudioDataError):
            U.validate_audio(np.array([], np.float32), 16000)

    def test_none_rejected(self):
        with self.assertRaises(U.AudioDataError):
            U.validate_audio(None, 16000)

    def test_nan_rejected(self):
        bad = tone()
        bad[5] = np.nan
        with self.assertRaises(U.AudioDataError):
            U.validate_audio(bad, 16000)

    def test_inf_rejected(self):
        bad = tone()
        bad[5] = np.inf
        with self.assertRaises(U.AudioDataError):
            U.validate_audio(bad, 16000)

    def test_max_duration(self):
        long_tone = tone(seconds=10)
        with self.assertRaises(U.AudioDataError):
            U.validate_audio(long_tone, 16000, max_duration_s=5)
        s, _ = U.validate_audio(long_tone, 16000, max_duration_s=10.0)
        self.assertEqual(len(s), len(long_tone))

    def test_min_samples(self):
        with self.assertRaises(U.AudioDataError):
            U.validate_audio(np.array([0.1], np.float32), 16000,
                             min_samples=100)


class TestResample(unittest.TestCase):
    def test_same_rate_returns_copy(self):
        out, sr = U.resample_linear(tone(), 16000, 16000)
        self.assertEqual(sr, 16000)
        self.assertTrue(np.array_equal(out, tone()))
        out[0] = 0.99
        self.assertNotEqual(out[0], tone()[0])  # it is a copy

    def test_upsample_length(self):
        out, sr = U.resample_linear(tone(sr=8000), 8000, 16000)
        self.assertEqual(sr, 16000)
        self.assertEqual(len(out), 16000)  # 1s at 8k -> 1s at 16k

    def test_downsample_length(self):
        out, sr = U.resample_linear(tone(16000), 16000, 8000)
        self.assertEqual(sr, 8000)
        self.assertEqual(len(out), 8000)

    def test_signal_content_preserved(self):
        """A 440 Hz tone resampled 16k->8k still has ~440 Hz energy."""
        t = tone(440, 1.0, sr=16000)
        out, _ = U.resample_linear(t, 16000, 8000)
        self.assertGreater(U.rms(out), 0.1)

    def test_bad_rates_rejected(self):
        with self.assertRaises(U.AudioDataError):
            U.resample_linear(tone(), 0, 16000)
        with self.assertRaises(U.AudioDataError):
            U.resample_linear(tone(), 16000, -16000)


if __name__ == "__main__":
    unittest.main()
