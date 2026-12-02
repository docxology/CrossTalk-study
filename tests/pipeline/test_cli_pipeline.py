"""Run the real command chain over a generated corpus."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from typer.testing import CliRunner

from crosstalk.cli import app
from tests.pipeline.fixtures import build_corpus

if TYPE_CHECKING:
    from pathlib import Path

RUNNER = CliRunner()


def invoke(root: Path, *arguments: str) -> object:
    result = RUNNER.invoke(app, [*arguments, "--root", str(root)])
    assert result.exit_code == 0, result.output
    return json.loads(result.stdout) if result.stdout.strip().startswith("{") else result.stdout


def test_chain_from_extraction_to_statistics(tmp_path: Path) -> None:
    root = build_corpus(tmp_path)
    assert invoke(root, "validate") == {"manifest_records": 5, "archive_complete": False}
    _ = invoke(root, "extract")
    _ = invoke(root, "analyze")
    _ = invoke(root, "linguistics")
    stats = invoke(root, "statistics")
    assert isinstance(stats, dict)
    assert stats["issues"] == 5
    assert stats["archive_complete"] is False


def test_index_and_search(tmp_path: Path) -> None:
    root = build_corpus(tmp_path)
    _ = invoke(root, "extract")
    _ = invoke(root, "analyze")
    _ = invoke(root, "linguistics")
    _ = invoke(root, "statistics")
    indexed = invoke(root, "index")
    assert isinstance(indexed, dict)
    found = RUNNER.invoke(app, ["search", "security testing", "--root", str(root), "--limit", "3"])
    assert found.exit_code == 0, found.output
    assert json.loads(found.stdout)["hits"]
