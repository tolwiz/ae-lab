# 04: a differentiable proposer whose output is extracted as a discrete theory

**Claim.** A relaxed, gradient-trained model can propose rule bodies that an exact check then accepts or rejects, replacing part of the discrete search.

**Predicted effect.** Scale track: 2x less CPU on the highest rung both solve, at 100% judge-valid theories. Unknown on Fidelity.

**Cheapest experiment.** Train the relaxed executor on one ECA task, extract the top candidate rules, hand them to the exact solver as the only rules allowed, and let the judge decide. Scale track, quick size, rungs 1 to 3.

**Kill criterion.** Extracted theories valid on fewer rungs than the baseline solves, or total CPU (training included) above the baseline's.

**Budget.** 8 hours of work, CPU only.

Earlier evidence: E01 (a theory fitting the training data in 261 of 340 restarts, only when clamped to the observations; exact search solved those tasks in under a second).
