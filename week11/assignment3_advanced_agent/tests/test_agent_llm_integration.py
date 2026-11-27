"""REAL LLM INTEGRATION TESTS — P1-B Agent Skill Testing.

INDEPENDENTLY MARKED: these tests call the REAL local LLM backend
(http://127.0.0.1:33549, model Qwen3.8-27B-UD-Q4_K_M) and execute the
REAL skills through the registry entrypoint. They are the only tests
in this package that count as real-LLM execution evidence (together
with the official driver ``scripts/run_p1b_skill_tests.py``).

If the local LLM API is not reachable at collection time, the whole
module is SKIPPED (with a clear reason) — skipping is never reported
as a pass, and the official evidence run is the driver script.
"""

import json
import urllib.request

import pytest

from erixnet_a3.agent_controller import AgentController, LocalLLMClient

API_BASE = "http://127.0.0.1:33549"
MODEL_ID = "Qwen3.8-27B-UD-Q4_K_M"


def _api_reachable() -> bool:
    try:
        with urllib.request.urlopen(API_BASE + "/health", timeout=4) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(
    not _api_reachable(),
    reason="REAL LLM integration skipped: local LLM API %s unreachable "
           "(use scripts/run_p1b_skill_tests.py for the official P1-B "
           "evidence run)" % API_BASE)


@pytest.fixture()
def llm():
    return LocalLLMClient(base_url=API_BASE, model_id=MODEL_ID,
                          max_tokens=1024, temperature=0.0)


# ------------------------------------------------------------- Test A (real)
def test_real_llm_skill_a_selection_and_execution(out_dir, blur_img, assets,
                                                  llm):
    """A task that only the quality-analysis skill fits: the REAL LLM
    must select image_quality_analysis and the REAL skill must run."""
    report = out_dir / "test_A_quality_report.json"
    ctrl = AgentController(llm=llm, workdir=out_dir)
    trace = ctrl.run_task(
        "請幫我檢查這張照片的品質，判斷它是否適合作為後續處理的輸入。"
        "照片路徑：%s。請把 JSON 報告寫到 %s" % (blur_img, report))
    # decision
    assert trace["decision"] is not None, trace["decision_attempts"]
    assert trace["decision"]["selected_skill"] == "image_quality_analysis"
    # real execution through the registry entrypoint
    ex = trace["execution"]
    assert ex is not None
    assert ex["status"] == "ok", ex
    assert ex["skill_status"] == "ok"
    assert ex["exit_code"] == 0
    assert ex["result"]["status"] == "ok"
    # the blur asset was designed to trip the blur gate
    # (issue strings are annotated, e.g. "blur (laplacian_var 1.2 < 100)")
    issues = ex["result"]["verdict"]["issues"]
    assert any(i.startswith("blur") for i in issues), issues
    # real report file written by the skill
    assert report.is_file()
    rep = json.loads(report.read_text(encoding="utf-8"))
    assert rep["verdict"]["pass"] is False
    # final response grounded in the real (failing-quality) result
    assert trace["final_response"]["grounded_in_real_execution"] is True
    assert trace["final_response"]["text"].strip()
    # evidence-grade fields present
    assert trace["model_id"] == MODEL_ID
    assert all(a.get("usage") for a in trace["decision_attempts"])
    assert trace["totals"]["llm_calls"] >= 2


# ------------------------------------------------------------- Test B (real)
def test_real_llm_skill_b_selection_and_execution(out_dir, input_img,
                                                  assets, llm):
    """A task that only the geometry-transform skill fits: the REAL LLM
    must select image_geometry_transform and the REAL skill must run."""
    out_img = out_dir / "test_B_rot90.jpg"
    ctrl = AgentController(llm=llm, workdir=out_dir)
    trace = ctrl.run_task(
        "請把這張照片順時針旋轉 90 度，保留完整內容，輸出到新檔 %s。"
        "照片路徑：%s" % (out_img, input_img))
    assert trace["decision"] is not None, trace["decision_attempts"]
    assert trace["decision"]["selected_skill"] == "image_geometry_transform"
    ex = trace["execution"]
    assert ex is not None
    assert ex["status"] == "ok", ex
    assert ex["result"]["op"] == "rotate"
    # real output file with real, expected dimensions (4000x2248 -> 2248x4000)
    assert out_img.is_file()
    assert ex["result"]["before"] == {"width": 4000, "height": 2248}
    assert ex["result"]["after"] == {"width": 2248, "height": 4000}
    # input asset untouched (skill safety contract)
    assert input_img.is_file()
    assert trace["final_response"]["grounded_in_real_execution"] is True
    assert trace["final_response"]["text"].strip()
    assert trace["model_id"] == MODEL_ID


# ------------------------------------------------------------- Test E (real)
def test_real_llm_execution_failure_reported_honestly(out_dir, llm):
    """The task points at a NON-EXISTENT image: the REAL skill fails
    structurally and the agent must report the failure truthfully."""
    missing = "/nonexistent/definitely_missing_photo.jpg"
    ctrl = AgentController(llm=llm, workdir=out_dir)
    trace = ctrl.run_task("請檢查這張照片的品質：%s" % missing)
    assert trace["decision"] is not None, trace["decision_attempts"]
    assert trace["decision"]["selected_skill"] == "image_quality_analysis"
    ex = trace["execution"]
    assert ex is not None
    assert ex["status"] == "skill_error"
    assert ex["skill_status"] == "error"
    assert ex["exit_code"] != 0
    assert ex["result"]["status"] == "error"
    # final response must be grounded in the real failure
    fr = trace["final_response"]
    assert fr["grounded_in_real_execution"] is True
    assert fr["text"].strip()
