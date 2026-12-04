# LAB: the rules

One frozen benchmark, one judge, one scoreboard. Explore cheaply; audit only the effects that show up on the scoreboard.

## 1. What counts as the same engine

A system is an Apperception Engine if, given a sensory sequence, it:

- returns an explicit theory in Evans's language (typed signature, initial conditions, static rules, causal rules, constraints);
- returns a theory whose trace covers the sequence and satisfies the four unity conditions: spatial, conceptual, static, temporal (Defs. 11 to 16 of "Making sense of sensory input"). Hard requirement, checked by the judge. Spatial unity is the condition of Evans's program: every two objects are linked by binary atoms read in either direction. Def. 12 as written asks for directed chains, which is stronger; the judge reports that reading for every task without requiring it (`judge/SPATIAL_UNITY.md`), and many theories of the baseline fail it (`runs/baseline/NOTES.md`);
- reports the theory's cost (Def. 17: initial atoms, plus body atoms + 1 for each distinct rule). Lower is better. Certified global minimality is not required;
- is scored by exact prediction of held-out values, with no partial credit, as in "Evaluating the Apperception Engine".

A model that predicts without such a theory is out of scope. A differentiable or neural method is in scope only if it outputs a discrete theory that passes the judge.

## 2. The benchmark (version 4)

- **Fidelity.** 40 of the 356 prediction tasks of Evans's evaluation, a fixed number per domain, with his scoring: a task counts only if every held-out value is predicted exactly. Purpose: we did not break the original.
- **Scale.** ECA with a growing number of cells and time steps, two rules per rung; ground truth from the automaton. The reported figure is the highest rung on which every task is solved. Purpose: the bottleneck.
- **Stream.** An ECA world shown one step at a time: at each step the solver must predict the next one. A step is scored only when the rows shown so far determine the next row; on the others the score records apart whether the solver abstained or gave a row that can follow. Metric: scored steps solved and cumulative CPU. The baseline re-solves from scratch at each step.
- **Reuse.** Families of ECA worlds that share their rule, sources first and then targets. Metric: targets solved and cumulative CPU over the family. The baseline solves each task independently.

Details: `bench/README.md`, `bench/stream/DESIGN.md`. Each track has two sizes: `quick` for exploring and `full` for confirming. Noise, actions and an explicit way to abstain are deferred to a later version.

Budgets, per task, part of the benchmark: CPU seconds for the solver's whole process tree, and 4,096 MiB of resident memory. A solver that passes either is stopped and the task fails. The limit applies to the sum over the solver's live processes, sampled five times a second; the peak shown on the scoreboard is the highest of those samples. A solver runs in a session of its own, and stopping it means killing every process of that session, whatever its process group; the same is done when a task ends by itself. A process counts as alive while any of its threads is. The CPU of a task is the highest total read for the session, so a task stopped at a limit reports the CPU it really used.

| | Fidelity | Scale | Stream | Reuse |
|---|---:|---:|---:|---:|
| quick, CPU s per task | 20 | 30 | 20 | 20 |
| quick, tasks | 40 | 12 | 28 | 30 |
| full, CPU s per task | 300 | 300 | 60 | 60 |
| full, tasks | 40 | 20 | 96 | 240 |

Quick Fidelity plus quick Scale take at most 19.3 minutes of CPU; the four quick tracks at most 38.7. The full size takes up to about 11 hours. Measured on an AMD Ryzen 5 2600 (6 cores, 12 threads, 16 GB RAM), one task at a time.

A solver is a command started once per task: `COMMAND {task} {theory} {budget} {state}`. It reads the task file, writes its theory file and exits; exit status 124 means the budget ran out before it had a theory. `score.json` records for every task whether it was solved or why not: wrong prediction, invalid theory, timeout, memory, no theory. `{state}` is a directory shared by the tasks of one stream or family, empty at their start. Formats: `judge/FORMAT.md`.

Scaled budget. `judge/harness.py --budget-scale S` runs a track with its CPU budget multiplied by S (0.5: half). The score records the scale and keeps the result under its own key (`scale/quick@0.5`), next to the one at the full budget; the scoreboard shows it in the same table, with the scale in a Budget column. The memory limit is not scaled.

## 3. Promotion rule

A run moves from exploration to confirmation when both hold:

- **Guard rails.** 100% of returned theories pass the judge. On Fidelity it is not worse than the baseline at the same budget (paired McNemar test).
- **Borderline tasks.** A task whose outcome changed between two runs of the same solver on the same benchmark is listed in `runs/borderline.json` and marked on the scoreboard. `tools/promote.py` leaves these tasks out of every comparison. Any re-run that changes an outcome adds the task (`tools/stability.py --update`); none is removed within a benchmark version.
- **At least one gain.** More accuracy at the same budget, or a CPU gain: with half the budget, the accuracy that the baseline has at the full budget, more than the baseline has at the same half budget, and less CPU than it. Accuracy is the highest rung fully solved on Scale, the scored steps solved on Stream, the targets solved on Reuse. More accuracy: one rung more than the baseline, or more exact predictions, and in both cases a significant paired test against the baseline at the same budget: the exact two-sided McNemar test on the tasks the metric counts (every task on Scale, the scored steps on Stream, the targets on Reuse), with more tasks gained than lost and p < 0.05. With no task lost, that takes 6 tasks gained. CPU gain: the run is made again with `--budget-scale 0.5`; it reaches at least the accuracy that the baseline has at the full budget; it has more accuracy, by the same test, than the run `baseline-half`, which is the baseline's command, unchanged, with `--budget-scale 0.5`; and its cumulative CPU over the same tasks is lower than that of `baseline-half`. A baseline that solves nothing gives no CPU gain, and neither does a track on which `baseline-half` has no score. Until 3 December 2026 the comparison with `baseline-half` was missing: a run with half the budget was compared only with the baseline at the full budget. Until 4 December 2026 a gain needed no test, so one task more was enough, and a CPU gain did not need less CPU. Apart from that last condition, the CPU seconds a run reports are shown on the scoreboard and decide nothing.

