# Changelog

All notable changes to `CrossTalk-study` are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The repository tracks
two release lines separately: the **study edition** (archived manuscript and
companion data) and the **Python package** (`crosstalk-research`).

## [Unreleased]

## [2026.12.30] (planned)

- Track unreleased Python tooling by calendar date. Retain the original study
  citation and distinguish its edition DOI from the software version.
- Check all eight manuscript sections against the bundled release inputs and
  projection receipt. Keep the repository checklist outside the manuscript.

## Study editions

### [0.1.0] - 2026-11-17

- Public study edition covering 281 retained issue PDFs and 9,660 physical
  pages, archived at Zenodo DOI `10.5281/zenodo.24297224` (concept DOI
  `10.5281/zenodo.24297223`).
- Published manuscript, companion data, and reproduction inputs for the
  longitudinal linguistic and visual analysis.

## Python package

### [0.5.0] - 2026-12-26

### Added

- Adopted the docxology public-repository standard documentation surfaces:
  guides, API reference index, verification record, compliance profile, and
  manuscript metadata.
- Added repository-standard sanity tests and an offline GitHub Actions test
  workflow.
- Declared the package license (`Apache-2.0`) in `pyproject.toml` and linked
  existing `LICENSE`/`LICENSES/` scope documents.

### Changed

- Aligned package, citation, changelog, and manuscript metadata at version
  `0.5.0`; study edition `0.1.0` remains the archived publication edition.
