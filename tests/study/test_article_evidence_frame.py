"""Evidence windows must preserve an admitted frame without arbitrary folio cutoffs."""

from __future__ import annotations

import pytest

from crosstalk.article_candidates import contents_observations, corroborate_start
from crosstalk.article_evidence import evidence_card
from crosstalk.article_records import ArticleError, ArticleObservation, ArticlePage

from .test_article_evidence import page


def source_frame(start: int = 550) -> tuple[ArticleObservation, tuple[ArticlePage, ...]]:
    """Synthetic page numbers exercise the public API, not a historical issue claim."""
    toc = page("Contents\n42 Software Measurement Framework\n")
    body = page(
        "Software Measurement Framework\n"
        + "This paper describes a measurement method with a sufficiently long source sentence.",
        start,
    )
    end = page(
        "The results show a second measurement observation with its own exact source sentence.",
        700,
    )
    pages = toc, body, end
    item = corroborate_start(contents_observations(toc)[0], pages)
    return item, pages


def test_final_window_includes_available_pages_beyond_501() -> None:
    item, pages = source_frame()
    card = evidence_card(item, (item,), pages)
    assert card.extraction_status == "candidate-window-extracted"
    assert card.physical_page_indices == (550, 700)
    assert any(row.passage.page_index == 700 for row in card.passages)


def test_window_starting_before_501_does_not_drop_its_later_evidence() -> None:
    item, pages = source_frame(499)
    assert evidence_card(item, (item,), pages).physical_page_indices == (499, 700)


def test_cue_capacity_is_independent_of_caller_page_order() -> None:
    item, pages = source_frame()
    first = evidence_card(item, (item,), pages, maximum_per_cue=1)
    second = evidence_card(item, (item,), tuple(reversed(pages)), maximum_per_cue=1)
    assert first == second
    assert first.omitted_matching_sentences > 0


def test_duplicate_source_page_cannot_inflate_evidence() -> None:
    item, pages = source_frame()
    with pytest.raises(ArticleError, match="duplicate page identities"):
        _ = evidence_card(item, (item,), (*pages, pages[1]))


def test_same_issue_cannot_mix_different_pdf_payloads() -> None:
    item, pages = source_frame()
    changed = pages[-1].model_copy(update={"pdf_sha256": "c" * 64})
    with pytest.raises(ArticleError, match="multiple physical PDFs"):
        _ = evidence_card(item, (item,), (*pages[:-1], changed))


def test_item_witnesses_cannot_refer_to_replaced_target_bytes() -> None:
    item, pages = source_frame()
    changed = pages[1].model_copy(update={"artifact_sha256": "d" * 64})
    with pytest.raises(ArticleError, match="exact current source"):
        _ = evidence_card(item, (item,), (pages[0], changed, pages[2]))


def test_inconsistent_copy_of_item_cannot_supply_the_window() -> None:
    item, pages = source_frame()
    changed = item.model_copy(update={"title_observed": "A conflicting title"})
    with pytest.raises(ArticleError, match="conflicts with"):
        _ = evidence_card(item, (changed,), pages)


def test_direct_item_is_admitted_when_not_repeated_in_observation_tuple() -> None:
    item, pages = source_frame()
    assert evidence_card(item, (), pages).physical_page_indices == (550, 700)
