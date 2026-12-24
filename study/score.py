#!/usr/bin/env python3
"""Score the three alert rules on run.py's output. Written before any CI data existed; see DESIGN.md.

Usage: PYTHONPATH=<benchsane>/src python3 score.py OUT.json FILE.json [FILE.json ...]
One file per CI job. Both sides are the same commit, so with no slowdown added every alert is false. The 10% slowdown
is simulated: one benchmark's side b values are made 10% worse. Intervals resample whole jobs (2,000 draws, seed 0).
"""
import collections
import json
import random
import re
import statistics as st
import sys

from benchsane.bench import analyse

THRESHOLDS = (1.05, 1.10, 1.20, 1.50, 2.00)
SLOW = 1.10
MIN_EFFECT = 0.03  # benchsane's default for `bench`


def worse(new, old, bigger):
    """How many times worse `new` is than `old`."""
    return old / new if bigger else new / old


def slowed(vals, bigger):
    return [v / SLOW if bigger else v * SLOW for v in vals]


def cpu(text):
    m = re.search(r"Model name:\s*(.+)", text)[1]
    k = re.search(r"EPYC (\w+)|(\d{4}\w*(?:-C)?)", m)
    return f"EPYC {k[1]}" if k and k[1] else f"Xeon {k[2]}" if k else m


def benchsane_slower(p, a, b):
    rows = {k: {"unit": "x", "bigger_is_better": p["bigger_is_better"], "base": a[k], "head": b[k]} for k in a}
    return {r["name"] for r in analyse(rows, min_effect=MIN_EFFECT) if r["verdict"] == "slower"}


