"""EriXNet Phase 6 — pure audio utilities.

No device I/O, no subprocess, no model: this module is safe to import in
any environment (CI, headless, no GPU).

Conventions
-----------
* All audio samples are 1-D numpy arrays of float32 in [-1.0, 1.0].
* Sample rate is always passed explicitly — never assumed.
* Invalid data raises ``AudioDataError`` (caller decides how to surface it).
"""

import numpy as np


class AudioDataError(ValueError):
    """Audio data is unusable (empty, NaN/Inf, bad sample rate, ...)."""


def _as_float32_1d(data, name="audio"):
    """Coerce input to a 1-D float32 array, rejecting unusable data."""
    if data is None:
        raise AudioDataError("%s is None" % name)
    arr = np.asarray(data)
    if arr.size == 0:
        raise AudioDataError("%s is empty" % name)
    if arr.ndim == 2:
        # (n_samples, channels) or (channels, n_samples): downmix to mono
        if arr.shape[0] >= arr.shape[1] and arr.shape[1] > 1:
            arr = arr.mean(axis=1)
        else:
            arr = arr.mean(axis=0)
        if arr.ndim != 1:
            raise AudioDataError("%s has unsupported shape %r" % (name, data.shape))
    elif arr.ndim != 1:
        raise AudioDataError("%s must be 1-D or 2-D, got %d-D" % (name, arr.ndim))
    if not np.issubdtype(arr.dtype, np.number):
        raise AudioDataError("%s has non-numeric dtype %r" % (name, arr.dtype))
    arr = arr.astype(np.float32)
    if not np.all(np.isfinite(arr)):
        n_bad = int(np.count_nonzero(~np.isfinite(arr)))
        raise AudioDataError(
            "%s contains %d NaN/Inf sample(s); refusing to feed to STT"
            % (name, n_bad))
    return arr


def validate_audio(data, sample_rate, name="audio",
                   max_duration_s=None, min_samples=1):
    """Validate samples + sample rate; return (float32_1d, sample_rate)."""
    if (not isinstance(sample_rate, (int, np.integer)) or sample_rate <= 0):
        raise AudioDataError("sample_rate must be a positive integer, got %r"
                             % (sample_rate,))
    samples = _as_float32_1d(data, name)
    if len(samples) < min_samples:
        raise AudioDataError("%s has %d sample(s) < min %d"
                             % (name, len(samples), min_samples))
    dur = len(samples) / float(sample_rate)
    if max_duration_s is not None and dur > max_duration_s:
        raise AudioDataError(
            "%s duration %.2fs exceeds limit %.2fs" % (name, dur, max_duration_s))
    return samples, int(sample_rate)


def to_pcm16(samples):
    """float32 [-1, 1] -> int16 (standard mapping: -1 -> -32768,
    +1 -> 32767). Clips out-of-range values."""
    arr = _as_float32_1d(samples, "samples")
    scaled = np.round(arr * 32768.0)
    return np.clip(scaled, -32768, 32767).astype(np.int16)


def from_pcm16(pcm):
    """int16 -> float32 [-1, 1]."""
    arr = np.asarray(pcm)
    if arr.size == 0:
        raise AudioDataError("pcm is empty")
    if arr.ndim != 1:
        raise AudioDataError("pcm must be 1-D, got %d-D" % arr.ndim)
    return arr.astype(np.float32) / 32768.0


def duration_s(n_samples, sample_rate):
    if (not isinstance(sample_rate, (int, np.integer)) or sample_rate <= 0):
        raise AudioDataError("sample_rate must be a positive integer, got %r"
                             % (sample_rate,))
    return float(n_samples) / float(sample_rate)


def rms(samples):
    """Root-mean-square level of float32 samples."""
    arr = _as_float32_1d(samples, "samples")
    return float(np.sqrt(np.mean(np.square(arr, dtype=np.float64))))


def peak(samples):
    arr = _as_float32_1d(samples, "samples")
    return float(np.max(np.abs(arr)))


def is_silent(samples, sample_rate, rms_threshold=0.001):
    """True when the audio is (near) silence.

    Requires a minimum of 0.1 s of data — a 1-sample clip is not a valid
    silence verdict.
    """
    if duration_s(len(np.asarray(samples)), sample_rate) < 0.1:
        return False
    return rms(samples) < rms_threshold


def resample_linear(samples, orig_sample_rate, target_sample_rate):
    """Simple linear-interpolation resample (no external dependency).

    Returns (resampled float32 1-D, target_sample_rate). If the rate already
    matches, the input is returned unchanged (a copy). Quality is adequate
    for 16 kHz speech; it is NOT a professional-quality resampler — callers
    must be told (``resampled=True`` in the result) so the degradation is
    never silent.
    """
    arr = _as_float32_1d(samples, "samples")
    if (not isinstance(orig_sample_rate, (int, np.integer))
            or orig_sample_rate <= 0):
        raise AudioDataError("orig_sample_rate invalid: %r" % (orig_sample_rate,))
    if (not isinstance(target_sample_rate, (int, np.integer))
            or target_sample_rate <= 0):
        raise AudioDataError("target_sample_rate invalid: %r"
                             % (target_sample_rate,))
    orig_sr, tgt_sr = int(orig_sample_rate), int(target_sample_rate)
    if orig_sr == tgt_sr:
        return arr.copy(), tgt_sr
    n_out = max(1, int(round(len(arr) * tgt_sr / orig_sr)))
    out_pos = (np.arange(n_out) * orig_sr / tgt_sr)
    left = np.floor(out_pos).astype(np.int64)
    right = np.minimum(left + 1, len(arr) - 1)
    frac = (out_pos - left).astype(np.float32)
    out = arr[left] * (1.0 - frac) + arr[right] * frac
    return out, tgt_sr
