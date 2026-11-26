"""EriXNet Phase 6 — STT engine facade (backend selection + unified API).

    stt = STTEngine(backend="whisper", language="zh")
    result = stt.transcribe(audio_data, sample_rate=16000)

Backends:
    "whisper" -> WhisperSTT (real, offline, CPU)
    "fake"    -> FakeSTT     (deterministic, tests only)

The engine never fakes success: if the chosen backend does not exist or is
unavailable, the result carries a clear, actionable error.
"""

from src.audio import audio_utils
from src.audio.stt.base import BaseSTT


class FakeSTT(BaseSTT):
    """Deterministic STT for unit tests / CI.

    Returns a fixed text (or echoes a marker embedded in a side-channel)
    WITHOUT any recognition. It is labelled ``backend="fake"`` and MUST NOT
    be presented as real speech recognition.
    """

    name = "fake"

    def __init__(self, text="這是假辨識結果", language="zh"):
        self.fake_text = text
        self.fake_language = language
        self.calls = 0

    def is_available(self):
        return True

    def transcribe(self, audio_data, sample_rate, language=None):
        self.calls += 1
        try:
            samples, sr = audio_utils.validate_audio(
                audio_data, sample_rate, name="stt input")
        except audio_utils.AudioDataError as e:
            return {"success": False, "text": "", "language": None,
                    "duration": 0.0, "backend": self.name,
                    "error": "invalid audio: %s" % e,
                    "synthetic_probe": False}
        lang = language or self.fake_language
        return {"success": True, "text": self.fake_text, "language": lang,
                "duration": audio_utils.duration_s(len(samples), sr),
                "backend": self.name, "error": None,
                "synthetic_probe": False}


class STTEngine:
    """Facade over STT backends (Adapter pattern)."""

    KNOWN_BACKENDS = ("whisper", "fake")

    def __init__(self, backend="whisper", language="zh", model_size="small"):
        if backend not in self.KNOWN_BACKENDS:
            raise ValueError(
                "unknown STT backend %r (known: %s)"
                % (backend, ", ".join(self.KNOWN_BACKENDS)))
        self.backend_name = backend
        self.language = language
        self.model_size = model_size
        if backend == "whisper":
            from src.audio.stt.whisper_stt import WhisperSTT
            self._backend = WhisperSTT(model_size=model_size,
                                       language=language)
        else:
            self._backend = FakeSTT(language=language)

    @property
    def backend(self):
        return self._backend

    def is_available(self):
        return self._backend.is_available()

    def transcribe(self, audio_data, sample_rate, language=None):
        """Unified entry point; returns the backend's unified dict and
        guarantees the 'backend' field is correct."""
        result = self._backend.transcribe(audio_data, sample_rate,
                                          language=language)
        result["backend"] = self._backend.name
        if result.get("success") and not str(result.get("text", "")).strip():
            # an "empty but successful" recognition is not success
            result["success"] = False
            result["text"] = ""
            result["error"] = "recognition produced no text"
        return result
