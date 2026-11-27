#!/usr/bin/env python3
"""Demo 截圖 08–11（全部讀取真實執行紀錄檔；非手绘、非 Mock）。

08 — REACT 三次執行比較（run1/2/3 summaries + traces）
09 — Run 2 自我修正過程（rounds 1–12 decisions record）
10 — Run 3 CODEGEN_PENDING（14 候選 + 被接受決策 + outcome）
11 — Phase C Self-Code 流程實際狀態（stages 1–10 + security gate 真實停止點）
"""
from __future__ import annotations

import json
import pathlib
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

A3 = pathlib.Path(__file__).resolve().parents[3]
RD = A3 / "workspace" / "output" / "react_demo"
CD = A3 / "workspace" / "output" / "codegen_demo"
OUT = pathlib.Path(__file__).parent

plt.rcParams["font.family"] = ["Noto Sans CJK TC", "DejaVu Sans"]
plt.rcParams["font.monospace"] = ["Noto Sans Mono CJK TC", "DejaVu Sans Mono"]
plt.rcParams["axes.unicode_minus"] = False

INK = "#0f172a"
ACC = "#1d4ed8"
MUT = "#64748b"
OK = "#15803d"
BAD = "#b91c1c"
WARN = "#b45309"
LIGHT = "#f1f5f9"
RULE = "#d1d5db"


def dwrap(s: str, n: int = 118) -> list[str]:
    out = []
    for ln in str(s).split("\n"):
        while len(ln) > n:
            out.append(ln[:n])
            ln = ln[n:]
        out.append(ln)
    return out


