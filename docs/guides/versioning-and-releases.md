# Versioning and releases

The development version of `crosstalk-research` is `2026.12.30`. Keep
`pyproject.toml`, `src/crosstalk/__init__.py`, the root [software citation](../../CITATION.cff),
`codemeta.json` and the newest numbered package heading in
[CHANGELOG.md](../../CHANGELOG.md) aligned. Use `YYYY.MM.DD` and an optional
positive `.N` for a same-day revision. Python packaging normalizes leading
zeroes in `uv.lock`. A planned heading identifies unreleased work.

The [published study](https://doi.org/10.5281/zenodo.24297224) is edition
`0.1.0`, published 2026-11-17. Its [citation](../../publication/CrossTalk-v0.1.0-CITATION.cff)
is an exact copy from tag `v0.1.0`. The [concept DOI](https://doi.org/10.5281/zenodo.24297223)
covers the study series. Neither DOI identifies a tooling release. Retain the
[edition manifest](../reproduction/template-render-inputs-v0.1.0.csv), build kit,
snapshot date and manuscript version when updating software.

Before releasing software, refresh the lock and derived docs, run the
[checks](../verification.md), date the matching released heading, update
citation metadata and add release notes under `docs/releases/`. Tag only
with maintainer authorization. Never move or delete tags or minted DOIs.
