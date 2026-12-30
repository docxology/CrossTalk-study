# CrossTalk on the Page

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24297223.svg)](https://doi.org/10.5281/zenodo.24297223)

Zenodo: [10.5281/zenodo.24297224](https://doi.org/10.5281/zenodo.24297224) (edition 0.1.0) · [10.5281/zenodo.24297223](https://doi.org/10.5281/zenodo.24297223) (all editions)

Open source research tools for studying language, evidence and visual design in *CrossTalk*, the defense software engineering journal.

The published 0.1.0 study examines 281 retained issue PDFs and 9,660 physical pages. It combines source indexing, native and OCR text extraction, corpus linguistics, statistical diagnostics and page-appearance analysis. The review register contains 2,708 complete AI-assisted article appraisals. Exact article counts cover 270 retained PDFs, with 11 open original print scopes. The historical issue and article totals are unresolved.

Read the [preprint and companion data on Zenodo](https://doi.org/10.5281/zenodo.24297224), inspect the [0.1.0 source](https://github.com/docxology/CrossTalk-study/tree/v0.1.0), or use [the archived citation](publication/CrossTalk-v0.1.0-CITATION.cff) to cite the study. [CITATION.cff](CITATION.cff) describes the unreleased Python tooling.

- [Documentation](docs/README.md) covers installation, corpus research and contributions.
- [Manuscript source](docs/manuscript/README.md) contains the maintained study and bibliography.
- [Manuscript reproduction](docs/reproduction/manuscript.md) describes the verified PDF build from bundled inputs.
- [License scope](docs/license-scope.md) covers the software, manuscript, data and third-party materials.

## Testing

Run the offline test suite (ruff, basedpyright, and pytest with coverage) with:

```bash
uv sync --locked
uv run --locked ruff check
uv run --locked basedpyright
uv run --locked pytest -q --cov
```


See [CHANGELOG.md](CHANGELOG.md) for study-edition and package release history.
