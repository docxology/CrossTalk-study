"""Effect symmetry, cluster units, unavailable denominators and repeatable diagnostics."""

import math

import pytest
from pydantic import ValidationError

from crosstalk.study_language import analyze_language
from crosstalk.study_language_records import ContrastPlan, CountComparison, StudyError
from crosstalk.study_statistics import compare_language, g_squared, log2_rate_ratio

from .study_fixtures import source


def test_score_when_cohorts_have_identical_rates() -> None:
    # Given
    counts = CountComparison(count_a=5, count_b=10, tokens_a=50, tokens_b=100)
    # When
    score = g_squared(counts)
    # Then
    assert score == pytest.approx(0)


def test_effect_when_cohorts_are_reversed() -> None:
    # Given
    first = CountComparison(count_a=20, count_b=2, tokens_a=100, tokens_b=80)
    reverse = CountComparison(count_a=2, count_b=20, tokens_a=80, tokens_b=100)
    # When
    observed = log2_rate_ratio(first), log2_rate_ratio(reverse)
    # Then
    assert observed[0] == pytest.approx(-observed[1])
    assert g_squared(first) == pytest.approx(g_squared(reverse))


def test_effect_when_one_cell_has_zero_hits() -> None:
    # Given
    counts = CountComparison(count_a=5, count_b=0, tokens_a=10, tokens_b=10)
    # When
    result = log2_rate_ratio(counts)
    # Then
    assert result == pytest.approx(math.log2(11))


def test_interval_when_many_units_belong_to_one_issue() -> None:
    # Given
    first = source("one", "alpha beta")
    peer = first.model_copy(update={"unit_id": "one-1", "page_index": 1})
    run = analyze_language((first, peer, source("two", "beta beta")))
    plan = ContrastPlan(
        name="unit-control",
        layer="native",
        cohort_a=("one",),
        cohort_b=("two",),
        minimum_total_count=1,
        minimum_observed_issues=1,
    )
    # When
    result = compare_language(run, plan)
    # Then
    assert (len(result.eligible_a), len(result.eligible_b)) == (1, 1)
    assert all(row.lower is None and row.upper is None for row in result.terms)


def test_interval_when_real_issue_clusters_meet_local_gate() -> None:
    # Given
    rows = tuple(source("a" + str(i), "alpha " * (i + 2) + "beta") for i in range(3))
    rows += tuple(source("b" + str(i), "beta " * (i + 2) + "alpha") for i in range(3))
    run = analyze_language(rows)
    plan = ContrastPlan(
        name="cluster-control",
        layer="native",
        cohort_a=("a0", "a1", "a2"),
        cohort_b=("b0", "b1", "b2"),
        minimum_total_count=1,
        minimum_cluster_issues=2,
        resamples=100,
    )
    # When
    results = compare_language(run, plan), compare_language(run, plan)
    # Then
    assert results[0] == results[1]
    assert all(row.interval_status == "available-diagnostic" for row in results[0].terms)
    assert all(
        row.lower is not None and row.upper is not None and row.lower <= row.upper
        for row in results[0].terms
    )


def test_cohort_when_issue_is_absent_from_selected_layer() -> None:
    # Given
    run = analyze_language((source("one", "alpha"), source("two", "beta", "ocr")))
    plan = ContrastPlan(name="absent-layer", layer="native", cohort_a=("one",), cohort_b=("two",))
    # When / Then
    with pytest.raises(StudyError):
        _ = compare_language(run, plan)


def test_cohort_when_only_zero_token_issues_remain() -> None:
    # Given
    run = analyze_language((source("one", ""), source("two", "beta")))
    plan = ContrastPlan(name="zero-control", layer="native", cohort_a=("one",), cohort_b=("two",))
    # When / Then
    with pytest.raises(StudyError):
        _ = compare_language(run, plan)


def test_cohort_when_issue_identity_overlaps() -> None:
    # Given / When / Then
    with pytest.raises(ValidationError):
        _ = ContrastPlan(name="overlap", layer="native", cohort_a=("same",), cohort_b=("same",))
