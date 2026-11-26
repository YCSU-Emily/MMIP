"""EriXNet Phase 7.3 — TaskLogger tests.

All writes go to pytest ``tmp_path`` only — never the project's
``logs/``.  Covers: JSONL format, multi-record, multi-task isolation,
state-transition / tool-execution / task-result / exception records,
no-overwrite semantics, ndarray non-serialization, concurrent-write
safety, and filename sanitization.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import numpy as np
import pytest

from src.integration.task_logger import (
    EVENT_STATE_TRANSITION,
    EVENT_TASK_RESULT,
    EVENT_TOOL_EXECUTION,
    MAX_LINE_CHARS,
    TaskLogger,
)


def _read_lines(path: Path):
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines()]


# ---------------------------------------------------------------------
class TestJsonlFormat:

    def test_jsonl_one_record_per_line(self, tmp_path):
        logger = TaskLogger(tmp_path / "logs")
        logger.log_task_result("t1", {"success": True})
        logger.log_task_result("t1", {"success": False})
        f = logger.file_for("t1")
        raw = f.read_text(encoding="utf-8")
        lines = raw.splitlines()
        assert len(lines) == 2
        for line in lines:  # every line is independently valid JSON
            json.loads(line)

    def test_multiple_records(self, tmp_path):
        logger = TaskLogger(tmp_path)
        for i in range(10):
            logger.log_event("t1", "evt", {"i": i})
        lines = _read_lines(logger.file_for("t1"))
        assert [r["i"] for r in lines] == list(range(10))

    def test_record_fields(self, tmp_path):
        logger = TaskLogger(tmp_path)
        logger.log_task_result("t-42", {"success": True})
        rec = _read_lines(logger.file_for("t-42"))[0]
        assert rec["task_id"] == "t-42"
        assert rec["event"] == EVENT_TASK_RESULT
        # timestamp present and ISO-8601 parseable
        from datetime import datetime
        datetime.fromisoformat(rec["ts"])
        assert rec["success"] is True

    def test_event_types(self, tmp_path):
        logger = TaskLogger(tmp_path)
        logger.log_state_transition("t", {"previous_state": "IDLE",
                                          "new_state": "RECEIVED",
                                          "reason": "r"})
        logger.log_tool_execution("t", "inspect_image", {"success": True})
        logger.log_task_result("t", {"success": True})
        events = [r["event"] for r in _read_lines(logger.file_for("t"))]
        assert events == [EVENT_STATE_TRANSITION, EVENT_TOOL_EXECUTION,
                          EVENT_TASK_RESULT]


# ---------------------------------------------------------------------
class TestMultiTaskIsolation:

    def test_different_tasks_get_separate_files(self, tmp_path):
        logger = TaskLogger(tmp_path)
        logger.log_task_result("task-a", {"success": True})
        logger.log_task_result("task-b", {"success": True})
        fa = logger.file_for("task-a")
        fb = logger.file_for("task-b")
        assert fa != fb
        assert fa.name == "task_task-a.jsonl"
        assert fb.name == "task_task-b.jsonl"
        assert _read_lines(fa)[0]["task_id"] == "task-a"
        assert _read_lines(fb)[0]["task_id"] == "task-b"

    def test_no_overwrite_of_existing_log(self, tmp_path):
        first = TaskLogger(tmp_path)
        first.log_task_result("t1", {"run": 1})
        # a FRESH logger instance on the same dir must APPEND, not clobber
        second = TaskLogger(tmp_path)
        second.log_task_result("t1", {"run": 2})
        lines = _read_lines(second.file_for("t1"))
        assert [r["run"] for r in lines] == [1, 2]

    def test_task_id_filename_sanitization(self, tmp_path):
        logger = TaskLogger(tmp_path)
        weird = "a/b\\c:d e"  # path separators & spaces would break a name
        logger.log_event(weird, "evt", {"ok": True})
        path = logger.file_for(weird)
        assert path.parent == logger.log_dir  # stays inside log_dir
        assert path.exists()
        assert _read_lines(path)[0]["task_id"] == weird

    def test_tmp_path_isolation_nothing_outside(self, tmp_path):
        logger = TaskLogger(tmp_path / "deep" / "logs")
        logger.log_task_result("t1", {"success": True})
        created = [p for p in tmp_path.rglob("*") if p.is_file()]
        assert all(p.parent == logger.log_dir for p in created)


# ---------------------------------------------------------------------
class TestRecordKinds:

    def test_state_transition_record(self, tmp_path):
        logger = TaskLogger(tmp_path)
        entry = {"previous_state": "EXECUTING", "new_state": "COMPLETED",
                 "timestamp": "2026-11-26T00:00:00+00:00",
                 "reason": "done"}
        original = dict(entry)
        logger.log_state_transition("t1", entry)
        rec = _read_lines(logger.file_for("t1"))[0]
        assert rec["event"] == EVENT_STATE_TRANSITION
        assert rec["previous_state"] == "EXECUTING"
        assert rec["new_state"] == "COMPLETED"
        assert rec["reason"] == "done"
        assert entry == original  # caller's dict untouched

    def test_tool_execution_record(self, tmp_path):
        logger = TaskLogger(tmp_path)
        logger.log_tool_execution(
            "t1", "stitch_images",
            {"start_time": "2026-11-26T00:00:00+00:00",
             "end_time": "2026-11-26T00:00:01+00:00",
             "duration_ms": 123.4, "success": True,
             "cache_status": "miss", "error": None})
        rec = _read_lines(logger.file_for("t1"))[0]
        assert rec["event"] == EVENT_TOOL_EXECUTION
        assert rec["tool_name"] == "stitch_images"
        assert rec["tool_result"]["cache_status"] == "miss"
        assert rec["tool_result"]["duration_ms"] == 123.4
        assert rec["tool_result"]["success"] is True

    def test_exception_record(self, tmp_path):
        logger = TaskLogger(tmp_path)
        # a task result carrying an error (what the orchestrator writes
        # when the agent fails): code + stage preserved
        logger.log_task_result(
            "t1", {"success": False, "task_state": "FAILED",
                   "error_code": "E_STITCH_FAIL", "error_stage": "executing",
                   "raw_error": "boom"})
        rec = _read_lines(logger.file_for("t1"))[0]
        assert rec["error_code"] == "E_STITCH_FAIL"
        assert rec["error_stage"] == "executing"
        assert rec["success"] is False


# ---------------------------------------------------------------------
class TestSerializationSafety:

    def test_ndarray_never_serialized(self, tmp_path):
        logger = TaskLogger(tmp_path)
        big = np.arange(1000, dtype=np.uint8).reshape(10, 100)
        logger.log_event("t1", "evt", {"image": big, "note": "x"})
        raw = logger.file_for("t1").read_text(encoding="utf-8")
        rec = json.loads(raw)
        # descriptor instead of data:
        assert "ndarray" in rec["image"]
        assert "uint8" in rec["image"]
        # and NO pixel payload in the file:
        assert b"\x00\x01\x02" not in raw.encode()
        assert len(raw) < 500  # a 1000-pixel array would be far bigger

    def test_bytes_never_serialized(self, tmp_path):
        logger = TaskLogger(tmp_path)
        logger.log_event("t1", "evt", {"blob": b"\x00\x01binary\xff" * 50})
        rec = _read_lines(logger.file_for("t1"))[0]
        assert rec["blob"].startswith("<bytes len=")
        raw = logger.file_for("t1").read_text(encoding="utf-8")
        assert "binary" not in raw

    def test_large_payload_truncated(self, tmp_path):
        logger = TaskLogger(tmp_path)
        logger.log_event("t1", "evt",
                         {"huge": "x" * (MAX_LINE_CHARS + 1000)})
        raw = logger.file_for("t1").read_text(encoding="utf-8")
        assert len(raw) < MAX_LINE_CHARS
        rec = json.loads(raw)
        assert rec["payload_truncated"] is True
        assert rec["original_size"] > MAX_LINE_CHARS


# ---------------------------------------------------------------------
class TestConcurrentWrites:

    def test_no_interleaving_within_a_task(self, tmp_path):
        logger = TaskLogger(tmp_path)
        n_threads, n_per_thread = 8, 25

        def worker(tid):
            for i in range(n_per_thread):
                logger.log_event("shared-task", "evt",
                                 {"t": tid, "i": i})

        threads = [threading.Thread(target=worker, args=(t,))
                   for t in range(n_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        lines = _read_lines(logger.file_for("shared-task"))
        assert len(lines) == n_threads * n_per_thread  # nothing lost
        # every line is a complete, valid record (no interleaved halves):
        pairs = sorted((r["t"], r["i"]) for r in lines)
        expected = sorted((t, i) for t in range(n_threads)
                          for i in range(n_per_thread))
        assert pairs == expected

    def test_concurrent_distinct_tasks(self, tmp_path):
        logger = TaskLogger(tmp_path)

        def worker(task):
            for i in range(10):
                logger.log_event(task, "evt", {"i": i})

        threads = [threading.Thread(target=worker, args=("t%d" % k,))
                   for k in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        for k in range(6):
            assert len(_read_lines(logger.file_for("t%d" % k))) == 10


# ---------------------------------------------------------------------
class TestValidation:

    def test_empty_task_id_rejected(self, tmp_path):
        logger = TaskLogger(tmp_path)
        with pytest.raises(ValueError):
            logger.log_task_result("   ", {"success": True})

    def test_non_string_task_id_rejected(self, tmp_path):
        logger = TaskLogger(tmp_path)
        with pytest.raises(ValueError):
            logger.log_task_result(123, {"success": True})

    def test_log_dir_must_be_dir(self, tmp_path):
        f = tmp_path / "afile"
        f.write_text("x")
        with pytest.raises(ValueError):
            TaskLogger(f)
