"""Skill Registry — discover, parse, validate Agent Skills (Phase 2).

A Skill is a directory under ``skills/`` containing:
  SKILL.md          YAML frontmatter + agent-facing markdown body
  scripts/          executable entrypoint script (Python, stdlib+cv2/numpy)
  examples/         (recommended) input/expected-output samples

Registry contract:
* auto-discovers ``*/SKILL.md`` under the skills root
* parses frontmatter with PyYAML (strict)
* validates required fields, name<->dir consistency, entrypoint existence
* ANY format error is raised as ``SkillRegistryError`` listing every
  concrete problem — skills are never silently skipped.
"""

import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from erixnet_a3 import a2_compat

REQUIRED_FIELDS = ("name", "description", "entrypoint", "inputs", "outputs")
REQUIRED_INPUT_SPEC_KEYS = ("type", "required")


class SkillRegistryError(Exception):
    """Raised with ALL concrete problems found (never silently ignored)."""


def _split_frontmatter(text: str, where: str) -> Tuple[Dict[str, Any], str]:
    if not text.startswith("---"):
        raise SkillRegistryError(
            "%s: frontmatter must start with '---' on the first line" % where)
    parts = text.split("\n")
    # find closing '---'
    end = None
    for i in range(1, len(parts)):
        if parts[i].strip() == "---":
            end = i
            break
    if end is None:
        raise SkillRegistryError("%s: frontmatter closing '---' not found"
                                 % where)
    raw = "\n".join(parts[1:end])
    body = "\n".join(parts[end + 1:])
    try:
        meta = yaml.safe_load(raw)
    except yaml.YAMLError as e:
        raise SkillRegistryError("%s: YAML frontmatter parse error: %s"
                                 % (where, e))
    if not isinstance(meta, dict):
        raise SkillRegistryError(
            "%s: frontmatter must be a YAML mapping, got %s"
            % (where, type(meta).__name__))
    return meta, body


class SkillRegistry:
    def __init__(self, skills_dir: Optional[Path] = None):
        self.skills_dir = Path(skills_dir) if skills_dir else (
            a2_compat.A3_ROOT / "skills")
        self._skills: Dict[str, Dict[str, Any]] = {}
        self._bodies: Dict[str, str] = {}
        self.discover()

    # ------------------------------------------------------------- discovery
    def discover(self) -> Dict[str, Dict[str, Any]]:
        """Scan skills_dir; raise SkillRegistryError listing every problem."""
        if not self.skills_dir.is_dir():
            raise SkillRegistryError(
                "skills directory not found: %r" % self.skills_dir)
        self._skills = {}
        self._bodies = {}
        problems: List[str] = []
        skill_dirs = sorted(
            d for d in self.skills_dir.iterdir()
            if d.is_dir() and not d.name.startswith("."))
        for d in skill_dirs:
            md = d / "SKILL.md"
            if not md.is_file():
                problems.append("%s: SKILL.md missing" % d.name)
                continue
            try:
                meta, body = _split_frontmatter(
                    md.read_text(encoding="utf-8"), where=str(md))
                self._validate(d, meta)
                name = meta["name"]
                if name in self._skills:
                    problems.append(
                        "%s: duplicate skill name %r" % (d.name, name))
                    continue
                entry = dict(meta)
                entry["_dir"] = str(d)
                entry["_path"] = str(md)
                self._skills[name] = entry
                self._bodies[name] = body
            except SkillRegistryError as e:
                problems.append(str(e))
        if not skill_dirs:
            problems.append("%s: no skill directories found" % self.skills_dir)
        if problems:
            raise SkillRegistryError(
                "skill registry validation failed with %d problem(s):\n  - %s"
                % (len(problems), "\n  - ".join(problems)))
        return self._skills

    def _validate(self, d: Path, meta: Dict[str, Any]) -> None:
        problems: List[str] = []
        for f in REQUIRED_FIELDS:
            if f not in meta or meta[f] in (None, ""):
                problems.append("%s/SKILL.md: missing required field %r"
                                % (d.name, f))
        if problems:
            raise SkillRegistryError(
                "; ".join(problems))
        if meta["name"] != d.name:
            problems.append(
                "%s/SKILL.md: name %r does not match directory name %r"
                % (d.name, meta["name"], d.name))
        # inputs / outputs must be mappings with sane per-entry specs
        for field_name in ("inputs", "outputs"):
            spec = meta[field_name]
            if not isinstance(spec, dict):
                problems.append(
                    "%s/SKILL.md: %r must be a mapping, got %s"
                    % (d.name, field_name, type(spec).__name__))
                continue
            for k, v in spec.items():
                if not isinstance(v, dict):
                    problems.append(
                        "%s/SKILL.md: %s[%r] must be a mapping, got %s"
                        % (d.name, field_name, k, type(v).__name__))
                    continue
                if "type" not in v:
                    problems.append(
                        "%s/SKILL.md: %s[%r] missing 'type'"
                        % (d.name, field_name, k))
                if field_name == "inputs" and "required" not in v:
                    problems.append(
                        "%s/SKILL.md: inputs[%r] missing 'required'"
                        % (d.name, k))
        # entrypoint
        ep = meta["entrypoint"]
        if not isinstance(ep, str) or not ep.endswith(".py"):
            problems.append(
                "%s/SKILL.md: entrypoint must be a .py path, got %r"
                % (d.name, ep))
        else:
            ep_path = d / ep
            if not ep_path.is_file():
                problems.append(
                    "%s/SKILL.md: entrypoint file not found: %s"
                    % (d.name, ep))
            else:
                try:
                    compile(ep_path.read_text(encoding="utf-8"), str(ep_path),
                            "exec")
                except SyntaxError as e:
                    problems.append(
                        "%s/SKILL.md: entrypoint has a syntax error: %s"
                        % (d.name, e))
        if problems:
            raise SkillRegistryError("; ".join(problems))

    # ------------------------------------------------------------------ query
    def names(self) -> List[str]:
        return sorted(self._skills)

    def count(self) -> int:
        return len(self._skills)

    def get(self, name: str) -> Dict[str, Any]:
        if name not in self._skills:
            raise KeyError(
                "unknown skill %r; discovered: %s"
                % (name, ", ".join(self.names()) or "<none>"))
        return dict(self._skills[name])

    def metadata(self, name: str) -> Dict[str, Any]:
        m = self.get(name)
        return {k: v for k, v in m.items() if not k.startswith("_")}

    def full_content(self, name: str) -> Dict[str, Any]:
        """Full skill content for agent consumption: metadata + body."""
        return {"metadata": self.metadata(name),
                "body": self._bodies.get(name, ""),
                "dir": self.get(name)["_dir"],
                "skill_md_path": self.get(name)["_path"]}

    def entrypoint(self, name: str) -> Path:
        m = self.get(name)
        return Path(m["_dir"]) / m["entrypoint"]

    def list_metadata(self) -> List[Dict[str, Any]]:
        return [self.metadata(n) for n in self.names()]
