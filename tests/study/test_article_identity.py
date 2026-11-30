"""Regression controls for source identity, text layers and exact occurrence locators."""

from __future__ import annotations

from typing import Literal

import pytest

from crosstalk.article_candidates import contents_observations, corroborate_start
from crosstalk.article_evidence import evidence_card
from crosstalk.article_records import ArticleError, SourceBlock, standalone_folio
from crosstalk.article_review_source import PassageSelection, ReviewSpecification, build_review
from crosstalk.article_validation import validate_evidence

from .test_article_evidence import page
from .test_article_regions import source_case


def test_native_contents_can_locate_a_separate_ocr_body_without_fusing_text() -> None:
    toc = page("Contents\n5 Software Process Improvement\n")
    native = page("", 5)
    ocr = page(
        "Software Process Improvement\nThis paper describes a useful measurement method for teams.",
        5,
    ).model_copy(update={"layer": "ocr"})
    item = corroborate_start(contents_observations(toc)[0], (toc, native, ocr))
    assert item.target_layer == "ocr"
    assert item.target_page_indices == (5,)
    card = evidence_card(item, (item,), (toc, native, ocr))
    assert card.source_layer == "ocr"
    assert card.physical_page_indices == (5,)
    assert card.passages
    assert all(c.passage.layer == "ocr" for c in card.passages)
    assert corroborate_start(item, (toc, native, ocr)) == item
    unavailable = corroborate_start(item, (toc, native))
    assert unavailable.boundary_status == "unresolved"
    assert unavailable.target_layer is None
    assert all(p.page_index == toc.page_index for p in unavailable.witnesses)


def test_same_contents_page_in_another_layer_is_not_an_article_start() -> None:
    toc = page("Contents\n5 Software Process Improvement\n")
    ocr_toc = toc.model_copy(update={"layer": "ocr"})
    item = corroborate_start(contents_observations(toc)[0], (toc, ocr_toc))
    assert item.boundary_status == "unresolved"
    assert item.target_page_indices == ()


def test_cross_issue_window_and_physical_alias_cannot_inflate_counts() -> None:
    toc = page("Contents\n5 Software Process Improvement\n")
    item = contents_observations(toc)[0]
    foreign = item.model_copy(update={"issue_id": "foreign"})
    with pytest.raises(ArticleError, match="observations cross"):
        _ = evidence_card(item, (item, foreign), (toc,))
    alias = toc.model_copy(update={"issue_id": "alias"})
    with pytest.raises(ArticleError, match="aliases require"):
        _ = validate_evidence((toc, alias), (item,))


def test_folio_witness_cannot_select_a_phone_suffix() -> None:
    source = page("Contents\nContact 555-19\n19\nTesting Software Systems\n")
    source = source.model_copy(
        update={
            "blocks": (
                SourceBlock(block_number=0, bbox=(10, 50, 20, 60), text="19\n"),
                SourceBlock(
                    block_number=1, bbox=(30, 50, 200, 60), text="Testing Software Systems\n"
                ),
            )
        }
    )
    number = standalone_folio(source, "19")
    assert number is not None
    assert number.start == source.text.index("\n19\n") + 1
    (item,) = contents_observations(source)
    assert item.witnesses[-1] == number
    repeated = source.model_copy(update={"text": source.text + "19\n"})
    assert standalone_folio(repeated, "19") is None


def spec(layer: Literal["native", "ocr"], occurrence: int) -> ReviewSpecification:
    selection = PassageSelection(
        page_index=0, layer=layer, exact_text="Repeated software title", occurrence=occurrence
    )
    return ReviewSpecification(
        issue_id="ct-test",
        title="Repeated software title",
        author_observed="Synthetic fixture",
        printed_start_observed="unassigned",
        title_selection=selection,
        source_page_indices_read=(0,),
        question="q",
        contribution="c",
        setting="fixture",
        evidence_basis="Explicit synthetic evidence, not a corpus result",
        claims=("claim",),
        limitations=("No semantic validation.",),
        implications=(),
        supporting=(selection,),
    )


def test_review_view_ids_retain_layer_and_occurrence() -> None:
    native = page("Repeated software title\nRepeated software title\n")
    ocr = native.model_copy(update={"layer": "ocr"})
    pages = (native, ocr)
    pairs = tuple(
        build_review(s, pages) for s in (spec("native", 0), spec("native", 1), spec("ocr", 0))
    )
    assert len({o.observation_id for o, _ in pairs}) == 3
    counts = validate_evidence(
        pages, tuple(o for o, _ in pairs), reviews=tuple(r for _, r in pairs)
    )
    assert counts["review_items"] == 3
    assert counts["human_reviewed"] == 0


def test_partial_region_group_does_not_become_adjudicated_article() -> None:
    item, regions, _ = source_case()
    source = page("An observed title.\nActual body text with a source-specific claim.")
    unresolved = item.model_copy(update={"boundary_status": "unresolved"})
    caption_only = regions[0].model_copy(update={"role": "caption"})
    counts = validate_evidence((source,), (unresolved,), (caption_only,))
    assert counts["supplied_region_groups"] == 1
    assert counts["regions_adjudicated"] == counts["full_article_reviews"] == 0


def test_department_entries_remain_available_for_genre_review() -> None:
    toc = page("Contents\n3 From the Sponsor\n61 BackTalk\n4 News\n")
    items = contents_observations(toc)
    assert [item.title_observed for item in items] == ["From the Sponsor", "BackTalk", "News"]
    assert all(item.genre == "unreviewed" for item in items)
    assert items[0].discovery_flags
