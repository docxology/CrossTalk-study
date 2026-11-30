"""Real vector geometry and denominator controls use no fabricated custody context."""

import hashlib
import xml.etree.ElementTree as ET

import pymupdf
import pytest
from pydantic import TypeAdapter, ValidationError

from crosstalk.study_graphical_abstracts import graphical_abstracts
from crosstalk.study_graphical_records import (
    AbstractHistogram,
    AbstractInputs,
    CorpusScope,
    DescriptorCoverage,
    EvidenceStage,
    NativeViewScope,
    VisualScope,
)
from crosstalk.study_layout_records import Rectangle

from .graphical_fixtures import abstract_inputs
from .vector_fixtures import vector_pdf


def test_four_pages_when_supplied_scope_has_distributions_and_readings() -> None:
    # Given
    data = abstract_inputs()
    expected = hashlib.sha256(data.model_dump_json().encode()).hexdigest()
    # When
    figures = graphical_abstracts(data)
    replayed = graphical_abstracts(data)
    # Then
    assert len(figures) == 4
    assert len({figure.svg for figure in figures}) == 4
    assert tuple(row.svg for row in figures) == tuple(row.svg for row in replayed)
    for index, figure in enumerate(figures):
        root = ET.fromstring(figure.svg)  # noqa: S314 -- Generated inert local SVG only.
        assert root.attrib["viewBox"] == ("0 0 1200 720" if index == 0 else "0 0 1200 1100")
        assert expected in figure.svg
        raw = vector_pdf(figure.svg.encode())
        assert raw == vector_pdf(replayed[index].svg.encode())
        with pymupdf.open(stream=raw, filetype="pdf") as document:
            page = document[0]
            frame = Rectangle.model_validate(getattr(page, "rect"), from_attributes=True)  # noqa: B009 -- Parse native page geometry.
            blocks = TypeAdapter(
                list[tuple[float, float, float, float, str, int, int]]
            ).validate_python(
                getattr(page, "get_text")("blocks")  # noqa: B009 -- Parse actual SVG-to-PDF text geometry.
            )
            assert sum(len(row[4]) for row in blocks) > 400
            assert all(
                frame.x0 <= row[0] < row[2] <= frame.x1 and frame.y0 <= row[1] < row[3] <= frame.y1
                for row in blocks
            )
            images = TypeAdapter(tuple[tuple[int, ...], ...]).validate_python(page.get_images())
            assert not images


def test_counts_when_corpus_frame_is_changed_are_dynamic() -> None:
    # Given
    data = abstract_inputs()
    old = graphical_abstracts(data)[0].svg
    changed_corpus = CorpusScope.model_validate(
        data.corpus.model_dump() | {"captured_catalog_rows": 8, "undated_catalog_rows": 2}
    )
    changed = AbstractInputs.model_validate(data.model_dump() | {"corpus": changed_corpus})
    # When
    updated = graphical_abstracts(changed)[0].svg
    # Then
    assert old != updated
    assert ">8</text>" in updated
    assert "undated 2" in updated


def test_missing_when_evidence_stage_count_is_unknown_is_not_zero() -> None:
    # Given
    data = abstract_inputs()
    first = data.literature.stages[0]
    unknown = EvidenceStage.model_validate(first.model_dump() | {"count": None})
    literature = data.literature.model_copy(
        update={"stages": (unknown, *data.literature.stages[1:])}
    )
    # When
    fourth = graphical_abstracts(data.model_copy(update={"literature": literature}))[3]
    # Then
    assert ">Unknown</text>" in fourth.svg
    assert "Provisional entries" in fourth.svg
    assert "human agreement" in fourth.svg


def test_histogram_when_bin_sum_cannot_account_for_eligible_units() -> None:
    # Given
    histogram = abstract_inputs().language.native.diversity
    # When / Then
    with pytest.raises(ValidationError, match="denominators"):
        _ = AbstractHistogram.model_validate(
            histogram.model_dump() | {"eligible_units": histogram.eligible_units + 1}
        )


