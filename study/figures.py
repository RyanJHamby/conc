#!/usr/bin/env python3
"""Draw the post's two study figures. Usage: python3 figures.py scores.json figure-rules.png figure-cpus.png JOB.json ...

Requires matplotlib. scores.json comes from score.py; the job files are run.py's output.
"""
import json
import re
import statistics as st
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

INK, MUTED, GRID, BLUE, ORANGE, AQUA = "#191919", "#666666", "#e8e8e8", "#257de0", "#d9540b", "#12876f"
LABEL = {"sqlite": "SQLite", "zstd": "Zstandard", "snappy": "Snappy", "zap": "zap", "hashbrown": "hashbrown", "pydantic": "pydantic"}
plt.rcParams.update({"font.size": 10.5, "text.color": INK, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED})
scores, jobs = json.load(open(sys.argv[1])), [json.load(open(f)) for f in sys.argv[4:]]


def clean(ax, axis):
    ax.grid(axis=axis, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)


names = sorted(LABEL, key=lambda n: -scores["projects"][n]["stored"]["1.1"]["suite_false"])
rules = [("Stored result, alert over 110%", ORANGE, "^", lambda p: p["stored"]["1.1"]), ("Same job, alert over 105%", BLUE, "o", lambda p: p["same_job"]["1.05"]),
         ("Same job, benchsane", AQUA, "D", lambda p: p["benchsane"])]
fig, (a, b) = plt.subplots(1, 2, figsize=(10, 4.5), dpi=200, sharey=True, gridspec_kw={"wspace": 0.08})
for ax, key, title in ((a, "suite_false", "False alarms: nothing changed, alert fired"), (b, "caught", "Caught: a simulated 10% slowdown")):
    for r, (label, color, mark, get) in enumerate(rules):
        ax.plot([100 * get(scores["projects"][n])[key] for n in names], [i + (r - 1) * 0.22 for i in range(len(names))], mark, ms=8, color=color, label=label)
    ax.set_xlim(-3, 103)
    ax.set_xticks(range(0, 101, 25), [f"{t}%" for t in range(0, 101, 25)])
    ax.set_title(title, loc="left", fontsize=12)
    clean(ax, "x")
    for i in range(len(names) - 1):
        ax.axhline(i + 0.5, color=GRID, lw=0.8)
a.set_yticks(range(len(names)), [LABEL[n] for n in names], color=INK)
a.set_ylim(len(names) - 0.5, -0.5)
a.set_xlabel("Share of comparisons, whole suite")
b.set_xlabel("Share of slowed benchmarks")
fig.legend(*a.get_legend_handles_labels(), loc="upper left", bbox_to_anchor=(0.085, 1.0), ncol=3, frameon=False)
fig.subplots_adjust(left=0.1, right=0.98, top=0.85, bottom=0.18)
fig.text(0.01, 0.015, f"{len(jobs)} GitHub-hosted ubuntu-latest jobs, 24 December 2026, same commit on both sides. Every ordered pair of jobs for the stored result. "
         "Medians of 14 runs a side.", fontsize=7.5, color=MUTED)
fig.savefig(sys.argv[2])


def short(text):
    m = re.search(r"EPYC (\w+)|(\d{4}\w*(?:-C)?)", re.search(r"Model name:\s*(.+)", text)[1])
    return f"EPYC {m[1]}" if m[1] else f"Xeon {m[2]}"


def suite(job, n):
    """Geometric mean of the suite's side-a medians, as time."""
    p = job["projects"][n]
    return st.geometric_mean([st.median(v) ** (-1 if p["bigger_is_better"] else 1) for v in p["a"].values()])


cpu = [short(j["lscpu"]) for j in jobs]
rel = {n: [v / min(vals) for v in vals] for n in LABEL for vals in [[suite(j, n) for j in jobs]]}
order = sorted(set(cpu), key=lambda c: -st.mean(st.median(v for v, k in zip(rel[n], cpu) if k == c) for n in LABEL))
fig, axes = plt.subplots(2, 3, figsize=(10, 6), dpi=200, sharex=True, sharey=True)
for ax, n in zip(axes.flat, LABEL):
    ax.plot([order.index(c) for c in cpu], rel[n], "o", ms=6, color=BLUE, alpha=0.4)
    ax.set_title(LABEL[n], loc="left", fontsize=11)
    ax.set_ylim(0, 1.1 * max(map(max, rel.values())))
    ax.set_xlim(-0.6, len(order) - 0.4)
    clean(ax, "y")
for ax in axes[1]:
    ax.set_xticks(range(len(order)), [f"{c} ({cpu.count(c)})" for c in order], rotation=45, ha="right", rotation_mode="anchor", color=INK, fontsize=8.5)
for ax in axes[:, 0]:
    ax.set_ylabel("Time, fastest job = 1")
fig.subplots_adjust(left=0.07, right=0.99, top=0.94, bottom=0.23, hspace=0.2, wspace=0.05)
fig.text(0.01, 0.01, f"One dot per job, {len(jobs)} ubuntu-latest jobs, 24 December 2026. Each dot is the geometric mean of that project's benchmarks. "
         "Number of jobs in brackets.", fontsize=7.5, color=MUTED)
fig.savefig(sys.argv[3])
for n in LABEL:
    g = {c: [v for v, k in zip(rel[n], cpu) if k == c] for c in order}
    print(n, f"slowest/fastest job {max(rel[n]):.2f}x;", "within a model:", {c: round(max(v) / min(v), 3) for c, v in g.items()})
