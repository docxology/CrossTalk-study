"""Exact-source offsets, normalization ambiguity, count preservation and layer boundaries."""

import pytest
from pydantic import ValidationError

from crosstalk.study_concordance import concordance
from crosstalk.study_concordance_records import ConcordanceSettings, KwicExample
from crosstalk.study_language import analyze_language
from crosstalk.study_language_records import StudyError

from .study_fixtures import source


def test_original_excerpt_when_casefold_and_ligature_change_length() -> None:
    # Given
    unit = source("one", "Intro Straße, ﬁrmware! End.")
    options = ConcordanceSettings(targets=("firmware",), context_tokens=1)
    # When
    example = concordance((unit,), options).terms[0].examples[0]
    # Then
    assert example.excerpt_status == "exact-original-text-excerpt"
    assert example.original_start is not None
    assert example.original_end is not None
    assert example.original_excerpt == unit.text[example.original_start : example.original_end]
    assert example.original_excerpt == "Straße, ﬁrmware! End"


def test_original_excerpt_when_nfkc_introduces_a_new_word() -> None:
    # Given
    unit = source("one", "\u3371")
    options = ConcordanceSettings(targets=("hpa",))
    # When
    result = concordance((unit,), options).terms[0]
    # Then
    assert result.occurrences == 1
    assert result.examples[0].excerpt_status == "normalized-context-only"
    assert result.examples[0].original_excerpt is None


def test_counts_when_example_cap_is_smaller_than_issue_frame() -> None:
    # Given
    units = tuple(source(str(index), "alpha alpha") for index in range(12))
    options = ConcordanceSettings(targets=("alpha",), examples_per_term_layer=3)
    # When
    result = concordance(units, options).terms[0]
    # Then
    assert (result.occurrences, result.matching_units, result.matching_issues) == (24, 12, 12)
    assert len(result.examples) == 3
    assert len({row.issue_id for row in result.examples}) == 3


def test_layer_when_native_and_ocr_have_different_observations() -> None:
    # Given
    units = (source("one", "alpha"), source("one", "beta beta", "ocr"))
    options = ConcordanceSettings(targets=("alpha",))
    # When
    result = concordance(units, options)
    # Then
    assert [(row.layer, row.occurrences, row.supplied_tokens) for row in result.terms] == [
        ("native", 1, 1),
        ("ocr", 0, 2),
    ]


def test_binding_when_same_units_are_used_by_language_and_kwic() -> None:
    # Given
    units = (source("one", "alpha beta"), source("two", "gamma", "ocr"))
    options = ConcordanceSettings(targets=("alpha",))
    # When
    observed = concordance(units, options).unit_frame_sha256
    # Then
    assert observed == analyze_language(units).input_sha256


def test_empty_when_no_source_units_are_supplied() -> None:
    # Given / When
    result = concordance((), ConcordanceSettings(targets=("alpha",)))
    # Then
    assert (result.units, result.terms) == (0, ())


def test_targets_when_an_unparsed_phrase_is_supplied() -> None:
    # Given
    options = ConcordanceSettings(targets=("two words",))
    # When / Then
    with pytest.raises(StudyError):
        _ = concordance((source("one", "two words"),), options)


def test_bound_when_token_selection_exceeds_declared_capacity() -> None:
    # Given
    options = ConcordanceSettings(targets=("alpha",), maximum_tokens=1)
    # When / Then
    with pytest.raises(StudyError):
        _ = concordance((source("one", "alpha beta"),), options)


def test_bound_when_source_iterable_exceeds_declared_capacity() -> None:
    # Given
    options = ConcordanceSettings(targets=("alpha",), maximum_units=1)
    units = (source("one", "alpha"), source("two", "alpha"))
    # When / Then
    with pytest.raises(StudyError):
        _ = concordance(units, options)


def test_identity_when_unit_is_repeated() -> None:
    # Given
    unit = source("one", "alpha")
    options = ConcordanceSettings(targets=("alpha",))
    # When / Then
    with pytest.raises(StudyError):
        _ = concordance((unit, unit), options)


def test_identity_when_two_ids_repeat_one_whole_page() -> None:
    # Given
    unit = source("one", "alpha")
    repeated = unit.model_copy(update={"unit_id": "another-id"})
    # When / Then
    with pytest.raises(StudyError, match="whole-page/region duplication"):
        _ = concordance((unit, repeated), ConcordanceSettings(targets=("alpha",)))


def test_identity_when_one_issue_combines_different_pdfs() -> None:
    # Given
    unit = source("one", "alpha")
    conflicting = source("two", "alpha").model_copy(update={"issue_id": "one"})
    # When / Then
    with pytest.raises(StudyError, match="multiple physical PDFs"):
        _ = concordance((unit, conflicting), ConcordanceSettings(targets=("alpha",)))


def test_identity_when_issue_aliases_repeat_one_pdf() -> None:
    # Given
    unit = source("one", "alpha")
    alias = source("two", "alpha").model_copy(update={"pdf_sha256": unit.pdf_sha256})
    # When / Then
    with pytest.raises(StudyError, match="physical PDF aliases"):
        _ = concordance((unit, alias), ConcordanceSettings(targets=("alpha",)))


def test_identity_when_distinct_explicit_regions_share_one_page() -> None:
    # Given
    unit = source("one", "alpha")
    left = unit.model_copy(update={"unit_id": "z-left", "region_id": "left"})
    right = unit.model_copy(update={"unit_id": "a-right", "region_id": "right"})
    # When
    run = concordance((left, right), ConcordanceSettings(targets=("alpha",)))
    result = run.terms[0]
    # Then
    assert (result.occurrences, result.matching_units, result.matching_issues) == (2, 2, 1)
    assert result.examples[0].unit_id == "a-right"
    assert result.examples[0].region_id == "right"
    assert result.examples[0].unit_text_sha256 == right.text_sha256
    assert "not verified reading order" in run.example_selection


def test_identity_when_one_region_is_repeated_under_different_ids() -> None:
    # Given
    region = source("one", "alpha").model_copy(update={"region_id": "left"})
    repeated = region.model_copy(update={"unit_id": "another-id"})
    # When / Then
    with pytest.raises(StudyError, match="repeated diagnostic region"):
        _ = concordance((region, repeated), ConcordanceSettings(targets=("alpha",)))


def test_record_when_normalized_context_claims_raw_offsets() -> None:
    # Given
    run = concordance((source("one", "alpha beta"),), ConcordanceSettings(targets=("alpha",)))
    row = run.terms[0].examples[0]
    tampered = row.model_dump() | {"excerpt_status": "normalized-context-only"}
    # When / Then
    with pytest.raises(ValidationError):
        _ = KwicExample.model_validate(tampered)


def test_target_when_duplicates_would_repeat_results() -> None:
    # Given / When / Then
    with pytest.raises(ValidationError):
        _ = ConcordanceSettings(targets=("alpha", "alpha"))
