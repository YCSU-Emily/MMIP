"""Phase 6 — AudioIO tests.

All tests run WITHOUT real microphone/speakers: recording and playback use
injected mock backends. File I/O uses real WAV files in a temp dir.
"""

import os
import shutil
import sys
import tempfile
import unittest

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.audio.audio_io import AudioIO, AudioIOError  # noqa: E402
from src.audio import audio_utils  # noqa: E402


def tone(freq=440.0, seconds=1.0, sr=16000, amp=0.3):
    t = np.arange(int(sr * seconds)) / float(sr)
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


class TestAudioIOInit(unittest.TestCase):
    def test_init_defaults(self):
        io = AudioIO()
        self.assertEqual(io.sample_rate, 16000)
        self.assertEqual(io.channels, 1)
        self.assertEqual(io.dtype, "float32")

    def test_init_bad_sample_rate(self):
        for bad in (0, -16000, "16000", 16000.5):
            with self.assertRaises(ValueError):
                AudioIO(sample_rate=bad)

    def test_init_channels_must_be_mono(self):
        with self.assertRaises(ValueError):
            AudioIO(channels=2)

    def test_init_dtype_must_be_float32(self):
        with self.assertRaises(ValueError):
            AudioIO(dtype="float64")


class TestAudioIOFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="erixnet_audio_io_")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        self.io = AudioIO()

    def test_save_wav(self):
        p = os.path.join(self.dir, "t.wav")
        out = self.io.save(tone(), p)
        self.assertTrue(os.path.isfile(out))
        self.assertEqual(os.path.realpath(out), os.path.realpath(p))

    def test_load_wav(self):
        p = os.path.join(self.dir, "t2.wav")
        self.io.save(tone(seconds=0.5), p)
        data = self.io.load(p)
        self.assertEqual(data["sample_rate"], 16000)
        self.assertEqual(data["channels"], 1)
        self.assertAlmostEqual(data["duration"], 0.5, places=3)
        self.assertEqual(data["samples"].dtype, np.float32)
        self.assertEqual(data["samples"].ndim, 1)
        self.assertEqual(len(data["samples"]), 8000)

    def test_load_keeps_real_sample_rate(self):
        """A 22050 Hz file must be reported as 22050 — never relabelled."""
        p = os.path.join(self.dir, "hi.wav")
        sf.write(p, tone(sr=22050), 22050, subtype="PCM_16")
        data = self.io.load(p)
        self.assertEqual(data["sample_rate"], 22050)

    def test_load_stereo_downmix(self):
        p = os.path.join(self.dir, "st.wav")
        stereo = np.stack([tone(440), tone(880)], axis=1)
        sf.write(p, stereo, 16000, subtype="PCM_16")
        data = self.io.load(p)
        self.assertEqual(data["channels"], 2)
        self.assertTrue(data["downmixed"])
        self.assertEqual(data["samples"].ndim, 1)

    def test_save_uses_pcm16(self):
        p = os.path.join(self.dir, "pcm.wav")
        self.io.save(tone(), p)
        info = sf.info(p)
        self.assertEqual(info.subtype, "PCM_16")
        self.assertEqual(info.samplerate, 16000)
        self.assertEqual(info.channels, 1)

    def test_save_creates_parent_dirs(self):
        p = os.path.join(self.dir, "deep", "er", "t.wav")
        out = self.io.save(tone(), p)
        self.assertTrue(os.path.isfile(out))

    def test_save_never_overwrites(self):
        p = os.path.join(self.dir, "keep.wav")
        self.io.save(tone(), p)
        original = open(p, "rb").read()
        with self.assertRaises(FileExistsError):
            self.io.save(tone(990), p)
        self.assertEqual(open(p, "rb").read(), original)

    def test_save_empty_rejected(self):
        with self.assertRaises(audio_utils.AudioDataError):
            self.io.save(np.array([], dtype=np.float32),
                         os.path.join(self.dir, "e.wav"))

    def test_save_nan_rejected(self):
        bad = tone()
        bad[10] = np.nan
        with self.assertRaises(audio_utils.AudioDataError):
            self.io.save(bad, os.path.join(self.dir, "n.wav"))

    def test_load_missing_file(self):
        with self.assertRaises(AudioIOError):
            self.io.load(os.path.join(self.dir, "nope.wav"))

    def test_load_undecodable_file(self):
        p = os.path.join(self.dir, "not_audio.wav")
        with open(p, "w") as f:
            f.write("this is not a wav file")
        with self.assertRaises(AudioIOError):
            self.io.load(p)

    def test_roundtrip_values(self):
        """float32 -> PCM16 -> load back: values within 16-bit tolerance."""
        p = os.path.join(self.dir, "rt.wav")
        original = tone(550, 0.25)
        self.io.save(original, p)
        back = self.io.load(p)["samples"]
        self.assertEqual(len(back), len(original))
        max_err = float(np.max(np.abs(back - original)))
        self.assertLess(max_err, 1.0 / 32768 * 2)


