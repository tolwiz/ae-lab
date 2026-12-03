# 05: one layout and one table for every cell

**Claim.** If the exact learner of the earlier experiments explains an ECA world with one transition table and one ring layout shared by all cells, its cheapest explanations agree on the next row far more often than when each cell chooses its own inputs.

**Predicted effect.** Stream track: agreement on the whole next row on many more of the 26 scored quick steps than the 7 of `runs/learner-stream`, and at least the baseline's 16 of 26 solved, at a CPU far below the baseline's. Scale track: the search over layouts grows with the number of cells; no prediction.

**Cheapest experiment.** In a copy of the learner under `runs/`, a coupled class: one table of the catalog for every cell, and as inputs of each cell its predecessor and its successor on one cycle through all cells, whose order is not known. Exact enumeration of the consistent pairs of table and cycle, the same delivery as `learner-stream`. Stream and Scale, quick size, budgets 1.0 and 0.5.

**Kill criterion.** Fewer than 16 of the 26 scored quick steps solved on Stream.

**Budget.** 3 hours of work; four quick runs of seconds to minutes of CPU.

Earlier evidence: `runs/learner-stream` (9 of 26 solved; right on 7 of 7 scored steps where its cheapest explanations agree on the next row, on 2 of 19 where they do not).
