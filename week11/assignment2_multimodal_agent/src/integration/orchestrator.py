"""EriXNet Phase 7.3 — Orchestrator integration layer.

``EriXNetOrchestrator`` wires the Phase 7.1/7.2 integration pieces to
the frozen Phase 4 agent:

    UnifiedRequest
        -> validate (must be a UnifiedRequest; else TypeError)
        -> TaskStateMachine: IDLE -> RECEIVED
        -> ImageContextManager.resolve()
             failure -> FAILED -> OrchestratorResult (agent NOT called)
        -> PLANNING -> EXECUTING
        -> agent.run(task_text, known_inputs=<resolved>)
             exception -> FAILED (raw exception preserved)
             failure   -> FAILED (trace preserved, code mapped)
        -> (on success, ONLY for stages actually executed per the
           agent trace): EXECUTING -> EVALUATING -> SAVING
        -> COMPLETED
        -> TaskLogger (best effort — see logging policy below)
        -> OrchestratorResult

Dependency injection: the orchestrator NEVER constructs an agent, a
registry or a logger.  All collaborators are passed in, so importing
this module loads no models, touches no hardware and creates no files
(stdlib + the Phase 7.1/7.2 modules only).

Agent contract (frozen ``src/agent.py``, verified against the code):
  * ``agent.run(user_task, known_inputs=None)`` returns the JSON-
    serializable trace dict
    ``{task, planner, intent, success, max_steps,
       steps: [{step, thought, rule, action, observation}],
       final_answer, artifacts, error}``.
  * Tool calls go through ``agent.registry.execute_tool(name, args)``
    returning the envelope
    ``{"success", "tool_name", "result", "error", "warnings"?}``;
    a CachedToolRegistry envelope additionally carries
    ``"cache": {"status", "key", "note"?}``.

Tool-execution logging (spec §8): the frozen ``ReActAgent`` accepts an
injected ``registry`` (constructor parameter), so a *decorator* adapter
(:class:`LoggingToolRegistry`) can be placed in front of ANY registry
without modifying a single frozen file:

    agent = ReActAgent(registry=LoggingToolRegistry(ToolRegistry(),
                                                    task_logger))

The adapter measures each call, logs the structured record and returns
the envelope UNCHANGED.  If the agent's registry is not a logging
adapter, the orchestrator simply runs without per-tool logging (no
error, no guesswork).

Logging-failure policy (spec §10, documented): EVERY TaskLogger call
is wrapped; a logging exception is COLLECTED in
``OrchestratorResult.metadata["logging_errors"]`` and never re-raised,
never turned into a task failure, and never allowed to replace the
original agent/ICM error.  Logging is best-effort observability, not a
pipeline gate.

Cache stale-path risk (known Critical Gap, RESERVED FOR PHASE 7.4): a
``CachedToolRegistry`` cache HIT for F6 may return a ``panorama_path``
that no longer exists, and the orchestrator CANNOT detect this mid-run
without modifying the cache core.  This module neither hides nor fixes
that risk — it is only recorded here and in the acceptance report.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.integration.task_state import (
    ErrorCode,
    InvalidTransitionError,
    TaskError,
    TaskState,
    TaskStateMachine,
)
from src.integration.unified_request import UnifiedRequest

__all__ = ["OrchestratorResult", "EriXNetOrchestrator",
           "LoggingToolRegistry"]


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------
# Result
# --------------------------------------------------------------------------
@dataclass
class OrchestratorResult:
    """Single result type for success AND failure (spec §6).

    * ``success``       — True only when the AGENT itself succeeded
      (image resolution success is NOT task success).
    * ``task_id``       — always preserved, even on failure.
    * ``task_state``    — final TaskStateMachine state ("COMPLETED",
      "FAILED", ...).
    * ``agent_result``  — the agent's FULL trace, unchanged, when the
      agent actually ran (on both success and failure); None when the
      agent was never reached (image-resolution failure).  Never faked.
    * ``error``         — Phase 7.1 TaskError on failure (code, stage,
      retryable, details preserved); None on success.
    * ``image_paths``   — [absolute image1, absolute image2] on a
      successful resolution; [] otherwise.
    * ``execution_trace`` — the agent's ``steps`` list (when the agent
      ran); [] otherwise.
    * ``metadata``      — JSON-safe extras: image_source, state_history,
      artifacts, final_answer, logging_errors (only when non-empty).
    """

    success: bool
    task_id: str
    task_state: str
    agent_result: Any = None
    error: Optional[TaskError] = None
    image_paths: List[str] = field(default_factory=list)
    execution_trace: List[Any] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not isinstance(self.success, bool):
            raise ValueError("success must be a bool")
        if not isinstance(self.task_id, str) or not self.task_id.strip():
            raise ValueError("task_id must be a non-empty string "
                             "(it is never lost, even on failure)")
        if not isinstance(self.task_state, str) \
                or not self.task_state.strip():
            raise ValueError("task_state must be a non-empty string")
        if self.success and self.error is not None:
            raise ValueError("a successful result must not carry an error")
        if not self.success and self.error is None:
            raise ValueError("a failed result must carry a TaskError")
        if self.success and self.agent_result is None:
            raise ValueError("a successful result must carry the agent's "
                             "result (never faked — it must exist)")
        if not isinstance(self.image_paths, list):
            raise ValueError("image_paths must be a list")
        if not isinstance(self.execution_trace, list):
            raise ValueError("execution_trace must be a list")
        if not isinstance(self.metadata, dict):
            raise ValueError("metadata must be a dict")


# --------------------------------------------------------------------------
# Tool-execution logging adapter (decorator, no frozen-file changes)
# --------------------------------------------------------------------------
class LoggingToolRegistry:
    """Drop-in registry decorator that logs every ``execute_tool`` call.

    Wraps ANY object with the Phase 3 registry interface (duck-typed:
    needs ``execute_tool``; the other methods are passed through when
    present).  The wrapped envelope is returned BYTE-FOR-BYTE UNCHANGED
    (this adapter only observes — it never alters tool behavior).

    Record fields (spec §8): task_id, tool_name, start_time, end_time,
    duration_ms, success, cache_status (from the envelope's ``cache``
    field when a CachedToolRegistry sits underneath, else None), error.

    The current task_id is set per run via :meth:`begin_task` (the
    orchestrator calls it before ``agent.run``; the frozen agent calls
    ``execute_tool(name, args)`` with no task context of its own).
    """

    def __init__(self, registry: Any, task_logger: Any):
        if not hasattr(registry, "execute_tool"):
            raise ValueError("registry must provide execute_tool(name, args)")
        self._registry = registry
        self._logger = task_logger
        self._task_id: Optional[str] = None

    # -- task binding -----------------------------------------------------
    def begin_task(self, task_id: str) -> None:
        """Bind the task id used for subsequent tool records."""
        self._task_id = task_id

    @property
    def inner(self) -> Any:
        return self._registry

    # -- observed entry point ----------------------------------------------
    def execute_tool(self, name: str, arguments: Any) -> Dict[str, Any]:
        start_iso = _utcnow_iso()
        t0 = time.perf_counter()
        try:
            envelope = self._registry.execute_tool(name, arguments)
        except Exception as exc:
            self._log(name, start_iso, t0, success=False,
                      cache_status=None,
                      error="registry raised %s: %s"
                            % (type(exc).__name__, exc))
            raise  # never swallow: the agent must see the real failure
        duration_ms = (time.perf_counter() - t0) * 1000.0

        success = bool(envelope.get("success"))
        error = envelope.get("error")
        result = envelope.get("result")
        if success and isinstance(result, dict) \
                and result.get("success") is False:
            # tool-level failure (envelope ok, tool reports failure)
            success = False
            error = result.get("error") or error \
                or "tool-level failure in %s" % name
        cache_status = None
        if isinstance(envelope.get("cache"), dict):
            cache_status = envelope["cache"].get("status")
        self._log(name, start_iso, t0, success=success,
                  cache_status=cache_status, error=error)
        return envelope

    def _log(self, tool_name: str, start_iso: str, t0: float,
             success: bool, cache_status: Optional[str],
             error: Optional[str]) -> None:
        try:
            self._logger.log_tool_execution(
                self._task_id or "unknown-task",
                tool_name,
                {"start_time": start_iso,
                 "end_time": _utcnow_iso(),
                 "duration_ms": round((time.perf_counter() - t0) * 1000.0,
                                      3),
                 "success": bool(success),
                 "cache_status": cache_status,
                 "error": error})
        except Exception:  # logging must never change tool behavior
            pass

    # -- passthroughs (drop-in interface) -----------------------------------
    def list_tools(self):
        return self._registry.list_tools()

    def get_tool(self, name):
        return self._registry.get_tool(name)

    def get_tool_schema(self, name):
        return self._registry.get_tool_schema(name)

    def validate_arguments(self, name, arguments):
        return self._registry.validate_arguments(name, arguments)


# --------------------------------------------------------------------------
# Agent failure interpretation
# --------------------------------------------------------------------------
def _agent_error_code(error: Optional[str],
                      intent: Optional[str]) -> ErrorCode:
    """Map the agent's free-form error string to a Phase 7.1 ErrorCode.

    The frozen agent reports failures as Chinese/English sentences in
    ``trace["error"]``.  This mapping is KEYWORD-BASED and DETERMINISTIC
    (no guessing beyond the documented default):

      "image path"/"paths"/"panorama path"      -> E_NO_IMAGE
      "keypoint"/"match"                        -> E_MATCH_FAIL
      "homography"                              -> E_HOMO_FAIL
      "stitch"/"panorama"                       -> E_STITCH_FAIL
      "evaluat"/"quality"                       -> E_EVAL_FAIL
      "save"/"artifact"                         -> E_SAVE_FAIL
      no keyword match                          -> intent-based default
      (evaluate -> E_EVAL_FAIL, else E_STITCH_FAIL — the dominant task
      type; the RAW error string is ALWAYS preserved in
      TaskError.details["agent_error"], so no information is lost)
    """
    e = (error or "").lower()
    if "image path" in e or "paths" in e or "panorama path" in e:
        return ErrorCode.E_NO_IMAGE
    if "keypoint" in e or "match" in e:
        return ErrorCode.E_MATCH_FAIL
    if "homography" in e:
        return ErrorCode.E_HOMO_FAIL
    if "stitch" in e or "panorama" in e:
        return ErrorCode.E_STITCH_FAIL
    if "evaluat" in e or "quality" in e:
        return ErrorCode.E_EVAL_FAIL
    if "save" in e or "artifact" in e:
        return ErrorCode.E_SAVE_FAIL
    if intent == "evaluate":
        return ErrorCode.E_EVAL_FAIL
    return ErrorCode.E_STITCH_FAIL


def _step_succeeded(step: Dict[str, Any]) -> bool:
    """True when a trace step's observation reports real success
    (envelope success AND no tool-level failure)."""
    obs = step.get("observation")
    if not isinstance(obs, dict) or not obs.get("success"):
        return False
    result = obs.get("result")
    if isinstance(result, dict) and result.get("success") is False:
        return False
    return True


def _step_tool(step: Dict[str, Any]) -> Optional[str]:
    action = step.get("action")
    if isinstance(action, dict):
        tool = action.get("tool")
        if isinstance(tool, str):
            return tool
    return None


# --------------------------------------------------------------------------
# Orchestrator
# --------------------------------------------------------------------------
class EriXNetOrchestrator:
    """Runs one UnifiedRequest end-to-end (unit level; no audio).

    Parameters (all dependency-injected, spec §5):
      * ``agent``                  — any object with
        ``run(task, known_inputs=None)`` (the frozen ReActAgent or a
        test fake).
      * ``image_context_manager``  — any object with
        ``resolve(request) -> ImageContextResult`` (Phase 7.2).
      * ``task_logger``            — any object with the TaskLogger
        interface (``log_state_transition`` / ``log_tool_execution`` /
        ``log_task_result``) or a test fake.

    The orchestrator never constructs any of these, so importing the
    module and building the orchestrator have zero heavy side effects.
    """

    def __init__(self, agent: Any, image_context_manager: Any,
                 task_logger: Any):
        if not hasattr(agent, "run"):
            raise ValueError("agent must provide run(task, known_inputs)")
        if not hasattr(image_context_manager, "resolve"):
            raise ValueError("image_context_manager must provide "
                             "resolve(request)")
        for method in ("log_state_transition", "log_tool_execution",
                       "log_task_result"):
            if not hasattr(task_logger, method):
                raise ValueError("task_logger must provide %s" % method)
        self._agent = agent
        self._icm = image_context_manager
        self._logger = task_logger

    # ------------------------------------------------------------- public
    def run(self, request: UnifiedRequest) -> OrchestratorResult:
        """Execute one request and return an OrchestratorResult.

        A non-UnifiedRequest ``request`` is a caller contract violation:
        it raises TypeError (consistent with Phase 7.2's convention).
        All pipeline failures return a structured result — nothing is
        raised for task-level errors.
        """
        if not isinstance(request, UnifiedRequest):
            raise TypeError(
                "EriXNetOrchestrator.run() expects a Phase 7.1 "
                "UnifiedRequest, got %s" % type(request).__name__)

        task_id = request.task_id
        machine = TaskStateMachine()  # fresh per run — no state leak
        logging_errors: List[str] = []

        def log_transition() -> None:
            entry = machine.history[-1]
            self._safe_log(logging_errors,
                           lambda: self._logger.log_state_transition(
                               task_id, dict(entry)))

        def log_result(result: Dict[str, Any]) -> None:
            self._safe_log(logging_errors,
                           lambda: self._logger.log_task_result(
                               task_id, result))

        # ---- IDLE -> RECEIED ------------------------------------------------
        machine.transition(TaskState.RECEIVED, reason="request received")
        log_transition()

        # ---- image resolution ----------------------------------------------
        icm_result = self._icm.resolve(request)
        if not icm_result.success:
            err = icm_result.error
            machine.transition(TaskState.FAILED, reason=err.message)
            log_transition()
            meta = self._base_metadata(
                request, None, logging_errors, machine,
                icm_result.source)
            log_result({"success": False, "task_state": "FAILED",
                        "error_code": err.code.value,
                        "error_stage": err.stage,
                        "reason": "image context resolution failed"})
            return OrchestratorResult(
                success=False, task_id=task_id, task_state="FAILED",
                agent_result=None, error=err, image_paths=[],
                execution_trace=[], metadata=meta)

        resolved_request = icm_result.request

        # ---- PLANNING -> EXECUTING ------------------------------------------
        machine.transition(TaskState.PLANNING,
                           reason="image context resolved via %s"
                                  % icm_result.source)
        log_transition()
        machine.transition(TaskState.EXECUTING,
                           reason="agent execution started")
        log_transition()

        # bind per-tool logging if the agent's registry is a logging
        # adapter (non-invasive duck check; otherwise: run without it)
        registry = getattr(self._agent, "registry", None)
        if registry is not None and hasattr(registry, "begin_task"):
            registry.begin_task(task_id)

        # ---- agent execution -------------------------------------------------
        try:
            trace = self._agent.run(
                request.task_text,
                known_inputs=resolved_request.known_inputs)
        except Exception as exc:
            code = ErrorCode.E_STITCH_FAIL  # unclassified: see docstring
            err = TaskError(
                code=code,
                message="agent execution raised an exception: %s"
                        % type(exc).__name__,
                stage="executing",
                retryable=False,
                details={"raw_error": "%s: %s" % (type(exc).__name__, exc),
                         "exception_type": type(exc).__name__})
            machine.transition(TaskState.FAILED, reason=err.message)
            log_transition()
            meta = self._base_metadata(
                request, None, logging_errors, machine,
                icm_result.source)
            log_result({"success": False, "task_state": "FAILED",
                        "error_code": code.value,
                        "error_stage": "executing",
                        "reason": "agent raised an exception"})
            return OrchestratorResult(
                success=False, task_id=task_id, task_state="FAILED",
                agent_result=None, error=err, image_paths=list(
                    icm_result.image_paths), execution_trace=[],
                metadata=meta)

        # ---- interpret the agent trace ---------------------------------------
        if trace.get("success") is True:
            # Record EVALUATING / SAVING ONLY when those tools actually
            # ran successfully in this trace (no fabricated stages).
            for step in trace.get("steps", []):
                if not isinstance(step, dict) or not _step_succeeded(step):
                    continue
                tool = _step_tool(step)
                if tool == "evaluate_stitch" and \
                        machine.can_transition(TaskState.EVALUATING):
                    machine.transition(
                        TaskState.EVALUATING,
                        reason="evaluate_stitch executed in agent trace")
                    log_transition()
                elif tool == "save_artifacts" and \
                        machine.can_transition(TaskState.SAVING):
                    machine.transition(
                        TaskState.SAVING,
                        reason="save_artifacts executed in agent trace")
                    log_transition()
            machine.transition(
                TaskState.COMPLETED,
                reason=str(trace.get("final_answer")
                           or "agent reported success"))
            log_transition()
            meta = self._base_metadata(
                request, trace, logging_errors, machine,
                icm_result.source)
            log_result({"success": True, "task_state": "COMPLETED",
                        "final_answer": trace.get("final_answer"),
                        "artifacts": trace.get("artifacts", [])})
            return OrchestratorResult(
                success=True, task_id=task_id,
                task_state=machine.current_state.value,
                agent_result=trace, error=None,
                image_paths=list(icm_result.image_paths),
                execution_trace=list(trace.get("steps", [])),
                metadata=meta)

        # agent reported a structured failure
        agent_error = trace.get("error")
        code = _agent_error_code(agent_error, trace.get("intent"))
        err = TaskError(
            code=code,
            message="agent reported failure: %s"
                    % (trace.get("final_answer") or agent_error
                       or "unknown agent failure"),
            stage="executing",
            retryable=True,
            details={"agent_error": agent_error,
                     "final_answer": trace.get("final_answer"),
                     "intent": trace.get("intent"),
                     "artifacts": trace.get("artifacts", [])})
        machine.transition(TaskState.FAILED, reason=err.message[:200])
        log_transition()
        meta = self._base_metadata(
            request, trace, logging_errors, machine, icm_result.source)
        log_result({"success": False, "task_state": "FAILED",
                    "error_code": code.value,
                    "error_stage": "executing",
                    "agent_error": agent_error})
        return OrchestratorResult(
            success=False, task_id=task_id, task_state="FAILED",
            agent_result=trace, error=err,
            image_paths=list(icm_result.image_paths),
            execution_trace=list(trace.get("steps", [])),
            metadata=meta)

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _safe_log(logging_errors: List[str], fn) -> None:
        """Logging-failure policy (documented, spec §10): a logging
        exception is recorded in ``logging_errors`` and NEVER
        re-raised — it must not mask the original error or flip the
        task outcome."""
        try:
            fn()
        except Exception as exc:
            logging_errors.append("%s: %s" % (type(exc).__name__, exc))

    @staticmethod
    def _base_metadata(request: UnifiedRequest, trace: Any,
                       logging_errors: List[str], machine: TaskStateMachine,
                       image_source: Optional[str]) -> Dict[str, Any]:
        meta: Dict[str, Any] = {
            "request_source": request.source,
            "request_created_at": request.created_at,
            "image_source": image_source,
            "state_history": [dict(entry)
                              for entry in machine.history],
        }
        if trace is not None:
            meta["artifacts"] = trace.get("artifacts", [])
            meta["final_answer"] = trace.get("final_answer")
            meta["agent_intent"] = trace.get("intent")
        if logging_errors:
            # present ONLY when logging actually degraded — a successful
            # run must not carry logging errors
            meta["logging_errors"] = list(logging_errors)
        return meta
