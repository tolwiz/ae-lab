# runs

One folder per run: `runs/<id>/` with `card.md` (what was tried), the code, `score.json` (written by `judge/harness.py` only) and `NOTES.md` (5 lines at most).

`score.json` holds one entry per track and size. Each entry records the benchmark version, the digests of `bench/` and `judge/`, the budget, the machine, the commit, the solver command and one row per task.
