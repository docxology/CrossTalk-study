import pytest

from crosstalk.study_cross_modal import CrossModalIssue, cross_modal_associations


def test_cross_modal_blocks_preserve_pairs_and_remove_shared_group_means() -> None:
    rows = tuple(
        CrossModalIssue(
            f"{year}-{index}",
            year,
            "cover",
            (year - 2000) + index / 100,
            ((year - 2000) / 20 + (1, 3, 0, 3, 1)[index] / 100, index / 5),
        )
        for year in (2000, 2010)
        for index in range(5)
    )
    result = cross_modal_associations(rows, ("confounded", "aligned"))
    assert result == cross_modal_associations(tuple(reversed(rows)), ("confounded", "aligned"))
    assert result.analyzed_pdfs == 10
    estimate = result.associations["confounded"]
    assert estimate.pooled is not None
    assert estimate.pooled > 0.99
    assert estimate.within_strata == pytest.approx(0, abs=1e-10)
    assert estimate.max_statistic_exceedance == 1
    assert result.associations["aligned"].within_strata == pytest.approx(1)


def test_cross_modal_handles_ineligible_and_constant_cells() -> None:
    rows = tuple(
        CrossModalIssue(str(index), 2010, "cover" if index < 5 else "newsletter", 0, (0,))
        for index in range(6)
    )
    result = cross_modal_associations(rows, ("family",))
    assert result.analyzed_pdfs == 5
    assert result.below_gate_strata == {"2010s newsletter": 1}
    assert result.associations["family"].within_strata is None
    assert result.associations["family"].max_statistic_exceedance is None
    with pytest.raises(ValueError, match="duplicate"):
        cross_modal_associations((*rows, rows[0]), ("family",))
    with pytest.raises(ValueError, match="measurements"):
        cross_modal_associations((CrossModalIssue("x", 2010, "cover", 0, (1.1,)),), ("family",))
    with pytest.raises(ValueError, match="families"):
        cross_modal_associations(rows, ())
