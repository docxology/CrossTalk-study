"""Actual cropped/rotated raster PDFs and explicit numeric geometry review states."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from crosstalk.ocr_engine import geometry_status
from crosstalk.ocr_records import Block


def test_outside_geometry_is_flagged_without_clamping() -> None:
    # Given a positive-area OCR rectangle outside the declared crop-relative page bounds.
    block = Block(bbox=(-2.0, 1.0, 10.0, 5.0), text="candidate", number=0)
    # When checking numeric bounds under the declared half-point rounding tolerance.
    state = geometry_status((block,), 20, 20, 0.5)
    # Then the review state remains explicit and the original coordinates survive.
    assert state == "out-of-bounds"
    assert block.bbox == (-2.0, 1.0, 10.0, 5.0)


@pytest.mark.parametrize(
    "bbox",
    [
        (0.0, 0.0, 0.0, 5.0),
        (0.0, 0.0, 5.0, 0.0),
        (5.0, 0.0, 0.0, 5.0),
    ],
)
def test_nonpositive_ocr_rectangle_refuses(bbox: tuple[float, float, float, float]) -> None:
    # Given invalid coordinates, when parsed, then they cannot become a usable OCR rectangle.
    with pytest.raises(ValidationError):
        _ = Block(bbox=bbox, text="candidate", number=0)
