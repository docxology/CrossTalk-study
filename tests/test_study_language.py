"""Behavioral source-layer, adjacency, denominator and capacity controls."""

import pytest

from crosstalk.study_language import analyze_language
from crosstalk.study_language_records import LanguageSettings, StudyError

from .study_fixtures import source


def test_layers_when_same_physical_page_has_native_and_ocr() -> None:
    # Given
    rows = (source("one", "alpha alpha"), source("one", "beta", "ocr"))
    # When
    result = analyze_language(rows)
    # Then
    assert [(row.layer, row.tokens) for row in result.layers] == [("native", 2), ("ocr", 1)]


def test_pair_count_when_units_are_adjacent_in_input() -> None:
    # Given
    first = source("one", "alpha beta")
    second = source("two", "gamma delta")
    # When
    measured = analyze_language((first, second), LanguageSettings(minimum_pair_count=1)).layers[0]
    # Then
    assert measured.pair_opportunities == 2
    assert {(row.left, row.right) for row in measured.adjacent_pairs} == {
        ("alpha", "beta"),
        ("gamma", "delta"),
    }


def test_diversity_when_window_has_discarded_tail() -> None:
    # Given
    rows = (source("one", "alpha alpha beta gamma tail"),)
    # When
    unit = analyze_language(rows, LanguageSettings(window_tokens=2)).layers[0].units[0]
    # Then
    assert (unit.complete_windows, unit.discarded_tokens, unit.mean_window_ttr) == (2, 1, 0.75)


def test_dispersion_when_word_is_confined_to_one_issue() -> None:
    # Given
    rows = (source("one", "alpha alpha"), source("two", "beta beta"))
    # When
    term = analyze_language(rows).layers[0].frequencies[0]
    # Then
    assert (term.observed_issues, term.eligible_issues, term.issue_prevalence) == (1, 2, 0.5)
    assert term.deviation_from_token_share == 0.5


def test_empty_text_when_native_issue_is_observed() -> None:
    # Given
    rows = (source("one", ""),)
    # When
    measured = analyze_language(rows).layers[0]
    # Then
    assert (measured.tokens, measured.zero_token_units, measured.eligible_issues) == (0, 1, 0)
    assert measured.units[0].mean_window_ttr is None
    assert measured.issues[0].tokens == 0


def test_input_digest_when_only_artifact_binding_changes() -> None:
    # Given
    original = source("one", "alpha")
    changed = original.model_copy(update={"layer_artifact_sha256": "2" * 64})
    # When
    runs = (analyze_language((original,)), analyze_language((changed,)))
    # Then
    assert runs[0].input_sha256 != runs[1].input_sha256


def test_overlap_when_page_and_region_are_both_selected() -> None:
    # Given
    page = source("one", "alpha beta")
    region = page.model_copy(update={"unit_id": "region", "region_id": "title", "text": "alpha"})
    # When / Then
    with pytest.raises(StudyError):
        _ = analyze_language((page, region))


def test_capacity_when_iterable_exceeds_declared_units() -> None:
    # Given
    rows = (source(str(index), "alpha") for index in range(3))
    # When / Then
    with pytest.raises(StudyError):
        _ = analyze_language(rows, LanguageSettings(maximum_units=2))


def test_normalization_when_unicode_has_ligature_and_casefold() -> None:
    # Given
    rows = (source("one", "Straße ﬁrmware FIRMWARE"),)
    # When
    counts = analyze_language(rows).layers[0].issues[0].terms
    # Then
    assert {row.term: row.count for row in counts} == {"strasse": 1, "firmware": 2}
