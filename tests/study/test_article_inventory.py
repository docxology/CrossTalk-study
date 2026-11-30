"""Composition controls keep source observations, starts and review denominators distinct."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from crosstalk.article_inventory import discover_issue
from crosstalk.article_inventory_records import LayoutEvidence
from crosstalk.article_records import ArticleError

from .test_article_evidence import page
from .test_layout_contents import contents_fixture

if TYPE_CHECKING:
    from pathlib import Path


def test_duplicate_views_share_one_physical_start_and_replay_stably() -> None:
    toc = page("Contents\n42 Coalition Software Factory\n")
    second = toc.model_copy(update={"page_index": 1})
    body = page("Coalition Software Factory\nThis paper describes a practical factory.\n", 5)
    result = discover_issue((body, second, toc))
    assert result.corroborated_observations == 2
    assert result.unique_physical_starts == result.unique_layer_starts == 1
    assert result.physical_pages == result.native_pages == 3
    assert result.ocr_pages == result.layout_pages == 0
    assert not result.article_census_complete
    assert not result.semantic_review_complete
    assert result == discover_issue((toc, body, second))
    assert all(card.physical_page_indices == (5,) for card in result.cards)


def test_empty_discovery_retains_the_issue_as_unresolved() -> None:
    result = discover_issue((page("No observed contents entry."),))
    assert result.status == "no-entry-detected-unresolved"
    assert not result.observations
    assert result.unique_physical_starts == 0
    with pytest.raises(ArticleError, match="one to 1000"):
        _ = discover_issue(())
    with pytest.raises(ArticleError, match="different issue identities"):
        _ = discover_issue((page("A"), page("B", 1).model_copy(update={"issue_id": "other"})))


def test_real_layout_composes_without_certifying_a_boundary(tmp_path: Path) -> None:
    source, layout = contents_fixture(tmp_path)
    evidence = LayoutEvidence(artifact_sha256="b" * 64, page=layout)
    run = discover_issue((source,), (evidence,))
    assert run.layout_pages == 1
    assert run.status == "provisional-observations"
    assert run.unique_physical_starts == 0
    assert any(
        item.discovery_method == "larger-than-median-aligned-folio-title-v1"
        for item in run.observations
    )
    with pytest.raises(ArticleError, match="layout pages are not unique"):
        _ = discover_issue((source,), (evidence, evidence))
    missing = evidence.model_copy(update={"page": layout.model_copy(update={"page_index": 10})})
    with pytest.raises(ArticleError, match="no corresponding native page"):
        _ = discover_issue((source,), (missing,))
    foreign = evidence.model_copy(
        update={"page": layout.model_copy(update={"pdf_sha256": "c" * 64})}
    )
    with pytest.raises(ArticleError, match="same native physical source"):
        _ = discover_issue((source,), (foreign,))
