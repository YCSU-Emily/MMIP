"""EriXNet Phase 7.3 — EriXNetOrchestrator & LoggingToolRegistry tests.

Everything runs on FAKES (agent, image-context manager, logger) plus
pytest ``tmp_path``.  No real images of the user, no microphone, no
U50 hardware, no Whisper.  Import-safety tests run in a real
SUBPROCESS (import-once caching cannot mask a side effect otherwise).

One interop test (t19) uses the REAL Phase 7.2 ImageContextManager
with synthetic tmp_path images — still a unit test, no stitching.
"""

from __future__ import annotations

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEST_PYTHON = sys.executable

from src.integration.image_context import (  # noqa: E402  (Phase 7.2)
    ImageContextManager,
    ImageContextResult,
)
from src.integration.orchestrator import (  # noqa: E402
    EriXNetOrchestrator,
    LoggingToolRegistry,
    OrchestratorResult,
)
from src.integration.task_state import (  # noqa: E402  (Phase 7.1)
    ErrorCode,
    TaskError,
)
from src.integration.unified_request import UnifiedRequest  # noqa: E402


# ----------------------------------------------------------------- fakes
class FakeAgent:
    """Records run() calls; returns a preset trace or raises."""

    def __init__(self, trace=None, exception=None, registry=None):
        self.trace = trace
        self.exception = exception
        self.runs = []  # list of (task, known_inputs)
        self.registry = registry

    def run(self, task, known_inputs=None):
        self.runs.append((task, known_inputs))
        if self.exception is not None:
            raise self.exception
        return self.trace


def make_trace(success=True, error=None, intent="stitch",
               final="拼接完成", steps=()):
    return {"task": "t", "planner": "rule-based", "intent": intent,
            "success": success, "max_steps": 15, "steps": list(steps),
            "final_answer": final, "artifacts": [], "error": error}


def make_step(tool, success=True, tool_fail=False, result=None):
    if result is None:
        result = {}
    if tool_fail:
        result = {"success": False, "error": "tool error",
                  **{k: v for k, v in result.items() if k != "success"}}
    envelope_ok = success and not tool_fail
    obs = {"success": envelope_ok, "tool_name": tool, "result": result,
           "error": None if envelope_ok else "envelope error"}
    return {"step": 1, "thought": "thought", "rule": "rule",
            "action": {"tool": tool, "arguments": {}},
            "observation": obs}


class FakeICM:
    """Returns a preset ImageContextResult; records the request given."""

    def __init__(self, result):
        self.result = result
        self.received = None

    def resolve(self, request):
        self.received = request
        return self.result


def _ok_icm(base, task_id="t"):
    a = base / "a.png"
    b = base / "b.jpg"
    import cv2
    import numpy as np
    a.parent.mkdir(parents=True, exist_ok=True)
    for p, c in ((a, (1, 2, 3)), (b, (4, 5, 6))):
        cv2.imwrite(str(p), np.full((8, 8, 3), c, dtype=np.uint8))
    # a real ICM success carries the absolute paths in the RESOLVED
    # request's known_inputs — the fake must be consistent:
    resolved_req = UnifiedRequest.from_text(
        "拼接", task_id=task_id,
        known_inputs={"image1": str(a), "image2": str(b)})
    return ImageContextResult(
        success=True, request=resolved_req,
        image_paths=[str(a), str(b)], error=None, source="input_dir")


class FakeLogger:
    """Records every event; can be configured to always raise."""

    def __init__(self, raise_on_write=False):
        self.events = []
        self.raise_on_write = raise_on_write

    def _boom(self):
        if self.raise_on_write:
            raise OSError("disk on fire (simulated logger failure)")

    def log_state_transition(self, task_id, transition):
        self._boom()
        self.events.append(("state_transition", task_id, dict(transition)))

    def log_tool_execution(self, task_id, tool_name, result):
        self._boom()
        self.events.append(("tool_execution", task_id, tool_name,
                            dict(result or {})))

    def log_task_result(self, task_id, result):
        self._boom()
        self.events.append(("task_result", task_id, dict(result or {})))


def _orchestrator(agent, icm, logger):
    return EriXNetOrchestrator(agent, icm, logger)


