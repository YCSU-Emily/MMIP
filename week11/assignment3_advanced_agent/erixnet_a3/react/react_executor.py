"""ReactExecutor — dispatch of the validated LLM choice (IMPLEMENTED,
Stage 2-A Step 4).

Dispatch contract (design §1/§6.2/§8; audit 04; T-E1):
- function  -> ``FunctionRegistry.call`` (real execution, real status)
- skill     -> ``SkillExecutor`` (real subprocess, 300s timeout, real exit)
- ``self_code_generation`` -> return ``CODEGEN_PENDING_RESULT`` ONLY.
  Phase 1 boundary: NO code is generated, NO code is executed, no sandbox,
  no codegen executor (Part D.6–D.9). This branch is the single injection
  point for the Phase 2 CodeGen phase (design §6.2).
- ``None`` (finish) -> handled by the agent loop, NOT the executor.
  Calling ``execute`` with ``chosen=None`` is a contract violation and
  raises ``ValueError`` (safe failure; nothing is dispatched).

Safety (design §8):
- The executor dispatches EXACTLY ONCE: it never retries, never substitutes
  a tool, never alters the LLM's choice, and never consults the LLM.
- It accepts only already-validated decisions (parser/DecisionValidator
  upstream): ``chosen`` must be one of the 14 candidate ids (or codegen)
  and ``args`` a JSON object. Anything else is a SAFE FAILURE — an error
  outcome is returned and NOTHING is executed.
- Unresolved ``$`` parameter references are refused (the engine computes
  ``args_resolved``; the executor never re-resolves and never forwards a
  raw reference to a tool).
- Real failures (function ``status=error``/refused/hardware, skill
  ``exit!=0``/timeout/exception text) are reported VERBATIM in the outcome
  so the agent loop can feed them into ``last_observation`` +
  ``state.last_error`` for the next LLM round (design §8: the LLM sees the
  real error and re-decides; no automatic retry).

Outcome dict (feeds the record ``outcome`` + the next-round observation):
    {
      "status": "success" | "error" | "aborted" | "environment_limited",
      # ^ Frozen-Schema outcome.status enum (docs/decision_record_schema.json)
      "summary": str,          # human/LLM-readable one-line outcome
      "candidate": str,        # the dispatched candidate id
      "detail": dict,          # raw tool result (function rec / skill rec)
      "error": str | None,     # real error/exception text (verbatim)
      "duration_s": float|None,# measured dispatch duration
      "artifacts": [str],      # optional (e.g. save_artifacts saved_files)
    }

``CODEGEN_PENDING_RESULT`` is a FROZEN contract constant (design §6.2):
the round record gets ``outcome.status = "aborted"`` with the
CODEGEN_PENDING summary; the task summary gets ``termination =
"codegen_pending"``. The executor returns the constant AS-IS.

Status: Stage 2-A Step 4 — implemented.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from erixnet_a3.function_registry import FunctionRegistry
    from erixnet_a3.agent_controller import SkillExecutor

#: Frozen Phase 1 boundary constant (design §6.2). Do not change.
CODEGEN_PENDING_RESULT: dict[str, str] = {
    "status": "codegen_pending",
    "deferred_to": "codegen_phase",
}

#: The 14th candidate (SELF_WRITE_CODE in user-facing language).
CODEGEN_ID = "self_code_generation"

#: FunctionRegistry.call status -> Frozen-Schema outcome.status mapping.
_FUNCTION_STATUS_MAP = {
    "ok": "success",
    "error": "error",
    "refused": "aborted",              # policy refusal (e.g. no consent)
    "HARDWARE_UNAVAILABLE": "environment_limited",
}

#: SkillExecutor rec status -> Frozen-Schema outcome.status mapping.
_SKILL_STATUS_MAP = {
    "ok": "success",
    "skill_error": "error",            # structured skill failure
    "harness_error": "error",          # timeout / unknown param / no JSON
}


class ReactExecutor:
    """Validates-free dispatch of an already-validated choice (Step 4).

    Single dispatch, no retry, no substitution, no choice alteration
    (design §8). All inputs must have passed the parser + DecisionValidator
    chain upstream; this class only executes and reports.
    """

    def __init__(
        self,
        function_registry: "FunctionRegistry",
        skill_executor: "SkillExecutor",
        assets: dict[str, Any],
    ) -> None:
        self.function_registry = function_registry
        self.skill_executor = skill_executor
        self.assets = assets

    # ------------------------------------------------------------------ main
    def execute(
        self, chosen: str | None, args: dict[str, Any], state: dict
    ) -> dict[str, Any]:
        """Execute one validated choice; return the REAL outcome dict.

        ``state`` is accepted for interface completeness (read-only context;
        parameter resolution already happened in the engine). The executor
        never writes to state.
        """
        if chosen is None:
            # finish is owned by the agent loop, not the executor (design §6.2)
            raise ValueError(
                "chosen=None (finish) is handled by the agent loop, "
                "not the executor"
            )
        if not isinstance(chosen, str):
            return self._refused(
                str(chosen),
                f"chosen must be a candidate id string, got "
                f"{type(chosen).__name__}",
            )
        # Phase 1 boundary: SELF_WRITE_CODE is NEVER executed here.
        if chosen == CODEGEN_ID:
            return dict(CODEGEN_PENDING_RESULT)
        if not isinstance(args, dict):
            return self._refused(
                chosen, f"args must be a JSON object, got {type(args).__name__}"
            )
        # Raw "$" references must already be resolved by the engine
        # (args_resolved). Refuse to forward an unresolved reference.
        unresolved = [
            f"{k!r}: {v!r}"
            for k, v in args.items()
            if isinstance(v, str) and v.startswith("$")
        ]
        if unresolved:
            return self._refused(
                chosen,
                "unresolved parameter reference(s) "
                + ", ".join(unresolved)
                + " (args must be engine-resolved)",
            )
        t0 = time.time()
        detail = self._dispatch(chosen, args)
        return self._outcome(chosen, detail, round(time.time() - t0, 4))

    # -------------------------------------------------------------- dispatch
    def _dispatch(self, chosen: str, args: dict[str, Any]) -> dict[str, Any]:
        """Look up the execution target and dispatch EXACTLY ONCE.

        Returns the raw tool result: a ``FunctionRegistry.call`` rec for
        functions, a ``SkillExecutor.execute`` rec for skills. Unknown
        candidate ids are refused here (defense in depth — R1 upstream
        already rejected them).
        """
        if chosen in self.function_registry.list_ids():
            return self.function_registry.call(chosen, dict(args))
        try:
            skill_names = self.skill_executor.registry.names()
        except AttributeError:
            skill_names = []
        if chosen in skill_names:
            return self.skill_executor.execute(chosen, dict(args))
        return {
            "status": "refused",
            "error": (
                f"unknown candidate {chosen!r}: not a registered function "
                f"({self.function_registry.list_ids()}) or skill "
                f"({skill_names}); execution refused, nothing dispatched"
            ),
            "function_id": chosen,
            "result": None,
        }

    # --------------------------------------------------------------- outcome
    def _outcome(
        self, chosen: str, detail: dict[str, Any], duration_s: float | None
    ) -> dict[str, Any]:
        """Normalize a raw tool rec into the real outcome dict.

        Real statuses and real error text are preserved VERBATIM (design
        §8): the next LLM round must see exactly what happened.
        """
        status_raw = detail.get("status")
        if status_raw in _FUNCTION_STATUS_MAP:
            outcome_status = _FUNCTION_STATUS_MAP[status_raw]
        elif status_raw in _SKILL_STATUS_MAP:
            outcome_status = _SKILL_STATUS_MAP[status_raw]
        else:
            outcome_status = "error"
        error_text = detail.get("error")
        if error_text is None and outcome_status == "error":
            # e.g. skill exit!=0 without structured error text
            error_text = detail.get("stderr") or (
                f"{chosen} failed (status={status_raw}, "
                f"exit_code={detail.get('exit_code')!r})"
            )
        summary = self._summary(chosen, outcome_status, detail, error_text)
        outcome: dict[str, Any] = {
            "status": outcome_status,
            "summary": summary,
            "candidate": chosen,
            "detail": detail,
            "error": error_text if outcome_status != "success" else None,
            "duration_s": detail.get("duration_s", duration_s),
        }
        artifacts = detail.get("result", {})
        if isinstance(artifacts, dict):
            saved = artifacts.get("saved_files")
            if isinstance(saved, list) and all(
                isinstance(x, str) for x in saved
            ):
                outcome["artifacts"] = list(saved)
        return outcome

    @staticmethod
    def _summary(
        chosen: str,
        outcome_status: str,
        detail: dict[str, Any],
        error_text: str | None,
    ) -> str:
        raw = detail.get("status")
        if outcome_status == "success":
            return f"{chosen}: success (tool status={raw})"
        if outcome_status == "aborted":
            return f"{chosen}: aborted — {error_text or raw}"
        if outcome_status == "environment_limited":
            return f"{chosen}: environment_limited — {error_text or raw}"
        return f"{chosen}: error — {error_text or raw}"

    def _refused(self, chosen: Any, why: str) -> dict[str, Any]:
        """Safe failure: nothing dispatched, structured aborted outcome.

        Invariant: outcome ``status="aborted"`` iff NO tool execution took
        place (refusal/malformed decision); ``error``/``environment_limited``
        mean an execution was attempted and failed.
        """
        return {
            "status": "aborted",
            "summary": f"{chosen!s}: refused — {why}",
            "candidate": str(chosen),
            "detail": {"status": "refused", "error": why, "result": None},
            "error": why,
            "duration_s": None,
        }
