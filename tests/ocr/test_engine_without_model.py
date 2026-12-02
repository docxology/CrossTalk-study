"""Engine geometry, block partitioning and refusal paths that need no recognition model."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from crosstalk.ocr_engine import geometry_status, partition_blocks, recognize
from crosstalk.ocr_records import Block, EngineBinding, OcrError, PageBinding, Settings, Task
from crosstalk.ocr_source import PreparedPage

from ..pdf_fixtures import vector_pdf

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


def prepared(pdf: bytes, page_index: int = 0) -> PreparedPage:
    from crosstalk.ocr_records import BoundFile

    file = BoundFile(path="pdf/toy.pdf", sha256="a" * 64, size=len(pdf))
    native = BoundFile(path="native/toy.jsonl", sha256="b" * 64, size=1)
    task = Task(
        issue_id="toy",
        source_kind="synthetic-fixture",
        pdf=file,
        native=native,
        page_index=page_index,
        native_page_sha256="c" * 64,
    )
    return PreparedPage(
        task=task,
        source=PageBinding(
            issue_id="toy",
            source_kind="synthetic-fixture",
            pdf_sha256="a" * 64,
            native_artifact_sha256="b" * 64,
            native_page_sha256="c" * 64,
            page_index=page_index,
        ),
        pdf_bytes=pdf,
        native_text="native text",
        native_version="synthetic-raster-fixture-1",
    )


def test_blocks_partition_into_text_and_textless_and_skip_images() -> None:
    parsed = (
        (1.0, 1.0, 10.0, 5.0, "Text block", 0, 0),
        (2.0, 2.0, 3.0, 3.0, "   ", 1, 0),
        (0.0, 0.0, 9.0, 9.0, "<image>", 2, 1),
    )
    blocks, omitted = partition_blocks(parsed)
    assert [block.number for block in blocks] == [0]
    assert [block.number for block in omitted] == [1]
    assert omitted[0].reason == "text-strip-empty"


def test_geometry_status_checks_numeric_bounds_only() -> None:
    inside = (Block(bbox=(1.0, 1.0, 50.0, 20.0), text="a", number=0),)
    outside = (Block(bbox=(1.0, 1.0, 120.0, 20.0), text="a", number=0),)
    assert geometry_status((), 100, 80, 0.5) == "no-text-blocks"
    assert geometry_status(inside, 100, 80, 0.5) == "within-declared-bounds"
    assert geometry_status(outside, 100, 80, 0.5) == "out-of-bounds"
    assert geometry_status(outside, 100, 80, 25.0) == "within-declared-bounds"


def test_oversized_raster_is_refused_before_any_recognition(tmp_path: Path) -> None:
    result = recognize(
        prepared(vector_pdf()),
        ENGINE,
        Settings(maximum_pixels=10),
        tmp_path / "model/eng.traineddata",
    )
    assert result.status == "bound-refused"
    assert result.error == "full-page raster exceeds declared pixel bound"
    assert result.text == ""
    assert result.geometry_status == "no-text-blocks"
    assert result.page_width_points == pytest.approx(100)
    assert "ocr-unreviewed" in result.quality


def test_missing_model_is_a_hard_failure_never_text(tmp_path: Path) -> None:
    with pytest.raises(Exception, match="Tesseract"):  # noqa: B017, PT011 - native library error
        _ = recognize(
            prepared(vector_pdf()), ENGINE, Settings(), tmp_path / "model/eng.traineddata"
        )


def test_page_outside_the_page_tree_is_refused(tmp_path: Path) -> None:
    with pytest.raises(OcrError, match="page tree"):
        _ = recognize(
            prepared(vector_pdf(), page_index=3), ENGINE, Settings(), tmp_path / "eng.traineddata"
        )