def _text_request(task_text="幫我拼接這兩張照片", task_id="req-73",
                   known_inputs=None):
    return UnifiedRequest.from_text(task_text, task_id=task_id,
                                    known_inputs=known_inputs)


# =====================================================================
# Happy path
# =====================================================================
class TestHappyPath:

    def test_t01_valid_text_task_success(self, tmp_path):
        logger = FakeLogger()
        icm = FakeICM(_ok_icm(tmp_path, "req-73"))
        agent = FakeAgent(trace=make_trace())
        res = _orchestrator(agent, icm, logger).run(_text_request())
        assert isinstance(res, OrchestratorResult)
        assert res.success is True
        assert res.task_state == "COMPLETED"
        assert res.error is None
        assert len(agent.runs) == 1

    def test_t02_agent_gets_resolved_known_inputs(self, tmp_path):
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(trace=make_trace())
        req = _text_request()  # original known_inputs == {}
        assert req.known_inputs == {}
        res = _orchestrator(agent, icm, FakeLogger()).run(req)
        assert res.success is True
        task, ki = agent.runs[0]
        # the agent must receive the RESOLVED absolute paths, not the
        # original empty dict:
        assert ki["image1"] == icm.result.image_paths[0]
        assert ki["image2"] == icm.result.image_paths[1]
        assert Path(ki["image1"]).is_absolute()
        assert Path(ki["image2"]).is_absolute()

    def test_t03_agent_receives_task_text_verbatim(self, tmp_path):
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(trace=make_trace())
        text = "請幫我拼接 A 與 B，保留原始檔案名"
        res = _orchestrator(agent, icm, FakeLogger()).run(
            _text_request(task_text=text))
        assert res.success is True
        assert agent.runs[0][0] == text

    def test_t04_trace_fully_preserved(self, tmp_path):
        icm = FakeICM(_ok_icm(tmp_path))
        trace = make_trace(final="拼接完成：panorama 64x48",
                           steps=[make_step("stitch_images")])
        agent = FakeAgent(trace=trace)
        res = _orchestrator(agent, icm, FakeLogger()).run(_text_request())
        assert res.agent_result == trace  # full, unchanged
        assert res.execution_trace == trace["steps"]
        assert res.image_paths == icm.result.image_paths

    def test_t05_task_id_preserved(self, tmp_path):
        icm = FakeICM(_ok_icm(tmp_path, "my-task-99"))
        agent = FakeAgent(trace=make_trace())
        res = _orchestrator(agent, icm, FakeLogger()).run(
            _text_request(task_id="my-task-99"))
        assert res.task_id == "my-task-99"

    def test_t06_original_request_not_modified(self, tmp_path):
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(trace=make_trace())
        req = _text_request(known_inputs={"panorama": None})
        snapshot = deepcopy(req)
        _orchestrator(agent, icm, FakeLogger()).run(req)
        assert req == snapshot

    def test_t07_state_history_success(self, tmp_path):
        logger = FakeLogger()
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(trace=make_trace())
        res = _orchestrator(agent, icm, logger).run(_text_request())
        hist = [(e[2]["previous_state"], e[2]["new_state"])
                for e in logger.events if e[0] == "state_transition"]
        assert hist == [("IDLE", "RECEIVED"), ("RECEIVED", "PLANNING"),
                        ("PLANNING", "EXECUTING"),
                        ("EXECUTING", "COMPLETED")]
        # the same sequence is also recorded in the result metadata:
        meta_hist = [(h["previous_state"], h["new_state"])
                     for h in res.metadata["state_history"]]
        assert meta_hist == hist


