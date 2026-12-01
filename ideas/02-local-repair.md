# 02: incremental revision without the minimality requirement

**Claim.** If the engine keeps a valid theory instead of the cheapest one, a new observation usually needs a check or a local repair, not a new global search; compression can be done later.

**Predicted effect.** Stream track: at least 2x less cumulative CPU at equal prefixes solved. Cost of the returned theories may go up; validity must stay at 100%.

**Cheapest experiment.** At prefix k+1 first re-judge the theory kept from prefix k (no search). If it no longer covers, search again with the old rules allowed and at most one rule added or replaced; only then fall back to the full search. Stream track, quick size.

**Kill criterion.** Fewer prefixes solved than the baseline, or cumulative CPU above 0.7x the baseline's.

**Budget.** 4 hours of work, one quick run of the stream track per variant.

Earlier evidence: E23 and E24 (exact updates gave the same answers at the same cost, in a narrower learner, with minimality kept).
