"""Check common-support weighting and a mixed-layer issue contrast."""

import pytest

from crosstalk.study_backlog import IssueTopic, needle_gap, standardized_topic_gaps


def test_standardizes_both_sides_to_one_supported_distribution() -> None:
    values = (
        IssueTopic("a", counted=False, rates=(0.0,)),
        IssueTopic("a", counted=True, rates=(0.5,)),
        IssueTopic("b", counted=False, rates=(1.0,)),
        IssueTopic("b", counted=True, rates=(0.0,)),
        IssueTopic("b", counted=True, rates=(0.0,)),
        IssueTopic("excluded", counted=True, rates=(1.0,)),
    )
    result = standardized_topic_gaps(values, 1)
    assert result["eligible_pdfs"] == 5
    assert result["outside_common_support"] == 1
    assert result["gap"] == pytest.approx([-0.4])


def test_layer_comparison_counts_issues_equally() -> None:
    result = needle_gap(((4, 2, 3, 0), (20, 0, 20, 20), (1, 1, 10, 0)))
    assert result["pdfs"] == 2
    assert result["mean_native_minus_ocr"] == pytest.approx(-0.25)
