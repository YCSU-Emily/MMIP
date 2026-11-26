"""EriXNet Phase 6 — espeak-ng TTS backend (offline, system binary).

* Uses the system ``espeak-ng`` binary (1.51, installed via apt — NOT a
  pip package, nothing to download). Voices: ``cmn`` (Mandarin, formant /
  pinyin-style) and ``en``.
* Quality honesty: espeak-ng cmn is a formant synthesizer — it is NOT
  high-quality natural Chinese TTS. Callers/reports must say so.
* Success is verified by READING THE WAV BACK with soundfile: exists,
  decodable, sample rate, duration, RMS > 0.001 (non-silent). Exit code 0
  alone is NOT proof of success.
* Never overwrites existing files.
"""

import os
import shutil
import subprocess
import time

import numpy as np
import soundfile as sf

from src.audio import audio_utils


class EspeakTTS:
    name = "espeak"

    #: language code -> espeak-ng voice name
    VOICES = {"zh": "cmn", "en": "en", "zh-cmn": "cmn"}

    MAX_TEXT_CHARS = 2000

    def __init__(self, language="zh", voice=None, speed=150,
                 output_dir="outputs/audio"):
        if language not in self.VOICES and voice is None:
            raise ValueError(
                "unsupported language %r (supported: %s) — do NOT fake a "
                "voice for an unsupported language"
                % (language, ", ".join(sorted(self.VOICES))))
        self.language = language
        self.voice = voice or self.VOICES.get(language, "en")
        if (not isinstance(speed, (int, float)) or speed <= 0):
            raise ValueError("speed must be a positive number, got %r"
                             % (speed,))
        self.speed = int(speed)
        self.output_dir = output_dir

    # ------------------------------------------------------------- lifecycle
    @staticmethod
    def _binary():
        return shutil.which("espeak-ng") or shutil.which("espeak")

    def is_available(self):
        """espeak-ng present on PATH. No subprocess spawned."""
        return self._binary() is not None

    # -------------------------------------------------------------- helpers
    def _default_path(self, base="response"):
        os.makedirs(self.output_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        path = os.path.join(self.output_dir,
                            "%s_%s_%s.wav" % (base, self.voice, stamp))
        i = 2
        while os.path.exists(path):
            path = os.path.join(
                self.output_dir,
                "%s_%s_%s_%d.wav" % (base, self.voice, stamp, i))
            i += 1
        return path

    # ----------------------------------------------------------- synthesize
    def synthesize(self, text, output_path=None):
        fail = {"success": False, "audio_path": None, "sample_rate": None,
                "duration": 0.0, "backend": self.name, "error": None}

        if not isinstance(text, str):
            fail["error"] = "text must be a string, got %r" % type(text)
            return fail
        if not text.strip():
            fail["error"] = "text is empty; nothing to synthesize"
            return fail
        if len(text) > self.MAX_TEXT_CHARS:
            fail["error"] = ("text too long (%d chars > %d); split the "
                             "response into shorter parts"
                             % (len(text), self.MAX_TEXT_CHARS))
            return fail

        binary = self._binary()
        if binary is None:
            fail["error"] = ("espeak-ng is not installed on this system; "
                             "Phase 6 does not install packages or download "
                             "voices automatically — report the requirement "
                             "and await authorization")
            return fail

        if output_path:
            abs_path = os.path.abspath(output_path)
            if os.path.exists(abs_path):
                fail["error"] = ("refusing to overwrite existing audio file: "
                                 "%r" % (output_path,))
                return fail
            parent = os.path.dirname(abs_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
        else:
            abs_path = self._default_path()

        try:
            proc = subprocess.run(
                [binary, "-v", self.voice, "-s", str(self.speed),
                 "-w", abs_path, text],
                check=False, capture_output=True, text=True, timeout=120,
            )
        except Exception as e:
            fail["error"] = "espeak-ng invocation failed: %s: %s" \
                            % (type(e).__name__, e)
            return fail
        if proc.returncode != 0:
            self._cleanup(abs_path)
            fail["error"] = ("espeak-ng exited %d: %s"
                             % (proc.returncode, (proc.stderr or "").strip()[:300]))
            return fail

        # ---- hard verification: the WAV must be real, decodable, non-silent
        try:
            data, sr = sf.read(abs_path, dtype="float32", always_2d=False)
        except Exception as e:
            self._cleanup(abs_path)
            fail["error"] = ("exit code was 0 but the WAV cannot be read "
                             "back: %s: %s" % (type(e).__name__, e))
            return fail
        data = audio_utils._as_float32_1d(data, "tts output")
        level = audio_utils.rms(data)
        if level < 0.001:
            self._cleanup(abs_path)
            fail["error"] = ("WAV exists but is silent (RMS=%.6f) — not "
                             "treated as success" % level)
            return fail
        return {"success": True, "audio_path": abs_path,
                "sample_rate": int(sr),
                "duration": audio_utils.duration_s(len(data), sr),
                "backend": self.name, "error": None,
                "voice": self.voice, "rms": level}

    @staticmethod
    def _cleanup(path):
        try:
            if os.path.exists(path):
                os.unlink(path)
        except OSError:
            pass
