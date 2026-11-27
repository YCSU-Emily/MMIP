"""Bridge to the frozen Assignment 2 codebase (read-only).

A2's modules use absolute imports like ``from src.audio import ...`` and
its package is named ``src``. A3 therefore adds A2's root to ``sys.path``
and imports A2 strictly as a consumer. Nothing in A3 ever writes into the
A2 tree.
"""

import sys
from pathlib import Path

A3_ROOT = Path(__file__).resolve().parent.parent
A2_ROOT = A3_ROOT.parent / "assignment2_multimodal_agent"
A2_SHA_BASELINE = A2_ROOT / "backup_phase76" / "phase76_baseline.sha256"


def ensure_a2_path() -> Path:
    """Put A2's root on sys.path (idempotent). Returns the A2 root."""
    if not A2_ROOT.is_dir():
        raise FileNotFoundError(
            "Assignment 2 root not found at %r — A3 depends on it" % A2_ROOT)
    p = str(A2_ROOT)
    if p not in sys.path:
        sys.path.insert(0, p)
    return A2_ROOT


def a2_sha_baseline_path() -> Path:
    return A2_SHA_BASELINE


def ensure_a3_root_on_path() -> None:
    p = str(A3_ROOT)
    if p not in sys.path:
        sys.path.insert(0, p)
