# Verification — CrossTalk-study

Run the offline checks from a clean checkout named `CrossTalk-study` with
Python 3.15.2, an empty output directory and the locked dependencies available.

```sh
uv sync --locked
uv run --locked ruff check
uv run --locked basedpyright
uv run --locked pytest -q --cov
uv run --locked python scripts/z_generate_manuscript_variables.py --release
uv run --locked python .github/scripts/check_manuscript.py
```

The [test workflow](../.github/workflows/tests.yml) enforces lint, type checks
and at least 90% coverage. The [manuscript workflow](../.github/workflows/manuscript-validation.yml)
uses the standard library to verify and project the bundled inputs, check
the source and output digests in the single fresh projection receipt,
and inspect the eight resolved chapters and bibliography. Each listed
chapter must be nonempty, in order and free of unresolved variables.

The manuscript carries the published study edition. The planned software
version follows the [versioning guide](guides/versioning-and-releases.md).
The [repository standard](repository-standard.md) and [license scope](license-scope.md)
apply separately. Static checks of raw template tokens cannot validate the
resolved links or infer the study edition from the tooling version.

For PDF validation, follow the [pinned build](reproduction/manuscript.md)
in a separate clean checkout. Retain the hydration receipt, Stage 04
report, source revision and local PDF checksum. The source job alone
does not verify PDF layout or historical completeness.
