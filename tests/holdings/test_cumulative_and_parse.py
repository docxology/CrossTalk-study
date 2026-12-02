"""Generated publisher-tool captures exercise cumulative-index and article-row parsing."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from crosstalk.holdings_cumulative import (
    SOURCE_URL,
    parse_cumulative_capture,
    read_cumulative_capture,
)
from crosstalk.holdings_parse import (
    ToolLine,
    clean_links,
    extract_article_entries,
    extract_assertions,
)
from crosstalk.holdings_records import CaptureFile, HoldingsError, SourceObservation

if TYPE_CHECKING:
    from pathlib import Path

LABELS = (
    "January 1992",
    "April/May 1993",
    "June/July 1993",
    "September 1993",
    "December 1993",
    "Special 1994",
    "March 1994",
)


def capture_text(*, wrapped: int = 60, count: int = 194) -> str:
    """326 numbered lines: header, history, categories and generated dated entries."""
    lines = [f"Generated header line {n}" for n in range(26)]
    lines[1] = "Capture of " + SOURCE_URL
    lines += [f"Generated history sentence {n}" for n in range(4)]
    body: list[str] = []
    for number in range(count):
        if number % 50 == 0:
            body.append(f"Generated category {number // 50}")
        label = LABELS[number % len(LABELS)]
        title, author = f"Generated title {number}", f"Author {number} Name"
        if number < wrapped:
            body.append(f"  Wrapped front of {title}")
            body.append(f"  continued ....... {author} {label}")
        else:
            body.append(f"  {title} ....... {author} {label}")
    body += [""] * (295 - len(body))
    lines += body
    lines.append("Generated trailing line")
    assert len(lines) == 326
    return "\n".join(f"L{index}: {text}" for index, text in enumerate(lines)) + "\n"


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def test_cumulative_capture_keeps_every_listed_entry_unreviewed() -> None:
    text = capture_text()
    index = parse_cumulative_capture(text.encode(), digest(text))
    assert len(index.entries) == 194
    assert index.unique_article_count is None
    assert not index.article_census_complete
    wrapped = index.entries[0]
    assert len(wrapped.source_lines) == 2
    assert wrapped.title == "Wrapped front of Generated title 0 continued"
    assert wrapped.byline == "Author 0 Name"
    assert wrapped.boundary_status == "publisher-listed-entry-unreviewed"
    special = next(row for row in index.entries if row.issued_label == "Special 1994")
    assert special.period.kind == "special"
    assert "source-special-label-no-month" in special.normalization_notes
    assert sum(len(row.supporting_entry_ids) for row in index.period_supports) == 194
    assert (
        index.history_text_sha256
        == hashlib.sha256(
            "\n".join(f"Generated history sentence {n}" for n in range(4)).encode()
        ).hexdigest()
    )


def test_cumulative_capture_read_is_bounded_and_digest_bound(tmp_path: Path) -> None:
    text = capture_text()
    path = tmp_path / "capture.txt"
    _ = path.write_text(text, encoding="utf-8")
    assert len(read_cumulative_capture(path, digest(text)).entries) == 194
    with pytest.raises(HoldingsError, match="independently supplied digest"):
        _ = read_cumulative_capture(path, "0" * 64)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda text: text.replace(SOURCE_URL, "https://example.org/"), "attributed capture URL"),
        (lambda text: text.replace("L40: ", "L400: ", 1), "coverage"),
        (
            lambda text: text.replace("Author 3 Name September 1993", "Author 3 Name"),
            "terminal date|exact194|section changed",
        ),
        (
            lambda text: text.replace("  Generated title 70 ....... ", "  Generated title 70 "),
            "delimiter",
        ),
    ],
)
def test_cumulative_capture_refuses_incomplete_or_unattributed_evidence(
    mutate: object, message: str
) -> None:
    text = capture_text()
    changed = mutate(text)  # type: ignore[operator]
    with pytest.raises(HoldingsError, match=message):
        _ = parse_cumulative_capture(changed.encode(), digest(changed))


def test_wrong_entry_count_is_refused() -> None:
    text = capture_text(count=190)
    with pytest.raises(HoldingsError, match="exact194"):
        _ = parse_cumulative_capture(text.encode(), digest(text))


def observation(format_name: str, original: str = "http://example.org/1994/") -> SourceObservation:
    return SourceObservation(
        source_id="generated",
        original_url=original,
        capture_url="https://web.archive.org/web/20171218072610/" + original,
        observed_at=datetime(2026, 11, 6, tzinfo=UTC),
        captures=(CaptureFile(path="data/source-observations/web-tool/x.txt", sha256="a" * 64),),
        total_tool_lines=40,
        format=format_name,  # pyright: ignore[reportArgumentType]
    )


def lines(*texts: str) -> tuple[ToolLine, ...]:
    return tuple(ToolLine(line=index, text=text) for index, text in enumerate(texts))


def test_issue_headings_become_assertions_with_theme_and_link_ids() -> None:
    rows = lines(
        "header",
        "### 【1†January 1996】",
        "",
        "【2†Theme text】",
        "### Not a period",
        "### March 1996",
    )
    online = extract_assertions(observation("online-back-issues"), rows)
    assert [row.raw_label for row in online] == ["January 1996", "March 1996"]
    assert online[0].web_tool_link_id == 1
    assert online[0].theme == "Theme text"
    assert online[0].evidence_kind == "issue-listing"
    current = extract_assertions(observation("online-current"), lines("## May 1997", "", "Theme"))
    assert current[0].evidence_kind == "current-issue"
    assert extract_assertions(observation("article-index"), rows) == ()


def test_stsc_year_blocks_yield_link_assertions() -> None:
    rows = lines(
        "1",
        "9",
        "9",
        "5",
        "\u301010\u2020January\u3011 \u301011\u2020Not a month\u3011",
        "1",
        "9",
        "9",
        "6",
        "\u301012\u2020June\u3011",
    )
    found = extract_assertions(observation("stsc-back-issues"), rows)
    assert [(row.period.year, row.period.months) for row in found] == [(1995, (1,)), (1996, (6,))]
    assert found[0].web_tool_link_id == 10


def test_article_rows_retain_wrapped_cells_categories_and_pages() -> None:
    rows = tuple(ToolLine(line=index, text="") for index in range(26)) + lines(
        "Features",
        "【1†First title】 | Author One | January | 12",
        "【2†Wrapped title】 |",
        "Author Two | March 1995",
        "--- ignored rule",
        "News",
        "【3†Third】 | Author Three | June",
    )
    entries = extract_article_entries(
        observation("article-index", "http://example.org/1995/"), rows
    )
    assert [entry.title for entry in entries] == ["First title", "Wrapped title", "Third"]
    assert entries[0].printed_page == "12"
    assert entries[0].category == "Features"
    assert entries[1].issued_label == "March 1995"
    assert entries[2].category == "News"
    assert entries[2].period is not None
    assert entries[2].period.year == 1995


def test_unparsed_article_row_structure_is_refused() -> None:
    rows = tuple(ToolLine(line=index, text="") for index in range(26)) + lines(
        "【1†Only title】 | one cell"
    )
    with pytest.raises(HoldingsError, match="column structure"):
        _ = extract_article_entries(observation("article-index"), rows)


def test_links_are_replaced_by_their_labels() -> None:
    assert clean_links(" 【5†Label】 text ") == "Label text"
