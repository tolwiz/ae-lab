# A determinacy check on the original engine's predictions (E22)

Reported, not re-run here. Not reviewed by a second model. Per-task counts: `evidence.csv`.

**Question.** For one task Evans's engine returns one theory: the cheapest it found in the templates it searched. When several theories of that lowest cost disagree about the future, is it safer to predict only where they all agree?

**Setting.** The original engine's search code, called through a small driver, on 14 small generated tasks (12 from one family, 2 controls) with the rule templates supplied; 138 predictions of readings after the end of the sequence. "Lowest cost" is proved within those templates.

**Result.** Original engine: 134 correct, 4 wrong. With the check: 117 predictions made, 115 correct, 2 wrong, 21 withheld, of which 2 would have been wrong and 19 correct. CPU 21.9 s against 96.5 s (4.4x). The rule fixed before the run used a wider check, theories up to one cost unit above the lowest: same counts, 208.1 s (9.5x in total; median per-task ratio 4.56).

**Limits.** The 4 errors of the original are on 2 tasks, and the 2 that remain are on one task where every theory within the margin is wrong in the same way. Tasks come from my own generator and were chosen knowing saved results on it; one was used while developing the check (without it: 128 and 4 against 113, 2 and 17 withheld). Counts are descriptive: tasks of one family are not independent. Which tied theory the original returns depends on the solver's search order.
