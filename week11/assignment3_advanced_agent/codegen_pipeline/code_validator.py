"""AST 程式碼驗證器（spec「程式碼安全機制」之靜態層）。

允許：import numpy / numpy as np / PIL.Image / math
      （pathlib 不允許 — 其 read_text/write_text 會形成任意檔案讀寫面）
禁止：其餘一切 import；eval/exec/compile；builtin open；getattr/delattr；
      globals/locals/vars/breakpoint/exit/quit/input；任何 __dunder__ 屬性存取；
      檔案 API（Image.open / .save / np.load / np.save / np.fromfile /
      np.savetxt）的第一參數必須是字面串 "input.png" 或 "output.png"
      （封閉任意路徑存取面；相對路徑 + 固定 cwd = 檔案位置限制）。
      超長/超深碼（sanity bound）。

注意（誠實記錄）：AST allowlist 不等於完整沙箱。本環境無法啟用
user/net namespace（實測 EPERM），故執行層僅有 程序級隔離 +
RLIMIT 資源限制 + timeout + 執行後完整性檢查（見 sandbox_executor.py）。
不宣稱具備 OS 層完整隔離。
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import List

ALLOWED_MODULE_PREFIXES = ("numpy", "PIL", "math")
FORBIDDEN_BUILTINS = {
    "eval", "exec", "compile", "open", "getattr", "setattr", "delattr",
    "globals", "locals", "vars", "breakpoint", "exit", "quit", "input",
    "__import__",
}
MAX_LEN = 20_000
MAX_STMTS = 300

#: 檔案位置限制：這些檔案 API 只允許讀寫沙箱內固定的相對路徑
_FILE_APIS = {
    ("PIL", "open"): {"input.png"},
    ("PIL", "save"): {"output.png"},
    ("numpy", "load"): {"input.npy"},
    ("numpy", "save"): {"output.npy"},
    ("numpy", "fromfile"): {"input.npy"},
    ("numpy", "savetxt"): {"output.txt"},
}
ALLOWED_FILE_PATHS = {"input.png", "output.png", "input.npy", "output.npy", "output.txt"}


@dataclass
class ValidationReport:
    passed: bool
    violations: List[str] = field(default_factory=list)
    imports: List[str] = field(default_factory=list)
    calls: List[str] = field(default_factory=list)
    statements: int = 0
    length: int = 0


def _module_allowed(name: str) -> bool:
    top = name.split(".")[0]
    return top in ALLOWED_MODULE_PREFIXES


def validate(code: str) -> ValidationReport:
    rep = ValidationReport(passed=True, length=len(code))
    if len(code) > MAX_LEN:
        rep.violations.append(f"code length {len(code)} > {MAX_LEN}")
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        rep.passed = False
        rep.violations.append(f"syntax error: {e}")
        return rep

    rep.statements = sum(
        1 for _ in ast.walk(tree) if isinstance(_, ast.stmt)
    )
    if rep.statements > MAX_STMTS:
        rep.violations.append(f"statements {rep.statements} > {MAX_STMTS}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                rep.imports.append(a.name)
                if not _module_allowed(a.name):
                    rep.violations.append(f"forbidden import: {a.name!r}")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level and node.level > 0:
                rep.violations.append(f"relative import from {mod!r} (level {node.level})")
            elif not _module_allowed(mod):
                rep.violations.append(f"forbidden import from {mod!r}")
            else:
                rep.imports.append(mod)
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                name = func.id
                rep.calls.append(name)
                if name in FORBIDDEN_BUILTINS:
                    rep.violations.append(f"forbidden builtin call: {name}")
            elif isinstance(func, ast.Attribute):
                rep.calls.append(func.attr)
                if func.attr.startswith("__") and func.attr.endswith("__"):
                    rep.violations.append(f"dunder method call: {func.attr}")
                if func.attr in ("system", "popen", "run", "call", "spawn"):
                    rep.violations.append(f"suspicious method call: {func.attr}")
                # 檔案位置限制：open/save/load/fromfile/savetxt 的首參數
                # 必須是沙箱內固定相對路徑的字面串（無法靜態確認即拒）
                if func.attr in ("open", "save", "load", "fromfile", "savetxt"):
                    if (
                        not node.args
                        or not isinstance(node.args[0], ast.Constant)
                        or not isinstance(node.args[0].value, str)
                        or node.args[0].value not in ALLOWED_FILE_PATHS
                    ):
                        rep.violations.append(
                            f"file api {func.attr!r} must take a literal path "
                            f"from {sorted(ALLOWED_FILE_PATHS)} (got "
                            f"{ast.dump(node.args[0])[:80] if node.args else 'no arg'})"
                        )
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                rep.violations.append(f"dunder attribute access: {node.attr}")
        elif isinstance(node, (ast.Import,)):
            pass

    rep.passed = not rep.violations
    return rep
