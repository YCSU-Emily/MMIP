"""P1-B unit tests for the Agent Controller.

TEST DOUBLE DISCLOSURE: these tests drive the controller with
``ScriptedLLMClient`` (a scripted stand-in). They prove the CONTROLLER
logic (decision validation, registry gating, execution plumbing,
failure handling). They are NOT real LLM evidence and are labeled as
such. Real LLM behavior is covered separately by
``tests/test_agent_llm_integration.py`` (independently marked) and the
official P1-B evidence run ``scripts/run_p1b_skill_tests.py``.

Skill executions here are REAL (subprocess on the registry entrypoint)
so the execution path is never mocked.
"""

import json

import pytest

from erixnet_a3.agent_controller import (
    AgentController, ScriptedLLMClient, SkillExecutor, validate_decision,
)
from erixnet_a3.skill_registry import SkillRegistry


@pytest.fixture(scope="module")
def registry():
    return SkillRegistry()


def _decision_content(skill, params, reason="test selection"):
    return json.dumps({"selected_skill": skill, "reason": reason,
                       "task_parameters": params}, ensure_ascii=False)


def _controller(tmp_path, responses, **kw):
    llm = ScriptedLLMClient(responses)
    ctrl = AgentController(llm=llm, registry=SkillRegistry(),
                           workdir=tmp_path, **kw)
    return ctrl, llm


# ------------------------------------------------------------------ decision OK
def test_valid_decision_executes_real_skill(tmp_path, input_img, assets):
    """Mock LLM makes a valid decision -> REAL skill 1 execution -> final."""
    report = tmp_path / "report.json"
    ctrl, llm = _controller(
        tmp_path,
        [_decision_content("image_quality_analysis",
                           {"image": str(input_img),
                            "output_json": str(report)}),
         "品質檢查完成，報告已產生。"],
    )
    trace = ctrl.run_task("檢查這張照片的品質：%s" % input_img)
    assert trace["decision_outcome"] == "ok"
    assert trace["decision"]["selected_skill"] == "image_quality_analysis"
    ex = trace["execution"]
    assert ex["status"] == "ok", ex
    assert ex["skill_status"] == "ok"
    assert ex["exit_code"] == 0
    assert report.is_file(), "skill must have written the real report"
    rep = json.loads(report.read_text(encoding="utf-8"))
    assert rep["status"] == "ok"
    # execution trace carries the REAL subprocess result
    assert trace["execution"]["result"]["verdict"] == rep["verdict"]
    # final response exists and was grounded in the real execution
    assert trace["final_response"]["grounded_in_real_execution"] is True
    assert trace["final_response"]["text"].strip()
    assert trace["llm_is_real"] is False  # mock clearly labeled in trace


def test_none_selection_does_not_execute(tmp_path):
    ctrl, _ = _controller(
        tmp_path,
        [_decision_content("none", {}, "沒有合適的 skill"),
         "目前沒有合適的 skill 可以處理這個任務。"],
    )
    trace = ctrl.run_task("把照片變成水彩畫風格")
    assert trace["decision_outcome"] == "none"
    assert trace["execution"] is None
    assert trace["totals"]["skill_executions"] == 0
    assert trace["final_response"]["text"].strip()


# ------------------------------------------------------------------ invalid skill
def test_invalid_skill_name_rejected_no_execution(tmp_path):
    """Test C (simulation): invented skill name must be rejected; the
    controller must NOT execute anything, even after repair retries."""
    bad = _decision_content("image_fantasy_enhancer", {"image": "x.jpg"})
    ctrl, llm = _controller(tmp_path, [bad] * 4, max_decision_retries=3)
    trace = ctrl.run_task("給照片加上幻覺濾鏡")
    assert trace["decision_outcome"] == "invalid_after_retries"
    assert trace["execution"] is None
    assert trace["totals"]["skill_executions"] == 0
    # every attempt was logged with the registry error
    assert len(trace["decision_attempts"]) == 3
    for a in trace["decision_attempts"]:
        assert a["valid"] is False
        assert any("does not exist in the registry" in e
                   for e in a["errors"])
    # no execution interface was ever invoked
    assert ctrl.executor.executed == []


# ------------------------------------------------------------------ invalid JSON
def test_invalid_json_rejected_no_execution(tmp_path):
    """Test D (simulation): malformed LLM output must never be executed."""
    ctrl, _ = _controller(
        tmp_path,
        ["這不是 JSON，只有一段文字。"] * 3,
        max_decision_retries=3,
    )
    trace = ctrl.run_task("檢查照片")
    assert trace["decision_outcome"] == "invalid_after_retries"
    assert trace["execution"] is None
    assert trace["totals"]["skill_executions"] == 0
    assert all(a["valid"] is False for a in trace["decision_attempts"])
    assert all("not valid JSON" in " ".join(a["errors"])
               for a in trace["decision_attempts"])


