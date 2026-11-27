"""P1-B.2: Evidence Integrity Guard test module (sanity test only).

The ``evidence_integrity_guard`` fixture is NOT defined here anymore.
It lives in ``tests/evidence_guard_impl.py`` (a non-test module that
pytest never collects, so it auto-registers nowhere) and is registered
exactly once — by ``tests/conftest.py`` — as the session-scoped
autouse guard for the whole tests/ tree.

This module keeps only the original sanity test, assertions unchanged.
"""

from tests.evidence_guard_impl import EVIDENCE_DIR, _evidence_hashes


def test_guard_snapshot_sane():
    """Sanity: the evidence dir exists and the snapshot is non-empty."""
    assert EVIDENCE_DIR.is_dir()
    snap = _evidence_hashes()
    assert snap, "evidence/ is empty — guard cannot protect it"
    assert "evidence/function_execution_evidence.json" in snap
