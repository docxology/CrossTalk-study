"""Visual coverage accounting: known zero, partial, unavailable and contradictory states."""

from __future__ import annotations

import pytest

from crosstalk.visual_records import (
    PageVisualCoverage,
    ReferenceStatusCount,
    VisualObservation,
    visual_scope_status,
)


def page(  # noqa: PLR0913
    saved: int = 0,
    unsaved: int = 0,
    *,
    measured: int = 0,
    status: str = "enumerated",
    index: int = 0,
    entries: int | None = -1,
) -> PageVisualCoverage:
    total = saved + unsaved if entries == -1 else entries
    enumerated = status == "enumerated"
    return PageVisualCoverage(
        page_index=index,
        reference_inventory_status=status,  # pyright: ignore[reportArgumentType]
        native_inventory_entries=total,
        native_inventory_entry_basis="native-occurrence-inventory" if total is not None else None,
        reference_status_counts=(
            (ReferenceStatusCount(status="resolved-xobject", count=total),)
            if enumerated and total
            else ()
        ),
        inventory_reason=None if enumerated else "Generated limitation",
        recorded_saved_occurrences=saved,
        recorded_unsaved_occurrences=unsaved,
        measured_occurrences=measured,
    )


def observation(pages: tuple[PageVisualCoverage, ...], **changes: object) -> VisualObservation:
    known = sum(row.native_inventory_entries or 0 for row in pages)
    unknown = sum(row.native_inventory_entries is None for row in pages)
    candidates = int(changes.pop("candidates", 0))  # type: ignore[call-overload]
    measured = int(changes.pop("measured", 0))  # type: ignore[call-overload]
    base = {
        "status": visual_scope_status(pages, candidates, measured),
        "pages": pages,
        "measured_asset_sha256s": tuple(f"{n:064x}" for n in range(measured)),
        "failures": (),
        "saved_asset_candidates": candidates,
        "measured_assets": measured,
        "native_inventory_entries": known if unknown == 0 else None,
        "known_native_inventory_entry_sum": known,
        "unknown_native_inventory_pages": unknown,
        "unavailable_reference_pages": sum(
            row.reference_inventory_status != "enumerated" for row in pages
        ),
    }
    base.update(changes)
    return VisualObservation.model_validate(base)


def test_scope_status_distinguishes_complete_partial_empty_and_unavailable() -> None:
    complete = (page(saved=2),)
    assert visual_scope_status(complete, 2, 2) == "complete-declared-raster-scope"
    assert visual_scope_status(complete, 2, 1) == "partial"
    assert visual_scope_status((page(),), 0, 0) == "empty-declared-raster-scope"
    assert visual_scope_status((page(saved=1, unsaved=1),), 1, 0) == "unavailable"
    assert visual_scope_status((page(saved=1, unsaved=1),), 1, 1) == "partial"
    assert visual_scope_status((), 0, 0) == "unavailable"
    unavailable = page(status="unavailable", entries=None)
    assert visual_scope_status((unavailable,), 0, 0) == "unavailable"


def test_consistent_observations_validate() -> None:
    assert observation((page(),)).status == "empty-declared-raster-scope"
    full = observation((page(saved=2, measured=2),), candidates=2, measured=2)
    assert full.status == "complete-declared-raster-scope"
    legacy = observation(
        (page(status="legacy-unobserved", entries=None),),
    )
    assert legacy.native_inventory_entries is None
    assert legacy.unknown_native_inventory_pages == 1


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"native_inventory_entry_basis": None}, "requires its observation basis"),
        ({"measured_occurrences": 5}, "exceed recorded saved"),
        ({"inventory_reason": "x"}, "enumerated native/reference entries disagree"),
        ({"recorded_unsaved_occurrences": 4}, "enumerated native/reference entries disagree"),
        ({"reference_inventory_status": "unavailable"}, "cannot carry complete status counts"),
    ],
)
def test_page_counts_must_agree(changes: dict[str, object], message: str) -> None:
    base = page(saved=2).model_dump()
    base.update(changes)
    with pytest.raises(ValueError, match=message):
        _ = PageVisualCoverage.model_validate(base)


def test_unavailable_or_legacy_pages_need_a_reason() -> None:
    base = page(status="unavailable", entries=None).model_dump()
    base["inventory_reason"] = None
    with pytest.raises(ValueError, match="explicit reason"):
        _ = PageVisualCoverage.model_validate(base)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"measured_assets": 1}, "asset counts disagree"),
        ({"native_inventory_entries": None}, "unknown native inventory pages"),
        ({"known_native_inventory_entry_sum": 9}, "aggregate coverage disagrees"),
        ({"unavailable_reference_pages": 1}, "empty raster scope requires"),
        ({"status": "partial"}, "contradicts independent observations"),
        ({"saved_asset_candidates": 1}, "empty raster scope requires"),
    ],
)
def test_aggregate_accounting_must_match_page_observations(
    changes: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _ = observation((page(),), **changes)


def test_empty_scope_requires_observed_zero_everywhere() -> None:
    with pytest.raises(ValueError, match=r"contradicts|empty raster scope"):
        _ = observation(
            (page(saved=1),),
            status="empty-declared-raster-scope",
            candidates=1,
        )
