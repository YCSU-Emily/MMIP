"""EriXNet Phase 7.1 — Task state machine & error code standards.

This module standardizes the integration layer (Phase 7 Step-0 blueprint
§H GAP-4):

* ``TaskState`` — the 10 canonical task states.
* ``TaskStateMachine`` — validated state transitions with an append-only
  history (entries carry previous_state / new_state / timestamp / reason
  and can never be overwritten).
* ``ErrorCode`` — the canonical error-code registry for the integration
  layer (Phase 7 spec §6.3, "at least" the 13 required codes;
  ``E_WAV_LOAD`` is added for the Phase 7.1 WAV input flow).
* ``TaskError`` — structured error carrier: code and message are kept
  separate, the raw error text is always preserved in ``details``, and
  errors are never reduced to a single undifferentiated string.

Pure standard library.  No frozen Phase 1-6 module is imported here, so
this file has zero side effects and zero third-party dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Union


def _utcnow_iso() -> str:
    """Current UTC time as an ISO 8601 string."""
    return datetime.now(timezone.utc).isoformat()


class TaskState(str, Enum):
    """The 10 canonical EriXNet task states (Phase 7 spec §6.1)."""

    IDLE = "IDLE"
    RECEIVED = "RECEIVED"
    TRANSCRIBING = "TRANSCRIBING"
    PLANNING = "PLANNING"
    EXECUTING = "EXECUTING"
    EVALUATING = "EVALUATING"
    SAVING = "SAVING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


#: Terminal states: once entered, no further transition is possible.
TERMINAL_STATES = frozenset(
    {TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELLED}
)

# Legal transition table (Phase 7 spec §6.1):
# * text requests skip TRANSCRIBING: RECEIVED -> PLANNING
# * voice requests go through TRANSCRIBING before PLANNING
# * any non-terminal state may go to FAILED or CANCELLED
# * optional stages may be skipped when the task has no such work:
#   EXECUTING -> SAVING (no evaluation wanted),
#   EXECUTING -> COMPLETED (nothing to save),
#   EVALUATING -> COMPLETED (nothing to save)
# * terminal states have no outgoing transitions
_ALLOWED_TRANSITIONS: Dict[TaskState, frozenset] = {
    TaskState.IDLE: frozenset(
        {TaskState.RECEIVED, TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.RECEIVED: frozenset(
        {TaskState.TRANSCRIBING, TaskState.PLANNING,
         TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.TRANSCRIBING: frozenset(
        {TaskState.PLANNING, TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.PLANNING: frozenset(
        {TaskState.EXECUTING, TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.EXECUTING: frozenset(
        {TaskState.EVALUATING, TaskState.SAVING, TaskState.COMPLETED,
         TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.EVALUATING: frozenset(
        {TaskState.SAVING, TaskState.COMPLETED,
         TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.SAVING: frozenset(
        {TaskState.COMPLETED, TaskState.FAILED, TaskState.CANCELLED}),
    TaskState.COMPLETED: frozenset(),
    TaskState.FAILED: frozenset(),
    TaskState.CANCELLED: frozenset(),
}


def _as_state(value: Union[TaskState, str]) -> TaskState:
    """Coerce a TaskState or its string value; raise ValueError otherwise."""
    if isinstance(value, TaskState):
        return value
    if isinstance(value, str):
        try:
            return TaskState(value)
        except ValueError:
            raise ValueError(
                "unknown task state %r (known: %s)"
                % (value, ", ".join(s.value for s in TaskState)))
    raise ValueError(
        "task state must be a TaskState or str, got %s"
        % type(value).__name__)


class InvalidTransitionError(ValueError):
    """Raised when an illegal state transition is attempted."""

    def __init__(self, current: TaskState, target: TaskState):
        self.current_state = current
        self.target_state = target
        super().__init__(
            "illegal task state transition: %s -> %s"
            % (current.value, target.value))


class TaskStateMachine:
    """Task state machine with an append-only, protected history.

    * Created in IDLE (spec §6.2).
    * ``transition(new_state, reason)`` validates against the transition
      table and raises :class:`InvalidTransitionError` (a ValueError
      subclass) on illegal moves.
    * Every successful transition appends an entry with
      previous_state / new_state / timestamp / reason; history can never
      be overwritten (the ``history`` property returns a copy, so callers
      cannot mutate the record).
    """

    def __init__(self,
                 initial_state: Union[TaskState, str] = TaskState.IDLE):
        self._current = _as_state(initial_state)
        self._history: List[Dict[str, Any]] = []

    @property
    def current_state(self) -> TaskState:
        return self._current

    @property
    def is_terminal(self) -> bool:
        return self._current in TERMINAL_STATES

    @property
    def history(self) -> List[Dict[str, Any]]:
        """Copy of the transition log (mutation-proof for callers)."""
        return [dict(entry) for entry in self._history]

    def can_transition(self, new_state: Union[TaskState, str]) -> bool:
        """True iff ``new_state`` is a legal next state (unknown names
        are False, never an exception)."""
        try:
            target = _as_state(new_state)
        except ValueError:
            return False
        return target in _ALLOWED_TRANSITIONS[self._current]

    def transition(self, new_state: Union[TaskState, str],
                   reason: Optional[str] = None) -> TaskState:
        """Validate + apply a transition and record it in history."""
        target = _as_state(new_state)
        if target not in _ALLOWED_TRANSITIONS[self._current]:
            raise InvalidTransitionError(self._current, target)
        self._history.append({
            "previous_state": self._current.value,
            "new_state": target.value,
            "timestamp": _utcnow_iso(),
            "reason": reason,
        })
        self._current = target
        return self._current


class ErrorCode(str, Enum):
    """Canonical integration-layer error codes (Phase 7 spec §6.3).

    The 13 required codes plus ``E_WAV_LOAD`` (the spec says "at least
    include", so additions are allowed).  The code is the stable
    machine-readable identity; the human-readable message lives on
    ``TaskError.message`` and the raw underlying error in
    ``TaskError.details``.
    """

    E_REC_FAIL = "E_REC_FAIL"
    E_STT_FAIL = "E_STT_FAIL"
    E_STT_EMPTY = "E_STT_EMPTY"
    E_NO_IMAGE = "E_NO_IMAGE"
    E_IMG_NOT_FOUND = "E_IMG_NOT_FOUND"
    E_IMG_FORMAT = "E_IMG_FORMAT"
    E_MATCH_FAIL = "E_MATCH_FAIL"
    E_HOMO_FAIL = "E_HOMO_FAIL"
    E_STITCH_FAIL = "E_STITCH_FAIL"
    E_EVAL_FAIL = "E_EVAL_FAIL"
    E_CACHE_STALE = "E_CACHE_STALE"
    E_SAVE_FAIL = "E_SAVE_FAIL"
    E_TTS_FAIL = "E_TTS_FAIL"
    # Phase 7.1 WAV input flow (added code, spec "at least" clause):
    E_WAV_LOAD = "E_WAV_LOAD"


#: Reference table for the orchestrator stages that follow (Phase 7.2+):
#: default stage, task state the error drives the task into, and
#: retryability.  Informational only — each TaskError instance always
#: carries its own explicit values.
ERROR_STAGE_DEFAULTS: Dict[ErrorCode, Dict[str, Any]] = {
    ErrorCode.E_REC_FAIL:      {"stage": "recording",
                                "enters": TaskState.FAILED, "retryable": True},
    ErrorCode.E_STT_FAIL:      {"stage": "transcribing",
                                "enters": TaskState.FAILED, "retryable": True},
    ErrorCode.E_STT_EMPTY:     {"stage": "transcribing",
                                "enters": TaskState.FAILED, "retryable": True},
    ErrorCode.E_NO_IMAGE:      {"stage": "planning",
                                "enters": TaskState.FAILED, "retryable": True},
    ErrorCode.E_IMG_NOT_FOUND: {"stage": "executing",
                                "enters": TaskState.FAILED, "retryable": True},
    ErrorCode.E_IMG_FORMAT:    {"stage": "executing",
                                "enters": TaskState.FAILED, "retryable": True},
    ErrorCode.E_MATCH_FAIL:    {"stage": "executing",
                                "enters": TaskState.FAILED, "retryable": True},
    ErrorCode.E_HOMO_FAIL:     {"stage": "executing",
                                "enters": TaskState.FAILED, "retryable": True},
    ErrorCode.E_STITCH_FAIL:   {"stage": "executing",
                                "enters": TaskState.FAILED, "retryable": True},
    ErrorCode.E_EVAL_FAIL:     {"stage": "evaluating",
                                "enters": TaskState.FAILED, "retryable": True},
    # E_CACHE_STALE auto-recovers (miss re-execution) — no FAILED entry:
    ErrorCode.E_CACHE_STALE:   {"stage": "executing",
                                "enters": None, "retryable": True},
    ErrorCode.E_SAVE_FAIL:     {"stage": "saving",
                                "enters": TaskState.FAILED, "retryable": True},
    # E_TTS_FAIL still delivers the text result (task completes, speech lost):
    ErrorCode.E_TTS_FAIL:      {"stage": "saving",
                                "enters": TaskState.COMPLETED, "retryable": True},
    ErrorCode.E_WAV_LOAD:      {"stage": "voice_file",
                                "enters": TaskState.FAILED, "retryable": True},
}


@dataclass
class TaskError:
    """Structured error: code + message + stage + retryability + details.

    * ``code``      — stable ErrorCode (machine-readable identity).
    * ``message``   — human-readable summary (never the whole story).
    * ``stage``     — which pipeline stage the error occurred in.
    * ``retryable`` — whether retrying with the same inputs can help.
    * ``details``   — extra diagnostics; the RAW underlying error text is
      always stored here (e.g. under key ``"raw_error"``) and never
      dropped.  A fresh dict is created per instance (no shared mutable
      default).
    """

    code: ErrorCode
    message: str
    stage: str
    retryable: bool
    details: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        self.code = ErrorCode(self.code)  # accept the string form too
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError(
                "TaskError.message must be a non-empty string")
        if not isinstance(self.stage, str) or not self.stage.strip():
            raise ValueError("TaskError.stage must be a non-empty string")
        if not isinstance(self.retryable, bool):
            raise ValueError("TaskError.retryable must be a bool")
        if not isinstance(self.details, dict):
            raise ValueError("TaskError.details must be a dict")

    def to_dict(self) -> Dict[str, Any]:
        """JSON-safe representation (code as its string value)."""
        return {
            "code": self.code.value,
            "message": self.message,
            "stage": self.stage,
            "retryable": self.retryable,
            "details": dict(self.details),
        }
