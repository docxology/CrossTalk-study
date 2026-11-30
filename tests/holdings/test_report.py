from __future__ import annotations

import csv
import io
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

from crosstalk.holdings_reconcile import reconcile_holdings
from crosstalk.holdings_report import (
    build_holdings_report,
    coverage_csv,
    coverage_svg,
    holdings_html,
    issues_csv,
)
from tests.holdings.fixtures import fixture_inputs, fixture_project

if TYPE_CHECKING:
    from pathlib import Path


def test_report_escapes_source_metadata_and_preserves_unknown_year(tmp_path: Path) -> None:
    # Given source-controlled theme text and years lacking independent evidence.
    run = reconcile_holdings(fixture_inputs(tmp_path))
    # When the HTML is rendered.
    document = holdings_html(run)
    # Then markup cannot become active content.
    assert "Modeling &lt;&amp;&gt; Simulation" in document
    assert "Modeling <&> Simulation" not in document


def test_annual_csv_and_heatmap_share_explicit_denominators(tmp_path: Path) -> None:
    # Given one explicit listed source rather than a monthly schedule.
    run = reconcile_holdings(fixture_inputs(tmp_path))
    # When annual data and its vector representation are emitted.
    rows = tuple(csv.DictReader(io.StringIO(coverage_csv(run))))
    svg = ET.fromstring(coverage_svg(run))  # noqa: S314 -- Only our generated inert SVG is parsed.
    # Then unobserved years are distinct from measured zero counts.
    assert rows[0]["independent_listing_coverage"] == "unknown"
    assert rows[0]["assertion_observations"] == "0"
    assert rows[13]["assertion_observations"] == "1"
    assert any(node.text == "NA" for node in svg.iter())
    assert int(svg.attrib["height"]) > 1000
    assert len(tuple(csv.DictReader(io.StringIO(issues_csv(run))))) == 1


def test_immutable_publication_replay_preserves_bytes_and_mtimes(tmp_path: Path) -> None:
    # Given a fully source-bound generated metadata fixture.
    fixture_project(tmp_path)
    first = build_holdings_report(tmp_path)
    before = {
        row.path: ((tmp_path / row.path).read_bytes(), (tmp_path / row.path).stat().st_mtime_ns)
        for row in first.artifacts
    }
    # When the exact report is rebuilt.
    second = build_holdings_report(tmp_path)
    # Then the same immutable bundle is reused with no replacement.
    assert second == first
    assert {
        row.path: ((tmp_path / row.path).read_bytes(), (tmp_path / row.path).stat().st_mtime_ns)
        for row in second.artifacts
    } == before
