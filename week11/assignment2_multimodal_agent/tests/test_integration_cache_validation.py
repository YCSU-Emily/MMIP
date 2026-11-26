"""EriXNet Phase 7.4 — stale-path protection tests.

Layer 1 (unit): fake cached registry + fake cache + tmp_path — covers
spec §9 sections A–F (valid HIT, stale HIT, fresh failure, other
tools, logging integration, flow integration).

Layer 2 (real): the REAL ToolRegistry + REAL CachedToolRegistry +
REAL CacheManager + REAL stitch_images/evaluate_stitch, with an
isolated tmp_path cache dir and synthetic images (spec §11).  The
formal outputs/ and cache_data/ are never touched.

Layer 3 (control): the raw CachedToolRegistry WITHOUT the adapter is
shown to reproduce the stale-path bug — proving the fix, not just the
fake-registry tests, is what changes behavior.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from src.cache.cache_executor import CachedToolRegistry  # noqa: E402
from src.cache.cache_key import generate_cache_key  # noqa: E402
from src.cache.cache_manager import CacheManager  # noqa: E402
from src.integration.cache_validation import (  # noqa: E402
    F6_TOOL_NAME,
    STALE_DECODE_FAILED,
    STALE_EMPTY_PATH,
    STALE_FILE_NOT_FOUND,
    STALE_INVALID_DIMENSIONS,
    STALE_INVALID_STRUCTURE,
    STALE_MISSING_PATH,
    STALE_NOT_A_FILE,
    CacheValidationResult,
    ValidatingCachedToolRegistry,
    validate_f6_result,
)
from src.integration.orchestrator import LoggingToolRegistry  # noqa: E402
from src.tool_registry import ToolRegistry  # noqa: E402

H_IDENTITY = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]


# ----------------------------------------------------------------- helpers
def write_png(path, w=32, h=24, color=(10, 20, 30)):
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:, :] = color
    ok = cv2.imwrite(str(path), img)
    assert ok
    return Path(path)


def f6_result(path, w=32, h=24, pop_path=False, path_value=None,
              width=None, height=None):
    r = {
        "success": True, "panorama": None,
        "panorama_path": (path_value if path_value is not None
                          else (str(path) if path is not None else None)),
        "panorama_width": w if width is None else width,
        "panorama_height": h if height is None else height,
        "canvas_bounds": [0.0, 0.0, float(w), float(h)],
        "translation": [0, 0], "overlap_pixels": 0, "channels": 3,
        "summary": "panorama %dx%d" % (w, h), "error": None,
    }
    if pop_path:
        r.pop("panorama_path")
    return r


def hit_envelope(result, key="hitkey123",
                 note="reused stored result; function NOT re-executed"):
    return {"success": True, "tool_name": F6_TOOL_NAME, "result": result,
            "error": None, "cache": {"status": "hit", "key": key,
                                     "note": note}}


def miss_envelope(result, key="misskey456", note=None):
    cache = {"status": "miss", "key": key}
    if note:
        cache["note"] = note
    return {"success": True, "tool_name": F6_TOOL_NAME, "result": result,
            "error": None, "cache": cache}


class FakeCache:
    def __init__(self):
        self.deleted = []
        self.entries = set()

    def delete(self, key):
        self.deleted.append(key)
        self.entries.discard(key)
        return True

    def exists(self, key):
        return key in self.entries


class FakeCachedRegistry:
    """Mimics CachedToolRegistry: pops preset envelopes in call order."""

    def __init__(self, envelopes, cache, events=None):
        self._envelopes = list(envelopes)
        self.cache = cache
        self.calls = []
        self.call_log = []
        self.events = events  # shared event list (or None)

    def _note(self, tag):
        if self.events is not None:
            self.events.append(tag)

    def execute_tool(self, name, arguments):
        self.calls.append((name, arguments))
        self._note("call:%d" % len(self.calls))
        env = (self._envelopes.pop(0) if self.envelopes_left()
               else {"success": False, "tool_name": name, "result": None,
                     "error": "no preset envelope (unexpected call)",
                     "cache": {"status": "miss", "key": None}})
        self.call_log.append({"tool": name,
                              "cache_status": env.get("cache", {}).get("status")})
        return env

    def envelopes_left(self):
        return bool(self._envelopes)

    # passthroughs
    def list_tools(self):
        return [F6_TOOL_NAME]

    def get_tool(self, name):
        return name

    def get_tool_schema(self, name):
        return {}

    def validate_arguments(self, name, arguments):
        return (True, [])

    def reset_call_log(self):
        self.call_log = []


def make_world(tmp_path, envelopes, events=None, base_dir=None):
    cache = FakeCache()
    inner = FakeCachedRegistry(envelopes, cache, events=events)
    adapter = ValidatingCachedToolRegistry(inner, base_dir=base_dir)
    return SimpleNamespace(cache=cache, inner=inner, adapter=adapter,
                           events=events, args=None)


def f6_args(pano_path):
    return {"image1": "/x/a.png", "image2": "/x/b.png",
            "homography": H_IDENTITY, "save_path": str(pano_path)}


class FakeLogger:
    def __init__(self):
        self.events = []

    def log_tool_execution(self, task_id, tool_name, result):
        self.events.append((task_id, tool_name, dict(result or {})))

    def log_state_transition(self, task_id, transition):
        pass

    def log_task_result(self, task_id, result):
        pass


# =====================================================================
# validate_f6_result — pure unit tests
# =====================================================================
class TestValidationFunction:

    def test_v01_valid_file(self, tmp_path):
        p = write_png(tmp_path / "p.png", w=32, h=24)
        v = validate_f6_result(f6_result(p), f6_args(p))
        assert v.valid is True and v.reason is None and v.path == str(p)

    def test_v02_missing_path_field(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        v = validate_f6_result(f6_result(p, pop_path=True), f6_args(p))
        assert v.valid is False and v.reason == STALE_MISSING_PATH

    def test_v03_empty_path_none(self, tmp_path):
        v = validate_f6_result(f6_result(None, path_value=None),
                               f6_args("/x/whatever.png"))
        assert v.valid is False and v.reason == STALE_EMPTY_PATH

    def test_v04_empty_path_blank(self, tmp_path):
        v = validate_f6_result(f6_result(None, path_value="   "),
                               f6_args("/x/whatever.png"))
        assert v.valid is False and v.reason == STALE_EMPTY_PATH

    def test_v05_file_not_found(self, tmp_path):
        ghost = tmp_path / "ghost.png"
        v = validate_f6_result(f6_result(ghost, path_value=str(ghost)),
                               f6_args(ghost))
        assert v.valid is False and v.reason == STALE_FILE_NOT_FOUND

    def test_v06_not_a_file(self, tmp_path):
        d = tmp_path / "somedir"
        d.mkdir()
        v = validate_f6_result(f6_result(d, path_value=str(d)),
                               f6_args(d))
        assert v.valid is False and v.reason == STALE_NOT_A_FILE

    def test_v07_zero_byte_file(self, tmp_path):
        p = tmp_path / "zero.png"
        p.write_bytes(b"")
        v = validate_f6_result(f6_result(p, path_value=str(p)), f6_args(p))
        assert v.valid is False and v.reason == STALE_DECODE_FAILED

    def test_v08_garbage_bytes_file(self, tmp_path):
        p = tmp_path / "junk.png"
        p.write_bytes(b"this is definitely not a PNG" * 5)
        v = validate_f6_result(f6_result(p, path_value=str(p)), f6_args(p))
        assert v.valid is False and v.reason == STALE_DECODE_FAILED

    def test_v09_dimension_mismatch(self, tmp_path):
        p = write_png(tmp_path / "small.png", w=10, h=8)
        r = f6_result(p, width=32, height=24)  # claims 32x24, file is 10x8
        v = validate_f6_result(r, f6_args(p))
        assert v.valid is False and v.reason == STALE_INVALID_DIMENSIONS

    def test_v10_result_not_dict(self, tmp_path):
        v = validate_f6_result(["not", "a", "dict"], f6_args("/x/p.png"))
        assert v.valid is False and v.reason == STALE_INVALID_STRUCTURE

    def test_v11_missing_width_field(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        r = f6_result(p)
        r.pop("panorama_width")
        v = validate_f6_result(r, f6_args(p))
        assert v.valid is False and v.reason == STALE_INVALID_STRUCTURE

    def test_v12_zero_dimensions_declared(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        v = validate_f6_result(f6_result(p, width=0, height=24),
                               f6_args(p))
        assert v.valid is False and v.reason == STALE_INVALID_STRUCTURE

    def test_v13_no_save_path_no_file_promised(self, tmp_path):
        # legitimate in-process success: no save_path -> no file check
        r = f6_result(None, path_value=None)
        v = validate_f6_result(r, {"image1": "/a", "image2": "/b",
                                   "homography": H_IDENTITY})
        assert v.valid is True and v.reason is None

    def test_v14_relative_path_via_base_dir(self, tmp_path):
        sub = tmp_path / "sub"
        sub.mkdir()
        p = write_png(sub / "rel.png", w=16, h=12)
        r = f6_result(None, path_value="rel.png", w=16, h=12)
        v = validate_f6_result(r, {"save_path": "rel.png"},
                               base_dir=str(sub))
        assert v.valid is True

    def test_v15_absolute_path(self, tmp_path):
        p = write_png(tmp_path / "abs.png")
        v = validate_f6_result(f6_result(p, path_value=str(p)),
                               f6_args(p), base_dir=str(tmp_path / "elsewhere"))
        assert v.valid is True

    def test_v16_dataclass_fields(self):
        v = CacheValidationResult(True, "/a/b.png", None)
        assert v.valid is True and v.path == "/a/b.png" and v.reason is None
        v2 = CacheValidationResult(False, None, STALE_FILE_NOT_FOUND)
        assert v2.valid is False and v2.reason == "file_not_found"


# =====================================================================
# A. valid cache HIT — unchanged behavior
# =====================================================================
class TestValidHit:

    def test_a01_hit_valid_no_rerun_envelope_untouched(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        world = make_world(tmp_path,
                           [hit_envelope(f6_result(p))],
                           events=[])
        out = world.adapter.execute_tool(F6_TOOL_NAME, f6_args(p))
        assert out["cache"]["status"] == "hit"
        assert out["success"] is True
        assert world.inner.calls.count(
            (F6_TOOL_NAME, f6_args(p))) == 1  # executed exactly once
        assert world.cache.deleted == []

    def test_a02_hit_decodable_returns_same_object(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        env = hit_envelope(f6_result(p))
        world = make_world(tmp_path, [env])
        out = world.adapter.execute_tool(F6_TOOL_NAME, f6_args(p))
        assert out is env  # the ORIGINAL cached envelope, unchanged

    def test_a03_hit_single_inner_call(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        world = make_world(tmp_path, [hit_envelope(f6_result(p))],
                           events=[])
        world.adapter.execute_tool(F6_TOOL_NAME, f6_args(p))
        assert world.events == ["call:1"]
        assert len(world.inner.calls) == 1

    def test_a04_envelope_fields_preserved(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        world = make_world(tmp_path, [hit_envelope(f6_result(p))])
        out = world.adapter.execute_tool(F6_TOOL_NAME, f6_args(p))
        assert set(out.keys()) == {"success", "tool_name", "result",
                                   "error", "cache"}
        assert out["tool_name"] == F6_TOOL_NAME
        assert out["error"] is None
        assert out["result"] == f6_result(p)
        assert out["cache"] == {"status": "hit", "key": "hitkey123",
                                "note": "reused stored result; "
                                        "function NOT re-executed"}

    def test_a05_hit_status_and_note_unchanged(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        world = make_world(tmp_path, [hit_envelope(f6_result(p))])
        out = world.adapter.execute_tool(F6_TOOL_NAME, f6_args(p))
        assert out["cache"]["status"] == "hit"
        assert out["cache"]["note"] == \
            "reused stored result; function NOT re-executed"


# =====================================================================
# B. stale cache — reject, precise invalidation, one re-execution
# =====================================================================
def _stale_dir(p):
    d = p / "d"
    d.mkdir()
    return f6_result(d, path_value=str(d))


def _stale_zero_byte(p):
    z = p / "z.png"
    z.write_bytes(b"")
    return f6_result(z, path_value=str(z))


def _stale_garbage(p):
    g = p / "g.png"
    g.write_bytes(b"not a png")
    return f6_result(g, path_value=str(g))


def _stale_dim_mismatch(p):
    m = write_png(p / "m.png", w=10, h=8)
    return f6_result(m, path_value=str(m))


STALE_CASES = [
    # (name, stale-result builder, expected reason)
    ("missing_field",
     lambda p: f6_result(p, pop_path=True),
     STALE_MISSING_PATH),
    ("empty_none",
     lambda p: f6_result(p, path_value=None),
     STALE_EMPTY_PATH),
    ("empty_blank",
     lambda p: f6_result(p, path_value="   "),
     STALE_EMPTY_PATH),
    ("file_not_found",
     lambda p: f6_result(p / "gone.png", path_value=str(p / "gone.png")),
     STALE_FILE_NOT_FOUND),
    ("points_to_directory", _stale_dir, STALE_NOT_A_FILE),
    ("zero_byte_file", _stale_zero_byte, STALE_DECODE_FAILED),
    ("garbage_file", _stale_garbage, STALE_DECODE_FAILED),
    ("dimension_mismatch", _stale_dim_mismatch, STALE_INVALID_DIMENSIONS),
]


@pytest.mark.parametrize("case_name,stale_builder,reason", STALE_CASES,
                         ids=[c[0] for c in STALE_CASES])
class TestStaleHit:

    def test_b13_stale_cache_rejected(self, tmp_path, case_name,
                                      stale_builder, reason):
        stale = stale_builder(tmp_path)
        fresh_p = write_png(tmp_path / "fresh.png")
        stale_env = hit_envelope(stale, key="STALEKEY")
        fresh_env = miss_envelope(f6_result(fresh_p), key="FRESHKEY")
        world = make_world(tmp_path, [stale_env, fresh_env], events=[])
        out = world.adapter.execute_tool(
            F6_TOOL_NAME, f6_args(fresh_p))
        # the caller receives the FRESH result, never the stale one:
        assert out is fresh_env
        assert out["result"]["panorama_path"] == str(fresh_p)
        assert reason in STALE_REASONS_SET

    def test_b14_precise_invalidation_of_exact_entry(self, tmp_path,
                                                     case_name,
                                                     stale_builder, reason):
        stale = stale_builder(tmp_path)
        fresh_p = write_png(tmp_path / "fresh.png")
        world = make_world(
            tmp_path,
            [hit_envelope(stale, key="STALEKEY"),
             miss_envelope(f6_result(fresh_p), key="FRESHKEY")],
            events=[])
        world.adapter.execute_tool(F6_TOOL_NAME, f6_args(fresh_p))
        # EXACTLY the stale entry, deleted exactly once:
        assert world.cache.deleted == ["STALEKEY"]
        # exactly two inner calls: HIT probe + one fresh execution
        assert world.events == ["call:1", "call:2"]

    def test_b15_fresh_f6_executed_exactly_once(self, tmp_path, case_name,
                                                stale_builder, reason):
        stale = stale_builder(tmp_path)
        fresh_p = write_png(tmp_path / "fresh.png")
        world = make_world(
            tmp_path,
            [hit_envelope(stale, key="STALEKEY"),
             miss_envelope(f6_result(fresh_p), key="FRESHKEY")],
            events=[])
        world.adapter.execute_tool(F6_TOOL_NAME, f6_args(fresh_p))
        assert len(world.inner.calls) == 2  # HIT probe + ONE fresh run
        assert world.events == ["call:1", "call:2"]

    def test_b16_fresh_panorama_path_correct(self, tmp_path, case_name,
                                             stale_builder, reason):
        stale = stale_builder(tmp_path)
        fresh_p = write_png(tmp_path / "fresh.png")
        world = make_world(
            tmp_path,
            [hit_envelope(stale, key="STALEKEY"),
             miss_envelope(f6_result(fresh_p), key="FRESHKEY")])
        out = world.adapter.execute_tool(F6_TOOL_NAME, f6_args(fresh_p))
        assert out["result"]["panorama_path"] == str(fresh_p)
        assert out["success"] is True

    def test_b17_fresh_result_readable(self, tmp_path, case_name,
                                       stale_builder, reason):
        stale = stale_builder(tmp_path)
        fresh_p = write_png(tmp_path / "fresh.png")
        world = make_world(
            tmp_path,
            [hit_envelope(stale, key="STALEKEY"),
             miss_envelope(f6_result(fresh_p), key="FRESHKEY")])
        out = world.adapter.execute_tool(F6_TOOL_NAME, f6_args(fresh_p))
        img = cv2.imread(out["result"]["panorama_path"],
                         cv2.IMREAD_UNCHANGED)
        assert img is not None and img.size > 0

    def test_b18_stale_entry_not_reread(self, tmp_path, case_name,
                                        stale_builder, reason):
        stale = stale_builder(tmp_path)
        fresh_p = write_png(tmp_path / "fresh.png")
        events = []
        cache = FakeCache()

        class DeletingCache(FakeCache):
            def delete(self, key):
                events.append("delete:%s" % key)
                return super().delete(key)

        cache2 = DeletingCache()
        inner = FakeCachedRegistry(
            [hit_envelope(stale, key="STALEKEY"),
             miss_envelope(f6_result(fresh_p), key="FRESHKEY")],
            cache2, events=events)
        adapter = ValidatingCachedToolRegistry(inner)
        adapter.execute_tool(F6_TOOL_NAME, f6_args(fresh_p))
        # ordering: first call (stale HIT) -> delete exact key ->
        # second call (true fresh execution; the stale entry is gone)
        assert events == ["call:1", "delete:STALEKEY", "call:2"]


STALE_REASONS_SET = frozenset({
    STALE_MISSING_PATH, STALE_EMPTY_PATH, STALE_FILE_NOT_FOUND,
    STALE_NOT_A_FILE, STALE_DECODE_FAILED, STALE_INVALID_DIMENSIONS,
    STALE_INVALID_STRUCTURE,
})


# =====================================================================
# C. fresh execution failure — no infinite retry, no faked success
# =====================================================================
class TestFreshFailure:

    def _stale_hit(self, tmp_path):
        ghost = tmp_path / "gone.png"
        return hit_envelope(f6_result(ghost, path_value=str(ghost)),
                            key="STALEKEY")

    def test_c19_fresh_exception_envelope_returned_as_is(self, tmp_path):
        fresh = {"success": False, "tool_name": F6_TOOL_NAME,
                 "result": None,
                 "error": "execution error: RuntimeError: boom",
                 "cache": {"status": "miss", "key": "FRESHKEY"}}
        world = make_world(tmp_path, [self._stale_hit(tmp_path), fresh])
        out = world.adapter.execute_tool(
            F6_TOOL_NAME, f6_args(tmp_path / "f.png"))
        assert out is fresh
        assert out["success"] is False
        assert len(world.inner.calls) == 2  # no further retries

    def test_c20_fresh_tool_level_failure_returned_as_is(self, tmp_path):
        # tool ran but failed: no file written, result.success False
        fresh = {"success": True, "tool_name": F6_TOOL_NAME,
                 "result": {"success": False, "panorama": None,
                            "panorama_path": None, "error": "cv2.imwrite "
                            "failed for /x/f.png"},
                 "error": None,
                 "cache": {"status": "miss", "key": "FRESHKEY"}}
        world = make_world(tmp_path, [self._stale_hit(tmp_path), fresh])
        out = world.adapter.execute_tool(
            F6_TOOL_NAME, f6_args(tmp_path / "f.png"))
        assert out is fresh  # the REAL tool failure, untouched
        assert out["result"]["success"] is False
        assert "cv2.imwrite failed" in out["result"]["error"]
        assert len(world.inner.calls) == 2

    def test_c21_fresh_success_but_file_still_missing(self, tmp_path):
        ghost = tmp_path / "gone.png"
        fresh = miss_envelope(f6_result(ghost, path_value=str(ghost)),
                              key="FRESHKEY")
        world = make_world(tmp_path, [self._stale_hit(tmp_path), fresh])
        out = world.adapter.execute_tool(
            F6_TOOL_NAME, f6_args(tmp_path / "f.png"))
        # must NOT be returned as success:
        assert out["success"] is False
        assert out["result"] is None
        assert "stale cache entry rejected (file_not_found)" in out["error"]
        assert "file_not_found" in out["error"]
        assert out["cache"]["status"] == "miss"
        assert "invalidated" in out["cache"]["note"]
        assert len(world.inner.calls) == 2  # exactly one re-execution

    def test_c22_fresh_success_but_undecodable(self, tmp_path):
        (tmp_path / "bad.png").write_bytes(b"not a png at all")
        fresh = miss_envelope(f6_result(tmp_path / "bad.png",
                                        path_value=str(tmp_path / "bad.png")),
                              key="FRESHKEY")
        world = make_world(tmp_path, [self._stale_hit(tmp_path), fresh])
        out = world.adapter.execute_tool(
            F6_TOOL_NAME, f6_args(tmp_path / "f.png"))
        assert out["success"] is False
        assert "decode_failed" in out["error"]
        assert len(world.inner.calls) == 2

    def test_c23_fresh_result_structure_incomplete(self, tmp_path):
        p = write_png(tmp_path / "ok.png")
        r = f6_result(p)
        r.pop("panorama_width")  # incomplete structure
        fresh = miss_envelope(r, key="FRESHKEY")
        world = make_world(tmp_path, [self._stale_hit(tmp_path), fresh])
        out = world.adapter.execute_tool(
            F6_TOOL_NAME, f6_args(p))
        assert out["success"] is False
        assert "invalid_result_structure" in out["error"]
        assert len(world.inner.calls) == 2

    def test_c24_no_infinite_retry_even_if_everything_is_stale(self, tmp_path):
        ghost = tmp_path / "gone.png"
        envelopes = [hit_envelope(f6_result(ghost, path_value=str(ghost)),
                                  key="STALEKEY"),
                     miss_envelope(f6_result(ghost, path_value=str(ghost)),
                                   key="FRESHKEY")]
        world = make_world(tmp_path, envelopes)
        out = world.adapter.execute_tool(
            F6_TOOL_NAME, f6_args(tmp_path / "f.png"))
        assert out["success"] is False
        assert len(world.inner.calls) == 2  # hard stop after one rerun

    def test_c25_original_stale_reason_preserved_in_error(self, tmp_path):
        ghost = tmp_path / "gone.png"
        (tmp_path / "zero.png").write_bytes(b"")
        fresh = miss_envelope(
            f6_result(tmp_path / "zero.png",
                      path_value=str(tmp_path / "zero.png")),
            key="FRESHKEY")
        world = make_world(tmp_path,
                           [hit_envelope(f6_result(ghost,
                                                   path_value=str(ghost)),
                                         key="STALEKEY"), fresh])
        out = world.adapter.execute_tool(
            F6_TOOL_NAME, f6_args(tmp_path / "f.png"))
        assert out["success"] is False
        # BOTH the original stale reason AND the fresh failure reason:
        assert "rejected (file_not_found)" in out["error"]
        assert "(decode_failed)" in out["error"]
        # JSON-safe envelope:
        json.dumps(out)


# =====================================================================
# D. other tools — complete passthrough, no validation side effects
# =====================================================================
class TestOtherTools:

    @pytest.mark.parametrize("tool", [
        "acquire_photo_pair", "inspect_image", "detect_keypoints",
        "match_features", "estimate_homography", "evaluate_stitch",
        "save_artifacts",
    ])
    def test_d_other_tools_passthrough(self, tmp_path, tool):
        # an envelope that WOULD fail F6 validation (missing path field,
        # hit status) must pass through for any non-F6 tool UNCHANGED:
        p = write_png(tmp_path / "p.png")
        env = hit_envelope(f6_result(p, pop_path=True), key="OTHERKEY")
        env["tool_name"] = tool
        world = make_world(tmp_path, [env])
        out = world.adapter.execute_tool(tool, {"image": str(p)})
        assert out is env  # identical object, zero modification
        assert world.cache.deleted == []  # no invalidation for others
        assert len(world.inner.calls) == 1


# =====================================================================
# E. LoggingToolRegistry integration (real Phase 7.3 logger)
# =====================================================================
class TestLoggingIntegration:

    def _chain(self, tmp_path, envelopes, task_id="task-log"):
        logger = FakeLogger()
        inner = FakeCachedRegistry(envelopes, FakeCache())
        adapter = ValidatingCachedToolRegistry(inner)
        logging = LoggingToolRegistry(adapter, logger)
        logging.begin_task(task_id)
        return logging, logger, inner

    def test_e33_normal_hit_logged_as_hit(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        logging, logger, _ = self._chain(
            tmp_path, [hit_envelope(f6_result(p))])
        out = logging.execute_tool(F6_TOOL_NAME, f6_args(p))
        assert out["cache"]["status"] == "hit"
        assert len(logger.events) == 1
        task_id, tool_name, rec = logger.events[0]
        assert task_id == "task-log"
        assert tool_name == F6_TOOL_NAME
        assert rec["cache_status"] == "hit"
        assert rec["success"] is True

    def test_e34_stale_rerun_logged_as_miss(self, tmp_path):
        ghost = tmp_path / "gone.png"
        fresh_p = write_png(tmp_path / "fresh.png")
        logging, logger, inner = self._chain(
            tmp_path,
            [hit_envelope(f6_result(ghost, path_value=str(ghost)),
                          key="STALEKEY"),
             miss_envelope(f6_result(fresh_p), key="FRESHKEY")])
        out = logging.execute_tool(F6_TOOL_NAME, f6_args(fresh_p))
        assert out["success"] is True
        # ONE tool record: the final (fresh) envelope.  The stale HIT
        # is never logged as a valid success output:
        assert len(logger.events) == 1
        task_id, tool_name, rec = logger.events[0]
        assert rec["cache_status"] == "miss"
        assert rec["success"] is True
        assert rec["error"] is None
        assert not any(r["cache_status"] == "hit"
                       for _, _, r in logger.events)

    def test_e35_fresh_execution_fields_logged(self, tmp_path):
        ghost = tmp_path / "gone.png"
        fresh_p = write_png(tmp_path / "fresh.png")
        logging, logger, _ = self._chain(
            tmp_path,
            [hit_envelope(f6_result(ghost, path_value=str(ghost)),
                          key="STALEKEY"),
             miss_envelope(f6_result(fresh_p), key="FRESHKEY")])
        logging.execute_tool(F6_TOOL_NAME, f6_args(fresh_p))
        rec = logger.events[0][2]
        assert "start_time" in rec and "end_time" in rec
        assert rec["duration_ms"] >= 0.0
        assert rec["success"] is True

    def test_e36_tool_name_correct(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        logging, logger, _ = self._chain(tmp_path,
                                         [hit_envelope(f6_result(p))])
        logging.execute_tool(F6_TOOL_NAME, f6_args(p))
        assert logger.events[0][1] == "stitch_images"

    def test_e37_task_id_correct(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        logging, logger, _ = self._chain(tmp_path,
                                         [hit_envelope(f6_result(p))],
                                         task_id="tid-42")
        logging.execute_tool(F6_TOOL_NAME, f6_args(p))
        assert logger.events[0][0] == "tid-42"

    def test_e38_duration_consistent(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        logging, logger, _ = self._chain(tmp_path,
                                         [hit_envelope(f6_result(p))])
        logging.execute_tool(F6_TOOL_NAME, f6_args(p))
        rec = logger.events[0][2]
        # end_time not earlier than start_time (string compare, same ISO
        # format with same tz offset -> lexical order == chronological)
        assert rec["end_time"] >= rec["start_time"]

    def test_e39_envelope_not_broken(self, tmp_path):
        ghost = tmp_path / "gone.png"
        fresh_p = write_png(tmp_path / "fresh.png")
        logging, logger, _ = self._chain(
            tmp_path,
            [hit_envelope(f6_result(ghost, path_value=str(ghost)),
                          key="STALEKEY"),
             miss_envelope(f6_result(fresh_p), key="FRESHKEY")])
        out = logging.execute_tool(F6_TOOL_NAME, f6_args(fresh_p))
        assert set(out.keys()) == {"success", "tool_name", "result",
                                   "error", "cache"}
        assert out["success"] is True
        assert out["result"]["panorama_path"] == str(fresh_p)
        assert out["cache"]["status"] == "miss"
        assert out["cache"]["key"] == "FRESHKEY"
        json.dumps(out)  # still JSON-safe

    def test_e40_failure_envelope_logged_honestly(self, tmp_path):
        ghost = tmp_path / "gone.png"
        fresh = miss_envelope(f6_result(ghost, path_value=str(ghost)),
                              key="FRESHKEY")
        logging, logger, _ = self._chain(
            tmp_path,
            [hit_envelope(f6_result(ghost, path_value=str(ghost)),
                          key="STALEKEY"), fresh])
        out = logging.execute_tool(F6_TOOL_NAME, f6_args(tmp_path / "f.png"))
        assert out["success"] is False
        assert len(logger.events) == 1
        rec = logger.events[0][2]
        assert rec["success"] is False
        assert "file_not_found" in rec.get("error", "")


# =====================================================================
# F. flow integration (F6 -> F7 handoff)
# =====================================================================
class TestFlowIntegration:

    def test_f41_f7_receives_valid_panorama_path(self, tmp_path):
        ghost = tmp_path / "gone.png"
        fresh_p = write_png(tmp_path / "fresh.png")
        world = make_world(
            tmp_path,
            [hit_envelope(f6_result(ghost, path_value=str(ghost)),
                          key="STALEKEY"),
             miss_envelope(f6_result(fresh_p), key="FRESHKEY")])
        f6_out = world.adapter.execute_tool(F6_TOOL_NAME, f6_args(fresh_p))
        # the handoff dict the agent would give F7:
        stitch_result = f6_out["result"]
        assert os.path.isfile(stitch_result["panorama_path"])
        img = cv2.imread(stitch_result["panorama_path"])
        assert img is not None and img.size > 0

    def test_f42_agent_never_receives_stale_path(self, tmp_path):
        ghost = tmp_path / "gone.png"
        fresh_p = write_png(tmp_path / "fresh.png")
        world = make_world(
            tmp_path,
            [hit_envelope(f6_result(ghost, path_value=str(ghost)),
                          key="STALEKEY"),
             miss_envelope(f6_result(fresh_p), key="FRESHKEY")])
        out = world.adapter.execute_tool(F6_TOOL_NAME, f6_args(fresh_p))
        blob = json.dumps(out)
        assert str(ghost) not in blob  # the stale path is nowhere
        assert str(fresh_p) in blob

    def test_f43_fresh_failure_no_fabricated_success(self, tmp_path):
        ghost = tmp_path / "gone.png"
        fresh = miss_envelope(f6_result(ghost, path_value=str(ghost)),
                              key="FRESHKEY")
        world = make_world(
            tmp_path,
            [hit_envelope(f6_result(ghost, path_value=str(ghost)),
                          key="STALEKEY"), fresh])
        out = world.adapter.execute_tool(F6_TOOL_NAME, f6_args(tmp_path / "f"))
        assert out["success"] is False
        assert out["result"] is None
        assert "re-executed once" in out["error"]

    def test_f44_non_f6_behavior_identical(self, tmp_path):
        env = {"success": True, "tool_name": "inspect_image",
               "result": {"success": True, "status": "ok",
                          "width": 32, "height": 24},
               "error": None,
               "cache": {"status": "hit", "key": "K2"}}
        world = make_world(tmp_path, [env])
        out = world.adapter.execute_tool("inspect_image",
                                         {"image": "/x/a.png"})
        assert out is env
        assert world.cache.deleted == []

    def test_f45_other_cache_entries_untouched(self, tmp_path):
        ghost = tmp_path / "gone.png"
        fresh_p = write_png(tmp_path / "fresh.png")
        cache = FakeCache()
        cache.entries.add("OTHERKEY1")
        cache.entries.add("OTHERKEY2")
        inner = FakeCachedRegistry(
            [hit_envelope(f6_result(ghost, path_value=str(ghost)),
                          key="STALEKEY"),
             miss_envelope(f6_result(fresh_p), key="FRESHKEY")],
            cache)
        adapter = ValidatingCachedToolRegistry(inner)
        adapter.execute_tool(F6_TOOL_NAME, f6_args(fresh_p))
        # only the exact stale entry was invalidated:
        assert cache.deleted == ["STALEKEY"]
        assert cache.exists("OTHERKEY1") and cache.exists("OTHERKEY2")


# =====================================================================
# Constructor / interface safety
# =====================================================================
class TestConstructor:

    def test_invalid_inner_no_execute_tool(self):
        with pytest.raises(ValueError):
            ValidatingCachedToolRegistry(object())

    def test_inner_without_cache_manager(self):
        class Bare:
            def execute_tool(self, name, arguments):
                return {}
        with pytest.raises(ValueError):
            ValidatingCachedToolRegistry(Bare())

    def test_passthroughs_forward(self, tmp_path):
        p = write_png(tmp_path / "p.png")
        world = make_world(tmp_path, [hit_envelope(f6_result(p))])
        assert world.adapter.list_tools() == [F6_TOOL_NAME]
        assert world.adapter.validate_arguments(F6_TOOL_NAME, {}) == (True, [])
        world.adapter.reset_call_log()
        assert world.inner.call_log == []


# =====================================================================
# Layer 2: REAL ToolRegistry + REAL CachedToolRegistry + REAL cache
# (spec §11 — isolated tmp_path cache dir; synthetic images only)
# =====================================================================
def _real_images(tmp_path):
    """Two deterministic synthetic test images (64x48 BGR uint8)."""
    a = np.zeros((48, 64, 3), dtype=np.uint8)
    for x in range(64):
        a[:, x] = (int(30 + x), 90, 200)  # blue horizontal gradient
    b = np.zeros((48, 64, 3), dtype=np.uint8)
    for y in range(48):
        b[y, :] = (200, 120, int(40 + y))  # red vertical gradient
    p1 = tmp_path / "a.png"
    p2 = tmp_path / "b.png"
    assert cv2.imwrite(str(p1), a)
    assert cv2.imwrite(str(p2), b)
    return p1, p2


def _sha256_file(p):
    h = hashlib.sha256()
    with open(str(p), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _f6_args(p1, p2, save_path):
    return {"image1": str(p1), "image2": str(p2),
            "homography": H_IDENTITY, "save_path": str(save_path)}


class TestRealStalePathFlow:
    """Spec §11 real CachedToolRegistry stale-path verification."""

    @pytest.fixture()
    def world(self, tmp_path):
        cache = CacheManager(cache_dir=str(tmp_path / "cache"), enabled=True)
        registry = CachedToolRegistry(ToolRegistry(), cache)
        adapter = ValidatingCachedToolRegistry(registry)
        p1, p2 = _real_images(tmp_path)
        save_path = tmp_path / "out" / "pano.png"
        return SimpleNamespace(cache=cache, registry=registry,
                               adapter=adapter, p1=p1, p2=p2,
                               save_path=save_path,
                               args=_f6_args(p1, p2, save_path),
                               tmp_path=tmp_path)

    def test_r01_first_call_is_cache_miss_and_writes_panorama(self, world):
        out = world.adapter.execute_tool(F6_TOOL_NAME, world.args)
        assert out["success"] is True
        assert out["result"]["success"] is True
        assert out["cache"]["status"] == "miss"
        assert world.save_path.is_file()
        img = cv2.imread(str(world.save_path), cv2.IMREAD_UNCHANGED)
        assert img is not None and img.shape[:2] == (48, 64)

    def test_r02_stale_hit_detected_and_fresh_execution(self, world):
        world.adapter.execute_tool(F6_TOOL_NAME, world.args)  # miss
        assert world.save_path.is_file()
        world.save_path.unlink()  # delete the panorama (spec step 5)
        # capture the key WHILE THE FILE IS ABSENT (content-based keying:
        # a present save_path would hash its bytes instead of the string):
        k1 = generate_cache_key(F6_TOOL_NAME, world.args)

        out = world.adapter.execute_tool(F6_TOOL_NAME, world.args)
        # stale HIT was rejected: final envelope is a true fresh miss
        assert out["success"] is True
        assert out["result"]["success"] is True
        assert out["cache"]["status"] == "miss"
        assert "invalidated" in out["cache"].get("note", "")
        # a NEW panorama exists and decodes (spec step 9)
        assert world.save_path.is_file()
        img = cv2.imread(str(world.save_path), cv2.IMREAD_UNCHANGED)
        assert img is not None and img.size > 0
        # the fresh execution rewrote a VALID entry under the SAME key
        # (the stale value is gone — a re-read can only see fresh data):
        hit2, value, why = world.cache.get(k1)
        assert hit2 is True and value["success"] is True
        assert value["panorama_path"] == str(world.save_path)

    def test_r03_f7_reads_fresh_panorama(self, world):
        world.adapter.execute_tool(F6_TOOL_NAME, world.args)
        world.save_path.unlink()
        f6 = world.adapter.execute_tool(F6_TOOL_NAME, world.args)
        assert f6["result"]["success"] is True
        # F7 through the SAME adapter stack (passthrough for non-F6):
        f7 = world.adapter.execute_tool(
            "evaluate_stitch", {"stitch_result": f6["result"]})
        assert f7["success"] is True
        assert f7["result"]["success"] is True
        assert f7["result"]["metrics"]["panorama_valid"] is True

    def test_r04_valid_hit_does_not_rerun(self, world):
        world.adapter.execute_tool(F6_TOOL_NAME, world.args)  # miss k1
        world.adapter.execute_tool(F6_TOOL_NAME, world.args)  # miss k2
        h_before = _sha256_file(world.save_path)
        log_before = len(world.registry.call_log)
        out = world.adapter.execute_tool(F6_TOOL_NAME, world.args)  # hit k2
        assert out["cache"]["status"] == "hit"
        assert _sha256_file(world.save_path) == h_before  # file untouched
        # no real execution happened on the hit:
        new_entries = world.registry.call_log[log_before:]
        assert [e["cache_status"] for e in new_entries] == ["hit"]

    def test_r05_other_cache_entries_untouched(self, world):
        # run F2 first so its own cache entry exists
        f2_args = {"image": str(world.p1)}
        f2_out = world.adapter.execute_tool("inspect_image", f2_args)
        assert f2_out["success"] is True
        f2_key = generate_cache_key("inspect_image", f2_args)
        assert world.cache.exists(f2_key)
        # now the F6 stale sequence
        world.adapter.execute_tool(F6_TOOL_NAME, world.args)
        world.save_path.unlink()
        f6 = world.adapter.execute_tool(F6_TOOL_NAME, world.args)
        assert f6["success"] is True
        # F2's entry survived the F6 invalidation:
        assert world.cache.exists(f2_key)
        f2_again = world.adapter.execute_tool("inspect_image", f2_args)
        assert f2_again["cache"]["status"] == "hit"

    def test_r06_no_formal_dirs_touched(self, world, tmp_path):
        root = Path(__file__).resolve().parents[1]

        def snapshot():
            out = {}
            for d in ("outputs", "cache_data"):
                p = root / d
                out[d] = (sorted(str(f.relative_to(p))
                                 for f in p.rglob("*") if f.is_file())
                          if p.exists() else None)
            return out

        before = snapshot()
        world.adapter.execute_tool(F6_TOOL_NAME, world.args)
        # everything the flow wrote lives under the isolated tmp_path:
        assert str(world.cache.cache_dir).startswith(str(tmp_path))
        assert str(world.save_path).startswith(str(tmp_path))
        list((tmp_path / "cache").rglob("*"))  # isolated cache has data
        # the project's formal directories are file-for-file unchanged:
        assert snapshot() == before


class TestRealBugControl:
    """Layer 3: the RAW CachedToolRegistry (no adapter) still exhibits
    the stale-path bug — proving the adapter is what fixes it."""

    def test_control_raw_registry_returns_stale_hit(self, tmp_path):
        cache = CacheManager(cache_dir=str(tmp_path / "cache"), enabled=True)
        raw = CachedToolRegistry(ToolRegistry(), cache)
        p1, p2 = _real_images(tmp_path)
        save_path = tmp_path / "out" / "pano.png"
        args = _f6_args(p1, p2, save_path)

        out1 = raw.execute_tool(F6_TOOL_NAME, args)
        assert out1["cache"]["status"] == "miss"
        assert save_path.is_file()
        save_path.unlink()  # delete the panorama

        out2 = raw.execute_tool(F6_TOOL_NAME, args)
        # THE ORIGINAL BUG, reproduced on the real registry:
        assert out2["cache"]["status"] == "hit"
        assert out2["result"]["success"] is True
        assert out2["result"]["panorama_path"] == str(save_path)
        assert not save_path.is_file()  # path is dead, yet reported OK
        # and F7 on that stale dict cannot read the panorama:
        f7 = raw.execute_tool("evaluate_stitch",
                              {"stitch_result": out2["result"]})
        assert f7["result"]["metrics"]["panorama_valid"] is False