# =====================================================================
# Failure paths
# =====================================================================
class TestFailures:

    def test_t08_icm_failure_agent_not_called(self, tmp_path):
        err = TaskError(code=ErrorCode.E_NO_IMAGE,
                        message="No usable images in input_dir /x",
                        stage="planning", retryable=True,
                        details={"valid_count": 0})
        icm = FakeICM(ImageContextResult(success=False, request=None,
                                         image_paths=[], error=err,
                                         source=None))
        agent = FakeAgent(trace=make_trace())
        res = _orchestrator(agent, icm, FakeLogger()).run(_text_request())
        assert res.success is False
        assert res.task_state == "FAILED"
        assert agent.runs == []  # the agent was NEVER called
        assert res.error is err  # same TaskError object, preserved
        assert res.agent_result is None
        assert res.image_paths == []

    def test_t09_agent_failure_code_matched(self, tmp_path):
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(trace=make_trace(
            success=False, error="insufficient good matches: 2",
            final="拼接失敗：只有 2 組有效匹配（<4）。"))
        res = _orchestrator(agent, icm, FakeLogger()).run(_text_request())
        assert res.success is False
        assert res.task_state == "FAILED"
        assert res.error.code is ErrorCode.E_MATCH_FAIL
        assert res.error.stage == "executing"
        # raw agent error preserved:
        assert res.error.details["agent_error"] == \
            "insufficient good matches: 2"
        # the actual trace is preserved (not faked, not dropped):
        assert res.agent_result is agent.trace
        assert res.error.retryable is True

    def test_t10_agent_error_code_no_image(self, tmp_path):
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(trace=make_trace(
            success=False, error="task contains fewer than 2 image paths",
            final="無法開始拼接", intent=None))
        res = _orchestrator(agent, icm, FakeLogger()).run(_text_request())
        assert res.error.code is ErrorCode.E_NO_IMAGE

    def test_t11_agent_exception(self, tmp_path):
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(exception=RuntimeError("kernel panic (fake)"))
        res = _orchestrator(agent, icm, FakeLogger()).run(_text_request())
        assert res.success is False
        assert res.task_state == "FAILED"
        assert res.agent_result is None  # no trace exists — none faked
        assert "RuntimeError" in res.error.details["raw_error"]
        assert "kernel panic (fake)" in res.error.details["raw_error"]
        assert res.error.retryable is False

    def test_t12_task_error_fully_preserved(self, tmp_path):
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(trace=make_trace(
            success=False, error="insufficient good matches: 1"))
        res = _orchestrator(agent, icm, FakeLogger()).run(_text_request())
        e = res.error
        assert isinstance(e, TaskError)
        assert e.code is ErrorCode.E_MATCH_FAIL
        assert isinstance(e.stage, str) and e.stage
        assert isinstance(e.retryable, bool)
        assert isinstance(e.details, dict)
        # structured, JSON-safe:
        d = e.to_dict()
        json.dumps(d)
        assert d["code"] == "E_MATCH_FAIL"

    def test_t13_failure_state_history_ends_at_failed(self, tmp_path):
        logger = FakeLogger()
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(trace=make_trace(
            success=False, error="max_steps reached"))
        res = _orchestrator(agent, icm, logger).run(_text_request())
        hist = [e[2]["new_state"] for e in logger.events
                if e[0] == "state_transition"]
        assert hist == ["RECEIVED", "PLANNING", "EXECUTING", "FAILED"]
        assert res.task_state == "FAILED"

    def test_t14_per_run_state_isolation(self, tmp_path):
        logger = FakeLogger()
        icm = FakeICM(_ok_icm(tmp_path))
        bad = FakeAgent(trace=make_trace(success=False,
                                         error="insufficient good matches: 0"))
        good = FakeAgent(trace=make_trace())
        orch_bad = _orchestrator(bad, icm, logger)
        r1 = orch_bad.run(_text_request(task_id="first"))
        # a fresh orchestrator (or a fresh run) must not inherit the
        # FAILED terminal state:
        logger2 = FakeLogger()
        r2 = _orchestrator(good, icm, logger2).run(
            _text_request(task_id="second"))
        assert r1.success is False and r2.success is True
        assert r2.task_state == "COMPLETED"

    def test_t15_eval_save_states_only_when_executed(self, tmp_path):
        logger = FakeLogger()
        icm = FakeICM(_ok_icm(tmp_path))
        trace = make_trace(steps=[
            make_step("inspect_image"),
            make_step("detect_keypoints"),
            make_step("stitch_images"),
            make_step("evaluate_stitch"),
            make_step("save_artifacts"),
        ])
        agent = FakeAgent(trace=trace)
        res = _orchestrator(agent, icm, logger).run(_text_request())
        hist = [(e[2]["previous_state"], e[2]["new_state"])
                for e in logger.events if e[0] == "state_transition"]
        assert hist == [("IDLE", "RECEIVED"), ("RECEIVED", "PLANNING"),
                        ("PLANNING", "EXECUTING"),
                        ("EXECUTING", "EVALUATING"),
                        ("EVALUATING", "SAVING"),
                        ("SAVING", "COMPLETED")]

    def test_t16_no_fabricated_stages(self, tmp_path):
        logger = FakeLogger()
        icm = FakeICM(_ok_icm(tmp_path))
        # plain stitch, no evaluate/save in the trace:
        agent = FakeAgent(trace=make_trace(
            steps=[make_step("inspect_image"), make_step("stitch_images")]))
        res = _orchestrator(agent, icm, logger).run(_text_request())
        states = [e[2]["new_state"] for e in logger.events
                  if e[0] == "state_transition"]
        assert "EVALUATING" not in states
        assert "SAVING" not in states
        assert res.success is True

    def test_t17_failed_tool_step_not_recorded_as_stage(self, tmp_path):
        # evaluate step FAILED at tool level -> trace overall fails;
        # EVALUATING must not be recorded (task did not complete it)
        logger = FakeLogger()
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(trace=make_trace(
            success=False,
            error="工具 evaluate_stitch 回報失敗，停止任務。",
            steps=[make_step("stitch_images"),
                   make_step("evaluate_stitch", tool_fail=True)]))
        res = _orchestrator(agent, icm, logger).run(_text_request())
        states = [e[2]["new_state"] for e in logger.events
                  if e[0] == "state_transition"]
        assert states[-1] == "FAILED"
        assert "EVALUATING" not in states

    def test_t18_invalid_request_raises_typeerror(self, tmp_path):
        orch = _orchestrator(FakeAgent(trace=make_trace()),
                             FakeICM(_ok_icm(tmp_path)), FakeLogger())
        with pytest.raises(TypeError):
            orch.run({"task_text": "not a UnifiedRequest"})


