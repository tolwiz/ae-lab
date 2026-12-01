# baseline: Evans's engine, unchanged

**What.** The upstream Apperception Engine at commit `2d38e5a3deeded7347620628da5440dc439e9207` with clingo 5.8.0, run through `baseline/run_task.py`. On the stream and reuse tracks it starts from scratch on every task.

**Why.** The first row of every table: every other run is compared with it at the same budget.

**How to reproduce.** `make baseline` (quick size), `make baseline-full` (full size, hours).
