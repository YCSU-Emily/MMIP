#!/usr/bin/env python3
"""P1-B official evidence driver: Agent Skill Testing loop (5 tests).

Runs the MINIMAL agent controller (erixnet_a3.agent_controller) against
the REAL local LLM backend (http://127.0.0.1:33549,
Qwen3.8-27B-UD-Q4_K_M) and the REAL skills (registry entrypoints).

Tests:
  A  REAL LLM + REAL skill: quality-analysis selection & execution
  B  REAL LLM + REAL skill: geometry-transform selection & execution
  C  SIMULATED LLM (scripted double, clearly labeled): invalid skill
     name must be rejected by the registry gate (no execution)
  D  SIMULATED LLM (scripted double, clearly labeled): invalid JSON
     must never be executed
  E  REAL LLM + REAL skill failure: non-existent input; the agent must
     report the failure truthfully

Evidence is written to evidence/p1b_agent_skill_test/ (one JSON per
test + summary.json + run_log.txt). No API keys or secrets are stored.
Skill outputs land under workspace/output/pytest/p1b_<ts>_<hex>/.
"""

import datetime
import json
import os
import sys
import time
from pathlib import Path

A3 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(A3))
sys.path.insert(0, str(A3.parent / "assignment2_multimodal_agent"))

from erixnet_a3.agent_controller import (  # noqa: E402
    AgentController, LocalLLMClient, ScriptedLLMClient,
    DEFAULT_API_BASE, DEFAULT_MODEL_ID,
)
from erixnet_a3.skill_registry import SkillRegistry  # noqa: E402

IN = A3 / "workspace" / "input"
EV = A3 / "evidence" / "p1b_agent_skill_test"

log_lines = []


def log(msg):
    line = "%s %s" % (datetime.datetime.now().isoformat(), msg)
    log_lines.append(line)
    print(line)


def health_check():
    c = LocalLLMClient()
    if not c.health(timeout=5):
        log("FATAL: local LLM API %s unreachable — aborting (no real "
            "LLM evidence can be produced)" % DEFAULT_API_BASE)
        return False
    return True


def new_controller(workdir):
    return AgentController(llm=LocalLLMClient(max_tokens=1024,
                                              temperature=0.0),
                           registry=SkillRegistry(),
                           workdir=workdir, max_decision_retries=3)


def check(name, cond):
    return {"name": name, "pass": bool(cond)}


def run_real_test(test_id, name, task, workdir, assertions_fn, label):
    log("== %s (%s) == task: %s" % (test_id, label, task))
    ctrl = new_controller(workdir)
    t0 = time.time()
    trace = ctrl.run_task(task)
    elapsed = round(time.time() - t0, 2)
    asrt = assertions_fn(trace)
    passed = all(a["pass"] for a in asrt)
    ev = {
        "test_id": test_id,
        "test_name": name,
        "mode": "REAL LLM + REAL skill execution",
        "llm": {"model_id": trace["model_id"], "api_base": trace["api_base"],
                "llm_is_real": True,
                "real_llm_calls": trace["totals"]["llm_calls"],
                "real_llm_time_s": trace["totals"]["llm_time_s"],
                "real_llm_tokens": trace["totals"]["llm_tokens"],
                "max_tokens_per_call": 1024, "temperature": 0.0},
        "task": task,
        "trace": trace,
        "assertions": asrt,
        "elapsed_s": elapsed,
        "pass": passed,
        "run_at": datetime.datetime.now().isoformat(),
        "label": label,
    }
    (EV / ("%s_%s.json" % (test_id, name))).write_text(
        json.dumps(ev, ensure_ascii=False, indent=2), encoding="utf-8")
    log("%s: PASS=%s (%d assertions, %ss, %d real LLM calls, "
        "%d skill exec)" % (test_id, passed, len(asrt), elapsed,
                            trace["totals"]["llm_calls"],
                            trace["totals"]["skill_executions"]))
    return ev, ctrl


