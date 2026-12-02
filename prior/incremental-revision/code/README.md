# Code for "Updating one step at a time against recomputing" (E23, E24)

`./reproduce.sh` re-runs both experiments and prints their counts next to the numbers cited in `../README.md`; it also compares the counts of every case with the two evidence tables. Python 3 only. About 30 minutes of CPU, one case at a time; `JOBS=4 ./reproduce.sh` runs four cases at a time and does not change the counts. `./reproduce.sh --only long` runs the two 32-step histories alone (about 3 minutes of CPU). Exit status 0 when every count matches.

- `short_cases/case_NN.json` (24, E23) and `long_histories/history_N.json` (2, E24), in the order of the evidence tables. A case file holds the starting input with its questions, the events that follow (one time step or one reset each) and, for one control, a resource cap set to fail.
- `worker.py`: one arm on one case. `updating` keeps one session and absorbs one event at a time; `rebuilding` builds a new learner on the whole history after every event.
- `session.py`: the session that the updating arm uses. It decides on which committed history an answer is computed and when a new history becomes visible; the inference itself is the learner's.
- `run.py`: runs both arms twice per case, pairs their answers and counts.
- The learner is in `../../_shared/learner/`.

What it does not regenerate. The cases are given: the generator, the draw of 40 histories and the cost filter that removed 12 of them are not included. CPU seconds are measured on this machine and printed next to the cited ones; only the counts decide the exit status.
