"""Tests for Skill 1: image_quality_analysis (discovery + real execution)."""

import json
import os
import sys
from pathlib import Path

import pytest

from tests.conftest import A3_ROOT, run_skill_cli
from erixnet_a3.skill_registry import SkillRegistry

SCRIPT = A3_ROOT / "skills/image_quality_analysis/scripts/quality_analysis.py"


def _run(input_path, out_json=None):
    args = ["--input", str(input_path)]
    if out_json:
        args += ["--output-json", str(out_json)]
    p = run_skill_cli(SCRIPT, *args)
    return p, json.loads(p.stdout)


# ---------------------------------------------------------------- discovery
def test_skill_discovery():
    reg = SkillRegistry()
    assert "image_quality_analysis" in reg.names()


def test_skill_md_frontmatter():
    reg = SkillRegistry()
    m = reg.metadata("image_quality_analysis")
    assert m["name"] == "image_quality_analysis"
    assert m["description"]
    assert m["entrypoint"] == "scripts/quality_analysis.py"
    assert m["inputs"]["image"]["required"] is True
    assert "type" in m["outputs"]["report"]


# ------------------------------------------------------------------- normal
def test_normal_image_analysis(input_img):
    p, rep = _run(input_img)
    assert p.returncode == 0
    assert rep["status"] == "ok"
    res = rep["resolution"]
    assert res["width"] > 0 and res["height"] > 0
    assert 0 <= rep["brightness"]["mean"] <= 255
    assert rep["brightness"]["p95"] >= rep["brightness"]["mean"]
    assert rep["contrast"]["std"] > 0
    assert rep["sharpness"]["laplacian_var"] > 0
    assert rep["noise"]["sigma_est"] > 0
    assert isinstance(rep["verdict"]["pass"], bool)
    # the real photo is sharp & well-lit -> no blur / low_light flag
    assert rep["sharpness"]["blur"] is False
    assert rep["brightness"]["low_light"] is False


def test_analysis_not_fixed_numbers(input_img, blur_img):
    """Every reported value must come from the pixels (no fabricated consts)."""
    _, rep_a = _run(input_img)
    _, rep_b = _run(blur_img)
    assert rep_a["sharpness"]["laplacian_var"] != rep_b["sharpness"]["laplacian_var"]
    assert rep_a["noise"]["sigma_est"] != rep_b["noise"]["sigma_est"]


def test_blur_detection(blur_img):
    _, rep = _run(blur_img)
    assert rep["status"] == "ok"
    assert rep["sharpness"]["blur"] is True
    assert "blur" in rep["verdict"]["issues"][0]
    assert rep["verdict"]["pass"] is False


def test_low_light_detection(lowlight_img):
    _, rep = _run(lowlight_img)
    assert rep["status"] == "ok"
    assert rep["brightness"]["low_light"] is True
    assert any("low light" in i for i in rep["verdict"]["issues"])


def test_noisy_image_detection(noisy_img):
    _, rep = _run(noisy_img)
    assert rep["status"] == "ok"
    # sigma=20 synthetic noise must push the estimate above the real photo's
    _, rep_clean = _run(A3_ROOT / "workspace/input/real_left.jpg")
    assert rep["noise"]["sigma_est"] > rep_clean["noise"]["sigma_est"]


# ------------------------------------------------------------------- output
def test_json_output_file(input_img, out_dir):
    out_json = out_dir / "quality_report_test.json"
    p, rep = _run(input_img, out_json)
    assert p.returncode == 0
    assert out_json.is_file(), "JSON report file must be written"
    on_disk = json.loads(out_json.read_text(encoding="utf-8"))
    assert on_disk["status"] == "ok"
    assert on_disk["sharpness"]["laplacian_var"] == rep["sharpness"]["laplacian_var"]


def test_json_output_never_overwrites(input_img, out_dir):
    out_json = out_dir / "quality_report_nooverwrite.json"
    out_json.write_text("{}", encoding="utf-8")
    p, rep = _run(input_img, out_json)
    assert rep["status"] == "error"
    assert "overwrite" in rep["error"]
    assert json.loads(out_json.read_text(encoding="utf-8")) == {}


# -------------------------------------------------------------------- errors
def test_error_input_missing_file(tmp_path):
    p, rep = _run(tmp_path / "does_not_exist.jpg")
    assert p.returncode == 1
    assert rep["status"] == "error"
    assert "not found" in rep["error"]


def test_error_input_not_an_image(tmp_path):
    bad = tmp_path / "not_an_image.jpg"
    bad.write_text("this is plain text, not an image", encoding="utf-8")
    p, rep = _run(bad)
    assert p.returncode == 1
    assert rep["status"] == "error"
    assert "not a decodable image" in rep["error"]


def test_python_api(input_img):
    # direct import path (skill scripts importable as a package-free module)
    sys.path.insert(0, str(A3_ROOT))
    import importlib
    mod = importlib.import_module(
        "skills.image_quality_analysis.scripts.quality_analysis")
    rep = mod.analyze_image(str(input_img))
    assert rep["status"] == "ok"
    assert rep["resolution"]["width"] > 0
