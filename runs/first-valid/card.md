# first-valid and first-valid-keep

What: two controls for the runs that save CPU with Evans's engine. `first-valid` is a copy of the baseline's wrapper in which the engine hands in the first theory it finds, without optimising its cost: clingo stops at its first answer set, and no later template is tried once a call has one. `first-valid-keep` is variant A of `runs/keep-theory` (hand in the previous step's theory again while it still explains the task) on top of it.

How to reproduce, from the repository root, with the engine built by `baseline/fetch.sh`:

    python3 -B judge/harness.py --run first-valid --track stream --size quick --solver 'python3 -B runs/first-valid/run_task.py {task} {theory} {budget}'
    python3 -B judge/harness.py --run first-valid-keep --track stream --size quick --solver 'python3 -B runs/first-valid/solver.py {task} {theory} {budget} {state}'

with `--track reuse` and `--track fidelity` for `first-valid`, and `--budget-scale 0.5` for half the budget.

Files: `run_task.py`, `clingo_shim.py` and `export.py` are copies of those of `runs/keep-theory` (the first commit of this run has them unchanged); the change is listed at the top of `clingo_shim.py`. `solver.py` is the `keep` part of `runs/keep-theory/solver.py`, with that run's `trace.py`.
