"""The five agent functions of EriXNet Assignment 1.

Security model
--------------
* Every filesystem function is confined to the Assignment 1 directory
  (assignment1_llm_agent/). Paths are resolved (.. collapsed, symlinks
  followed) and must remain inside it; otherwise the call returns an
  error result. No user data outside the assignment is ever readable.
* calculate() never uses the eval/exec builtins. It parses the
  expression into an AST and evaluates a strict whitelist of numeric
  nodes only.
* Every function validates its input and returns a structured dict:
      {"success": bool, "result": ..., "error": None | str, ...}
  Errors are data, not crashes, so a ReAct agent can read them and
  recover.
"""
from __future__ import annotations

import ast
import math
import operator
import os
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# confinement
# ---------------------------------------------------------------------------
ASSIGNMENT_ROOT = Path(__file__).resolve().parent.parent  # .../assignment1_llm_agent

MAX_READ_BYTES = 1 * 1024 * 1024      # 1 MiB per read
MAX_SEARCH_RESULTS = 50
MAX_SEARCH_DEPTH = 6
MAX_SCAN_BYTES = 256 * 1024           # per-file content-scan limit
MAX_CALC_LENGTH = 200
MAX_CALC_NODES = 64
MAX_ANALYZE_CHARS = 200_000


def _ok(result: Any, **extra) -> dict:
    return {"success": True, "result": result, "error": None, **extra}


def _err(message: str, **extra) -> dict:
    return {"success": False, "result": None, "error": str(message), **extra}


def _resolve_within_assignment(path_str: str) -> Path:
    """Resolve *path_str* and guarantee it stays inside ASSIGNMENT_ROOT.

    Raises ValueError with an explicit message when the path is empty,
    not a string, or escapes the assignment directory (via .. or
    symlinks).
    """
    if not isinstance(path_str, str) or not path_str.strip():
        raise ValueError("path must be a non-empty string")
    p = Path(path_str).expanduser()
    if not p.is_absolute():
        p = ASSIGNMENT_ROOT / p
    resolved = p.resolve()  # collapses '..' and follows symlinks
    if ASSIGNMENT_ROOT not in resolved.parents and resolved != ASSIGNMENT_ROOT:
        raise ValueError(
            f"path '{path_str}' resolves outside the allowed Assignment 1 "
            f"directory ({ASSIGNMENT_ROOT}); access denied"
        )
    return resolved


# ---------------------------------------------------------------------------
# 1. get_current_datetime
# ---------------------------------------------------------------------------
def get_current_datetime() -> dict:
    """Return the current local date and time as a structured result.

    No parameters.

    Returns:
        success/result/error plus datetime (ISO), date, time,
        day_of_week, timezone, utc_offset, unix_timestamp.
    """
    now = datetime.now().astimezone()
    return _ok(
        {
            "datetime": now.isoformat(timespec="seconds"),
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H:%M:%S"),
            "day_of_week": now.strftime("%A"),
            "timezone": now.tzname() or "local",
            "utc_offset": str(now.utcoffset()),
            "unix_timestamp": int(now.timestamp()),
        }
    )


# ---------------------------------------------------------------------------
# 2. calculate (restricted AST evaluator — no eval/exec)
# ---------------------------------------------------------------------------
_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARYOPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_CALLS = {
    "sqrt": math.sqrt,
    "pow": math.pow,
    "floor": math.floor,
    "ceil": math.ceil,
    "abs": abs,
    "min": min,
    "max": max,
}
_ALLOWED_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant,
    ast.Call, ast.Name, ast.Load,
)


