"""P1-B.2: Evidence Integrity Guard implementation module.

This is a NON-TEST module: it does not match pytest's test-file
patterns (test_*.py / *_test.py), so pytest never collects it and its
fixture auto-registers NOWHERE on its own. The fixture is registered
exactly once — by ``tests/conftest.py`` — as the session-scoped
autouse guard for the whole tests/ tree (one session snapshot, one
teardown comparison).

P1-B.1 Evidence Integrity Guard (session-scoped).

Responsibility (per authorization): DETECT integrity changes to the
FORMAL evidence directory during a pytest session — new, removed or
modified files — and fail the suite with the concrete diff.

Explicit non-goals (per authorization):
* This guard does NOT auto-restore evidence.
* This guard does NOT auto-overwrite any formal evidence.
* This guard does NOT claim to block all possible file writes; its
  responsibility is to detect integrity changes and report them.

The snapshot is taken at session start and compared at session end, so
only writes that happen DURING the pytest session are flagged. Manual,
out-of-session evidence maintenance (e.g. the explicit evidence
generation script) is outside this check by design.
"""

import hashlib
from pathlib import Path

import pytest

A3_ROOT = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = A3_ROOT / "evidence"


def _evidence_hashes() -> dict:
    """Map of relative path -> sha256 for every file under evidence/."""
    out = {}
    if not EVIDENCE_DIR.is_dir():
        return out
    for p in sorted(EVIDENCE_DIR.rglob("*")):
        if p.is_file():
            rel = p.relative_to(A3_ROOT).as_posix()
            out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _format_diff(before: dict, after: dict) -> str:
    lines = ["formal evidence (evidence/) was modified during the pytest session:"]
    modified = sorted(
        k for k in after if k in before and before[k] != after[k])
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    for k in modified:
        lines.append("  MODIFIED: %s (before=%s after=%s)"
                     % (k, before[k][:16], after[k][:16]))
    for k in added:
        lines.append("  ADDED:    %s" % k)
    for k in removed:
        lines.append("  REMOVED:  %s" % k)
    if not (modified or added or removed):
        lines.append("  (no difference found — should not happen)")
    lines.append("Formal evidence must be maintained ONLY by the explicit "
                 "evidence generation script (scripts/"
                 "update_function_execution_evidence.py), never by tests. "
                 "This guard detects changes; it does not restore them.")
    return "\n".join(lines)


@pytest.fixture(scope="session", autouse=True)
def evidence_integrity_guard():
    """Snapshot evidence/ at session start; assert unchanged at end."""
    before = _evidence_hashes()
    yield
    after = _evidence_hashes()
    if before != after:
        pytest.fail(_format_diff(before, after))
