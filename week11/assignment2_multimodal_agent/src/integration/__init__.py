"""EriXNet Phase 7 — Integration Layer.

Phase 7.1 (the only content present in this stage):

* ``UnifiedRequest`` — one input structure for text / voice / WAV, with
  the ``from_text`` / ``from_voice`` / ``from_voice_file`` factories and
  the ``voice_file_request`` helper (full §7.3 flow over frozen Phase 6
  ``AudioIO`` + STT + ``VoiceRequestAdapter``).
* ``TaskState`` / ``TaskStateMachine`` / ``TERMINAL_STATES`` — the
  canonical task state machine with append-only history.
* ``ErrorCode`` / ``TaskError`` — structured error standard.
* ``RequestBuildError`` / ``InvalidTransitionError`` — typed exceptions.

Phase 7.2-7.6 (ImageContextManager, orchestrator, cache/output
consistency, TTS wiring, end-to-end) are intentionally NOT present in
this stage.
"""

from src.integration.unified_request import (
    VALID_SOURCES,
    RequestBuildError,
    UnifiedRequest,
    voice_file_request,
)
from src.integration.task_state import (
    ERROR_STAGE_DEFAULTS,
    ErrorCode,
    InvalidTransitionError,
    TaskError,
    TaskState,
    TaskStateMachine,
    TERMINAL_STATES,
)

__all__ = [
    "VALID_SOURCES",
    "RequestBuildError",
    "UnifiedRequest",
    "voice_file_request",
    "ERROR_STAGE_DEFAULTS",
    "ErrorCode",
    "InvalidTransitionError",
    "TaskError",
    "TaskState",
    "TaskStateMachine",
    "TERMINAL_STATES",
]
