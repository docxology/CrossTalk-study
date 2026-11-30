from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from crosstalk.case_records import CaseError
from crosstalk.holdings_records import CaptureFile, HoldingsError, IssueAssertion
from crosstalk.holdings_source import (
    SourceReader,
    ToolLine,
    capture_lines,
    extract_article_entries,
    load_holdings,
    parse_jsonl,
    recheck_holdings_inputs,
)
from tests.holdings.fixtures import fixture_project, fixture_source, seal

if TYPE_CHECKING:
    from pathlib import Path


def test_capture_digest_tamper_refuses(tmp_path: Path) -> None:
    # Given an immutable observation of a real captured-text file.
    source = fixture_source(tmp_path)
    _ = (tmp_path / source.captures[0].path).write_text("changed")
    # When the original observation is read.
    with pytest.raises(HoldingsError, match="digest"):
        _ = capture_lines(source, SourceReader(tmp_path))


def test_missing_tool_lines_are_not_a_complete_capture(tmp_path: Path) -> None:
    # Given a source claiming a line that was never captured.
    source = fixture_source(tmp_path).model_copy(update={"total_tool_lines": 5})
    # When its full-page assertion is checked.
    with pytest.raises(HoldingsError, match="incomplete"):
        _ = capture_lines(source, SourceReader(tmp_path))


def test_conflicting_overlap_preserves_refusal(tmp_path: Path) -> None:
    # Given two retained tool captures disagreeing on the same numbered line.
    source = fixture_source(tmp_path)
    relative = "data/source-observations/web-tool/conflict.txt"
    raw = (tmp_path / source.captures[0].path).read_bytes().replace(b"January", b"February")
    _ = (tmp_path / relative).write_bytes(raw)
    changed = source.model_copy(
        update={
            "captures": (
                *source.captures,
                CaptureFile(path=relative, sha256=seal(raw)),
            )
        }
    )
    # When the representations are merged.
    with pytest.raises(HoldingsError, match="disagree"):
        _ = capture_lines(changed, SourceReader(tmp_path))


@pytest.mark.parametrize("path", ["../catalog.jsonl", "/etc/passwd", "data/manifest/../outside"])
def test_input_path_cannot_escape_fixed_metadata_namespace(tmp_path: Path, path: str) -> None:
    # Given an untrusted metadata path.
    reader = SourceReader(tmp_path)
    # When it crosses the input boundary.
    with pytest.raises(HoldingsError, match="namespace"):
        _ = reader.read(path)


def test_symlinked_source_is_not_admitted(tmp_path: Path) -> None:
    # Given a source slot that aliases another regular file.
    source = fixture_source(tmp_path)
    path = tmp_path / source.captures[0].path
    history = path.with_suffix(".original")
    _ = path.rename(history)
    path.symlink_to(history)
    # When the source is read.
    with pytest.raises(CaseError, match="ordinary"):
        _ = capture_lines(source, SourceReader(tmp_path))


def test_hardlinked_source_is_not_admitted(tmp_path: Path) -> None:
    # Given a source sharing storage with an independent pathname.
    source = fixture_source(tmp_path)
    path = tmp_path / source.captures[0].path
    os.link(path, path.with_suffix(".alias"))
    # When the source is read.
    with pytest.raises(CaseError, match="aliased"):
        _ = capture_lines(source, SourceReader(tmp_path))


def test_loaded_inputs_recheck_changed_catalog(tmp_path: Path) -> None:
    # Given a fully parsed and reproduced real-file fixture.
    fixture_project(tmp_path)
    inputs = load_holdings(tmp_path)
    _ = (tmp_path / "data/manifest/catalog.jsonl").write_text("changed")
    # When a consumer checks custody before publishing.
    with pytest.raises(HoldingsError, match="changed"):
        recheck_holdings_inputs(tmp_path, inputs)


def test_normalized_assertion_cannot_disagree_with_capture(tmp_path: Path) -> None:
    # Given a modified normalized label with unchanged retained source evidence.
    fixture_project(tmp_path)
    path = tmp_path / "data/manifest/historical-assertions.jsonl"
    raw = path.read_bytes().replace(b"January 2001", b"February 2001")
    _ = path.write_bytes(raw)
    # When the loader independently reproduces the source parser.
    with pytest.raises(HoldingsError, match="reproduce"):
        _ = load_holdings(tmp_path)


def test_duplicate_json_member_cannot_replace_period() -> None:
    # Given a malformed JSON boundary with competing identity fields.
    raw = b'{"assertion_id":"first","assertion_id":"second"}\n'
    # When the row is parsed.
    with pytest.raises(CaseError, match="duplicate"):
        _ = parse_jsonl(raw, IssueAssertion)


def test_multiline_article_byline_and_absent_page_are_preserved(tmp_path: Path) -> None:
    # Given a publisher index with a multiline author cell and a notice section.
    source = fixture_source(tmp_path).model_copy(
        update={
            "source_id": "article-fixture",
            "format": "article-index",
            "original_url": "http://www.stsc.hill.af.mil/CrossTalk/1995/index.html",
        }
    )
    lines = (
        *(ToolLine(line=i, text="") for i in range(26)),
        ToolLine(line=26, text="News and Updates"),
        ToolLine(line=27, text="\u30104\u2020Example notice\u3011 | Jane A.,"),
        ToolLine(line=28, text="John B. | N/D 1995"),
    )
    # When metadata rows are normalized.
    entries = extract_article_entries(source, lines)
    # Then source sections remain distinct from unknown genre and article boundaries.
    assert len(entries) == 1
    assert entries[0].byline == "Jane A., John B."
    assert entries[0].period is not None
    assert entries[0].period.months == (11, 12)
    assert entries[0].printed_page is None
    assert entries[0].genre is None
    assert entries[0].source_lines == (27, 28)
