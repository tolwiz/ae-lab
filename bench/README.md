# bench (frozen)

The benchmark: which tasks each track contains and how they are built. `tracks.py` is the entry point. `VERSION` holds the version of the benchmark; nothing here or in `judge/` may change without a new one, and `make check-frozen` enforces it.

| Track | Tasks | Built by |
|---|---|---|
| `fidelity` | 40 of the 356 prediction tasks of Evans's evaluation, listed in `fidelity/tasks.json` by upstream path and sha256 | `tools/fidelity.py` converts the upstream file, fetched at the pinned commit; no upstream file is stored here |
| `scale` | ECA with a growing number of cells and time steps: `scale/ladder.json` | `tools/gen_eca.py`, from the automaton |
| `stream` | ECA worlds shown one step at a time, with rules drawn by the seed: `stream/streams.json` | same; it also marks the steps that the rows given so far do not determine, which are not scored |
| `reuse` | Families of ECA worlds that share their rule: `stream/families.json` | same |

`stream/DESIGN.md` explains the last two. `budgets.json` gives the CPU seconds allowed per task for each track and size. `dev_seeds.json` holds the development seeds; the held-out seeds are outside the repository.

How the Fidelity tasks were chosen: `tools/select_fidelity.py`, seeded. It ran Evans's engine once at the quick budget on every prediction task of the four small domains and on a seeded sample of 60 ECA tasks (`fidelity/probe.json` keeps what it found: 28 of the 161 candidates solved). It then took all 28 and, as headroom, 12 unsolved ones: 4 ECA, 2 rhythm and music, 1 Seek Whence, 3 binding, 2 occlusion. No binding task was solved at that budget. The probe was run once, with an earlier version of the baseline wrapper that cut the search by wall-clock time; `baseline_solved_at_selection` in `fidelity/tasks.json` records what it found and is not a score.

Sizes: `quick` is for exploring, `full` for confirming. On Fidelity they are the same 40 tasks with different budgets.
