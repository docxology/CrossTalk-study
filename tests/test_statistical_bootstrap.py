"""Deterministic finite cluster arithmetic and declared missingness behavior."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from crosstalk.statistical_bootstrap import cluster_intervals, describe, percentile
from crosstalk.statistical_records import BootstrapSettings, IssueStatistic
from crosstalk.statistical_source import metadata_date


def _issue(index: int, hedges: int) -> IssueStatistic:
    return IssueStatistic(
        issue_id=f"issue-{index}",
        pdf_sha256=f"{index:064x}",
        page_artifact_sha256="f" * 64,
        title="Synthetic arithmetic unit",
        issued=None,
        date_status="missing",
        date_precision="unknown",
        metadata_year=None,
        metadata_decade=None,
        extraction_status="complete",
        pages=1,
        total_pdf_pages=1,
        extracted_page_fraction=1.0,
        raw_tokens=10,
        normalized_tokens=10,
        hedge_tokens=hedges,
        modal_tokens=hedges,
        hedge_per_1000=100.0 * hedges,
        modal_per_1000=100.0 * hedges,
        complete_windows=1,
        mean_window_ttr=0.5 + index / 20,
        low_text_pages=0,
        saved_distinct_assets=0,
        saved_occurrences=0,
        skipped_occurrences=0,
    )


def test_bootstrap_is_seeded_and_issue_order_invariant() -> None:
    # Given a declared five-issue empirical distribution.
    issues = tuple(_issue(index, index) for index in range(1, 6))
    config = BootstrapSettings(seed=42, resamples=100, minimum_issues=5)
    # When resampling that distribution in two caller orderings.
    first, second = (
        cluster_intervals(issues, config),
        cluster_intervals(tuple(reversed(issues)), config),
    )
    # Then canonical issue ordering yields exactly identical seeded diagnostics.
    assert first == second
    assert first[0].estimate == pytest.approx(300)
    assert first[0].lower is not None
    assert first[0].upper is not None
    assert first[0].lower < first[0].upper


def test_constant_rates_are_flagged_without_claiming_population_certainty() -> None:
    # Given different source units with identical issue rates.
    issues = tuple(_issue(index, 2) for index in range(1, 6))
    # When obtaining the conditional resampling distribution.
    result = cluster_intervals(issues, BootstrapSettings(resamples=100, minimum_issues=5))[0]
    # Then a zero-width empirical diagnostic is explicit, not hidden as general certainty.
    assert result.constant_issue_values
    assert result.diagnostic_interval_degenerate
    assert result.lower == pytest.approx(200)
    assert result.upper == pytest.approx(200)


@pytest.mark.parametrize("duplicate_identity", [True, False])
def test_duplicate_units_cannot_add_resampling_source_units(*, duplicate_identity: bool) -> None:
    # Given repeated issue identity or identical source bytes.
    first = _issue(1, 1)
    second = _issue(2, 2).model_copy(
        update={"issue_id": first.issue_id}
        if duplicate_identity
        else {"pdf_sha256": first.pdf_sha256}
    )
    # When attempting to treat both observations as separate clusters.
    with pytest.raises(ValueError, match="duplicate"):
        _ = cluster_intervals((first, second), BootstrapSettings())
    # Then duplicate publication/source units are refused.


def test_empty_frames_have_no_estimates_or_bounds() -> None:
    # Given no eligible source units.
    # When computing the declared three metrics.
    rows = cluster_intervals((), BootstrapSettings())
    # Then unknown denominators remain unavailable for every metric.
    assert all(row.status == "no-eligible-data" for row in rows)
    assert all(row.estimate is None for row in rows)
    assert all(row.lower is None for row in rows)
    assert all(row.valid_resamples == 0 for row in rows)


def test_descriptive_missingness_does_not_erase_zero() -> None:
    # Given one missing and two observed measurements including a real zero.
    # When summarizing observed units.
    row = describe((None, 0.0, 10.0), ("test", "source units"))
    # Then counts and quantiles retain the declared denominator distinction.
    assert row.observed_units == 2
    assert row.missing_units == 1
    assert row.minimum == 0
    assert row.median == 5
    assert describe((None,), ("empty", "source units")).mean is None


@pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan])
def test_nonfinite_measurements_refuse(value: float) -> None:
    # Given a nonfinite metric value.
    # When constructing a captured-population summary.
    with pytest.raises(ValueError, match="nonfinite"):
        _ = describe((value,), ("invalid", "source units"))
    # Then it cannot enter a typed JSON/CSV result.


def test_percentile_rejects_invalid_probability() -> None:
    # Given an out-of-range quantile request.
    # When evaluating the interpolation boundary.
    with pytest.raises(ValueError, match="finite"):
        _ = percentile((1.0,), 2.0)
    # Then no extrapolated statistical summary is produced.


def test_settings_cannot_disable_declared_source_issue_gate() -> None:
    # Given an attempted one-cluster inferential threshold.
    # When parsing settings.
    with pytest.raises(ValidationError):
        _ = BootstrapSettings(minimum_issues=1)
    # Then even an explicit override retains a declared multi-issue minimum.


@pytest.mark.parametrize(
    "case",
    [
        (None, "CrossTalk 2000", "missing", "unknown", None),
        ("n/a", "CrossTalk", "invalid", "unknown", None),
        ("2000-13", "CrossTalk", "invalid", "unknown", None),
        ("2000-01", "CrossTalk 2001", "conflict", "month", None),
        ("2000", "CrossTalk 1999-2000", "ambiguous", "year", None),
        ("2000-02-29", "CrossTalk 2000", "metadata-only", "day", 2000),
        ("2000", "CrossTalk", "metadata-only", "year", 2000),
    ],
)
def test_metadata_date_controls(case: tuple[str | None, str, str, str, int | None]) -> None:
    # Given declared source metadata and title evidence.
    issued, title, status, precision, year = case
    # When assigning descriptive date strata.
    observed = metadata_date(issued, title)
    # Then uncertain/conflicting dates remain outside temporal grouping.
    assert observed == (status, precision, year)
