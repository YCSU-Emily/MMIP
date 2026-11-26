"""EriXNet Phase 6 — TTS backends (Adapter pattern).

Import safety: importing this package never spawns espeak-ng, never plays
anything, and never touches the network.
"""

from src.audio.tts.base import BaseTTS
from src.audio.tts.tts_engine import FakeTTS, TTSEngine

__all__ = ["BaseTTS", "FakeTTS", "TTSEngine"]
