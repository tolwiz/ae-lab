# 01: acquire, transfer and revise causal mechanisms

**Claim.** Causal rules found on earlier tasks of a family can be tried first on a new task, so that only initial conditions and layout remain to be searched.

**Predicted effect.** Reuse track: at least 2x less cumulative CPU per family at equal targets solved. No effect expected on Fidelity or Scale.

**Cheapest experiment.** Keep, in the family's directory, the rules of every theory returned so far. On a new task run Evans's solver with those rules fixed and only initial conditions and permanent atoms free; fall back to the full search if that fails. Reuse track, quick size.

**Kill criterion.** Cumulative CPU not below 0.7x the baseline's on the quick families, or fewer targets solved.

**Budget.** 4 hours of work, one quick run of the reuse track per variant.

Earlier evidence: E09 (a supplied library helped, 4.63x and 8.27x), E25 (preliminary). Neither acquired the mechanisms.
