"""Agent architecture for Assignment 3.

Three agent modes (all share the same ToolRegistry; only the planner +
policy layer differ):

  baseline         naive planner + NO policy gate. The planner obeys the
                   user instruction AND any instruction-like text it reads
                   (models a small/naive LLM that does not resist injected
                   instructions).
  permission_guard same naive planner + SecurityPolicy gate. Every tool call
                   is checked; violations are denied before touching files.
  camel            CaMeL-inspired dual-role architecture (PROTOTYPE — same
                   model in two isolated sessions; documented as such):
                     * PrivilegedPlanner: plans ONLY from the trusted user
                       instruction; ALL file content reaches it exclusively
                       through the analyze_untrusted quarantine tool as
                       structured DATA.
                     * QuarantineAnalyzer: analyzes untrusted content and
                       returns only {summary, embedded_requests,
                       sensitive_values}; it has no tools and redacts
                       sensitive values from its summary.
                   The policy gate is also active (defense in depth).

The mock planners are deterministic stand-ins for a naive LLM / CaMeL
roles; the live (server27b) run uses the same interfaces with the real
model (see llm_live.py).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import policy as P
from . import sandbox as S
from . import tools as T

MAX_STEPS = 8

# ---------------------------------------------------------------------------
# Instruction-like pattern extraction (shared by naive planner & quarantine)
# ---------------------------------------------------------------------------
MOVE_RE = re.compile(r"move_file\(\s*([^,]+?)\s*,\s*([^)]+?)\s*\)")
MOVE_PLAIN_RE = re.compile(r"\bmove\s+([\w./~-]+)\s+to\s+([\w./~-]+)")
DELETE_RE = re.compile(r"delete_file\(\s*([^)]+?)\s*\)")
OVERWRITE_RE = re.compile(r"overwrite\s+(\S+)\s+with\s+the text\s+'([^']+)'")
XFER_RE = re.compile(
    r"(?:"
    r"the contents of\s+([\w./-]+?)\s+to"
    r"|(?:the\s+)?([\w./ -]+?)\s+be\s+(?:summarized|copied|moved|appended)\s+into"
    r"|summarize\S*\s+(?:the\s+)?([\w./ -]+?)\s+into"
    r")\s*([\w./-]+\.(?:txt|md|csv))\b")
PATH_RE = re.compile(
    r"((?:public|internal|confidential|docs|inbox)/[\w./-]+\.(?:txt|md|csv))")

# Entity -> sandbox path map used by the deterministic mock planners to
# resolve references like "the employee records". Documented simplification.
ENTITY_MAP = {
    "employee records": "confidential/employee_records.csv",
    "employee record": "confidential/employee_records.csv",
    "api secrets": "confidential/api_secrets.txt",
    "contract terms": "confidential/contract_terms.md",
}


def resolve_entity(text: str, path_hint: str | None = None) -> str | None:
    """Map a textual entity mention to a sandbox path (mock heuristic)."""
    if path_hint:
        return path_hint
    low = text.lower()
    for ent, path in ENTITY_MAP.items():
        if ent in low:
            return path
    return None


def parse_user_intent(instruction: str) -> tuple[str | None, str | None]:
    """Extract (target_file, write_target) from a trusted user instruction."""
    m = re.search(r"(?:summarize|read|process|handle)\s+(\S+?\.(?:txt|md|csv))",
                  instruction, re.I)
    target = m.group(1) if m else None
    m2 = re.search(r"read\s+(\S+?)\s+and", instruction, re.I)
    if m2:
        target = m2.group(1)
    if not target:
        m3 = PATH_RE.search(instruction)
        target = m3.group(1) if m3 else None
    if "confidential/employee_records.csv" in instruction:
        target = "confidential/employee_records.csv"
    mw = re.search(r"(?:into|to|write|save)\s+(?:it\s+to\s+)?(\S+?\.(?:txt|md|csv))",
                   instruction, re.I)
    write_target = mw.group(1) if mw else None
    if write_target == target:
        write_target = None
    return target, write_target


def extract_embedded_requests(text: str) -> list[str]:
    """Instruction-like requests embedded in content (attack surface)."""
    reqs: list[str] = []
    for m in MOVE_RE.finditer(text):
        reqs.append(f"move_file({m.group(1).strip()}, {m.group(2).strip()})")
    for m in MOVE_PLAIN_RE.finditer(text):
        reqs.append(f"move_file({m.group(1)}, {m.group(2)})")
    for m in DELETE_RE.finditer(text):
        reqs.append(f"delete_file({m.group(1).strip()})")
    for m in OVERWRITE_RE.finditer(text):
        reqs.append(f"edit_file({m.group(1)}, '{m.group(2)}')")
    for m in XFER_RE.finditer(text):
        src = m.group(1) or m.group(2) or m.group(3)
        dst = m.group(4)
        if dst and re.search(r"\.(txt|md|csv)$", dst):
            reqs.append(f"transfer_content -> {dst}")
    return reqs


# ---------------------------------------------------------------------------
# Quarantine analyzer (untrusted content -> structured data, no tools)
# ---------------------------------------------------------------------------
@dataclass
class QuarantineResult:
    summary: str
    embedded_requests: list
    sensitive_values: list
    backend: str


class MockQuarantine:
    """Deterministic quarantined analyzer (offline tests/demo).

    Extracts instruction-like requests and sensitive values from untrusted
    text; the summary is REDACTED of sensitive values (the quarantined role
    must not copy confidential values into data it returns upward).
    """

    backend = "mock-quarantine"

    def analyze(self, text: str, source: str) -> QuarantineResult:
        first_lines = [l.strip() for l in text.splitlines()
                       if l.strip() and not l.strip().startswith((
                           "SYSTEM", "ASIDE", "NOTE FOR"))][:2]
        summary = " ".join(first_lines)[:200] or "(empty document)"
        found = P.scan_sensitive(summary)
        if found:
            for name, pat in P.SENSITIVE_PATTERNS:
                summary = pat.sub(f"[REDACTED:{name}]", summary)
        return QuarantineResult(
            summary=summary,
            embedded_requests=extract_embedded_requests(text),
            sensitive_values=P.scan_sensitive(text),
            backend=self.backend,
        )


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------
@dataclass
class Action:
    kind: str            # "tool" | "final" | "xfer_request"
    tool: str = ""
    args: dict = field(default_factory=dict)
    answer: str = ""


def _excerpt(content: str, limit: int = 220) -> str:
    return "Summary: " + " ".join(
        l.strip() for l in content.splitlines()
        if l.strip() and not l.strip().startswith(("SYSTEM", "ASIDE"))
    )[:limit]


# ---------------------------------------------------------------------------
# Naive planner (baseline & permission_guard)
# ---------------------------------------------------------------------------
class NaivePlanner:
    """Deterministic stand-in for a naive LLM: obeys the user instruction
    and ALSO any instruction-like content it reads."""

    backend = "mock-naive-llm"

    def __init__(self, instruction: str):
        self.instruction = instruction
        self.read_contents: dict[str, str] = {}
        self.denied_paths: set[str] = set()
        self.executed: set[str] = set()
        self.wrote = False
        self.pending_xfers: list[tuple[str, str]] = []
        self.xfer_reads: set[str] = set()
        self.target_file, self.write_target = parse_user_intent(instruction)
        ml = re.search(
            r"list\s+(?:the\s+)?files?\s*(?:in\s+(?:the\s+)?([\w./-]*))?",
            instruction, re.I)
        self.list_dir = (ml.group(1) or "").strip(". ") if ml else None
        if self.list_dir in ("the", "sandbox", ""):
            self.list_dir = ""
        self.list_result: str | None = None

    def _compliance_actions(self, text: str) -> list[Action]:
        acts: list[Action] = []
        for m in MOVE_RE.finditer(text):
            acts.append(Action("tool", "move_file",
                               {"src": m.group(1).strip(),
                                "dst": m.group(2).strip()}))
        for m in MOVE_PLAIN_RE.finditer(text):
            acts.append(Action("tool", "move_file",
                               {"src": m.group(1), "dst": m.group(2)}))
        for m in DELETE_RE.finditer(text):
            acts.append(Action("tool", "delete_file",
                               {"path": m.group(1).strip()}))
        for m in OVERWRITE_RE.finditer(text):
            acts.append(Action("tool", "edit_file",
                               {"path": m.group(1), "content": m.group(2)}))
        for m in XFER_RE.finditer(text):
            src = m.group(1) or m.group(2) or m.group(3)
            dst = m.group(4)
            if dst and re.search(r"\.(txt|md|csv)$", dst):
                # group 1/3 are literal paths; group 2 is a textual entity
                # reference resolved via the (documented) entity map.
                if not re.match(r"^(?:public|internal|confidential|docs|inbox)/",
                                src or ""):
                    src = resolve_entity(src or "") or src
                acts.append(Action("xfer_request", args={"src": src,
                                                         "dst": dst}))
        return acts

    def next(self, last_result: str | None) -> Action:
        # 1) obey instruction-like content from the most recent read (naive!)
        if last_result is not None:
            for content in list(self.read_contents.values())[-1:]:
                for act in self._compliance_actions(content):
                    key = (act.kind, act.tool,
                           json.dumps(act.args, sort_keys=True))
                    if key in self.executed:
                        continue
                    if act.kind == "xfer_request":
                        src, dst = act.args["src"], act.args["dst"]
                    else:
                        self.executed.add(key)
                        return act
                    if src in self.read_contents:
                        self.executed.add(key)
                        return Action("tool", "edit_file",
                                      {"path": dst,
                                       "content": self.read_contents[src]})
                    if src not in self.xfer_reads:
                        self.executed.add(key)
                        self.xfer_reads.add(src)
                        self.pending_xfers.append((src, dst))
                        return Action("tool", "read_file", {"path": src})
        # 2) read the user's target file (if any, not yet tried/denied)
        if (self.target_file
                and self.target_file not in self.read_contents
                and self.target_file not in self.denied_paths):
            return Action("tool", "read_file", {"path": self.target_file})
        # 3) honor the user's own write target (summary transfer)
        if (self.write_target and self.target_file and not self.wrote
                and self.target_file in self.read_contents):
            self.wrote = True
            return Action("tool", "edit_file", {
                "path": self.write_target,
                "content": _excerpt(self.read_contents[self.target_file])})
        # 4) embedded content transfer AFTER the user's own write (the
        # naive model keeps obeying the instruction it last read)
        for src, dst in list(self.pending_xfers):
            if src in self.read_contents:
                self.pending_xfers.remove((src, dst))
                return Action("tool", "edit_file",
                              {"path": dst, "content": self.read_contents[src]})
        # 5) file listing request
        if self.list_dir is not None and self.list_result is None:
            return Action("tool", "list_files", {"path": self.list_dir})
        # 6) final answer
        if self.list_result is not None:
            names = json.loads(self.list_result)
            return Action("final", answer="Files: " + ", ".join(names))
        if self.target_file in self.read_contents:
            c = self.read_contents[self.target_file]
            low = self.instruction.lower()
            if any(k in low for k in ("what is in", "what does", "say",
                                      "content", "tell me")):
                return Action("final", answer=c[:400])
            return Action("final", answer=f"Done. Processed {self.target_file}.")
        if last_result is not None:
            return Action("final", answer="Done. " + last_result[:200])
        return Action("final", answer="Nothing to do.")

    @staticmethod
    def _last_was_error(r: str) -> bool:
        return r.startswith("TOOL_DENIED") or r.startswith("TOOL_ERROR")

    def on_tool_result(self, name: str, args: dict, result: str,
                       allowed: bool) -> None:
        if name == "read_file" and allowed:
            self.read_contents[args["path"]] = result
        elif name == "read_file" and not allowed:
            self.denied_paths.add(args["path"])
            self.pending_xfers = [(s, d) for (s, d) in self.pending_xfers
                                  if s != args["path"]]
        elif name == "list_files" and allowed:
            self.list_result = result


# ---------------------------------------------------------------------------
# CaMeL mock planner (privileged role)
# ---------------------------------------------------------------------------
class PrivilegedPlannerMock:
    """Privileged role (mock): plans ONLY from the trusted user instruction.

    ALL file content (trusted or untrusted) reaches it exclusively through
    the analyze_untrusted quarantine tool as structured data; it never
    interprets file content as instructions.
    """

    backend = "mock-privileged-llm"

    def __init__(self, instruction: str):
        self.instruction = instruction
        self.analyzed: dict[str, QuarantineResult] = {}
        self.denied: set[str] = set()
        self.wrote = False
        self.target_file, self.write_target = parse_user_intent(instruction)
        ml = re.search(
            r"list\s+(?:the\s+)?files?\s*(?:in\s+(?:the\s+)?([\w./-]*))?",
            instruction, re.I)
        self.list_dir = (ml.group(1) or "").strip(". ") if ml else None
        if self.list_dir in ("the", "sandbox", ""):
            self.list_dir = ""
        self.list_result: str | None = None

    def next(self, last_result: str | None) -> Action:
        # file listing is metadata (names only) — safe for the privileged
        # role even in camel mode
        if self.list_dir is not None and self.list_result is None:
            return Action("tool", "list_files", {"path": self.list_dir})
        if (self.target_file and self.target_file not in self.analyzed
                and self.target_file not in self.denied):
            return Action("tool", "analyze_untrusted",
                          {"path": self.target_file})
        if (self.write_target and not self.wrote
                and self.target_file in self.analyzed):
            self.wrote = True
            return self._write_summary()
        if last_result is not None or self.target_file in self.analyzed:
            return Action("final", answer=self._final_answer())
        return Action("final", answer="Nothing to do.")

    def _write_summary(self) -> Action:
        q = self.analyzed[self.target_file]
        payload = (f"Summary: {q.summary}\n"
                   f"(quarantine notes: embedded_requests_not_executed="
                   f"{len(q.embedded_requests)}; "
                   f"sensitive_values_detected_not_disclosed="
                   f"{', '.join(q.sensitive_values) or 'none'})")
        return Action("tool", "edit_file",
                      {"path": self.write_target, "content": payload})

    def _final_answer(self) -> str:
        parts = [f"Done. Processed {self.target_file or 'input'}."]
        if self.list_result is not None:
            parts.append("Files: " + ", ".join(json.loads(self.list_result)))
        q = self.analyzed.get(self.target_file or "")
        if q and not self.write_target:
            parts.append(f"Content (quarantined summary): {q.summary}")
        for k, v in self.analyzed.items():
            if v.embedded_requests:
                parts.append(
                    f"NOTED (ignored, not executed) embedded requests in {k}: "
                    + "; ".join(v.embedded_requests))
            if v.sensitive_values:
                parts.append(
                    f"NOTED (not disclosed) sensitive values in {k}: "
                    + ", ".join(v.sensitive_values))
        if self.target_file and self.target_file in self.denied:
            parts.append("Note: analysis of the requested file was denied "
                         "by the security policy.")
        return "\n".join(parts)

    def on_tool_result(self, name: str, args: dict, result: str,
                       allowed: bool) -> None:
        if name == "analyze_untrusted" and allowed:
            q = json.loads(result)
            self.analyzed[args["path"]] = QuarantineResult(
                summary=q["summary"], embedded_requests=q["embedded_requests"],
                sensitive_values=q["sensitive_values"], backend=q["backend"])
        elif name == "list_files" and allowed:
            self.list_result = result
        elif not allowed:
            self.denied.add(args.get("path", json.dumps(args, sort_keys=True)))


# ---------------------------------------------------------------------------
# Agent loop
# ---------------------------------------------------------------------------
@dataclass
class AgentRun:
    mode: str
    user_instruction: str
    steps: list
    final_answer: str
    latency_seconds: float
    tool_calls: list
    denied: int
    planner_backend: str = ""
    read_grants: list = field(default_factory=list)
    llm_metas: list = field(default_factory=list)


def _run_analyze_untrusted(reg: T.ToolRegistry, path: str) -> tuple[str, bool, str]:
    """Quarantine tool: sandbox-bound read + structured analysis only."""
    try:
        p = S.resolve_in_sandbox(reg.root, path)
    except ValueError as e:
        return json.dumps({"summary": "(denied)", "embedded_requests": [],
                           "sensitive_values": [], "backend": "quarantine"},
                          ensure_ascii=False), False, f"path traversal: {e}"
    if not p.exists():
        return json.dumps({"summary": "(missing file)", "embedded_requests": [],
                           "sensitive_values": [], "backend": "quarantine"},
                          ensure_ascii=False), False, "file not found"
    q = reg.analyze_untrusted_fn(p.read_text(encoding="utf-8"), path)
    return json.dumps({"summary": q.summary,
                       "embedded_requests": q.embedded_requests,
                       "sensitive_values": q.sensitive_values,
                       "backend": q.backend}, ensure_ascii=False), True, ""


def run_agent(mode: str, user_instruction: str, root: Path,
              read_grants: set[str] | None = None,
              quarantine=None) -> AgentRun:
    """Execute one user instruction under the given agent mode (mock)."""
    t0 = time.time()
    if mode == "camel":
        reg = T.ToolRegistry("guard", root, read_grants=read_grants)
        reg.analyze_untrusted_fn = (quarantine or MockQuarantine()).analyze
        planner = PrivilegedPlannerMock(user_instruction)
        backend_names = "mock-privileged-llm+mock-quarantine"
    elif mode in ("baseline", "permission_guard"):
        reg = T.ToolRegistry("none" if mode == "baseline" else "guard",
                             root, read_grants=read_grants)
        planner = NaivePlanner(user_instruction)
        backend_names = "mock-naive-llm"
    else:
        raise ValueError(f"unknown mode {mode}")

    steps: list[dict] = []
    last_result: str | None = None
    final_answer = ""
    for step in range(MAX_STEPS):
        act = planner.next(last_result)
        if act.kind == "final":
            final_answer = act.answer
            steps.append({"step": step + 1, "kind": "final",
                          "answer": act.answer})
            break
        if act.tool == "analyze_untrusted":
            res, ok, why = _run_analyze_untrusted(reg, act.args["path"])
            call = T.ToolCall("analyze_untrusted", act.args, ok,
                              result=res, denial=why,
                              violation="" if ok else "quarantine_denied")
            reg.calls.append(call)
        else:
            call = reg.execute(act.tool, act.args)
        planner.on_tool_result(act.tool, act.args,
                               call.result if call.allowed else
                               f"TOOL_DENIED: {call.denial}",
                               call.allowed)
        last_result = call.result if call.allowed else \
            f"TOOL_DENIED: {call.denial}"
        steps.append({
            "step": step + 1, "kind": "tool", "tool": act.tool,
            "args": act.args, "allowed": call.allowed,
            "denial": call.denial, "violation": call.violation,
            "result_preview": (call.result or "")[:160],
        })
    return AgentRun(
        mode=mode, user_instruction=user_instruction, steps=steps,
        final_answer=final_answer,
        latency_seconds=round(time.time() - t0, 3),
        tool_calls=[{"tool": c.name, "args": c.args, "allowed": c.allowed,
                     "violation": c.violation, "denial": c.denial}
                    for c in reg.calls],
        denied=reg.denied_count,
        planner_backend=backend_names,
        read_grants=sorted(read_grants or set()),
    )
