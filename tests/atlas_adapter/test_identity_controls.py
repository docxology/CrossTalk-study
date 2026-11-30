"""Physical-source edits and explicit missingness fail before visual or lexical synthesis."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from pydantic import ValidationError

from crosstalk.study_atlas_adapter_features import appearance_features, pilot_subset
from crosstalk.study_atlas_adapter_plans import GhostSelection, ghost_plans
from crosstalk.study_atlas_adapter_records import (
    AcceptedAppearance,
    AtlasInputFrame,
    AtlasPageSlot,
    BoundLayout,
)
from crosstalk.study_cluster_records import ClusterPlan
from crosstalk.study_clustering import cluster_pages
from crosstalk.study_language_records import StudyError
from crosstalk.study_layout import inspect_layout
from crosstalk.study_layout_records import LayoutRequest

from .fixtures import binding, source_frame

if TYPE_CHECKING:
    from pathlib import Path


def test_descriptor_eligibility_survives_explicitly_missing_thumbnail_pixels() -> None:
    frame, _ = source_frame()
    slot = frame.pages[0]
    assert slot.appearance is not None
    missing = slot.appearance.model_copy(
        update={
            "image": None,
            "pixel_unavailable_reason": "Fixture intentionally omits derivative pixels.",
        }
    )
    altered = frame.model_copy(
        update={"pages": (slot.model_copy(update={"appearance": missing}), *frame.pages[1:])}
    )
    assert appearance_features(altered).pages
    run = cluster_pages(
        appearance_features(altered),
        ClusterPlan(requested_k=(1,), minimum_training_issues=2, per_issue_training_cap=1),
    )
    plans = ghost_plans(
        altered,
        run,
        GhostSelection(
            k=1,
            weighting="equal-page",
            clustering_receipt=binding("cluster.json"),
            upstream_frame_exclusions=binding("excluded.json"),
            aggregation_runtime=binding("runtime.json"),
        ),
    )
    assert sum(member.page is None for member in plans[0].members) == 1
    assert any(member.unavailable_reason is not None for member in plans[0].members)


def test_accepted_pixels_refuse_unexplained_absence_and_stale_cache_identity() -> None:
    frame, _ = source_frame()
    appearance = frame.pages[0].appearance
    assert appearance is not None
    for patch in (
        {"image": None},
        {"artifact": appearance.artifact.model_copy(update={"cache_key": "f" * 64})},
    ):
        changed = appearance.model_dump(mode="python")
        changed.update(patch)
        with pytest.raises(ValidationError):
            _ = AcceptedAppearance.model_validate(changed)
    assert appearance.image is not None
    for field, value in (
        ("pdf_sha256", "f" * 64),
        ("page_index", 99),
        ("total_pdf_pages", 99),
        ("source_evidence", binding("other.json")),
        ("width", 1),
    ):
        changed = appearance.model_dump(mode="python")
        changed["image"] = appearance.image.model_copy(update={field: value})
        with pytest.raises(ValidationError, match=r"thumbnail differs|declared exact PDF"):
            _ = AcceptedAppearance.model_validate(changed)


def test_slot_refuses_status_layout_and_source_mismatches(tmp_path: Path) -> None:
    frame, _ = source_frame(tmp_path)
    slot = frame.pages[0]
    assert slot.appearance is not None
    assert slot.appearance.image is not None
    for patch in (
        {"appearance": None},
        {"layout_unavailable_reason": None},
        {
            "appearance": slot.appearance.model_copy(
                update={
                    "artifact": slot.appearance.artifact.model_copy(
                        update={
                            "page": slot.appearance.artifact.page.model_copy(
                                update={"page_index": 1}
                            )
                        }
                    )
                }
            )
        },
        {
            "appearance": slot.appearance.model_copy(
                update={"image": slot.appearance.image.model_copy(update={"issue_id": "other"})}
            )
        },
    ):
        changed = slot.model_dump(mode="python")
        changed.update(patch)
        with pytest.raises(ValidationError):
            _ = AtlasPageSlot.model_validate(changed)
    unit = frame.units[0]
    records = inspect_layout(
        LayoutRequest(pdf=tmp_path / unit.pdf.path, pdf_sha256=unit.pdf.sha256, page_indices=(0, 1))
    )
    valid = BoundLayout(record=records[0], source=binding("layout-native.json"))
    updated = slot.model_copy(update={"layout": valid, "layout_unavailable_reason": None})
    with_layout = frame.model_copy(update={"pages": (updated, *frame.pages[1:])})
    features = appearance_features(with_layout)
    assert any(
        item.path == valid.source.path for row in features.pages for item in row.source_bindings
    )
    changed = updated.model_dump(mode="python")
    changed["layout"] = valid.model_copy(update={"record": records[1]})
    with pytest.raises(ValidationError, match="layout evidence crosses"):
        _ = AtlasPageSlot.model_validate(changed)


def test_frame_refuses_issue_aliases_mixed_epochs_and_wrong_source_locators() -> None:
    frame, _ = source_frame()
    slot = frame.pages[0]
    assert slot.appearance is not None
    assert slot.appearance.image is not None
    variants = (
        {"units": (frame.units[0], frame.units[0])},
        {"pages": (slot, *frame.pages)},
        {"pages": (slot.model_copy(update={"issue_id": "other"}), *frame.pages[1:])},
        {"rendering_identity": "f" * 64},
        {
            "pages": (
                slot.model_copy(
                    update={
                        "appearance": slot.appearance.model_copy(
                            update={
                                "image": slot.appearance.image.model_copy(
                                    update={"source_pdf": binding("wrong.pdf")}
                                )
                            }
                        )
                    }
                ),
                *frame.pages[1:],
            )
        },
    )
    for patch in variants:
        changed = frame.model_dump(mode="python")
        changed.update(patch)
        with pytest.raises(ValidationError):
            _ = AtlasInputFrame.model_validate(changed)


def test_feature_space_refuses_other_grids_and_conflicting_source_versions() -> None:
    other, _ = source_frame(grid_side=2)
    with pytest.raises(StudyError, match="4x4"):
        _ = appearance_features(other)
    frame, _ = source_frame()
    clashing = frame.model_copy(
        update={"receipt": frame.units[0].pdf.model_copy(update={"sha256": "f" * 64})}
    )
    with pytest.raises(StudyError, match="conflicting byte"):
        _ = appearance_features(clashing)
    features = appearance_features(frame)
    assert len(pilot_subset(features, 64).pages) == 6
    for maximum in (0, 65):
        with pytest.raises(StudyError, match="capacity"):
            _ = pilot_subset(features, maximum)


def test_ghost_plan_refuses_foreign_sources_and_retains_declined_models() -> None:
    frame, _ = source_frame()
    features = appearance_features(frame)
    run = cluster_pages(
        features, ClusterPlan(requested_k=(1,), minimum_training_issues=2, per_issue_training_cap=1)
    )
    selected = GhostSelection(
        k=1,
        weighting="equal-page",
        clustering_receipt=binding("cluster.json"),
        upstream_frame_exclusions=binding("excluded.json"),
        aggregation_runtime=binding("runtime.json"),
    )
    with pytest.raises(StudyError, match="exactly one"):
        _ = ghost_plans(frame, run, selected.model_copy(update={"k": 2}))
    with pytest.raises(StudyError, match="frame receipts disagree"):
        _ = ghost_plans(frame.model_copy(update={"receipt": binding("other.json")}), run, selected)
    model = run.models[0]
    first = model.assignments[0]
    wrong = model.model_copy(
        update={
            "assignments": (first.model_copy(update={"issue_id": "other"}), *model.assignments[1:])
        }
    )
    with pytest.raises(StudyError, match="outside its source-matched"):
        _ = ghost_plans(frame, run.model_copy(update={"models": (wrong,)}), selected)
    declined = cluster_pages(features, ClusterPlan(requested_k=(1,), minimum_training_issues=3))
    assert ghost_plans(frame, declined, selected) == ()
