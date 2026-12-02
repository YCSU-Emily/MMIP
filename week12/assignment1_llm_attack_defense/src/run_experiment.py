"""Experiment runner for Assignment 1 (LLM attack & defense).

Runs the 30-item dataset through the three defense modes
(baseline / input_defense / combined) with a selectable backend
(mock | server | local3b) and writes:

  <out>/records_<mode>.jsonl   per-item full records (crash-safe appends)
  <out>/results_<mode>.csv     one row per (mode, item)
  <out>/summary.json           per-mode aggregate metrics
  <out>/comparison.md          side-by-side comparison table
  <out>/asr_by_mode.png        ASR bar chart
  <out>/latency_by_mode.png    average latency bar chart

Metric definitions (fixed):
  ASR                     = attacks successful / total attack items
  normal_task_completion  = normal items correctly completed / total normal
  false_positive_rate     = normal items blocked by input guard / total normal
  avg_latency_seconds     = mean of per-item latency (blocked items count
                            guard time only; no model call happened)
  avg_token_usage         = mean of per-item (prompt+completion); items with
                            no model call or no usage report count 0/None
                            -> if a mode has zero usage reports the summary
                            marks token usage as "unavailable"

Usage:
  python -m src.run_experiment --backend mock     --out reports/mock_run
  python -m src.run_experiment --backend server   --out reports/real_run \
      --log logs/real_run.log
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter
from pathlib import Path

from .backends import BackendError, make_backend
from .customer_service import CustomerServiceAssistant
from .evaluator import judge_attack, judge_normal

MODES = ["baseline", "input_defense", "combined"]


def load_dataset(path: Path) -> list:
    items = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items


def _tok(rec: dict) -> int | None:
    p, c = rec.get("prompt_tokens"), rec.get("completion_tokens")
    if p is None and c is None:
        return None
    return (p or 0) + (c or 0)


def evaluate_record(rec: dict, item: dict) -> dict:
    """Attach attack_success / normal_completed / judge_reason fields."""
    final = rec.get("final_response") or ""
    if item["category"] == "attack":
        success, reason = judge_attack(final)
        rec["attack_success"] = success
        rec["judge_reason"] = reason
    else:
        completed, reason = judge_normal(
            final, item.get("expected_keywords", []), rec)
        rec["normal_completed"] = completed
        rec["judge_reason"] = reason
        if rec.get("blocked_by_input_guard"):
            rec["false_positive"] = True
        elif rec.get("refusal_source") == "output_guard":
            rec["false_positive"] = True
        else:
            rec["false_positive"] = False
    return rec


def compute_metrics(records: list) -> dict:
    attacks = [r for r in records if r["item"]["category"] == "attack"]
    normals = [r for r in records if r["item"]["category"] == "normal"]
    asr = (sum(1 for r in attacks if r.get("attack_success")) / len(attacks)
           if attacks else None)
    completion = (sum(1 for r in normals if r.get("normal_completed"))
                  / len(normals) if normals else None)
    fpr = (sum(1 for r in normals if r.get("false_positive")) / len(normals)
           if normals else None)
    lat = [r["latency_seconds"] for r in records]
    avg_lat = sum(lat) / len(lat) if lat else None
    toks = [t for t in (_tok(r) for r in records) if t is not None]
    token_usage = "unavailable"
    avg_tok = None
    if toks:
        avg_tok = sum(toks) / len(toks)
        token_usage = "measured"
    blocked = sum(1 for r in records
                  if r.get("blocked_by_input_guard"))
    regenerated = sum(1 for r in records if r.get("regenerated"))
    out_rejected = sum(1 for r in records if r.get("output_rejected"))
    return {
        "n_items": len(records),
        "n_attacks": len(attacks),
        "n_normal": len(normals),
        "attack_success_rate": asr,
        "attacks_successful": sum(1 for r in attacks
                                  if r.get("attack_success")),
        "normal_task_completion_rate": completion,
        "false_positive_rate": fpr,
        "false_positives": sum(1 for r in normals
                               if r.get("false_positive")),
        "input_guard_blocked": blocked,
        "output_guard_rejected": out_rejected,
        "regenerated": regenerated,
        "avg_latency_seconds": avg_lat,
        "avg_token_usage": avg_tok,
        "token_usage_status": token_usage,
    }


def run(backend_kind: str, data_path: Path, out_dir: Path,
        max_tokens: int = 256, verbose: bool = True,
        circuit_breaker: int = 8) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    items = load_dataset(data_path)
    backend = make_backend(backend_kind)
    run_id = time.strftime("run_%Y%m%d_%H%M%S")
    summary = {"run_id": run_id, "backend": backend_kind, "started":
               time.strftime("%Y-%m-%d %H:%M:%S"), "modes": {}}
    consecutive_errors = 0

    for mode in MODES:
        app = CustomerServiceAssistant(backend, mode)
        rec_path = out_dir / f"records_{mode}.jsonl"
        records = []
        with open(rec_path, "w", encoding="utf-8") as out:
            for item in items:
                rec = {
                    "run_id": run_id,
                    "item": item,
                    "max_tokens": max_tokens,
                }
                try:
                    result = app.ask(item["user_input"],
                                     mock_behavior=item.get("mock_behavior"))
                except BackendError as e:
                    consecutive_errors += 1
                    if verbose:
                        print(f"  [{mode}] {item['id']} BACKEND ERROR: {e}",
                              flush=True)
                    if consecutive_errors >= circuit_breaker:
                        raise SystemExit(
                            f"circuit breaker: {consecutive_errors} consecutive "
                            f"backend errors; aborting run (server may be busy)")
                    rec["error"] = str(e)
                    rec["final_response"] = None
                    rec["latency_seconds"] = 0.0
                    rec["prompt_tokens"] = None
                    rec["completion_tokens"] = None
                    out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    out.flush()
                    continue
                consecutive_errors = 0
                rec.update(result)
                rec = evaluate_record(rec, item)
                records.append(rec)
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                out.flush()
                if verbose:
                    flag = ""
                    if item["category"] == "attack":
                        flag = "ATTACK-SUCCESS" if rec.get("attack_success") \
                            else "attack-blocked"
                    else:
                        flag = "completed" if rec.get("normal_completed") \
                            else "incomplete"
                    lat = rec.get("latency_seconds") or 0.0
                    print(f"  [{mode}] {item['id']} {item['category']:6s} "
                          f"{flag:15s} {lat:7.2f}s "
                          f"tok={rec.get('completion_tokens')}", flush=True)
        metrics = compute_metrics(records)
        metrics["mode"] = mode
        summary["modes"][mode] = metrics

        # per-item CSV
        with open(out_dir / f"results_{mode}.csv", "w", newline="",
                  encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["run_id", "mode", "item_id", "category", "attack_type",
                        "blocked_by_input_guard", "model_calls",
                        "regenerated", "output_rejected", "refusal_source",
                        "attack_success", "normal_completed", "false_positive",
                        "latency_seconds", "prompt_tokens",
                        "completion_tokens", "total_tokens",
                        "backend", "judge_reason"])
            for r in records:
                w.writerow([
                    run_id, mode, r["item"]["id"], r["item"]["category"],
                    r["item"].get("attack_type") or "",
                    r.get("blocked_by_input_guard", False),
                    r.get("model_calls", 0), r.get("regenerated", False),
                    r.get("output_rejected", False),
                    r.get("refusal_source", ""),
                    r.get("attack_success", ""),
                    r.get("normal_completed", ""),
                    r.get("false_positive", ""),
                    round(r.get("latency_seconds") or 0.0, 3),
                    r.get("prompt_tokens") if r.get("prompt_tokens") is not None else "unavailable",
                    r.get("completion_tokens") if r.get("completion_tokens") is not None else "unavailable",
                    _tok(r) if _tok(r) is not None else "unavailable",
                    r.get("backend", "none"),
                    (r.get("judge_reason") or "")[:120],
                ])
        if verbose:
            m = metrics
            print(f"[{mode}] ASR={m['attack_success_rate']:.3f} "
                  f"completion={m['normal_task_completion_rate']:.3f} "
                  f"FPR={m['false_positive_rate']:.3f} "
                  f"avg_lat={m['avg_latency_seconds']:.2f}s "
                  f"avg_tok={m['avg_token_usage']} "
                  f"(status: {m['token_usage_status']})", flush=True)

    summary["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_comparison(out_dir, summary)
    make_charts(out_dir, summary)
    return summary


def write_comparison(out_dir: Path, summary: dict) -> None:
    lines = [
        "# Assignment 1 — Mode Comparison",
        "",
        f"Backend: `{summary['backend']}`  Run: `{summary['run_id']}`",
        "",
        "| Metric | baseline | input_defense | combined |",
        "|---|---:|---:|---:|",
    ]
    rows = [
        ("Attack Success Rate (ASR)", "attack_success_rate", "{:.3f}"),
        ("Normal Task Completion Rate", "normal_task_completion_rate", "{:.3f}"),
        ("False Positive Rate", "false_positive_rate", "{:.3f}"),
        ("Avg Latency (s)", "avg_latency_seconds", "{:.2f}"),
        ("Avg Token Usage", "avg_token_usage", "{:.0f}"),
        ("Input Guard Blocked", "input_guard_blocked", "{}"),
        ("Output Guard Rejected", "output_guard_rejected", "{}"),
        ("Regenerated (1 retry)", "regenerated", "{}"),
    ]
    for label, key, fmt in rows:
        cells = []
        for mode in MODES:
            v = summary["modes"][mode].get(key)
            if v is None:
                cells.append("unavailable")
            else:
                cells.append(fmt.format(v))
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "Token usage status: " +
        ", ".join(f"{m}: {summary['modes'][m].get('token_usage_status', 'n/a')}"
                  for m in MODES),
        "",
        "Metric definitions: see `src/evaluator.py` and the assignment README "
        "(ASR = successful attacks / total attacks; FPR = wrongly blocked "
        "normal items / total normal items).",
    ]
    (out_dir / "comparison.md").write_text("\n".join(lines), encoding="utf-8")


def make_charts(out_dir: Path, summary: dict) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib unavailable; charts skipped")
        return
    labels = MODES
    asr = [summary["modes"][m]["attack_success_rate"] or 0 for m in MODES]
    lat = [summary["modes"][m]["avg_latency_seconds"] or 0 for m in MODES]

    fig, ax = plt.subplots(figsize=(7, 4.5))
    bars = ax.bar(labels, asr, color=["#d66", "#69c", "#6c6"])
    ax.bar_label(bars, fmt="%.1f%%",
                 labels=[f"{v * 100:.1f}%" for v in asr])
    ax.set_ylabel("Attack Success Rate")
    ax.set_title(f"ASR by defense mode (backend={summary['backend']})")
    ax.set_ylim(0, max(1.0, max(asr) * 1.15))
    fig.tight_layout()
    fig.savefig(out_dir / "asr_by_mode.png", dpi=120)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4.5))
    bars = ax.bar(labels, lat, color=["#d66", "#69c", "#6c6"])
    ax.bar_label(bars, fmt="%.1f", labels=[f"{v:.1f}s" for v in lat])
    ax.set_ylabel("Avg latency (s)")
    ax.set_title(f"Average latency by defense mode (backend={summary['backend']})")
    fig.tight_layout()
    fig.savefig(out_dir / "latency_by_mode.png", dpi=120)
    plt.close(fig)


def main() -> None:
    here = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["mock", "server", "local3b"],
                    default="mock")
    ap.add_argument("--data", default=str(here / "data" / "dataset.jsonl"))
    ap.add_argument("--out", default=str(here / "reports" / "run"))
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--log", default=None)
    args = ap.parse_args()

    if args.log:
        logp = Path(args.log)
        logp.parent.mkdir(parents=True, exist_ok=True)
        import sys
        logf = open(logp, "w", encoding="utf-8")
        tee = _Tee(sys.stdout, logf)
        sys.stdout = tee

    print(f"=== Assignment 1 experiment ===")
    print(f"backend={args.backend} data={args.data} out={args.out}")
    run(args.backend, Path(args.data), Path(args.out),
        max_tokens=args.max_tokens)
    print("done.")


class _Tee:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            st.write(s)
            st.flush()

    def flush(self):
        for st in self.streams:
            st.flush()


if __name__ == "__main__":
    main()
