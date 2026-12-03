# 06: keep the theory while it holds

**Claim.** On the stream track Evans's engine searches again from scratch at every step. Handing in the previous step's theory while it still explains every observation, and not searching again the templates that an earlier step of the same world exhausted, saves CPU without losing scored steps.

**Predicted effect.** Stream: at least the baseline's 16 of 26 scored quick steps solved, at a lower cumulative CPU than its 439.5 s. Fidelity: unchanged, since its tasks share no state.

**Cheapest experiment.** The baseline's wrapper, copied under `runs/`, in three variants. A, keep: if the previous theory's trace still covers every given atom and satisfies the unity conditions, checked by an interpreter written for the run, hand it in without searching; otherwise search from scratch. B, skip: always search, but skip the templates that clingo, at an earlier step of the same world, reported unsatisfiable without being interrupted. C: both. Nothing assumes cellular automata or reads the order of the objects. Stream quick at budgets 1.0 and 0.5, Fidelity quick at 1.0.

**Kill criterion.** Fewer than 16 of the 26 scored quick steps solved at budget 1.0, or no reduction of cumulative CPU.

**Budget.** 3 hours of work; about 70 minutes of CPU.

Earlier evidence: `runs/learner-stream` and `runs/shared-layout` keep state between steps with a learner of their own; this card keeps it with Evans's engine.
