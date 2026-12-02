"""An exact learner for a narrow class of generated worlds.

A world has a fixed set of objects. Each object shows one visible bit, may keep a hidden state,
and follows a transition table that reads one or two other objects. Given the declared class of
tables and the observed episodes, the learner keeps every explanation consistent with the
evidence and answers questions about future readings under three criteria:

  L    every consistent explanation must give the same value;
  O0   only the explanations of the lowest structural cost must agree;
  O1   those of the lowest cost plus one must agree.

An answer is `determined` (with one replayed witness), `ambiguous` (with two witnesses that
disagree), `refuted` (no explanation is consistent with the evidence) or `unresolved` (a declared
resource limit was reached).

Modules: `model` (the class of worlds and the parsed input), `replay` (an independent
interpreter that replays every witness), `intake` (input validation), `joint` (exhaustive
reference engine, used when the evidence does not factorize per object), `factorized` (per-object
supports and query cones) and `factorized2` (the engine used in the experiments: exact answers
for O0 and O1 by weighted set cover).
"""
