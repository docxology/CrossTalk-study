"""Real native renders test source geometry, visible paint and exact pixel denominators."""

import hashlib
import io

import pymupdf
import pytest
from PIL import Image

from crosstalk.appearance_records import AppearanceError, AppearanceSettings
from crosstalk.appearance_render import render_pdf_bytes

from .pdf_fixtures import empty_pdf, vector_pdf


def test_vector_only_pdf_has_measured_paint_without_any_embedded_asset() -> None:
    # Given an actual half-black vector page and no embedded-image source.
    raw = vector_pdf()
    digest = hashlib.sha256(raw).hexdigest()
    with pymupdf.open(stream=raw, filetype="pdf") as document:
        assert not document[0].get_images()
    # When appearance is rendered independently of every image-reference provider.
    result = render_pdf_bytes(raw, 0, AppearanceSettings())
    # Then known full-render counts, entropy and exact grid partitions are recovered.
    record = result.record
    assert record.source_pdf_sha256 == digest
    assert (record.pixels.width, record.pixels.height) == (100, 80)
    assert record.pixels.pixels == 8000
    assert record.pixels.dark_pixels == 4000
    assert record.pixels.dark_fraction == 0.5
    assert record.pixels.grayscale_entropy_bits == 1
    assert record.pixels.mean_rgb == (127.5, 127.5, 127.5)
    assert tuple(cell.dark_fraction for cell in record.pixels.cells[:4]) == (1, 1, 0, 0)
    assert hashlib.sha256(raw).hexdigest() == digest


def test_transparent_vector_paint_is_composited_on_explicit_white() -> None:
    # Given a real translucent red vector shape occupying half the page.
    raw = vector_pdf(translucent=True)
    # When the native final-page appearance is measured with alpha disabled.
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    # Then the other half stays white and the painted half has blended RGB samples.
    assert record.settings.background == "white"
    assert record.pixels.dark_fraction == 0.5
    assert record.pixels.mean_rgb[0] == 255
    assert 185 <= record.pixels.mean_rgb[1] <= 195
    assert record.pixels.mean_rgb[1] == record.pixels.mean_rgb[2]


def test_cropbox_and_rotation_are_applied_without_modifying_original_bytes() -> None:
    # Given a known source whose visible crop is80x60points and rotation is90degrees.
    raw = vector_pdf(cropped_rotated=True)
    digest = hashlib.sha256(raw).hexdigest()
    # When the visible physical page is rendered with its actual native frame.
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    # Then rotated dimensions and original boxes remain explicit and source bytes stay exact.
    assert (record.pixels.width, record.pixels.height) == (60, 80)
    assert record.rotation == 90
    assert record.cropbox == (10, 10, 90, 70)
    assert record.mediabox == (0, 0, 100, 80)
    assert hashlib.sha256(raw).hexdigest() == digest


def test_thumbnail_is_derived_from_exact_measured_pixels_and_has_its_own_units() -> None:
    # Given a half-black page with a64pixel thumbnail bound below the measured100pixel edge.
    raw = vector_pdf()
    # When the full render is measured and a bounded PNG is derived.
    result = render_pdf_bytes(raw, 0, AppearanceSettings(thumbnail_edge=64))
    # Then full-render counts stay8000while the independently identified PNG is64x51.
    assert result.record.pixels.pixels == 8000
    assert result.record.thumbnail_sha256 == hashlib.sha256(result.thumbnail_png).hexdigest()
    with Image.open(io.BytesIO(result.thumbnail_png)) as image:
        assert image.format == "PNG"
        assert image.size == (64, 51)
        assert image.size == (result.record.thumbnail_width, result.record.thumbnail_height)


def test_small_native_render_retains_empty_grid_cells_as_unavailable_fractions() -> None:
    # Given a real3x2pixel blank page and a4x4grid.
    raw = empty_pdf(3, 2)
    # When every pixel is assigned to its exact integer partition.
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    # Then six pixels reconcile and empty cells have no fabricated zero denominator.
    assert record.pixels.pixels == 6
    assert sum(cell.pixels for cell in record.pixels.cells) == 6
    assert any(cell.pixels == 0 and cell.dark_fraction is None for cell in record.pixels.cells)
    assert record.pixels.grayscale_entropy_bits == 0


@pytest.mark.parametrize("page_index", [-1, 1])
def test_out_of_scope_physical_page_refuses_a_real_one_page_source(page_index: int) -> None:
    # Given a one-page original and a physical index outside its available scope.
    raw = vector_pdf()
    # When the invalid physical page is requested.
    with pytest.raises(AppearanceError, match="physical page"):
        # Then no appearance is invented for a different page.
        _ = render_pdf_bytes(raw, page_index, AppearanceSettings())


@pytest.mark.parametrize("raw", [b"", b"this is not a PDF"])
def test_empty_or_invalid_pdf_refuses_without_an_appearance_record(raw: bytes) -> None:
    # Given empty or malformed selected source bytes.
    # When a page appearance is requested.
    with pytest.raises(AppearanceError):
        # Then native/source failure remains explicit instead of becoming a blank observation.
        _ = render_pdf_bytes(raw, 0, AppearanceSettings())


def test_pdf_byte_bound_is_checked_before_opening_the_native_source() -> None:
    # Given a real PDF whose selected byte count exceeds a deliberately smaller bound.
    raw = vector_pdf()
    # When admission is requested under that exact declared bound.
    with pytest.raises(AppearanceError, match="byte bound"):
        # Then no source can enter appearance merely because it is a valid PDF.
        _ = render_pdf_bytes(raw, 0, AppearanceSettings(max_pdf_bytes=len(raw) - 1))


def test_pixel_allocation_bound_is_enforced_before_native_render(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given a real100x80PDF and a bound too small even before the rounding reserve.
    raw = vector_pdf()

    def forbidden_allocation(_page: pymupdf.Page, **_options: str) -> None:
        raise AssertionError("native rendering must not be called after allocation refusal")

    monkeypatch.setattr(pymupdf.Page, "get_pixmap", forbidden_allocation)
    # When the bounded preflight sees the original visible geometry.
    with pytest.raises(AppearanceError, match="prospective render"):
        # Then the observable native-allocation boundary is never reached.
        _ = render_pdf_bytes(raw, 0, AppearanceSettings(max_pixels=7000))
