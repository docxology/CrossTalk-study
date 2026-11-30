"""Ownership, geometry and review status cannot be certified by an unrelated witness."""

from __future__ import annotations

from typing import Literal

import pytest

from crosstalk.article_full_read import FullArticleReadEvidence, InspectedArticlePage
from crosstalk.article_records import (
    ArticleError,
    ArticleObservation,
    ArticleRegion,
    Passage,
    ReviewItem,
    text_digest,
    witness,
)
from crosstalk.article_validation import validate_evidence

from .test_article_evidence import page


def region(order: int, role: Literal["title", "body"], passage: Passage) -> ArticleRegion:
    return ArticleRegion(
        observation_id="a" * 64,
        order=order,
        page_index=0,
        bbox=(0.0, 30.0 * order, 200.0, 20.0 + 80.0 * order),
        role=role,
        passage=passage,
        adjudicator="Synthetic test fixture",
        adjudication_basis="Explicit generated text/geometry; not a journal annotation.",
    )


def source_case() -> tuple[ArticleObservation, tuple[ArticleRegion, ...], ReviewItem]:
    source = page("An observed title.\nActual body text with a source-specific claim.")
    title = witness(source, 0, 18)
    body = witness(source, 19, len(source.text))
    item = ArticleObservation(
        observation_id="a" * 64,
        issue_id=source.issue_id,
        title_observed="An observed title",
        kind="manual-witness",
        witnesses=(title,),
        boundary_status="regions-adjudicated",
    )
    regions = (region(0, "title", title), region(1, "body", body))
    review = ReviewItem(
        observation_id=item.observation_id,
        question="q",
        contribution="c",
        setting="fixture",
        evidence_basis="Explicit synthetic source, never journal evidence",
        claims=("claim",),
        limitations=("Not an accuracy assessment.",),
        implications=(),
        supporting_passages=(body,),
        reviewer="Synthetic test fixture",
        full_article_read=True,
    )
    return item, regions, review


def test_consistent_regions_do_not_imply_human_accuracy() -> None:
    item, regions, review = source_case()
    source = page("An observed title.\nActual body text with a source-specific claim.")
    proof = FullArticleReadEvidence(
        observation_id=item.observation_id,
        reviewer=review.reviewer,
        opening=regions[0].passage,
        ending=regions[1].passage,
        end_basis="Fixture prose ends before the independently declared page border.",
        inspected_pages=(
            InspectedArticlePage(
                page_index=0, page_text_sha256=text_digest(source.text), render_sha256="c" * 64
            ),
        ),
        reviewed_region_orders=(0, 1),
    )
    result = validate_evidence((source,), (item,), regions, (review,), full_reads=(proof,))
    assert result["full_article_reviews"] == 1
    assert result["regions_adjudicated"] == 1
    assert result["human_reviewed"] == 0


@pytest.mark.parametrize(
    "defect", ["overlap", "order", "negative-area", "wrong-page", "unknown-title"]
)
def test_inconsistent_regions_refuse(defect: str) -> None:
    item, regions, review = source_case()
    source = page("An observed title.\nActual body text with a source-specific claim.")
    second = regions[1]
    changes_by_defect: dict[str, dict[str, str | int | tuple[float, float, float, float]]] = {
        "overlap": {"bbox": (0.0, 10.0, 100.0, 50.0)},
        "order": {"order": 0},
        "negative-area": {"bbox": (20.0, 0.0, 10.0, 20.0)},
        "wrong-page": {"page_index": 1},
        "unknown-title": {"observation_id": "b" * 64},
    }
    changes = changes_by_defect[defect]
    with pytest.raises(ArticleError):
        _ = validate_evidence(
            (source,), (item,), (regions[0], second.model_copy(update=changes)), (review,)
        )


def test_cross_issue_regions_and_review_passages_refuse() -> None:
    item, regions, review = source_case()
    source = page("An observed title.\nActual body text with a source-specific claim.")
    other = source.model_copy(update={"issue_id": "ct-other", "pdf_sha256": "b" * 64})
    foreign = witness(other, 19, len(other.text))
    with pytest.raises(ArticleError, match="region crosses"):
        _ = validate_evidence(
            (source, other),
            (item,),
            (regions[0], regions[1].model_copy(update={"passage": foreign})),
        )
    with pytest.raises(ArticleError, match="review passage crosses"):
        _ = validate_evidence(
            (source, other),
            (item,),
            regions,
            (review.model_copy(update={"supporting_passages": (foreign,)}),),
        )


def test_source_namespace_and_review_ownership_refuse() -> None:
    item, regions, review = source_case()
    source = page("An observed title.\nActual body text with a source-specific claim.")
    duplicate_pdf = source.model_copy(update={"layer": "ocr", "pdf_sha256": "d" * 64})
    for selected in ((source, source), (source, duplicate_pdf)):
        with pytest.raises(ArticleError):
            _ = validate_evidence(selected, (item,))
    with pytest.raises(ArticleError, match="IDs are not unique"):
        _ = validate_evidence((source,), (item, item))
    with pytest.raises(ArticleError, match="witness crosses"):
        _ = validate_evidence((source,), (item.model_copy(update={"issue_id": "foreign"}),))
    with pytest.raises(ArticleError, match="review has no observed"):
        _ = validate_evidence(
            (source,), (item,), regions, (review.model_copy(update={"observation_id": "b" * 64}),)
        )


@pytest.mark.parametrize("status", ["unresolved", "start-corroborated"])
def test_full_review_needs_explicit_boundary_adjudication(
    status: Literal["unresolved", "start-corroborated"],
) -> None:
    item, regions, review = source_case()
    source = page("An observed title.\nActual body text with a source-specific claim.")
    with pytest.raises(ArticleError, match="adjudicated body regions"):
        _ = validate_evidence(
            (source,), (item.model_copy(update={"boundary_status": status}),), regions, (review,)
        )
    with pytest.raises(ArticleError, match="adjudicated body regions"):
        _ = validate_evidence((source,), (item,), regions[:1], (review,))
