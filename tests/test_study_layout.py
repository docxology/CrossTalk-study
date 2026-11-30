"""Real PDF layout, missing typography and exact geometric union controls."""

import hashlib
from pathlib import Path

import pytest

from crosstalk.study_language_records import StudyError
from crosstalk.study_layout import inspect_layout, rectangle_union_area
from crosstalk.study_layout_records import LayoutRequest, LayoutSettings, Rectangle

from .study_fixtures import generated_pdf


def test_union_when_rectangles_overlap_and_repeat() -> None:
    # Given
    first = Rectangle(x0=0, y0=0, x1=2, y1=2)
    second = Rectangle(x0=1, y0=1, x1=3, y1=3)
    # When
    area = rectangle_union_area((first, second, first))
    # Then
    assert area == 7


def test_geometry_when_pdf_is_rotated_and_cropped(tmp_path: Path) -> None:
    # Given
    pdf = tmp_path / "rotated.pdf"
    digest = generated_pdf(pdf, rotated=True)
    # When
    page = inspect_layout(LayoutRequest(pdf=pdf, pdf_sha256=digest, page_indices=(0,)))[0]
    # Then
    assert (page.rotation, page.unrotated_frame.x1, page.unrotated_frame.y1) == (90, 360, 440)
    assert page.displayed_rect == (0, 0, 440, 360)
    assert page.rotation_matrix != page.derotation_matrix


def test_typography_when_native_text_is_present(tmp_path: Path) -> None:
    # Given
    pdf = tmp_path / "native.pdf"
    digest = generated_pdf(pdf)
    # When
    page = inspect_layout(LayoutRequest(pdf=pdf, pdf_sha256=digest, page_indices=(0,)))[0]
    # Then
    assert page.text_status == "native-spans-observed"
    assert {font.size_points for font in page.fonts} == {10, 12}
    assert page.text_union_fraction is not None
    assert 0 < page.text_union_fraction < 1


def test_typography_when_page_has_no_native_spans(tmp_path: Path) -> None:
    # Given
    pdf = tmp_path / "blank.pdf"
    digest = generated_pdf(pdf, blank=True)
    # When
    page = inspect_layout(LayoutRequest(pdf=pdf, pdf_sha256=digest, page_indices=(0,)))[0]
    # Then
    assert page.text_status == "no-native-spans"
    assert page.median_character_weighted_size_points is None
    assert page.reported_bold_character_fraction is None
    assert page.text_union_fraction == 0


def test_union_when_declared_rectangle_capacity_is_exceeded(tmp_path: Path) -> None:
    # Given
    pdf = tmp_path / "bounded.pdf"
    digest = generated_pdf(pdf)
    settings = LayoutSettings(maximum_union_rectangles=1)
    # When
    page = inspect_layout(
        LayoutRequest(pdf=pdf, pdf_sha256=digest, page_indices=(0,), settings=settings)
    )[0]
    # Then
    assert page.union_status == "rectangle-capacity-refused"
    assert page.text_union_area_points_squared is None
    assert len(page.lines) == 3


def test_source_when_pdf_digest_is_stale(tmp_path: Path) -> None:
    # Given
    pdf = tmp_path / "changed.pdf"
    _ = generated_pdf(pdf)
    stale = hashlib.sha256(b"not the selected PDF").hexdigest()
    # When / Then
    with pytest.raises(StudyError):
        _ = inspect_layout(LayoutRequest(pdf=pdf, pdf_sha256=stale, page_indices=(0,)))


def test_source_when_terminal_path_is_alias(tmp_path: Path) -> None:
    # Given
    pdf = tmp_path / "source.pdf"
    digest = generated_pdf(pdf)
    alias = tmp_path / "alias.pdf"
    alias.symlink_to(pdf)
    # When / Then
    with pytest.raises(StudyError):
        _ = inspect_layout(LayoutRequest(pdf=alias, pdf_sha256=digest, page_indices=(0,)))
