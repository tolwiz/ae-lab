# baseline

Evans's Apperception Engine, run under the judge. The engine is fetched, not stored here; the one piece of upstream text kept in this folder is listed under [Upstream material](#upstream-material).

- `fetch.sh` clones <https://github.com/RichardEvans/apperception> at commit `2d38e5a3deeded7347620628da5440dc439e9207` into `upstream/`, builds its `solve` executable and installs clingo 5.8.0 in a private environment under `build/`. Upstream's package file declares the licence Apache-2.0 (`code/LICENSE`).
- `aelab-baseline.cabal` builds the upstream sources as they are. It differs from upstream's own build file only in leaving out libraries that `solve` does not import (music libraries and `split`), which do not build with a current compiler.
- `driver/EcaN.hs` is ours: upstream's `solve eca` fixes the number of cells at 11, and this entry point calls the same upstream template constructor with any number of cells and iterates over templates as upstream does.
- `run_task.py TASK THEORY BUDGET` runs the engine on one task. Fidelity tasks are run from the original upstream file with `solve`; generated ECA tasks are written in the upstream input format and run with the driver. `clingo_shim.py` stands in for `clingo` so that the engine's fixed four-hour limit per template becomes the time left in the budget; when the budget ends, the best theory found so far is taken, as the engine does at its own limit.
- `export.py` turns the engine's answer set into a theory file for the judge. It reads the answer set only: types, objects, initial atoms, rules, and the constraints as they appear in the answer's incompossibility relation. The engine can put the same rule in two of its rule slots; the theory handed in has each rule once, its cost counts it once as the judge does, and its `note` says how many were left out.

What the baseline is not: it does not use upstream's result printer or its own correctness report; validity and predictions are decided by the judge alone. On Fidelity the engine reads the original upstream file, which also holds the values to predict, marked `hidden`. Upstream's program uses them only to derive its own `correct` flag: they appear in no constraint and no cost of the search. The task file that the harness gives to a solver does not contain them. The fixed spatial facts that upstream charges to the theory in some domains are background here, so costs differ from upstream's by a constant per task.

`make baseline` reproduces the baseline rows of the scoreboard (quick size).

## Upstream material

`run_task.py` holds six ASP statements written by Richard Evans (`UPSTREAM_ECA_STATEMENTS`): the two concept declarations, the two integrity constraints, the incompossibility rule and the exclusion marker that every upstream ECA input file ends with. A generated ECA task needs them to be an input the engine accepts.

- Origin: <https://github.com/RichardEvans/apperception>, commit `2d38e5a3deeded7347620628da5440dc439e9207`, `code/ECA.hs` lines 189-212 (the function that writes the input files); the same text is in `data/eca/retrodict_245_b5_t14.lp` lines 198-221 and in the other files of `data/eca/`.
- Changes: comments left out and each statement written on one line.
- Licence: Apache License 2.0, as declared by upstream's `code/solve.cabal` and `code/LICENSE`. A copy is in [`LICENSE-APACHE-2.0`](LICENSE-APACHE-2.0). Upstream has no `NOTICE` file and no copyright line; the author named in its package file is Richard Evans.

Everything else in this folder is ours and under the licence of this repository. `driver/EcaN.hs` calls upstream's functions by name, and `aelab-baseline.cabal` lists the upstream modules to build, as upstream's own package file does.
