# Code for "Reuse across episodes" (E25)

`./reproduce.sh` re-runs the experiment and prints its counts next to the numbers cited in `../README.md`; it also compares the counts of every world with `../evidence.csv`. Python 3 only, about 10 seconds. Exit status 0 when every count matches.

- `inputs/world_NN.json`: the 16 worlds, in the order of `../evidence.csv`: two episodes of 8 steps each, as the learner sees them.
- `run.py`: the three arms (no reuse, reuse, reuse with an empty first episode) and the scoring.
- The learner is in `../../_shared/learner/`.

What it does not regenerate. The worlds are given, not drawn again: the generator is not included, so the statement that the true world is always among the consistent theories is not checked here. The two checks by a second algorithm and by a third party are not included. The cited 20.7 CPU seconds are those of the original run, which had two more control arms; the CPU time printed here is for three arms on this machine.
