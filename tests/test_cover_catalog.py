"""Cover-review queues derived from generated native pages; no cover is chosen automatically."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from crosstalk.article_records import ArticleError, ArticlePage, text_digest
from crosstalk.article_sources import read_native_pages
from crosstalk.cover_catalog import cover_decision, validate_cover_catalog
from crosstalk.cover_records import (
    CoverAssessment,
    CoverBinding,
    CoverPageRender,
    CoverUnit,
    WrapperExclusion,
)
from crosstalk.extract import extract_corpus
from tests.pipeline.fixtures import build_corpus

if TYPE_CHECKING:
    from pathlib import Path

EVIDENCE = CoverBinding(path="output/data/catalog.json", sha256="a" * 64)
DECISION = CoverBinding(path="output/data/decision.json", sha256="b" * 64)


@pytest.fixture
def issue(tmp_path: Path) -> tuple[CoverUnit, tuple[ArticlePage, ...], tuple[ArticlePage, ...]]:
    root = build_corpus(tmp_path)
    _ = extract_corpus(root)
    pages = read_native_pages(root)
    first = sorted(
        (page for page in pages if page.issue_id == pages[0].issue_id),
        key=lambda page: page.page_index,
    )
    other = tuple(page for page in pages if page.issue_id != pages[0].issue_id)
    unit = CoverUnit(
        unit_id="nps:" + first[0].issue_id,
        source_family="generated",
        issue_id=first[0].issue_id,
        pdf_sha256=first[0].pdf_sha256,
        physical_pages=3,
        display_label="Generated issue",
        catalog_evidence=EVIDENCE,
    )
    return unit, tuple(first), other


def render(unit: CoverUnit, index: int) -> CoverPageRender:
    return CoverPageRender(
        pdf_sha256=unit.pdf_sha256,
        page_index=index,
        image=CoverBinding(path=f"output/data/render-{index}.png", sha256="c" * 64),
        render_identity="d" * 64,
        width=10,
        height=14,
        image_basis="thumbnail",
    )


def assessment(unit: CoverUnit, **changes: object) -> CoverAssessment:
    base = {
        "unit_id": unit.unit_id,
        "pdf_sha256": unit.pdf_sha256,
        "status": "verified-cover",
        "selected_page_index": 1,
        "selected_role": "front-cover",
        "inspected_page_indices": (0, 1),
        "render_evidence": (render(unit, 0), render(unit, 1)),
        "decision_evidence": DECISION,
        "reviewer": "Generated reviewer",
        "rationale": "Generated rationale text for a software fixture.",
    }
    base.update(changes)
    return CoverAssessment.model_validate(base)


def test_unassessed_unit_receives_inspection_candidates_only(issue) -> None:  # noqa: ANN001
    unit, pages, _ = issue
    result = cover_decision(unit, pages, maximum_candidates=2)
    assert result.status == "candidate-first-retained-page"
    assert result.candidate_page_indices == (0, 1)
    assert result.selected_page_index is None
    assert result.native_scope_complete
    assert EVIDENCE in result.evidence
    assert not result.independent_human_validation


def test_wrapper_exclusion_must_match_the_current_native_page(issue) -> None:  # noqa: ANN001
    unit, pages, _ = issue
    wrapper = WrapperExclusion(
        pdf_sha256=unit.pdf_sha256,
        page_index=0,
        native_artifact=CoverBinding(path=pages[0].artifact_path, sha256=pages[0].artifact_sha256),
        page_text_sha256=text_digest(pages[0].text),
        decision_evidence=DECISION,
    )
    result = cover_decision(unit, pages, (wrapper,))
    assert result.excluded_wrapper_indices == (0,)
    assert result.candidate_page_indices == (1, 2)
    bad = wrapper.model_copy(update={"page_text_sha256": "0" * 64})
    with pytest.raises(ArticleError, match="differs from the current native"):
        _ = cover_decision(unit, pages, (bad,))
    with pytest.raises(ArticleError, match="repeat"):
        _ = cover_decision(unit, pages, (wrapper, wrapper))


def test_assessment_selects_a_rendered_page_and_never_a_wrapper(issue) -> None:  # noqa: ANN001
    unit, pages, _ = issue
    result = cover_decision(unit, pages, assessment=assessment(unit))
    assert result.status == "verified-cover"
    assert result.selected_page_index == 1
    assert result.selected_render == render(unit, 1)
    assert "independent human agreement is unmeasured" in result.note
    wrapper = WrapperExclusion(
        pdf_sha256=unit.pdf_sha256,
        page_index=1,
        native_artifact=CoverBinding(path=pages[1].artifact_path, sha256=pages[1].artifact_sha256),
        page_text_sha256=text_digest(pages[1].text),
        decision_evidence=DECISION,
    )
    with pytest.raises(ArticleError, match="wrapper"):
        _ = cover_decision(unit, pages, (wrapper,), assessment(unit))


def test_assessment_scope_and_identity_are_enforced(issue) -> None:  # noqa: ANN001
    unit, pages, _ = issue
    with pytest.raises(ArticleError, match="another source"):
        _ = cover_decision(unit, pages, assessment=assessment(unit, unit_id="other"))
    with pytest.raises(ArticleError, match="render scope"):
        _ = cover_decision(
            unit, pages, assessment=assessment(unit, render_evidence=(render(unit, 0),))
        )
    with pytest.raises(ArticleError, match="complete inspected"):
        _ = cover_decision(
            unit,
            pages,
            assessment=assessment(
                unit,
                status="not-located-in-inspected-pdf",
                selected_page_index=None,
                selected_role=None,
            ),
        )
    full = assessment(
        unit,
        status="not-located-in-inspected-pdf",
        selected_page_index=None,
        selected_role=None,
        inspected_page_indices=(0, 1, 2),
        render_evidence=tuple(render(unit, i) for i in range(3)),
    )
    assert cover_decision(unit, pages, assessment=full).status == "not-located-in-inspected-pdf"
    with pytest.raises(ValueError, match="disagree"):
        _ = assessment(unit, selected_page_index=None)


def test_frame_and_capacity_refusals(issue) -> None:  # noqa: ANN001
    unit, pages, other = issue
    with pytest.raises(ArticleError, match="capacity"):
        _ = cover_decision(unit, pages, maximum_candidates=6)
    with pytest.raises(ArticleError, match="differs from its declared source"):
        _ = cover_decision(unit, other)
    empty = cover_decision(unit, ())
    assert empty.status == "unavailable"
    assert not empty.native_scope_complete


def test_catalog_accounts_for_every_declared_unit_once(issue) -> None:  # noqa: ANN001
    unit, pages, _ = issue
    decision = cover_decision(unit, pages)
    counts = validate_cover_catalog((decision,), (unit.unit_id,))
    assert counts["declared_source_units"] == 1
    assert counts["candidate-first-retained-page"] == 1
    with pytest.raises(ArticleError, match="exactly once"):
        _ = validate_cover_catalog((decision,), ("nps:other",))
    with pytest.raises(ArticleError, match="exactly once"):
        _ = validate_cover_catalog((decision, decision), (unit.unit_id,))
    with pytest.raises(ArticleError, match="empty"):
        _ = validate_cover_catalog((), ())
    clone = decision.model_copy(update={"unit": unit.model_copy(update={"unit_id": "nps:two"})})
    with pytest.raises(ArticleError, match="aliases"):
        _ = validate_cover_catalog((decision, clone), (unit.unit_id, "nps:two"))
