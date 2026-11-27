"""Tests for skill_registry.py: discovery, parsing, validation, errors."""

import textwrap
from pathlib import Path

import pytest

from erixnet_a3.skill_registry import SkillRegistry, SkillRegistryError
from tests.conftest import A3_ROOT


def test_two_skills_discovered():
    reg = SkillRegistry()
    assert reg.count() == 2
    assert reg.names() == ["image_geometry_transform",
                           "image_quality_analysis"]


def test_metadata_fields():
    reg = SkillRegistry()
    for name in reg.names():
        m = reg.metadata(name)
        assert m["name"] == name
        assert isinstance(m["description"], str) and m["description"]
        assert m["entrypoint"].endswith(".py")
        assert isinstance(m["inputs"], dict)
        assert isinstance(m["outputs"], dict)


def test_entrypoints_exist():
    reg = SkillRegistry()
    for name in reg.names():
        ep = reg.entrypoint(name)
        assert ep.is_file(), name


def test_full_content_for_agent():
    reg = SkillRegistry()
    full = reg.full_content("image_quality_analysis")
    assert full["metadata"]["name"] == "image_quality_analysis"
    body = full["body"]
    # SKILL.md must teach the agent the required things
    for token in ("何時使用", "何時不使用", "如何執行", "輸出格式",
                  "常見錯誤"):
        assert token in body, "SKILL.md missing section %r" % token
    full2 = reg.full_content("image_geometry_transform")
    assert "使用範例" in full2["body"] or "範例" in full2["body"]
    # real usage examples must reference actual CLI invocations
    assert "--input" in full2["body"] and "--op" in full2["body"]


def test_unknown_skill_raises():
    reg = SkillRegistry()
    with pytest.raises(KeyError):
        reg.get("no_such_skill")


def _write(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content), encoding="utf-8")


GOOD_MD = """\
---
name: {name}
version: "1.0"
description: test skill
category: vision
entrypoint: scripts/run.py
inputs:
  image: {{type: image_path, required: true}}
outputs:
  result: {{type: json, required: true}}
---
# body
"""


def _good_skill(root: Path, name="good_skill"):
    _write(root / name / "SKILL.md", GOOD_MD.format(name=name))
    _write(root / name / "scripts/run.py", "print('ok')\n")


def test_valid_custom_skill_root(tmp_path):
    _good_skill(tmp_path)
    reg = SkillRegistry(skills_dir=tmp_path)
    assert reg.names() == ["good_skill"]


def test_missing_skill_md_reported(tmp_path):
    (tmp_path / "bad_dir").mkdir(parents=True)
    with pytest.raises(SkillRegistryError) as ei:
        SkillRegistry(skills_dir=tmp_path)
    assert "SKILL.md missing" in str(ei.value)
    assert "bad_dir" in str(ei.value)


def test_frontmatter_without_closing_delimiter(tmp_path):
    d = tmp_path / "no_close"
    _write(d / "SKILL.md", """\
---
name: no_close
description: x
entrypoint: scripts/run.py
inputs:
  a: {type: t, required: true}
outputs:
  b: {type: t}
""")  # no closing ---
    with pytest.raises(SkillRegistryError) as ei:
        SkillRegistry(skills_dir=tmp_path)
    assert "closing" in str(ei.value)


def test_missing_required_field(tmp_path):
    d = tmp_path / "missing_field"
    _write(d / "SKILL.md", """\
---
name: missing_field
version: "1.0"
entrypoint: scripts/run.py
inputs:
  a: {type: t, required: true}
outputs:
  b: {type: t}
---
body
""")  # description missing
    with pytest.raises(SkillRegistryError) as ei:
        SkillRegistry(skills_dir=tmp_path)
    assert "description" in str(ei.value)


def test_name_dir_mismatch(tmp_path):
    _good_skill(tmp_path, name="real_dir")
    # now break the name field
    p = tmp_path / "real_dir" / "SKILL.md"
    p.write_text(p.read_text(encoding="utf-8").replace(
        "name: real_dir", "name: other_name"), encoding="utf-8")
    with pytest.raises(SkillRegistryError) as ei:
        SkillRegistry(skills_dir=tmp_path)
    assert "does not match directory name" in str(ei.value)


def test_missing_entrypoint_file(tmp_path):
    _good_skill(tmp_path)
    (tmp_path / "good_skill" / "scripts" / "run.py").unlink()
    with pytest.raises(SkillRegistryError) as ei:
        SkillRegistry(skills_dir=tmp_path)
    assert "entrypoint file not found" in str(ei.value)


def test_entrypoint_syntax_error(tmp_path):
    _good_skill(tmp_path)
    _write(tmp_path / "good_skill" / "scripts/run.py",
           "def broken(:\n")
    with pytest.raises(SkillRegistryError) as ei:
        SkillRegistry(skills_dir=tmp_path)
    assert "syntax error" in str(ei.value)


def test_missing_skills_dir(tmp_path):
    with pytest.raises(SkillRegistryError) as ei:
        SkillRegistry(skills_dir=tmp_path / "does_not_exist")
    assert "not found" in str(ei.value)
