# Benchmark alerts when nothing changed

Data and scripts for a study of alert rules on GitHub's `ubuntu-latest` runners, using the benchmarks of SQLite,
Zstandard, Snappy, zap, hashbrown and pydantic. It lives on this fork because the fork already had the workflow. It has
nothing to do with conc, and none of the six projects took part in it.

- `DESIGN.md`: the design and predictions, committed in a0eb03d before any runner result
- `run.py`: what each job ran. `data/`: its output for the 60 jobs (runs 51472760845, 51501160472, 51528271851)
- `score.py`, `score.log`, `scores.json`: the planned analysis, with benchsane at 57d8eb3
- `extra.py`, `extra.log`: an independent recount, plus cuts chosen after seeing the scores
- `figures.py`: the figures

```bash
PYTHONPATH=path/to/benchsane/src python3 score.py scores.json data/*.json
python3 extra.py data/*.json
```
