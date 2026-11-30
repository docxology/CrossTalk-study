"""Small explicitly synthetic metadata fixtures; no managed context or journal claim."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from crosstalk.catalog import CatalogIssue
from crosstalk.holdings_records import (
    CaptureFile,
    CatalogObservation,
    HoldingsInputs,
    SourceObservation,
)
from crosstalk.holdings_source import SourceReader, capture_lines, extract_assertions

if TYPE_CHECKING:
    from pathlib import Path

    from pydantic import BaseModel


def seal(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def rows(path: Path, records: tuple[BaseModel, ...]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text("".join(row.model_dump_json() + "\n" for row in records))


def fixture_source(root: Path) -> SourceObservation:
    captured = (
        "https://web.archive.org/web/20171218072610/http://www.crosstalkonline.org:80/back-issues/"
    )
    lines = (
        "The Wayback Machine - " + captured,
        "### January 2001",
        "",
        "Modeling <&> Simulation",
    )
    raw = ("\n".join(f"L{index}: {text}" for index, text in enumerate(lines)) + "\n").encode()
    relative = "data/source-observations/web-tool/fixture.txt"
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_bytes(raw)
    return SourceObservation(
        source_id="fixture",
        original_url="http://www.crosstalkonline.org/back-issues/",
        capture_url=captured,
        observed_at=datetime(2026, 11, 6, tzinfo=UTC),
        captures=(CaptureFile(path=relative, sha256=seal(raw)),),
        total_tool_lines=len(lines),
        format="online-back-issues",
    )


def fixture_inputs(root: Path) -> HoldingsInputs:
    source = fixture_source(root)
    assertions = extract_assertions(source, capture_lines(source, SourceReader(root)))
    catalog = CatalogObservation(
        issue_id="ct-fixture",
        title="CrossTalk / January 2001",
        issued_metadata="2001-01",
        landing_url="https://calhoun.nps.edu/entities/publication/fixture",
    )
    return HoldingsInputs(assertions=assertions, catalog=(catalog,), sources=(source,))


def fixture_project(root: Path) -> None:
    inputs = fixture_inputs(root)
    prefix = root / "data/manifest"
    rows(prefix / "historical-source-observations.jsonl", inputs.sources)
    rows(prefix / "historical-assertions.jsonl", inputs.assertions)
    rows(prefix / "historical-article-index.jsonl", ())
    rows(prefix / "historical-decisions.jsonl", ())
    rows(
        prefix / "catalog.jsonl",
        (
            CatalogIssue(
                issue_id="ct-fixture",
                item_id="fixture",
                title="CrossTalk / January 2001",
                issued_metadata="2001-01",
                landing_url=inputs.catalog[0].landing_url,
                raw_context="Synthetic software fixture",
                source_snapshot_sha256="0" * 64,
                flags=(),
            ),
        ),
    )
