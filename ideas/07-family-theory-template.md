# 07. Reuse whole theories and successful Evans templates within a family

**Claim.** Earlier tasks can reduce the cost of induction when a whole theory still covers the observations or its search template admits a new explanation.

**Method.** In discovery order, replay the family's complete theories against every given atom. Return the first match. Otherwise run the family's previously successful Evans templates on the new observations. Give those templates up to half of the remaining search CPU, divided among them. If none yields a theory, run the ordinary engine with the remaining budget. Learn from returned theories without prediction feedback.

**Predicted effect.** On Reuse quick, retain at least the baseline's 12 of 18 targets with lower cumulative CPU, counting sources and timeouts. Fidelity has a fresh state for each task.

**Cheapest experiment.** Reuse quick at 20 and 10 CPU seconds per task, Fidelity quick at 20. The transfer uses typed rules, observations and template programs. It derives no relation from the order of object declarations.

**Kill criterion.** Fewer than 12 of 18 targets, or cumulative CPU at least the baseline's, on Reuse quick at 20 seconds per task.

**Budget.** Three hours of work. The three quick tracks allow at most 1,700 solver CPU seconds in total.

**Reproduction.** Run `AELAB_BASELINE_DIR=/absolute/path/to/installed/baseline runs/family-theory-template/reproduce.sh` from the worktree. The script mounts those assets read-only. Reuse uses the baseline input adapter with canonical serialization. Fidelity inputs are rendered from the public task JSON for the ordinary Evans drivers. The note on each returned theory identifies its search step.
