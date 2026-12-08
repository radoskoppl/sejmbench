#!/usr/bin/env python3
"""SejmBench QwenCloud probe — X card (1200x675, brand light palette).

All numbers recomputed from scorecard JSONs — nothing quoted from chat.
"""
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
import numpy as np

RES = "/opt/data/workspace/sejmbench/results/qwencloud-probe-2026-12-08"

def load(name):
    sc = json.load(open(f"{RES}/{name}"))
    a = sc["layers"]["0.1"]
    return a["accuracy"], a["ci95"]

rows = [
    ("qwen4-max  (QwenCloud)", load("SCORECARD-qwenprobe-qwen4-max-public.json"), "#4f46e5"),
    ("qwen4-35b-a3b  (QwenCloud)", load("SCORECARD-qwen4-35b-public.json"), "#4f46e5"),
    ("jev-1.14  (arm 1)", load("SCORECARD-jev-public.json"), "#9aa3b2"),
    ("qwen3.8-flash  (QwenCloud)", load("SCORECARD-qwenprobe-qwen38-flash-public.json"), "#6d78e8"),
    ("qwen3.6-35b-a3b  (QwenCloud)", load("SCORECARD-qwenprobe-qwen36-35b-a3b-public.json"), "#6d78e8"),
    ("Bielik 7B local  (arm 3)", load("SCORECARD-bielik-minitron-public.json"), "#9aa3b2"),
]
rows.sort(key=lambda r: r[1][0])
maj, ran = 0.7058823529411765, 0.569  # committed baselines (51-item contract)

# ---- canvas: brand gradient like digest cards ----
W, H = 1200, 675
fig = plt.figure(figsize=(W/100, H/100), dpi=100)
ax = fig.add_axes([0.30, 0.20, 0.60, 0.62])

# gradient background
grad = np.linspace(0, 1, 256).reshape(1, -1)
from matplotlib.colors import LinearSegmentedColormap
bg = LinearSegmentedColormap.from_list("bg", ["#f8f9fb", "#e7eaf1"])
fig.figimage(bg(grad), 0, 0, origin="lower", zorder=-10, alpha=1.0)

ys = np.arange(len(rows))
for y, (name, (acc, ci), color) in zip(ys, rows):
    ax.barh(y, acc, height=0.58, color=color, zorder=2)
    ax.plot(ci, [y, y], color="#3a4150", lw=1.4, zorder=3)
    for x in ci:
        ax.plot([x, x], [y - 0.13, y + 0.13], color="#3a4150", lw=1.4, zorder=3)
    ax.text(ci[1] + 0.008, y, f"{acc*100:.1f}%".replace(".", ","), ha="left", va="center",
            fontsize=13, fontweight="bold", color="#1f2430", zorder=4)

# baselines: markers in the gap left of bars + labels in left margin
for v, lab, col in [(maj, "reguła\nwiększości\n70,6%", "#c2410c"), (ran, "rzut\nmonetą\n56,9%", "#6b7280")]:
    ax.axvline(v, color=col, lw=1.2, ls=(0, (4, 3)), zorder=1)
    ax.text(v, -0.98, lab, ha="center", va="bottom", fontsize=9.5, color=col,
            fontweight="bold", linespacing=1.15,
            path_effects=[pe.withStroke(linewidth=2.4, foreground="#f8f9fb")])

ax.set_yticks(ys, [r[0] for r in rows], fontsize=12.5, color="#1f2430")
ax.set_xlim(0.52, 1.0)
ax.set_ylim(-1.05, len(rows) - 0.2)
ax.set_xticks([0.6, 0.7, 0.8, 0.9, 1.0])
ax.set_xticklabels(["60%", "70%", "80%", "90%", "100%"], fontsize=10.5, color="#5b6472")
ax.xaxis.grid(True, color="#d3d8e2", lw=0.8, zorder=0)
ax.set_axisbelow(True)
for s in ["top", "right", "left"]:
    ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color("#b7bfcc")
ax.tick_params(left=False, bottom=False, pad=6)

# header: brand tile + wordmark, date right
fig.text(0.045, 0.925, "R", ha="center", va="center", fontsize=26, fontweight="bold",
         color="white", family="DejaVu Sans",
         bbox=dict(boxstyle="round,pad=0.32", fc="#4f46e5", ec="none"))
t = fig.text(0.075, 0.925, "Radoskop", ha="left", va="center", fontsize=21,
             fontweight="bold", color="#1f2430")
fig.text(0.955, 0.925, "8 XII 2026", ha="right", va="center", fontsize=13, color="#5b6472")
fig.text(0.045, 0.865, "AI przewiduje wyniki głosowań radnych",
         ha="left", va="center", fontsize=23, fontweight="bold", color="#111420")
fig.text(0.045, 0.800, "SejmBench, 52 głosowania w 9 sesjach — dokładność wskazania zwycięzcy (95% CI)",
         ha="left", va="center", fontsize=12.5, color="#3c4454")

# footer takeaway
from matplotlib.patches import Patch
handles=[Patch(fc="#4f46e5",label="QwenCloud — finaliści"),Patch(fc="#6d78e8",label="QwenCloud — probe"),
         Patch(fc="#9aa3b2",label="pozostałe ramiona benchmarku")]
ax.legend(handles=handles,loc="upper center",bbox_to_anchor=(0.42,-0.10),ncol=3,frameon=False,
          fontsize=9.5,handlelength=1.2,columnspacing=1.2)
fig.text(0.045, 0.028, "Najlepszy model 88,2% vs 70,6% reguły większości  ·  przedziały ufności 95%  ·  github.com/radoskoppl/sejmbench",
         ha="left", va="center", fontsize=10, color="#3c4454")

fig.savefig("/opt/data/workspace/sejmbench/results/qwencloud-probe-2026-12-08/card-sejmbench-x.png",
            dpi=100, facecolor="none")
print("rendered")
