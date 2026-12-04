# AE Lab

Benchmark, judge and scoreboard for experiments on scaling Richard Evans's Apperception Engine, with earlier experiments.

## The question

The Apperception Engine ([Evans et al., "Making sense of sensory input", 2021](https://doi.org/10.1016/j.artint.2020.103438)) turns sensor readings into an explicit theory that explains them under four unity conditions and predicts held-out readings. Evans's implementation asks an ASP solver for the cheapest theory in templates of increasing size. Can such theories be found incrementally and compositionally, on longer sequences and more objects?

## Findings

Exploratory, on separate samples: not mutually comparable, not re-run on the benchmark. Each row links to its `prior/` folder: a short report, per-case data, digests of non-public sources; `prior/recount.py` recomputes the totals. Rows marked *code*: `code/reproduce.sh` re-runs them.

| Finding | Evidence | Limits |
|---|---|---|
| [Predicting only where all cheapest theories agree](prior/determinacy-check/) | 138 predictions: 4 wrong; with the check 2 wrong, 21 withheld | 14 small tasks; 4.4x the CPU |
| [Joining separately solved parts](prior/modular-search/) | 188 joined theories accepted by the original program; a cheaper one for 15 of 18 | Supplied link; no minimum certified |
| [Updating instead of recomputing](prior/incremental-revision/) | 3,282 of 3,288 paired answers identical; same CPU ([code](prior/incremental-revision/code/)) | Not Evans's engine |
| [Profile of the original engine](prior/engine-profile/) | 7.86 of 10.57 s before search starts ([code](prior/engine-profile/code/)) | One task, one configuration |

Preliminary, not independently reviewed: [reuse across episodes](prior/episode-reuse/), 346 predictions against 225, none wrong, 16 worlds ([code](prior/episode-reuse/code/)).

Also tried: [REGISTRY.md](REGISTRY.md).

## Working hypothesis

Starting hypothesis: requiring the globally cheapest theory keeps the engine from being incremental and compositional.

The first runs point at an earlier limit. With cost optimisation switched off ([first-valid](runs/first-valid/NOTES.md)), the engine uses 34% less CPU on Stream at the full size and solves 27 of 96 scored steps against the baseline's 25 (exact McNemar p = 0.5). On 54 of the 96 steps no run returns a theory within the budget, whether it optimises cost, keeps the previous theory or skips exhausted templates ([keep-theory](runs/keep-theory/NOTES.md)). There the limit is finding any theory, not the cheapest one. Limits: one run per budget, development seeds, ECA worlds, 60 CPU seconds and 4,096 MiB per task.

## What "the same engine" means

The system:

- returns an explicit theory in Evans's language;
- whose trace covers the sequence and satisfies the unity conditions (Defs. 11 to 16), checked by the judge, with spatial unity [as in Evans's program](judge/SPATIAL_UNITY.md), weaker than Def. 12 as written;
- reports its cost (Def. 17), without certified minimality;
- is scored by exact prediction of held-out values.

## Benchmark

Version 4, frozen: Fidelity (40 of Evans's 356 prediction tasks; at the quick size a non-regression check on easy tasks), Scale (growing ECA), Stream (step by step), Reuse (shared rule). [LAB.md](LAB.md), [bench/](bench/README.md), [judge/](judge/FORMAT.md), [SCOREBOARD.md](SCOREBOARD.md).

First row: Evans's engine at a pinned commit (`make baseline`), 20 to 300 CPU seconds and 4,096 MiB per task. The benchmark measures what is obtained in seconds and minutes, not Evans's 4-hour evaluation. For that budget we report the prediction accuracies published in ["Evaluating the Apperception Engine"](https://arxiv.org/abs/2007.05367), not re-run here: ECA 97.3%, rhythm and music 73.3%, Seek Whence 76.7%, binding 85.0%, occlusion 90.0%.

## Status

[Baseline](runs/baseline/NOTES.md), single runs, quick/full: Fidelity 28/40, 32/40; Scale rung 1, 2 (twice); Stream 16/26, 25/96; Reuse targets 12/18, 75/144. Fidelity is a regression check, not an accuracy estimate: its tasks are the 28 the engine solved in a 20-second probe and 12 it did not ([bench/README.md](bench/README.md)). Of the 32 tasks solved at the full size, 31 have a theory that satisfies spatial unity as Evans's program checks it and not Def. 12 read as directed chains ([judge/SPATIAL_UNITY.md](judge/SPATIAL_UNITY.md)). Other runs: [SCOREBOARD.md](SCOREBOARD.md); under the promotion rule none has a gain at the full size. Missing: runs on held-out seeds, other systems.

## Licence

MIT ([LICENSE](LICENSE)). Evans's engine (Apache-2.0) is fetched; [six statements](baseline/README.md#upstream-material) of it are included.

## How this work is produced

Code by AI agents (Claude Code and Codex) under my direction. Some results were re-derived or reviewed by another model (`REGISTRY.md`).
