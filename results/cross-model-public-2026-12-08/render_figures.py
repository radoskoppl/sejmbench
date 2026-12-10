#!/usr/bin/env python3
"""Render cross-model eval figures (public set, 2026-12-08 run).

All printed numbers are recomputed from the committed scorecards
(results/qwencloud-probe-2026-12-08/SCORECARD-*.json) and paired-compare
JSONs (this directory) -- nothing is hard-coded from chat notes.
"""
import json
import os
import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as path_effects

HERE = Path(__file__).resolve().parent
SCORECARDS = HERE.parent / "qwencloud-probe-2026-12-08"

FG = "#1a1a2e"
MUT = "#6c6c80"
ACC = "#2563a8"
ACC2 = "#b4552d"
GREY = "#9a9aa8"

# display name -> scorecard tag (None baseline handled separately)
MODELS = [
    ("qwen4-max (QwenCloud)", "qwenprobe-qwen4-max", ACC),
    ("qwen4-35b-a3b (QwenCloud, arm 2)", "qwen4-35b", ACC),
    ("jev-1.14.0 (typed API, arm 1)", "jev", ACC2),
    ("qwen3.8-flash (QwenCloud)", "qwenprobe-qwen38-flash", ACC),
    ("qwen3.6-35b-a3b (QwenCloud)", "qwenprobe-qwen36-35b-a3b", ACC),
    ("bielik-minitron-7B (local CPU, arm 3)", "bielik-minitron", ACC2),
]
BASELINES = {"majority-class": None, "random": None}


def load(tag):
    return json.loads((SCORECARDS / f"SCORECARD-{tag}-public.json").read_text())


def halo(t):
    t.set_path_effects([path_effects.withStroke(linewidth=2.6, foreground="white")])