For an idea that adds a function from Kant's cognitive architecture, the gain is a paired with/without ablation that shows a difference on any track.

Confirmation: a different model re-runs it from a clean clone on held-out seeds and tries to break it. Preregistration and audits live only there.

What a score proves. `score.json` is written by the harness on the machine of whoever runs it; its seal detects accidental edits and is not a signature. The theories a run returns on development seeds are kept under `runs/<id>/theories/`, with their digests in the score, and `judge/rejudge.py` judges them again: this proves that each theory fits its task, not which method produced it or within what budget. A row therefore enters `SCOREBOARD.md` only when the maintainer has produced it or has re-run it from a clean clone: a score file received from someone else is a claim. The harness and the solver run as the same user, so the held-out seeds and the truth of a task stay hidden from a solver only if the confirming run puts the solver in a sandbox that cannot read them. The development tasks are public, truth included.

## 4. Exploring

- One idea per run, in its own git worktree, time-boxed. No approvals, no audits.
- A run ends with `runs/<id>/score.json` on the quick tracks (written by `judge/harness.py` only), `NOTES.md` (5 lines at most), and one line in `REGISTRY.md`. `make scoreboard` then rebuilds `SCOREBOARD.md`, which begins by saying which sizes the baseline has been run on.
- When an idea dies, take the next card in `ideas/` without asking.
- Change one thing at a time when comparing.
- Start every run, the baseline's included, in a scope with limited memory, above the 4,096 MiB of a task and below the memory of the machine: `systemd-run --user --scope -p MemoryMax=8G -p MemorySwapMax=0 -- make baseline`. The harness stops what it can see (`judge/FORMAT.md` lists what it cannot); the scope is what keeps a solver that escapes it from taking the machine down. A run that the scope stops writes no score for the track it was on.
- Never touch `bench/` or `judge/`.
- Do not read the held-out seeds. They live outside the repository, at the path in `AE_LAB_HELDOUT`, and only the harness reads them, during confirmation (`--heldout`).
- Do not read the truth of a task: a solver gets the task file and nothing else.

## 5. Frozen means enforced

- `bench/` and `judge/` are compared with the committed manifest `FROZEN.sha256` by `make check-frozen`, locally and by a GitHub Action on every push.
- Changing either one means a new benchmark VERSION, never an in-place edit. `tools/frozen.py write` refuses to rewrite the manifest while `bench/VERSION` is unchanged, and the GitHub Action fails a push or pull request that changes the manifest without changing `bench/VERSION`.
- Before this rule was enforced, and before any run other than the baseline existed, the manifest of version 1 was rewritten in place twice (CPU-time budgets and explicit outcomes; then the stream changes). Every `score.json` records the digests of `bench/` and `judge/` it was produced with: scores are comparable only when these are equal, and `tools/promote.py` refuses the others.
- Version 2 has the tasks, budgets and validity conditions of version 1. It changes what is recorded: the returned theories are kept, each task records whether its trace was seen to repeat and the memory peak that the limit applies to, the scoreboard counts the solved tasks that also pass Def. 12 as written, and the judge has five more controls.
- Version 3 has the tasks, budgets and validity conditions of version 2. It changes the harness. In version 2 a solver was stopped by killing the process group it was started in, and the CPU of a stopped task was that of the processes the solver had already waited for: a solver working in another process group kept running after a stop, and a task stopped at a limit could report almost no CPU. Version 3 kills the solver's whole session and reads the CPU from `/proc`; it adds the scaled budget, two controls of the harness (a solver that passes the memory limit in a process group of its own, and one that ignores SIGTERM), and the status of the baseline at the top of the scoreboard. The CPU gain of section 3 is now defined by the budget, not by the CPU a run reports.
- Version 4 has the tasks and budgets of version 3, which was cut on 2 December 2026 and replaced the same day, before any score of it was kept. It changes two things. The harness of version 3 took a process for ended when `/proc` showed it as one: a process whose first thread had ended while another still ran was not measured for memory and was not killed at the end of the task. Version 4 reads the threads. And the cost now counts distinct rules, where a rule written twice was counted twice: a theory that repeats a rule and reports the cost of version 3 is now rejected as `cost_misreported`, and each row of a score also keeps the cost the solver reported. Three more controls: a solver that works in a second thread after the first has ended, a theory with a repeated rule counted once, and the same counted twice. The harness controls are also checked through a pipe that every process of the control holds open, not only through `/proc`.
- `make judge-selftest` must pass before any score is written. The judge takes a task file and a theory file, recomputes everything itself, and trusts no prediction or cost reported by a solver.

## 6. Writing

- Every number in a public file is copied from a source report. A limit sits next to every result.
- No novelty claims. No "significant" without a test.

## 7. Earlier experiments

- `prior/` is closed: its tables and totals are no longer modified, and a report changes only to say, with a date, what has since been re-run. It holds the experiments made before the benchmark, as they were reported; `prior/recount.py` keeps checking that the totals follow from the tables. Three entries have a `code/` folder whose `reproduce.sh` re-runs them (`prior/README.md`).
- A new run goes to `runs/<id>/` and to the scoreboard, never to `prior/`.
- A row of the Findings table of `README.md` is never removed. When a run on the benchmark confirms it, limits it or contradicts it, the row is annotated with a link to that run.
