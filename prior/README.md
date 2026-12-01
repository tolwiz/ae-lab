# prior

Experiments run before the benchmark existed. Each folder has a ten-line `README.md` (question, result, limits), `SOURCE.md` (digests of the source reports, which are not public) and one or more `evidence*.csv`: the per-case counts behind the result, extracted from the raw result files of the run.

`python3 recount.py` recomputes every headline number in these folders from the tables and fails on any mismatch. It does not re-run an experiment. No experiment here was re-run for this repository.
