"""Parsed artifact contradictions refuse rather than receiving plausible-looking metrics."""

from typing import Literal, assert_never

import pytest
from PIL import Image
from pydantic import ValidationError

from crosstalk.appearance_pixels import measure_pixels
from crosstalk.appearance_records import (
    AppearanceError,
    AppearanceSettings,
    PageAppearance,
    PixelCell,
    PixelSummary,
)
from crosstalk.appearance_render import render_pdf_bytes

from .pdf_fixtures import vector_pdf


@pytest.fixture
def known_record() -> PageAppearance:
    return render_pdf_bytes(vector_pdf(), 0, AppearanceSettings()).record


@pytest.mark.parametrize("kind", ["area", "dark-count", "fraction", "channels", "cell-total"])
def test_changed_full_render_counts_refuse_parsed_artifact(
    known_record: PageAppearance,
    kind: Literal["area", "dark-count", "fraction", "channels", "cell-total"],
) -> None:
    # Given a real measured result whose serialized descriptor is then changed.
    original = known_record.pixels
    match kind:
        case "area":
            changed = original.model_copy(update={"pixels": 7999})
        case "dark-count":
            changed = original.model_copy(update={"dark_pixels": 8001})
        case "fraction":
            changed = original.model_copy(update={"dark_fraction": 0.75})
        case "channels":
            changed = original.model_copy(update={"mean_rgb": (256, 0, 0)})
        case "cell-total":
            changed = original.model_copy(update={"cells": original.cells[:-1]})
        case _:
            assert_never(kind)
    # When untrusted serialized bytes re-enter the parsed artifact boundary.
    with pytest.raises(ValidationError):
        # Then a producer-like descriptor cannot hide inconsistent denominators.
        _ = PixelSummary.model_validate_json(changed.model_dump_json())


def test_same_total_overlapping_cell_metadata_refuses_declared_grid(
    known_record: PageAppearance,
) -> None:
    # Given two equally sized dark cells whose metadata are duplicated without changing totals.
    cells = known_record.pixels.cells
    duplicated = known_record.pixels.model_copy(update={"cells": (cells[0], cells[0], *cells[2:])})
    forged = known_record.model_copy(update={"pixels": duplicated})
    # When the outer page record checks the exact row/column partition.
    with pytest.raises(ValidationError, match="partition"):
        # Then correct-looking totals cannot authenticate overlapping cell positions.
        _ = PageAppearance.model_validate_json(forged.model_dump_json())


@pytest.mark.parametrize("kind", ["scope", "grid", "allocation", "edge", "upscale", "box"])
def test_changed_page_or_preview_scope_refuses_parsed_artifact(
    known_record: PageAppearance,
    kind: Literal["scope", "grid", "allocation", "edge", "upscale", "box"],
) -> None:
    # Given an actual accepted page record with one independently changed scope fact.
    match kind:
        case "scope":
            changed = known_record.model_copy(update={"page_index": 1})
        case "grid":
            changed = known_record.model_copy(
                update={"settings": known_record.settings.model_copy(update={"grid_side": 2})}
            )
        case "allocation":
            changed = known_record.model_copy(
                update={"settings": known_record.settings.model_copy(update={"max_pixels": 7000})}
            )
        case "edge":
            changed = known_record.model_copy(update={"thumbnail_width": 385})
        case "upscale":
            changed = known_record.model_copy(update={"thumbnail_width": 101})
        case "box":
            changed = known_record.model_copy(update={"cropbox": (0, 0, 0, 80)})
        case _:
            assert_never(kind)
    # When those serialized facts are parsed rather than trusted as an in-memory model copy.
    with pytest.raises(ValidationError):
        # Then mismatched settings, page geometry or thumbnail units remain explicit failures.
        _ = PageAppearance.model_validate_json(changed.model_dump_json())


@pytest.mark.parametrize("kind", ["reversed", "area", "dark-count", "empty-fraction"])
def test_invalid_cell_never_becomes_an_observed_proportion(
    kind: Literal["reversed", "area", "dark-count", "empty-fraction"],
) -> None:
    # Given a baseline empty cell and one impossible serialized measurement claim.
    original = PixelCell(
        row=0, column=0, box=(0, 0, 0, 0), pixels=0, dark_pixels=0, dark_fraction=None
    )
    match kind:
        case "reversed":
            changed = original.model_copy(update={"box": (1, 0, 0, 0)})
        case "area":
            changed = original.model_copy(update={"pixels": 1})
        case "dark-count":
            changed = original.model_copy(update={"dark_pixels": 1})
        case "empty-fraction":
            changed = original.model_copy(update={"dark_fraction": 0.0})
        case _:
            assert_never(kind)
    # When the cell is parsed at its external boundary.
    with pytest.raises(ValidationError):
        # Then absence and zero are not interchangeable and bounds cannot invent sample area.
        _ = PixelCell.model_validate_json(changed.model_dump_json())


@pytest.mark.parametrize("mode", ["L", "RGBA"])
def test_non_rgb_input_refuses_the_pixel_measurement_boundary(mode: Literal["L", "RGBA"]) -> None:
    # Given pixels from a different color/alpha interpretation.
    # When they are presented as standardized whole-page RGB appearance.
    with Image.new(mode, (4, 4)) as image, pytest.raises(AppearanceError, match="bounded RGB"):
        # Then no descriptors are produced under the wrong declared colorspace.
        _ = measure_pixels(image, AppearanceSettings())


def test_dark_threshold_has_an_exact_exclusive_upper_boundary() -> None:
    # Given two exact grayscale RGB pixels on opposite sides of the declared245threshold.
    with Image.new("RGB", (2, 1)) as image:
        image.putpixel((0, 0), (244, 244, 244))
        image.putpixel((1, 0), (245, 245, 245))
        # When full-render pixels are measured with a two-cell side.
        measured = measure_pixels(image, AppearanceSettings(grid_side=2))
    # Then exactly one original pixel is below threshold and all cells reconcile.
    assert measured.summary.dark_pixels == 1
    assert measured.summary.dark_fraction == 0.5
    assert sum(cell.dark_pixels for cell in measured.summary.cells) == 1
