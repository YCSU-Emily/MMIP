"""Unified adapters for the 3 A2 audio Functions (Phase 2).

Wraps A2's functional audio APIs (STTEngine.transcribe /
TTSEngine.synthesize / AudioIO.record) into the same
``(args_dict) -> result_dict`` interface used by the 8 A2 vision tools,
so the capability matcher can score all 11 candidates uniformly.

Hard rules
----------
* A2 is imported read-only; nothing here modifies A2 files or behavior.
* ``audio_record`` MUST NOT touch the microphone without explicit user
  consent. Missing/invalid consent is refused before the recorder is
  even constructed.
* Missing hardware is reported as ``HARDWARE_UNAVAILABLE`` — never as
  success, never faked.
* Engines are constructed lazily on first real call (import != execution).
"""

import os
import threading

from erixnet_a3 import a2_compat

a2_compat.ensure_a2_path()

# --------------------------------------------------------------------------
# consent policy (hard gate for audio_record)
# --------------------------------------------------------------------------
ALLOWED_CONSENT_SOURCES = ("user_explicit", "test_consent")
_CONSENT_REFUSAL = (
    "user consent required before recording "
    "(consent=%r, consent_source=%r; allowed sources: %s)"
)


def _refuse_recording(args):
    consent = args.get("consent")
    source = args.get("consent_source")
    return {
        "success": False,
        "error": _CONSENT_REFUSAL % (consent, source,
                                     list(ALLOWED_CONSENT_SOURCES)),
        "status": "refused",
        "consent_verified": False,
        "recorder_touched": False,
        "hardware_unavailable": False,
    }


# --------------------------------------------------------------------------
# STT
# --------------------------------------------------------------------------
_stt_cache = {}
_stt_lock = threading.Lock()


def _get_stt(backend="whisper", language="zh", model_size="small"):
    key = (backend, language, model_size)
    with _stt_lock:
        if key not in _stt_cache:
            from src.audio.stt.stt_engine import STTEngine
            _stt_cache[key] = STTEngine(backend=backend, language=language,
                                        model_size=model_size)
        return _stt_cache[key]


def adapt_stt_transcribe(args):
    """args: {audio_path | audio_data, sample_rate?, language?}

    Returns the A2 backend result dict FLATTENED with a top-level
    ``status`` field (ok/error) so registry.call can normalize uniformly.
    """
    try:
        audio_path = args.get("audio_path")
        audio_data = args.get("audio_data")
        if audio_path:
            from src.audio.audio_io import AudioIO
            loaded = AudioIO().load(audio_path)
            samples = loaded["samples"]
            sample_rate = loaded["sample_rate"]
        elif audio_data is not None:
            import numpy as np
            samples = np.asarray(audio_data, dtype="float32")
            sample_rate = int(args.get("sample_rate") or 16000)
        else:
            return {"success": False, "text": "", "language": None,
                    "duration": 0.0, "backend": None,
                    "error": "one of audio_path / audio_data required",
                    "synthetic_probe": False, "status": "error"}
        engine = _get_stt(language=args.get("language", "zh"))
        result = dict(engine.transcribe(samples, sample_rate,
                                        language=args.get("language")))
        result["status"] = "ok" if result.get("success") else "error"
        return result
    except Exception as e:  # structured failure, never a crash
        return {"success": False, "text": "", "language": None,
                "duration": 0.0, "backend": None,
                "error": "stt adapter failure: %s" % e,
                "synthetic_probe": False, "status": "error"}


# --------------------------------------------------------------------------
# TTS
# --------------------------------------------------------------------------
_tts_cache = {}
_tts_lock = threading.Lock()


def _get_tts(backend="espeak", language="zh", output_dir="outputs/audio"):
    key = (backend, language, output_dir)
    with _tts_lock:
        if key not in _tts_cache:
            from src.audio.tts.tts_engine import TTSEngine
            _tts_cache[key] = TTSEngine(backend=backend, language=language,
                                        output_dir=output_dir)
        return _tts_cache[key]


def adapt_tts_synthesize(args):
    """args: {text, output_dir?, output_path?, language?}"""
    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        return {"success": False, "audio_path": None,
                "sample_rate": None, "duration": 0.0,
                "backend": None, "error": "text must be a non-empty string",
                "status": "error"}
    try:
        output_dir = args.get("output_dir") or os.path.join(
            str(a2_compat.A3_ROOT), "workspace", "output", "audio")
        os.makedirs(output_dir, exist_ok=True)
        engine = _get_tts(language=args.get("language", "zh"),
                          output_dir=output_dir)
        result = dict(engine.synthesize(text,
                                        output_path=args.get("output_path")))
        if result.get("success") and result.get("audio_path"):
            if not os.path.isfile(result["audio_path"]):
                result = dict(result, success=False,
                              error="claimed audio file missing on disk")
        result["status"] = "ok" if result.get("success") else "error"
        return result
    except Exception as e:
        return {"success": False, "audio_path": None,
                "sample_rate": None, "duration": 0.0,
                "backend": None, "error": str(e), "status": "error"}


# --------------------------------------------------------------------------
# AudioIO.record  (with the consent guard)
# --------------------------------------------------------------------------
_HARDWARE_HINTS = (
    "device", "portaudio", "no input", "not found", "unavailable",
    "could not", "sounddevice", "import", "no such", "permission",
)


def adapt_audio_record(args):
    """args: {consent: bool, consent_source: str, duration?, device?,
             recorder? (injectable, TESTING ONLY)}

    Returns a normalized dict. The recorder is only touched when consent
    is verified.
    """
    consent = args.get("consent")
    source = args.get("consent_source")
    if consent is not True or source not in ALLOWED_CONSENT_SOURCES:
        return _refuse_recording(args)

    from src.audio.audio_io import AudioIO
    io = AudioIO(recorder=args.get("recorder"))  # None -> real sounddevice
    try:
        res = io.record(duration=args.get("duration", 5),
                        device=args.get("device"))
    except Exception as e:  # AudioIO is designed not to raise, but be safe
        res = {"success": False, "error": "recorder exception: %s" % e}

    if not res.get("success"):
        err = str(res.get("error", "")).lower()
        hardware_unavailable = any(h in err for h in _HARDWARE_HINTS)
        out = dict(res)
        out["consent_verified"] = True
        out["recorder_touched"] = True
        out["hardware_unavailable"] = hardware_unavailable
        out["status"] = ("HARDWARE_UNAVAILABLE" if hardware_unavailable
                         else "error")
        # strip raw samples from failure dicts (none expected, be safe)
        out.pop("samples", None)
        return out
    out = dict(res)
    out["consent_verified"] = True
    out["recorder_touched"] = True
    out["hardware_unavailable"] = False
    out["status"] = "ok"
    out["samples"] = {"shape": list(res.get("samples", []).shape),
                      "sample_rate": res.get("sample_rate")}
    out.pop("duration_native", None)
    return out


ADAPTERS = {
    "stt_transcribe": adapt_stt_transcribe,
    "tts_synthesize": adapt_tts_synthesize,
    "audio_record": adapt_audio_record,
}