# =====================================================================
# Logger interaction
# =====================================================================
class TestLoggerInteraction:

    def test_t19_logger_records_full_event_stream(self, tmp_path):
        logger = FakeLogger()
        icm = FakeICM(_ok_icm(tmp_path, "evt-task"))
        agent = FakeAgent(trace=make_trace())
        res = _orchestrator(agent, icm, logger).run(
            _text_request(task_id="evt-task"))
        kinds = [e[0] for e in logger.events]
        assert kinds.count("state_transition") == 4
        assert kinds.count("task_result") == 1
        assert all(e[1] == "evt-task" for e in logger.events)
        last = logger.events[-1]
        assert last[0] == "task_result"
        assert last[2]["success"] is True
        assert last[2]["task_state"] == "COMPLETED"

    def test_t20_logger_failure_does_not_fake_success(self, tmp_path):
        logger = FakeLogger(raise_on_write=True)
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(trace=make_trace())
        res = _orchestrator(agent, icm, logger).run(_text_request())
        # the task itself succeeded — logging is not a pipeline gate:
        assert res.success is True
        assert res.task_state == "COMPLETED"
        # ...but the logging degradation is HONESTLY reported:
        assert res.metadata.get("logging_errors")
        assert any("OSError" in s for s in res.metadata["logging_errors"])

    def test_t21_logger_failure_preserves_original_agent_error(self, tmp_path):
        logger = FakeLogger(raise_on_write=True)
        icm = FakeICM(_ok_icm(tmp_path))
        agent = FakeAgent(trace=make_trace(
            success=False, error="insufficient good matches: 3"))
        res = _orchestrator(agent, icm, logger).run(_text_request())
        assert res.success is False
        # the ORIGINAL agent error survives, not a logging exception:
        assert res.error.code is ErrorCode.E_MATCH_FAIL
        assert res.error.details["agent_error"] == \
            "insufficient good matches: 3"

    def test_t22_logger_failure_on_icm_path_keeps_icm_error(self, tmp_path):
        logger = FakeLogger(raise_on_write=True)
        err = TaskError(code=ErrorCode.E_NO_IMAGE,
                        message="No usable images", stage="planning",
                        retryable=True, details={})
        icm = FakeICM(ImageContextResult(success=False, request=None,
                                         image_paths=[], error=err,
                                         source=None))
        agent = FakeAgent(trace=make_trace())
        res = _orchestrator(agent, icm, logger).run(_text_request())
        assert res.success is False
        assert res.error is err
        assert agent.runs == []
        assert res.metadata.get("logging_errors")