def test_coverage_when_unavailable_pages_would_disappear_from_partition() -> None:
    # Given
    coverage = abstract_inputs().visual.appearance
    # When / Then
    with pytest.raises(ValidationError, match="partition"):
        _ = DescriptorCoverage.model_validate(coverage.model_dump() | {"refused_pages": 0})


def test_frames_when_ocr_units_are_added_to_native_physical_pages() -> None:
    # Given
    data = abstract_inputs()
    corpus = data.corpus.model_copy(
        update={
            "current_native_pages": data.language.native.supplied_units
            + data.language.ocr.supplied_units
        }
    )
    # When / Then
    with pytest.raises(ValidationError, match="source-family/date counts disagree"):
        _ = AbstractInputs.model_validate(data.model_dump() | {"corpus": corpus})


def test_historical_when_a_calendar_expected_count_is_inserted() -> None:
    # Given
    corpus = abstract_inputs().corpus
    # When / Then
    with pytest.raises(ValidationError):
        _ = CorpusScope.model_validate(corpus.model_dump() | {"historical_expected_issues": 300})


def test_union_when_no_native_rectangles_is_observed_zero_not_missing() -> None:
    # Given
    data = abstract_inputs()
    visual = data.visual
    # When
    third = graphical_abstracts(data)[2]
    # Then
    assert (
        visual.native_union_fraction.eligible_units
        == visual.layout.measured_pages - visual.native_union_refused_pages
    )
    assert visual.native_union_fraction.unavailable_units == visual.native_union_refused_pages
    assert visual.reported_font_size.unavailable_units == visual.no_native_span_pages
    assert visual.native_union_fraction.bins[0].count >= visual.no_native_span_pages
    assert "union = 0" in third.svg


def test_union_when_known_empty_sets_are_silently_labelled_unavailable() -> None:
    # Given
    visual = abstract_inputs().visual
    histogram = visual.native_union_fraction
    wrong_bins = (histogram.bins[0].model_copy(update={"count": 10}), *histogram.bins[1:])
    conditional = AbstractHistogram.model_validate(
        histogram.model_dump()
        | {
            "bins": wrong_bins,
            "eligible_units": histogram.eligible_units - visual.no_native_span_pages,
            "unavailable_units": histogram.unavailable_units + visual.no_native_span_pages,
        }
    )
    # When / Then
    with pytest.raises(ValidationError, match="descriptor cohorts"):
        _ = VisualScope.model_validate(visual.model_dump() | {"native_union_fraction": conditional})


@pytest.mark.parametrize(
    ("field", "value"), [("units", 121), ("tokens", 60_001), ("positive_token_issues", 6)]
)
def test_native_view_when_a_subset_exceeds_the_raw_frame(field: str, value: int) -> None:
    # Given
    data = abstract_inputs()
    first = data.language.native_views[0]
    view = NativeViewScope.model_validate(first.model_dump() | {field: value})
    language = data.language.model_copy(
        update={"native_views": (view, *data.language.native_views[1:])}
    )
    # When / Then
    with pytest.raises(ValidationError, match="source frames"):
        _ = AbstractInputs.model_validate(data.model_dump() | {"language": language})


@pytest.mark.parametrize(("field", "value"), [("units", 4), ("tokens", 0), ("tokens", 3)])
def test_native_view_when_local_pages_and_tokens_cannot_support_positive_issues(
    field: str, value: int
) -> None:
    # Given
    view = abstract_inputs().language.native_views[0]
    # When / Then
    with pytest.raises(ValidationError, match="native view counts"):
        _ = NativeViewScope.model_validate(view.model_dump() | {field: value})


def test_native_view_when_repeated_labels_could_look_like_distinct_selections() -> None:
    # Given
    data = abstract_inputs()
    first, second, third = data.language.native_views
    duplicate = second.model_copy(update={"label": first.label})
    language = data.language.model_copy(update={"native_views": (first, duplicate, third)})
    # When / Then
    with pytest.raises(ValidationError, match="source frames"):
        _ = AbstractInputs.model_validate(data.model_dump() | {"language": language})
