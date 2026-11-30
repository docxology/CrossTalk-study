"""Exercise actual text-only PDF typography without assuming printed/physical page identity."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pymupdf
import pytest
from pydantic import TypeAdapter

from crosstalk.article_layout import layout_contents
from crosstalk.article_records import ArticleError, ArticlePage
from crosstalk.article_validation import validate_evidence
from crosstalk.study_layout import inspect_layout
from crosstalk.study_layout_records import LayoutRequest

if TYPE_CHECKING:
    from pathlib import Path

    from crosstalk.study_layout_records import PageLayout


def contents_fixture(tmp_path: Path) -> tuple[ArticlePage, PageLayout]:
    path = tmp_path / "contents.pdf"
    # Upstream partial stubs are parsed through TypeAdapter at this native boundary.
    with pymupdf.open() as document:
        page = document.new_page(width=500, height=600)
        for position, text, size in [
            ((20, 35), "Table of Contents", 10),
            ((35, 120), "42", 40),
            ((83, 100), "Testing Software", 13),
            ((83, 116), "Systems", 13),
            ((83, 145), "Describes how important engineering principles work.", 10),
            ((83, 160), "This is a description and must not become part of the title.", 10),
            ((83, 175), "Additional contextual text keeps body size measurement stable.", 10),
        ]:
            _ = TypeAdapter(float).validate_python(
                getattr(page, "insert_text")(position, text, fontsize=size)  # noqa: B009 -- Parsed native boundary.
            )
        text = TypeAdapter(str).validate_python(
            getattr(page, "get_text")("text")  # noqa: B009 -- Parsed native boundary.
        )
        raw = TypeAdapter(bytes).validate_python(
            getattr(document, "tobytes")()  # noqa: B009 -- Parsed native boundary.
        )
    _ = path.write_bytes(raw)
    pdf_sha = hashlib.sha256(raw).hexdigest()
    source = ArticlePage(
        issue_id="synthetic-contents",
        pdf_sha256=pdf_sha,
        page_index=0,
        page_label="1",
        layer="native",
        artifact_path="data/synthetic.jsonl",
        artifact_sha256="a" * 64,
        text=text,
        blocks=(),
        flags=("synthetic-test-not-journal-evidence",),
    )
    (layout,) = inspect_layout(LayoutRequest(pdf=path, pdf_sha256=pdf_sha, page_indices=(0,)))
    return source, layout


def test_real_typography_recovers_wrapped_title(tmp_path: Path) -> None:
    source, layout = contents_fixture(tmp_path)
    observations = layout_contents(source, layout, "b" * 64)
    assert len(observations) == 1
    (item,) = observations
    assert item.title_observed == "Testing Software Systems"
    assert item.printed_start_observed == "42"
    assert item.layout_artifact_sha256 == "b" * 64
    assert item.boundary_status == "unresolved"
    assert validate_evidence((source,), observations)["exact_passages_checked"] == 3
    wrong = source.model_copy(update={"layer": "ocr"})
    with pytest.raises(ArticleError, match="same native physical"):
        _ = layout_contents(wrong, layout, "b" * 64)
    assert (
        layout_contents(source.model_copy(update={"text": "No contents marker."}), layout, "b" * 64)
        == ()
    )
