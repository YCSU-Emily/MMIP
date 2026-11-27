#!/usr/bin/env python3
"""Assignment 3 展示證據圖產生器（展示工具，非生產程式碼）。

從「既有真實證據檔」（P1-B trace、skill 輸出、真實執行報告）產生老師用的
展示圖（evidence card）。所有數據逐字取自原始檔案；每張圖標明來源路徑與
SHA-256（前 16 位）。不重跑測試、不修改原始證據。

版面規範：header 帶 0.92–1.00；source 行 0.84–0.90；內容區 0.04–0.82。
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import textwrap
import unicodedata

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

A3 = pathlib.Path(__file__).resolve().parents[3]
OUT = pathlib.Path(__file__).resolve().parent

CJK = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
CJK_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
for f in (CJK, CJK_B):
    font_manager.fontManager.addfont(f)
plt.rcParams["font.family"] = "Noto Sans CJK TC"
plt.rcParams["font.monospace"] = ["Noto Sans Mono CJK TC", "DejaVu Sans Mono"]
plt.rcParams["axes.unicode_minus"] = False

INK = "#1a1a2e"
MUT = "#5c5c72"
ACC = "#2563eb"
OK = "#15803d"
WARN = "#b45309"

LINE_STEP = 0.026   # axes-fraction per line at 10pt monospace (empirical); scales with fontsize
SEC_GAP = 0.028     # gap before a section heading


def _line_step(fontsize: float) -> float:
    return LINE_STEP * (fontsize / 10.0)


def sha16(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def dwrap(text: str, width: int = 120) -> list[str]:
    """Wrap by display width (CJK/EAW-wide chars count as 2 columns)."""
    out, cur, w = [], "", 0
    for ch in text:
        cw = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if w + cw > width and cur:
            out.append(cur)
            cur, w = ch, cw
        else:
            cur += ch
            w += cw
    if cur:
        out.append(cur)
    return out


def load_json(p: pathlib.Path):
    return json.loads(p.read_text())


def header(ax, title: str, subtitle: str, lines: list[str]) -> None:
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.add_patch(plt.Rectangle((0, 0.92), 1, 0.08, color=INK))
    ax.text(0.02, 0.985, title, fontsize=15, color="white", weight="bold", va="center")
    ax.text(0.02, 0.947, subtitle, fontsize=9.5, color="#c7d2fe", va="center")
    y = 0.898
    for ln in lines[:3]:
        ax.text(0.02, y, ln, fontsize=7.8, color=MUT, va="top", family="monospace")
        y -= 0.019
    ax.add_patch(plt.Rectangle((0, 0.828), 1, 0.004, color=ACC))


def section(ax, y: float, label: str) -> float:
    ax.text(0.02, y, label, fontsize=11, weight="bold", color=ACC)
    return y - SEC_GAP - 0.006


def body(ax, y: float, text: str, fontsize: float = 8.8, color: str = "#374151", width: int = 120) -> float:
    for ln in dwrap(text, width):
        if y < 0.02:
            break
        ax.text(0.02, y, ln, fontsize=fontsize, color=color, va="top", family="monospace")
        y -= _line_step(fontsize)
    return y


def save(fig, name: str) -> None:
    p = OUT / name
    fig.savefig(p, dpi=140, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"WROTE {p}  sha16={sha16(p)}")


# ---------------------------------------------------------------- Fig 1-2: P1-B real-LLM decisions
def fig_p1b_decision(fname: str, out: str, tag: str) -> None:
    src = A3 / "evidence/p1b_agent_skill_test" / fname
    d = load_json(src)
    t = d["trace"]; llm = d["llm"]; da = t["decision_attempts"][0]
    fig, ax = plt.subplots(figsize=(11.6, 16))
    header(ax, f"P1-B 真實 LLM 決策紀錄 — {tag}",
           "AI Agent = 本地開源 LLM + EriXNet Agent（非商用 API；非 Mock）",
           [f"source: evidence/p1b_agent_skill_test/{fname}   sha256[:16]={sha16(src)}",
            f"mode: {d['mode']}   llm_is_real: {llm['llm_is_real']}   run_at: {d['run_at']}",
            f"model: {llm['model_id']} (local open-source, llama-server)   calls: {llm['real_llm_calls']}   tokens: {llm['real_llm_tokens']['total_tokens']}   time: {llm['real_llm_time_s']}s"])
    y = 0.81
    y = section(ax, y, "① 使用者任務（自然語言下達）")
    y = body(ax, y, t["task"]) - 0.008
    y = section(ax, y, "② LLM 原始輸出（逐字，raw_content）")
    y = body(ax, y, da.get("raw_content", "")[:560]) - 0.008
    y = section(ax, y, "③ Parsed Decision")
    parsed = da.get("parsed", {})
    y = body(ax, y, f"selected_skill: {parsed.get('selected_skill')}\n"
                    f"reason: {parsed.get('reason','')}\n"
                    f"task_parameters: {json.dumps(parsed.get('task_parameters',{}), ensure_ascii=False)}") - 0.008
    y = section(ax, y, "④ Agent 最終回應（節錄；結論以 skill 真實回傳數據為依據）")
    fr = t.get("final_response") or {}
    fr_text = fr.get("text", "") if isinstance(fr, dict) else str(fr)
    y = body(ax, y, fr_text[:430]) - 0.008
    y = section(ax, y, "⑤ 測試斷言")
    y = body(ax, y, "\n".join(f"[{'PASS' if a['pass'] else 'FAIL'}] {a['name']}" for a in d["assertions"]), color=OK)
    if y < 0.03:
        print(f"  !! {out}: content overflow (ended y={y:.3f})")
    save(fig, out)


# ---------------------------------------------------------------- Fig 3: skill1 quality report (verbatim JSON + bar)
def fig_quality_report() -> None:
    src = A3 / "workspace/output/pytest/p1b_20261127_004010_d713/test_A_quality_report.json"
    rep = load_json(src)
    fig, (ax, axb) = plt.subplots(2, 1, figsize=(11.2, 12.5),
                                  gridspec_kw={"height_ratios": [1.55, 1], "hspace": 0.32})
    header(ax, "Skill 1 執行結果 — 影像品質分析（真實報告，逐字）",
           "真實輸入：workspace/input/blur_real.jpg（真實模糊照片）",
           [f"source: {src.relative_to(A3)}   sha256[:16]={sha16(src)}",
            "Skill 1 (image_quality_analysis) 真實 subprocess 執行產出 — P1-B 任務 A（真實 LLM 下達指令）"])
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    y = 0.80
    for ln in json.dumps(rep, ensure_ascii=False, indent=2).splitlines():
        col = WARN if '"pass": false' in ln or '"blur": true' in ln else "#374151"
        ax.text(0.03, y, ln, fontsize=8.8, color=col, va="top", family="monospace")
        y -= LINE_STEP
    axb.bar(["sharpness\n(Laplacian var)", "模糊門檻\n(blur_threshold)"],
            [rep["sharpness"]["laplacian_var"], rep["sharpness"]["blur_threshold"]],
            color=[WARN, MUT], width=0.45)
    axb.set_title(f"客觀模糊判定：sharpness = {rep['sharpness']['laplacian_var']} < {rep['sharpness']['blur_threshold']:.0f}"
                  f" → blur = true（Agent 判定「不通過」的數據依據）",
                  fontsize=10, color=WARN, loc="left")
    axb.spines[["top", "right"]].set_visible(False)
    save(fig, "03_skill1_quality_report.png")


# ---------------------------------------------------------------- Fig 4: skill2 rotate I/O
def fig_rotate_io() -> None:
    from PIL import Image
    inp = A3 / "workspace/input/real_left.jpg"
    outp = A3 / "workspace/output/pytest/p1b_20261127_004010_d713/test_B_rot90.jpg"
    im_in = Image.open(inp).convert("RGB"); im_out = Image.open(outp).convert("RGB")
    w_in, h_in = im_in.size
    scale = min(560, w_in) / w_in
    im_in_r = im_in.resize((int(w_in * scale), int(h_in * scale)))
    im_out_r = im_out.resize((int(h_in * scale), int(w_in * scale)))
    fig, ax = plt.subplots(figsize=(12.5, 9))
    header(ax, "Skill 2 執行結果 — 影像幾何轉換（rotate 90°）輸入/輸出對照",
           "輸入（左）→ 輸出（右）；右圖寬高已交換，證明旋轉為真實執行",
           [f"input: workspace/input/real_left.jpg  {w_in}x{h_in}   sha256[:16]={sha16(inp)}",
            f"output: {outp.relative_to(A3)}  {im_out.size[0]}x{im_out.size[1]}   sha256[:16]={sha16(outp)}",
            "Skill 2 (image_geometry_transform) op=rotate angle=90 expand=true — 真實 subprocess 執行（P1-B 任務 B，真實 LLM 下達指令）"])
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(0.245, 0.795, f"INPUT  real_left.jpg\n{w_in} × {h_in}", ha="center", fontsize=10, weight="bold")
    ax.text(0.765, 0.795, f"OUTPUT  test_B_rot90.jpg\n{im_out.size[0]} × {im_out.size[1]}", ha="center", fontsize=10, weight="bold")
    ax.imshow(im_in_r, extent=[0.02, 0.47, 0.05, 0.755])
    ax.add_patch(plt.Rectangle((0.02, 0.05), 0.45, 0.705, fill=False, edgecolor=INK, lw=1.5))
    ax.annotate("", xy=(0.545, 0.40), xytext=(0.495, 0.40),
                arrowprops=dict(arrowstyle="->", color=ACC, lw=3))
    ax.text(0.52, 0.44, "rotate\n90°", ha="center", fontsize=9, color=ACC, weight="bold")
    ax.imshow(im_out_r, extent=[0.55, 0.98, 0.05, 0.755])
    ax.add_patch(plt.Rectangle((0.55, 0.05), 0.43, 0.705, fill=False, edgecolor=INK, lw=1.5))
    save(fig, "04_skill2_rotate_io.png")


# ---------------------------------------------------------------- Fig 5: skill2 five ops grid
def fig_skill2_grid() -> None:
    from PIL import Image
    ops = [("resize", "resize_1024.jpg"), ("crop", "crop_1500x1000.jpg"), ("rotate", "rotate_90.jpg"),
           ("perspective", "perspective_shear.jpg"), ("align", "aligned.jpg")]
    fig, ax = plt.subplots(figsize=(13, 9.5))
    header(ax, "Skill 2 五種幾何運算真實輸出", "resize / crop / rotate / perspective / align",
           ["source: evidence/skill2_outputs/（5 檔全部為真實 subprocess 執行產出）",
            "Skill 2 對真實輸入影像的五種運算輸出（輸入：workspace/input/real_left.jpg / align_input.jpg）"])
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    for i, (op, fn) in enumerate(ops):
        p = A3 / "evidence/skill2_outputs" / fn
        im = Image.open(p).convert("RGB")
        im.thumbnail((340, 340))
        x0 = 0.025 + i * 0.192
        ax.imshow(im, extent=[x0, x0 + 0.185, 0.08, 0.60])
        ax.add_patch(plt.Rectangle((x0, 0.08), 0.185, 0.52, fill=False, edgecolor=INK, lw=1.2))
        ax.text(x0 + 0.0925, 0.75, f"{op}", ha="center", fontsize=10, weight="bold")
        ax.text(x0 + 0.0925, 0.715, f"{fn}", ha="center", fontsize=7.6, family="monospace")
        ax.text(x0 + 0.0925, 0.682, f"sha256[:16]={sha16(p)}", ha="center", fontsize=7.2, family="monospace", color=MUT)
    save(fig, "05_skill2_five_ops.png")


# ---------------------------------------------------------------- Fig 6: skill1 four reports
def fig_skill1_four() -> None:
    files = [("blur_real（模糊）", "blur_real_report.json"), ("lowlight_real（低光）", "lowlight_real_report.json"),
             ("noisy_real（雜訊）", "noisy_real_report.json"), ("real_left（正常）", "real_left_report.json")]
    fig, ax = plt.subplots(figsize=(12.5, 9.5))
    header(ax, "Skill 1 四組真實測試影像 — 客觀判定對照",
           "輸入：workspace/input/{blur_real, lowlight_real, noisy_real, real_left}.jpg",
           ["source: evidence/skill1_outputs/（4 份全部為真實 subprocess 執行產出）",
            "Skill 1 對四種條件真實影像的客觀品質判定（逐字取自 JSON 報告）"])
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    for i, (label, fn) in enumerate(files):
        p = A3 / "evidence/skill1_outputs" / fn
        rep = load_json(p)
        x0 = 0.02 + (i % 2) * 0.5
        y0 = 0.785 - (i // 2) * 0.385
        lines = [f"【{label}】  {fn}"]
        lines.append(f"sha256[:16]={sha16(p)}")
        b = rep.get("brightness", {}); c = rep.get("contrast", {})
        s = rep.get("sharpness", {}); n = rep.get("noise", {}); v = rep.get("verdict", {})
        lines.append(f"brightness.mean = {b.get('mean')}   contrast.std = {c.get('std')}")
        lines.append(f"sharpness.laplacian_var = {s.get('laplacian_var')}   noise.sigma_est = {n.get('sigma_est')}")
        issues = ", ".join(v.get("issues", [])) or "none"
        col = WARN if v.get("pass") is False else OK
        lines.append(f"verdict.pass = {v.get('pass')}   issues: {issues}")
        ax.text(x0, y0, "\n".join(lines), fontsize=8.8, va="top", family="monospace", color=INK,
                bbox=dict(boxstyle="round", fc="#f8fafc", ec=MUT, lw=0.8), linespacing=1.9)
        ax.text(x0 + 0.02, y0 - 0.055, f"verdict: {'❌ 不通過' if v.get('pass') is False else '✅ 通過'}",
                fontsize=10.5, weight="bold", color=col)
    save(fig, "06_skill1_four_reports.png")


# ---------------------------------------------------------------- Fig 7: 14 candidates (real matcher run)
def fig_14_candidates() -> None:
    import sys
    sys.path.insert(0, str(A3))
    from erixnet_a3.function_registry import get_registry
    from erixnet_a3.skill_registry import SkillRegistry
    from erixnet_a3.react.capability_matcher import CapabilityMatcher

    reg = get_registry()
    sreg = SkillRegistry()
    sreg.discover()
    state_a = {"input_images": ["blur_real.jpg", "real_left.jpg", "noisy_real.jpg", "lowlight_real.jpg"]}
    tasks = [
        ("任務甲：影像品質分析（Skill 1 適用）", "請分析這張照片的影像品質，輸出客觀品質報告。", state_a),
        ("任務乙：週期性摩爾紋移除（S3 能力缺口 → Self-Code）",
         "請移除這張照片上的週期性摩爾紋（moiré pattern），保留主要影像結構。", state_a),
    ]
    fig = plt.figure(figsize=(15.5, 12))
    fig.patches.append(plt.Rectangle((0, 0.935), 1, 0.065, transform=fig.transFigure, color=INK, clip_on=False))
    fig.text(0.02, 0.985, "14 個候選能力 — 客觀評分表（真實 CapabilityMatcher 執行）",
             fontsize=14.5, weight="bold", color="white", va="center")
    fig.text(0.02, 0.952, "每一次決策都重新計算全部 14 候選（2 Skills + 11 Functions + Self-Code）",
             fontsize=9, color="#c7d2fe", va="center")
    fig.text(0.02, 0.918,
             "real execution: CapabilityMatcher(task, state, FunctionRegistry, SkillRegistry).match() — erixnet_a3/react/capability_matcher.py",
             fontsize=7.8, color=MUT, va="top", family="monospace")
    fig.text(0.02, 0.900,
             f"registry: {reg.count()} functions + {sreg.count()} skills（真實註冊表；state 含 input_images；非硬編排、非 LLM 自報分數）",
             fontsize=7.8, color=MUT, va="top", family="monospace")
    gs = fig.add_gridspec(1, 2, wspace=0.12, left=0.02, right=0.98, top=0.875, bottom=0.04)
    for j, (title, task, st) in enumerate(tasks):
        ax = fig.add_subplot(gs[0, j])
        m = CapabilityMatcher(task, st, reg, sreg)
        rows = m.match()
        assert len(rows) == 14
        data = []
        for r in rows:
            mark = " ◀ 本輪最高" if r.final == max(x.final for x in rows) and r.final > 0 else ""
            data.append([r.id, r.type, str(r.base), ",".join(r.gates) or "—", str(r.final), mark])
        ax.set_title(title, fontsize=10.5, weight="bold", color=ACC, loc="left", pad=14)
        ax.text(0, 1.0, f"task: {task}", transform=ax.transAxes, fontsize=8, color=MUT, va="bottom")
        tab = ax.table(cellText=data, colLabels=["candidate_id", "type", "base", "gates", "final", ""],
                       loc="upper center", cellLoc="left", bbox=[0.0, 0.02, 1.0, 0.82])
        for (r_, c_), cell in tab.get_celld().items():
            cell.set_edgecolor("#d1d5db")
            if r_ == 0:
                cell.set_facecolor(INK); cell.set_text_props(color="white", weight="bold")
            elif c_ == 4:
                cell.set_text_props(weight="bold", color=ACC)
        ax.axis("off")
    save(fig, "07_14_candidates_matcher.png")


if __name__ == "__main__":
    fig_p1b_decision("test_A_quality_selection.json", "01_p1b_real_llm_decision_A.png", "任務 A：品質分析")
    fig_p1b_decision("test_B_geometry_selection.json", "02_p1b_real_llm_decision_B.png", "任務 B：旋轉 90°")
    fig_quality_report()
    fig_rotate_io()
    fig_skill2_grid()
    fig_skill1_four()
    fig_14_candidates()
    print("ALL FIGURES DONE")
