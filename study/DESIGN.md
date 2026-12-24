# How often do benchmark alerts fire when nothing changed? Six outside projects

Written on 2026-12-24 (UTC), before any run on GitHub's runners. The commit that adds this file is the timestamp.
Whatever comes out gets reported. Changes made after the first results go in "Changes" at the bottom, with the reason.

## Question

A project runs its benchmarks in GitHub Actions and alerts when one gets worse. How often do three kinds of alert fire
when the code did not change, and how often do they catch a 10% slowdown?

## Projects and benchmarks

Each project is widely used, has its own benchmark program, builds on a stock runner in minutes, and has a suite that
runs in seconds. They were picked for that and for a spread of languages, before any runner timings existed. The commit
is the newest release tag on the day of writing. `run.py` holds the exact commands.

| Project | Commit | Language | Program | Benchmarks used |
|---|---|---|---|---|
| SQLite 3.55.0 | 65ceee7c | C | `speedtest1 --size 100` | test sets main, cte, json, orindex, orm, app (6) |
| Zstandard 1.6.0 | 916e8e70 | C | `zstd -b -i1` | compress and decompress at levels 1, 3, 9 (6) |
| Snappy 1.3.1 | 9c28114a | C++ | `snappy_benchmark` | names matching Medley, ZFlatAll, UIOVecSink (9) |
| zap 1.28.0 | 5b81b37b | Go | `go test -bench` | zap's own rows of WithoutFields, AccumulatedContext, AddingFields (9) |
| hashbrown 0.17.2 | 83846431 | Rust | criterion | foldhash insert, grow_insert, insert_erase, lookup, lookup_fail on random keys; insert, lookup on serial keys (7) |
| pydantic 2.14.4 | 1642a816 | Python | pytest-benchmark | `test_model_validation.py` (8) |

SQLite's fp, star and parsenumber test sets are left out: they take under 50 ms and print to the millisecond.
Benchmarks are subsets, and per-run times are shorter than the projects' defaults, so that 14 pairs fit in a job. These
are not the projects' own CI settings, and nothing here says anything about how fast or how well tested they are.

## Runs

60 jobs on `ubuntu-latest`, in three batches of 20 started at least three hours apart. In each job every project is
cloned and built twice from the same commit, as sides a and b. After one discarded warm-up each, the suites run in 14
pairs, one a and one b, in counterbalanced random order. The projects take turns, so each one's pairs span the job.
benchsane's default is 12 to 14 runs a side for suites this size; every rule gets the same 14.

Before the batches, one job with two pairs checks that everything builds on a runner. Its timings aren't scored.

## Rules

1. Stored result: the median of job i's 14 a-side runs is stored, then job j's b-side median is compared to it, for all
   ordered pairs of different jobs. Alert above 110%. Also reported at 105, 120, 150 and 200%. Many real setups store a
   single run, which is noisier than this median, so this version is kind to the rule.
2. Same-job ratio: job j's b-side median against its own a-side median. Alert above 105%, also reported at 110%.
3. benchsane at commit 57d8eb3: exact sign test on the pairs, Holm correction across the project's suite, 3% minimum
   effect, alert on "slower".

## Measures

- Suite false alarm: at least one benchmark in the project's suite alerts. This is what a maintainer sees. Main measure.
- Per-benchmark false alarm.
- 10% slowdown caught: one benchmark's b-side values are made 10% worse, for each benchmark in turn. This is simulated:
  a real slowdown can change the noise too.
- Headline figures are the plain mean over the six projects, with 95% intervals from resampling whole jobs. Each project
  is also shown separately. The stored-result rule is split by whether the two jobs had the same CPU model.

A project's data from a job is dropped only if a build or run failed or the benchmark count was wrong, and drops are
listed. Slow or odd jobs stay in. A job that never uploads is re-dispatched with a new seed and listed.

## Predictions

1. Stored 110%: suite false alarms between 30% and 60%, averaged over the projects.
2. Stored 200%: under 1%.
3. Same-job 105%: suite false alarms between 3% and 15%, and more than benchsane's.
4. benchsane: suite false alarms at most 5%.
5. The same-job 105% rule catches more 10% slowdowns than benchsane.
6. Stored 110% alerts less often when both jobs have the same CPU model, but still in more than 5% of pairs.

Known risk: two builds of one commit can differ for real, through file paths or memory layout. An alert caused by that
is still false for the maintainer, because the code is the same, and it counts against all three rules.

## Changes

- 2026-12-24, before batch 1: the build check found that the runner's newer cargo puts the benchmark binary in another
  folder, so `run.py` now reads its path from cargo's output. No rule, benchmark or prediction changed.
