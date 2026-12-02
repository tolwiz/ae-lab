# prior

Experiments run before the benchmark existed. Each folder has a short `README.md` (question, result, limits), `SOURCE.md` (digests of the source reports, which are not public) and one or more `evidence*.csv`: the per-case counts behind the result, extracted from the raw result files of the run.

`python3 recount.py` recomputes every headline number in these folders from the tables and fails on any mismatch. It does not re-run an experiment.

Three folders also have `code/`: the minimal program, its inputs and a `reproduce.sh` that re-runs the experiment and prints its counts next to the cited ones.

| Folder | `code/reproduce.sh` recomputes | Given, not regenerated |
|---|---|---|
| [`episode-reuse`](episode-reuse/code/) | every count of the three arms, from the 16 stored worlds | the worlds; the two outside checks |
| [`incremental-revision`](incremental-revision/code/) | every paired-answer count, from the 26 stored cases | the cases, their draw and the cost filter; the cited CPU times |
| [`engine-profile`](engine-profile/code/) | ground rules and atoms of the two original tasks; times and memory are printed, and depend on the machine | the eight rows on derived inputs; the separate replay |

The learner that the first two share is in `_shared/learner/`. `determinacy-check` and `modular-search` have tables and reports only: they were not re-run for this repository.
