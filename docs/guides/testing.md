# Testing

CI (`.github/workflows/tests.yml`) runs `uv sync --locked`, `uv run --locked ruff check`, `uv run --locked basedpyright`, and `uv run --locked pytest -q --cov` on the locked Python toolchain.

Run the local test checks with:

```bash
uv sync --locked
uv run --locked pytest -q --cov
```

Keep tests deterministic, offline, and based on real files or crafted temporary fixtures.
