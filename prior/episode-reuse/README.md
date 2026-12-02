# Reuse across episodes (E25), preliminary

**Preliminary.** Re-run here: `code/reproduce.sh` recomputes every count below from the 16 stored worlds (2 December 2026: all matched, also when a second model ran it from a clean clone). The worlds are given, not drawn again. What had been checked before: a second algorithm by the same author agrees on every answer under the all-theories criterion, and a third party checked the 28 no-reuse answers of one world. No independent review of the raw data. Per-world counts: `evidence.csv`.

**Question.** A world is reset to a new state and keeps its mechanisms. Does carrying over the hypotheses that survived the first episode let the learner predict more in the second?

**Setting.** Not Evans's engine: the narrow learner of `../incremental-revision`. 16 generated worlds with 4 objects, two episodes of 8 steps. 448 prediction opportunities per arm (28 next-step readings in each world). A prediction is made only when every theory consistent with the evidence gives the same value; the generator's true world is always among them, so such a prediction cannot be wrong.

**Result.** Without reuse 225 predictions are made, with reuse 346, all correct; the rest stay undetermined (223 and 102). Reuse resolves 121 of the 223, between 4 and 13 in each of the 16 worlds. A control that carries over an empty first episode equals no reuse (225).

**Limits.** 4 objects, one-step predictions, one repetition, development worlds, one inference engine for all arms. If only the cheapest theories must agree, both arms make errors: 24 without reuse, 11 with. The whole run took 20.7 CPU seconds, so cost is not a finding.
