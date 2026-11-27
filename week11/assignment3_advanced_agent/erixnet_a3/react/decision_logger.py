"""Decision logging: prompt assembly, record building, validation, JSONL
(IMPLEMENTED, Stage 2-A Step 3 — LLM Decision Parser).

Pipeline (design §3/§7.1; audit 02 §2):

    LLM message.content (raw text, preserved verbatim)
        -> parse_llm_content()           # JSON parse failure -> invalid round
        -> RecordBuilder.build()         # T-B1: matcher-only candidate source
        -> DecisionValidator.validate()  # jsonschema -> R1 -> R2 -> R3 -> R4
        -> DecisionLogger.append()       # one validated JSONL line + fsync (T-B2)

Contract (design §5 C1–C7, §7; audit 02 with T-B1/T-B2):

- PromptAssembler (C1): assembles the 14-candidate table + state + protocol;
  PRE-SEND self-check that all 14 candidate ids are present as distinct
  candidate blocks; count != 14 -> fail-closed (round aborts, LLM NOT called).
- RecordBuilder (T-B1 source isolation): builds the formal record from
  MATCHER output (candidates) + LLM decision fields (verbatim) + engine
  fields. The build signature takes NO LLM-provided candidate data.
- DecisionValidator (§7.1 chain, fixed order):
    jsonschema (Draft7, original frozen file) -> R1 -> R2 -> R3 -> R4
  R2 for chosen == self_code_generation: (a) max(final[13]) <= 2,
  (b) structure (self_code_justification / self_code_gap fields),
  (c) final["self_code_generation"] >= 3 — all asserted against the
  AUTHORITATIVE matcher output of that round (design §6).
- DecisionLogger (T-B2): per-task JSONL, append-only, one validated line
  per write() + flush() + fsync(); validation failure -> nothing written.

Responsibility boundaries (design §1; Step 3 authorization):
- The PARSER parses LLM output and enforces the schema + R1–R4 record rules.
- Candidate scores/gates/runtime_status are AUTHORITATIVE output of the
  CapabilityMatcher (Step 2). The parser NEVER accepts LLM-self-reported
  scores and NEVER rewrites matcher rows (T-B1/T-B2).
- The FROZEN schema ``docs/decision_record_schema.json`` is read from the
  original file every validation; no hand-written copy exists.
- ``raw_llm_content`` (full verbatim message.content) is stored at the record
  root; parsed content alone is never the only copy.

Fence policy: the design does not forbid Markdown fences, so parsing is
two-stage — (1) direct JSON parse of message.content; (2) recovery of a
```json ...``` fenced object. Both fail -> invalid round. In every case the
raw text is preserved verbatim by the engine (``raw_llm_content``).

Status: Stage 2-A Step 3 — implemented.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from jsonschema import Draft7Validator

from .capability_matcher import CANDIDATE_IDS, CandidateScore

#: Fixed validation-chain order (design §7.1). Never reorder.
VALIDATION_CHAIN: tuple[str, ...] = ("jsonschema", "R1", "R2", "R3", "R4")

#: Frozen schema location (read-only; never copied or edited).
SCHEMA_PATH = (
    Path(__file__).resolve().parents[2] / "docs" / "decision_record_schema.json"
)

#: The 14th candidate (SELF_WRITE_CODE in user-facing language).
CODEGEN_ID = "self_code_generation"

#: Design §6 (R2b/R3) minimum string lengths.
JUSTIFICATION_MIN_LEN = 10
GAP_CAPABILITY_MIN_LEN = 5
GAP_STATEMENT_MIN_LEN = 10
APPLICABILITY_MIN_LEN = 5
UNAVAILABLE_REASON_MIN_LEN = 5

#: Design §3.2 timestamp timezone (CST +08:00).
TZ_CST = timezone(timedelta(hours=8))

#: R2 thresholds (design §6 / Option B).
CODEGEN_MIN_FINAL = 3
R2A_EXISTING_MAX_FINAL = 2

_FENCE_RE = re.compile(r"```(?:json)?\s*(.+?)\s*```", re.DOTALL)


class PromptAssemblyError(ValueError):
    """C1 pre-send self-check failed (fail-closed: LLM is never called)."""


class RecordBuildError(ValueError):
    """Record construction failed (invalid round; error text feeds repair)."""


def parse_llm_content(raw: str) -> tuple[dict | None, str | None]:
    """Parse LLM ``message.content`` into a decision dict.

    Returns ``(parsed, None)`` on success or ``(None, error)`` on failure.
    Never raises. Order: (1) direct JSON object parse; (2) extraction of a
    ```json fenced object (documented LLM-formatting recovery); (3) failure.
    The raw text is always preserved separately by the engine.
    """
    if not isinstance(raw, str) or not raw.strip():
        return None, "empty LLM content"
    text = raw.strip()
    attempts = [text]
    m = _FENCE_RE.search(text)
    if m:
        inner = m.group(1)
        start, end = inner.find("{"), inner.rfind("}")
        if 0 <= start < end:
            attempts.append(inner[start : end + 1])
    last_err = "LLM output is not a JSON object"
    for cand in attempts:
        try:
            obj = json.loads(cand)
        except (json.JSONDecodeError, ValueError) as e:
            last_err = f"JSON parse failed: {e}"
            continue
        if isinstance(obj, dict):
            return obj, None
    return None, last_err


def resolve_args(args: Any, state: dict[str, Any]) -> tuple[dict, str | None]:
    """Compute ``decision.args_resolved`` (design §3.2; engine-computed).

    A string value starting with ``$`` is a state reference: ``$key``
    resolves against ``state["known"]`` first, then top-level state keys.
    Any other value passes through as a literal. Unresolvable reference ->
    ``(empty, error)`` (parse failure = invalid round, not written to disk).
    """
    if not isinstance(args, dict):
        return {}, f"args is not a JSON object: {type(args).__name__}"
    known = (state or {}).get("known") or {}
    resolved: dict[str, Any] = {}
    for key, value in args.items():
        if isinstance(value, str) and value.startswith("$"):
            ref = value[1:]
            if ref in known:
                resolved[key] = known[ref]
            elif ref in (state or {}):
                resolved[key] = state[ref]
            else:
                return {}, f"unresolvable $ref {value!r} (key not in state)"
        else:
            resolved[key] = value
    return resolved, None


class PromptAssembler:
    """14-candidate prompt assembly + pre-send self-check (C1, fail-closed).

    C1 (audit 02 §3 / design §3.6): before returning, the assembled prompt
    is self-checked — all 14 candidate ids must appear as their own
    candidate block. Failure raises (fail-closed); the LLM is never called
    with an incomplete prompt.
    """

    def assemble(
        self, task: str, state: dict, candidates: "list[CandidateScore]"
    ) -> str:
        if len(candidates) != len(CANDIDATE_IDS):
            raise PromptAssemblyError(
                f"expected {len(CANDIDATE_IDS)} candidates, got {len(candidates)}"
            )
        lines: list[str] = [
            "[ERIXNET ReAct protocol — round decision]",
            "You MUST reply with ONE JSON object and nothing else.",
            "Objective candidate scores below come from the CapabilityMatcher",
            "(authoritative). Do NOT re-score, do NOT add or remove candidates.",
            "If no candidate can finish the subgoal and self_code_generation is",
            "not eligible, set chosen=null (finish) and explain in decision_reason.",
            "",
            "[TASK]",
            task,
            "",
            "[STATE]",
            json.dumps(state, ensure_ascii=False, indent=2),
            "",
            "[CANDIDATES (14, objective data — do not modify)]",
        ]
        for i, c in enumerate(candidates, start=1):
            lines.append(
                f"{i}. [{c.id}] type={c.type} verified={c.verified} "
                f"base={c.base} gates={c.gates} final={c.final}"
            )
            lines.append(f"   note: {c.reason}")
            rs = c.runtime_status
            if rs is not None:
                lines.append(
                    f"   runtime: importable={rs.runtime_importable} "
                    f"available={rs.runtime_available}"
                )
        lines += [
            "",
            "[OUTPUT FORMAT — exactly these fields]",
            json.dumps(
                {
                    "subgoal": "<str>",
                    "subgoal_type": "<one of 15 enum values>",
                    "candidate_considerations": [
                        {
                            "id": "<candidate id>",
                            "considered": True,
                            "applicability": "<>=5 chars>",
                            "unavailable_reason": "<>=5 chars or null>",
                        }
                    ],
                    "chosen": "<one of 14 ids or null=finish>",
                    "confidence": "high|medium|low",
                    "args": {},
                    "tie_break": "<str|null>",
                    "self_code_justification": "<str>=10|null",
                    "self_code_gap": {"capability": "<>=5>", "gap_statement": "<>=10>"},
                    "decision_reason": "<<=80 chars>",
                },
                ensure_ascii=False,
                indent=2,
            ),
        ]
        prompt = "\n".join(lines)
        # C1 self-check: 14 unique candidate blocks, one per id.
        present = [
            cid
            for cid in CANDIDATE_IDS
            if re.search(rf"^\d+\. \[{re.escape(cid)}\] ", prompt, re.MULTILINE)
        ]
        if len(present) != len(CANDIDATE_IDS):
            raise PromptAssemblyError(
                "C1 self-check failed: prompt must contain 14 unique candidate "
                f"blocks, found {len(present)} (missing: "
                f"{sorted(set(CANDIDATE_IDS) - set(present))})"
            )
        return prompt


class RecordBuilder:
    """Formal record construction (T-B1: matcher is the only candidate source).

    Candidate frozen fields (base/gates/final/type/verified/reason/
    runtime_status) come ONLY from ``candidates`` — the CapabilityMatcher
    result. Nothing in ``llm_parsed`` may alter them. ``raw_llm_content``
    (full verbatim message.content) is stored at the record root.
    """

    def build(
        self,
        task_id: str,
        round_no: int,
        task: dict,
        state: dict,
        candidates: "list[CandidateScore]",  # MATCHER output only
        llm_parsed: dict[str, Any],
        raw_llm_content: str,
        outcome: dict[str, Any],
    ) -> dict[str, Any]:
        if len(candidates) != len(CANDIDATE_IDS):
            raise RecordBuildError(
                f"expected {len(CANDIDATE_IDS)} matcher rows, got {len(candidates)}"
            )
        cand_rows = [_candidate_row(c) for c in candidates]
        task_block = {
            "original": task.get("original", ""),
            "subgoal": llm_parsed.get("subgoal"),
            "subgoal_type": llm_parsed.get("subgoal_type"),
        }
        decision: dict[str, Any] = {
            "chosen": llm_parsed.get("chosen"),
            "confidence": llm_parsed.get("confidence"),
            "args": llm_parsed.get("args", {}),
        }
        resolved, err = resolve_args(decision["args"], state)
        if err:
            raise RecordBuildError(f"args_resolved: {err}")
        decision["args_resolved"] = resolved
        for key in (
            "tie_break",
            "self_code_justification",
            "self_code_gap",
            "decision_reason",
        ):
            if key in llm_parsed:
                decision[key] = llm_parsed[key]
        record: dict[str, Any] = {
            "task_id": task_id,
            "round": round_no,
            "timestamp": datetime.now(TZ_CST).isoformat(timespec="seconds"),
            "task": task_block,
            "state": state,
            "candidates": cand_rows,
            "decision": decision,
            "outcome": outcome,
        }
        if "candidate_considerations" in llm_parsed:
            record["candidate_considerations"] = llm_parsed[
                "candidate_considerations"
            ]
        record["raw_llm_content"] = raw_llm_content
        return record


def _candidate_row(c: CandidateScore) -> dict[str, Any]:
    """Serialize one authoritative matcher row (asdict; schema + extras)."""
    return asdict(c)


class DecisionValidator:
    """jsonschema + R1–R4 chain (order == VALIDATION_CHAIN, short-circuit).

    Returns ``(passed, failures)``. ``failures`` lists the sub-failures of
    the FIRST failed step (chain order is never skipped). Non-blocking
    anomalies (e.g. R2 non-null justification on a non-codegen choice) are
    recorded in ``self.last_anomalies`` without failing the round.

    Note: the frozen schema declares ``decision.chosen`` as
    ``["string","null"]`` without an enum, so the parser-side R1 step
    additionally enforces ``chosen in 14 ids or null`` (design C5's
    "chosen id validation belongs to the established 14 Candidates").
    """

    def __init__(self, schema_path: Path | None = None) -> None:
        self.schema_path = Path(schema_path) if schema_path else SCHEMA_PATH
        self.last_anomalies: list[str] = []

    def _load_schema(self) -> dict[str, Any]:
        # Always the original frozen file — no hand-written copy.
        return json.loads(self.schema_path.read_text(encoding="utf-8"))

    def validate(self, record: dict[str, Any]) -> tuple[bool, list[str]]:
        """Return (passed, failures); failures name the first failing step."""
        self.last_anomalies = []
        # ① jsonschema (Draft7, original frozen schema file)
        validator = Draft7Validator(self._load_schema())
        errors = sorted(validator.iter_errors(record), key=lambda e: list(e.path))
        if errors:
            return False, [
                "jsonschema: "
                + "; ".join(_fmt_schema_err(e) for e in errors[:5])
            ]
        # ② R1: candidates id set == full 14 (no missing, no duplicates);
        #    chosen in 14 or null (schema enum gap — see class docstring).
        r1 = self._check_r1(record)
        if r1:
            return False, r1
        # ③ R2: self_code_generation admission (a/b/c) or anomaly
        r2 = self._check_r2(record)
        if r2:
            return False, r2
        # ④ R3: 14 one-to-one considered rows
        r3 = self._check_r3(record)
        if r3:
            return False, r3
        # ⑤ R4: chosen not hard-blocked by the matcher
        r4 = self._check_r4(record)
        if r4:
            return False, r4
        return True, []

    def _check_r1(self, record: dict[str, Any]) -> list[str]:
        failures: list[str] = []
        ids = [c.get("id") for c in record.get("candidates", [])]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            failures.append(f"R1: duplicate candidate ids {dupes}")
        missing = sorted(set(CANDIDATE_IDS) - set(ids))
        unexpected = sorted(set(ids) - set(CANDIDATE_IDS))
        if missing or unexpected:
            failures.append(
                "R1: candidate id set != full 14 "
                f"(missing: {missing}, unexpected: {unexpected})"
            )
        chosen = record.get("decision", {}).get("chosen")
        if chosen is not None and chosen not in set(CANDIDATE_IDS):
            failures.append(
                f"R1: chosen {chosen!r} is not one of the 14 candidates "
                "(or null=finish)"
            )
        return failures

    def _check_r2(self, record: dict[str, Any]) -> list[str]:
        decision = record["decision"]
        chosen = decision.get("chosen")
        finals = {c["id"]: c["final"] for c in record["candidates"]}
        if chosen != CODEGEN_ID:
            if decision.get("self_code_justification") is not None:
                self.last_anomalies.append(
                    "R2: self_code_justification non-null while chosen != "
                    "self_code_generation (anomaly, non-blocking)"
                )
            return []
        r2: list[str] = []
        existing = [c for c in record["candidates"] if c["id"] != CODEGEN_ID]
        if max(c["final"] for c in existing) > R2A_EXISTING_MAX_FINAL:
            r2.append(
                "R2a: an existing candidate has final >= 3 (max existing "
                f"final must be <= {R2A_EXISTING_MAX_FINAL})"
            )
        just = decision.get("self_code_justification")
        if not isinstance(just, str) or len(just) < JUSTIFICATION_MIN_LEN:
            r2.append(
                f"R2b: self_code_justification missing or shorter than "
                f"{JUSTIFICATION_MIN_LEN} chars"
            )
        gap = decision.get("self_code_gap")
        if (
            not isinstance(gap, dict)
            or not isinstance(gap.get("capability"), str)
            or len(gap.get("capability", "")) < GAP_CAPABILITY_MIN_LEN
            or not isinstance(gap.get("gap_statement"), str)
            or len(gap.get("gap_statement", "")) < GAP_STATEMENT_MIN_LEN
        ):
            r2.append(
                "R2b: self_code_gap invalid (requires capability >= "
                f"{GAP_CAPABILITY_MIN_LEN} chars and gap_statement >= "
                f"{GAP_STATEMENT_MIN_LEN} chars)"
            )
        if finals.get(CODEGEN_ID, 0) < CODEGEN_MIN_FINAL:
            r2.append(
                f"R2c: authoritative self_code_generation final "
                f"{finals.get(CODEGEN_ID)} < {CODEGEN_MIN_FINAL}"
            )
        return r2

    def _check_r3(self, record: dict[str, Any]) -> list[str]:
        cons = record.get("candidate_considerations")
        if not isinstance(cons, list) or len(cons) != len(CANDIDATE_IDS):
            return [
                "R3: candidate_considerations must be exactly "
                f"{len(CANDIDATE_IDS)} items"
            ]
        cand_rows = record["candidates"]
        cand_ids = [c["id"] for c in cand_rows]
        try:
            cons_ids = [c["id"] for c in cons]
        except (AttributeError, TypeError):
            return ["R3: each consideration item must be an object with 'id'"]
        if sorted(cons_ids) != sorted(cand_ids):
            return [
                "R3: consideration ids do not match candidate ids one-to-one"
            ]
        unavail = {
            c["id"]
            for c in cand_rows
            if isinstance(c.get("runtime_status"), dict)
            and c["runtime_status"].get("runtime_available") is False
        }
        failures: list[str] = []
        for item in cons:
            cid = item.get("id")
            if item.get("considered") is not True:
                failures.append(f"R3: {cid!r}: considered is not true")
            ap = item.get("applicability")
            if not isinstance(ap, str) or len(ap) < APPLICABILITY_MIN_LEN:
                failures.append(
                    f"R3: {cid!r}: applicability missing or shorter than "
                    f"{APPLICABILITY_MIN_LEN} chars"
                )
            if cid in unavail:
                ur = item.get("unavailable_reason")
                if not isinstance(ur, str) or len(ur) < UNAVAILABLE_REASON_MIN_LEN:
                    failures.append(
                        f"R3: {cid!r}: unavailable_reason required (>= "
                        f"{UNAVAILABLE_REASON_MIN_LEN} chars) for a "
                        "matcher-unavailable candidate"
                    )
        return failures

    def _check_r4(self, record: dict[str, Any]) -> list[str]:
        chosen = record["decision"].get("chosen")
        if chosen is None:  # finish — nothing to execute
            return []
        row = next(c for c in record["candidates"] if c["id"] == chosen)
        gates = row.get("gates", [])
        blocked = [g for g in ("G4", "G2") if g in gates]
        rs = row.get("runtime_status") or {}
        if rs.get("runtime_importable") is False:
            blocked.append("NOT_IMPORTABLE")
        if blocked:
            return [
                f"R4: chosen {chosen!r} is hard-blocked by the matcher "
                f"({', '.join(blocked)})"
            ]
        return []


def _fmt_schema_err(e: Any) -> str:
    path = "/".join(str(p) for p in e.path) or "<root>"
    return f"{path}: {e.message}"


class DecisionLogger:
    """Per-task JSONL append (T-B2): validated lines only; fsync per write.

    File: ``<evidence_dir>/decisions/<task_id>.jsonl``. Each ``append``
    writes exactly one line, then flush() + fsync(). The line must already
    have passed the full validation chain (engine responsibility).
    """

    def __init__(self, evidence_dir: Path, task_id: str) -> None:
        self.evidence_dir = evidence_dir
        self.task_id = task_id

    @property
    def path(self) -> Path:
        return self.evidence_dir / "decisions" / f"{self.task_id}.jsonl"

    def append(self, record: dict[str, Any]) -> Path:
        if not isinstance(record, dict):
            raise TypeError("record must be a validated dict")
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        path = self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())
        return path