# =====================================================================
# Real Phase 7.2 ImageContextManager interop
# =====================================================================
class TestRealICMInterop:

    def test_t23_real_icm_resolves_and_agent_gets_paths(self, tmp_path):
        idir = tmp_path / "data" / "input"
        idir.mkdir(parents=True)
        import cv2
        import numpy as np
        x = idir / "x.png"
        y = idir / "y.jpg"
        cv2.imwrite(str(x), np.full((16, 16, 3), 10, dtype=np.uint8))
        cv2.imwrite(str(y), np.full((16, 16, 3), 20, dtype=np.uint8))
        icm = ImageContextManager(input_dir=idir, base_dir=tmp_path)
        agent = FakeAgent(trace=make_trace())
        logger = FakeLogger()
        res = _orchestrator(agent, icm, logger).run(_text_request())
        assert res.success is True
        assert res.image_paths == [str(x.resolve()), str(y.resolve())]
        task, ki = agent.runs[0]
        assert ki["image1"] == str(x.resolve())
        assert ki["image2"] == str(y.resolve())
        assert res.metadata["image_source"] == "input_dir"


# =====================================================================
# LoggingToolRegistry adapter
# =====================================================================
class _InnerRegistry:
    """Minimal registry stand-in (records calls, preset envelopes)."""

    def __init__(self, envelope=None, exception=None):
        self.envelope = envelope or {"success": True, "tool_name": "t",
                                     "result": {}, "error": None}
        self.exception = exception
        self.calls = []

    def execute_tool(self, name, arguments):
        self.calls.append((name, arguments))
        if self.exception is not None:
            raise self.exception
        return self.envelope


class TestLoggingToolRegistry:

    def test_t24_logs_timing_and_success(self, tmp_path):
        logger = FakeLogger()
        inner = _InnerRegistry()
        adapter = LoggingToolRegistry(inner, logger)
        adapter.begin_task("t-x")
        out = adapter.execute_tool("inspect_image", {"image": "/a.png"})
        assert out is inner.envelope  # envelope returned UNCHANGED
        ev = logger.events[0]
        assert ev[0] == "tool_execution"
        assert ev[1] == "t-x"          # task bound via begin_task
        assert ev[2] == "inspect_image"
        assert ev[3]["success"] is True
        assert ev[3]["cache_status"] is None  # plain registry: no cache
        assert ev[3]["duration_ms"] >= 0.0
        assert "start_time" in ev[3] and "end_time" in ev[3]

    def test_t25_cache_status_captured(self, tmp_path):
        logger = FakeLogger()
        inner = _InnerRegistry(envelope={
            "success": True, "tool_name": "stitch_images",
            "result": {"success": True}, "error": None,
            "cache": {"status": "hit", "key": "abc"}})
        adapter = LoggingToolRegistry(inner, logger)
        adapter.begin_task("t-y")
        adapter.execute_tool("stitch_images", {})
        assert logger.events[0][3]["cache_status"] == "hit"
        assert logger.events[0][3]["success"] is True

    def test_t26_tool_level_failure_logged(self, tmp_path):
        logger = FakeLogger()
        inner = _InnerRegistry(envelope={
            "success": True, "tool_name": "match_features",
            "result": {"success": False, "error": "boom inside tool"},
            "error": None})
        adapter = LoggingToolRegistry(inner, logger)
        adapter.begin_task("t-z")
        adapter.execute_tool("match_features", {})
        assert logger.events[0][3]["success"] is False
        assert logger.events[0][3]["error"] == "boom inside tool"

    def test_t27_exception_re_raised_but_logged(self, tmp_path):
        logger = FakeLogger()
        inner = _InnerRegistry(exception=RuntimeError("inner broke"))
        adapter = LoggingToolRegistry(inner, logger)
        adapter.begin_task("t-e")
        with pytest.raises(RuntimeError):
            adapter.execute_tool("stitch_images", {})
        assert logger.events[0][3]["success"] is False
        assert "RuntimeError" in logger.events[0][3]["error"]

    def test_t28_orchestrator_binds_task_to_adapter(self, tmp_path):
        logger = FakeLogger()
        icm = FakeICM(_ok_icm(tmp_path, "bound-task"))
        inner = _InnerRegistry()
        adapter = LoggingToolRegistry(inner, logger)
        agent = FakeAgent(trace=make_trace(), registry=adapter)
        res = _orchestrator(agent, icm, logger).run(
            _text_request(task_id="bound-task"))
        assert res.success is True
        tool_events = [e for e in logger.events if e[0] == "tool_execution"]
        # a bound agent with an adapter registry logs per-tool records
        # under the REAL task id (the fake agent doesn't call it, so
        # bind verification is direct):
        assert adapter._task_id == "bound-task"

    def test_t29_adapter_requires_execute_tool(self):
        with pytest.raises(ValueError):
            LoggingToolRegistry(object(), FakeLogger())


