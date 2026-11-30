"""An authored reading cannot silently adopt another PDF or an undeclared support layer."""

from __future__ import annotations

import pytest

from crosstalk.article_records import ArticleError
from crosstalk.article_review_source import PassageSelection, build_review

from .test_article_evidence import page
from .test_article_identity import spec


def test_review_rejects_pdf_aliases_even_on_different_selected_pages() -> None:
    title = page("Repeated software title\n")
    other = page("An exact supporting source phrase.", 1).model_copy(
        update={"pdf_sha256": "d" * 64},
    )
    selection = PassageSelection(page_index=1, exact_text="An exact supporting source phrase.")
    declared = spec("native", 0).model_copy(
        update={"source_page_indices_read": (0, 1), "supporting": (selection,)},
    )
    with pytest.raises(ArticleError, match="multiple physical PDFs"):
        _ = build_review(declared, (title, other))


def test_duplicate_unselected_pages_cannot_hide_in_the_review_frame() -> None:
    title = page("Repeated software title\n")
    other = page("A separate source page not used by this reading.", 1)
    with pytest.raises(ArticleError, match="duplicate page identities"):
        _ = build_review(spec("native", 0), (title, other, other))


def test_supporting_page_must_be_declared_read() -> None:
    title = page("Repeated software title\n")
    other = page("An exact supporting source phrase.", 1)
    selection = PassageSelection(page_index=1, exact_text=other.text)
    declared = spec("native", 0).model_copy(update={"supporting": (selection,)})
    with pytest.raises(ArticleError, match="outside the declared reading scope"):
        _ = build_review(declared, (title, other))


def test_supporting_layer_must_be_the_declared_read_layer() -> None:
    title = page("Repeated software title\n")
    other = title.model_copy(update={"layer": "ocr"})
    selection = PassageSelection(page_index=0, layer="ocr", exact_text="Repeated software title")
    declared = spec("native", 0).model_copy(update={"supporting": (selection,)})
    with pytest.raises(ArticleError, match="scope or layer"):
        _ = build_review(declared, (title, other))


def test_title_page_must_be_in_the_declared_reading_scope() -> None:
    title = page("Repeated software title\n")
    declared = spec("native", 0).model_copy(update={"source_page_indices_read": ()})
    with pytest.raises(ArticleError, match="title must belong"):
        _ = build_review(declared, (title,))


def test_explicit_contrary_contents_evidence_can_be_outside_article_reading_pages() -> None:
    title = page("Repeated software title\n")
    contents = page("A conflicting byline in the source contents.", 1)
    selection = PassageSelection(page_index=1, exact_text=contents.text)
    declared = spec("native", 0).model_copy(update={"contrary": (selection,)})
    observation, review = build_review(declared, (title, contents))
    assert observation.issue_id == title.issue_id
    assert review.contrary_passages[0].page_index == 1
    assert not review.full_article_read


def test_explicit_contrary_layer_remains_separately_bound() -> None:
    title = page("Repeated software title\n")
    ocr = title.model_copy(update={"layer": "ocr"})
    selection = PassageSelection(page_index=0, layer="ocr", exact_text="Repeated software title")
    declared = spec("native", 0).model_copy(update={"contrary": (selection,)})
    _, review = build_review(declared, (title, ocr))
    assert review.contrary_passages[0].layer == "ocr"
    assert review.supporting_passages[0].layer == "native"
