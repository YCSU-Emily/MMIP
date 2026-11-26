"""EriXNet Phase 6 — STT backends (Adapter pattern).

Import safety: importing this package never loads a model, never downloads
anything, and never touches a network. Models are loaded lazily on the
first transcribe() call.
"""

from src.audio.stt.base import BaseSTT
from src.audio.stt.stt_engine import FakeSTT, STTEngine

__all__ = ["BaseSTT", "FakeSTT", "STTEngine"]
