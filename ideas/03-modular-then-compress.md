# 03: modular solving followed by a global compression pass

**Claim.** Solving parts of the input separately and joining them gives a valid theory quickly; a bounded global pass can then lower its cost, without needing the global optimum.

**Predicted effect.** Scale track: one rung more than the baseline at the same budget. Costs above the baseline's on the rungs both solve.

**Cheapest experiment.** Split the cells of an ECA task into two blocks that overlap by one cell, solve each block, join the rules, validate with the judge; then give the joined theory to the whole-input search as a starting point with a short time limit. Scale track, quick size.

**Kill criterion.** No rung gained over the baseline on quick, or any joined theory rejected by the judge.

**Budget.** 6 hours of work, two quick runs of the scale track.

Earlier evidence: E27 (joined theories were accepted by Evans's program but were not the cheapest on 15 of 18 composites; no time comparison was possible).