def _eval_ast(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError(f"only numeric constants allowed, got {node.value!r}")
        return node.value
    if isinstance(node, ast.BinOp):
        op = _BINOPS.get(type(node.op))
        if op is None:
            raise ValueError(f"operator {type(node.op).__name__} is not allowed")
        left, right = _eval_ast(node.left), _eval_ast(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 64 or abs(left) > 1e6):
            raise ValueError("power too large (base > 1e6 or exponent > 64)")
        return op(left, right)
    if isinstance(node, ast.UnaryOp):
        op = _UNARYOPS.get(type(node.op))
        if op is None:
            raise ValueError(f"unary operator {type(node.op).__name__} is not allowed")
        return op(_eval_ast(node.operand))
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _CALLS:
            raise ValueError("only whitelisted functions are allowed: "
                             + ", ".join(sorted(_CALLS)))
        if node.keywords:
            raise ValueError("keyword arguments are not allowed")
        return _CALLS[node.func.id](*[_eval_ast(a) for a in node.args])
    raise ValueError(f"expression element {type(node).__name__} is not allowed")


def calculate(expression: str) -> dict:
    """Safely evaluate a numeric arithmetic expression.

    Supports + - * / // % ** and parentheses, plus the functions
    sqrt, pow, floor, ceil, abs, min, max. The expression is parsed
    into an AST and evaluated against a strict whitelist; the eval and
    exec builtins are NEVER used, so attribute access, names, and
    imports are all rejected.

    Args:
        expression: arithmetic string, e.g. "(3+5)*2" or "sqrt(16)".

    Returns:
        success/result(error) plus the evaluated value.
    """
    if not isinstance(expression, str) or not expression.strip():
        return _err("expression must be a non-empty string")
    expr = expression.strip()
    if len(expr) > MAX_CALC_LENGTH:
        return _err(f"expression too long ({len(expr)} > {MAX_CALC_LENGTH} chars)")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        return _err(f"invalid expression syntax: {e.msg} (at position {e.offset or 0})")
    nodes = list(ast.walk(tree))
    if len(nodes) > MAX_CALC_NODES:
        return _err(f"expression too complex ({len(nodes)} > {MAX_CALC_NODES} nodes)")
    allowed_all = _ALLOWED_NODES + tuple(_BINOPS) + tuple(_UNARYOPS)
    for n in nodes:
        if not isinstance(n, allowed_all):
            return _err(f"disallowed expression element: {type(n).__name__} "
                        "(only + - * / // % ** ( ) and whitelisted functions are allowed)")
    try:
        value = _eval_ast(tree)
    except ZeroDivisionError:
        return _err("division by zero")
    except OverflowError:
        return _err("numeric overflow in expression")
    except Exception as e:  # noqa: BLE001 - any whitelist violation
        return _err(f"expression rejected: {e}")
    if isinstance(value, float) and (math.isinf(value) or math.isnan(value)):
        return _err(f"result is not finite: {value}")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return _ok(value, expression=expr)


# ---------------------------------------------------------------------------
# 3. search_local_files
# ---------------------------------------------------------------------------
def search_local_files(directory: str, keyword: str) -> dict:
    """Search for files under *directory* (inside the Assignment 1 dir).

    Matching is case-insensitive. File names are matched first; files
    whose names do not match are then scanned (text files up to
    MAX_SCAN_BYTES) for the keyword in their content. Results are
    capped at MAX_SEARCH_RESULTS and depth at MAX_SEARCH_DEPTH.

    Args:
        directory: directory to search, relative to the Assignment 1
            root (or absolute, but it must stay inside it).
        keyword: keyword to look for in file names and contents.

    Returns:
        success/result(error) with matches [{path, match_type,
        first_match_line?}], match_count, search_root, and
        skipped_binary_or_large.
    """
    if not isinstance(keyword, str) or not keyword.strip():
        return _err("keyword must be a non-empty string")
    try:
        root = _resolve_within_assignment(directory)
    except ValueError as e:
        return _err(str(e))
    if not root.is_dir():
        return _err(f"directory not found: {directory}")
    kw = keyword.strip().lower()
    filename_hits: list[dict] = []
    content_hits: list[dict] = []
    skipped = 0

    def done() -> bool:
        return len(filename_hits) + len(content_hits) >= MAX_SEARCH_RESULTS

    for dirpath, dirnames, filenames in os.walk(root):
        depth = len(Path(dirpath).relative_to(root).parts)
        if depth >= MAX_SEARCH_DEPTH:
            dirnames[:] = []
            continue
        for fn in filenames:
            if done():
                break
            fp = Path(dirpath) / fn
            rel = str(fp.relative_to(ASSIGNMENT_ROOT))
            if kw in fn.lower():
                filename_hits.append({"path": rel, "match_type": "filename"})
                continue
            try:
                if fp.stat().st_size > MAX_SCAN_BYTES:
                    skipped += 1
                    continue
                raw = fp.read_bytes()
                if b"\x00" in raw[:1024]:
                    skipped += 1
                    continue
                text = raw.decode("utf-8", errors="ignore")
                if kw in text.lower():
                    line = next(
                        (l.strip() for l in text.splitlines() if kw in l.lower()), ""
                    )
                    content_hits.append(
                        {"path": rel, "match_type": "content",
                         "first_match_line": line[:160]}
                    )
            except OSError:
                skipped += 1
        if done():
            break
    matches = filename_hits + content_hits
    return _ok(
        {
            "matches": matches,
            "match_count": len(matches),
            "search_root": str(root.relative_to(ASSIGNMENT_ROOT)),
            "skipped_binary_or_large": skipped,
        },
        limit=MAX_SEARCH_RESULTS,
    )


# ---------------------------------------------------------------------------
# 4. read_text_file
# ---------------------------------------------------------------------------
def read_text_file(file_path: str) -> dict:
    """Read a UTF-8 text file that lives inside the Assignment 1 dir.

    Path traversal is prevented: the path is fully resolved (..
    collapsed, symlinks followed) and must remain inside the
    assignment directory. Size is capped at MAX_READ_BYTES.

    Args:
        file_path: path of a text file, relative to the Assignment 1
            root (or absolute but inside it).

    Returns:
        success/result(error) with content, lines, size_bytes,
        relative_path.
    """
    if not isinstance(file_path, str) or not file_path.strip():
        return _err("file_path must be a non-empty string")
    try:
        rp = _resolve_within_assignment(file_path)
    except ValueError as e:
        return _err(str(e))
    if not rp.is_file():
        return _err(f"file not found: {file_path}")
    size = rp.stat().st_size
    if size > MAX_READ_BYTES:
        return _err(f"file too large ({size} bytes > {MAX_READ_BYTES} byte limit)")
    try:
        content = rp.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return _err(f"file is not valid UTF-8 text: {file_path}")
    except OSError as e:
        return _err(f"cannot read file: {e}")
    return _ok(
        {"content": content},
        lines=len(content.splitlines()),
        size_bytes=size,
        relative_path=str(rp.relative_to(ASSIGNMENT_ROOT)),
    )


# ---------------------------------------------------------------------------
# 5. analyze_text
# ---------------------------------------------------------------------------
_STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "of", "to", "in", "on", "is",
    "are", "was", "were", "be", "for", "with", "as", "by", "at", "it",
    "this", "that", "these", "those", "we", "our", "you", "your", "all",
    "not", "no", "from", "into", "over", "under", "than", "then", "so",
    "such", "each", "any", "has", "have", "had", "do", "does", "did",
}
_WORD_RE = re.compile(r"[A-Za-z0-9']+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def analyze_text(text: str) -> dict:
    """Analyze a text: counts plus the top keywords.

    Args:
        text: the text to analyze (max MAX_ANALYZE_CHARS characters).

    Returns:
        success/result(error) with characters, characters_no_spaces,
        words (latin tokens + CJK characters), lines, sentences, and
        top_keywords [{keyword, count}] (top 10, stopwords removed).
    """
    if not isinstance(text, str):
        return _err("text must be a string")
    if not text.strip():
        return _err("text must not be empty")
    if len(text) > MAX_ANALYZE_CHARS:
        return _err(f"text too long ({len(text)} > {MAX_ANALYZE_CHARS} chars)")
    latin_words = _WORD_RE.findall(text)
    cjk_chars = _CJK_RE.findall(text)
    tokens = [w.lower() for w in latin_words if len(w) >= 2 and w.lower() not in _STOPWORDS]
    tokens.extend(cjk_chars)
    return _ok(
        {
            "characters": len(text),
            "characters_no_spaces": len(re.sub(r"\s", "", text)),
            "words": len(latin_words) + len(cjk_chars),
            "lines": len(text.splitlines()),
            "sentences": len([s for s in re.split(r"[.!?。！？]+", text) if s.strip()]),
            "top_keywords": [{"keyword": k, "count": c} for k, c in Counter(tokens).most_common(10)],
        }
    )


# Convenience for the registry and tests.
ALL_TOOLS = (get_current_datetime, calculate, search_local_files, read_text_file, analyze_text)
