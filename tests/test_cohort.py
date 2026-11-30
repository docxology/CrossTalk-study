"""Real generated source cohorts exercise independent post-selection eligibility gates."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from crosstalk.models import AcquisitionError
from crosstalk.native_layers.cohort import CohortSettings, summarize_layers
from crosstalk.native_layers.layers import measure_layers
from crosstalk.statistical_records import BootstrapSettings

from .test_layers import source_at, wrapper

if TYPE_CHECKING:
    from pathlib import Path


def test_layer_selection_reapplies_gate_after_zero_body_exclusion(tmp_path: Path) -> None:
    # Given ten distinct generated PDFs, one with only wrapper text and nine native bodies.
    inputs = tuple(
        source_at(
            tmp_path / str(index),
            (wrapper(), "may " * index + "software engineering" if index else ""),
            f"fixture-{index}",
        )
        for index in range(10)
    )
    issues = tuple(measure_layers(identity, pages) for identity, pages in inputs)
    settings = BootstrapSettings(resamples=100)
    # When the named wrapper-excluded view sets its own resampling cohort.
    result = summarize_layers(
        issues, CohortSettings(view="native-minus-matched-repository-wrapper", bootstrap=settings)
    )
    # Then nine positive-denominator sources remain; ten raw-native issues cannot satisfy its gate.
    assert len(result.eligible_complete_nonzero_issue_ids) == 9
    assert result.zero_native_token_issue_ids == ("fixture-0",)
    assert all(interval.status == "below-resampling-gate" for interval in result.intervals)
    assert all(interval.lower is None and interval.upper is None for interval in result.intervals)


def test_whole_source_bootstrap_is_deterministic_and_order_independent(tmp_path: Path) -> None:
    # Given five distinct generated physical sources and a declared five-issue diagnostic gate.
    inputs = tuple(
        source_at(
            tmp_path / str(index), ("may " * index + "software engineering",), f"fixture-{index}"
        )
        for index in range(5)
    )
    issues = tuple(measure_layers(identity, pages) for identity, pages in inputs)
    settings = CohortSettings(
        view="raw-native", bootstrap=BootstrapSettings(resamples=100, minimum_issues=5)
    )
    # When the same source set arrives in opposite input order.
    forward, reverse = (
        summarize_layers(issues, settings),
        summarize_layers(tuple(reversed(issues)), settings),
    )
    # Then whole-issue resampling and every declared weighting remain byte-equivalent.
    assert forward == reverse
    assert all(interval.valid_resamples == 100 for interval in forward.intervals)
    assert {interval.weighting for interval in forward.intervals} == {
        "token-weighted",
        "equal-issue-weighted",
    }


def test_duplicate_source_cannot_inflate_resampling_units(tmp_path: Path) -> None:
    # Given the same actual generated issue twice.
    identity, pages = source_at(tmp_path, ("May software teams should test systems.",))
    issue = measure_layers(identity, pages)
    # When attempting a source-distinct cohort.
    with pytest.raises(AcquisitionError, match="source-duplicated"):
        _ = summarize_layers((issue, issue), CohortSettings(view="raw-native"))
    # Then duplicated physical bytes cannot satisfy any eligibility gate.


def test_empty_workflow_keeps_zero_denominators_unavailable() -> None:
    # Given an empty declared input frame.
    # When summarizing the wrapper-excluded restriction.
    result = summarize_layers(
        (), CohortSettings(view="native-minus-matched-repository-wrapper", native_rich=True)
    )
    # Then unknown rates and unavailable resampling are distinct from observed zeros.
    assert result.observed_physical_pages == 0
    assert result.observed_low_text_fraction is None
    assert all(interval.status == "no-eligible-data" for interval in result.intervals)
    assert all(interval.estimate is None for interval in result.intervals)


def test_conflicting_metadata_year_stays_outside_temporal_groups(tmp_path: Path) -> None:
    # Given a software fixture whose metadata year conflicts with its printed-title year.
    identity, pages = source_at(tmp_path, ("Software teams may test systems.",))
    identity = identity.model_copy(update={"issued": "1995-05"})
    issue = measure_layers(identity, pages)
    # When forming descriptive metadata-period availability counts.
    result = summarize_layers((issue,), CohortSettings(view="raw-native"))
    # Then its native counts remain observed but no year group adopts the conflicting date.
    assert result.observed_native_tokens > 0
    assert result.metadata_periods == ()
    assert result.unknown_or_conflicting_date_issue_ids == ("fixture",)
