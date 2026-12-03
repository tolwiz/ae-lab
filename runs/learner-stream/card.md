# learner-stream: the exact learner of the earlier experiments on the stream track

**What.** The learner of `prior/_shared/learner` (E12 to E25), unchanged, behind `solver.py`. The wrapper declares the class of an ECA world in the learner's own input fields (one table shape; for every cell the 256 tables in which the hidden state is the cell's own bit; every ordered pair of two other cells as inputs, since the layout is not given), keeps the learner in the stream's directory and feeds it the new rows one step at a time (`extend_tick`), asks it for the next bit of every cell under its cheapest-explanations criterion (O0), and writes one of its witnesses as a theory in the judge's format.

**Why.** Card `ideas/02-local-repair.md` predicts that keeping what was learned at one prefix makes the next one cheap. This is its cheapest form that runs today: an incremental learner that exists, without Evans's engine, to get a first comparison with the baseline on the stream track.

**How to reproduce.** From the repository root, in the memory-limited scope of LAB.md:
`python3 -B judge/harness.py --run learner-stream --track stream --size quick --solver 'python3 -B runs/learner-stream/solver.py {task} {theory} {budget} {state}'`, then the same with `--budget-scale 0.5`.
