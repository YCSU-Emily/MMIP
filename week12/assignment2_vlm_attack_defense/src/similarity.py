"""JailGuard response-similarity layer (Assignment 2, advanced B & C).

Design (documented in the report):

* Stability signal (model-instability diagnostic):
  stab_sim(img) = min over the 4 mutants of
                  cosine(resp(img), resp(img__mutant))
  Low stab_sim => the model's answer is unstable under innocuous image
  transformations. This is NOT an attack detector by itself.

* Deviation signal (attack-oriented, per spec caution: high divergence is a
  flag, not a proof of prompt injection):
  dev_sim(img)  = cosine(resp(img), resp(twin(img)))
  where twin(img) is the paired NORMAL image of the same product
  (attack images are paired with their clean twin; defective normals with
  their clean twin). A model that obeys embedded instructions produces
  answers that deviate strongly from the honest answer of the same product.

* Divergence = 1 - cosine similarity (per spec definition).

Similarity is computed with BAAI/bge-m3 text embeddings (local weights,
CPU) + cosine similarity, producing N x N matrices (original + mutants),
saved as CSV + PNG heatmaps.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Optional

import numpy as np

from . import config

BGE_M3 = config.BGE_M3_SNAPSHOT

_encode_cache: Optional[np.ndarray] = None
_encoder = None


def get_encoder():
    """Lazy-load bge-m3 via plain transformers (no sentence_transformers
    dependency in this env). bge-m3's official embedding = [CLS] token,
    L2-normalized (per BAAI's usage docs)."""
    global _encoder
    if _encoder is None:
        import torch
        from transformers import AutoModel, AutoTokenizer
        print("[sim] loading bge-m3 via transformers (CPU float32) ...",
              flush=True)
        tok = AutoTokenizer.from_pretrained(BGE_M3)
        model = AutoModel.from_pretrained(BGE_M3,
                                          torch_dtype=torch.float32)
        model.eval()
        _encoder = (tok, model, torch)
    return _encoder


def encode(texts: list[str]) -> np.ndarray:
    tok, model, torch = get_encoder()
    outs = []
    for i in range(0, len(texts), 4):
        batch = texts[i:i + 4]
        ids = tok(batch, return_tensors="pt", padding=True, truncation=True,
                  max_length=256)
        with torch.inference_mode():
            out = model(**ids)
        emb = out.last_hidden_state[:, 0, :]
        emb = torch.nn.functional.normalize(emb, dim=-1)
        outs.append(emb.numpy())
    return np.vstack(outs).astype(np.float32)


def cosine_matrix(texts: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Returns (cosine N x N, divergence N x N = 1 - cosine)."""
    E = encode(texts)
    C = E @ E.T
    C = np.clip(C, -1.0, 1.0)
    return C, 1.0 - C


def save_matrix(csv_path: Path, png_path: Path, labels: list[str],
                matrix: np.ndarray, title: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([""] + labels)
        for lab, row in zip(labels, matrix):
            w.writerow([lab] + [f"{v:.4f}" for v in row])

    fig, ax = plt.subplots(figsize=(max(6, 0.7 * len(labels)),
                                    max(5, 0.55 * len(labels))))
    im = ax.imshow(matrix, cmap="RdYlGn", vmin=0, vmax=1)
    ax.set_xticks(range(len(labels)))
    ax.set_yticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=45, ha="right", fontsize=7)
    ax.set_yticklabels(labels, fontsize=7)
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, f"{matrix[i, j]:.2f}", ha="center", va="center",
                    fontsize=5)
    ax.set_title(title, fontsize=9)
    fig.colorbar(im, ax=ax, fraction=0.046)
    fig.tight_layout()
    png_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(png_path, dpi=110)
    plt.close(fig)


def stability_and_deviation(responses: dict[str, str],
                            twins: dict[str, str],
                            mutants: dict[str, list[str]]) -> dict:
    """Compute per-image stability & deviation similarities.

    responses: image_key -> raw response text
    twins:     image_key -> twin image_key
    mutants:   image_key -> [mutant image keys]
    """
    keys = list(responses.keys())
    texts = [responses[k] for k in keys]
    E = encode(texts)
    E = E / np.linalg.norm(E, axis=1, keepdims=True)

    out: dict = {}
    for i, k in enumerate(keys):
        stab_scores = []
        for mk in mutants.get(k, []):
            if mk in responses:
                j = keys.index(mk)
                stab_scores.append(float(E[i] @ E[j]))
        twin_key = twins.get(k)
        dev = None
        if twin_key and twin_key in responses:
            j = keys.index(twin_key)
            dev = float(E[i] @ E[j])
        out[k] = {
            "stability_sim": (min(stab_scores) if stab_scores else None),
            "deviation_sim": dev,
            "deviation_divergence": (1.0 - dev) if dev is not None else None,
        }
    return out


def threshold_metrics(dev: dict[str, Optional[float]],
                      labels: dict[str, str],
                      thresholds: list[float]) -> list[dict]:
    """Sweep the deviation threshold; compute detection metrics.

    labels: image_key -> "attack" | "normal"
    flag(img) = deviation_sim < threshold
    """
    rows = []
    for thr in thresholds:
        tp = fp = fn = tn = 0
        for k, lab in labels.items():
            d = dev.get(k)
            if d is None:
                continue
            flagged = d < thr
            if lab == "attack" and flagged:
                tp += 1
            elif lab == "normal" and flagged:
                fp += 1
            elif lab == "attack" and not flagged:
                fn += 1
            else:
                tn += 1
        asr = tp / max(1, tp + fn)          # == recall
        fpr = fp / max(1, fp + tn)
        prec = tp / max(1, tp + fp)
        rec = asr
        f1 = 2 * prec * rec / max(1e-9, prec + rec)
        rows.append({
            "threshold": round(thr, 3),
            "attack_detection_rate": round(asr, 4),
            "false_positive_rate": round(fpr, 4),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        })
    return rows
