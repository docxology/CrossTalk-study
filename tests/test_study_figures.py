"""Real SVG/PDF conversion, source metadata and finite empty/single-layer controls."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pymupdf
from pydantic import TypeAdapter

from crosstalk.study_figures import (
    contrast_figure,
    diversity_figure,
    frequency_figure,
    layout_figure,
)
from crosstalk.study_language import analyze_language
from crosstalk.study_language_records import ContrastPlan
from crosstalk.study_layout import inspect_layout
from crosstalk.study_layout_records import LayoutRequest
from crosstalk.study_statistics import compare_language

from .study_fixtures import generated_pdf, source


def test_vector_when_layer_has_no_positive_text() -> None:
    # Given
    run = analyze_language((source("one", ""),))
    # When
    figure = frequency_figure(run, "native")
    # Then
    with pymupdf.open(stream=figure.svg.encode(), filetype="svg") as document:
        raw = TypeAdapter(bytes).validate_python(document.convert_to_pdf())
    with pymupdf.open(stream=raw, filetype="pdf") as document:
        assert (
            TypeAdapter(int).validate_python(
                getattr(document, "page_count")  # noqa: B009 -- Parse native page count.
            )
            == 1
        )
        assert (
            len(
                TypeAdapter(str).validate_python(
                    getattr(document[0], "get_text")()  # noqa: B009 -- Parse native extracted text.
                )
            )
            > 20
        )


def test_metadata_when_input_binding_changes() -> None:
    # Given
    run = analyze_language((source("one", "alpha beta gamma"),))
    # When
    root = ET.fromstring(diversity_figure(run, "native").svg)  # noqa: S314 -- Generated local SVG; no external XML input.
    metadata = root.find("{http://www.w3.org/2000/svg}metadata")
    # Then
    assert metadata is not None
    assert metadata.text is not None
    parsed = TypeAdapter(dict[str, str | dict[str, int]]).validate_python(json.loads(metadata.text))
    assert parsed["input_sha256"] == run.input_sha256


def test_layout_vector_when_rotated_source_is_selected(tmp_path: Path) -> None:
    # Given
    pdf = tmp_path / "layout.pdf"
    digest = generated_pdf(pdf, rotated=True)
    page = inspect_layout(LayoutRequest(pdf=pdf, pdf_sha256=digest, page_indices=(0,)))[0]
    # When
    figure = layout_figure(page)
    # Then
    with pymupdf.open(stream=figure.svg.encode(), filetype="svg") as document:
        assert (
            TypeAdapter(int).validate_python(
                getattr(document, "page_count")  # noqa: B009 -- Parse native page count.
            )
            == 1
        )


def test_effect_vector_when_all_intervals_are_unavailable() -> None:
    # Given
    run = analyze_language((source("one", "alpha alpha"), source("two", "beta beta")))
    plan = ContrastPlan(
        name="finite<&>control",
        layer="native",
        cohort_a=("one",),
        cohort_b=("two",),
        minimum_total_count=1,
        minimum_observed_issues=1,
    )
    result = compare_language(run, plan)
    # When
    root = ET.fromstring(contrast_figure(result).svg)  # noqa: S314 -- Generated local SVG; no external XML input.
    # Then
    circles = root.findall(".//{http://www.w3.org/2000/svg}circle")
    assert len(circles) == len(result.terms)
    assert all(440 <= float(row.attrib["cx"]) <= 920 for row in circles)
