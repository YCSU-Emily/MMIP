#!/usr/bin/env python3
"""EriXNet Phase 6 — voice demo CLI.

Modes:
    --mode stt     --input sample.wav        transcribe a WAV file
    --mode tts     --text "照片拼接已經完成"   synthesize WAV (default
                                             output: outputs/audio/)
    --mode devices                            list audio devices
    --mode record --duration 5                record from default input
                                             device to outputs/audio/

Rules:
* No auto-record / auto-play on import (argparse only).
* Clear errors, exit code 1 on failure.
* A missing microphone does NOT break stt/tts (file-based modes).
* A missing backend is reported honestly — never faked.
"""

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _stt(audio, args):
    from src.audio.stt import STTEngine
    loaded = audio.load(args.input)
    print("Loaded %s: %dx%d, %.3fs, sr=%d" % (
        args.input, len(loaded["samples"]), 1, loaded["duration"],
        loaded["sample_rate"]))
    stt = STTEngine(backend="whisper", language=args.language)
    if not stt.is_available():
        print("ERROR: whisper backend not available in this environment "
              "(model not in local HF cache). Phase 6 does not download "
              "models automatically — report the requirement and await "
              "authorization.")
        return 1
    t0 = time.time()
    result = stt.transcribe(loaded["samples"], loaded["sample_rate"])
    dt = time.time() - t0
    if not result["success"]:
        print("ERROR: transcription failed: %s" % result["error"])
        return 1
    print("Recognized text: %s" % result["text"])
    print("Language: %s (prob=%s) | backend=%s | %.2fs" % (
        result.get("language"),
        result.get("language_probability"),
        result["backend"], dt))
    if result.get("resampled"):
        print("Note: input was resampled to 16 kHz (linear).")
    return 0


def _tts(audio, args):
    from src.audio.tts import TTSEngine
    tts = TTSEngine(backend="espeak", language=args.language,
                    output_dir=args.output_dir)
    if not tts.is_available():
        print("ERROR: espeak-ng is not installed on this system. Phase 6 "
              "does not install packages automatically — report the "
              "requirement and await authorization.")
        return 1
    result = tts.synthesize(args.text, output_path=args.output)
    if not result["success"]:
        print("ERROR: synthesis failed: %s" % result["error"])
        return 1
    print("Synthesized: %s" % result["audio_path"])
    print("sr=%d duration=%.3fs voice=%s" % (
        result["sample_rate"], result["duration"], result.get("voice", "?")))
    return 0


def _devices(audio, args):
    devs = audio.get_devices()
    if not devs:
        print("No audio devices found (sounddevice unavailable or no "
              "device stack). File-based stt/tts modes still work.")
        return 0
    print("Audio devices (%d):" % len(devs))
    for d in devs:
        marks = ("[in*]" if d["is_default_input"] else "[in ]") + \
                ("[out*]" if d["is_default_output"] else "[out]")
        print("  %2d %s %s (in=%d, out=%d, sr=%d)" % (
            d["index"], marks, d["name"], d["max_input_channels"],
            d["max_output_channels"], d["default_samplerate"]))
    return 0


def _record(audio, args):
    os.makedirs(args.output_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out = os.path.join(args.output_dir, "record_%s.wav" % stamp)
    res = audio.record(duration=args.duration, device=args.device,
                       target_sample_rate=16000)
    if not res["success"]:
        print("ERROR: recording failed: %s" % res["error"])
        print("(no microphone / permission denied / device busy — file-"
              "based stt/tts modes still work)")
        return 1
    path = audio.save(res["samples"], out, res["sample_rate"])
    print("Recorded: %s (%.3fs, sr=%d)" % (path, res["duration"],
                                           res["sample_rate"]))
    if res.get("resampled"):
        print("Note: recorded at device native rate %d Hz and resampled "
              "to %d Hz (linear)." % (res["native_sample_rate"],
                                      res["sample_rate"]))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="EriXNet voice demo (Phase 6: STT + TTS)")
    parser.add_argument("--mode", required=True,
                        choices=["stt", "tts", "devices", "record"])
    parser.add_argument("--input", default=None,
                        help="WAV input file (mode=stt)")
    parser.add_argument("--text", default=None, help="text (mode=tts)")
    parser.add_argument("--duration", type=float, default=5,
                        help="seconds to record (mode=record)")
    parser.add_argument("--language", default="zh", choices=["zh", "en"])
    parser.add_argument("--output", default=None,
                        help="explicit output WAV path (mode=tts)")
    parser.add_argument("--output-dir", default="outputs/audio",
                        help="output dir for auto-named files")
    parser.add_argument("--device", default=None, type=int,
                        help="input device index (mode=record)")
    args = parser.parse_args(argv)

    from src.audio.audio_io import AudioIO
    audio = AudioIO()

    if args.mode == "stt":
        if not args.input:
            print("ERROR: --input <wav> is required for mode=stt")
            return 1
        return _stt(audio, args)
    if args.mode == "tts":
        if not args.text:
            print("ERROR: --text is required for mode=tts")
            return 1
        return _tts(audio, args)
    if args.mode == "devices":
        return _devices(audio, args)
    if args.mode == "record":
        return _record(audio, args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
