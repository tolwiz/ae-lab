# AE Lab

Benchmark, judge and scoreboard for experiments on scaling Richard Evans's Apperception Engine, with earlier experiments.

## The question

The Apperception Engine ([Evans et al., "Making sense of sensory input", Artificial Intelligence 293, 2021](https://doi.org/10.1016/j.artint.2020.103438); ["Evaluating the Apperception Engine", arXiv:2007.05367](https://arxiv.org/abs/2007.05367)) turns sensor readings into an explicit theory that explains them under four unity conditions and predicts held-out readings. Evans's implementation tries templates of increasing size, asking an ASP solver for the cheapest theory in each. Can such theories be found incrementally and compositionally, on longer sequences and more objects?

## Findings

Exploratory, on separate samples: not mutually comparable, not re-run on the benchmark. `prior/`: per-case data and a recount script; generating code not released.

| Finding | Evidence | Limits |
|---|---|---|
| [Predicting only where all cheapest theories agree](prior/determinacy-check/) (E22) | 138 predictions: 4 wrong originally; with the check 2 wrong, 21 withheld | 14 small tasks; 4.4x the CPU |
| [Joining separately solved parts](prior/modular-search/) (E26 to E28) | 188 joined theories accepted by the original program; a cheaper one for 15 of 18 | Supplied link; no minimum certified |
| [Updating instead of recomputing](prior/incremental-revision/) (E23, E24) | 3,282 of 3,288 paired answers identical; same CPU | Not Evans's engine |
| [Profile of the original engine](prior/engine-profile/) (E05) | 7.86 of 10.57 s before search starts | One task, one configuration |

Preliminary, not independently reviewed (E25): [reuse across episodes](prior/episode-reuse/), 346 predictions against 225, none wrong, 16 worlds.

Also tried: [REGISTRY.md](REGISTRY.md).

## Working hypothesis

Untested: requiring the globally cheapest theory keeps the engine from being incremental and compositional.

## What "the same engine" means

The system:

- returns an explicit theory in Evans's language;
- whose trace covers the sequence and satisfies the unity conditions (Defs. 11 to 16), checked by the judge, with spatial unity [as in Evans's program](judge/SPATIAL_UNITY.md), weaker than Def. 12 as written;
- reports its cost (Def. 17), without certified minimality;
- is scored by exact prediction of held-out values.

## Benchmark and scoreboard

Version 2, frozen: Fidelity (40 of Evans's 356 prediction tasks), Scale (growing ECA), Stream (step by step), Reuse (shared rule). [LAB.md](LAB.md), [bench/](bench/README.md), [judge/](judge/FORMAT.md), [SCOREBOARD.md](SCOREBOARD.md).

First row: Evans's engine at a pinned commit (`make baseline`). Budgets: 20 to 300 CPU seconds per task (Evans: 4 hours per template): baseline numbers are neither comparable with published accuracies nor a measure of the original engine.

## Status

Done: one baseline run, quick size, development seeds ([notes](runs/baseline/NOTES.md)); nearly all its solved Fidelity tasks fail Def. 12 as written. Not done: the full-size baseline, runs on held-out seeds, any other system.

## Background

D. Presa, F. A. D'Asaro, M. Badino, "A Counterexample to KL1 Completeness and a Complete Disjunctive Calculus", [arXiv:2610.37107](https://arxiv.org/abs/2610.37107); [Agda formalization](https://github.com/tolwiz/kl1-paper/tree/main/agda).

## Licence

MIT ([LICENSE](LICENSE)). Evans's engine (Apache-2.0) is fetched, not included.

## How this work is produced

Code by AI coding agents (Claude Code and Codex) under my direction. Some results were re-derived or reviewed by another model (`REGISTRY.md`). Numbers come from non-public source reports; `prior/` gives their digests.
