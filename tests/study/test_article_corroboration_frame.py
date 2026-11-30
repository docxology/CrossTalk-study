"""Direct title corroboration must not silently merge source-page identities."""

from __future__ import annotations

import pytest

from crosstalk.article_candidates import contents_observations, corroborate_start
from crosstalk.article_records import ArticleError

from .test_article_evidence import page


def test_duplicate_body_page_is_not_silently_collapsed() -> None:
    toc = page("Contents\n5 Software Process Improvement\n")
    body = page("Software Process Improvement\n", 5)
    item = contents_observations(toc)[0]
    with pytest.raises(ArticleError, match="duplicate page identities"):
        _ = corroborate_start(item, (toc, body, body))


def test_discovery_and_body_cannot_come_from_conflicting_pdfs() -> None:
    toc = page("Contents\n5 Software Process Improvement\n")
    body = page("Software Process Improvement\n", 5).model_copy(
        update={"pdf_sha256": "c" * 64},
    )
    item = contents_observations(toc)[0]
    with pytest.raises(ArticleError, match="multiple physical PDFs"):
        _ = corroborate_start(item, (toc, body))


def test_discovery_witness_must_still_match_current_artifact() -> None:
    toc = page("Contents\n5 Software Process Improvement\n")
    item = contents_observations(toc)[0]
    changed = toc.model_copy(update={"artifact_sha256": "c" * 64})
    body = page("Software Process Improvement\n", 5)
    with pytest.raises(ArticleError, match="exact current source"):
        _ = corroborate_start(item, (changed, body))


def test_removed_body_is_recomputed_as_unresolved_from_retained_discovery() -> None:
    toc = page("Contents\n5 Software Process Improvement\n")
    body = page("Software Process Improvement\n", 5)
    item = corroborate_start(contents_observations(toc)[0], (toc, body))
    assert item.boundary_status == "start-corroborated"
    recomputed = corroborate_start(item, (toc,))
    assert recomputed.boundary_status == "unresolved"
    assert recomputed.target_page_indices == ()
    assert recomputed.target_layer is None
    assert all(p.page_index == toc.page_index for p in recomputed.witnesses)
    assert corroborate_start(recomputed, (toc,)) == recomputed
