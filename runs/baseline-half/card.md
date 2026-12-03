# baseline-half

What: the baseline, unchanged, with half the CPU budget of each task. It is the reference for a CPU gain: a run made with half the budget is compared with it, at the same budget.

How to reproduce, from the repository root, with the engine built by `baseline/fetch.sh`:

    python3 -B judge/harness.py --run baseline-half --track stream --size quick --budget-scale 0.5 --solver 'python3 -B baseline/run_task.py {task} {theory} {budget}'

and the same with `--track reuse` and `--track fidelity`.
