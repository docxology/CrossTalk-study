"""A complete-read claim needs witnessed closure, coverage and source ownership."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

import pytest

from crosstalk.article_full_read import (
    FullArticleReadEvidence,
    InspectedArticlePage,
    VisualArticleReadEvidence,
    VisualArticleTitle,
)
from crosstalk.article_records import ArticleError, text_digest, witness
from crosstalk.article_validation import validate_evidence

from .test_article_evidence import page
from .test_article_regions import source_case

if TYPE_CHECKING:
    from crosstalk.article_records import ArticleObservation, ArticlePage, ArticleRegion, ReviewItem


def full_case() -> tuple[
    tuple[ArticlePage, ...],
    ArticleObservation,
    tuple[ArticleRegion, ...],
    ReviewItem,
    FullArticleReadEvidence,
]:
    item, base_regions, review = source_case()
    opening = page("An observed title.\nOther article material.")
    intervening = page("Advertisement only between these continuations.", 1)
    final = page("Actual ending.\nAnother article follows.", 2)
    start = witness(opening, 0, len("An observed title."))
    finish = witness(final, 0, len("Actual ending."))
    item = item.model_copy(update={"witnesses": (start,)})
    regions = (
        base_regions[0].model_copy(update={"passage": start}),
        base_regions[1].model_copy(update={"page_index": 2, "passage": finish}),
    )
    review = review.model_copy(update={"supporting_passages": (finish,)})
    pages = (opening, intervening, final)
    proof = FullArticleReadEvidence(
        observation_id=item.observation_id,
        reviewer=review.reviewer,
        opening=start,
        ending=finish,
        end_basis="Visible endpoint separates the closing paragraph from the new heading.",
        inspected_pages=tuple(
            InspectedArticlePage(
                page_index=source.page_index,
                page_text_sha256=text_digest(source.text),
                render_sha256=f"{source.page_index:064x}",
                excluded_reason="Intervening full-page advertisement with no article material."
                if source.page_index == 1
                else None,
            )
            for source in pages
        ),
        reviewed_region_orders=(0, 1),
    )
    return pages, item, regions, review, proof


def test_nonconsecutive_article_preserves_inspected_exclusion() -> None:
    pages, item, regions, review, proof = full_case()
    result = validate_evidence(pages, (item,), regions, (review,), full_reads=(proof,))
    assert result["full_article_reviews"] == 1
    assert result["human_reviewed"] == 0


def test_complete_read_can_bind_title_artwork_without_inventing_native_text() -> None:
    pages, item, regions, review, proof = full_case()
    start = witness(pages[0], len("An observed title.\n"), len(pages[0].text))
    observed = item.model_copy(update={"title_observed": "Title in artwork", "witnesses": (start,)})
    body = regions[0].model_copy(update={"role": "body", "passage": start})
    visual = VisualArticleTitle(
        title="Title in artwork",
        page_index=0,
        render_sha256=proof.inspected_pages[0].render_sha256,
        width_px=800,
        height_px=1000,
        bounds_px=(40, 50, 740, 240),
    )
    selected = VisualArticleReadEvidence(
        observation_id=proof.observation_id,
        reviewer=proof.reviewer,
        opening=start,
        ending=proof.ending,
        end_basis=proof.end_basis,
        inspected_pages=proof.inspected_pages,
        reviewed_region_orders=proof.reviewed_region_orders,
        title_image=visual,
    )
    actual = validate_evidence(
        pages, (observed,), (body, regions[1]), (review,), full_reads=(selected,)
    )
    assert actual["full_article_reviews"] == 1
    assert actual["regions_adjudicated"] == 1
    assert visual.title not in pages[0].text
    for wrong in (
        visual.model_copy(update={"title": "Another article"}),
        visual.model_copy(update={"page_index": 2}),
        visual.model_copy(update={"render_sha256": "a" * 64}),
    ):
        with pytest.raises(ArticleError, match="visual title does not bind"):
            _ = validate_evidence(
                pages,
                (observed,),
                (body, regions[1]),
                (review,),
                full_reads=(selected.model_copy(update={"title_image": wrong}),),
            )


def test_full_read_cannot_be_promoted_from_regions_or_wrong_reader() -> None:
    pages, item, regions, review, proof = full_case()
    with pytest.raises(ArticleError, match="one exact reader"):
        _ = validate_evidence(pages, (item,), regions, (review,))
    wrong_reader = proof.model_copy(update={"reviewer": "Different reviewer"})
    with pytest.raises(ArticleError, match="one exact reader"):
        _ = validate_evidence(pages, (item,), regions, (review,), full_reads=(wrong_reader,))
    partial = review.model_copy(update={"full_article_read": False})
    with pytest.raises(ArticleError, match="one exact reader"):
        _ = validate_evidence(pages, (item,), regions, (partial,), full_reads=(proof,))


@pytest.mark.parametrize("kind", ["omitted-page", "no-exclusion", "blank-exclusion", "stale-text"])
def test_full_read_requires_current_physical_page_accounting(
    kind: Literal["omitted-page", "no-exclusion", "blank-exclusion", "stale-text"],
) -> None:
    pages, item, regions, review, proof = full_case()
    first, gap, last = proof.inspected_pages
    inspections = {
        "omitted-page": (first, last),
        "no-exclusion": (first, gap.model_copy(update={"excluded_reason": None}), last),
        "blank-exclusion": (first, gap.model_copy(update={"excluded_reason": " " * 15}), last),
        "stale-text": (first, gap, last.model_copy(update={"page_text_sha256": "d" * 64})),
    }[kind]
    changed = proof.model_copy(update={"inspected_pages": inspections})
    with pytest.raises(ArticleError, match="full reading"):
        _ = validate_evidence(pages, (item,), regions, (review,), full_reads=(changed,))


def test_same_issue_neighbour_cannot_support_full_read() -> None:
    pages, item, regions, review, proof = full_case()
    final = pages[-1]
    neighbour = witness(final, len("Actual ending.\n"), len(final.text))
    borrowed = review.model_copy(update={"supporting_passages": (neighbour,)})
    with pytest.raises(ArticleError, match="outside the adjudicated article"):
        _ = validate_evidence(pages, (item,), regions, (borrowed,), full_reads=(proof,))
    wrong_end = proof.model_copy(update={"ending": neighbour})
    with pytest.raises(ArticleError, match="terminal article region"):
        _ = validate_evidence(pages, (item,), regions, (review,), full_reads=(wrong_end,))


def test_duplicate_article_observation_cannot_double_assign_owned_offsets() -> None:
    pages, item, regions, review, proof = full_case()
    duplicate = item.model_copy(update={"observation_id": "c" * 64})
    duplicate_regions = tuple(
        region.model_copy(update={"observation_id": duplicate.observation_id}) for region in regions
    )
    duplicate_review = review.model_copy(update={"observation_id": duplicate.observation_id})
    duplicate_proof = proof.model_copy(update={"observation_id": duplicate.observation_id})
    with pytest.raises(ArticleError, match="overlapping text offsets"):
        _ = validate_evidence(
            pages,
            (item, duplicate),
            (*regions, *duplicate_regions),
            (review, duplicate_review),
            full_reads=(proof, duplicate_proof),
        )


def test_logical_article_order_can_return_to_an_earlier_physical_page() -> None:
    pages, item, regions, review, proof = full_case()
    first = page(pages[0].text, 1)
    middle = pages[2]
    last = page("The article ends here after a backward continuation.", 0)
    opening = witness(first, 0, len("An observed title."))
    ending = witness(last, 0, len(last.text))
    item = item.model_copy(update={"witnesses": (opening,)})
    first_region = regions[0].model_copy(update={"page_index": 1, "passage": opening})
    final_region = regions[-1].model_copy(
        update={"order": 2, "page_index": last.page_index, "passage": ending}
    )
    continued = proof.model_copy(
        update={
            "opening": opening,
            "ending": ending,
            "reviewed_region_orders": (0, 1, 2),
            "inspected_pages": (
                InspectedArticlePage(
                    page_index=0, page_text_sha256=text_digest(last.text), render_sha256="a" * 64
                ),
                InspectedArticlePage(
                    page_index=1, page_text_sha256=text_digest(first.text), render_sha256="b" * 64
                ),
                proof.inspected_pages[-1],
            ),
        }
    )
    read = validate_evidence(
        (last, first, middle),
        (item,),
        (first_region, regions[1], final_region),
        (review,),
        full_reads=(continued,),
    )
    assert read["full_article_reviews"] == 1


def test_inspected_exclusion_cannot_be_from_another_physical_pdf() -> None:
    pages, item, regions, review, proof = full_case()
    first, gap, last = pages
    foreign_gap = gap.model_copy(update={"pdf_sha256": "c" * 64})
    with pytest.raises(ArticleError, match="multiple physical PDFs"):
        _ = validate_evidence(
            (first, foreign_gap, last), (item,), regions, (review,), full_reads=(proof,)
        )
    substituted = tuple(p.model_copy(update={"pdf_sha256": "c" * 64}) for p in pages)
    with pytest.raises(ArticleError, match="inspection does not bind"):
        _ = validate_evidence(substituted, (item,), regions, (review,), full_reads=(proof,))
