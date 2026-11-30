"""Real MuPDF sentinel-block regression and finite omission-parser countercases."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from crosstalk.ocr_engine import partition_blocks
from crosstalk.ocr_records import TextlessBlock


def test_textless_sentinel_is_retained_without_geometry_repair() -> None:
    # Given native sentinel coordinates and whitespace-only text at the parser boundary.
    rectangle = (2147483520.0, 2147483520.0, -2147483648.0, -2147483648.0)
    # When textless blocks are separated before positive-area text geometry validation.
    blocks, omitted = partition_blocks(((*rectangle, " \n", 24, 0),))
    # Then the omission retains its exact text, number and original invalid rectangle.
    assert blocks == ()
    assert len(omitted) == 1
    assert omitted[0].bbox == rectangle
    assert omitted[0].text == " \n"
    assert omitted[0].number == 24
    assert omitted[0].reason == "text-strip-empty"


def test_nonempty_sentinel_cannot_bypass_positive_area_validation() -> None:
    # Given the same invalid coordinates containing actual recognized text.
    rectangle = (2147483520.0, 2147483520.0, -2147483648.0, -2147483648.0)
    # When parsed, then it remains an error rather than entering textless omissions.
    with pytest.raises(ValidationError, match="positive area"):
        _ = partition_blocks(((*rectangle, "recognized", 24, 0),))
    with pytest.raises(ValidationError, match="only textless"):
        _ = TextlessBlock(bbox=rectangle, text="recognized", number=24)
