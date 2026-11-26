"""EriXNet Phase 6 — Audio Pipeline (voice data flow, no Agent inside).

Flow (spec §九):

    Microphone / WAV
        |
        v
    AudioIO (load / record)
        |
        v
    Audio Validation (audio_utils)
        |
        v
    STT Engine
        |
        v
    Voice Request Adapter  ->  recognized task text
        |
        v
    Response Formatter     <-  (text reply or agent RESULT dict; Phase 6
        |                       never instantiates ReActAgent)
        v
    TTS Engine  ->  WAV output

Every stage failure stops the pipeline with a structured result — the
pipeline never raises on data problems and never fakes a stage.
"""

from src.audio import audio_utils
from src.audio.response_formatter import ResponseFormatter
from src.audio.voice_adapter import VoiceRequestAdapter


class AudioPipeline:
    def __init__(self, audio_io, stt_engine, tts_engine,
                 response_formatter=None):
        self.audio_io = audio_io
        self.stt = stt_engine
        self.tts = tts_engine
        self.formatter = response_formatter or ResponseFormatter()
        self.adapter = VoiceRequestAdapter()

    # ---------------------------------------------------------- STT half
    def transcribe_file(self, path):
        """WAV path -> unified STT result (AudioIOError surfaced as
        success=False). Never raises on missing/undecodable files."""
        from src.audio.audio_io import AudioIOError
        try:
            loaded = self.audio_io.load(path)
        except AudioIOError as e:
            return {"success": False, "text": "", "language": None,
                    "duration": 0.0,
                    "backend": getattr(self.stt.backend, "name", "?"),
                    "error": "load failed: %s" % e,
                    "synthetic_probe": False}
        except Exception as e:  # noqa: BLE001 — pipeline must not crash
            return {"success": False, "text": "", "language": None,
                    "duration": 0.0,
                    "backend": getattr(self.stt.backend, "name", "?"),
                    "error": "load failed: %s: %s"
                             % (type(e).__name__, e),
                    "synthetic_probe": False}
        result = self.stt.transcribe(loaded["samples"],
                                     loaded["sample_rate"])
        result["input_file"] = path
        return result

    def transcribe(self, audio_data, sample_rate):
        """In-memory samples -> unified STT result (validated)."""
        return self.stt.transcribe(audio_data, sample_rate)

    # ---------------------------------------------------------- TTS half
    def synthesize_response(self, text, output_path=None):
        """Text (or an Agent RESULT dict) -> unified TTS result.

        When a dict is passed it is treated as an agent result and run
        through the ResponseFormatter first — success/failure of the TASK
        decides the wording, the original dict is not touched.
        """
        if isinstance(text, dict):
            formatted = self.formatter.format(text)
            speech = formatted["speech_text"]
            extra = {"formatted": formatted}
        else:
            speech = text
            extra = {}
        result = self.tts.synthesize(speech, output_path=output_path)
        result.update(extra)
        return result

    # --------------------------------------------------------- full flow
    def process_audio(self, audio_data, sample_rate, response_text=None,
                      output_path=None):
        """Full STT -> adapter -> (formatter) -> TTS data flow.

        Args:
            audio_data / sample_rate: input voice (validated).
            response_text: what the (future) Agent would answer. In Phase 6
                callers pass a plain string or an agent RESULT dict — the
                pipeline never calls ReActAgent.
            output_path: target WAV for the TTS output (None = unique).

        Returns a structured dict with every stage's result.
        """
        out = {"success": False, "stage": None, "error": None,
               "stt": None, "task": None, "formatted": None, "tts": None}

        stt_result = self.stt.transcribe(audio_data, sample_rate)
        out["stt"] = stt_result
        if not stt_result.get("success"):
            out["stage"] = "stt"
            out["error"] = stt_result.get("error")
            return out

        task = self.adapter.build_task(stt_result)
        out["task"] = task
        if not task.get("success"):
            out["stage"] = "voice_adapter"
            out["error"] = task.get("error")
            return out

        if response_text is None:
            # no reply to speak: the voice-input half succeeded and stops
            # here (Phase 7 will supply the real agent answer).
            out["success"] = True
            out["stage"] = "voice_adapter"
            return out

        if isinstance(response_text, dict):
            formatted = self.formatter.format(response_text)
        else:
            formatted = self.formatter.format(
                {"success": bool(response_text), "final_answer":
                 str(response_text)})
        out["formatted"] = formatted

        tts_result = self.tts.synthesize(formatted["speech_text"],
                                         output_path=output_path)
        out["tts"] = tts_result
        if not tts_result.get("success"):
            out["stage"] = "tts"
            out["error"] = tts_result.get("error")
            return out

        out["success"] = True
        out["stage"] = "tts"
        return out
