"""Parser fixtures never substitute for real source/runtime production admission."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from crosstalk.study_atlas_adapter_control import (
    AggregationRuntime,
    ApiProofs,
    ApiSourceProof,
    AtlasProductionControl,
    require_production_proofs,
)
from crosstalk.study_cluster_records import ClusterPlan
from crosstalk.study_language_records import StudyError

from .fixtures import binding

if TYPE_CHECKING:
    from pathlib import Path


def test_production_contract_requires_language_proof_when_retrieval_is_enabled(
    tmp_path: Path,
) -> None:
    # These parser fixtures never substitute for an actual outer production proof.
    proof = ApiSourceProof(
        receipt_path=tmp_path / "synthetic.json",
        receipt_sha256="a" * 64,
        source_manifest_sha256="b" * 64,
        implementation_sha256="c" * 64,
    )
    runtime = AggregationRuntime(
        receipt=binding("runtime.json"),
        interpreter_runtime_manifest=binding("python.json"),
        pillow_record_manifest=binding("pillow.json"),
        pymupdf_record_manifest=binding("pymupdf.json"),
        loaded_dependency_manifest=binding("loaded.json"),
        aggregate_sha256="d" * 64,
    )
    proofs = ApiProofs(
        atlas=proof, clustering=proof, cover_catalog=proof, article_api=proof, adapter=proof
    )
    control = AtlasProductionControl(
        phase="pilot-64",
        appearance_projection=binding("projection.json"),
        layout_reconciliation_path=tmp_path / "layout.json",
        layout_reconciliation_sha256="e" * 64,
        rendering_identity="f" * 64,
        expected_source_units=2,
        expected_physical_pages=6,
        expected_measured_appearance=4,
        expected_policy_refused=2,
        proofs=proofs,
        aggregation_runtime=runtime,
        cluster_plan=ClusterPlan(),
    )
    assert len(require_production_proofs(control)) == 5
    with pytest.raises(StudyError, match="separately qualified"):
        _ = require_production_proofs(
            control.model_copy(update={"include_quantitative_expression_retrieval": True})
        )
    assert (
        len(
            require_production_proofs(
                control.model_copy(
                    update={
                        "proofs": proofs.model_copy(update={"language_structure": proof}),
                        "include_quantitative_expression_retrieval": True,
                    }
                )
            )
        )
        == 5
    )
