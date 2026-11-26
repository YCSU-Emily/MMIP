"""EriXNet Phase 7.1 — UnifiedRequest: one input structure for all sources.

Three canonical factories build the same :class:`UnifiedRequest`:

* ``UnifiedRequest.from_text(task_text)``        — pure text input
* ``UnifiedRequest.from_voice(stt_result)``      — live-microphone STT result
* ``UnifiedRequest.from_voice_file(path, stt_result)`` — WAV-file STT result
* ``voice_file_request(path, audio_io, stt_engine)`` — the full §7.3 flow:
  frozen Phase 6 ``AudioIO.load`` -> ``STTEngine.transcribe`` ->
  ``VoiceRequestAdapter.build_task`` (via ``from_voice_file``).

Hard rules (Phase 7.1 spec §5 / §7):

* ``task_text`` is ALWAYS a verbatim copy of what the user said / what STT
  recognized.  No rewriting, no "helpful" completion, no invented image
  paths.  Image-path resolution belongs to Phase 7.2 (ImageContextManager):
  this module NEVER raises E_NO_IMAGE.
* ``from_voice`` / ``from_voice_file`` route every STT result through the
  frozen Phase 6 ``VoiceRequestAdapter.build_task()`` — no second STT is
  implemented here, and the adapter is never bypassed.
* The input ``stt_result`` dict is NEVER mutated (the original STT result
  is preserved untouched).
* Every failure raises :class:`RequestBuildError` carrying a structured
  ``TaskError`` (codes E_STT_FAIL / E_STT_EMPTY / E_WAV_LOAD); a failed
  build never yields a partially-true request, and no fake STT result is
  ever produced.
* Standard library + read-only imports of frozen Phase 6 modules only.

Discrepancy note (D-1, reported in the Phase 7.1 report): the frozen
Phase 6 ``FakeSTT`` reports ``synthetic_probe=False`` on its success path
and identifies itself via ``backend="fake"``.  This module preserves the
reported marker VERBATIM — it does not invent a ``True`` value.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from src.audio.voice_adapter import VoiceRequestAdapter
from src.integration.task_state import ErrorCode, TaskError

#: The only legal values of UnifiedRequest.source.
VALID_SOURCES = ("text", "voice", "voice_file")


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_task_id() -> str:
    """Unique per-request ID (uuid4 hex)."""
    return uuid.uuid4().hex


def _own_dict(value: Optional[Dict[str, Any]], name: str) -> Dict[str, Any]:
    """Caller-decoupled dict: None -> fresh {}, dict -> shallow copy (so no
    mutable object is ever shared between requests), else ValueError."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("%s must be a dict or None, got %s"
                         % (name, type(value).__name__))
    return dict(value)


