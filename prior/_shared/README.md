# Shared code

Code used by more than one folder of `prior/`.

`learner/` is the exact learner of `../incremental-revision` and `../episode-reuse`. It is not Evans's engine. It handles a narrow class of generated worlds: every object shows one visible bit, may keep a hidden state, and follows a transition table that reads one or two other objects. Given the declared class and the observed episodes it keeps every explanation consistent with the evidence, and answers a question about a future reading under three criteria: every consistent explanation agrees (`L`), the cheapest ones agree (`O0`), the cheapest plus one agree (`O1`). Pure Python 3, no dependency. `learner/__init__.py` lists the modules.

An input is a JSON object: `B` (for each object, the objects it may read), `levels` (allowed pairs of state size and number of inputs), `A` and `b` (which objects can be set from outside, and how many at once), `reset`, `x1`, `x2` (extensions, off in the generated worlds), `episodes` (a start vector and, per step, the actions `a` and the readings `r`) and `queries`.
