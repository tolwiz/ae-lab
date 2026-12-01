# Registry

One line per entry, past and future. E01 to E30 are the entries of my register before the benchmark existed: experiments on separate samples (some reuse an earlier one's cases: E04 those of E03, E29 those of E27), two proposals that were never run (E10, E11) and one run that stopped before doing any work (E21). The results are not comparable with each other. Runs on the benchmark are appended at the end.

E12 to E21 and E23 to E25 do not use Evans's engine. They use an exact learner for a narrow class of generated worlds (each object has a visible bit, an optional hidden state and a transition table), called "the learner" below; "the baseline" there is an ASP encoding of the same problem.

"Check" says who verified the result besides the run that produced it: *second model* (a different model re-derived or reviewed it, or ran it), *author* (only the producing run's own checks), *n/a* (nothing was run). It is taken from the reports and review records I opened; where a later document reports a review I did not open, the entry says "reported".

## Before the benchmark

| Id | Idea | Result | Why it lived or died | Check |
|---|---|---|---|---|
| E01 | Learn rules by gradient descent on a relaxed executor, then extract a discrete theory | A theory that fits the training data in 261 of 340 restarts, with a variant clamped to the observations chosen in calibration (the free-running form did not meet the criterion). Fitting is not identifying the generator. Exact search solved every task in at most 0.155 s | Parked: no advantage over exact search at this size, on development tasks | author |
| E02 | Check that a patched HVM3 runtime gives correct results on tiny superposed searches | All 20 retained outputs verified; 21 launches, the first invalidated by an infrastructure fault | A sanity check on tiny cases; says nothing about the engine | second model |
| E03 | Alternative search backends (HVM superposition, CUDD decision diagrams) against clingo on a one-object fragment, seven tasks, three runs each | clingo completed 21 of 21 runs in each of two configurations, CUDD 18 of 21, HVM 9 of 21; CUDD was the fastest on one task | Died: no practical advantage over clingo overall | second model (reported) |
| E04 | Does HVM's sharing of superposed computations pay, on one case of E03? | With the cost bound just below the optimum, the shared version needed 2.31x the interactions and 2.15x the cached worker time of the unshared control | Died: negative for this case and representation; on a second case the control ran out of memory before any comparison | second model (reported) |
| E05 | Profile the original engine on one ECA task, through an adapter, at one template | 7.86 s of 10.57 s wall time in grounding and solver preparation, with a non-default solver strategy | Shown: [prior/engine-profile](prior/engine-profile/). The bottleneck depends on the configuration | author |
| E06 | Evaluate relations on demand instead of grounding everything first | About 46x the wall time of the original program (with an optimized solver strategy, fixed template) on ECA rule 245 with 5 objects; largest size completed 5 objects against 17, on the grid tried | Died for this implementation: less grounding and memory, but too much propagation lost | author |
| E07 | Can a new world's causal effects be identified well enough to test a mechanism library? | On one test world with 8 objects, 18 of 21 changed effects were identified, below the 90% set in advance | Stopped as uninformative: the worlds were too ambiguous to test the idea | second model (reported) |
| E08 | The same with 719 more readings over six worlds | The independent reference identified 15 of 17 changed effects on one test world with 8 objects, again below 90%; no learner was then run on it | Stopped as uninformative | second model |
| E09 | Speed of applying a hand-supplied mechanism library | Median wall-time ratios of 4.63x with 8 objects and 8.27x with 16, three worlds per size, below the 10x set in advance. The comparison changes supplied knowledge, representation and solver settings together | Parked: a benefit of a library that was given, not learned | author (timings) |
| E10 | Train a compact distribution over programs by gradients and compare it with the exact posterior | Proposed, not run | Deferred in favour of E11 | n/a |
| E11 | Acquire mechanisms on source tasks, then transfer and revise them on target tasks | Proposed, not run | To be taken up by the Stream and reuse track | n/a |
| E12 | First correctness pilot: two ASP encodings and an enumerative reference for the learner | With 4 and 8 objects both ASP encodings answered 24 of 24 questions; the enumerative reference answered 6 of 24 and reached its limit on the other 18 | The enumerative method stayed only as a correctness reference and fallback; a factorized method followed | author |
| E13 | Factorized learner, with an interface for incremental updates | Agreed with independent solvers on 108 of 108 development rows and 180 of 180 fresh rows on fixed histories. An independent audit rejected the incremental interface as a whole | Fixed-history inference lived; a serialized use of the update path was tested in E23 | second model |
| E14 | First timing comparison of the learner with the baseline, one world per family | 216 jobs, no incorrect answer. CPU 2.79 s against 2.24 s and 2.26 s against 2.24 s on the two uncoupled worlds; on the coupled world the learner answered 0 of 36 rows, the baseline 36 of 36 | No speed advantage, and no answers on the coupled world | second model (reported) |
| E15 | Does the learner pay off when several questions are asked about one history? | Two fixed histories with 4 objects, 144 of 144 rows verified; with nine questions its CPU was lower than the baseline's by 34.3 ms and 24.4 ms (25% and 18%) | A small gain on two histories; followed up in E16 and E17 | second model (reported) |
| E16 | Is that gain larger when the answers are ambiguous? | Two selected histories, 144 of 144 rows verified; gain of 28.5 to 37.5 ms on mostly ambiguous question sets, 22.2 to 26.6 ms on determined ones | A small effect on two hand-picked histories, two repetitions; the planned selection among six new worlds found none eligible | author |
| E17 | Does the gain change with the number of objects? | 24 jobs, 216 of 216 rows verified; median saving 23.0 ms with 4 objects, 48.7 ms with 8 | Tens of milliseconds at both sizes; three histories per size, and two sizes do not show a trend | author |
| E18 | Rehearsals of a three-way correctness check of the learner on 40 histories | 36, 39 and 38 of 40 histories fully verified in three rehearsals on different development sets | Never complete; followed by the retry rule of E19 | second model |
| E19 | Retry rule for reference answers that run out of time | On a new development set, 351 of 351 labels on the 39 admitted histories; the 40th was not admitted after its reference process was killed at its CPU limit | Adopted for E20 | second model |
| E20 | Formal run of the 40-history correctness check | 39 of 40 histories passed; 360 of 360 independent labels, 357 of 360 answers verified, no disagreement. The 3 missing answers are abstentions at a 5 CPU-second query limit, all on one history | Incomplete: the criterion fixed in advance required all 40 | second model |
| E21 | A second, larger correctness suite | Not executed: the run stopped while loading its manifest, before any worker started (0 of 13 groups, 0 of 2,997 tasks) | Died on a path error in the run package; it was not repeated | second model |
| E22 | Predict only where all lowest-cost theories of the original engine agree | Original: 134 correct, 4 wrong of 138. With the check: 115 correct, 2 wrong, 21 withheld. 4.4x the CPU, 9.5x with the wider check fixed in advance | Shown: [prior/determinacy-check](prior/determinacy-check/). 14 small tasks, errors on 2 of them | author |
| E23 | Update one time step at a time instead of recomputing, 24 short cases | 3,282 of 3,288 paired answers identical and certified, 6 uncertified on both sides; CPU 851.5 s against 852.2 s | Shown: [prior/incremental-revision](prior/incremental-revision/). Same answers, same cost | second model |
| E24 | The same on two 32-step histories with 4 objects | 1,224 of 1,224 identical and certified; CPU 83.7 s against 85.0 s | Shown with E23. Same answers, 1.5% less CPU | second model |
| E25 | Carry the surviving hypotheses from one episode to the next, 16 worlds with 4 objects | Predicting only when every consistent theory agrees: 346 of 448 opportunities with reuse, 225 without, none wrong | Preliminary: [prior/episode-reuse](prior/episode-reuse/). One repetition; the raw data have not been independently reviewed | author, plus a spot check |
| E26 | Set up the whole-input comparison and the link that joins two worlds | Without a link the smallest composite has no solution (spatial unity fails). A link supplied from outside at every step adds no cost in the original objective, for the unions checked | The setup for E27 | second model |
| E27 | Solve two parts separately and join them, against searching the whole input, on 18 composites | 188 of 188 joined theories pass the original program's check with the supplied link; a cheaper whole-input theory was found for 15 of 18; the whole-input search timed out on all 18 | Shown: [prior/modular-search](prior/modular-search/). Accepted but usually not cheapest; no certified minimum | second model |
| E28 | The same with splits derived from known cheapest theories, 16 cases from four worlds | Same cost and same answers in all 16 | Weak evidence: the splits need the answer in advance and all are trivial | second model |
| E29 | Do the joined theories of E27 survive ten more time steps as well as whole-input ones? | 206 theory entries (82 distinct structures) on 18 pairs pass the original program's check on all ten added steps; the 11 primary pairs are 11 ties | Undecided: none of the 11 pairs could tell the two apart (each theory has one trace and the worlds repeat every three steps) | second model |
| E30 | Compare the answers on shortened sequences | Timed out on all three pairs (six attempts on four reduced inputs); no optimum certified, the modular side never ran | Stopped as uninformative | second model |

## Architecture investigations (design studies, no experiment run)

| Id | Question | Decision |
|---|---|---|
| A01 | Build a demand-driven search designed around HVM? | Not implemented: the reuse opportunities analysed are also available to a conventional solver with memoization. Other architectures were left open |
| A02 | Rewrite the original engine on HVM or CUDD? | Profile the original first (done in E05); a rewrite was deferred |
| A03 | Can symbolic apperception scale by exploiting structure? | A conditional go-ahead for one small experiment (E06, negative for that implementation) |
| A04 | Would a reusable library of causal mechanisms change the cost of induction? | One bounded test (E07 to E09): they measure applying supplied laws, not acquiring them |
| A06 | Which direction next? | Acquiring, transferring and revising mechanisms, kept symbolic, with alternatives retained; E11 is the proposed experiment |

## On the benchmark

| Id | Idea | Result | Why it lived or died |
|---|---|---|---|
| baseline | Evans's engine, unchanged, under the judge | See [SCOREBOARD.md](SCOREBOARD.md) | The reference row: every run is compared with it at the same budget |