def fig_accuracy():
    rows = []
    for label, tag, color in MODELS:
        s = load(tag)
        l01 = s["layers"]["0.1"]
        rows.append((label, l01["accuracy"], l01["ci95"], l01["n_scored"], color, False))
    for name in ("majority-class", "random"):
        s = json.loads(
            (HERE.parent / f"baseline-{name}-public.scorecard.json").read_text()
        ) if (HERE.parent / f"baseline-{name}-public.scorecard.json").exists() else None
        if s is None:
            s = json.loads(
                (HERE.parent.parent / "results" / f"baseline-{name}-public.scorecard.json").read_text()
            )
        l01 = s["layers"]["0.1"] if "layers" in s else s
        # baseline scorecards share the schema? verify keys defensively
        acc = l01["accuracy"] if "accuracy" in l01 else s["accuracy"]
        ci = l01["ci95"] if "ci95" in l01 else s["accuracy_ci95"]
        rows.append((f"{name} (committed baseline)", acc, ci, l01.get("n_scored", s.get("n")), GREY, True))

    rows.sort(key=lambda r: r[1])
    fig, ax = plt.subplots(figsize=(9.2, 5.4))
    fig.subplots_adjust(left=0.30, right=0.97, top=0.90, bottom=0.10)
    ys = range(len(rows))
    for y, (label, acc, ci, n, color, is_base) in zip(ys, rows):
        ax.hlines(y, ci[0], ci[1], color=color, lw=2.4, alpha=0.85, zorder=2)
        ax.plot(acc, y, "o", ms=9, color=color, zorder=3,
                markeredgecolor="white", markeredgewidth=1.2)
        lo, hi = ci
        ax.text(hi + 0.012, y, f"{acc:.3f}", va="center", ha="left",
                fontsize=10, fontweight="bold", color=FG)
    ax.set_yticks(list(ys))
    ax.set_yticklabels([r[0] for r in rows], fontsize=10)
    # majority reference line
    maj = next(r[1] for r in rows if "majority" in r[0])
    ax.axvline(maj, color=MUT, lw=1.0, ls="--", zorder=1)
    ax.set_xlim(0.40, 1.02)
    ax.set_xlabel("Layer 0.1 winner accuracy, public set (n = 51 scored) with bootstrap 95% CI",
                  fontsize=10)
    ax.set_title("SejmBench public set — who calls the winner", fontsize=13, fontweight="bold",
                 color=FG, pad=12)
    ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(HERE / "fig-accuracy-ci.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


def fig_paired():
    pairs = []
    for p in sorted(HERE.glob("COMPARE-*.json")):
        d = json.loads(p.read_text())
        a = re.sub(r"(SCORECARD-|qwenprobe-|-public\.json|-public\.scorecard|\.json|baseline-)", "", d["a"])
        b = re.sub(r"(SCORECARD-|qwenprobe-|-public\.json|-public\.scorecard|\.json|baseline-)", "", d["b"])
        a = a.replace("majority-class", "majority")
        b = b.replace("majority-class", "majority")
        l = d["layer0_1"]
        pairs.append((p.name, f"{a} \u2212 {b}", l["mean_diff"] * 100,
                      [c * 100 for c in l["ci95"]], l["ranked"]))
    pairs.sort(key=lambda r: r[2])
    fig, ax = plt.subplots(figsize=(9.2, 4.6))
    fig.subplots_adjust(left=0.24, right=0.97, top=0.88, bottom=0.14)
    for y, (_, label, diff, ci, ranked) in enumerate(pairs):
        color = ACC if ranked else GREY
        ax.hlines(y, ci[0], ci[1], color=color, lw=2.6, alpha=0.9, zorder=2)
        ax.plot(diff, y, "o", ms=9, mfc=color if ranked else "white",
                mec=color, mew=1.6, zorder=3)
        ax.text(ci[1] + 1.2, y, f"{diff:+.1f} pp", va="center", ha="left", fontsize=9.5,
                fontweight="bold" if ranked else "normal", color=FG if ranked else MUT)
    ax.axvline(0, color=MUT, lw=1.0, ls="--", zorder=1)
    ax.set_yticks(range(len(pairs)))
    ax.set_yticklabels([r[1] for r in pairs], fontsize=9.5)
    ax.set_xlabel("Paired accuracy difference, percentage points (bootstrap 95% CI; "
                  "filled = ranked, open = inside CI, not ranked per CODEBOOK §8.2)", fontsize=9)
    ax.set_title("Head-to-head on identical fixtures (A − B)", fontsize=13, fontweight="bold",
                 color=FG, pad=12)
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_xlim(-20, 52)
    fig.savefig(HERE / "fig-paired-diffs.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


def fig_layer02():
    rows = []
    for label, tag, color in MODELS:
        s = load(tag)
        l02 = s["layers"]["0.2"]
        if l02.get("mae_yes_share") is None:
            continue
        rows.append((label, l02["mae_yes_share"], l02["mae_polarization"],
                     l02["ci95_yes_share"], l02["ci95_polarization"], color))
    maj = json.loads((HERE.parent / "baseline-majority-class-public.scorecard.json").read_text())
    ml = maj["layers"]["0.2"] if "layers" in maj else maj
    maj_yes = ml["mae_yes_share"] if "mae_yes_share" in ml else maj["mae_yes_share"]
    maj_pol = ml["mae_polarization"] if "mae_polarization" in ml else maj["mae_polarization"]

    rows.sort(key=lambda r: r[1])
    fig, ax = plt.subplots(figsize=(9.2, 4.8))
    fig.subplots_adjust(left=0.30, right=0.97, top=0.88, bottom=0.16)
    import numpy as np

    ys = np.arange(len(rows))
    h = 0.32
    for y, (label, mae_y, mae_p, ci_y, ci_p, color) in zip(ys, rows):
        ax.hlines(y + h / 2 + 0.02, ci_y[0], ci_y[1], color=ACC, lw=2.2, alpha=0.85)
        ax.plot(mae_y, y + h / 2 + 0.02, "o", ms=7, color=ACC, markeredgecolor="white", mew=0.8)
        ax.hlines(y - h / 2 - 0.02, ci_p[0], ci_p[1], color=ACC2, lw=2.2, alpha=0.85)
        ax.plot(mae_p, y - h / 2 - 0.02, "o", ms=7, color=ACC2, markeredgecolor="white", mew=0.8)
        ax.text(max(ci_y[1], mae_y) + 0.012, y + h / 2 + 0.02, f"{mae_y:.3f}",
                va="center", ha="left", fontsize=9, color=ACC, fontweight="bold")
        ax.text(max(ci_p[1], mae_p) + 0.012, y - h / 2 - 0.02, f"{mae_p:.3f}",
                va="center", ha="left", fontsize=9, color=ACC2)
    ax.axvline(maj_yes, color=ACC, lw=1.0, ls=":", zorder=1)
    ax.axvline(maj_pol, color=ACC2, lw=1.0, ls=":", zorder=1)
    ax.set_yticks(list(ys))
    ax.set_yticklabels([r[0] for r in rows], fontsize=9.5)
    ax.invert_yaxis()
    ax.set_xlabel("Layer 0.2 mean absolute error — lower is better. Blue: yes-share MAE, "
                  "orange: club polarization MAE; dotted lines = majority-class baseline",
                  fontsize=9)
    ax.set_title("Layer 0.2 — shares and polarization (calibration layer)", fontsize=13,
                 fontweight="bold", color=FG, pad=12)
    ax.spines[["top", "right", "left"]].set_visible(False)
    fig.savefig(HERE / "fig-layer02-mae.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    fig_accuracy()
    fig_paired()
    fig_layer02()
    print("rendered:", sorted(p.name for p in HERE.glob("fig-*.png")))