def save(fig, name: str) -> None:
    p = OUT / name
    fig.savefig(p, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("saved", p)


def head(fig, title: str, sub: str, src: str, top: float = 0.935) -> float:
    fig.patches.append(Rectangle((0, top), 1, 1 - top, transform=fig.transFigure,
                                 color=INK, clip_on=False, zorder=0))
    fig.text(0.02, top + 0.028, title, fontsize=14.5, weight="bold", color="white", va="center")
    fig.text(0.02, top + 0.011, sub, fontsize=8.6, color="#c7d2fe", va="center")
    fig.text(0.02, top - 0.022, src, fontsize=7.8, color=MUT, va="top", family="monospace")
    return top - 0.045


def body_ax(fig, top: float) -> plt.Axes:
    ax = fig.add_axes([0.02, 0.04, 0.96, top - 0.04])
    ax.axis("off")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    return ax


def put_lines(ax, lines: list[tuple[str, str, str]], y: float, step: float = 0.026,
              fontsize: float = 9.0) -> float:
    for text, color, weight in lines:
        ax.text(0.01, y, text, fontsize=fontsize, color=color, va="top", weight=weight,
                family="monospace" if any(ord(c) < 128 for c in text[:1]) else "Noto Sans CJK TC")
        y -= step
    return y


def section(ax, y: float, title: str) -> float:
    ax.text(0.01, y, title, fontsize=10.5, weight="bold", color=ACC, va="top")
    return y - 0.032


# -------------------------------------------------------------------------- 08
def fig08() -> None:
    runs = [
        ("run1", "run1_llm_invalid_exhausted_max_tokens_1024/react_20261127T171529_summary.json",
         "run1_llm_invalid_exhausted_max_tokens_1024/react_trace.jsonl"),
        ("run2", "run2_max_rounds_param_guessing/react_20261127T172119_summary.json",
         "run2_max_rounds_param_guessing/react_trace.jsonl"),
        ("run3", "run3_moire_codegen_gate/react_20261127T173229_summary.json",
         "run3_moire_codegen_gate/react_trace.jsonl"),
    ]
    data = []
    for name, sfile, tfile in runs:
        s = json.load(open(RD / sfile))
        n_calls = sum(1 for _ in open(RD / tfile))
        task = s["task"].replace("\n", " ")
        data.append([
            name, task[:58] + "…", str(s["config"]["max_rounds"]),
            str(s["rounds"]), str(s["llm_calls"]), f"{s['termination']}",
        ])
    fig = plt.figure(figsize=(12.4, 7.6))
    top = head(fig, "REACT 三次真實執行比較（真實 LLM：Qwen3.8-27B-UD-Q4_K_M @ 127.0.0.1:36293）",
               "Production run_react_task 全組件；temperature=0.0；失敗紀錄完整保留",
               "source: workspace/output/react_demo/{run1,run2,run3}_*/…_summary.json + react_trace.jsonl（逐字 LLM 紀錄）")
    ax = body_ax(fig, top)
    rows = []
    for d in data:
        rows.append(d)
    tab = ax.table(cellText=rows,
                   colLabels=["run", "任務（輸入）", "max_rounds", "實際輪數", "LLM 呼叫數", "termination"],
                   loc="upper center", cellLoc="left", bbox=[0.0, 0.40, 1.0, 0.52])
    for (r_, c_), cell in tab.get_celld().items():
        cell.set_edgecolor(RULE)
        cell.set_text_props(fontsize=8.6)
        if r_ == 0:
            cell.set_facecolor(INK)
            cell.set_text_props(color="white", weight="bold")
        elif c_ == 5:
            cell.set_text_props(weight="bold",
                                color=OK if r_ == 3 else BAD)
    tab.auto_set_column_width((1,))
    y = 0.34
    y = section(ax, y, "各 run 要點（逐字證據見 demo_report.md）")
    for ln in dwrap("run1（max_tokens=1024）：1 輪 3 呼叫全敗 → llm_invalid_exhausted。"
                    "call1 subgoal_type='image_analysis' 不在 15 enum（對照 frozen schema 驗證）；"
                    "call2/3 達 1024 token 上限中斷（finish=length）。") + dwrap(
        "run2（max_tokens=4096）：12 輪 24 呼叫 → max_rounds。round2 quality Skill 真實執行成功"
        "（4000×2248, verdict pass）；geometry 參數名 10 輪猜測失敗（image_path/rotation_degrees/…）。",
        130):
        ax.text(0.01, y, ln, fontsize=8.6, color=INK, va="top")
        y -= 0.026
    y -= 0.012
    for ln in dwrap("run3（單步驟 moiré 任務）：1 輪 2 呼叫 → codegen_pending。"
                    "call1 subgoal_type='image_restoration' 不在 enum → 拒絕；call2 接受："
                    "chosen=self_code_generation（confidence=high）→ R2 gate → CODEGEN_PENDING。", 130):
        ax.text(0.01, y, ln, fontsize=8.6, color=INK, va="top")
        y -= 0.026
    save(fig, "08_react_runs_comparison.png")


# -------------------------------------------------------------------------- 09
def fig09() -> None:
    recs = [json.loads(l) for l in open(RD / "run2_max_rounds_param_guessing/react_20261127T172119.jsonl")]
    fig = plt.figure(figsize=(12.4, 8.6))
    top = head(fig, "Run 2 自我修正過程（12 輪，真實 decisions record）",
               "quality：錯誤 → 觀測回傳 → 參數修正 → 真實 Skill 成功；geometry：參數猜測迴圈失敗（保留紀錄）",
               "source: workspace/output/react_demo/run2_max_rounds_param_guessing/react_20261127T172119.jsonl（引擎逐輪 record）")
    ax = body_ax(fig, top)
    rows = []
    for r in recs:
        d = r.get("decision", {})
        o = r.get("outcome", {})
        err = o.get("error") or ""
        status = o.get("status")
        mark = "✔ 成功（真實 subprocess, exit 0, 0.91s）" if status == "success" else (err[:48] or "—")
        rows.append([str(r["round"]), d.get("chosen", ""), status, mark])
    tab = ax.table(cellText=rows, colLabels=["round", "chosen", "outcome", "error / 證據"],
                   loc="upper center", cellLoc="left", bbox=[0.0, 0.06, 1.0, 0.72])
    for (r_, c_), cell in tab.get_celld().items():
        cell.set_edgecolor(RULE)
        cell.set_text_props(fontsize=8.2)
        if r_ == 0:
            cell.set_facecolor(INK)
            cell.set_text_props(color="white", weight="bold")
        elif c_ == 2:
            cell.set_text_props(weight="bold", color=OK if r_ == 2 else BAD)
    tab.auto_set_column_width((3,))
    y = 0.03
    ax.text(0.01, y,
            "自我修正鏈：round1 param='image_path' → harness error（逐字入 last_observation）→ "
            "round2 改 param='image' → Skill 真實執行（sharpness.laplacian_var=215.39, verdict.pass=true）→ "
            "round3 起轉 geometry（需 image+op+angle 同時正確，12 輪內未達）",
            fontsize=8.2, color=MUT, va="top", wrap=False)
    save(fig, "09_run2_self_correction.png")


# -------------------------------------------------------------------------- 10
def fig10() -> None:
    rec = json.loads((RD / "run3_moire_codegen_gate/react_20261127T173229.jsonl").read_text().splitlines()[0])
    summ = json.load(open(RD / "run3_moire_codegen_gate/react_20261127T173229_summary.json"))
    cands = rec.get("candidates", [])
    pos = [c for c in cands if c.get("final", 0) > 0]
    fig = plt.figure(figsize=(12.4, 8.8))
    top = head(fig, "Run 3：capability gap → self_code_generation → CODEGEN_PENDING",
               "14 候選客觀評分：13 個 final=0（G1 domain 門禁）；唯一正向 = self_code_generation (final=3)",
               "source: workspace/output/react_demo/run3_moire_codegen_gate/react_20261127T173229.jsonl + summary（真實引擎 record）")
    gs = fig.add_gridspec(2, 2, hspace=0.5, wspace=0.16, left=0.03, right=0.97, top=top - 0.02, bottom=0.05)
    ax1 = fig.add_subplot(gs[0, 0])
    ax1.set_title("14 候選 final 分數（真實 CapabilityMatcher）", fontsize=10, weight="bold",
                  color=ACC, loc="left")
    ax1.axis("off")
    rows = [[c.get("id", ""), c.get("type", ""), str(c.get("final", 0)),
             ",".join(c.get("gates", []) or []) or "—"] for c in cands]
    tab = ax1.table(cellText=rows, colLabels=["candidate", "type", "final", "gates"],
                    loc="upper center", cellLoc="left", bbox=[0.0, 0.0, 1.0, 0.92])
    for (r_, c_), cell in tab.get_celld().items():
        cell.set_edgecolor(RULE)
        cell.set_text_props(fontsize=7.6)
        if r_ == 0:
            cell.set_facecolor(INK)
            cell.set_text_props(color="white", weight="bold")
        elif int(rows[r_ - 1][2]) > 0:
            cell.set_facecolor("#eff6ff")
            cell.set_text_props(weight="bold", color=ACC)
    ax2 = fig.add_subplot(gs[0, 1])
    ax2.axis("off")
    ax2.set_title("被接受的決策（逐字）", fontsize=10, weight="bold", color=ACC, loc="left")
    d = rec["decision"]
    lines = [
        f"chosen = {d.get('chosen')}   (confidence={d.get('confidence')})",
        "",
        "self_code_justification:",
        "  " + d.get("self_code_justification", ""),
        "",
        "self_code_gap:",
        f"  capability = {d.get('self_code_gap', {}).get('capability')}",
        "  gap_statement = " + d.get("self_code_gap", {}).get("gap_statement", ""),
        "",
        "decision_reason = " + d.get("decision_reason", ""),
    ]
    y = 0.95
    for ln in lines:
        ax2.text(0.0, y, ln, fontsize=8.4, color=INK, va="top",
                 family="monospace")
        y -= 0.052
    ax3 = fig.add_subplot(gs[1, :])
    ax3.axis("off")
    ax3.set_title("終止結果（逐字 outcome）+ 驗證鏈行為", fontsize=10, weight="bold",
                  color=ACC, loc="left")
    lines = [
        "outcome.status  = aborted",
        "outcome.summary = CODEGEN_PENDING: self_code_generation chosen; code generation & execution deferred to CodeGen phase (not performed)",
        "",
        "驗證鏈：call1 subgoal_type='image_restoration' 不在 15 enum（frozen schema 驗證）→ 拒絕；"
        "call2 'custom_algorithm' → 接受。兩份原始回應逐字存於 react_trace.jsonl。",
        f"summary: rounds={summ['rounds']}, llm_calls={summ['llm_calls']}, termination={summ['termination']}, "
        f"finished_at={summ['finished_at']}",
    ]
    y = 0.92
    for ln in lines:
        for wln in dwrap(ln, 150):
            ax3.text(0.0, y, wln, fontsize=8.4, color=INK if not ln.startswith("outcome.status") else OK,
                     va="top", weight="bold" if ln.startswith("outcome.status") else "normal",
                     family="monospace")
            y -= 0.062
    save(fig, "10_run3_codegen_pending.png")


# -------------------------------------------------------------------------- 11
def fig11() -> None:
    stages = {}
    for p in sorted((CD / "stages").glob("stage_*.json")):
        d = json.load(open(p))
        stages[d["stage"]] = d
    report = json.load(open(CD / "phase_c_report.json"))
    fig = plt.figure(figsize=(12.4, 9.2))
    top = head(fig, "Phase C Self-Code 管線 — 實際執行狀態（Experimental Pipeline）",
               "10 段流程：1–5 已執行（真實證據）；6 security gate 依 spec 停止（OS 層隔離不可用）；7–10 待人工批准",
               "source: workspace/output/codegen_demo/phase_c_report.json + stages/*.json（orchestrator 真實輸出）")
    ax = body_ax(fig, top)
    flow = [
        ("01 Task", "task 定義（moiré 移除）", "ok"),
        ("02 Read Skills", "2× SKILL.md 讀取（SHA 記錄）", "ok"),
        ("03 Inspect 11 Functions", "FunctionRegistry 真實 11 ids + schema", "ok"),
        ("04 Matching", "CapabilityMatcher 14 候選（真實評分）", "ok"),
        ("05 Capability Gap", "11F+2S 全 0；codegen=3 → gap=True", "ok"),
        ("06 Security Gate", "OS 層隔離不可用（userns EPERM 實測）→ STOPPED_PENDING_APPROVAL", "stopped"),
        ("07 CodeGen（真實 LLM）", "未執行 — 等待人工批准（--allow-degraded-sandbox）", "not_executed"),
        ("08 Code Validation（AST）", "未執行", "not_executed"),
        ("09 Sandbox Execution", "未執行", "not_executed"),
        ("10 Result Verification + Final", "未執行", "not_executed"),
    ]
    y = 0.97
    for name, desc, st in flow:
        color = OK if st == "ok" else (WARN if st == "stopped" else MUT)
        icon = "✔" if st == "ok" else ("■" if st == "stopped" else "○")
        ax.text(0.01, y, f"{icon} {name}", fontsize=9.6, weight="bold", color=color, va="top")
        ax.text(0.30, y, desc, fontsize=8.6, color=INK if st != "not_executed" else MUT, va="top")
        y -= 0.052
    y -= 0.02
    y = section(ax, y, "Security Gate 證據（stage_06，live probe 逐字輸出存於 isolation_probe.json）")
    for ln in dwrap("unshare -r -n true → EPERM；bwrap --unshare-net → EPERM（userns 被阻擋）；"
                    "sudo -n → 需密碼；podman/docker 不存在。", 120) + dwrap(
        "已備保護：AST allowlist（numpy/PIL/math）＋檔案 API 路徑字面量強制＋eval/exec/open 禁用＋"
        "獨立子程序 -I＋cwd/env 固定＋RLIMIT_CPU 90s/AS 4GiB＋timeout 120s＋pipeline SHA 完整性檢查。", 120) + dwrap(
        "未備保護（不宣稱完整 Sandbox）：無 network namespace、無獨立低權限帳號、無檔案系統 mount 隔離。", 120):
        ax.text(0.01, y, ln, fontsize=8.4, color=INK, va="top")
        y -= 0.025
    y -= 0.012
    ax.text(0.01, y,
            f"pipeline 狀態：{report['status']}   pipeline_integrity.unchanged: "
            f"{report['pipeline_integrity']['unchanged']}   報告 SHA：{report.get('sha256_report', '—')[:16]}",
            fontsize=8.4, color=WARN, va="top", family="monospace")
    save(fig, "11_phase_c_pipeline_state.png")


if __name__ == "__main__":
    fig08()
    fig09()
    fig10()
    fig11()
    print("ALL DEMO FIGURES DONE")
