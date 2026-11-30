"""Independent count controls for display filtering, boundary restarts and issue deletion."""

import math
import xml.etree.ElementTree as ET

import pytest
from pydantic import ValidationError

from crosstalk.study_content import content_diagnostics
from crosstalk.study_content_figures import adjacent_pair_figure, content_frequency_figure
from crosstalk.study_content_records import ContentSettings, SupportedPair
from crosstalk.study_language import analyze_language
from crosstalk.study_language_records import StudyError

from .study_fixtures import source


def test_display_when_stopwords_are_hidden_still_uses_all_tokens() -> None:
    # Given
    units = (source("one", "the the systems engineering"), source("two", "the systems engineering"))
    options = ContentSettings(minimum_issue_support=2, minimum_pair_count=1)
    # When
    run = content_diagnostics(units, options)
    layer = run.layers[0]
    term = next(row for row in layer.terms if row.frequency.term == "systems")
    # Then
    assert layer.tokens == 7
    assert all(row.frequency.term != "the" for row in layer.terms)
    assert term.frequency.count == 2
    assert term.frequency.per_1000_tokens == pytest.approx(2000 / 7)
    assert (term.frequency.observed_issues, term.frequency.eligible_issues) == (2, 2)
    assert run.unit_frame_sha256 == analyze_language(units).input_sha256


def test_pairs_when_issue_support_and_deletion_have_known_values() -> None:
    # Given
    units = (
        source("one", "systems engineering systems engineering"),
        source("two", "systems testing systems engineering"),
        source("three", "systems engineering"),
    )
    options = ContentSettings(minimum_issue_support=2, minimum_pair_count=1)
    # When
    layer = content_diagnostics(units, options).layers[0]
    pair = next(row for row in layer.pairs if (row.left, row.right) == ("systems", "engineering"))
    # Then
    assert (pair.count, pair.observed_issues, pair.eligible_pair_issues) == (4, 3, 3)
    assert pair.maximum_issue_count_share == 0.5
    assert (pair.left_opportunities, pair.right_opportunities, pair.total_pair_opportunities) == (
        5,
        4,
        7,
    )
    assert pair.log_dice == pytest.approx(14 + math.log2(8 / 9))
    assert pair.deletion_eligible_issues == 3
    assert [(row.issue_id, row.count) for row in pair.issue_counts] == [
        ("one", 2),
        ("three", 1),
        ("two", 1),
    ]
    assert pair.leave_one_issue_out_log_dice_min == pytest.approx(14 + math.log2(4 / 5))
    assert pair.leave_one_issue_out_log_dice_max == pytest.approx(14.0)


def test_boundaries_when_separate_pages_cannot_form_an_adjacent_pair() -> None:
    # Given
    first = source("one", "systems")
    second = first.model_copy(update={"unit_id": "one-1", "page_index": 1, "text": "engineering"})
    # When
    measured = content_diagnostics(
        (first, second), ContentSettings(minimum_issue_support=1, minimum_pair_count=1)
    ).layers[0]
    # Then
    assert measured.tokens == 2
    assert (measured.pair_opportunities, measured.eligible_pair_issues, measured.pairs) == (
        0,
        0,
        (),
    )


def test_deletion_when_only_one_issue_has_opportunities_is_undefined() -> None:
    # Given / When
    measured = content_diagnostics(
        (source("one", "systems engineering"),),
        ContentSettings(minimum_issue_support=1, minimum_pair_count=1),
    ).layers[0]
    # Then
    assert measured.pairs[0].deletion_eligible_issues == 0
    assert measured.pairs[0].leave_one_issue_out_log_dice_min is None
    assert measured.pairs[0].leave_one_issue_out_log_dice_max is None


def test_layers_when_ocr_and_native_counts_are_not_fused() -> None:
    # Given / When
    run = content_diagnostics(
        (source("one", "systems engineering"), source("one", "systems systems", "ocr")),
        ContentSettings(minimum_issue_support=1, minimum_pair_count=1),
    )
    # Then
    assert [(row.layer, row.tokens, row.terms[0].frequency.count) for row in run.layers] == [
        ("native", 2, 1),
        ("ocr", 2, 2),
    ]


def test_capacity_when_pair_vocabulary_exceeds_explicit_limit() -> None:
    # Given / When / Then
    with pytest.raises(StudyError, match="capacity"):
        _ = content_diagnostics(
            (source("one", "alpha beta gamma"),), ContentSettings(maximum_distinct_pairs=1)
        )


def test_figures_when_screen_has_no_eligible_matches_are_explicit() -> None:
    # Given
    run = content_diagnostics((source("one", "the and"),))
    # When
    figures = (content_frequency_figure(run, "native"), adjacent_pair_figure(run, "native"))
    # Then
    for figure in figures:
        root = ET.fromstring(figure.svg)  # noqa: S314 -- Parse only generated inert SVG in this test.
        assert root.attrib["viewBox"] == "0 0 1000 680"
        assert "No " in figure.svg
        assert run.unit_frame_sha256 in figure.svg


def test_concentration_when_one_long_issue_contains_all_term_hits() -> None:
    # Given
    units = (source("one", "security security security"), source("two", "systems engineering"))
    # When
    layer = content_diagnostics(units, ContentSettings(minimum_issue_support=1)).layers[0]
    term = next(row for row in layer.terms if row.frequency.term == "security")
    # Then
    assert term.maximum_issue_count_share == 1.0
    assert term.maximum_issue_ids == ("one",)
    assert term.frequency.issue_prevalence == 0.5
    assert term.frequency.deviation_from_token_share == pytest.approx(0.4)


def test_record_when_issue_support_does_not_sum_to_pair_count() -> None:
    # Given
    run = content_diagnostics(
        (source("one", "systems engineering"),),
        ContentSettings(minimum_issue_support=1, minimum_pair_count=1),
    )
    tampered = run.layers[0].pairs[0].model_dump() | {"count": 2}
    # When / Then
    with pytest.raises(ValidationError, match="support or opportunity counts"):
        _ = SupportedPair.model_validate(tampered)


def test_record_when_single_issue_deletion_is_falsely_reported_available() -> None:
    # Given
    run = content_diagnostics(
        (source("one", "systems engineering"),),
        ContentSettings(minimum_issue_support=1, minimum_pair_count=1),
    )
    tampered = run.layers[0].pairs[0].model_dump() | {
        "leave_one_issue_out_log_dice_min": 14.0,
        "leave_one_issue_out_log_dice_max": 14.0,
    }
    # When / Then
    with pytest.raises(ValidationError, match="deletion range"):
        _ = SupportedPair.model_validate(tampered)


@pytest.mark.parametrize("entry", ["Software", "two words", ""])
def test_stoplist_when_custom_entries_are_not_single_normalized_tokens(entry: str) -> None:
    # Given
    options = ContentSettings(stoplist=(entry,), minimum_issue_support=1)
    # When / Then
    with pytest.raises(StudyError, match="existing-normalization tokens"):
        _ = content_diagnostics((source("one", "software engineering"),), options)
