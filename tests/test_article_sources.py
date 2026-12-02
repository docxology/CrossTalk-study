"""Native and OCR article source adaptation over generated extraction outputs."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest

from crosstalk.article_records import ArticleError, ArticlePage
from crosstalk.article_sources import _native_frame, read_native_pages, read_ocr_pages
from crosstalk.extract import extract_corpus
from crosstalk.ocr_records import Block, EngineBinding, OcrError, PageBinding, PageResult
from tests.pipeline.fixtures import build_corpus

if TYPE_CHECKING:
    from pathlib import Path

ENGINE = EngineBinding(
    producer_sha256="1" * 64,
    source_selection_sha256="2" * 64,
    runtime_sha256="3" * 64,
    dependency_sha256="4" * 64,
    model_sha256="5" * 64,
    settings_sha256="6" * 64,
    pymupdf_version="x",
    mupdf_version="y",
)


@pytest.fixture
def corpus(tmp_path: Path) -> tuple[Path, tuple[ArticlePage, ...]]:
    root = build_corpus(tmp_path)
    _ = extract_corpus(root)
    return root, read_native_pages(root)


def ocr_result(page: ArticlePage, lines: tuple[bytes, ...], **changes: object) -> PageResult:
    source = PageBinding(
        issue_id=page.issue_id,
        source_kind="journal-page",
        pdf_sha256=page.pdf_sha256,
        native_artifact_sha256=page.artifact_sha256,
        native_page_sha256=hashlib.sha256(lines[page.page_index]).hexdigest(),
        page_index=page.page_index,
    )
    base = PageResult(
        cache_key="7" * 64,
        source=source,
        engine=ENGINE,
        status="ocr-produced",
        native_characters=len(page.text),
        native_extractor_version="3",
        text="Generated OCR text",
        blocks=(Block(bbox=(1.0, 1.0, 20.0, 9.0), text="Generated", number=0),),
        page_width_points=300.0,
        page_height_points=420.0,
        rotation=0,
        cropbox_unrotated=(0.0, 0.0, 300.0, 420.0),
        geometry_tolerance_points=0.5,
        geometry_status="within-declared-bounds",
        rendered_width_pixels=10,
        rendered_height_pixels=10,
        elapsed_seconds=0.1,
    )
    return base.model_copy(update=changes)


def write_index(root: Path, results: tuple[PageResult | None, ...]) -> tuple[str, str]:
    body = ",".join(
        '{"accepted": null}'
        if row is None
        else '{"accepted": {"result": ' + row.model_dump_json() + "}}"
        for row in results
    )
    raw = ('{"pages": [' + body + "]}").encode()
    relative = "output/reports/ocr-index.json"
    (root / relative).parent.mkdir(parents=True, exist_ok=True)
    _ = (root / relative).write_bytes(raw)
    return relative, hashlib.sha256(raw).hexdigest()


def test_native_pages_preserve_every_physical_page_and_block(
    corpus: tuple[Path, tuple[ArticlePage, ...]],
) -> None:
    _, pages = corpus
    assert len(pages) == 15
    assert {page.layer for page in pages} == {"native"}
    assert all(page.blocks for page in pages)
    assert len({(page.issue_id, page.page_index) for page in pages}) == 15


def test_native_frame_requires_unique_consistent_identities(
    corpus: tuple[Path, tuple[ArticlePage, ...]],
) -> None:
    _, pages = corpus
    assert len(_native_frame(pages)) == 15
    with pytest.raises(ArticleError, match="not unique"):
        _ = _native_frame((*pages, pages[0]))
    other = pages[0].model_copy(update={"layer": "ocr"})
    with pytest.raises(ArticleError, match="independently supplied"):
        _ = _native_frame((other,))
    conflicting = pages[1].model_copy(update={"artifact_sha256": "0" * 64})
    with pytest.raises(ArticleError, match="conflicting"):
        _ = _native_frame((pages[0], conflicting))
    aliased = pages[0].model_copy(update={"issue_id": "other-issue"})
    with pytest.raises(ArticleError, match="aliases"):
        _ = _native_frame((pages[0], aliased))


def test_accepted_ocr_is_admitted_against_actual_native_bytes(
    corpus: tuple[Path, tuple[ArticlePage, ...]],
) -> None:
    root, pages = corpus
    first = pages[0]
    lines = (root / first.artifact_path).read_bytes().splitlines()
    index, digest = write_index(root, (ocr_result(first, tuple(lines)), None))
    admitted = read_ocr_pages(root, pages, index, digest)
    assert len(admitted) == 1
    assert admitted[0].layer == "ocr"
    assert admitted[0].text == "Generated OCR text"
    assert admitted[0].artifact_path == index
    with pytest.raises(ArticleError, match="changed"):
        _ = read_ocr_pages(root, pages, index, "0" * 64)


def test_ocr_that_disagrees_with_native_context_is_refused(
    corpus: tuple[Path, tuple[ArticlePage, ...]],
) -> None:
    root, pages = corpus
    first = pages[0]
    lines = tuple((root / first.artifact_path).read_bytes().splitlines())
    good = ocr_result(first, lines)
    for change in (
        {"native_extractor_version": "2"},
        {"status": "engine-error"},
        {"source": good.source.model_copy(update={"pdf_sha256": "9" * 64})},
        {"source": good.source.model_copy(update={"native_page_sha256": "9" * 64})},
    ):
        index, digest = write_index(root, (good.model_copy(update=change),))
        with pytest.raises(ArticleError, match="disagrees"):
            _ = read_ocr_pages(root, pages, index, digest)
    index, digest = write_index(root, (good, good))
    with pytest.raises(ArticleError, match="duplicate or outside"):
        _ = read_ocr_pages(root, pages, index, digest)
    with pytest.raises((OcrError, ValueError)):
        _ = read_ocr_pages(root, pages, "../escape.json", "0" * 64)
