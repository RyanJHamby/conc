#!/usr/bin/env python3
"""Time six projects' own benchmarks with the same commit on both sides, in one CI job.

Usage: python3 run.py WORK_DIR OUT.json [--pairs 14] [--seed N] [--only NAME]
Each project is cloned and built twice (side a and side b) at one pinned commit, the way a pull request job builds a
base and a head. Then the suites run in pairs, a and b in counterbalanced random order. Nothing differs between the
sides, so any alert a rule raises on this data is false. DESIGN.md has the choices; score.py applies the rules.
"""
import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path


def sh(cmd, cwd, timeout=1800):
    p = subprocess.run(["bash", "-euo", "pipefail", "-c", cmd], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError(f"{cmd}\nexit {p.returncode}\n{(p.stdout + p.stderr)[-3000:]}")
    return p.stdout + p.stderr


def sqlite(out):
    """speedtest1 prints seconds per step; one value per test set, summed over its steps."""
    sets, name = {}, "main"
    for line in out.splitlines():
        if m := re.search(r'Begin testset "(\w+)"', line):
            name = m[1]
        elif (m := re.search(r"\.{3,}\s+([\d.]+)s$", line)) and "TOTAL" not in line:
            sets[name] = sets.get(name, 0) + float(m[1])
    return {k: sets[k] for k in ("main", "cte", "json", "orindex", "orm", "app")}


def zstd(out):
    """zstd -b redraws one line per level; the last figures on it are final. MB/s, so bigger is better."""
    vals = {}
    for level, text in re.findall(r"@@(\d+)\n(.*?)(?=@@|\Z)", out, re.S):
        c, d = re.findall(r"([\d.]+) MB/s,\s+([\d.]+) MB/s", text)[-1]
        vals[f"compress level {level}"], vals[f"decompress level {level}"] = float(c), float(d)
    return vals


def google_benchmark(out):
    return {b["name"]: b["real_time"] for b in json.loads(out[out.index("{"):out.rindex("}") + 1])["benchmarks"]}


def go_bench(out):
    return {m[1]: float(m[2]) for m in re.finditer(r"^Benchmark(\S+?)(?:-\d+)?\s+\d+\s+([\d.]+) ns/op", out, re.M)}


def bencher(out):
    return {m[1]: float(m[2].replace(",", "")) for m in re.finditer(r"^test (\S+)\s+\.\.\. bench:\s+([\d,.]+) ns/iter", out, re.M)}


def pytest_json(out):
    return {b["name"]: b["stats"]["median"] for b in json.JSONDecoder().raw_decode(out[out.index("@@") + 2:].lstrip())[0]["benchmarks"]}


# commit: the newest release tag on 2026-12-23. bigger: True when a larger value is better.
PROJECTS = {
    "sqlite": {
        "repo": "sqlite/sqlite", "commit": "65ceee7c97b1ec3db2c2e76a78f3c254abc1d473", "count": 6, "parse": sqlite,
        "setup": "./configure --disable-tcl && make sqlite3.c && gcc -O2 -I. -o st test/speedtest1.c sqlite3.c -lm -lpthread -ldl",
        "run": "./st --size 100"},
    "zstd": {
        "repo": "facebook/zstd", "commit": "916e8e70b33317d469a41ee837e47317807815c8", "count": 6, "bigger": True, "parse": zstd,
        "setup": "make -s -j4 zstd",
        "run": "for l in 1 3 9; do echo; echo @@$l; ./zstd -b$l -i1 2>&1 | tr '\\r' '\\n'; done"},
    "snappy": {
        "repo": "google/snappy", "commit": "9c28114a38866f6deeaa826db918293bc28ae410", "count": 9, "parse": google_benchmark,
        "setup": "git submodule update --init --depth 1 && cmake -B b -DCMAKE_BUILD_TYPE=Release -DSNAPPY_BUILD_TESTS=OFF && make -C b -j4 snappy_benchmark",
        "run": "./b/snappy_benchmark --benchmark_filter='Medley|ZFlatAll|UIOVecSink' --benchmark_min_time=0.2s --benchmark_format=json 2>/dev/null"},
    "zap": {
        "repo": "uber-go/zap", "commit": "5b81b37b81b8e2ed447a6f57991e372ee4fa5c8f", "count": 9, "parse": go_bench,
        "setup": "cd benchmarks && go test -c -o ../zapbench .",
        "run": "./zapbench -test.run xx -test.benchtime 200ms -test.bench '^Benchmark(WithoutFields|AccumulatedContext|AddingFields)$/^Zap(\\.Sugar|\\.Check)?$'"},
    "hashbrown": {
        "repo": "rust-lang/hashbrown", "commit": "838464314d0fac9e797c9dc1da99e5a4c07c54ae", "count": 7, "parse": bencher,
        "setup": "cargo bench --bench bench --no-run 2>&1 | tee build.log; cp \"$(sed -n 's/.*Executable.*(\\(.*\\))$/\\1/p' build.log)\" hb",
        "run": "./hb --bench --output-format bencher --noplot --sample-size 20 --warm-up-time 0.3 --measurement-time 1 "
               "'^((insert|grow_insert|insert_erase|lookup|lookup_fail)_foldhash_random|(insert|lookup)_foldhash_serial)$'"},
    "pydantic": {
        "repo": "pydantic/pydantic", "commit": "1642a816171707dd8c58da6fff8061a59348402c", "count": 8, "parse": pytest_json,
        "setup": "python3 -m venv v && v/bin/pip -q install pydantic==2.14.4 pytest==8.4.2 pytest-benchmark==5.1.0 typing_extensions "
                 "&& mkdir suite && cp -r tests/benchmarks suite/",
        "run": "cd suite && ../v/bin/python -m pytest benchmarks/test_model_validation.py -q -p no:cacheprovider --benchmark-only "
               "--benchmark-disable-gc --benchmark-max-time=0.2 --benchmark-json=o.json >/dev/null && echo @@ && cat o.json"},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--pairs", type=int, default=14)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--only")
    args = ap.parse_args()
    projects = {k: v for k, v in PROJECTS.items() if args.only in (None, k)}
    rng = random.Random(args.seed)
    result = {"schema": "outside-projects/v1", "seed": args.seed, "pairs": args.pairs, "started": time.time(),
              "lscpu": sh("lscpu", "."), "kernel": sh("uname -r", ".").strip(), "projects": {},
              "env": {k: os.environ.get(k) for k in ("GITHUB_RUN_ID", "GITHUB_JOB", "SHARD", "ImageVersion")}}
    for name, p in projects.items():
        r = result["projects"][name] = {"repo": p["repo"], "commit": p["commit"], "bigger_is_better": p.get("bigger", False),
                                        "a": {}, "b": {}, "order": []}
        try:
            t = time.time()
            for side in "ab":
                d = (args.work / side / name).resolve()
                d.mkdir(parents=True)
                sh(f"git init -q && git fetch -q --depth 1 https://github.com/{p['repo']} {p['commit']} && git checkout -q FETCH_HEAD", d)
                sh(p["setup"], d)
                p["parse"](sh(p["run"], d))  # warm-up, discarded
            r["setup_seconds"] = round(time.time() - t, 1)
        except Exception as e:
            r["error"] = f"setup: {e}"
            print(f"{name}: setup failed\n{e}", file=sys.stderr)
    orders = {n: [o for _ in range((args.pairs + 1) // 2) for o in rng.sample(["ab", "ba"], 2)][:args.pairs] for n in projects}
    for i in range(args.pairs):
        for name, p in projects.items():
            r = result["projects"][name]
            if "error" in r:
                continue
            try:
                got = {s: p["parse"](sh(p["run"], (args.work / s / name).resolve())) for s in orders[name][i]}
                if any(len(v) != p["count"] or min(v.values()) <= 0 for v in got.values()):
                    raise RuntimeError(f"expected {p['count']} positive values, got {got}")
                for s, v in got.items():
                    for k, x in v.items():
                        r[s].setdefault(k, []).append(x)
                r["order"].append(orders[name][i])
            except Exception as e:
                r["error"] = f"pair {i}: {e}"
                print(f"{name}: pair {i} failed\n{e}", file=sys.stderr)
        print(f"pair {i + 1}/{args.pairs} done at {time.time() - result['started']:.0f} s", flush=True)
    result["finished"] = time.time()
    args.out.write_text(json.dumps(result))
    bad = [n for n, r in result["projects"].items() if "error" in r]
    print("failed:", bad or "none")


if __name__ == "__main__":
    main()
