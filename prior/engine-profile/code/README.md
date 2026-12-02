# Code for "Profile of the original engine on one task" (E05)

`./reproduce.sh` repeats the profiling runs and prints the measurements next to the numbers cited in `../README.md` and in `../evidence.csv`. About 9 minutes. Exit status 0 when the counts (ground rules and ground atoms) match; times and memory depend on the machine and never fail the run.

Requirements: `git`, `ghc` (9.12 was used) with the packages that the original engine's modules import, Python 3 with the `clingo` package (5.8.0 was used; `PYTHON=<interpreter>` selects one), and a systemd user manager for the memory figures. Evans's engine is not stored here. The script fetches <https://github.com/RichardEvans/apperception> at commit `2d38e5a3deeded7347620628da5440dc439e9207` into `build/` (not tracked) and uses its Haskell modules, ASP files and task files unmodified; `UPSTREAM=<dir>` uses an existing checkout of that commit.

- `Generate.hs`: our entry point. It calls the original modules to write the program files of one task and one template, and stops before any solving.
- `profile_one.py`: one run. It loads those files and the original `judgement.lp`, `constraints.lp` and `costs.lp` through the clingo Python API, and times grounding, solver preparation and search; search is cancelled at 55 s.
- `run.py`: the campaign. Two original tasks (ECA rules 245 and 110, 11 cells, 14 time steps), two optimization strategies, three runs each, every run in its own systemd scope with 4 GiB of memory and a hard limit of 60 s; then, once, the three templates tried in sequence for rule 245.

What it does not regenerate. The eight rows of `../evidence.csv` on smaller tasks marked "derived" are not run: those inputs were cut from an original task file and are not stored here. The check of the returned theory by a separate replay is not included; it took 0.03 s of the cited wall time.