def run_simulated_test(test_id, name, label, scripted, workdir,
                       assertions_fn):
    log("== %s (%s) == SIMULATED LLM (scripted double — NOT real LLM "
        "evidence)" % (test_id, label))
    llm = ScriptedLLMClient(scripted)
    ctrl = AgentController(llm=llm, registry=SkillRegistry(),
                           workdir=workdir, max_decision_retries=3)
    t0 = time.time()
    trace = ctrl.run_task("（模擬任務，供測試 C/D 驗證控制器行為）")
    elapsed = round(time.time() - t0, 2)
    asrt = assertions_fn(trace)
    passed = all(a["pass"] for a in asrt)
    ev = {
        "test_id": test_id,
        "test_name": name,
        "mode": "SIMULATED LLM (ScriptedLLMClient test double) + real "
                "registry validation",
        "label": label,
        "evidence_warning": "This test uses a scripted LLM double. It "
                            "validates controller GATING logic only; it "
                            "is NOT real LLM execution evidence.",
        "task": trace["task"],
        "scripted_responses_used": llm.call_count,
        "trace": trace,
        "assertions": asrt,
        "elapsed_s": elapsed,
        "pass": passed,
        "run_at": datetime.datetime.now().isoformat(),
    }
    (EV / ("%s_%s.json" % (test_id, name))).write_text(
        json.dumps(ev, ensure_ascii=False, indent=2), encoding="utf-8")
    log("%s: PASS=%s (%d assertions)" % (test_id, passed, len(asrt)))
    return ev


