#!/usr/bin/env python3
"""Checks and extra cuts chosen after seeing the scores (exploratory). Usage: python3 extra.py FILE.json ...

Recomputes the main stored-result and same-job figures without score.py's code, then looks at fewer runs per side.
"""
import collections
import itertools
import json
import re
import statistics as st
import sys

jobs = [json.load(open(f)) for f in sys.argv[1:]]
names = list(jobs[0]["projects"])


def model(j):
    return re.search(r"Model name:\s*(.+)", j["lscpu"])[1].strip()


def cost(j, n, side, k):
    """Median of the first k runs per benchmark, as a time (throughputs inverted), so bigger is always worse."""
    p = j["projects"][n]
    return [st.median(v[:k]) ** (-1 if p["bigger_is_better"] else 1) for _, v in sorted(p[side].items())]


cpus = [model(j) for j in jobs]
pairs = list(itertools.permutations(range(len(jobs)), 2))
print(f"{len(jobs)} jobs, {len(set(cpus))} CPU models, {sum(cpus[i] != cpus[j] for i, j in pairs) / len(pairs):.1%} of job pairs differ in model")
print("images:", dict(collections.Counter(j["env"]["ImageVersion"] for j in jobs)))
for k in (14, 7, 3, 1):
    out = collections.defaultdict(list)
    for n in names:
        a, b = ([cost(j, n, s, k) for j in jobs] for s in "ab")
        for t in (1.1, 2.0):
            hit = [any(y > t * x for x, y in zip(a[i], b[j])) for i, j in pairs]
            out[f"stored {t:.0%}"].append(st.mean(hit))
            if t == 1.1:
                same = [cpus[i] == cpus[j] for i, j in pairs]
                out["  same CPU model"].append(st.mean(h for h, s in zip(hit, same) if s))
                out["  different model"].append(st.mean(h for h, s in zip(hit, same) if not s))
        out["same job 105%"].append(st.mean(any(y > 1.05 * x for x, y in zip(p, q)) for p, q in zip(a, b)))
        out["same job 105%, 10% slowdown caught"].append(st.mean(1.1 * y > 1.05 * x for p, q in zip(a, b) for x, y in zip(p, q)))
    print(f"\nfirst {k} runs a side: mean, then " + ", ".join(names))
    for r, v in out.items():
        print(f"  {r:36}{st.mean(v):6.1%}  " + " ".join(f"{x:6.1%}" for x in v))
print("\nsame job 105% false alarms with 14 runs:")
for j in jobs:
    for n in names:
        a, b, keys = cost(j, n, "a", 14), cost(j, n, "b", 14), sorted(j["projects"][n]["a"])
        for x, y, key in zip(a, b, keys):
            if y > 1.05 * x:
                print(f"  {n} {key}: {y / x:.3f}  {model(j)}")
print("\nstored 200% with 14 runs, alerts by benchmark over all ordered pairs:")
for n in names:
    a, b = ([cost(j, n, s, 14) for j in jobs] for s in "ab")
    c = collections.Counter(key for i, j in pairs for key, x, y in zip(sorted(jobs[0]["projects"][n]["a"]), a[i], b[j]) if y > 2 * x)
    print(f"  {n}: {dict(c.most_common())}")
