"""EriXNet Phase 6 — voice interface (STT + TTS), independent modules.

Import safety: importing this package loads NO model, spawns NO process,
opens NO microphone, and plays NO audio. All backends are lazy.

Phase 6 scope: standalone voice modules + tests. The ReActAgent is NOT
wired in here (that is Phase 7).
"""

from src.audio.audio_io import AudioIO, AudioIOError
from src.audio.audio_pipeline import AudioPipeline
from src.audio.response_formatter import ResponseFormatter
from src.audio.voice_adapter import VoiceRequestAdapter
from src.audio.stt import BaseSTT, FakeSTT, STTEngine
from src.audio.tts import BaseTTS, FakeTTS, TTSEngine

__all__ = [
    "AudioIO", "AudioIOError",
    "AudioPipeline",
    "ResponseFormatter",
    "VoiceRequestAdapter",
    "BaseSTT", "FakeSTT", "STTEngine",
    "BaseTTS", "FakeTTS", "TTSEngine",
]
