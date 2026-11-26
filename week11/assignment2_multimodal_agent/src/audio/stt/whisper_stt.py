"""EriXNet Phase 6 — Faster-Whisper STT backend (CPU, offline).

* Uses ``faster-whisper`` (installed in the mmipQuiz env) with the
  ``Systran/faster-whisper-<size>`` model from the local HF cache.
* ``HF_HUB_OFFLINE=1`` is enforced inside the backend so no network call is
  ever attempted; a missing model is a clear error, NOT a silent download.
* The model is loaded lazily (first transcribe) and kept for the process
  lifetime — importing this module does not load it.
* CPU only (device="cpu", compute_type="int8"); no CUDA is touched.
"""

import os

from src.audio import audio_utils
from src.audio.stt.base import BaseSTT

DEFAULT_MODEL_SIZE = "small"


def _hf_cache_has_model(size):
    """Check the local HF cache for models--Systran--faster-whisper-<size>
    without any network access."""
    import glob
    roots = [os.path.expanduser(os.environ.get("HF_HOME",
                                               "~/.cache/huggingface")),
             os.path.expanduser(os.environ.get("HUGGINGFACE_HUB_CACHE",
                                               "~/.cache/huggingface/hub"))]
    seen = set()
    for root in roots:
        root = os.path.abspath(root)
        if root in seen:
            continue
        seen.add(root)
        for cand in (os.path.join(root, "hub",
                                  "models--Systran--faster-whisper-%s" % size),
                     os.path.join(root, "models--Systran--faster-whisper-%s" % size)):
            if os.path.isdir(cand):
                return True
    return False


class WhisperSTT(BaseSTT):
    name = "whisper"

    def __init__(self, model_size=DEFAULT_MODEL_SIZE, language=None,
                 device="cpu", compute_type="int8"):
        if device != "cpu":
            raise ValueError("Phase 6 is CPU-only; device=%r not allowed"
                             % (device,))
        self.model_size = model_size
        self.language = language          # None -> auto-detect
        self.device = device
        self.compute_type = compute_type
        self._model = None                # lazy
        self._load_attempted = False

    # ------------------------------------------------------------- lifecycle
    def is_available(self):
        """faster-whisper importable + model present in local cache.
        No model load, no network."""
        try:
            import faster_whisper  # noqa: F401
        except Exception:
            return False
        return _hf_cache_has_model(self.model_size)

    def _model_or_error(self):
        """Load (once) or return an error string."""
        if self._model is not None:
            return self._model, None
        if self._load_attempted:
            return None, self._last_error
        self._load_attempted = True
        # hard offline guarantee: never hit the network
        os.environ["HF_HUB_OFFLINE"] = "1"
        try:
            from faster_whisper import WhisperModel
        except Exception as e:
            self._last_error = ("faster-whisper is not importable: %s: %s "
                                "(no install performed — report and await "
                                "authorization)" % (type(e).__name__, e))
            return None, self._last_error
        if not _hf_cache_has_model(self.model_size):
            self._last_error = (
                "model 'Systran/faster-whisper-%s' is not in the local HF "
                "cache; Phase 6 does not download models automatically — "
                "report the requirement and await authorization"
                % self.model_size)
            return None, self._last_error
        try:
            self._model = WhisperModel(self.model_size, device=self.device,
                                       compute_type=self.compute_type)
            return self._model, None
        except Exception as e:
            self._last_error = ("model load failed: %s: %s"
                                % (type(e).__name__, e))
            return None, self._last_error

    # --------------------------------------------------------------- transcribe
    def transcribe(self, audio_data, sample_rate, language=None):
        lang = language or self.language
        result = {"success": False, "text": "", "language": None,
                  "duration": 0.0, "backend": self.name, "error": None,
                  "synthetic_probe": False}
        # 1) validate input — never feed garbage to the model
        try:
            samples, sr = audio_utils.validate_audio(
                audio_data, sample_rate, name="stt input")
        except audio_utils.AudioDataError as e:
            result["error"] = "invalid audio: %s" % e
            return result
        result["duration"] = audio_utils.duration_s(len(samples), sr)

        # 2) resample to 16 kHz when needed (linear, disclosed in result)
        resampled = False
        if sr != 16000:
            samples, sr = audio_utils.resample_linear(samples, sr, 16000)
            resampled = True

        # 3) load model (lazy) — clear error when unavailable
        model, err = self._model_or_error()
        if model is None:
            result["error"] = err
            return result

        # 4) run recognition (real inference, CPU int8)
        try:
            segments, info = model.transcribe(
                samples, language=lang, beam_size=1,
                vad_filter=False)
            text = "".join(seg.text for seg in segments).strip()
            result["text"] = text
            result["language"] = getattr(info, "language", None)
            result["language_probability"] = \
                getattr(info, "language_probability", None)
            result["resampled"] = resampled
            result["success"] = True
            return result
        except Exception as e:
            result["error"] = "transcription failed: %s: %s" \
                              % (type(e).__name__, e)
            return result
