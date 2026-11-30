from dataclasses import asdict

import pytest

from crosstalk.study_edition_analysis import (
    contrast_by_group,
    count_agreement,
    paired_estimate,
    partition_delta,
)


def test_topic_contrast_uses_disjoint_denominators() -> None:
    assert partition_delta((5, 10), (4, 5)) == pytest.approx(0.6)
    assert partition_delta((5, 10), (5, 10)) is None
    assert partition_delta((2, 10), (0, 0)) is None
    with pytest.raises(ValueError, match="nested"):
        partition_delta((2, 10), (3, 5))
    with pytest.raises(ValueError, match="nested"):
        partition_delta((2, 10), (2, 11))


def test_candidate_agreement_does_not_cancel_errors() -> None:
    result = count_agreement({"a": (10, 6), "b": (4, 8), "c": (1, 1)})
    assert asdict(result) == {
        "issues": 3,
        "exact": 1,
        "under": 1,
        "over": 1,
        "mean_absolute_count_difference": 8 / 3,
        "maximum_absolute_count_difference": 4,
    }
    for invalid in ({}, {"a": (0, -1)}):
        with pytest.raises(ValueError, match="nonnegative"):
            count_agreement(invalid)


def test_whole_pdf_resampling_and_eligibility() -> None:
    assert paired_estimate(()).mean is None
    assert paired_estimate((1.0,)).lower is None
    values = tuple(float(value) for value in range(12))
    result = paired_estimate(values)
    assert result == paired_estimate(values)
    assert result.mean == 5.5
    assert result.lower is not None
    assert result.lower < 5.5
    assert result.upper is not None
    assert result.upper > 5.5
    with pytest.raises(ValueError, match="nonfinite"):
        paired_estimate((float("inf"),))


def test_contrast_is_deterministic_across_input_order() -> None:
    rows = tuple(("front", f"sha-{index}", index / 10) for index in range(12))
    assert contrast_by_group(rows) == contrast_by_group(tuple(reversed(rows)))
    with pytest.raises(ValueError, match="duplicate"):
        contrast_by_group((*rows, rows[0]))
