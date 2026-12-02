"""The research dossier compiled from a generated corpus and its case ledger."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pymupdf
import pytest
from typer.testing import CliRunner

from crosstalk.cli import app
from crosstalk.dossier_source import render_project_dossier
from crosstalk.extract import extract_corpus
from crosstalk.models import AcquisitionError
from tests.pipeline.fixtures import build_corpus
from tests.test_case_validation import page_evidence, write_ledger

if TYPE_CHECKING:
    from pathlib import Path

RUNNER = CliRunner()


def write_manuscript(root: Path, *, ledger: bool, body: str | None = None) -> None:
    manuscript = root / "manuscript"
    manuscript.mkdir(exist_ok=True)
    config = {
        "subtitle": "Generated software fixture",
        "version": "test",
        "authors": [{"name": "Research Fixture", "orcid": "0000-0000-0000-0000"}],
        "references": [
            {
                "key": "fixture",
                "short_label": "Fixture 2026",
                "label": "Generated reference",
                "url": "https://example.org/fixture",
            }
        ],
        "methods": [
            {
                "name": name,
                "implemented": "Implemented text.",
                "planned": "Planned.",
                "validation": "None.",
            }
            for name in ("Text", "Images", "Layout")
        ],
    }
    if ledger:
        config["case_ledger"] = "manuscript/case-readings.json"
    _ = (manuscript / "dossier.json").write_text(json.dumps(config), encoding="utf-8")
    _ = (manuscript / "01_introduction.md").write_text(
        body
        or (
            "# Introduction\n\nThe catalog holds {{CATALOG_ITEMS}} items [@fixture]. "
            + "{{CATALOG_CAPTURE_STATUS}}\n\n| a | b |\n| - | - |\n| one | two |\n\n"
            + "## Pilot\n\nAccepted {{PILOT_ISSUES}} issues with {{PILOT_PAGES}} pages "
            + "and [a link](https://example.org) in **bold**. {{CURRENT_SOURCE_STATUS}}\n"
        ),
        encoding="utf-8",
    )
    if ledger:
        issue_id = json.loads((root / "data/manifest/issues.jsonl").read_text().splitlines()[0])[
            "issue_id"
        ]
        written = write_ledger(root, [page_evidence(root, issue_id, 0, "page-zero")])
        _ = (manuscript / "case-readings.json").write_bytes(written.read_bytes())


def test_dossier_hydrates_current_quantities_and_binds_sources(tmp_path: Path) -> None:
    root = build_corpus(tmp_path)
    _ = extract_corpus(root)
    write_manuscript(root, ledger=True)
    build = render_project_dossier(root, "fixture-revision")
    assert build.model_dump(mode="json")
    pdfs = sorted(root.glob("output/**/*.pdf"))
    assert pdfs
    with pymupdf.open(pdfs[0]) as document:
        text = "".join(page.get_text() for page in document)  # pyright: ignore[reportAttributeAccessIssue]
    assert "Accepted 5 issues" in text.replace("\n", " ")
    assert "{{" not in text


def test_unresolved_quantity_or_citation_is_refused(tmp_path: Path) -> None:
    root = build_corpus(tmp_path)
    _ = extract_corpus(root)
    write_manuscript(root, ledger=False, body="# Intro\n\nUnknown {{MISSING_QUANTITY}} here.\n")
    with pytest.raises(AcquisitionError, match="Unresolved manuscript quantity"):
        _ = render_project_dossier(root)
    write_manuscript(root, ledger=False, body="# Intro\n\nCited [@nobody] here.\n")
    with pytest.raises(AcquisitionError, match="Unresolved manuscript references"):
        _ = render_project_dossier(root)


def test_command_refuses_template_manuscripts(tmp_path: Path) -> None:
    (tmp_path / "manuscript").mkdir()
    _ = (tmp_path / "manuscript/80_evidence_figures.md").write_text("x", encoding="utf-8")
    result = RUNNER.invoke(app, ["dossier", "--root", str(tmp_path)])
    assert result.exit_code != 0
