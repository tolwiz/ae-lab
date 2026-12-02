# Updating one step at a time against recomputing (E23, E24)

Re-run here: `code/reproduce.sh` recomputes every count below from the stored cases (2 December 2026: all matched, also when a second model ran it from a clean clone). The cases are given: their draw and the cost filter are not repeated. The CPU times below are those of the original run; in the second model's re-run, made alongside other jobs, they were 1,178.1 s against 1,180.6 s on the short cases and 103.9 s against 102.8 s on the long histories, so the small advantage on the long histories did not repeat. Before that, a second model had re-derived the comparison from the raw records. Tables: `evidence_short_cases.csv`, `evidence_long_histories.csv`.

**Question.** If a learner keeps its state and absorbs one time step of observations at a time, does it give the same answers as recomputing from the full history, and is it cheaper?

**Setting.** Not Evans's engine. An exact learner for a narrow class of generated worlds: each object has a visible bit, an optional hidden state and a transition table reading one or two other objects. After every update both versions answer the same questions about future readings under three criteria (all consistent theories, the cheapest only, the cheapest plus one).

**Result.**
- 24 short cases, two repetitions: 16 generated histories (4 or 8 objects, 4 or 8 time steps plus resets), chosen from 40 after a cost filter had removed 12, and 8 small control cases. Of 3,288 paired answers, 3,282 are identical and certified on both sides; 6 are uncertified on both sides (a control whose resource cap was set to fail). No disagreement.
- Two new 32-step histories with 4 objects: 1,224 of 1,224, of which 900 beyond step 8.
- Cost is essentially equal: 851.5 s against 852.2 s of CPU on the short cases (0.1%) and 83.7 s against 85.0 s on the long histories (1.5% less). An update is cheaper than a rebuild, but answering dominates and is redone after every update. 34 of the 308 update attempts rebuilt the whole history anyway.
- In 33 time steps, across 22 of the 24 cases, the new readings ruled out every previously cheapest theory; the two versions agreed after each.

**Limits.** Both versions share the inference code, so this checks the update path and not the answers against an independent truth. Small worlds (at most 8 objects; 32 steps only with 4 objects), development samples, controls included in the totals.
