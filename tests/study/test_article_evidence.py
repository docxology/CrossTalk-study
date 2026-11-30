"""Source text, physical/printed page and boundary status must remain distinct."""

from __future__ import annotations

import pytest

from crosstalk.article_candidates import contents_observations, corroborate_start
from crosstalk.article_evidence import evidence_card
from crosstalk.article_records import ArticlePage, ReviewItem, SourceBlock, witness
from crosstalk.article_validation import validate_evidence, validate_passage


def page(text: str, index: int = 0) -> ArticlePage:
    return ArticlePage(
        issue_id="ct-test",
        pdf_sha256="a" * 64,
        page_index=index,
        page_label=str(index + 1),
        layer="native",
        artifact_path="data/pages/test.jsonl",
        artifact_sha256="b" * 64,
        text=text,
        blocks=(),
    )


def test_printed_page_is_not_physical_index() -> None:
    toc = page("Table of Contents\n42 Coalition Software Factory\n")
    body = page("Coalition Software Factory\nThis paper describes a practical factory.\n", 5)
    (observation,) = contents_observations(toc)
    result = corroborate_start(observation, (toc, body))
    assert result.printed_start_observed == "42"
    assert result.target_page_indices == (5,)
    assert result.boundary_status == "start-corroborated"
    counts = validate_evidence((toc, body), (result,))
    assert counts["full_article_reviews"] == 0
    card = evidence_card(result, (result,), (toc, body))
    assert card.physical_page_indices == (5,)
    assert not card.article_boundaries_verified
    assert not card.semantic_review_complete


def test_repeated_header_is_ambiguous() -> None:
    toc = page("Contents\n4 Software Process Evaluation\n")
    a, b = page("Software Process Evaluation\n", 4), page("Software Process Evaluation\n", 6)
    result = corroborate_start(contents_observations(toc)[0], (toc, a, b))
    assert result.target_page_indices == (4, 6)
    assert result.boundary_status == "unresolved"
    assert evidence_card(result, (result,), (toc, a, b)).extraction_status == "start-unresolved"


def test_stale_layer_and_exact_text_rejected() -> None:
    source = page("An exact source passage.")
    passage = witness(source, 3, 15)
    validate_passage(passage, source)
    for changed in (
        source.model_copy(update={"text": "A changed source passage."}),
        source.model_copy(update={"layer": "ocr"}),
        source.model_copy(update={"artifact_sha256": "c" * 64}),
    ):
        with pytest.raises(ValueError, match="exact current source"):
            validate_passage(passage, changed)


def test_separate_folio_block_requires_alignment() -> None:
    source = page("Contents\n19\nTesting Software Systems\n")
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
    (result,) = contents_observations(source)
    assert result.printed_start_observed == "19"
    assert len(result.witnesses) == 2


def test_human_review_cannot_be_invented() -> None:
    with pytest.raises(ValueError, match="requires a receipt"):
        _ = ReviewItem(
            observation_id="a" * 64,
            question="q",
            contribution="c",
            setting="s",
            evidence_basis="e",
            claims=("claim",),
            limitations=("limit",),
            implications=(),
            supporting_passages=(witness(page("Actual source."), 0, 6),),
            reviewer="AI",
            status="independently-human-reviewed",
        )


def test_full_review_requires_adjudicated_regions() -> None:
    toc = page("Contents\n3 Measuring Software Quality\n")
    (item,) = contents_observations(toc)
    review = ReviewItem(
        observation_id=item.observation_id,
        question="q",
        contribution="c",
        setting="s",
        evidence_basis="e",
        claims=("claim",),
        limitations=("limit",),
        implications=(),
        supporting_passages=item.witnesses,
        reviewer="AI",
        full_article_read=True,
    )
    with pytest.raises(ValueError, match="adjudicated body regions"):
        _ = validate_evidence((toc,), (item,), reviews=(review,))
