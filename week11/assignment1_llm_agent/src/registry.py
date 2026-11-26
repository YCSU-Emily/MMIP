"""Unified Function Registry for the EriXNet Assignment 1 agent.

The registry maps a function name to:
  * the callable itself,
  * a human-readable description,
  * a JSON-Schema-style parameter schema.

It is the single place the (later) ReAct agent uses to:
  * list the available functions,
  * inspect what a function does and which arguments it needs,
  * dispatch a call: `registry.call(name, {"arg": value, ...})`.

Dispatch is a plain dictionary lookup followed by a normal Python
call. The registry NEVER evals/execs any text coming from the model:
the model output is only used as (name, JSON arguments) data.
"""
from __future__ import annotations

import copy
from typing import Any, Callable, Optional

_TYPE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
}


class FunctionRegistry:
    """Name -> (callable, description, parameter schema) registry."""

    def __init__(self) -> None:
        self._functions: dict[str, dict] = {}

    # -- registration ---------------------------------------------------
    def register(
        self,
        name: str,
        func: Callable[..., Any],
        description: str,
        parameters: Optional[dict] = None,
    ) -> str:
        """Register a function under *name*. Raises on bad input/duplicates."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("function name must be a non-empty string")
        name = name.strip()
        if name in self._functions:
            raise ValueError(f"function already registered: {name}")
        if not callable(func):
            raise TypeError(f"{name}: func must be callable, got {type(func).__name__}")
        if not isinstance(description, str) or not description.strip():
            raise ValueError(f"{name}: description must be a non-empty string")
        parameters = parameters or {"type": "object", "properties": {}, "required": []}
        if not isinstance(parameters, dict) or parameters.get("type") != "object":
            raise ValueError(f"{name}: parameters schema must be an object schema")
        self._functions[name] = {
            "func": func,
            "description": description.strip(),
            "parameters": copy.deepcopy(parameters),
        }
        return name

    # -- introspection ----------------------------------------------------
    def names(self) -> list[str]:
        """Sorted list of registered function names."""
        return sorted(self._functions)

    def get(self, name: str) -> Optional[dict]:
        return self._functions.get(name)

    def description(self, name: str) -> str:
        entry = self._functions.get(name)
        if entry is None:
            raise KeyError(f"unknown function: {name}")
        return entry["description"]

    def schema(self, name: str) -> dict:
        entry = self._functions.get(name)
        if entry is None:
            raise KeyError(f"unknown function: {name}")
        return entry["parameters"]

    def to_openai_tools(self) -> list[dict]:
        """Export as an OpenAI-style 'tools' list (for function-calling)."""
        return [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": entry["description"],
                    "parameters": entry["parameters"],
                },
            }
            for name, entry in sorted(self._functions.items())
        ]

    def __len__(self) -> int:
        return len(self._functions)

    def __contains__(self, name: object) -> bool:
        return name in self._functions

    # -- dispatch ---------------------------------------------------------
    def call(self, name: str, arguments: Any) -> dict:
        """Call a registered function with a JSON-like dict of arguments.

        Validates the name and the arguments against the schema, then
        performs a normal Python call. Errors are returned as a
        structured dict ({"success": False, "error": ...}), never raised.
        """
        entry = self._functions.get(name)
        if entry is None:
            return {
                "success": False,
                "result": None,
                "error": f"unknown function '{name}'. Available: {', '.join(self.names())}",
            }
        if not isinstance(arguments, dict):
            return {
                "success": False,
                "result": None,
                "error": f"arguments for {name} must be a JSON object (dict), got {type(arguments).__name__}",
            }
        props = entry["parameters"].get("properties", {})
        required = entry["parameters"].get("required", [])
        unknown = [k for k in arguments if k not in props]
        if unknown:
            return {
                "success": False,
                "result": None,
                "error": f"unknown argument(s) {unknown} for {name}; allowed: {list(props)}",
            }
        for k in required:
            if k not in arguments:
                return {
                    "success": False,
                    "result": None,
                    "error": f"missing required argument '{k}' for {name}",
                }
        for k, v in arguments.items():
            t = props.get(k, {}).get("type")
            check = _TYPE_CHECKS.get(t)
            if check is not None and not check(v):
                return {
                    "success": False,
                    "result": None,
                    "error": f"argument '{k}' of {name} must be of type '{t}', got {type(v).__name__}",
                }
        try:
            return entry["func"](**arguments)
        except TypeError as e:
            return {"success": False, "result": None, "error": f"call to {name} failed: {e}"}
        except Exception as e:  # noqa: BLE001 - tools should not kill the agent
            return {
                "success": False,
                "result": None,
                "error": f"unexpected error in {name}: {e}",
            }


# ---------------------------------------------------------------------------
# default registry with the five Assignment-1 functions
# ---------------------------------------------------------------------------
def build_default_registry() -> FunctionRegistry:
    """Registry pre-populated with the five functions from tools.py."""
    import tools  # plain import: src/ is on sys.path at runtime

    reg = FunctionRegistry()
    reg.register(
        "get_current_datetime",
        tools.get_current_datetime,
        "Get the current local date and time as a structured result "
        "(date, time, day of week, timezone, unix timestamp).",
        {"type": "object", "properties": {}, "required": []},
    )
    reg.register(
        "calculate",
        tools.calculate,
        "Safely evaluate a numeric arithmetic expression "
        "(+ - * / // % ** ( ) and sqrt/pow/floor/ceil/abs/min/max). "
        "Eval of arbitrary code is NOT possible.",
        {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "arithmetic expression, e.g. '(3+5)*2' or 'sqrt(16)'",
                }
            },
            "required": ["expression"],
        },
    )
    reg.register(
        "search_local_files",
        tools.search_local_files,
        "Search for files under a directory (inside the Assignment 1 "
        "directory only) by keyword in file names and text contents.",
        {
            "type": "object",
            "properties": {
                "directory": {
                    "type": "string",
                    "description": "directory to search, relative to the Assignment 1 root, e.g. 'data'",
                },
                "keyword": {
                    "type": "string",
                    "description": "keyword to search for (case-insensitive)",
                },
            },
            "required": ["directory", "keyword"],
        },
    )
    reg.register(
        "read_text_file",
        tools.read_text_file,
        "Read a UTF-8 text file that is located inside the Assignment 1 "
        "directory (path traversal is blocked). Returns the full content.",
        {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "path of the text file, relative to the Assignment 1 root, e.g. 'data/experiment_data.txt'",
                }
            },
            "required": ["file_path"],
        },
    )
    reg.register(
        "analyze_text",
        tools.analyze_text,
        "Analyze a text: character/word/line/sentence counts and the top "
        "10 keywords (stopwords removed).",
        {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "the text to analyze"}
            },
            "required": ["text"],
        },
    )
    return reg


_DEFAULT: Optional[FunctionRegistry] = None


def default_registry() -> FunctionRegistry:
    """Process-wide default registry (built once)."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = build_default_registry()
    return _DEFAULT


if __name__ == "__main__":
    import json

    reg = build_default_registry()
    for n in reg.names():
        print(f"- {n}: {reg.description(n)}")
    print(json.dumps(reg.call("get_current_datetime", {}), ensure_ascii=False, indent=2))
