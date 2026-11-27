"""AdvancedAgent — ReAct main loop + official facade (IMPLEMENTED,
Stage 2-A Step 5).

Contract (design §0/§1/§8; audit 04; T-E1):
- ``AdvancedAgent`` receives the LLM client by INJECTION (never constructs
  ``LocalLLMClient`` internally) so unit tests run fully offline with
  ``ScriptedLLMClient`` (same ``chat()`` duck type).
- Loop per round: Matcher -> PromptAssembler (C1 self-check) -> LLM
  decision (<= 3 calls/round: 1 + <= 2 repairs, verbatim error feedback)
  -> RecordBuilder -> Validator (jsonschema + R1–R4) -> ReactExecutor ->
  Observation -> DecisionLogger. A round whose 3 attempts all fail aborts
  the task immediately (``llm_invalid_exhausted``) — no cross-round buffer.
- Stopping (design §8): finish (chosen=null) / max_rounds=12 /
  llm_invalid_exhausted / budget_exhausted (40 calls/task; driver health
  check NOT counted, audit 04 T-D1) / codegen_pending.

Trust boundary (design §1/§7.1; Step 4 trust boundary verification):
- The LLM's RAW output enters ONLY ``parse_llm_content`` (parser).
- A parsed decision becomes executable ONLY through
  ``RecordBuilder.build`` (matcher rows are the sole candidate source,
  T-B1) followed by ``DecisionValidator.validate`` (jsonschema -> R1 ->
  R2 -> R3 -> R4, order == ``VALIDATION_CHAIN``).
- ``ReactExecutor.execute`` is called ONLY with a record whose validation
  returned ``(True, [])``; it receives ``decision.args_resolved`` (engine
  computed), NEVER raw LLM content, NEVER LLM-self-reported scores.
- Validator failures => the round gets no dispatch at all (zero executor
  calls); the verbatim failure text goes to the task summary ``error_log``
  (decision §7.1/§8: error text is preserved for the record, fed back as
  repair feedback, and logged).
- ``chosen=None`` (finish) is handled by the LOOP, never by the executor.
- Execution failures are reported as real observations (verbatim error in
  ``state.last_error`` / ``last_observation``) for the next round; the
  loop never retries, never substitutes a tool, never fakes success.

Status: Stage 2-A Step 5 — implemented (``run``); Stage 2-B —
``run_react_task`` facade wiring (official entry, Q10).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from ..agent_controller import LocalLLMClient, SkillExecutor
from ..function_registry import get_registry
from ..skill_registry import SkillRegistry
from .capability_matcher import CapabilityMatcher
from .decision_logger import (
    CODEGEN_ID,
    DecisionLogger,
    DecisionValidator,
    PromptAssemblyError,
    PromptAssembler,
    RecordBuilder,
    RecordBuildError,
    TZ_CST,
    parse_llm_content,
)
from .react_executor import ReactExecutor

#: Task termination reasons (design §8 / §0). Canonical set.
TERMINATIONS: tuple[str, ...] = (
    "finished",
    "max_rounds",
    "llm_invalid_exhausted",
    "budget_exhausted",
    "codegen_pending",
)


@dataclass(frozen=True)
class ReactConfig:
    """Fixed parameters (design §0 parameter table; approved values)."""

    max_rounds: int = 12          # Q1 / design §0
    calls_per_round_max: int = 3  # 1 decision + <= 2 repairs (design §0)
    llm_budget_per_task: int = 40  # Q13
    skill_timeout_s: int = 300    # existing SKILL_TIMEOUT_S


@dataclass(frozen=True)
class TaskResult:
    """Outcome of one run_react_task call."""

    task_id: str
    termination: str  # one of TERMINATIONS
    rounds: int
    llm_calls: int
    summary_path: str | None


#: Schema-valid placeholder outcome used for the PRE-EXECUTION validation
#: pass (design §7.1: validation precedes execution). The record written
#: to JSONL always carries the REAL post-execution outcome.
_PLACEHOLDER_OUTCOME: dict[str, Any] = {
    "status": "aborted",
    "summary": "execution pending (pre-execution validation)",
}

#: Design §6.2: the round record of a CODEGEN_PENDING round carries exactly
#: this outcome (status "aborted" — the Phase 1 boundary constant).
CODEGEN_ROUND_OUTCOME: dict[str, str] = {
    "status": "aborted",
    "summary": (
        "CODEGEN_PENDING: self_code_generation chosen; code generation & "
        "execution deferred to CodeGen phase (not performed)"
    ),
}

#: Verbatim error feedback template for repair attempts (design §8:
#: "錯誤原文回灌"). The engine error text is inserted verbatim.
_REPAIR_TMPL: str = (
    "\n\n[REPAIR — previous attempt was REJECTED by the engine]\n"
    "Engine error (verbatim):\n{err}\n"
    "Re-emit the corrected JSON decision object now."
)


class AdvancedAgent:
    """ReAct 14-candidate main loop. LLM injected (T-E1). Step 5."""

    def __init__(
        self,
        llm: Any,  # LocalLLMClient | ScriptedLLMClient (duck type: chat())
        assets: dict[str, Any],
        out_dir: Any,
        config: ReactConfig | None = None,
    ) -> None:
        self.llm = llm
        self.assets = assets
        self.out_dir = out_dir
        self.config = config or ReactConfig()
        self._llm_calls = 0

    # ------------------------------------------------------- builder hooks
    # Private construction hooks (dependency-injection points for tests).
    # Defaults build the REAL shared components; the public interface
    # (constructor + run) is unchanged from the Step 1 contract.
    def _build_function_registry(self):
        return get_registry()

    def _build_skill_registry(self):
        return SkillRegistry()

    def _build_skill_executor(self, skill_registry) -> SkillExecutor:
        return SkillExecutor(skill_registry, timeout=self.config.skill_timeout_s)

    def _build_matcher(
        self, task: str, state: dict, function_registry, skill_registry
    ) -> CapabilityMatcher:
        return CapabilityMatcher(task, state, function_registry, skill_registry)

    # ---------------------------------------------------------------- main
    def run(self, task: str) -> TaskResult:
        """Run the ReAct loop for one task; return a traceable TaskResult.

        All writes go to ``out_dir`` only (decisions/<task_id>.jsonl +
        <task_id>_summary.json) — never to evidence/ (design §9/§12).
        """
        cfg = self.config
        task_id = "react_" + datetime.now(TZ_CST).strftime("%Y%m%dT%H%M%S")
        out_dir = Path(self.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        function_registry = self._build_function_registry()
        skill_registry = self._build_skill_registry()
        skill_executor = self._build_skill_executor(skill_registry)
        executor = ReactExecutor(
            function_registry, skill_executor, dict(self.assets or {})
        )
        assembler = PromptAssembler()
        builder = RecordBuilder()
        validator = DecisionValidator()
        logger = DecisionLogger(out_dir, task_id)

        # Working state: top-level keys (the matcher's G2/G4/G5 read these
        # directly) PLUS the record-schema view ("known" + last_observation,
        # required by docs/decision_record_schema.json; design §3.2: $refs
        # resolve against state["known"] first, then top-level state keys).
        assets = dict(self.assets or {})
        state: dict[str, Any] = {
            **assets,
            "known": dict(assets),
            "last_observation": None,
            "last_error": None,
        }

        rounds_log: list[dict[str, Any]] = []
        error_log: list[str] = []
        termination: str | None = None
        rounds_done = 0

        for round_no in range(1, cfg.max_rounds + 1):
            rounds_done = round_no

            # 1) Matcher (deterministic, authoritative — T-B1 source).
            rows = self._build_matcher(
                task, state, function_registry, skill_registry
            ).match()

            # 2) Prompt (C1 self-check, fail-closed: LLM NOT called).
            try:
                prompt = assembler.assemble(task, state, rows)
            except PromptAssemblyError as e:
                error_log.append(
                    f"round {round_no}: prompt assembly failed (C1 "
                    f"fail-closed): {e}"
                )
                # Documented mapping: C1 failure is a non-LLM round abort;
                # the canonical TERMINATIONS set has no prompt-specific
                # value, so it is reported as llm_invalid_exhausted with
                # the verbatim error in error_log (0 LLM calls occurred).
                termination = "llm_invalid_exhausted"
                break

            # 3) LLM decision: <= calls_per_round_max attempts per round,
            #    verbatim error feedback on repair (design §8).
            record: dict[str, Any] | None = None
            last_err: str | None = None
            for attempt in range(1, cfg.calls_per_round_max + 1):
                if self._llm_calls >= cfg.llm_budget_per_task:
                    error_log.append(
                        f"round {round_no} attempt {attempt}: global LLM "
                        f"budget exhausted ({cfg.llm_budget_per_task} "
                        f"calls/task)"
                    )
                    termination = "budget_exhausted"
                    break
                if attempt == 1:
                    call_prompt = prompt
                else:
                    call_prompt = _REPAIR_TMPL.format(err=last_err or "n/a")
                    call_prompt = prompt + call_prompt
                resp = self.llm.chat([{"role": "user", "content": call_prompt}])
                self._llm_calls += 1
                # 3a) transport-level failure (structured, never swallowed)
                if not isinstance(resp, dict) or not resp.get("ok"):
                    err = (
                        resp.get("error") if isinstance(resp, dict)
                        else f"unexpected response type {type(resp).__name__}"
                    )
                    last_err = f"LLM transport error: {err}"
                    continue
                # 3b) raw output -> PARSER ONLY (trust boundary step 1)
                raw = resp.get("content") or ""
                parsed, perr = parse_llm_content(raw)
                if perr is not None or parsed is None:
                    last_err = f"parse failed: {perr or 'parse returned no dict'}"
                    continue
                # 3c) record build (matcher rows are the ONLY candidate
                #     source; $refs resolved by the ENGINE here)
                try:
                    candidate_record = builder.build(
                        task_id, round_no,
                        {"original": task}, state, rows,
                        parsed, raw,
                        dict(_PLACEHOLDER_OUTCOME),
                    )
                except RecordBuildError as e:
                    last_err = f"record build failed: {e}"
                    continue
                # 3d) VALIDATION CHAIN (jsonschema -> R1 -> R2 -> R3 -> R4)
                ok, failures = validator.validate(candidate_record)
                if not ok:
                    last_err = "validator rejected: " + "; ".join(failures)
                    continue
                # TRUST BOUNDARY: ``record`` is bound ONLY after validation
                # passes. A built-but-rejected record can never reach the
                # executor (Step 5 authorization §三.3).
                record = candidate_record
                break  # validated record ready

            if termination is not None:
                break
            if record is None:
                # All attempts in this round failed (design §8: abort
                # immediately — no cross-round buffer).
                error_log.append(
                    f"round {round_no}: all {cfg.calls_per_round_max} "
                    f"attempts failed; last error (verbatim): {last_err}"
                )
                termination = "llm_invalid_exhausted"
                break

            chosen = record["decision"]["chosen"]

            # 4) finish (chosen=null) — handled by the LOOP, never by the
            #    executor (design §6.2/§8).
            if chosen is None:
                final_answer = record["decision"]["args"].get("final_answer")
                reason = record["decision"].get("decision_reason") or ""
                outcome: dict[str, Any] = {
                    "status": "success",
                    "summary": f"finish: {final_answer or reason or 'task complete'}",
                }
                record["outcome"] = outcome
                logger.append(record)
                rounds_log.append(
                    {"round": round_no, "chosen": None, "outcome": "finished"}
                )
                termination = "finished"
                break

            # 5) EXECUTION — only a validator-passed decision reaches the
            #    executor (trust boundary step 2). args = engine-resolved.
            outcome = executor.execute(
                chosen, record["decision"]["args_resolved"], state
            )
            if chosen == CODEGEN_ID:
                # Phase 1 boundary (design §6.2): the round record carries
                # the frozen CODEGEN_PENDING outcome; nothing is generated
                # or executed.
                outcome = dict(CODEGEN_ROUND_OUTCOME)
            record["outcome"] = outcome
            logger.append(record)
            rounds_log.append(
                {
                    "round": round_no,
                    "chosen": chosen,
                    "outcome_status": outcome.get("status"),
                    "summary": outcome.get("summary"),
                }
            )
            self._update_state(state, outcome)
            if chosen == CODEGEN_ID:
                termination = "codegen_pending"
                break
            # Real success/error/aborted/environment_limited all become the
            # next round's observation (design §8: the LLM sees the real
            # result and re-decides; no retry, no substitution).

        if termination is None:
            termination = "max_rounds"

        summary_path = out_dir / f"{task_id}_summary.json"
        summary = {
            "task_id": task_id,
            "task": task,
            "termination": termination,
            "rounds": rounds_done,
            "llm_calls": self._llm_calls,
            "config": asdict(cfg),
            "rounds_log": rounds_log,
            "error_log": error_log,
            "decisions_file": str(logger.path),
            "finished_at": datetime.now(TZ_CST).isoformat(timespec="seconds"),
        }
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return TaskResult(
            task_id=task_id,
            termination=termination,
            rounds=rounds_done,
            llm_calls=self._llm_calls,
            summary_path=str(summary_path),
        )

    @staticmethod
    def _update_state(state: dict[str, Any], outcome: dict[str, Any]) -> None:
        """Feed a REAL outcome into the next round's state (design §8/§9.5).

        ``last_observation`` (schema: string|null) gets the outcome summary;
        ``last_error`` (extra key, schema allows it) gets the verbatim error;
        the tool's real ``detail.result`` and artifacts accumulate in
        ``state.known`` (design §9.5: state.known 新增、last_observation
        更新). Both the top-level and ``known`` views stay in sync so the
        matcher (top-level readers) and the record schema (known view) see
        the same facts.
        """
        state["last_observation"] = outcome.get("summary")
        state["last_error"] = outcome.get("error")
        detail = outcome.get("detail") or {}
        result = detail.get("result")
        if result is not None:
            state["known"]["last_result"] = result
        artifacts = outcome.get("artifacts")
        if artifacts:
            merged = list(state["known"].get("artifacts", [])) + list(artifacts)
            state["known"]["artifacts"] = merged
            state["artifacts"] = merged


def run_react_task(
    task: str, assets: dict[str, Any], llm_cfg: dict[str, Any]
) -> TaskResult:
    """Official public facade (Q10; design §1) — Stage 2-B wiring.

    Bridges the injected-LLM contract (T-E1) to real runs: builds the
    ``LocalLLMClient`` from ``llm_cfg`` and hands it to ``AdvancedAgent``.
    The ``AdvancedAgent`` class itself still NEVER constructs an LLM
    client (unit tests remain fully offline via ``ScriptedLLMClient``).

    ``llm_cfg`` keys (all optional; defaults from
    ``erixnet_a3.agent_controller``):
      - LLM client parameters (``LocalLLMClient`` kwargs): ``base_url``,
        ``model_id``, ``max_tokens``, ``temperature``, ``timeout``
      - ``out_dir`` (str | Path; default ``"output"``): where
        ``decisions/<task_id>.jsonl`` + ``<task_id>_summary.json`` are
        written (design §9: writes go to out_dir only, never evidence/).

    Only the keys above are consumed; anything else is ignored. No
    credentials are read, stored, or echoed by this facade.
    """
    cfg = dict(llm_cfg or {})
    out_dir = cfg.pop("out_dir", "output")
    client = LocalLLMClient(
        **{
            k: v
            for k, v in cfg.items()
            if k in {"base_url", "model_id", "max_tokens", "temperature", "timeout"}
        }
    )
    agent = AdvancedAgent(client, dict(assets or {}), out_dir)
    return agent.run(task)
