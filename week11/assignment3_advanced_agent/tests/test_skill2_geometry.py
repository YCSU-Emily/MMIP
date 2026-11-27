"""Tests for Skill 2: image_geometry_transform (discovery + real execution)."""

import hashlib
import json
from pathlib import Path

import cv2
import pytest

from tests.conftest import A3_ROOT, run_skill_cli
from erixnet_a3.skill_registry import SkillRegistry

SCRIPT = (A3_ROOT / "skills/image_geometry_transform" /
          "scripts/geometry_transform.py")


def _run(input_path, output_path, op, *extra):
    args = ["--input", str(input_path), "--output", str(output_path),
            "--op", op] + list(extra)
    p = run_skill_cli(SCRIPT, *args)
    return p, json.loads(p.stdout)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# ---------------------------------------------------------------- discovery
def test_skill_discovery():
    reg = SkillRegistry()
    assert "image_geometry_transform" in reg.names()


def test_skill_md_frontmatter():
    reg = SkillRegistry()
    m = reg.metadata("image_geometry_transform")
    assert m["name"] == "image_geometry_transform"
    assert m["entrypoint"] == "scripts/geometry_transform.py"
    ops = m["inputs"]["op"].get("values")
    assert set(ops) == {"resize", "crop", "rotate", "perspective", "align"}


# ------------------------------------------------------------------- resize
def test_resize_width(input_img, out_dir):
    out = out_dir / "resize_1024.jpg"
    p, res = _run(input_img, out, "resize", "--width", "1024")
    assert p.returncode == 0
    assert res["status"] == "ok"
    assert res["after"]["width"] == 1024
    # height derived from aspect ratio
    ratio = res["before"]["height"] / res["before"]["width"]
    assert abs(res["after"]["height"] - 1024 * ratio) <= 2
    img = cv2.imread(str(out))
    assert img is not None and img.shape[1] == 1024


def test_resize_needs_exactly_one_dim(input_img, out_dir):
    p, res = _run(input_img, out_dir / "r_none.jpg", "resize")
    assert p.returncode == 1
    assert res["status"] == "error"
    assert "exactly one of --width/--height" in res["error"]


def test_resize_bad_size(input_img, out_dir):
    p, res = _run(input_img, out_dir / "r_bad.jpg", "resize",
                  "--width", "0")
    assert p.returncode == 1
    assert res["status"] == "error"


# --------------------------------------------------------------------- crop
def test_crop(input_img, out_dir):
    out = out_dir / "crop_half.jpg"
    p, res = _run(input_img, out, "crop", "--box", "0,0,1000,1000")
    assert p.returncode == 0
    assert res["status"] == "ok"
    assert res["after"] == {"width": 1000, "height": 1000}


def test_crop_out_of_bounds(input_img, out_dir):
    p, res = _run(input_img, out_dir / "crop_oob.jpg", "crop",
                  "--box", "50000,0,100,100")
    assert p.returncode == 1
    assert res["status"] == "error"
    assert "out of bounds" in res["error"]


def test_crop_bad_box_format(input_img, out_dir):
    for box in ("0,0,100", "a,b,c,d", "0,0,-50,100"):
        p, res = _run(input_img, out_dir / ("crop_bad_%s.jpg" % box[0]),
                      "crop", "--box", box)
        assert p.returncode == 1
        assert res["status"] == "error", box


# ------------------------------------------------------------------- rotate
def test_rotate_90(input_img, out_dir):
    out = out_dir / "rot_90.jpg"
    p, res = _run(input_img, out, "rotate", "--angle", "90")
    assert p.returncode == 0
    assert res["status"] == "ok"
    # 90-degree rotation swaps width/height (expand)
    assert res["after"]["width"] == res["before"]["height"]
    assert res["after"]["height"] == res["before"]["width"]


def test_rotate_bad_angle(input_img, out_dir):
    p, res = _run(input_img, out_dir / "rot_bad.jpg", "rotate")
    assert p.returncode == 1
    assert res["status"] == "error"


# ---------------------------------------------------------------- perspective
def test_perspective_shear(input_img, out_dir):
    out = out_dir / "persp_shear.jpg"
    p, res = _run(input_img, out, "perspective",
                  "--matrix", "1,0.1,0,0,1,0,0,0,1")
    assert p.returncode == 0
    assert res["status"] == "ok"
    img = cv2.imread(str(out))
    assert img is not None
    # a 10% horizontal shear widens the canvas
    assert res["after"]["width"] > res["before"]["width"]


def test_perspective_singular_matrix(input_img, out_dir):
    p, res = _run(input_img, out_dir / "persp_sing.jpg", "perspective",
                  "--matrix", "1,0,0,0,1,0,0,0,0")
    assert p.returncode == 1
    assert res["status"] == "error"
    assert "singular" in res["error"]


def test_perspective_nan_matrix(input_img, out_dir):
    p, res = _run(input_img, out_dir / "persp_nan.jpg", "perspective",
                  "--matrix", "1,0,0,0,1,0,nan,0,1")
    assert p.returncode == 1
    assert res["status"] == "error"
    assert "non-finite" in res["error"]


def test_perspective_wrong_arity(input_img, out_dir):
    p, res = _run(input_img, out_dir / "persp_arity.jpg", "perspective",
                  "--matrix", "1,0,0,0,1,0")
    assert p.returncode == 1
    assert res["status"] == "error"
    assert "9 numbers" in res["error"]


# -------------------------------------------------------------------- align
def test_align_recovers_known_translation(align_input, align_ref, out_dir):
    """Ground truth: align_input = real_left shifted by dx=+25, dy=+15.
    Phase correlation must recover the inverse translation to match ref."""
    out = out_dir / "aligned.jpg"
    p, res = _run(align_input, out, "align", "--ref", str(align_ref))
    assert p.returncode == 0
    assert res["status"] == "ok"
    dx, dy = res["translation"]["dx"], res["translation"]["dy"]
    # input is ref shifted by (+25,+15); aligning input back onto ref needs
    # (-25,-15). Accept integer-pixel accuracy with 1px tolerance.
    assert abs(dx - (-25)) <= 1, "dx=%r" % dx
    assert abs(dy - (-15)) <= 1, "dy=%r" % dy
    img = cv2.imread(str(out))
    assert img is not None


def test_align_missing_ref(input_img, out_dir):
    p, res = _run(input_img, out_dir / "align_noref.jpg", "align")
    assert p.returncode == 1
    assert res["status"] == "error"
    assert "ref" in res["error"].lower()


# ---------------------------------------------------------------- safety
def test_original_never_modified(input_img, out_dir):
    before = _sha(input_img)
    out = out_dir / "safety_resize.jpg"
    p, res = _run(input_img, out, "resize", "--width", "512")
    assert res["status"] == "ok"
    assert _sha(input_img) == before, "original input was modified!"


def test_output_must_differ_from_input(input_img):
    p, res = _run(input_img, input_img, "resize", "--width", "512")
    assert p.returncode == 1
    assert res["status"] == "error"
    assert "differ from input" in res["error"]
    # and the original is intact
    assert cv2.imread(str(input_img)) is not None


def test_never_overwrite_existing_output(input_img, out_dir):
    out = out_dir / "no_overwrite.jpg"
    out.write_bytes(b"\xff\xd8\xff" + b"0" * 100)
    sha_before = _sha(out)
    p, res = _run(input_img, out, "resize", "--width", "512")
    assert p.returncode == 1
    assert res["status"] == "error"
    assert "overwrite" in res["error"]
    assert _sha(out) == sha_before