def _validate_iso8601(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("created_at must be an ISO 8601 string, got %s"
                         % type(value).__name__)
    try:
        datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("created_at is not valid ISO 8601: %r" % value)
    return value


def _resolve_created_at(created_at: Optional[str]) -> str:
    if created_at is not None:
        return _validate_iso8601(created_at)
    return _utcnow_iso()


class RequestBuildError(Exception):
    """Raised when a UnifiedRequest cannot be built.

    Carries the structured ``TaskError`` in ``.task_error`` so the
    integration layer (Phase 7.2+) can react on ``code`` / ``stage`` /
    ``retryable`` without parsing strings.
    """

    def __init__(self, task_error: TaskError):
        self.task_error = task_error
        super().__init__("%s [%s]: %s"
                         % (task_error.code.value, task_error.stage,
                            task_error.message))


@dataclass
class UnifiedRequest:
    """One user request in a source-agnostic shape.

    Fields (Phase 7.1 spec §5):
      task_id         unique per request
      source          "text" | "voice" | "voice_file"
      task_text       the exact text handed to the Agent later (verbatim)
      recognized_text raw STT text (None for text input; preserved verbatim)
      language        recognized language (None if unknown)
      input_file      source WAV path (required for voice_file; None for
                      pure text / live recording)
      created_at      ISO 8601 creation time (UTC)
      known_inputs    inputs reserved for the Agent (Phase 7.2+ fills this)
      metadata        extra diagnostics (STT backend / probe marker, ...)
    """

    task_id: str
    source: str
    task_text: str
    recognized_text: Optional[str]
    language: Optional[str]
    input_file: Optional[str]
    created_at: str
    known_inputs: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    # ------------------------------------------------------------ validation
    def __post_init__(self):
        if not isinstance(self.task_id, str) or not self.task_id.strip():
            raise ValueError("task_id must be a non-empty string")
        if self.source not in VALID_SOURCES:
            raise ValueError(
                "source must be one of %s, got %r"
                % (", ".join(VALID_SOURCES), self.source))
        if not isinstance(self.task_text, str) or not self.task_text.strip():
            raise ValueError("task_text must be a non-empty string")
        if (self.recognized_text is not None
                and not isinstance(self.recognized_text, str)):
            raise ValueError("recognized_text must be a string or None")
        if self.language is not None and not isinstance(self.language, str):
            raise ValueError("language must be a string or None")
        if self.input_file is not None:
            if (not isinstance(self.input_file, str)
                    or not self.input_file.strip()):
                raise ValueError(
                    "input_file must be a non-empty path string or None")
            if self.source != "voice_file":
                raise ValueError(
                    "input_file is only allowed when source='voice_file', "
                    "got source=%r" % self.source)
        if self.source == "voice_file" and not self.input_file:
            raise ValueError("source='voice_file' requires input_file")
        _validate_iso8601(self.created_at)
        if not isinstance(self.known_inputs, dict):
            raise ValueError("known_inputs must be a dict")
        if not isinstance(self.metadata, dict):
            raise ValueError("metadata must be a dict")

    # ------------------------------------------------------------- factories
    @classmethod
    def from_text(cls, task_text: str,
                  known_inputs: Optional[Dict[str, Any]] = None,
                  metadata: Optional[Dict[str, Any]] = None,
                  task_id: Optional[str] = None,
                  created_at: Optional[str] = None) -> "UnifiedRequest":
        """Pure text input (spec §7.1).  task_text is stored verbatim."""
        if not isinstance(task_text, str) or not task_text.strip():
            raise ValueError(
                "from_text: task_text must be a non-empty string")
        return cls(
            task_id=(task_id if task_id is not None else _new_task_id()),
            source="text",
            task_text=task_text,  # verbatim — never rewritten
            recognized_text=None,
            language=None,
            input_file=None,
            created_at=_resolve_created_at(created_at),
            known_inputs=_own_dict(known_inputs, "known_inputs"),
            metadata=_own_dict(metadata, "metadata"),
        )

    @classmethod
    def from_voice(cls, stt_result: Any,
                   known_inputs: Optional[Dict[str, Any]] = None,
                   metadata: Optional[Dict[str, Any]] = None,
                   task_id: Optional[str] = None,
                   created_at: Optional[str] = None) -> "UnifiedRequest":
        """Live-voice input (spec §7.2): STT result -> adapter -> request.

        ``stt_result`` is the unified STT dict produced by the frozen
        Phase 6 STT backend (see ``STTEngine.transcribe``).  The result is
        routed through ``VoiceRequestAdapter.build_task()``; on failure a
        RequestBuildError is raised with the appropriate code:

        * not a dict / ``success=False``        -> E_STT_FAIL
        * ``success=True`` but blank text       -> E_STT_EMPTY
        * adapter rejects the result            -> E_STT_EMPTY / E_STT_FAIL
          (the original adapter error is preserved in ``details``)
        """
        return _stt_result_to_request(
            stt_result, source="voice", input_file=None,
            known_inputs=known_inputs, metadata=metadata,
            task_id=task_id, created_at=created_at)

    @classmethod
    def from_voice_file(cls, input_file: Any, stt_result: Any,
                        known_inputs: Optional[Dict[str, Any]] = None,
                        metadata: Optional[Dict[str, Any]] = None,
                        task_id: Optional[str] = None,
                        created_at: Optional[str] = None) -> "UnifiedRequest":
        """WAV-file input (spec §7.3): a COMPLETED STT result plus the
        original source path.

        The path must exist (honest check — no fake request for a missing
        file).  The file is NOT opened here; loading is the caller's job
        via the frozen Phase 6 ``AudioIO`` (see ``voice_file_request``).
        """
        if not isinstance(input_file, str) or not input_file.strip():
            raise RequestBuildError(TaskError(
                ErrorCode.E_WAV_LOAD,
                "input_file must be a non-empty path string, got %r"
                % (input_file,),
                stage="voice_file", retryable=True,
                details={"path": str(input_file)}))
        if not os.path.isfile(input_file):
            raise RequestBuildError(TaskError(
                ErrorCode.E_WAV_LOAD,
                "WAV input file does not exist: %s" % input_file,
                stage="voice_file", retryable=True,
                details={"path": input_file, "reason": "file_not_found"}))
        return _stt_result_to_request(
            stt_result, source="voice_file", input_file=input_file,
            known_inputs=known_inputs, metadata=metadata,
            task_id=task_id, created_at=created_at)


# ---------------------------------------------------------------- internals
def _stt_result_to_request(stt_result: Any, source: str,
                           input_file: Optional[str],
                           known_inputs: Optional[Dict[str, Any]],
                           metadata: Optional[Dict[str, Any]],
                           task_id: Optional[str],
                           created_at: Optional[str]) -> UnifiedRequest:
    """Shared STT -> adapter -> UnifiedRequest pipeline.

    Never mutates ``stt_result`` (the original STT result is preserved
    untouched).
    """
    meta = _own_dict(metadata, "metadata")
    if not isinstance(stt_result, dict):
        raise RequestBuildError(TaskError(
            ErrorCode.E_STT_FAIL,
            "stt_result must be a dict, got %s" % type(stt_result).__name__,
            stage="transcribing", retryable=False,
            details={"got_type": type(stt_result).__name__}))

    # Preserve the STT identity markers VERBATIM (incl. synthetic_probe —
    # whatever the frozen backend actually reported; never invented).
    meta["stt"] = {
        "backend": str(stt_result.get("backend", "unknown")),
        "synthetic_probe": bool(stt_result.get("synthetic_probe", False)),
    }

    if not stt_result.get("success"):
        raise RequestBuildError(TaskError(
            ErrorCode.E_STT_FAIL,
            "STT did not succeed; original error: %s"
            % (stt_result.get("error") or "unknown"),
            stage="transcribing", retryable=True,
            details={"stt_error": stt_result.get("error"),
                     "backend": meta["stt"]["backend"]}))

    text = stt_result.get("text")
    if not isinstance(text, str):
        raise RequestBuildError(TaskError(
            ErrorCode.E_STT_FAIL,
            "STT text field is not a string: %s" % type(text).__name__,
            stage="transcribing", retryable=False,
            details={"text_type": type(text).__name__}))
    if not text.strip():
        raise RequestBuildError(TaskError(
            ErrorCode.E_STT_EMPTY,
            "recognized text is empty — nothing to execute",
            stage="transcribing", retryable=True,
            details={"text": text}))

    language = stt_result.get("language")
    if language is not None and not isinstance(language, str):
        raise RequestBuildError(TaskError(
            ErrorCode.E_STT_FAIL,
            "STT language field is not a string: %s" % type(language).__name__,
            stage="transcribing", retryable=False,
            details={"language_type": type(language).__name__}))

    # The frozen Phase 6 adapter — the ONLY path from STT text to task text.
    task = VoiceRequestAdapter().build_task(stt_result)
    if not task.get("success"):
        adapter_error = (task.get("error")
                         or "VoiceRequestAdapter rejected the result")
        code = (ErrorCode.E_STT_EMPTY if "empty" in str(adapter_error)
                else ErrorCode.E_STT_FAIL)
        raise RequestBuildError(TaskError(
            code,
            "VoiceRequestAdapter failed: %s" % adapter_error,
            stage="transcribing", retryable=True,
            details={"adapter_error": str(adapter_error)}))

    return UnifiedRequest(
        task_id=(task_id if task_id is not None else _new_task_id()),
        source=source,
        task_text=task["task_text"],   # verbatim from the adapter
        recognized_text=text,          # original STT text, verbatim
        language=language,
        input_file=input_file,
        created_at=_resolve_created_at(created_at),
        known_inputs=_own_dict(known_inputs, "known_inputs"),
        metadata=meta,
    )


def voice_file_request(input_file: Any, audio_io: Any, stt_engine: Any,
                       language: Optional[str] = None,
                       known_inputs: Optional[Dict[str, Any]] = None,
                       metadata: Optional[Dict[str, Any]] = None,
                       task_id: Optional[str] = None,
                       created_at: Optional[str] = None) -> UnifiedRequest:
    """Full WAV -> UnifiedRequest flow (spec §7.3), using ONLY frozen
    Phase 6 interfaces:

        WAV file
          -> AudioIO.load(path)                       (Phase 6, read-only)
          -> stt_engine.transcribe(samples, sample_rate)
          -> UnifiedRequest.from_voice_file(path, stt_result)
             (internally VoiceRequestAdapter.build_task)

    The input WAV is opened read-only and never modified or overwritten.
    No second STT is implemented here.  Any failure raises
    RequestBuildError with code E_WAV_LOAD / E_STT_FAIL / E_STT_EMPTY —
    a missing or undecodable file is NEVER treated as a successful STT.
    """
    if not isinstance(input_file, str) or not input_file.strip():
        raise RequestBuildError(TaskError(
            ErrorCode.E_WAV_LOAD,
            "input_file must be a non-empty path string, got %r"
            % (input_file,),
            stage="voice_file", retryable=True,
            details={"path": str(input_file)}))

    from src.audio import AudioIOError  # lazy: frozen Phase 6, read-only use

    try:
        loaded = audio_io.load(input_file)
    except AudioIOError as e:
        reason = ("file_not_found"
                  if not os.path.isfile(input_file) else "undecodable")
        raise RequestBuildError(TaskError(
            ErrorCode.E_WAV_LOAD,
            "WAV load failed: %s" % e,
            stage="voice_file", retryable=True,
            details={"path": input_file, "reason": reason, "error": str(e)}))
    except Exception as e:  # noqa: BLE001 — the integration layer must not crash
        raise RequestBuildError(TaskError(
            ErrorCode.E_WAV_LOAD,
            "WAV load failed: %s: %s" % (type(e).__name__, e),
            stage="voice_file", retryable=True,
            details={"path": input_file, "reason": "unexpected",
                     "error": str(e)}))

    stt_result = stt_engine.transcribe(loaded["samples"],
                                       loaded["sample_rate"],
                                       language=language)
    return UnifiedRequest.from_voice_file(
        input_file, stt_result,
        known_inputs=known_inputs, metadata=metadata,
        task_id=task_id, created_at=created_at)