# =====================================================================
# Result invariants
# =====================================================================
class TestResultInvariants:

    def test_t30_success_with_error_rejected(self):
        with pytest.raises(ValueError):
            OrchestratorResult(
                success=True, task_id="t", task_state="COMPLETED",
                agent_result={}, error=TaskError(
                    code=ErrorCode.E_NO_IMAGE, message="m",
                    stage="planning", retryable=True))

    def test_t31_failure_without_error_rejected(self):
        with pytest.raises(ValueError):
            OrchestratorResult(success=False, task_id="t",
                               task_state="FAILED")

    def test_t32_success_without_agent_result_rejected(self):
        with pytest.raises(ValueError):
            OrchestratorResult(success=True, task_id="t",
                               task_state="COMPLETED")

    def test_t33_empty_task_id_rejected(self):
        with pytest.raises(ValueError):
            OrchestratorResult(
                success=False, task_id="  ", task_state="FAILED",
                error=TaskError(code=ErrorCode.E_NO_IMAGE, message="m",
                                stage="planning", retryable=True))


# =====================================================================
# Import safety (subprocess)
# =====================================================================
class TestImportSafety:

    def _subprocess(self, code, cwd):
        return subprocess.run(
            [TEST_PYTHON, "-c", code],
            cwd=str(cwd), capture_output=True, text=True,
            env={"PATH": "/usr/bin:/bin", "CUDA_VISIBLE_DEVICES": ""},
            timeout=120)

    def test_t34_no_whisper_on_import(self, tmp_path):
        code = (
            "import sys; sys.path.insert(0, %r)\n"
            "import src.integration.orchestrator\n"
            "import src.integration.task_logger\n"
            "print('WHISPER=' + str('faster_whisper' in sys.modules))\n"
            % str(PROJECT_ROOT))
        r = self._subprocess(code, tmp_path)
        assert r.returncode == 0, r.stderr
        assert "WHISPER=False" in r.stdout

    def test_t35_no_gpu_init_on_import(self, tmp_path):
        code = (
            "import sys; sys.path.insert(0, %r)\n"
            "import src.integration.orchestrator\n"
            "import src.integration.task_logger\n"
            "bad = [m for m in sys.modules if m in ("
            "'torch', 'cuda', 'nvidia', 'torch.cuda', 'pynvml')"
            " or m.startswith('nvidia.')]\n"
            "print('GPU_MODS=' + repr(bad))\n"
            % str(PROJECT_ROOT))
        r = self._subprocess(code, tmp_path)
        assert r.returncode == 0, r.stderr
        assert "GPU_MODS=[]" in r.stdout

    def test_t36_import_creates_no_files(self, tmp_path):
        code = (
            "import sys, os\n"
            "sys.path.insert(0, %r)\n"
            "before = set(os.listdir('.'))\n"
            "import src.integration.orchestrator\n"
            "import src.integration.task_logger\n"
            "print('NEW=' + repr(sorted(set(os.listdir('.')) - before)))\n"
            % str(PROJECT_ROOT))
        r = self._subprocess(code, tmp_path)
        assert r.returncode == 0, r.stderr
        assert "NEW=[]" in r.stdout
