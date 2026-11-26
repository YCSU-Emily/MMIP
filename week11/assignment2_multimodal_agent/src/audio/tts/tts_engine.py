"""EriXNet Phase 6 — TTS engine facade (backend selection + unified API).

    tts = TTSEngine(backend="espeak", language="zh")
    result = tts.synthesize("照片拼接已經完成。")

Backends:
    "espeak" -> EspeakTTS  (real, offline, system espeak-ng binary)
    "fake"   -> FakeTTS    (deterministic sine WAV, tests only)
"""

import numpy as np
import soundfile as sf

from src.audio import audio_utils
from src.audio.tts.base import BaseTTS


class FakeTTS(BaseTTS):
    """Deterministic TTS for unit tests / CI.

    Writes a real, decodable sine-wave WAV so downstream WAV checks pass,
    but it is labelled ``backend="fake"`` and MUST NOT be presented as real
    speech synthesis.
    """

    name = "fake"

    def __init__(self, output_dir="outputs/audio", sample_rate=22050):
        self.output_dir = output_dir
        self.sample_rate = sample_rate
        self.calls = 0

    def is_available(self):
        return True

    def synthesize(self, text, output_path=None):
        import os
        import time
        self.calls += 1
        fail = {"success": False, "audio_path": None, "sample_rate": None,
                "duration": 0.0, "backend": self.name, "error": None}
        if not isinstance(text, str) or not text.strip():
            fail["error"] = "text must be a non-empty string"
            return fail
        os.makedirs(self.output_dir, exist_ok=True)
        if output_path:
            path = os.path.abspath(output_path)
            if os.path.exists(path):
                fail["error"] = "refusing to overwrite: %r" % (output_path,)
                return fail
        else:
            path = os.path.join(self.output_dir,
                                "fake_%s.wav" % time.strftime("%Y%m%d_%H%M%S"))
            i = 2
            while os.path.exists(path):
                path = os.path.join(self.output_dir,
                                    "fake_%s_%d.wav"
                                    % (time.strftime("%Y%m%d_%H%M%S"), i))
                i += 1
        n = self.sample_rate                      # 1 s tone, non-silent
        t = np.arange(n) / float(self.sample_rate)
        wav = (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        sf.write(path, wav, self.sample_rate, subtype="PCM_16")
        data, sr = sf.read(path, dtype="float32", always_2d=False)
        return {"success": True, "audio_path": os.path.abspath(path),
                "sample_rate": int(sr),
                "duration": audio_utils.duration_s(len(data), sr),
                "backend": self.name, "error": None}


class TTSEngine:
    """Facade over TTS backends (Adapter pattern)."""

    KNOWN_BACKENDS = ("espeak", "fake")

    def __init__(self, backend="espeak", language="zh", voice=None,
                 output_dir="outputs/audio"):
        if backend not in self.KNOWN_BACKENDS:
            raise ValueError(
                "unknown TTS backend %r (known: %s)"
                % (backend, ", ".join(self.KNOWN_BACKENDS)))
        self.backend_name = backend
        if backend == "espeak":
            from src.audio.tts.espeak_tts import EspeakTTS
            self._backend = EspeakTTS(language=language, voice=voice,
                                      output_dir=output_dir)
        else:
            self._backend = FakeTTS(output_dir=output_dir)

    @property
    def backend(self):
        return self._backend

    def is_available(self):
        return self._backend.is_available()

    def synthesize(self, text, output_path=None):
        result = self._backend.synthesize(text, output_path=output_path)
        result["backend"] = self._backend.name
        return result
