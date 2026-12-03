# keep-theory

What: Evans's engine through a copy of the baseline's wrapper, with state kept between the steps of a stream ([card 06](../../ideas/06-keep-theory.md)). Three variants, one run id each: `keep-theory` (A, keep the previous theory while `trace.py` finds it still explains the task), `skip-templates` (B, search, but skip the templates that clingo exhausted at an earlier step), `keep-and-skip` (C, both).

How to reproduce, from the repository root, with the engine built by `baseline/fetch.sh`:

    python3 -B judge/harness.py --run keep-theory --track stream --size quick --solver 'python3 -B runs/keep-theory/solver.py keep {task} {theory} {budget} {state}'

with `skip` and `skip-templates`, or `both` and `keep-and-skip`, for the other variants; `--budget-scale 0.5` for half the budget; `--track fidelity` for the guard rail.

Files: `run_task.py`, `clingo_shim.py` and `export.py` are copies of the baseline's (the first commit of this run has them unchanged; the changes are listed at the top of the first two). `trace.py` is an interpreter of theories written for the run from `judge/FORMAT.md`; it imports nothing from `judge/`. `solver.py` puts them together.
