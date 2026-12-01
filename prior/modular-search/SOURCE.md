# Source

The source report and the two review records are in a private repository. Their sha256 digests, at the commits read:

- report: `eeefa9d5fd20b81428be3ce761e8bfa7a90723bd2d655fda12409ec3af03dfef`
- second model's review, 18 composites: `5edea85f629cf9a1d820f6141d152675b5e832ca22ac7edf86a7afe50dec5c94`
- second model's review, 16 derived splits: `a32c508ccddd56e94ab9c132ec7ee6281849c62fb51ebdb120807d00e4b599cd`

`evidence_composites.csv` and `evidence_derived_splits.csv` were extracted from the run's result tables: one row per composite and per case. `../recount.py` recomputes the numbers in `README.md` from them.

The numbers were checked against the report on 2026-11-30. The report is not copied here because it refers to files and process details outside this repository.