class TestAudioIORecord(unittest.TestCase):
    def setUp(self):
        self.io = AudioIO()

    def test_record_invalid_durations(self):
        for bad in (0, -5, "abc", None, True):
            res = self.io.record(duration=bad)
            self.assertFalse(res["success"], repr(bad))
            self.assertIn("error", res)
        res = self.io.record(duration=999999)
        self.assertFalse(res["success"])

    def test_record_missing_mic_returns_error(self):
        """Injected recorder simulating 'no microphone' -> structured error,
        no crash."""
        def no_mic(duration, device):
            raise RuntimeError("no capture device available")
        io = AudioIO(recorder=no_mic)
        res = io.record(duration=2)
        self.assertFalse(res["success"])
        self.assertIn("no capture device", res["error"])

    def test_record_mocked_success(self):
        """Mock recorder (no hardware) returns valid samples."""
        def fake_rec(duration, device):
            return tone(seconds=duration), 16000
        io = AudioIO(recorder=fake_rec)
        res = io.record(duration=1)
        self.assertTrue(res["success"])
        self.assertEqual(res["sample_rate"], 16000)
        self.assertAlmostEqual(res["duration"], 1.0, places=2)
        self.assertEqual(len(res["samples"]), 16000)

    def test_record_mocked_garbage_rejected(self):
        def bad_rec(duration, device):
            s = tone()
            s[0] = np.inf
            return s, 16000
        io = AudioIO(recorder=bad_rec)
        res = io.record(duration=1)
        self.assertFalse(res["success"])
        self.assertIn("invalid", res["error"])


class TestAudioIOPlayAndDevices(unittest.TestCase):
    def test_play_mocked_success(self):
        io = AudioIO(player=lambda samples, sr: None)
        res = io.play(tone())
        self.assertTrue(res["success"])

    def test_play_no_device_returns_error(self):
        def no_spk(samples, sr):
            raise OSError("no playback device found")
        io = AudioIO(player=no_spk)
        res = io.play(tone())
        self.assertFalse(res["success"])
        self.assertIn("playback failed", res["error"])

    def test_play_invalid_samples(self):
        io = AudioIO(player=lambda s, sr: None)
        res = io.play(np.array([], dtype=np.float32))
        self.assertFalse(res["success"])

    def test_get_devices_returns_list(self):
        devs = AudioIO().get_devices()
        self.assertIsInstance(devs, list)
        for d in devs:
            self.assertIn("index", d)
            self.assertIn("name", d)
            self.assertIn("max_input_channels", d)
            self.assertIn("max_output_channels", d)

    def test_get_devices_input_output_flags(self):
        devs = AudioIO().get_devices()
        if devs:  # when a device stack exists
            flags_in = [d for d in devs if d["is_default_input"]]
            flags_out = [d for d in devs if d["is_default_output"]]
            # at most one of each flag
            self.assertLessEqual(len(flags_in), 1)
            self.assertLessEqual(len(flags_out), 1)


if __name__ == "__main__":
    unittest.main()
