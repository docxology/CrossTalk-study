# Verification — CrossTalk-study

Run these checks from a clean checkout:

```bash
uv sync --locked
uv run --locked pytest -q --cov
```

| Surface | Verified by |
| --- | --- |
| Tests | CI (`.github/workflows/tests.yml`) runs `uv sync --locked`, `uv run --locked ruff check`, `uv run --locked basedpyright`, and `uv run --locked pytest -q --cov` on the locked Python toolchain. |
| Repository standard | `scripts/check_compliance.py --root .` from the docxology public repository standard tooling |
| Manuscript sources | every section listed in `docs/manuscript/config.yaml` exists, is non-empty, and contains no unresolved placeholders |
| Versioning | version `0.5.0` is aligned across `pyproject.toml`, `CITATION.cff`, `CHANGELOG.md`, and package metadata where present |

## Expected results

All commands above pass from a clean checkout. Record exact command output when
changing results, figures, or manuscript claims.
