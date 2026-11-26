"""EriXNet Phase 6 — STT backend interface (Adapter pattern).

Every backend returns the SAME unified dict shape on success AND failure:

    {
        "success": bool,
        "text": str,            # "" on failure
        "language": str | None,
        "duration": float,      # input audio duration in seconds
        "backend": str,
        "error": str | None,
        "synthetic_probe": bool  # True only when the audio was explicitly
                                 # labelled synthetic (honesty marker)
    }

Backends must NEVER:
* report success without actually running a recognition;
* download models silently;
* rewrite or normalize the user's recognized text.
"""

import abc


class BaseSTT(abc.ABC):
    """Interface for all STT backends."""

    name = "base"

    @abc.abstractmethod
    def is_available(self):
        """True when this backend can run WITHOUT any download or install.

        Must not load the model and must not touch the network.
        """
        raise NotImplementedError

    @abc.abstractmethod
    def transcribe(self, audio_data, sample_rate, language=None):
        """Transcribe float32 mono samples.

        Args:
            audio_data: 1-D (or 2-D) sequence/ndarray of float32 in [-1, 1].
            sample_rate: actual sample rate of audio_data (positive int).
            language: explicit language hint ("zh", "en", ...) or None for
                auto-detection.

        Returns the unified dict (see module docstring). Never raises on
        audio-content problems — those are reported via success=False.
        """
        raise NotImplementedError
