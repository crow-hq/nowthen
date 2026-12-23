# Provenance records

The files in this directory are kept exactly as they were written while NowThen 1.0 was prepared, so
that their SHA-256 digests can be checked (`pytest tests/test_release_integrity.py`). They are in
Italian and refer to the release by its internal development name, `v3.10`.

| File | Content |
|---|---|
| `PREREG-V310-PRODUCTION.md`, `.sha256` | Pre-registration: protocol, reference baselines and acceptance criteria, frozen before the data were downloaded. |
| `EMENDAMENTO-V310.md` | The changes from the previous held-out split (v3.9) that this split introduced. |
| `FREEZE-V310-CODE.sha256` | Digests of the code frozen before the download. |
| `FREEZE-V310-HELDOUT.sha256` | Digests of the code, manifests and corpora after the build (362 files). |
| `BUILD-DETERMINISM-V310-HELDOUT.log` | Tree digests of two independent builds of each corpus. |
| `tests/test_v310_heldout_builds.py` | The original test suite, superseded by `tests/`. |

The manifests list paths relative to the repository root at the time of the freeze; files that have
since moved here are mapped back by the test suite. An English account of these documents is in
[`docs/construction.md`](../../docs/construction.md) and [`docs/baselines.md`](../../docs/baselines.md).
