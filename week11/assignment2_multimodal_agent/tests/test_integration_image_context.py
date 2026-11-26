"""EriXNet Phase 7.2 — ImageContextManager tests.

Covers the 42 spec-required cases (groups A–E) plus 7 extra edge
tests (49 total).  All fixture images are created with the existing
OpenCV dependency (``cv2.imwrite``) inside pytest ``tmp_path`` only —
nothing is ever written into data/, images/, outputs/, cache_data/ or
logs/.

Import-safety tests (E40/E41) run in a real SUBPROCESS so the
"import once per process" caching cannot mask a side effect.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEST_PYTHON = sys.executable  # the interpreter running pytest (scratch venv)

from src.integration.image_context import (  # noqa: E402
    DEFAULT_ALLOWED_EXTENSIONS,
    DEFAULT_INPUT_DIR,
    ImageContextManager,
    ImageContextResult,
)
from src.integration.task_state import ErrorCode  # noqa: E402
from src.integration.unified_request import UnifiedRequest  # noqa: E402


# ----------------------------------------------------------------- helpers
def _make_image(path: Path,
                size=(48, 32),
                color=(30, 120, 200)) -> Path:
    """Write a real, decodable test image with the frozen OpenCV dep."""
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.full((size[0], size[1], 3), color, dtype=np.uint8)
    # a bit of structure so files differ from each other
    arr[:10, :10] = (255, 255, 255)
    ok = cv2.imwrite(str(path), arr)
    assert ok, f"cv2.imwrite failed for {path}"
    return path


import cv2  # noqa: E402  (existing Phase 2 dependency)


@pytest.fixture
def base(tmp_path):
    """An empty base directory acting as the 'project' for resolution."""
    b = tmp_path / "project"
    b.mkdir()
    return b


@pytest.fixture
def two_images(base):
    """Two decodable images at base/a.png and base/b.jpg."""
    a = _make_image(base / "a.png")
    b = _make_image(base / "b.jpg", color=(20, 200, 40))
    return a, b


def _req(task_text="幫我拼接這兩張照片",
         known_inputs=None,
         task_id="req-001",
         metadata=None,
         source="text") -> UnifiedRequest:
    if source == "text":
        return UnifiedRequest.from_text(
            task_text, known_inputs=known_inputs, metadata=metadata,
            task_id=task_id)
    if source == "voice":
        return UnifiedRequest.from_voice(
            {"success": True, "text": task_text, "language": "zh",
             "backend": "fake", "synthetic_probe": False},
            known_inputs=known_inputs, metadata=metadata, task_id=task_id)
    raise ValueError(source)


def _mgr(base, input_dir=None, **kw):
    if input_dir is ...:  # sentinel: use the default ("data/input")
        return ImageContextManager(base_dir=base, **kw)
    return ImageContextManager(input_dir=input_dir, base_dir=base, **kw)


# =====================================================================
# A. known_inputs  (spec A1–A11 + 4 extra)
# =====================================================================
class TestKnownInputs:

    def test_a01_both_valid_success(self, base, two_images):
        a, b = two_images
        req = _req(known_inputs={"image1": str(a), "image2": str(b)})
        res = _mgr(base).resolve(req)
        assert res.success is True
        assert res.source == "known_inputs"
        assert res.error is None
        assert res.image_paths == [str(a), str(b)]

    def test_a02_paths_become_absolute(self, base, two_images):
        # relative against base_dir -> absolute in known_inputs
        a, b = two_images
        req = _req(known_inputs={"image1": "a.png", "image2": "b.jpg"})
        res = _mgr(base).resolve(req)
        assert res.success is True
        ki = res.request.known_inputs
        assert Path(ki["image1"]).is_absolute()
        assert Path(ki["image2"]).is_absolute()
        assert ki["image1"] == str((base / "a.png").resolve())
        assert ki["image2"] == str((base / "b.jpg").resolve())

    def test_a03_known_inputs_beats_task_text(self, base, two_images):
        a, b = two_images
        other = _make_image(base / "other.png")
        other2 = _make_image(base / "other2.jpg", color=(9, 9, 250))
        req = _req(
            task_text=f"拼接 {other} 和 {other2}",
            known_inputs={"image1": str(a), "image2": str(b)})
        res = _mgr(base).resolve(req)
        assert res.success is True
        assert res.source == "known_inputs"
        assert res.image_paths == [str(a), str(b)]  # NOT other/other2

    def test_a04_only_image1_fails_explicitly(self, base, two_images):
        a, b = two_images
        (base / "input").mkdir()
        _make_image(base / "input" / "c.png")
        _make_image(base / "input" / "d.jpg")
        req = _req(known_inputs={"image1": str(a)})
        res = _mgr(base, base / "input").resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_IMG_NOT_FOUND
        assert res.request is None
        assert res.image_paths == []
        assert "image2" in res.error.message
        # no silent fallback to the input_dir pair:
        assert res.error.details["missing_or_invalid"] == ["image2"]

    def test_a05_only_image2_fails_explicitly(self, base, two_images):
        a, b = two_images
        req = _req(known_inputs={"image2": str(b)})
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_IMG_NOT_FOUND
        assert "image1" in res.error.message
        assert res.error.details["missing_or_invalid"] == ["image1"]

    def test_a06_image1_file_missing(self, base, two_images):
        a, b = two_images
        req = _req(known_inputs={
            "image1": str(base / "nope.png"), "image2": str(b)})
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_IMG_NOT_FOUND
        assert res.error.details["path"] == str((base / "nope.png").resolve())

    def test_a07_image2_file_missing(self, base, two_images):
        a, b = two_images
        req = _req(known_inputs={
            "image1": str(a), "image2": str(base / "ghost.jpg")})
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_IMG_NOT_FOUND

    def test_a08_undecodable_image(self, base, two_images):
        a, b = two_images
        bad = base / "bad.jpg"
        bad.write_bytes(b"this is not an image at all")
        req = _req(known_inputs={"image1": str(a), "image2": str(bad)})
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_IMG_FORMAT
        assert res.error.details["raw_error"] == "cv2.imread returned None"

    def test_a09_original_request_not_modified(self, base, two_images):
        a, b = two_images
        req = _req(known_inputs={"image1": str(a), "image2": str(b),
                                 "panorama": None})
        snapshot = deepcopy(req)
        _mgr(base).resolve(req)
        assert req == snapshot  # every field byte-identical

    def test_a10_original_known_inputs_dict_not_modified(self, base,
                                                         two_images):
        a, b = two_images
        ki = {"image1": str(a), "image2": str(b), "note": "keep me"}
        req = _req(known_inputs=ki)
        snapshot = dict(ki)
        res = _mgr(base).resolve(req)
        assert ki == snapshot          # the ORIGINAL dict object is intact
        assert "note" in res.request.known_inputs
        assert res.request.known_inputs is not ki  # new dict on the copy

    def test_a11_other_known_inputs_fields_preserved(self, base,
                                                      two_images):
        a, b = two_images
        req = _req(known_inputs={
            "image1": str(a), "image2": str(b),
            "panorama": "/tmp/out/pan.png", "language_hint": "zh"})
        res = _mgr(base).resolve(req)
        ki = res.request.known_inputs
        assert ki["panorama"] == "/tmp/out/pan.png"
        assert ki["language_hint"] == "zh"
        assert ki["image1"] == str(a)
        assert ki["image2"] == str(b)

    # ------------------------------------------------------------- extra
    def test_a12_non_string_value_fails_explicitly(self, base, two_images):
        a, b = two_images
        req = _req(known_inputs={"image1": 12345, "image2": str(b)})
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_IMG_NOT_FOUND
        assert res.error.details["missing_or_invalid"] == ["image1"]

    def test_a13_resolve_rejects_non_unified_request(self, base):
        with pytest.raises(TypeError):
            _mgr(base).resolve({"task_text": "不是 UnifiedRequest"})

    def test_a14_image_paths_order_matches_slots(self, base, two_images):
        # image1 = the b file, image2 = the a file: order is KEPT
        a, b = two_images
        req = _req(known_inputs={"image1": str(b), "image2": str(a)})
        res = _mgr(base).resolve(req)
        assert res.image_paths == [str(b), str(a)]
        assert res.image1 == str(b)
        assert res.image2 == str(a)


# =====================================================================
# B. task-text explicit paths  (spec B12–B19 + 2 extra)
# =====================================================================
class TestTaskTextPaths:

    def test_b12_two_absolute_paths(self, base, two_images):
        a, b = two_images
        req = _req(task_text=f"請拼接 {a} 跟 {b} 這兩張")
        res = _mgr(base).resolve(req)
        assert res.success is True
        assert res.source == "task_text"
        assert res.image_paths == [str(a), str(b)]

    def test_b13_two_relative_paths(self, base, two_images):
        _make_image(base / "left.jpg", color=(0, 128, 255))
        _make_image(base / "right.png")
        req = _req(task_text="拼接 left.jpg 和 right.png")
        res = _mgr(base).resolve(req)
        assert res.success is True
        assert res.image_paths == [
            str((base / "left.jpg").resolve()),
            str((base / "right.png").resolve())]

    def test_b14_relative_obeys_base_dir_not_cwd(self, base, two_images):
        # same file name exists NOWHERE in the CWD; only under base_dir
        _make_image(base / "sub" / "pic.png")
        assert not (Path.cwd() / "sub" / "pic.png").exists()
        # the relative path is resolved against base_dir, not the CWD:
        req = _req(task_text=f"拼接 sub/pic.png 和 {two_images[0]}")
        res = _mgr(base).resolve(req)
        assert res.success is True
        assert res.image_paths[0] == str((base / "sub" / "pic.png").resolve())

    def test_b15_nonexistent_explicit_path(self, base, two_images):
        a, _ = two_images
        req = _req(task_text=f"拼接 /nonexistent/x.png 和 {a}")
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_IMG_NOT_FOUND
        assert "/nonexistent/x.png" in res.error.message

    def test_b16_one_path_only_is_error_not_fallback(self, base,
                                                     two_images):
        (base / "input").mkdir()
        _make_image(base / "input" / "c.png")
        _make_image(base / "input" / "d.jpg")
        req = _req(task_text=f"拼接 {two_images[0]} 這一張就好")
        res = _mgr(base, base / "input").resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_NO_IMAGE
        assert res.error.details["source_attempted"] == "task_text"

    def test_b17_three_paths_no_arbitrary_pick(self, base, two_images):
        a, b = two_images
        c = _make_image(base / "c.bmp" if _bmp_supported() else "c.png")
        req = _req(task_text=f"{a} 和 {b} 還有 {c}")
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_NO_IMAGE
        assert "Found 3 explicit image paths" in res.error.message
        assert "Exactly 2 images are required" in res.error.message
        assert len(res.error.details["explicit_paths"]) == 3

    def test_b18_unsupported_extension_not_valid(self, base, two_images):
        a, _ = two_images
        tiff = base / "doc.tiff"
        tiff.write_bytes(b"fake tiff")
        req = _req(task_text=f"拼接 {a} 和 {tiff}")
        res = _mgr(base).resolve(req)
        # the .tiff path never counts as a valid image path:
        assert res.success is False
        assert res.error.code is ErrorCode.E_NO_IMAGE
        assert res.error.details["source_attempted"] == "task_text"

    def test_b19_explicit_empty_path_fails(self, base, two_images):
        a, b = two_images
        req = _req(known_inputs={"image1": "   ", "image2": str(b)})
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_IMG_NOT_FOUND
        # explicit failure naming the offending slot (no silent fallback):
        assert "provides only image1" in res.error.message
        assert res.error.details["missing_or_invalid"] == ["image1"]

    # ------------------------------------------------------------- extra
    def test_b20_duplicate_path_counts_once(self, base, two_images):
        a, _ = two_images
        req = _req(task_text=f"拼接 {a} 和 {a}")
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_NO_IMAGE
        assert res.error.details["explicit_paths"] == [str(a)]


def _bmp_supported() -> bool:
    import tempfile
    p = Path(tempfile.gettempdir()) / f"_erixnet_bmp_probe_{pid()}.bmp"
    ok = cv2.imwrite(str(p), np.zeros((4, 4, 3), dtype=np.uint8))
    if p.exists():
        p.unlink()
    return ok


def _webp_supported() -> bool:
    import tempfile
    p = Path(tempfile.gettempdir()) / f"_erixnet_webp_probe_{pid()}.webp"
    ok = cv2.imwrite(str(p), np.zeros((4, 4, 3), dtype=np.uint8))
    if p.exists():
        p.unlink()
    return ok


def pid() -> str:
    import os
    return str(os.getpid())


# =====================================================================
# C. input_dir  (spec C20–C27 + 3 extra)
# =====================================================================
class TestInputDir:

    def _input_mgr(self, base):
        idir = base / "data" / "input"
        idir.mkdir(parents=True, exist_ok=True)
        return ImageContextManager(input_dir=idir, base_dir=base), idir

    def test_c20_exactly_two_success(self, base):
        mgr, idir = self._input_mgr(base)
        x = _make_image(idir / "x.png")
        y = _make_image(idir / "y.jpg", color=(1, 2, 3))
        res = mgr.resolve(_req())
        assert res.success is True
        assert res.source == "input_dir"
        assert res.image_paths == [str(x), str(y)]

    def test_c21_empty_dir(self, base):
        mgr, _ = self._input_mgr(base)
        res = mgr.resolve(_req())
        assert res.success is False
        assert res.error.code is ErrorCode.E_NO_IMAGE
        assert res.error.details["valid_count"] == 0

    def test_c22_one_image(self, base):
        mgr, idir = self._input_mgr(base)
        _make_image(idir / "only.png")
        res = mgr.resolve(_req())
        assert res.success is False
        assert res.error.code is ErrorCode.E_NO_IMAGE
        assert "valid count: 1" in res.error.message

    def test_c23_more_than_two(self, base):
        mgr, idir = self._input_mgr(base)
        for name in ("m1.png", "m2.jpg", "m3.png", "m4.bmp"
                     if _bmp_supported() else "m4.jpeg"):
            _make_image(idir / name)
        res = mgr.resolve(_req())
        assert res.success is False
        assert res.error.code is ErrorCode.E_NO_IMAGE
        assert ("Found 4 valid images in input_dir. Exactly 2 images are "
                "required. Please specify image1 and image2 explicitly."
                == res.error.message)

    def test_c24_missing_dir(self, base):
        mgr = ImageContextManager(input_dir=base / "no_such_dir",
                                  base_dir=base)
        res = mgr.resolve(_req())
        assert res.success is False
        assert res.error.code is ErrorCode.E_NO_IMAGE
        assert "does not exist" in res.error.message

    def test_c25_subdirectory_not_scanned(self, base):
        mgr, idir = self._input_mgr(base)
        (idir / "sub").mkdir()
        _make_image(idir / "sub" / "hidden1.png")
        _make_image(idir / "sub" / "hidden2.jpg")
        res = mgr.resolve(_req())
        assert res.success is False
        assert res.error.code is ErrorCode.E_NO_IMAGE
        assert res.error.details["valid_count"] == 0

    def test_c26_non_image_files_not_counted(self, base):
        mgr, idir = self._input_mgr(base)
        x = _make_image(idir / "x.png")
        y = _make_image(idir / "y.jpg")
        (idir / "notes.txt").write_text("read me")
        (idir / "data.csv").write_text("a,b\n1,2\n")
        (idir / "README.md").write_text("# not an image")
        res = mgr.resolve(_req())
        assert res.success is True
        assert res.image_paths == [str(x), str(y)]

    def test_c27_undecodable_not_valid(self, base):
        mgr, idir = self._input_mgr(base)
        good1 = _make_image(idir / "g1.png")
        good2 = _make_image(idir / "g2.jpg")
        (idir / "fake.png").write_bytes(b"\x89PNG garbage not an image")
        res = mgr.resolve(_req())
        assert res.success is True
        assert res.image_paths == [str(good1), str(good2)]

    # ------------------------------------------------------------- extra
    def test_c28_relative_input_dir_uses_base_dir(self, base):
        (base / "mydir").mkdir()
        x = _make_image(base / "mydir" / "x.png")
        y = _make_image(base / "mydir" / "y.png")
        mgr = ImageContextManager(input_dir="mydir", base_dir=base)
        res = mgr.resolve(_req())
        assert res.success is True
        assert res.image_paths == [str(x), str(y)]

    def test_c29_input_dir_none_disables_fallback(self, base, two_images):
        mgr = ImageContextManager(input_dir=None, base_dir=base)
        res = mgr.resolve(_req())
        assert res.success is False
        assert res.error.code is ErrorCode.E_NO_IMAGE
        assert "no input_dir is configured" in res.error.message

    def test_c30_defaults(self):
        assert DEFAULT_INPUT_DIR == "data/input"
        assert set(DEFAULT_ALLOWED_EXTENSIONS) == {
            ".png", ".jpg", ".jpeg", ".webp", ".bmp"}


# =====================================================================
# D. image validation  (spec D28–D33)
# =====================================================================
class TestValidation:

    def test_d28_png(self, base):
        p = _make_image(base / "p.png", size=(64, 40))
        img = cv2.imread(str(p), cv2.IMREAD_COLOR)
        assert img is not None and img.shape[:2] == (64, 40)

    def test_d29_jpg(self, base):
        p = _make_image(base / "p.jpg", size=(33, 55))
        img = cv2.imread(str(p), cv2.IMREAD_COLOR)
        assert img is not None and img.shape[:2] == (33, 55)

    def test_d30_webp_bmp_per_environment(self, base):
        if _webp_supported():
            p = _make_image(base / "p.webp")
            assert cv2.imread(str(p)) is not None
        else:
            pytest.skip("this OpenCV build cannot write WebP")
        if _bmp_supported():
            p = _make_image(base / "p.bmp")
            assert cv2.imread(str(p)) is not None
        else:
            pytest.skip("this OpenCV build cannot write BMP")

    def test_d31_zero_byte_file(self, base, two_images):
        a, b = two_images
        zero = base / "zero.png"
        zero.write_bytes(b"")
        req = _req(known_inputs={"image1": str(a), "image2": str(zero)})
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_IMG_FORMAT

    def test_d32_spoofed_extension(self, base, two_images):
        a, b = two_images
        spoof = base / "photo.jpg"
        spoof.write_bytes(b"JPEG-ISH TEXT, NOT ENCODED DATA")
        req = _req(known_inputs={"image1": str(spoof), "image2": str(b)})
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_IMG_FORMAT

    def test_d33_corrupt_png_explicit_error(self, base, two_images):
        a, b = two_images
        corrupt = base / "corrupt.png"
        # valid PNG signature, then garbage: decodes to None -> E_IMG_FORMAT
        # (must NOT be silently treated as E_NO_IMAGE)
        corrupt.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00\xff\x13\x37" * 40)
        assert cv2.imread(str(corrupt)) is None
        req = _req(known_inputs={"image1": str(a), "image2": str(corrupt)})
        res = _mgr(base).resolve(req)
        assert res.success is False
        assert res.error.code is ErrorCode.E_IMG_FORMAT
        assert "cannot be decoded" in res.error.message


# =====================================================================
# E. integration compatibility  (spec E34–E42)
# =====================================================================
class TestIntegration:

    def test_e34_consistent_result_type(self, base, two_images):
        a, b = two_images
        ok_req = _req(known_inputs={"image1": str(a), "image2": str(b)})
        ok = _mgr(base).resolve(ok_req)
        assert isinstance(ok, ImageContextResult)
        assert ok.success is True and ok.request is not None

        bad = _mgr(base).resolve(_req())
        assert isinstance(bad, ImageContextResult)  # same type on failure
        assert bad.success is False and bad.error is not None

    def test_e35_task_text_preserved_verbatim(self, base, two_images):
        a, b = two_images
        text = f"請幫我拼接 {a} 與 {b}，保留原始檔名"
        req = _req(task_text=text)
        res = _mgr(base).resolve(req)
        assert res.request.task_text == text

    def test_e36_task_id_preserved(self, base, two_images):
        a, b = two_images
        req = _req(known_inputs={"image1": str(a), "image2": str(b)},
                   task_id="my-fixed-id")
        res = _mgr(base).resolve(req)
        assert res.request.task_id == "my-fixed-id"

    def test_e37_source_preserved(self, base, two_images):
        a, b = two_images
        req = _req(source="voice",
                   known_inputs={"image1": str(a), "image2": str(b)})
        res = _mgr(base).resolve(req)
        assert res.request.source == "voice"

    def test_e38_metadata_preserved(self, base, two_images):
        a, b = two_images
        meta = {"stt": {"backend": "fake", "synthetic_probe": False},
                "note": "hello"}
        req = _req(known_inputs={"image1": str(a), "image2": str(b)},
                   metadata=meta)
        res = _mgr(base).resolve(req)
        assert res.request.metadata == meta

    def test_e39_known_inputs_agent_ready(self, base, two_images):
        a, b = two_images
        req = _req(known_inputs={"image1": str(a), "image2": str(b)})
        res = _mgr(base).resolve(req)
        ki = res.request.known_inputs
        # exactly the keys the frozen Phase 4 agent consumes
        # (src/agent.py run(task, known_inputs)): image1 / image2
        for key in ("image1", "image2"):
            assert key in ki
            assert isinstance(ki[key], str)
            p = Path(ki[key])
            assert p.is_absolute()
            assert p.is_file()
            assert cv2.imread(ki[key]) is not None

    def _subprocess(self, code: str, cwd):
        return subprocess.run(
            [TEST_PYTHON, "-c", code],
            cwd=str(cwd), capture_output=True, text=True,
            env={"PATH": "/usr/bin:/bin", "CUDA_VISIBLE_DEVICES": ""},
            timeout=120)

    def test_e40_import_no_whisper_subprocess(self, tmp_path):
        code = (
            "import sys; sys.path.insert(0, %r)\n"
            "import src.integration.image_context\n"
            "print('WHISPER_LOADED=' + str('faster_whisper' in sys.modules))\n"
            % str(PROJECT_ROOT))
        r = self._subprocess(code, tmp_path)
        assert r.returncode == 0, r.stderr
        assert "WHISPER_LOADED=False" in r.stdout

    def test_e41_import_creates_no_files_subprocess(self, tmp_path):
        code = (
            "import sys, os\n"
            "sys.path.insert(0, %r)\n"
            "before = set(os.listdir('.'))\n"
            "import src.integration.image_context\n"
            "after = set(os.listdir('.'))\n"
            "print('NEW_FILES=' + str(sorted(after - before)))\n"
            % str(PROJECT_ROOT))
        r = self._subprocess(code, tmp_path)
        assert r.returncode == 0, r.stderr
        assert "NEW_FILES=[]" in r.stdout

    def test_e42_resolve_never_modifies_original_images(self, base,
                                                        two_images):
        a, b = two_images
        digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
        before = {str(a): digest(a), str(b): digest(b)}
        req = _req(known_inputs={"image1": str(a), "image2": str(b)})
        _mgr(base).resolve(req)
        after = {str(a): digest(a), str(b): digest(b)}
        assert before == after
