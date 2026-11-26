"""Phase-2 tool registry for the ReAct agent.

The FIVE functions themselves are the Phase-1 callables from tools.py —
unchanged. This module builds a Phase-2 registry instance whose
descriptions are tuned for agent use (they add the workspace context the
small model needs, e.g. where the project documents live). The system
prompt is still generated dynamically from this registry, so tool
definitions live in exactly one place.

Phase-1 files are NOT modified; build_default_registry() in registry.py
keeps working as before.
"""
from __future__ import annotations

from registry import FunctionRegistry

WORKSPACE_CONTEXT = (
    "The workspace is the Assignment 1 directory. The project's "
    "documentation and data files live in its 'data' subdirectory "
    "(e.g. a project README, research notes, and an experiment data file)."
)


def _search_local_files_with_hint(directory: str, keyword: str) -> dict:
    """Phase-2 observation wrapper around the Phase-1 search function.

    The Phase-1 function itself is untouched; this wrapper only adds a
    'hint' field when the search finds nothing, so a small model can
    recover instead of repeating the same multi-word keyword.
    """
    import tools

    result = tools.search_local_files(directory, keyword)
    if result.get("success"):
        res = result.get("result") or {}
        matches = res.get("matches")
        if not matches:
            result = dict(result)
            result["hint"] = (
                "No matches. Use a short single-word keyword "
                "(e.g. 'README', 'project', 'data') and try a different "
                "keyword next time."
            )
    return result


def build_react_registry() -> FunctionRegistry:
    """Registry with the same five Phase-1 callables, agent-tuned docs."""
    import tools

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
        "Use it to compute numbers (e.g. an average) from data you have "
        "actually read. Eval of arbitrary code is NOT possible.",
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
        _search_local_files_with_hint,
        "Search for files under a directory (inside the Assignment 1 "
        "directory only) by keyword in file names and text contents. "
        "This is the first tool to use when you need to locate a project "
        "document or data file. The project documents are under 'data'. "
        "Use a short single-word keyword for each search.",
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
        "directory (path traversal is blocked). Returns the full content. "
        "Never guess a path: locate the file with search_local_files first.",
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
        "Analyze a text (usually the content of a document you just read): "
        "character/word/line/sentence counts and the top 10 keywords "
        "(stopwords removed). Use it to support your summary of a document.",
        {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "the text to analyze"}
            },
            "required": ["text"],
        },
    )
    return reg
