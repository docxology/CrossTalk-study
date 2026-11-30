"""Real vector conversion checks every displayed text rectangle on full twelve-row plates."""

import pymupdf
from pydantic import TypeAdapter

from crosstalk.study_content import content_diagnostics
from crosstalk.study_content_figures import adjacent_pair_figure, content_frequency_figure
from crosstalk.study_content_records import ContentSettings
from crosstalk.study_layout_records import Rectangle

from .study_fixtures import source


def test_geometry_when_all_twelve_display_rows_are_populated() -> None:
    # Given
    vocabulary = tuple("technicalengineeringterm" + chr(97 + index) for index in range(12))
    units = tuple(
        source(str(index), " ".join(vocabulary) + " " + " ".join(vocabulary)) for index in range(5)
    )
    run = content_diagnostics(units, ContentSettings(minimum_issue_support=5, minimum_pair_count=1))
    figures = (content_frequency_figure(run, "native"), adjacent_pair_figure(run, "native"))
    # When / Then
    for figure in figures:
        with pymupdf.open(stream=figure.svg.encode(), filetype="svg") as vector:
            raw = TypeAdapter(bytes).validate_python(vector.convert_to_pdf())
        with pymupdf.open(stream=raw, filetype="pdf") as document:
            page = document[0]
            frame = Rectangle.model_validate(
                getattr(page, "rect"),  # noqa: B009 -- Parse the partial native dependency through its typed boundary.
                from_attributes=True,
            )
            blocks = TypeAdapter(
                list[tuple[float, float, float, float, str, int, int]]
            ).validate_python(getattr(page, "get_text")("blocks"))  # noqa: B009 -- Parse the partial native dependency through its typed boundary.
            assert blocks
            extracted = " ".join(row[4] for row in blocks)
            assert all(term in extracted for term in vocabulary)
            assert all(
                frame.x0 <= row[0] < row[2] <= frame.x1 and frame.y0 <= row[1] < row[3] <= frame.y1
                for row in blocks
            )
