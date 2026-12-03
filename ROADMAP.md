# Roadmap

Nothing here is implemented. These changes are planned for version 5 of the benchmark; `bench/` and `judge/` stay frozen at version 4 until then.

## Benchmark

- **Shuffled order, neutral names.** Version 4 lists the cells of an ECA world in the order of the ring, so the task file gives the layout away to a solver that meets the cells in that order. The baseline's wrapper will rename the cells to the template's `cell_1` to `cell_n` and back.
- **The ring hidden from every solver.** Evans's engine is not given the ring: it must construct the one binary relation between cells that its template declares. Version 5 keeps the ring hidden from every solver, as it is from the baseline. In version 4 a step counts as determined when the elementary rules on the known ring give one next row; version 5 recomputes "determined" without assuming the ring known, over every elementary rule and every ring through the cells.
- **Several families of worlds** in Scale and Stream, not only elementary automata, with one family kept for confirmation only.
- **Explicit abstention**, counted apart from a missing theory.

## Scoreboard

- **A label for class-specific solvers**, those that search only the class a track's generator draws from. The run `shared-layout` is one; it is run again on version 5 and enters the scoreboard then.

## Open audit findings

- The harness stops and measures a solver by reading `/proc` at intervals, and not atomically. A cgroup per task, emptied by the kernel, would make the stop a guarantee, also for a process that leaves the session.
- Scaled budgets are labelled with six significant digits, so two close scales can share a score key. The score and the kept theories are not written together, so an interrupted run can leave them out of step.
- Confirmation runs have no sandbox yet: the harness and the solver run as the same user, so nothing keeps a solver from reading the held-out seeds.
