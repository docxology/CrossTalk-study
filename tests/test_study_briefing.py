"""Actual vector conversion, replay and glyph bounds for authored presentation controls only."""

import xml.etree.ElementTree as ET

import pymupdf
from pydantic import TypeAdapter

from crosstalk.study_briefing import briefing_abstracts
from crosstalk.study_layout_records import Rectangle
from crosstalk.study_presentation_native import render_vector
from crosstalk.study_presentation_paint import color
from crosstalk.study_presentation_xml import painted_nodes

from .graphical_fixtures import abstract_inputs
from .presentation_fixtures import request
from .vector_fixtures import vector_pdf


def test_briefing_when_four_mixed_size_pages_are_rendered_twice() -> None:
    # Given
    data = abstract_inputs()
    # When
    figures, replay = briefing_abstracts(data), briefing_abstracts(data)
    # Then
    assert len(figures) == 4
    assert tuple(figure.svg for figure in figures) == tuple(figure.svg for figure in replay)
    for index, figure in enumerate(figures):
        raw = vector_pdf(figure.svg.encode())
        assert raw == vector_pdf(replay[index].svg.encode())
        assert "RESEARCH BRIEF" in figure.svg
        assert "FOCUS:" in figure.svg
        assert "#b00020" in figure.svg
        with pymupdf.open(stream=raw, filetype="pdf") as document:
            page = document[0]
            bounds = Rectangle.model_validate(getattr(page, "rect"), from_attributes=True)  # noqa: B009 -- Native vector geometry boundary.
            blocks = TypeAdapter(
                list[tuple[float, float, float, float, str, int, int]]
            ).validate_python(
                getattr(page, "get_text")("blocks")  # noqa: B009 -- Read actual converted text/bounds.
            )
            assert sum(len(row[4]) for row in blocks) > 400
            assert all(
                bounds.x0 <= row[0] < row[2] <= bounds.x1
                and bounds.y0 <= row[1] < row[3] <= bounds.y1
                for row in blocks
            )


def test_palette_when_briefing_pages_have_only_gray_and_declared_red_paints() -> None:
    # Given / When
    figures = briefing_abstracts(abstract_inputs())
    # Then
    for figure in figures:
        # Authored passive hatch patterns are checked directly.
        root = ET.fromstring(figure.svg)  # noqa: S314 -- Generated authored SVG only, no external input.
        paints = tuple(color(value)[0] for node in painted_nodes(root) for _, value in node.values)
        assert all(
            paint is None or paint == "#b00020" or paint[1:3] == paint[3:5] == paint[5:7]
            for paint in paints
        )
        assert "classification" not in figure.caption.casefold()


def test_caption_when_eligibility_and_exclusion_counts_are_directly_named() -> None:
    # Given / When
    figures = briefing_abstracts(abstract_inputs())
    # Then
    assert "90 native" in figures[1].caption
    assert "20 OCR" in figures[1].caption
    assert "30 and 3" in figures[1].caption
    assert "observed zero" in figures[2].caption
    assert all("Pending" not in figure.svg for figure in figures)


def test_font_bounds_when_all_four_actual_vectors_use_the_final_content_width() -> None:
    # Given
    figures = briefing_abstracts(abstract_inputs())
    # When
    actual = tuple(
        render_vector(figure.svg.encode(), request(figure.svg.encode())) for figure in figures
    )
    # Then
    assert all(
        row.observation.minimum_print_font_points is not None
        and row.observation.minimum_print_font_points >= 8
        for row in actual
    )
    assert all(
        row.observation.text_spans > 20
        and row.observation.width_pixels * row.observation.height_pixels <= 8_000_000
        for row in actual
    )
