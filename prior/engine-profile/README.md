# Profile of the original engine on one task (E05)

Re-run here: `code/reproduce.sh` repeats the profiling runs of the two original tasks (2 December 2026: ground rules and atoms matched in all four configurations, also when a second model ran it from a clean clone). The times below are the original measurement; the re-run is in the note after the result. The original report records no review by a second model. Medians per configuration: `evidence.csv`.

**Question.** Where does Evans's engine spend its time and memory on one of its own cellular-automaton tasks?

**Setting.** The upstream task `retrodict_245_b5_t14.lp` (ECA rule 245, 11 cells, 14 time steps). The full upstream build failed on this machine, so a 47-line entry point compiled the unmodified upstream modules that generate the program and decode the answer; the unmodified upstream ASP files ran in clingo 5.8.0. One solver thread, three fresh runs per configuration, search cancelled at 55 s, hard limit 60 s.

**Result** (medians of three runs, at the first template that has a solution, with clingo's unsatisfiable-core optimization strategy): 10.57 s wall time, of which 7.86 s in grounding and solver preparation and 1.59 s in search; 2,293,951 ground rules and 1,506,435 atoms; 816 MiB peak memory as charged to the control group, cache included.

**Re-run** (2 December 2026, by a second model with `code/`, AMD Ryzen 5 2600, the same configuration three times with nothing else running): median 12.32 s wall time, of which 9.92 s in grounding and solver preparation and 1.55 s in search; the same 2,293,951 ground rules and 1,506,435 atoms, and the optimum in all three runs; 845 MiB peak. The same runs made while other jobs were running took 16.45 s. The 10.57 s above stays as the original measurement.

**Limits.** One task and one template: the three templates tried in sequence took 15.48 s together, and the optimum is the optimum of that template. The bottleneck depends on the configuration: with clingo's default strategy none of three runs finished before the cut-off and the time went to search. Rule 110 at the same size finished under neither strategy. An adapter around the original components, not the upstream binary.
