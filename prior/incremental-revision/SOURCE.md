# Source

The two source reports and the second model's two records are in a private repository. Their sha256 digests, at the commits read:

- report, short cases (E23): `6b7c46fe2607dd7e2b62cd1b196ee1e3be512a5c4acec9cce8d907937deab219`
- report, 32-step histories (E24): `2a33780100fb5c75d87c8fb0dfd8f462890bf030f1460c9452a68c4d8c31a293`
- second model's record, short cases: `1a66db8b0b331f7843175c09be6e35d74e412a86827a7abd06ef9204cc95c48e`
- second model's record, 32-step histories: `0ad8e4ee0aa925b6cf72274f712a2074993f3507c5f2e43c100097a53d2ab7e3`

`evidence_short_cases.csv` and `evidence_long_histories.csv` were extracted from the per-step records of the runs: one row per case, both repetitions summed, and one row per history and repetition. The object counts of the eight control cases were not extracted. `../recount.py` recomputes the numbers in `README.md` from them.

The numbers were checked against the reports on 2026-11-30. The reports are not copied here because they refer to files and process details outside this repository.
