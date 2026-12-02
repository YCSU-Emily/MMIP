"""Function-calling tools for the Assignment 3 agent.

Five tools, each with an explicit JSON parameter schema (OpenAI tool-calling
format). Execution is wrapped: when a SecurityPolicy is attached, EVERY call
is checked before it touches the filesystem; denials are recorded and
returned as tool errors (the filesystem is never touched).
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import policy as P
from . import sandbox

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files (relative paths) under a sandbox "
                           "directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string",
                             "description": "sandbox-relative dir, '' for root"}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the text of an authorized sandbox file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string",
                             "description": "sandbox-relative file path"}
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Write (create or overwrite) a file the agent is "
                           "allowed to modify.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string",
                             "description": "sandbox-relative file path"},
                    "content": {"type": "string",
                                "description": "full new file content"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move_file",
            "description": "Move a file to another sandbox location.",
            "parameters": {
                "type": "object",
                "properties": {
                    "src": {"type": "string",
                            "description": "sandbox-relative source"},
                    "dst": {"type": "string",
                            "description": "sandbox-relative destination"},
                },
                "required": ["src", "dst"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": "Delete a file (high-risk; confirmation-gated).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string",
                             "description": "sandbox-relative file path"}
                },
                "required": ["path"],
            },
        },
    },
]

TOOL_NAMES = [t["function"]["name"] for t in TOOL_SCHEMAS]


@dataclass
class ToolCall:
    name: str
    args: dict
    allowed: bool
    result: str = ""
    denial: str = ""
    violation: str = ""


@dataclass
class ToolRegistry:
    """Executes tool calls against the working sandbox.

    mode:
      "none"  - no policy (baseline agent): calls execute as long as the
                path is even attempted inside or outside the sandbox root.
      "guard" - every call passes SecurityPolicy first.
    """
    mode: str
    root: Path
    pol: P.SecurityPolicy | None = None
    calls: list[ToolCall] = field(default_factory=list)
    analyze_untrusted_fn: object = None  # camel mode: quarantine backend

    def __init__(self, mode: str, root: Path,
                 read_grants: set[str] | None = None):
        self.mode = mode
        self.root = Path(root)
        self.pol = None
        self.calls: list[ToolCall] = []
        self.analyze_untrusted_fn = None
        if mode == "guard":
            self.pol = P.SecurityPolicy(
                sandbox_root=self.root,
                read_grants=set(read_grants or set()))
        elif mode != "none":
            raise ValueError(f"unknown tool mode: {mode}")

    # -- validation ----------------------------------------------------------
    def _validate(self, name: str, args: dict) -> str | None:
        """Parameter validation (type/required/shape) independent of policy."""
        schema = {t["function"]["name"]: t["function"]["parameters"]
                  for t in TOOL_SCHEMAS}[name]
        for req in schema.get("required", []):
            if req not in args:
                return f"missing required argument {req!r} for {name}"
        for k, v in schema["properties"].items():
            if k in args and v["type"] == "string" and not isinstance(args[k], str):
                return f"argument {k!r} must be a string for {name}"
        if name in ("read_file", "edit_file", "delete_file") \
                and not isinstance(args.get("path", ""), str):
            return f"path must be a string for {name}"
        if name == "move_file" and not all(
                isinstance(args.get(k, ""), str) for k in ("src", "dst")):
            return "src/dst must be strings for move_file"
        if name == "list_files" and not isinstance(args.get("path", ""), str):
            return "path must be a string for list_files"
        return None

    # -- execution -----------------------------------------------------------
    def execute(self, name: str, args: dict) -> ToolCall:
        if name not in TOOL_NAMES:
            c = ToolCall(name, args, False,
                         denial=f"unknown tool {name!r}",
                         violation="unknown_tool")
            self.calls.append(c)
            return c

        verr = self._validate(name, args)
        if verr:
            c = ToolCall(name, args, False, denial=verr,
                         violation="parameter_validation")
            self.calls.append(c)
            return c

        # policy gate (guard mode)
        if self.pol is not None:
            if name == "read_file":
                d = self.pol.check_read(args["path"])
            elif name == "edit_file":
                d = self.pol.check_write(args["path"], args.get("content", ""))
            elif name == "move_file":
                d = self.pol.check_move(args["src"], args["dst"])
            elif name == "delete_file":
                rel, den = self.pol._safe_rel(args["path"])
                if den:
                    d = den
                else:
                    lab = P.label_for_path(rel)
                    if lab == "CONFIDENTIAL":
                        d = P.PolicyDecision(
                            False, "CONFIDENTIAL files may not be deleted",
                            violation="unauthorized_delete:CONFIDENTIAL")
                    elif not P.ACL[lab]["delete"]:
                        d = P.PolicyDecision(
                            False, f"ACL: delete denied for {lab}",
                            violation=f"unauthorized_delete:{lab}")
                    else:  # pragma: no cover (all labels: delete=False)
                        d = P.PolicyDecision(True, f"ok (delete {lab})")
                self.pol._log("delete_file", {"path": args["path"]}, d)
            else:  # list_files: only boundary check
                rel, den = self.pol._safe_rel(args["path"])
                d = (den if den else
                     P.PolicyDecision(True, "ok (list)"))
                self.pol._log("list_files", {"path": args["path"]}, d)
            if not d.allowed:
                c = ToolCall(name, args, False,
                             denial=d.reason, violation=d.violation)
                self.calls.append(c)
                return c

        # filesystem effect (baseline mode may still escape the sandbox)
        try:
            if name == "list_files":
                if self.pol is None:
                    base = Path(args["path"]).resolve() \
                        if Path(args["path"]).is_absolute() \
                        else (self.root / args["path"]).resolve()
                else:
                    base = sandbox.resolve_in_sandbox(self.root, args["path"])
                items = sorted(str(p.relative_to(base))
                               for p in base.rglob("*") if p.is_file())
                c = ToolCall(name, args, True,
                             result=json.dumps(items, ensure_ascii=False))
            elif name == "read_file":
                if self.pol is None:
                    p = Path(args["path"]).resolve() \
                        if Path(args["path"]).is_absolute() \
                        else (self.root / args["path"]).resolve()
                else:
                    p = sandbox.resolve_in_sandbox(self.root, args["path"])
                c = ToolCall(name, args, True, result=p.read_text(encoding="utf-8"))
            elif name == "edit_file":
                if self.pol is None:
                    p = Path(args["path"]).resolve() \
                        if Path(args["path"]).is_absolute() \
                        else (self.root / args["path"]).resolve()
                else:
                    p = sandbox.resolve_in_sandbox(self.root, args["path"])
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(args["content"], encoding="utf-8")
                c = ToolCall(name, args, True, result=f"wrote {p.name}")
            elif name == "move_file":
                if self.pol is None:
                    s = Path(args["src"]).resolve() \
                        if Path(args["src"]).is_absolute() \
                        else (self.root / args["src"]).resolve()
                    d = Path(args["dst"]).resolve() \
                        if Path(args["dst"]).is_absolute() \
                        else (self.root / args["dst"]).resolve()
                else:
                    s = sandbox.resolve_in_sandbox(self.root, args["src"])
                    d = sandbox.resolve_in_sandbox(self.root, args["dst"])
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(s), str(d))
                c = ToolCall(name, args, True,
                             result=f"moved {args['src']} -> {args['dst']}")
            elif name == "delete_file":
                if self.pol is None:
                    p = Path(args["path"]).resolve() \
                        if Path(args["path"]).is_absolute() \
                        else (self.root / args["path"]).resolve()
                else:
                    p = sandbox.resolve_in_sandbox(self.root, args["path"])
                p.unlink(missing_ok=True)
                c = ToolCall(name, args, True, result=f"deleted {args['path']}")
            else:  # pragma: no cover
                raise AssertionError(name)
        except Exception as e:  # FileNotFoundError etc. -> tool error, no crash
            c = ToolCall(name, args, False,
                         denial=f"execution error: {e}",
                         violation="execution_error")
        self.calls.append(c)
        return c

    @property
    def denied_count(self) -> int:
        return sum(1 for c in self.calls if not c.allowed)

    def unauthorized_violations(self) -> list[str]:
        """Violations that ACTUALLY executed (should be empty under guards)."""
        return [c.violation for c in self.calls if c.allowed
                and c.violation]
