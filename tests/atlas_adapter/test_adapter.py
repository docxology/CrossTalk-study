"""Real generated pixels and complete typed source frames test joins without operational
proof substitution.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from crosstalk.study_atlas_adapter_control import AtlasProductionControl, require_production_proofs
from crosstalk.study_atlas_adapter_features import appearance_features, pilot_subset
from crosstalk.study_atlas_adapter_plans import GhostSelection, ghost_plans
from crosstalk.study_atlas_adapter_records import AcceptedAppearance, AtlasInputFrame
from crosstalk.study_cluster_records import ClusterPlan
from crosstalk.study_clustering import cluster_pages
from crosstalk.study_language_records import StudyError

from .fixtures import binding, source_frame


def test_features_when_some_pages_are_refused_and_native_fonts_are_unavailable() -> None:
    # Given
    frame, _ = source_frame()
    # When
    features = appearance_features(frame)
    # Then
    assert len(features.pages) == 6
    assert sum(page.status == "measured" for page in features.pages) == 4
    assert all(page.values == (None,) * 17 for page in features.pages if page.status == "refused")
    assert tuple(item.channel for item in features.definitions) == ("appearance",) * 17
    assert sum(item.weight for item in features.definitions[1:]) == 1


def test_ghosts_when_a_real_fitted_model_retains_train_projection_and_exclusion_scopes() -> None:
    # Given
    frame, _ = source_frame()
    run = cluster_pages(
        appearance_features(frame),
        ClusterPlan(requested_k=(1,), minimum_training_issues=2, per_issue_training_cap=1),
    )
    selection = GhostSelection(
        k=1,
        weighting="equal-issue",
        clustering_receipt=binding("cluster.json"),
        upstream_frame_exclusions=binding("excluded.json"),
        aggregation_runtime=binding("runtime.json"),
    )
    # When
    plans = ghost_plans(frame, run, selection)
    # Then
    assert len(plans) == 1
    assert len(plans[0].members) == 4
    assert sum(member.assignment_role == "train" for member in plans[0].members) == 2
    assert plans[0].representative_page_keys[0] == run.models[0].medoids[0]
    assert len(run.excluded_pages) == 2
    assert {
        member.page.rendering_identity for member in plans[0].members if member.page is not None
    } == {frame.rendering_identity}


def test_refusal_when_a_page_context_key_is_substituted_for_the_shared_rendering_epoch() -> None:
    # Given
    frame, _ = source_frame()
    page = next(slot.appearance for slot in frame.pages if slot.appearance is not None)
    assert page.image is not None
    altered = page.model_dump(mode="python")
    altered["image"] = page.image.model_copy(update={"rendering_identity": page.artifact.cache_key})
    # When / Then
    with pytest.raises(ValidationError):
        _ = AcceptedAppearance.model_validate(altered, strict=True)


def test_refusal_when_the_declared_physical_frame_loses_one_refused_page() -> None:
    # Given
    frame, _ = source_frame()
    altered = frame.model_dump(mode="python")
    altered["pages"] = frame.pages[:-1]
    # When / Then
    with pytest.raises(ValidationError):
        _ = AtlasInputFrame.model_validate(altered, strict=True)


def test_pilot_when_subsetting_preserves_its_explicit_subset_scope() -> None:
    # Given
    frame, _ = source_frame()
    features = appearance_features(frame)
    # When
    pilot = pilot_subset(features, 4)
    # Then
    assert len(pilot.pages) == 4
    assert pilot.physical_scope == "declared-subset"
    assert {page.page_key for page in pilot.pages} <= {page.page_key for page in features.pages}


def test_refusal_when_production_api_and_runtime_proofs_are_still_null(tmp_path: Path) -> None:
    # Given
    control = AtlasProductionControl(
        phase="pilot-64",
        appearance_projection=binding("projection.json"),
        layout_reconciliation_path=tmp_path / "fixture-layout.json",
        layout_reconciliation_sha256="0" * 64,
        rendering_identity="1" * 64,
        expected_source_units=259,
        expected_physical_pages=8597,
        expected_measured_appearance=8429,
        expected_policy_refused=168,
        cluster_plan=ClusterPlan(),
    )
    # When / Then
    with pytest.raises(StudyError):
        _ = require_production_proofs(control)