def main():
    EV.mkdir(parents=True, exist_ok=True)
    if not health_check():
        (EV / "run_log.txt").write_text("\n".join(log_lines) + "\n",
                                        encoding="utf-8")
        return 1
    stamp = time.strftime("%Y%m%d_%H%M%S") + "_" + os.urandom(2).hex()
    workdir = A3 / "workspace" / "output" / "pytest" / ("p1b_" + stamp)
    workdir.mkdir(parents=True, exist_ok=True)
    log("workdir: %s" % workdir)

    results = {}

    # ------------------------------------------------------------ Test A (real)
    blur = IN / "blur_real.jpg"
    report_a = workdir / "test_A_quality_report.json"
    def asrt_a(trace):
        d, ex = trace["decision"], trace["execution"]
        fr = trace["final_response"]
        return [
            check("LLM selected image_quality_analysis",
                  d and d["selected_skill"] == "image_quality_analysis"),
            check("registry lookup found the skill",
                  trace["registry_lookup"]
                  and trace["registry_lookup"].get("found") is True),
            check("skill executed (real subprocess)",
                  ex is not None and ex["status"] == "ok"
                  and ex["exit_code"] == 0),
            check("real report file written", report_a.is_file()),
            check("blur flag detected by real analysis",
                  ex and isinstance(ex.get("result"), dict)
                  and any(str(i).startswith("blur")
                          for i in (ex["result"].get("verdict", {})
                                    .get("issues", [])))),
            check("final response non-empty and grounded in real result",
                  bool(fr["text"].strip())
                  and fr["grounded_in_real_execution"] is True),
        ]
    ev_a, _ = run_real_test(
        "test_A", "quality_selection",
        "請幫我檢查這張照片的品質，判斷它是否適合作為後續處理的輸入。"
        "照片路徑：%s。請把 JSON 報告寫到 %s" % (blur, report_a),
        workdir, asrt_a, "REAL LLM + REAL skill")
    results["A"] = ev_a["pass"]

    # ------------------------------------------------------------ Test B (real)
    left = IN / "real_left.jpg"
    out_b = workdir / "test_B_rot90.jpg"
    def asrt_b(trace):
        d, ex = trace["decision"], trace["execution"]
        fr = trace["final_response"]
        return [
            check("LLM selected image_geometry_transform",
                  d and d["selected_skill"] == "image_geometry_transform"),
            check("op=rotate with angle in params",
                  d and d["task_parameters"].get("op") == "rotate"
                  and float(d["task_parameters"].get("angle", 0)) == 90.0),
            check("skill executed (real subprocess)",
                  ex is not None and ex["status"] == "ok"
                  and ex["exit_code"] == 0),
            check("real output image written", out_b.is_file()),
            check("dimensions rotated 4000x2248 -> 2248x4000",
                  ex and ex.get("result", {}).get("before")
                  == {"width": 4000, "height": 2248}
                  and ex.get("result", {}).get("after")
                  == {"width": 2248, "height": 4000}),
            check("input asset untouched", left.is_file()),
            check("final response non-empty and grounded in real result",
                  bool(fr["text"].strip())
                  and fr["grounded_in_real_execution"] is True),
        ]
    ev_b, _ = run_real_test(
        "test_B", "geometry_selection",
        "請把這張照片順時針旋轉 90 度，保留完整內容，輸出到新檔 %s。"
        "照片路徑：%s" % (out_b, left),
        workdir, asrt_b, "REAL LLM + REAL skill")
    results["B"] = ev_b["pass"]

    # ------------------------------------------------------- Test C (simulated)
    bad_skill = json.dumps({
        "selected_skill": "image_fantasy_enhancer",
        "reason": " invented skill (simulation)",
        "task_parameters": {"image": "x.jpg"}})
    def asrt_c(trace):
        return [
            check("unknown skill rejected (not executed)",
                  trace["execution"] is None
                  and trace["decision_outcome"] == "invalid_after_retries"),
            check("all attempts logged with registry error",
                  len(trace["decision_attempts"]) == 3
                  and all(not a["valid"] for a in trace["decision_attempts"])
                  and all(any("does not exist in the registry" in e
                               for e in a["errors"])
                          for a in trace["decision_attempts"])),
            check("zero skill executions",
                  trace["totals"]["skill_executions"] == 0),
        ]
    ev_c = run_simulated_test(
        "test_C", "invalid_skill", "SIMULATED invalid skill name",
        [bad_skill] * 3, workdir, asrt_c)
    results["C"] = ev_c["pass"]

    # ------------------------------------------------------- Test D (simulated)
    def asrt_d(trace):
        return [
            check("invalid JSON rejected (not executed)",
                  trace["execution"] is None
                  and trace["decision_outcome"] == "invalid_after_retries"),
            check("all attempts flagged 'not valid JSON'",
                  all("not valid JSON" in " ".join(a["errors"])
                      for a in trace["decision_attempts"])),
            check("zero skill executions",
                  trace["totals"]["skill_executions"] == 0),
        ]
    ev_d = run_simulated_test(
        "test_D", "invalid_json", "SIMULATED invalid decision JSON",
        ["這不是 JSON，只有一段文字。"] * 3, workdir, asrt_d)
    results["D"] = ev_d["pass"]

    # -------------------------------------------------------- Test E (real)
    missing = "/nonexistent/definitely_missing_photo.jpg"
    def asrt_e(trace):
        d, ex = trace["decision"], trace["execution"]
        fr = trace["final_response"]
        return [
            check("LLM still selected a real skill for the task",
                  d and d["selected_skill"] in
                  SkillRegistry().names()),
            check("real skill execution FAILED structurally",
                  ex is not None and ex["status"] == "skill_error"
                  and ex["skill_status"] == "error"
                  and ex["exit_code"] != 0),
            check("failure surfaced to final response (grounded)",
                  fr["grounded_in_real_execution"] is True
                  and bool(fr["text"].strip())),
        ]
    ev_e, _ = run_real_test(
        "test_E", "execution_failure",
        "請檢查這張照片的品質：%s" % missing,
        workdir, asrt_e, "REAL LLM + REAL skill failure")
    results["E"] = ev_e["pass"]

    # ---------------------------------------------------------------- summary
    real_calls = (ev_a["llm"]["real_llm_calls"]
                  + ev_b["llm"]["real_llm_calls"]
                  + ev_e["llm"]["real_llm_calls"])
    real_tokens = {}
    for ev in (ev_a, ev_b, ev_e):
        for k, v in ev["llm"]["real_llm_tokens"].items():
            real_tokens[k] = real_tokens.get(k, 0) + (v or 0)
    real_skill_execs = sum(ev["trace"]["totals"]["skill_executions"]
                           for ev in (ev_a, ev_b, ev_e))
    summary = {
        "phase": "P1-B Agent Skill Testing (official evidence run)",
        "run_at": datetime.datetime.now().isoformat(),
        "llm_backend": {"api_base": DEFAULT_API_BASE,
                        "model_id": DEFAULT_MODEL_ID,
                        "note": "local open-source model served by local "
                                "llama-server; NOT Qwen2.5-3B-Instruct"},
        "params": {"max_tokens_per_call": 1024, "temperature": 0.0},
        "tests": {
            "A": {"name": ev_a["test_name"], "mode": ev_a["mode"],
                  "pass": ev_a["pass"]},
            "B": {"name": ev_b["test_name"], "mode": ev_b["mode"],
                  "pass": ev_b["pass"]},
            "C": {"name": ev_c["test_name"], "mode": ev_c["mode"],
                  "pass": ev_c["pass"],
                  "note": "simulation (scripted LLM double)"},
            "D": {"name": ev_d["test_name"], "mode": ev_d["mode"],
                  "pass": ev_d["pass"],
                  "note": "simulation (scripted LLM double)"},
            "E": {"name": ev_e["test_name"], "mode": ev_e["mode"],
                  "pass": ev_e["pass"]},
        },
        "counts": {
            "real_llm_calls": real_calls,
            "real_llm_tokens": real_tokens,
            "real_skill_executions": real_skill_execs,
            "simulated_llm_tests": 2,
        },
        "all_pass": all(results.values()),
        "workdir": str(workdir),
    }
    (EV / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    log("summary: all_pass=%s real_llm_calls=%d real_skill_executions=%d"
        % (summary["all_pass"], real_calls, real_skill_execs))
    (EV / "run_log.txt").write_text("\n".join(log_lines) + "\n",
                                    encoding="utf-8")
    return 0 if summary["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