def main(out, files):
    jobs, dropped = [], []
    for f in files:
        d = json.load(open(f))
        d["cpu"] = cpu(d["lscpu"])
        jobs.append(d)
        dropped += [f"{f}: {n}: {p['error'][:120]}" for n, p in d["projects"].items() if "error" in p]
    names = list(jobs[0]["projects"])
    res = {"jobs": len(jobs), "cpus": collections.Counter(j["cpu"] for j in jobs), "dropped": dropped, "projects": {}}
    print(f"{len(jobs)} jobs; CPUs: {dict(res['cpus'].most_common())}; dropped project runs: {len(dropped)}")
    boot = {}
    for n in names:
        ok = [i for i, j in enumerate(jobs) if "error" not in j["projects"][n]]
        P = {i: jobs[i]["projects"][n] for i in ok}
        bigger, keys = P[ok[0]]["bigger_is_better"], sorted(P[ok[0]]["a"])
        A = {i: {k: st.median(P[i]["a"][k]) for k in keys} for i in ok}
        B = {i: {k: st.median(P[i]["b"][k]) for k in keys} for i in ok}
        r = res["projects"][n] = {"jobs": len(ok), "benchmarks": len(keys), "stored": {}, "same_job": {}}
        ratio = {(i, j): {k: worse(B[j][k], A[i][k], bigger) for k in keys} for i in ok for j in ok if i != j}
        same_cpu = {(i, j): jobs[i]["cpu"] == jobs[j]["cpu"] for i, j in ratio}
        for t in THRESHOLDS:
            suite = {ij: any(v > t for v in q.values()) for ij, q in ratio.items()}
            r["stored"][t] = {
                "suite_false": st.mean(suite.values()), "bench_false": st.mean(v > t for q in ratio.values() for v in q.values()),
                "caught": st.mean(v * SLOW > t for q in ratio.values() for v in q.values()),
                "suite_false_same_cpu": st.mean(v for ij, v in suite.items() if same_cpu[ij]) if any(same_cpu.values()) else None,
                "suite_false_other_cpu": st.mean(v for ij, v in suite.items() if not same_cpu[ij]) if not all(same_cpu.values()) else None}
            boot[n, f"stored {t}"] = suite
            own = {i: {k: worse(B[i][k], A[i][k], bigger) for k in keys} for i in ok}
            r["same_job"][t] = {"suite_false": st.mean(any(v > t for v in q.values()) for q in own.values()),
                                "bench_false": st.mean(v > t for q in own.values() for v in q.values()),
                                "caught": st.mean(v * SLOW > t for q in own.values() for v in q.values())}
            boot[n, f"same {t}"] = {i: any(v > t for v in q.values()) for i, q in own.items()}
            boot[n, f"same caught {t}"] = {i: st.mean(v * SLOW > t for v in q.values()) for i, q in own.items()}
        flagged = {i: benchsane_slower(P[i], P[i]["a"], P[i]["b"]) for i in ok}
        caught = {i: [k in benchsane_slower(P[i], P[i]["a"], {**P[i]["b"], k: slowed(P[i]["b"][k], bigger)}) for k in keys] for i in ok}
        r["benchsane"] = {"suite_false": st.mean(bool(v) for v in flagged.values()),
                          "bench_false": sum(map(len, flagged.values())) / (len(ok) * len(keys)),
                          "caught": st.mean(x for v in caught.values() for x in v)}
        boot[n, "benchsane"] = {i: bool(v) for i, v in flagged.items()}
        boot[n, "benchsane caught"] = {i: st.mean(v) for i, v in caught.items()}
        r["spread"] = {k: max(A[i][k] for i in ok) / min(A[i][k] for i in ok) for k in keys}
        s, q = r["stored"], r["same_job"]
        print(f"\n{n}: {len(ok)} jobs, {len(keys)} benchmarks, slowest/fastest job {min(r['spread'].values()):.2f}x to {max(r['spread'].values()):.2f}x")
        for label, v in ([(f"stored result, {t:.0%}", s[t]) for t in THRESHOLDS] + [(f"same job, {t:.0%}", q[t]) for t in (1.05, 1.10)]
                         + [("benchsane", r["benchsane"])]):
            print(f"  {label:22} suite false {v['suite_false']:6.1%}   per benchmark {v['bench_false']:6.1%}   10% caught {v['caught']:6.1%}")
        print(f"  stored 110%, same CPU model {s[1.1]['suite_false_same_cpu']}, different {s[1.1]['suite_false_other_cpu']}")

    def pooled(rule, draw):
        """Mean over projects; `draw` counts how often each job was picked. Pairs of one job with itself are skipped."""
        per = []
        for n in names:
            m = boot[n, rule]
            w = {k: draw[k[0]] * draw[k[1]] if isinstance(k, tuple) else draw[k] for k in m}
            if sum(w.values()):
                per.append(sum(w[k] * m[k] for k in m) / sum(w.values()))
        return st.mean(per)

    rng, one = random.Random(0), collections.Counter(range(len(jobs)))
    draws = [collections.Counter(rng.choices(range(len(jobs)), k=len(jobs))) for _ in range(2000)]
    print("\nMean over the projects, 95% interval from resampling jobs")
    res["pooled"] = {}
    for rule in ("stored 1.1", "stored 2.0", "same 1.05", "same 1.1", "benchsane", "same caught 1.05", "same caught 1.1", "benchsane caught"):
        x = sorted(pooled(rule, d) for d in draws)
        res["pooled"][rule] = [pooled(rule, one), x[49], x[1949]]
        print(f"  {rule:18} {res['pooled'][rule][0]:6.1%}  ({x[49]:.1%} to {x[1949]:.1%})")
    diff = sorted(pooled("same caught 1.05", d) - pooled("benchsane caught", d) for d in draws)
    print(f"  same caught 1.05 minus benchsane caught: {pooled('same caught 1.05', one) - pooled('benchsane caught', one):+.1%}  ({diff[49]:+.1%} to {diff[1949]:+.1%})")
    for d in dropped:
        print("dropped:", d)
    json.dump(res, open(out, "w"), indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
