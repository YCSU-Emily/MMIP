#!/usr/bin/env python3
"""Phase C Orchestrator — 完整 10 段流程，每段有明確狀態與證據。

流程（原始 spec「自行撰寫程式碼的流程」）：
  1. Task
  2. Read Skills（2 個 SKILL.md）
  3. Inspect 11 Functions
  4. Capability Matching（真實 CapabilityMatcher）
  5. Capability Gap 判定
  6. Security Gate（預設 STOP；--allow-degraded-sandbox 才繼續）
  7. CodeGen（真實 LLM，最多 2 次錯誤回饋）
  8. Code Validation（AST）
  9. Sandbox Execution
  10. Result Verification + Final Report

每段保存：input / output / status / error / timestamp / sha256（適用時）。
輸出目錄：workspace/output/codegen_demo/
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
import time

A3 = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(A3))

# 每次執行使用獨立 run_<ts>/ 子目錄 → 不覆蓋任何舊有實驗紀錄（Step 1 要求 10）
BASE_OUT = A3 / "workspace" / "output" / "codegen_demo"
OUT: pathlib.Path = BASE_OUT
STAGES: pathlib.Path = BASE_OUT / "stages"

TASK = (
    "使用 FFT 分析影像上的週期性摩爾紋（moiré）干涉紋理，"
    "移除該週期性干擾，同時保留主要影像結構（形狀、紋理、亮度）。"
)


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: pathlib.Path) -> str | None:
    return sha256_bytes(p.read_bytes()) if p.exists() else None


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def save_stage(n: int, name: str, data: dict) -> dict:
    data = {
        "stage": f"{n:02d}_{name}",
        "timestamp": data.get("timestamp") or now(),
        **data,
    }
    (STAGES / f"stage_{n:02d}_{name}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    data["sha256_stage_record"] = sha256_bytes(
        (STAGES / f"stage_{n:02d}_{name}.json").read_bytes()
    )
    return data


def probe_isolation() -> dict:
    """實測本環境 OS 層隔離能力（每次執行都重新探測，留原始輸出）。"""
    def run(cmd):
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            return {"cmd": " ".join(cmd), "rc": p.returncode,
                    "output": (p.stderr or p.stdout).strip()[:400]}
        except Exception as e:  # noqa: BLE001
            return {"cmd": " ".join(cmd), "rc": None, "error": str(e)}

    return {
        "unshare_userns_net": run(["unshare", "-r", "-n", "true"]),
        "bwrap_netns": run(["bwrap", "--ro-bind", "/", "/", "--dev", "/dev",
                            "--proc", "/proc", "--unshare-net", "--unshare-pid",
                            "/usr/bin/true"]),
        "sudo_nopasswd": run(["sudo", "-n", "true"]),
        "podman": run(["which", "podman"]),
        "docker": run(["which", "docker"]),
        "kernel_userns_sysctl": (
            pathlib.Path("/proc/sys/kernel/unprivileged_userns_clone").read_text().strip()
            if pathlib.Path("/proc/sys/kernel/unprivileged_userns_clone").exists()
            else "absent"
        ),
        "verdict": (
            "本環境無法啟用 user namespace（EPERM）→ bwrap/netns/容器皆不可用；"
            "無免密 sudo → 無法建立獨立低權限帳號。OS 層 網路/檔案系統/帳號 隔離"
            "皆無法提供。"
        ),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow-degraded-sandbox", action="store_true",
                    help="人工批准後，以 靜態AST+程序級+RLIMIT（無 OS 層隔離）繼續")
    args = ap.parse_args()

    # 本次執行的獨立目錄（舊 run_* 子目錄一律不觸碰）
    global OUT, STAGES
    OUT = BASE_OUT / f"run_{time.strftime('%Y%m%d_%H%M%S')}"
    STAGES = OUT / "stages"
    STAGES.mkdir(parents=True, exist_ok=True)
    log: list[dict] = []

    # 執行前後：pipeline 自身完整性（防止生成碼修改 pipeline）
    pipeline_files = sorted((A3 / "codegen_pipeline").glob("*.py"))
    pre_sha = {str(p.relative_to(A3)): sha256_file(p) for p in pipeline_files}

    # ---- Stage 1: Task ------------------------------------------------
    task_file = OUT / "task.json"
    task_file.write_text(json.dumps({"task": TASK}, ensure_ascii=False, indent=2))
    log.append(save_stage(1, "task", {
        "input": "user request (Phase C spec)",
        "output": str(task_file),
        "task": TASK,
        "status": "ok",
        "error": None,
        "sha256_task_file": sha256_file(task_file),
    }))

    # ---- Stage 2: Read Skills ----------------------------------------
    skills = []
    for sd in sorted((A3 / "skills").iterdir()):
        md = sd / "SKILL.md"
        skills.append({
            "skill": sd.name,
            "path": str(md.relative_to(A3)),
            "bytes": md.stat().st_size,
            "sha256": sha256_file(md),
            "read": md.read_text(encoding="utf-8"),
        })
    (OUT / "skills_read.json").write_text(
        json.dumps([{k: v for k, v in s.items() if k != "read"} | {"read_bytes": len(s["read"])} for s in skills],
                   ensure_ascii=False, indent=2))
    log.append(save_stage(2, "read_skills", {
        "input": [s["path"] for s in skills],
        "output": str(OUT / "skills_read.json"),
        "skills": [{k: v for k, v in s.items() if k != "read"} for s in skills],
        "status": "ok",
        "error": None,
    }))

    # ---- Stage 3: Inspect 11 Functions --------------------------------
    from erixnet_a3.function_registry import get_registry
    reg = get_registry()
    funcs = []
    for name in sorted(reg.list_ids()):
        e = reg.get(name)
        funcs.append({
            "id": name,
            "category": e.category,
            "description": e.description,
            "input_schema_keys": sorted((e.input_schema or {}).keys()),
            "source": e.source,
            "importable": e.importable,
            "verified": e.verified,
        })
    (OUT / "functions_inspected.json").write_text(
        json.dumps({"count": len(funcs), "functions": funcs}, ensure_ascii=False, indent=2))
    log.append(save_stage(3, "inspect_functions", {
        "input": "FunctionRegistry (production, read-only)",
        "output": str(OUT / "functions_inspected.json"),
        "count": len(funcs),
        "ids": [f["id"] for f in funcs],
        "status": "ok" if len(funcs) == 11 else "unexpected_count",
        "error": None if len(funcs) == 11 else f"expected 11, got {len(funcs)}",
    }))

    # ---- Stage 4/5: Matching + Gap ------------------------------------
    from erixnet_a3.react.capability_matcher import CapabilityMatcher
    from erixnet_a3.skill_registry import SkillRegistry
    sreg = SkillRegistry()
    sreg.discover()

    assets_dir = OUT / "assets"
    from codegen_pipeline.make_test_asset import build as build_asset
    build_asset(assets_dir)
    moire = assets_dir / "test_input_moire.png"

    matcher = CapabilityMatcher(TASK, {"input_images": [str(moire)]}, reg, sreg)
    rows = matcher.match()
    rows_data = [
        {"id": r.id, "type": r.type, "base": r.base, "gates": r.gates,
         "final": r.final, "note": r.reason}
        for r in rows
    ]
    (OUT / "matcher_rows.json").write_text(
        json.dumps({"task": TASK, "rows": rows_data}, ensure_ascii=False, indent=2))

    non_codegen = [r for r in rows if r.type != "codegen"]
    codegen_rows = [r for r in rows if r.type == "codegen"]
    top_non_codegen = max(r.final for r in non_codegen)
    codegen_final = max((r.final for r in codegen_rows), default=0)
    gap = top_non_codegen < codegen_final and codegen_final > 0
    log.append(save_stage(4, "matching", {
        "input": {"task": TASK, "state": {"input_images": [str(moire)]}},
        "output": str(OUT / "matcher_rows.json"),
        "rows": rows_data,
        "status": "ok",
        "error": None,
    }))
    log.append(save_stage(5, "capability_gap", {
        "input": "stage 04 matcher rows",
        "top_non_codegen_final": top_non_codegen,
        "codegen_final": codegen_final,
        "gap_determined": gap,
        "reason": (
            "11 Functions + 2 Skills 中沒有任何候選對 frequency-domain moiré 移除 "
            "有正向分數（G1 domain 不匹配）；僅 self_code_generation final>0 → "
            "判定現有 capability 不足，需 Agent 自行產生程式碼。"
            if gap else "gap 判定失敗：存在正向分數的既有候選"
        ),
        "status": "ok" if gap else "failed",
        "error": None if gap else "existing capability available — Phase C not triggered",
    }))

    # ---- Stage 6: Security Gate ---------------------------------------
    iso = probe_isolation()
    (OUT / "isolation_probe.json").write_text(
        json.dumps(iso, ensure_ascii=False, indent=2))
    gate = {
        "input": "OS-level isolation probe (live)",
        "output": str(OUT / "isolation_probe.json"),
        "probe": iso,
        "provisioned_protections": [
            "AST import allowlist (numpy/PIL/math only)",
            "AST file-API path literal enforcement (input.png/output.png only)",
            "eval/exec/compile/open/getattr/dunder ban",
            "subprocess isolated child + python -I",
            "cwd pinned to sandbox work dir",
            "env filtered (PATH only; no proxy/secrets)",
            "stdin=DEVNULL; stdout/stderr captured",
            "timeout 120s SIGKILL (sandbox_executor.TIMEOUT_S)",
            "RLIMIT_CPU/AS/NOFILE in child",
            "post-run pipeline SHA integrity check",
        ],
        "not_provisioned": [
            "no network namespace (userns blocked: EPERM — probe evidence above)",
            "no dedicated low-privilege account (no passwordless sudo)",
            "no filesystem mount isolation (bwrap requires userns; no podman/docker)",
        ],
        "claim": "不宣稱 OS 層完整 Sandbox 安全性（spec 禁止）",
    }
    if args.allow_degraded_sandbox:
        gate.update({"status": "approved_degraded", "error": None,
                     "note": "--allow-degraded-sandbox 已提供（人工批准）"})
    else:
        gate.update({
            "status": "STOPPED_PENDING_APPROVAL",
            "error": "OS-level isolation unavailable in this environment; "
                     "spec requires stop + risk report before executing LLM-generated code",
        })
    log.append(save_stage(6, "security_gate", gate))

    if gate["status"] != "approved_degraded":
        _final(log, pre_sha, pipeline_files, status="stopped_at_security_gate")
        print(json.dumps({
            "status": "STOPPED_AT_SECURITY_GATE",
            "report": str(OUT / "phase_c_report.json"),
            "reason": "OS-level isolation unavailable (see stages/stage_06_security_gate.json)",
        }, ensure_ascii=False, indent=2))
        return 10

    # ---- Stage 7–9: CodeGen (+Validation +Sandbox per attempt) ---------
    from codegen_pipeline import codegen_generator, sandbox_executor
    from codegen_pipeline.code_validator import validate as ast_validate

    attempts: list[dict] = []

    def validate_and_run(code: str):
        rep = ast_validate(code)
        rec = {"ast": rep.__dict__}
        if not rep.passed:
            attempts.append(rec)
            return False, "AST validation failed: " + "; ".join(rep.violations[:8])
        exe = sandbox_executor.run_code(
            code, moire, OUT / f"sandbox_run_attempt{len(attempts) + 1}")
        rec["execution"] = exe.__dict__
        attempts.append(rec)
        if not exe.ok:
            why = "timeout" if exe.timed_out else f"exit={exe.exit_code}"
            return False, f"sandbox execution failed ({why}): {exe.stderr[-500:]}"
        return True, ""

    llm_cfg = {
        "base_url": "http://127.0.0.1:36293",
        "model_id": "Qwen3.8-27B-UD-Q4_K_M",
        # 2026-11-27: raised 4096 -> 16384. This model is a thinking model:
        # reasoning + content share the completion budget. Measured: the Phase C
        # prompt consumes ~6948 completion tokens (reasoning ~20k chars + code),
        # so 4096 always truncated to empty content (finish_reason=length).
        "max_tokens": 16384,
        "temperature": 0.0,
        "timeout": 600,
    }
    t0 = time.time()
    try:
        gen = codegen_generator.generate(llm_cfg, validate_and_run, max_attempts=2)
        codegen_error = None
    except codegen_generator.CodegenLLMError as e:
        gen = codegen_generator.CodegenResult()
        codegen_error = str(e)

    for i, g in enumerate(gen.generations, 1):
        d = OUT / f"codegen_attempt_{i}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "prompt.txt").write_text(g.prompt, encoding="utf-8")
        (d / "llm_raw_response.txt").write_text(g.raw_content, encoding="utf-8")
        if g.reasoning_content:
            (d / "llm_reasoning_content.txt").write_text(g.reasoning_content, encoding="utf-8")
        (d / "generated_code.py").write_text(g.extracted_code, encoding="utf-8")
        (d / "attempt_record.json").write_text(json.dumps({
            "attempt": g.attempt, "ts": g.ts, "usage": g.usage,
            "response_time_s": g.response_time_s,
            "prompt_sha256": sha256_bytes(g.prompt.encode()),
            "raw_response_sha256": sha256_bytes(g.raw_content.encode()),
            "code_sha256": sha256_bytes(g.extracted_code.encode()),
            "error": g.error,
        }, ensure_ascii=False, indent=2))

    log.append(save_stage(7, "codegen", {
        "input": "LLM prompt (see codegen_attempt_*/prompt.txt)",
        "llm": llm_cfg | {"is_real": True, "mock": False},
        "output": [str(OUT / f"codegen_attempt_{i}") for i in range(1, len(gen.generations) + 1)],
        "attempts": len(gen.generations),
        "failed": gen.failed,
        "failure_reason": codegen_error or gen.failure_reason,
        "final_code_sha256": sha256_bytes(gen.final_code.encode()) if gen.final_code else None,
        "status": "ok" if not gen.failed else "failed",
        "error": codegen_error or (gen.failure_reason[:300] if gen.failed else None),
        "elapsed_s": round(time.time() - t0, 1),
    }))

    # ---- Stage 8: Validation summary (per attempt, from attempts[]) ----
    log.append(save_stage(8, "code_validation", {
        "input": "generated code per attempt",
        "output": [a for a in attempts],
        "status": "ok" if not gen.failed else "failed",
        "error": None,
    }))
    stage9_out = []
    for a in attempts:
        ex = a.get("execution")
        if ex:
            ex = dict(ex)
            out_p = pathlib.Path(ex["sandbox_dir"]) / "output.png"
            if out_p.exists():
                ex["output_sha256"] = sha256_file(out_p)
            stage9_out.append(ex)
    log.append(save_stage(9, "sandbox_execution", {
        "input": "AST-passed generated code",
        "output": stage9_out,
        "status": "ok" if not gen.failed else "failed",
        "error": None,
    }))

    # ---- Stage 10: Result Verification ---------------------------------
    ver = None
    if not gen.failed:
        from codegen_pipeline import result_verifier
        out_img = None
        for d in sorted(OUT.glob("sandbox_run_attempt*")):
            cand = d / "output.png"
            if cand.exists():
                out_img = cand
        ver = result_verifier.verify(assets_dir, out_img)
        (OUT / "verification.json").write_text(
            json.dumps(ver, ensure_ascii=False, indent=2))
        log.append(save_stage(10, "result_verification", {
            "input": "output.png vs test_input_moire.png / test_input_clean.png",
            "output": str(OUT / "verification.json"),
            "report": ver,
            "status": "ok" if ver["verdict"]["pass"] else "verification_failed",
            "error": None if ver["verdict"]["pass"] else ver["verdict"]["reason"],
        }))
    else:
        log.append(save_stage(10, "result_verification", {
            "input": None, "output": None,
            "status": "skipped_codegen_failed",
            "error": "no generated code to verify (codegen stage failed)",
        }))

    # ---- Final Report ---------------------------------------------------
    _final(log, pre_sha, pipeline_files,
           status="success" if (gen.failed is False and ver and ver["verdict"]["pass"])
           else ("partial_codegen_ok_verify_failed" if not gen.failed else "failed_codegen"))
    print(json.dumps({
        "status": log[-1]["status"],
        "report": str(OUT / "phase_c_report.json"),
        "codegen_failed": gen.failed,
        "verification": (ver or {}).get("verdict"),
    }, ensure_ascii=False, indent=2))
    return 0 if log[-1]["status"] == "success" else 1


def _final(log: list, pre_sha: dict, pipeline_files: list, status: str) -> None:
    post_sha = {str(p.relative_to(A3)): sha256_file(p) for p in pipeline_files}
    report = {
        "pipeline": "Phase C Self-Code (Experimental — NOT integrated into Production Agent)",
        "finished_at": now(),
        "status": status,
        "stages": log,
        "pipeline_integrity": {
            "pre": pre_sha,
            "post": post_sha,
            "unchanged": pre_sha == post_sha,
        },
        "final_response": (
            "Agent 自行產生之程式碼（非既有 Skill/Function）。"
            "Pipeline 為獨立實驗管線，未整合進 Production Agent。"
            if status == "success"
            else "本次執行未在 100% 成功狀態結束；詳細狀態見 stages。"
        ),
        "claim_limitation": (
            "Sandbox 隔離 = 靜態 AST + 程序級 + RLIMIT + timeout；"
            "本環境無法提供 OS 層（netns/mount/帳號）隔離，不宣稱完整 Sandbox 安全性。"
        ),
    }
    # sha256_report = 報告 JSON（不含 sha256_report 欄位）的 SHA-256
    body = json.dumps(report, ensure_ascii=False, indent=2)
    report["sha256_report"] = sha256_bytes(body.encode("utf-8"))
    rp = OUT / "phase_c_report.json"
    rp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
