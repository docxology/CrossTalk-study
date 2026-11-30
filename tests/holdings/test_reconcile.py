from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from crosstalk.holdings_reconcile import parse_issue_period, reconcile_holdings, record_sha256
from crosstalk.holdings_records import HoldingsDecision, HoldingsError, HoldingsInputs, InputBinding
from tests.holdings.fixtures import fixture_inputs

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("label", "months"),
    [
        ("CrossTalk / January 2001", (1,)),
        ("Nov/Dec 1995", (11, 12)),
        ("Dec//Nov 1995", (11, 12)),
        ("Sept-Oct 2013", (9, 10)),
        ("N/D 1995", (11, 12)),
    ],
)
def test_explicit_period_keeps_combined_months(label: str, months: tuple[int, ...]) -> None:
    # Given an explicit source label.
    # When its period is parsed.
    period = parse_issue_period(label)
    # Then only the named months occur.
    assert period is not None
    assert period.months == months


def test_special_period_and_unknown_labels_remain_distinct() -> None:
    # Given a source without an asserted printed month.
    # When the label is parsed.
    special = parse_issue_period("CrossTalk / Special Edition 1993")
    # Then no monthly expected grid is manufactured.
    assert special is not None
    assert special.kind == "special"
    assert special.months == ()
    assert parse_issue_period("1993") is None
    assert parse_issue_period("Autumn 1993") is None


def test_same_period_is_candidate_and_unlisted_year_unknown(tmp_path: Path) -> None:
    # Given independently listed and cataloged period labels.
    inputs = fixture_inputs(tmp_path)
    # When reconciliation runs without an identity decision.
    run = reconcile_holdings(inputs)
    # Then matching labels do not become verified historical identity.
    assert run.matches[0].status == "title-period-candidate"
    assert run.expected_historical_issue_total is None
    assert run.years[0].independent_listing_coverage == "unknown"
    assert run.years[0].listed_unmatched == 0


def test_missing_listing_and_catalog_only_rows_are_retained(tmp_path: Path) -> None:
    # Given a catalog row with a different explicitly printed period.
    inputs = fixture_inputs(tmp_path)
    peer = inputs.catalog[0].model_copy(update={"title": "CrossTalk / February 2001"})
    # When the independent January assertion is reconciled.
    run = reconcile_holdings(inputs.model_copy(update={"catalog": (peer,)}))
    # Then both the listed unmatched issue and catalog-only record remain explicit.
    assert run.matches[0].status == "listed-unmatched"
    assert run.catalog_only == (peer,)


def test_metadata_conflict_is_not_silently_corrected(tmp_path: Path) -> None:
    # Given matching title periods but conflicting original issued metadata.
    inputs = fixture_inputs(tmp_path)
    peer = inputs.catalog[0].model_copy(update={"issued_metadata": "2000-01"})
    # When reconciliation observes the two date claims.
    run = reconcile_holdings(inputs.model_copy(update={"catalog": (peer,)}))
    # Then the conflict is retained and original metadata stays unchanged.
    assert run.matches[0].status == "date-conflict"
    assert peer.issued_metadata == "2000-01"


def test_unparsed_title_metadata_overlap_stays_ambiguous(tmp_path: Path) -> None:
    # Given a source label whose month spelling cannot be parsed.
    inputs = fixture_inputs(tmp_path)
    row = inputs.catalog[0].model_copy(update={"title": "CrossTalk / January-Februrary 2001"})
    # When only issued metadata overlaps the independent listing.
    run = reconcile_holdings(inputs.model_copy(update={"catalog": (row,)}))
    # Then the weak association is flagged without repairing the source or reviewing identity.
    assert run.matches[0].status == "ambiguous"
    assert run.matches[0].flags == ("unparsed-title-metadata-overlap:ct-fixture",)
    assert row.title == "CrossTalk / January-Februrary 2001"


def test_multiple_manifestations_require_an_identity_decision(tmp_path: Path) -> None:
    # Given two catalog records sharing one period.
    inputs = fixture_inputs(tmp_path)
    peer = inputs.catalog[0].model_copy(update={"issue_id": "ct-peer"})
    # When no reviewed identity relation is supplied.
    run = reconcile_holdings(inputs.model_copy(update={"catalog": (*inputs.catalog, peer)}))
    # Then both candidates remain and no reviewed match is asserted.
    assert run.matches[0].status == "ambiguous"
    assert run.matches[0].reviewed_issue_ids == ()
    assert len(run.matches[0].candidate_issue_ids) == 2


def test_bound_review_can_admit_identity(tmp_path: Path) -> None:
    # Given an explicit review bound to both complete metadata projections.
    inputs = fixture_inputs(tmp_path)
    decision = HoldingsDecision(
        assertion_id=inputs.assertions[0].assertion_id,
        catalog_issue_id=inputs.catalog[0].issue_id,
        assertion_sha256=record_sha256(inputs.assertions[0]),
        catalog_row_sha256=record_sha256(inputs.catalog[0]),
        relation="same-issue",
        reviewer="software-fixture",
        rationale="Synthetic identity decision for a real-file test",
        evidence_receipts=(
            InputBinding(path="data/manifest/fixture-witness.json", sha256="0" * 64),
        ),
    )
    # When the bound decision is used.
    run = reconcile_holdings(inputs.model_copy(update={"decisions": (decision,)}))
    # Then the separately reviewed association is distinguishable from a title candidate.
    assert run.matches[0].status == "reviewed-match"


def test_stale_review_cannot_admit_changed_metadata(tmp_path: Path) -> None:
    # Given a stale decision after a date change.
    inputs = fixture_inputs(tmp_path)
    decision = HoldingsDecision(
        assertion_id=inputs.assertions[0].assertion_id,
        catalog_issue_id=inputs.catalog[0].issue_id,
        assertion_sha256=record_sha256(inputs.assertions[0]),
        catalog_row_sha256="0" * 64,
        relation="same-issue",
        reviewer="software-fixture",
        rationale="Stale fixture decision",
        evidence_receipts=(
            InputBinding(path="data/manifest/fixture-witness.json", sha256="0" * 64),
        ),
    )
    # When it attempts to authorize identity.
    with pytest.raises(HoldingsError, match="stale"):
        _ = reconcile_holdings(inputs.model_copy(update={"decisions": (decision,)}))


def test_duplicate_identity_refuses_instead_of_erasing_peer(tmp_path: Path) -> None:
    # Given repeated assertion identities.
    inputs = fixture_inputs(tmp_path)
    # When reconciliation sees the malformed inventory.
    with pytest.raises(HoldingsError, match="duplicate"):
        _ = reconcile_holdings(inputs.model_copy(update={"assertions": inputs.assertions * 2}))


def test_empty_frame_has_unknown_coverage_without_fake_issues() -> None:
    # Given no independently observed historical listing.
    inputs = HoldingsInputs(assertions=(), catalog=())
    # When yearly accounting is requested.
    run = reconcile_holdings(inputs)
    # Then every study year stays unknown, with zero observed assertions.
    assert all(row.independent_listing_coverage == "unknown" for row in run.years)
    assert run.assertions == ()
