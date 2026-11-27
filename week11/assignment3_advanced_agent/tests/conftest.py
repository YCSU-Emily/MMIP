"""A3 test configuration: sys.path setup + shared fixtures.

A2 is imported read-only (its root is put on sys.path so A2's own
``src.*`` imports resolve); A3's package is ``erixnet_a3`` (never ``src``).
"""

import subprocess
import sys
from pathlib import Path

import pytest

A3_ROOT = Path(__file__).resolve().parent.parent
A2_ROOT = A3_ROOT.parent / "assignment2_multimodal_agent"

for p in (str(A3_ROOT), str(A2_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

WORKSPACE = A3_ROOT / "workspace"
INPUT_DIR = WORKSPACE / "input"
OUTPUT_DIR = WORKSPACE / "output"
MANIFEST = WORKSPACE / "manifest.json"


@pytest.fixture(scope="session")
def assets() -> dict:
    """Test images; generated once per session (deterministic)."""
    if not (INPUT_DIR / "real_left.jpg").is_file():
        subprocess.run(
            [sys.executable, str(A3_ROOT / "scripts" / "make_test_assets.py")],
            check=True, cwd=str(A3_ROOT))
    manifest = {}
    if MANIFEST.is_file():
        import json
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return manifest


@pytest.fixture()
def input_img(assets) -> Path:
    return INPUT_DIR / "real_left.jpg"


@pytest.fixture()
def input_img_right(assets) -> Path:
    return INPUT_DIR / "real_right.jpg"


@pytest.fixture()
def blur_img(assets) -> Path:
    return INPUT_DIR / "blur_real.jpg"


@pytest.fixture()
def lowlight_img(assets) -> Path:
    return INPUT_DIR / "lowlight_real.jpg"


@pytest.fixture()
def noisy_img(assets) -> Path:
    return INPUT_DIR / "noisy_real.jpg"


@pytest.fixture()
def align_input(assets) -> Path:
    return INPUT_DIR / "align_input.jpg"


@pytest.fixture()
def align_ref(assets) -> Path:
    return INPUT_DIR / "align_ref.jpg"


@pytest.fixture()
def out_dir() -> Path:
    """Unique output dir per test call (no stale files, no collisions)."""
    import os
    import time
    d = OUTPUT_DIR / "pytest" / (
        time.strftime("%Y%m%d_%H%M%S") + "_" + os.urandom(2).hex())
    d.mkdir(parents=True, exist_ok=True)
    return d


def run_skill_cli(script: Path, *args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *map(str, args)],
        capture_output=True, text=True, cwd=str(A3_ROOT), timeout=300)


# P1-B.1/P1-B.2: register the session-scoped evidence integrity guard
# for the whole tests/ tree so the snapshot is taken at pytest session
# start. The implementation lives in tests/evidence_guard_impl.py, a
# NON-TEST module pytest never collects (so it auto-registers nowhere);
# this conftest import is therefore the ONLY fixture registration:
# exactly one session snapshot and one teardown comparison per session.
from tests.evidence_guard_impl import (  # noqa: F401
    evidence_integrity_guard,
)
