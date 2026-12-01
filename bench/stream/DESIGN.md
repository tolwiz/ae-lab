# Stream and reuse: design

Purpose: measure what a robot needs and the other two tracks do not. A robot gets its observations one step at a time, and meets the same mechanisms again in new situations. Both parts use ECA worlds, where the ground truth comes from the automaton and no solver has to certify anything.

## (a) Stream

A stream is one ECA world (rule, number of cells, first row) of T steps. For every k from a first prefix length to T-1 the solver receives the task "steps 1 to k are given, predict step k+1" and returns a theory. The tasks of one stream arrive in order of k, and the solver gets a directory, empty at the start of the stream, in which it may keep whatever it learned at k for use at k+1.

- Rules are not listed anywhere: each seed draws them among the 256 elementary rules, one after the other, and keeps a rule if its world for that seed is lively, meaning that no row occurs twice within the T steps. The worlds of one seed have different rules. `python3 bench/tools/gen_eca.py pool CELLS STEPS` counts the rules that can pass: 74 for 5 cells and 10 steps, 102 for 9 cells and 16 steps.
- Each prefix is judged like any task: the theory must be valid for the prefix and predict every cell of step k+1.
- Not every step can be known. For each k the generator finds every elementary rule (all 256 are admitted) that reproduces steps 1 to k on the ring in the order of the cells, and collects the rows these rules give at step k+1. If there is one row, step k+1 is determined and the task is scored. If there are several, the task is not scored: it is neither solved nor failed, and the score records apart whether the solver returned a theory that gives one of those rows, returned no theory, or returned something else. A solver abstains by returning no theory; a solver that runs out of budget on such a step is recorded in the same way.
- Scores: the number of scored prefixes solved, and the cumulative CPU over the stream, unscored steps included. The per-prefix CPU budget is fixed, so a solver cannot buy accuracy at one step with time saved at another.
- Baseline: Evans's engine started from scratch at every prefix, ignoring the directory.
- What an incremental solver can gain: a theory that was valid at k is often still valid at k+1; checking that is far cheaper than searching again.

## (b) Reuse

A family is a set of ECA worlds that share their mechanism (the rule of the automaton) and differ in their first row. The tasks of a family arrive in a fixed order, sources first and then targets, and share one directory as in (a). Every task is an ordinary prediction task (all steps but the last are given).

- The full size follows the design proposed for experiment E11 of the registry: 12 families, each with 8 sources followed by 12 targets. The quick size has 3 families with 4 sources and 6 targets.
- Scores: the number of targets solved, and the cumulative CPU over the whole family, sources included, so that the cost of acquiring a mechanism is charged to the solver that acquires it.
- Baseline: Evans's engine on each task independently.
- What a reusing solver can gain: after the sources it holds candidate causal rules; on a target it only has to find initial conditions and the layout of the cells that make those rules cover the new sequence.

## Choices and limits

- One kind of world. ECA is the domain where Evans's engine, the generator and the judge agree without auxiliary knowledge; families of other kinds (hidden state, several object types) belong to a later version, with noise and actions.
- "Sharing a mechanism" is here the strongest possible form: the same rule in every member of a family. Families whose members share only part of their rules are not covered.
- Worlds are small (see `streams.json`, `families.json`) because the baseline must finish some of them for the comparison to mean anything.
- The promotion rule compares at equal accuracy or equal budget (LAB.md). Cumulative CPU counts timeouts at the budget.
- Held-out seeds change the first rows of the families, not their rules: the rules of the families are public. On the stream they change both the rules and the first rows.
- "Determined" is relative to a class: elementary rules on a ring whose order is known. The task file does not give the order, and a solver that admits more theories than these may see several continuations where the benchmark sees one.
- Lively worlds leave out the rules whose worlds freeze or cycle early, which are the easiest to continue.