def test_truncated_output_length_is_failed_not_guessed(tmp_path):
    """finish_reason=length + incomplete JSON => failed attempt."""
    truncated = '{"selected_skill": "image_quality_analy'
    ctrl, _ = _controller(
        tmp_path,
        [{"content": truncated, "finish_reason": "length",
          "usage": {"prompt_tokens": 10, "completion_tokens": 1024,
                    "total_tokens": 1034}},
         {"content": truncated, "finish_reason": "length",
          "usage": {"prompt_tokens": 10, "completion_tokens": 1024,
                    "total_tokens": 1034}},
         _decision_content("image_quality_analysis", {"image": "/nonexistent/nope.jpg"}),
         "執行失敗：找不到輸入影像。"],
        max_decision_retries=3,
    )
    trace = ctrl.run_task("檢查 /nonexistent/nope.jpg 的品質")
    assert trace["decision_attempts"][0]["valid"] is False
    assert any("finish_reason=length" in e
               for e in trace["decision_attempts"][0]["errors"])
    assert trace["decision_outcome"] == "ok"  # recovered on attempt 3
    assert trace["decision_retries_used"] == 2


def test_unknown_parameter_rejected(tmp_path):
    bad = json.dumps({"selected_skill": "image_quality_analysis",
                      "reason": "r",
                      "task_parameters": {"image": "a.jpg",
                                          "mystic_filter": True}})
    ctrl, _ = _controller(tmp_path, [bad] * 3, max_decision_retries=3)
    trace = ctrl.run_task("x")
    assert trace["decision_outcome"] == "invalid_after_retries"
    assert trace["execution"] is None
    assert any("unknown parameter" in " ".join(a["errors"])
               for a in trace["decision_attempts"])


def test_missing_required_parameter_rejected(tmp_path):
    bad = json.dumps({"selected_skill": "image_geometry_transform",
                      "reason": "r",
                      "task_parameters": {"image": "a.jpg", "op": "resize"}})
    # 'output' is required for geometry -> must be rejected
    ctrl, _ = _controller(tmp_path, [bad] * 3, max_decision_retries=3)
    trace = ctrl.run_task("x")
    assert trace["decision_outcome"] == "invalid_after_retries"
    assert trace["execution"] is None


def test_output_path_must_be_inside_workdir(tmp_path):
    bad = json.dumps({"selected_skill": "image_geometry_transform",
                      "reason": "r",
                      "task_parameters": {"image": "a.jpg",
                                          "op": "resize", "width": 64,
                                          "output": "/tmp/evil_out.jpg"}})
    ctrl, _ = _controller(tmp_path, [bad] * 3, max_decision_retries=3)
    trace = ctrl.run_task("x")
    assert trace["decision_outcome"] == "invalid_after_retries"
    assert any("must be inside workdir" in " ".join(a["errors"])
               for a in trace["decision_attempts"])


# ------------------------------------------------------------------ execution failure
def test_execution_failure_is_reported_not_hidden(tmp_path):
    """Mock LLM selects a real skill with a NON-EXISTENT input; the real
    skill must fail structurally and the controller must surface it."""
    ctrl, _ = _controller(
        tmp_path,
        [_decision_content("image_quality_analysis",
                           {"image": str(tmp_path / "does_not_exist.jpg")}),
         "執行失敗：找不到輸入影像。"],
    )
    trace = ctrl.run_task("檢查 %s" % (tmp_path / "does_not_exist.jpg"))
    ex = trace["execution"]
    assert ex["status"] == "skill_error"
    assert ex["skill_status"] == "error"
    assert ex["exit_code"] != 0
    assert ex["result"]["status"] == "error"
    assert "error" in ex["result"]
    assert trace["final_response"]["grounded_in_real_execution"] is True
    assert trace["final_response"]["text"].strip()


def test_geometry_execute_real(tmp_path, input_img):
    """Mock LLM + REAL geometry skill (rotate 90) — full loop."""
    out = tmp_path / "rot.jpg"
    ctrl, _ = _controller(
        tmp_path,
        [_decision_content("image_geometry_transform",
                           {"image": str(input_img), "op": "rotate",
                            "angle": 90, "output": str(out)}),
         "旋轉完成。"],
    )
    trace = ctrl.run_task("把照片旋轉 90 度：%s" % input_img)
    ex = trace["execution"]
    assert ex["status"] == "ok"
    assert out.is_file()
    assert ex["result"]["op"] == "rotate"
    # input image must be untouched (skill safety contract)
    assert input_img.is_file()


def test_executor_refuses_unknown_skill_standalone(tmp_path, registry):
    ex = SkillExecutor(registry)
    rec = ex.execute("image_fantasy_enhancer", {})
    assert rec["status"] == "harness_error"
    assert "unknown skill" in rec["error"]


# ------------------------------------------------------------------ validator unit
def test_validate_decision_none_requires_empty_params(tmp_path, registry):
    p, errs = validate_decision(
        {"selected_skill": "none", "reason": "r",
         "task_parameters": {"x": 1}}, registry, tmp_path)
    assert p is None
    assert any("task_parameters must be {}" in e for e in errs)
    p, errs = validate_decision(
        {"selected_skill": "none", "reason": "r",
         "task_parameters": {}}, registry, tmp_path)
    assert p == {} and errs == []
