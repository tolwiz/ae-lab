# Source

The source report and its plan are in a private repository. Their sha256 digests, at the commit read:

- report: `15ffcb68a5b725c89bcb7fb5da976c1797d453cbab92d51a4199fbec14b12ccf`
- plan, fixed before the run: `f2269ff0bda833f1adabc3bfbbbba8168ac473724f004cada15212663e8c2830`

`evidence.csv` was extracted from the run's score file: one row per task. `../recount.py` recomputes the numbers in `README.md` from it.

Original engine: <https://github.com/RichardEvans/apperception>, commit `2d38e5a3deeded7347620628da5440dc439e9207`, solved with clingo 5.8.3.

The numbers were checked against the report on 2026-11-30. The report is not copied here because it refers to files and process details outside this repository.
