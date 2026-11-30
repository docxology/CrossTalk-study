"""Real vector/native RGB controls test data preservation and presentation refusals."""

import hashlib

import pytest

from crosstalk.study_language_records import StudyError
from crosstalk.study_presentation import restyle_svg
from crosstalk.study_presentation_native import render_vector
from crosstalk.study_presentation_xml import parse, semantics

from .presentation_fixtures import plot, request
from .vector_fixtures import vector_pdf


def test_derivative_when_exact_annotations_are_approved_and_native_render_replays() -> None:
    # Given
    raw = plot()
    selected = request(raw)
    # When
    result, replay = restyle_svg(raw, selected), restyle_svg(raw, selected)
    # Then
    assert result.figure.svg == replay.figure.svg
    assert result.receipt == replay.receipt
    assert result.source_png == replay.source_png
    assert result.presented_png == replay.presented_png
    assert vector_pdf(result.figure.svg.encode()) == vector_pdf(replay.figure.svg.encode())
    assert result.receipt.source_render.svg_sha256 == hashlib.sha256(raw).hexdigest()
    assert (
        result.receipt.presented_render.svg_sha256
        == hashlib.sha256(result.figure.svg.encode()).hexdigest()
    )
    assert (
        result.receipt.approved_attribute_text_sha256
        == result.receipt.presented_attribute_text_sha256
    )
    assert result.receipt.presented_render.minimum_print_font_points is not None
    assert result.receipt.presented_render.minimum_print_font_points >= 8


def test_red_when_reserved_source_pixels_are_clear_and_original_mark_forms_differ() -> None:
    # Given
    raw = plot()
    # When
    result = restyle_svg(raw, request(raw, red=True))
    # Then
    assert result.receipt.source_legend_pixels_different_from_canvas == 0
    assert result.receipt.red_channel == "pooled"
    assert ("pooled", "#008080", "#b00020") in result.receipt.channel_mapping
    assert "Red: pooled" in result.figure.svg
    assert "#b00020" in result.figure.svg


def test_refusal_when_actual_source_pixels_occupy_the_reserved_legend() -> None:
    # Given
    raw = plot(busy=True)
    # When / Then
    with pytest.raises(StudyError, match="sampled source pixels"):
        _ = restyle_svg(raw, request(raw, red=True))


@pytest.mark.parametrize("size", ["8", "14"])
def test_refusal_when_actual_native_text_is_too_small_at_print_width(size: str) -> None:
    # Given
    raw = plot().replace(b'font-size="22"', ('font-size="' + size + '"').encode())
    # When / Then
    with pytest.raises(StudyError, match="print size"):
        _ = render_vector(raw, request(raw))


def test_refusal_when_native_parser_bounds_extend_outside_the_page() -> None:
    # Given
    raw = plot().replace(b'x="40" y="80"', b'x="1190" y="80"')
    # When / Then
    with pytest.raises(StudyError, match="text bounds"):
        _ = render_vector(raw, request(raw))


def test_refusal_when_actual_render_target_exceeds_its_finite_bound() -> None:
    # Given
    raw = plot()
    selected = request(raw).model_copy(update={"maximum_render_pixels": 100})
    # When / Then
    with pytest.raises(StudyError, match="pixel bound"):
        _ = render_vector(raw, selected)


def test_nested_tree_when_only_one_canonical_semantic_serialization_is_used() -> None:
    # Given
    raw = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        + "<g>" * 60
        + '<text x="10" y="40" font-family="Courier">a"\\b</text>'
        + "</g>" * 60
        + "</svg>"
    ).encode()
    # When
    digest = semantics(parse(raw, 100))
    # Then
    assert len(digest) == 64
    assert digest != semantics(parse(raw.replace(b"Courier", b"Helvetica"), 100))
