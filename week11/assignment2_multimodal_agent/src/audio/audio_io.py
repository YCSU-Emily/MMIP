"""EriXNet Phase 6 — Audio I/O (record / load / save / play / devices).

Design rules (spec §四):
* Default format: 16 kHz, mono, float32 in memory, WAV (PCM 16-bit) on disk.
* ``load`` returns the file's ACTUAL sample rate / channels — it never
  relabels a non-16 kHz file as 16 kHz.
* ``save`` never overwrites an existing file (explicit error instead).
* Recording and playback use an injectable backend (``recorder`` /
  ``player`` callables) so unit tests run without real hardware; the
  default backends use ``sounddevice`` and only touch a device when called.
* Importing this module opens nothing and records nothing.
"""

import os

import numpy as np
import soundfile as sf

from src.audio import audio_utils

DEFAULT_SAMPLE_RATE = 16000


class AudioIOError(OSError):
    """File-level audio I/O failure (missing/corrupt file, format error)."""


class AudioIO:
    def __init__(self, sample_rate=DEFAULT_SAMPLE_RATE, channels=1,
                 dtype="float32", recorder=None, player=None):
        if (not isinstance(sample_rate, int) or sample_rate <= 0):
            raise ValueError("sample_rate must be a positive int, got %r"
                             % (sample_rate,))
        if channels != 1:
            raise ValueError("this project works with mono (channels=1); "
                             "got %r" % (channels,))
        if dtype != "float32":
            raise ValueError("dtype must be 'float32', got %r" % (dtype,))
        self.sample_rate = sample_rate
        self.channels = channels
        self.dtype = dtype
        # injectable backends (None -> real sounddevice / aplay)
        self._recorder = recorder      # fn(duration_s, device) -> (samples, sr)
        self._player = player          # fn(samples, sr) -> None (raise on error)

    # ------------------------------------------------------------------ load
    def load(self, path):
        """Load an audio file.

        Returns {samples: float32 1-D, sample_rate, channels, duration}.
        Multi-channel files are downmixed to mono (noted via 'downmixed').
        Raises AudioIOError for missing files or undecodable audio.
        """
        if not os.path.isfile(path):
            raise AudioIOError("audio file not found: %r" % (path,))
        try:
            data, sr = sf.read(path, dtype="float32", always_2d=False)
        except Exception as e:
            raise AudioIOError("cannot decode %r as audio: %s" % (path, e))
        if data.ndim == 2:
            orig_channels = int(data.shape[1])
            data = data.mean(axis=1)
            downmixed = True
        elif data.ndim == 1:
            orig_channels = 1
            downmixed = False
        else:
            raise AudioIOError("unsupported audio dimensionality: %d"
                               % data.ndim)
        samples = data.astype(np.float32)
        if not np.all(np.isfinite(samples)):
            raise AudioIOError("audio %r contains NaN/Inf" % (path,))
        return {
            "samples": samples,
            "sample_rate": int(sr),
            "channels": orig_channels,
            "duration": audio_utils.duration_s(len(samples), sr),
            "downmixed": downmixed,
            "path": path,
        }

    # ------------------------------------------------------------------- save
    def save(self, samples, path, sample_rate=None):
        """Save float32 samples as WAV (PCM 16-bit). Never overwrites.

        Returns the absolute path written.
        """
        sample_rate = sample_rate or self.sample_rate
        samples, sr = audio_utils.validate_audio(
            samples, sample_rate, name="samples", min_samples=1)
        abs_path = os.path.abspath(path)
        if os.path.exists(abs_path):
            raise FileExistsError(
                "refusing to overwrite existing audio file: %r" % (path,))
        parent = os.path.dirname(abs_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        sf.write(abs_path, samples, sr, subtype="PCM_16")
        # verify what actually landed on disk
        check, check_sr = sf.read(abs_path, dtype="float32", always_2d=False)
        if int(check_sr) != sr:
            raise AudioIOError(
                "saved sample rate mismatch: wanted %d, got %d" % (sr, check_sr))
        return abs_path

    # ----------------------------------------------------------------- record
    def record(self, duration=5, device=None, target_sample_rate=None):
        """Record `duration` seconds from the default (or given) input device.

        Records at the DEVICE'S NATIVE input sample rate (never guessing)
        and, if `target_sample_rate` differs, resamples linearly and flags
        ``"resampled": True`` — the rate is never silently relabeled.

        Returns a structured result, NEVER raising on hardware problems:
          {"success": True, "samples", "sample_rate", "duration",
           "native_sample_rate", "resampled"}
          {"success": False, "error": "<clear message>"}
        """
        try:
            if (not isinstance(duration, (int, float))
                    or isinstance(duration, bool) or duration <= 0):
                return {"success": False,
                        "error": "duration must be a positive number, got %r"
                                 % (duration,)}
            if duration > 3600:
                return {"success": False,
                        "error": "duration %ss exceeds 1h limit" % duration}
        except TypeError:
            return {"success": False,
                    "error": "duration is not numeric: %r" % (duration,)}

        recorder = self._recorder or self._record_sounddevice
        try:
            samples, sr = recorder(float(duration), device)
        except Exception as e:
            return {"success": False,
                    "error": "recording failed: %s: %s"
                             % (type(e).__name__, e)}
        native_sr = sr
        try:
            samples, sr = audio_utils.validate_audio(
                samples, sr, name="recorded audio")
        except audio_utils.AudioDataError as e:
            return {"success": False, "error": "recorded audio invalid: %s"
                    % e}
        resampled = False
        if target_sample_rate and int(target_sample_rate) != sr:
            samples, sr = audio_utils.resample_linear(
                samples, sr, int(target_sample_rate))
            resampled = True
            try:
                samples, sr = audio_utils.validate_audio(
                    samples, sr, name="resampled recorded audio")
            except audio_utils.AudioDataError as e:
                return {"success": False,
                        "error": "resampled recorded audio invalid: %s" % e}
        return {"success": True, "samples": samples, "sample_rate": sr,
                "duration": audio_utils.duration_s(len(samples), sr),
                "native_sample_rate": native_sr, "resampled": resampled}

    @staticmethod
    def _record_sounddevice(duration, device):
        """Default recorder: sounddevice.rec at the device's NATIVE input
        sample rate (device touched only when this function is actually
        called). Raises if the device has no input or rejects the request."""
        import sounddevice as sd
        q = sd.query_devices(device, "input")  # raises if no input device
        sr = int(q["default_samplerate"])
        frames = int(duration * sr)
        rec = sd.rec(frames, samplerate=sr, channels=1, dtype="float32",
                     device=device)
        sd.wait()  # blocks until the recording completes
        return np.asarray(rec, dtype=np.float32).reshape(-1), sr

    # ------------------------------------------------------------------- play
    def play(self, samples, sample_rate=None):
        """Play samples. Returns a structured result, never raises on a
        missing playback device (spec: no speaker in CI)."""
        sample_rate = sample_rate or self.sample_rate
        try:
            samples, sr = audio_utils.validate_audio(
                samples, sample_rate, name="samples")
        except audio_utils.AudioDataError as e:
            return {"success": False, "error": str(e)}
        player = self._player or self._play_aplay
        try:
            player(samples, sr)
            return {"success": True}
        except Exception as e:
            return {"success": False,
                    "error": "playback failed (no device or backend error): "
                             "%s: %s" % (type(e).__name__, e)}

    @staticmethod
    def _play_aplay(samples, sr):
        """Default player: aplay (ALSA) via a temp WAV. paplay may be
        missing; aplay is present in this environment (Stage-0 verified)."""
        import subprocess
        import tempfile
        pcm = audio_utils.to_pcm16(samples)
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            tmp = f.name
        try:
            sf.write(tmp, pcm, sr, subtype="PCM_16")
            for cmd in (["aplay", "-q", tmp], ["paplay", tmp]):
                try:
                    subprocess.run(cmd, check=True, timeout=300)
                    return
                except (FileNotFoundError, subprocess.CalledProcessError):
                    continue
            raise OSError("no working playback player (aplay/paplay)")
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    # ---------------------------------------------------------------- devices
    def get_devices(self):
        """List audio devices. Returns [] when sounddevice has no devices —
        never raises (CI has no audio stack)."""
        try:
            import sounddevice as sd
        except Exception:
            return []
        try:
            devs = sd.query_devices()
            default_in = sd.default.device[0]
            default_out = sd.default.device[1]
        except Exception:
            return []
        out = []
        for i, d in enumerate(devs):
            out.append({
                "index": i,
                "name": d["name"],
                "max_input_channels": int(d["max_input_channels"]),
                "max_output_channels": int(d["max_output_channels"]),
                "default_samplerate": int(d["default_samplerate"]),
                "is_default_input": i == default_in,
                "is_default_output": i == default_out,
            })
        return out
