"""EriXNet Phase 6 — TTS backend interface (Adapter pattern).

Every backend returns the SAME unified dict shape on success AND failure:

    success:
    {
        "success": True,
        "audio_path": "/abs/path/response.wav",
        "sample_rate": 22050,
        "duration": 2.1,
        "backend": "espeak",
        "error": None
    }
    failure:
    {
        "success": False,
        "audio_path": None,
        "sample_rate": None,
        "duration": 0.0,
        "backend": "espeak",
        "error": "<clear message>"
    }

Backends must NEVER:
* report success unless a decodable, non-silent WAV actually exists;
* overwrite an existing output file;
* play audio by themselves (playback is the AudioIO/CLI's job).
"""

import abc


class BaseTTS(abc.ABC):
    """Interface for all TTS backends."""

    name = "base"

    @abc.abstractmethod
    def is_available(self):
        """True when this backend can synthesize WITHOUT any download or
        install. Must not spawn any process."""
        raise NotImplementedError

    @abc.abstractmethod
    def synthesize(self, text, output_path=None):
        """Synthesize `text` to WAV.

        Args:
            text: string to speak (may be empty -> structured failure).
            output_path: target WAV path, or None for an auto-generated
                unique path inside the backend's output dir.

        Returns the unified dict (see module docstring). Never raises on
        content problems; raises only on programmer errors (bad types).
        """
        raise NotImplementedError
