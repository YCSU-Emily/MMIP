"""EriXNet Phase 7.3 — TaskLogger (JSONL execution records).

Writes one JSONL file PER TASK into ``log_dir``:

    <log_dir>/task_<sanitized_task_id>.jsonl

Design decisions (Phase 7.3 spec §4):

* **JSONL, one self-contained record per line** (spec 1–2).
* Every record carries: ``ts`` (ISO 8601 UTC), ``task_id`` and
  ``event`` (spec 3–5).  Event types:
    - ``state_transition``  — one TaskStateMachine history entry
    - ``tool_execution``    — one tool call (timing + success + error)
    - ``task_result``       — the final task outcome
* **Never overwrites another task's records** (spec 12): each task
  gets its own file, and every write is in *append* mode.  Two
  different tasks can therefore never interleave or clobber each
  other, no matter how many threads or processes are involved.
* **No line interleaving within a task under threading**: each target
  file is guarded by a dedicated ``threading.Lock`` and the whole JSON
  line is written with a single ``write()`` call.
* **No ndarrays / large binaries** (spec 10–11): values that are not
  JSON-serializable are replaced by a short descriptor
  (``"<ndarray dtype=uint8 shape=(2,3)>"``, ``"<bytes len=123>"``);
  a serialized line longer than ``MAX_LINE_CHARS`` is replaced by a
  truncation marker record (the pipeline must never be blocked or
  flooded by a payload).  Sensitive free-form content is not logged —
  only the structured fields this class defines.
* **Logger failures are the caller's concern to decide**: this class
  propagates I/O exceptions (it does not swallow them); the
  orchestrator wraps every call and documents its best-effort policy.

Standard library only — importing this module has zero side effects
(no files, no models, no hardware).
"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

__all__ = ["TaskLogger", "MAX_LINE_CHARS", "EVENT_STATE_TRANSITION",
           "EVENT_TOOL_EXECUTION", "EVENT_TASK_RESULT"]

#: Hard cap for one serialized JSONL line (characters).
MAX_LINE_CHARS = 200_000

EVENT_STATE_TRANSITION = "state_transition"
EVENT_TOOL_EXECUTION = "tool_execution"
EVENT_TASK_RESULT = "task_result"

_VALID_TASK_ID_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize_task_id(task_id: str) -> str:
    """Filesystem-safe name for the per-task log file."""
    cleaned = _VALID_TASK_ID_RE.sub("_", task_id).strip("._")
    return cleaned or "task"


def _json_default(value: Any) -> str:
    """Replace non-serializable values by a short descriptor.

    ndarrays (detected by duck typing — no numpy import needed here)
    and bytes become typed placeholders; everything else falls back to
    ``str()``.  No binary payload ever reaches the log file.
    """
    shape = getattr(value, "shape", None)
    dtype = getattr(value, "dtype", None)
    if shape is not None or dtype is not None:
        return "<ndarray dtype=%s shape=%s>" % (
            getattr(dtype, "name", dtype), shape)
    if isinstance(value, (bytes, bytearray)):
        return "<bytes len=%d>" % len(value)
    return str(value)


class TaskLogger:
    """Append-only JSONL task logger (one file per task)."""

    def __init__(self, log_dir: Any):
        if log_dir is None:
            raise ValueError("log_dir is required")
        self.log_dir = Path(log_dir)
        if self.log_dir.exists() and not self.log_dir.is_dir():
            raise ValueError("log_dir exists and is not a directory: %s"
                             % self.log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._locks: Dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    # ------------------------------------------------------------- public
    def log_state_transition(self, task_id: str,
                             transition: Dict[str, Any]) -> None:
        """Record one TaskStateMachine history entry.

        ``transition`` is the machine's own entry dict:
        ``{"previous_state", "new_state", "timestamp", "reason"}``
        (a copy is stored; the caller's dict is never mutated).
        """
        self._append(task_id, EVENT_STATE_TRANSITION, dict(transition or {}))

    def log_tool_execution(self, task_id: str, tool_name: str,
                           result: Dict[str, Any]) -> None:
        """Record one tool execution.

        ``result`` should carry (when available): ``start_time``,
        ``end_time``, ``duration_ms``, ``success``, ``cache_status``,
        ``error``.  Whatever the caller passes is stored verbatim
        (JSON-safe, see module docstring).
        """
        if not isinstance(tool_name, str) or not tool_name.strip():
            raise ValueError("tool_name must be a non-empty string")
        self._append(
            task_id, EVENT_TOOL_EXECUTION,
            {"tool_name": tool_name,
             "tool_result": dict(result or {})})

    def log_task_result(self, task_id: str, result: Dict[str, Any]) -> None:
        """Record the final task outcome (JSON-safe dict)."""
        self._append(task_id, EVENT_TASK_RESULT, dict(result or {}))

    def log_event(self, task_id: str, event: str,
                  payload: Dict[str, Any]) -> None:
        """Generic hook for future event types (Phase 7.4+)."""
        if not isinstance(event, str) or not event.strip():
            raise ValueError("event must be a non-empty string")
        self._append(task_id, event, dict(payload or {}))

    # ------------------------------------------------------------- helpers
    def file_for(self, task_id: str) -> Path:
        """The per-task JSONL file path (does not create the file)."""
        self._check_task_id(task_id)
        return self.log_dir / ("task_%s.jsonl" % _sanitize_task_id(task_id))

    @staticmethod
    def _check_task_id(task_id: str) -> None:
        if not isinstance(task_id, str) or not task_id.strip():
            raise ValueError("task_id must be a non-empty string")

    def _lock_for(self, path: Path) -> threading.Lock:
        with self._locks_guard:
            lock = self._locks.get(str(path))
            if lock is None:
                lock = threading.Lock()
                self._locks[str(path)] = lock
            return lock

    def _append(self, task_id: str, event: str, payload: Dict[str, Any]) -> None:
        self._check_task_id(task_id)
        record = {
            "ts": _utcnow_iso(),
            "task_id": task_id,
            "event": event,
        }
        record.update(payload)
        try:
            line = json.dumps(record, ensure_ascii=False, default=_json_default)
        except (TypeError, ValueError) as exc:  # defensive: _json_default
            # must never leak a raw object into the log
            line = json.dumps({
                "ts": _utcnow_iso(), "task_id": task_id, "event": event,
                "serialization_error": "%s: %s" % (type(exc).__name__, exc),
            }, ensure_ascii=False)
        if len(line) > MAX_LINE_CHARS:
            line = json.dumps({
                "ts": _utcnow_iso(), "task_id": task_id, "event": event,
                "payload_truncated": True,
                "original_size": len(line),
                "note": "payload exceeded MAX_LINE_CHARS; dropped to keep "
                        "the log usable (no ndarrays/binaries are ever "
                        "logged by this class)",
            }, ensure_ascii=False)

        path = self.file_for(task_id)
        lock = self._lock_for(path)
        with lock:
            # append mode + single write() per record: existing lines of
            # this or any other task are never overwritten
            with open(path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
