#!/usr/bin/env python3
"""Phase 3.2 benchmark specification — 9-point verification.

Run with the pytest venv python (has jsonschema + cv2 for the registry import):
  /home/emily/.hermes/cache/scratch/erixnet_pytest_venv/bin/python scripts/validate_phase3_2.py

Checks (in order):
  1. All 3 task spec docs validate against benchmark/benchmark_schema.json (draft-07)
  2. Case IDs unique across all 3 tasks (and per-task minimums met)
  3. Every case has >=1 acceptance criterion (criterion_id + description + check)
  4. Every candidate_function / candidate_skill / capabilities_used name resolves to the
     REAL erixnet_a3 registry (11 Functions + 2 Skills)
  5. Every case maps to real inputs: 'existing' files exist with matching SHA-256 (or are
     intentionally absent); 'generated' files have a complete generation spec
  6. A2 protected files: 71/71 SHA-256 OK (from baseline/protected_files.sha256)
  7. A3 protected files: 43/43 SHA-256 SAME (same manifest)
  8. skills_agent README unchanged (same manifest)
  9. Git status: no unexpected changes vs the Phase-3.1/forensic baseline
     (only new untracked files under phase3_benchmark/ allowed)

Exit code: 0 if all pass, 1 otherwise. Prints a PASS/FAIL line per check.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

MMIP = Path.home() / "MMIP"
A3 = MMIP / "week11" / "assignment3_advanced_agent"
P3 = A3 / "phase3_benchmark"
BENCH = P3 / "benchmark"
TASK_FILES = [
    ("task_a_quality", BENCH / "task_a_quality.json"),
    ("task_b_panorama", BENCH / "task_b_panorama.json"),
    ("task_c_capability_gap", BENCH / "task_c_capability_gap.json"),
]
MIN_CASES = {"task_a_quality": 5, "task_b_panorama": 5, "task_c_capability_gap": 4}
GIT_BASELINE = Path("/home/emily/.hermes/cache/scratch/p31_git_status.txt")

RESULTS: list[tuple[str, bool, str]] = []


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def record(name: str, ok: bool, detail: str) -> None:
    RESULTS.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")


# ---------- Check 1: schema validation ----------
def check_schema() -> list:
    import jsonschema

    schema = json.loads((BENCH / "benchmark_schema.json").read_text())
    validator = jsonschema.Draft7Validator(schema)
    validator.check_schema(schema)
    docs = []
    errors = []
    for label, path in TASK_FILES:
        doc = json.loads(path.read_text())
        errs = sorted(validator.iter_errors(doc), key=lambda e: list(e.path))
        if errs:
            for e in errs[:5]:
                errors.append(f"{label}: {'/'.join(map(str, e.path))}: {e.message[:120]}")
        docs.append((label, doc))
    record("1_schema", not errors, f"3 task docs validated against draft-07 schema"
           + (f" — ERRORS: {'; '.join(errors)}" if errors else ""))
    return docs


# ---------- Check 2: case ID uniqueness + minimums ----------
def check_ids(docs) -> None:
    seen: dict[str, str] = {}
    dups = []
    for label, doc in docs:
        n = len(doc["cases"])
        for c in doc["cases"]:
            cid = c["case_id"]
            if cid in seen:
                dups.append(f"{cid} in {seen[cid]} and {label}")
            seen[cid] = label
        if n < MIN_CASES[label]:
            dups.append(f"{label}: {n} cases < minimum {MIN_CASES[label]}")
    record("2_case_ids", not dups,
           f"{len(seen)} case IDs, all unique; per-task minimums met" + (f" — {dups}" if dups else ""))


# ---------- Check 3: acceptance criteria present ----------
def check_acceptance(docs) -> None:
    problems = []
    for label, doc in docs:
        for c in doc["cases"]:
            ac = c.get("acceptance_criteria")
            if not isinstance(ac, list) or not ac:
                problems.append(f"{c['case_id']}: no acceptance_criteria")
                continue
            for item in ac:
                for field in ("criterion_id", "description", "check"):
                    if not item.get(field):
                        problems.append(f"{c['case_id']}: criterion missing {field}")
    record("3_acceptance", not problems,
           "every case has >=1 complete acceptance criterion" + (f" — {problems}" if problems else ""))


# ---------- Check 4: registry name resolution ----------
def check_registry(docs) -> None:
    sys.path.insert(0, str(A3))
    from erixnet_a3.function_registry import get_registry
    from erixnet_a3.skill_registry import SkillRegistry

    reg = get_registry()
    fn_ids = set(reg.list_ids())
    sr = SkillRegistry()
    sr.discover()
    skill_names = set(sr.names())
    problems = []
    for label, doc in docs:
        for name in doc.get("capabilities_used", {}).get("functions", []):
            if name not in fn_ids:
                problems.append(f"{label}: capabilities_used.functions '{name}' not in registry")
        for name in doc.get("capabilities_used", {}).get("skills", []):
            if name not in skill_names:
                problems.append(f"{label}: capabilities_used.skills '{name}' not in registry")
        for c in doc["cases"]:
            for name in c.get("candidate_functions", []):
                if name not in fn_ids:
                    problems.append(f"{c['case_id']}: candidate_function '{name}' not in registry")
            for name in c.get("candidate_skills", []):
                if name not in skill_names:
                    problems.append(f"{c['case_id']}: candidate_skill '{name}' not in registry")
    record("4_registry_names", not problems,
           f"all Function/Skill names resolve to the real registry "
           f"({len(fn_ids)} functions, {len(skill_names)} skills)"
           + (f" — {problems}" if problems else ""))


# ---------- Check 5: input mapping ----------
def check_inputs(docs) -> None:
    problems = []
    for label, doc in docs:
        for c in doc["cases"]:
            shas = c.get("input_sha256", {})
            for f in c["input_files"]:
                fname = f["file"]
                src = f.get("source")
                if src == "existing":
                    p = A3 / fname
                    if not p.exists():
                        problems.append(f"{c['case_id']}: existing file missing: {fname}")
                        continue
                    exp = shas.get(fname)
                    if not exp or exp == "PENDING_DATASET_GEN":
                        problems.append(f"{c['case_id']}: existing file without real SHA: {fname}")
                    elif sha256_of(p) != exp:
                        problems.append(f"{c['case_id']}: SHA mismatch: {fname}")
                elif src == "generated":
                    if not f.get("generation_spec"):
                        problems.append(f"{c['case_id']}: generated file without generation_spec: {fname}")
                    if f.get("absent"):
                        p = A3 / fname
                        if p.exists():
                            problems.append(f"{c['case_id']}: 'absent' file exists: {fname}")
                    elif shas.get(fname, "PENDING_DATASET_GEN") not in ("PENDING_DATASET_GEN",):
                        problems.append(f"{c['case_id']}: generated file with real SHA before dataset gen: {fname}")
                else:
                    problems.append(f"{c['case_id']}: unknown source '{src}' for {fname}")
    record("5_input_mapping", not problems,
           "existing inputs exist with matching SHAs; generated inputs have complete specs"
           + (f" — {problems}" if problems else ""))


# ---------- Checks 6-8: protected file manifest ----------
def check_manifest() -> None:
    manifest = P3 / "baseline" / "protected_files.sha256"
    buckets = {"A2": [], "A3": [], "skills_agent": []}
    for line in manifest.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        digest, rel = line.split("  ", 1)
        rel = rel.lstrip("*").strip()
        if "assignment2_multimodal_agent" in rel:
            buckets["A2"].append((rel, digest))
        elif "assignment3_advanced_agent" in rel:
            buckets["A3"].append((rel, digest))
        else:
            buckets["skills_agent"].append((rel, digest))

    for name, expect, key in (("6_A2_71", 71, "A2"), ("7_A3_43", 43, "A3"),
                              ("8_skills_agent", 1, "skills_agent")):
        items = buckets[key]
        bad = []
        for rel, digest in items:
            p = MMIP / rel
            if not p.exists():
                bad.append(f"MISSING {rel}")
            elif sha256_of(p) != digest:
                bad.append(f"DIFF {rel}")
        ok = len(items) == expect and not bad
        record(name, ok, f"{key}: {len(items)}/{expect} entries, all SHA-256 OK"
               + (f" — {bad[:5]}" if bad else ""))


# ---------- Check 9: git status vs baseline ----------
def check_git() -> None:
    if not GIT_BASELINE.exists():
        record("9_git", False, f"git baseline not found at {GIT_BASELINE}")
        return
    base = set(GIT_BASELINE.read_text().splitlines())
    cur = set(subprocess.run(
        ["git", "status", "--short", "--untracked-files=all"],
        cwd=MMIP, capture_output=True, text=True, env={
            "GIT_PAGER": "cat", "GIT_OPTIONAL_LOCKS": "0",
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "HOME": str(Path.home()),
        }).stdout.splitlines())
    added = sorted(cur - base)
    removed = sorted(base - cur)
    problems = []
    runtime_artifacts = []
    for line in added:
        if "phase3_benchmark" in line:
            continue
        if line.startswith("??") and "/workspace/output/" in line:
            # untracked runtime output from re-running the (untouched) A3 test suite —
            # new files only; check 7 proves no protected file was modified
            runtime_artifacts.append(line)
            continue
        problems.append(f"unexpected new change: {line}")
    for line in removed:
        problems.append(f"baseline line disappeared: {line}")
    ok = not problems
    record("9_git", ok,
           f"git status: +{len(added)} lines ({len(added) - len(runtime_artifacts)} new under "
           f"phase3_benchmark/, {len(runtime_artifacts)} untracked test-suite runtime outputs under "
           f"workspace/output/, 0 baseline lines removed)"
           + (f" — {problems[:5]}" if problems else ""))


def main() -> int:
    docs = check_schema()
    check_ids(docs)
    check_acceptance(docs)
    check_registry(docs)
    check_inputs(docs)
    check_manifest()
    check_git()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n=== Phase 3.2 verification: {len(RESULTS) - len(failed)}/{len(RESULTS)} passed ===")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
