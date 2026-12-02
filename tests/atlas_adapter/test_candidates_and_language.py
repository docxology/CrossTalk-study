"""Candidate-inspection sheets and whole-page language frames over generated pixels."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pytest
from PIL import Image

from crosstalk.atlas_records import ArtifactBinding, PageImage
from crosstalk.cover_records import CoverBinding, CoverDecision, CoverUnit
from crosstalk.study_atlas_adapter_candidates import (
    CandidateSelection,
    CandidateSheets,
    candidate_plan,
    render_candidate_sheets,
)
from crosstalk.study_atlas_adapter_language import (
    LanguageSelection,
    TextPageObservation,
    language_frame,
)
from crosstalk.study_atlas_adapter_projection import local_pair_targets
from crosstalk.study_atlas_adapter_records import AtlasInputFrame
from crosstalk.study_language import implementation_digest
from crosstalk.study_language_records import SourceTextUnit, StudyError

from .fixtures import binding, source_frame


def decision(frame: AtlasInputFrame, index: int, candidates: tuple[int, ...]) -> CoverDecision:
    unit = frame.units[index]
    return CoverDecision(
        unit=CoverUnit(
            unit_id=unit.unit_id,
            source_family="generated",
            issue_id=unit.issue_id,
            pdf_sha256=unit.pdf.sha256,
            physical_pages=unit.physical_pages,
            display_label=unit.catalog_label,
            catalog_evidence=CoverBinding(path="output/data/catalog.json", sha256="a" * 64),
        ),
        status="candidate-first-retained-page" if candidates else "not-located-in-inspected-pdf",
        candidate_page_indices=candidates,
        selected_page_index=None,
        native_scope_complete=True,
        excluded_wrapper_indices=(),
        evidence=(),
        note="Generated queue note.",
    )


def selection() -> CandidateSelection:
    return CandidateSelection(
        candidate_receipt=binding("candidates.json"), aggregation_runtime=binding("runtime.json")
    )


def test_candidate_plan_keeps_empty_unavailable_and_candidate_slots() -> None:
    frame, _ = source_frame()
    plan = candidate_plan(
        frame, (decision(frame, 0, (0, 2)), decision(frame, 1, ())), selection()
    )
    assert [tile.selection_status for tile in plan.tiles] == [
        "CANDIDATE",
        "UNAVAILABLE",
        "NO CANDIDATE",
    ]
    assert plan.declared_units == tuple(sorted(unit.unit_id for unit in frame.units))
    assert plan.tiles[0].display_label == "I001 p000"


def test_candidate_plan_refuses_unaccounted_units_or_identity_changes() -> None:
    frame, _ = source_frame()
    with pytest.raises(StudyError, match="retain the declared"):
        _ = candidate_plan(frame, (decision(frame, 0, ()),), selection())
    changed = decision(frame, 0, ())
    wrong = changed.model_copy(
        update={"unit": changed.unit.model_copy(update={"pdf_sha256": "9" * 64})}
    )
    with pytest.raises(StudyError, match="identity disagrees"):
        _ = candidate_plan(frame, (wrong, decision(frame, 1, ())), selection())


def test_candidate_sheet_validation_rejects_repetition() -> None:
    frame, _ = source_frame()
    plan = candidate_plan(frame, (decision(frame, 0, (0,)), decision(frame, 1, ())), selection())
    with pytest.raises(ValueError, match="repeats"):
        _ = CandidateSheets(
            source_frame=plan.source_frame,
            candidate_receipt=plan.candidate_receipt,
            aggregation_runtime=plan.aggregation_runtime,
            declared_units=plan.declared_units,
            tiles=(*plan.tiles, plan.tiles[0]),
        )
    with pytest.raises(ValueError, match="omit"):
        _ = CandidateSheets(
            source_frame=plan.source_frame,
            candidate_receipt=plan.candidate_receipt,
            aggregation_runtime=plan.aggregation_runtime,
            declared_units=plan.declared_units,
            tiles=plan.tiles[:1],
        )


def test_sheets_render_original_pixels_with_a_hashed_manifest() -> None:
    frame, pngs = source_frame()
    by_digest = dict(pngs)
    plan = candidate_plan(
        frame, (decision(frame, 0, (0, 1, 2)), decision(frame, 1, (0,))), selection()
    )

    def resolve(page: PageImage) -> bytes:
        return by_digest[page.image.sha256]

    figures = render_candidate_sheets(plan, resolve)
    assert len(figures) == 1
    sheet = figures[0]
    assert sheet.name == "cover-inspection-001"
    with Image.open(io.BytesIO(sheet.png)) as image:
        assert image.format == "PNG"
        assert image.width > 144
    assert hashlib.sha256(sheet.png).hexdigest() in sheet.manifest
    assert "all_images_provisional" in sheet.manifest


def test_projection_pairs_target_content_addressed_local_paths() -> None:
    from crosstalk.study_atlas_adapter_projection import (
        ExternalFile,
        ProjectionMeasurement,
    )

    row = ProjectionMeasurement(
        pdf_sha256="a" * 64,
        page_index=0,
        epoch_sha256="b" * 64,
        record=ExternalFile(path=Path("/x/record.json"), sha256="c" * 64),
        thumbnail=ExternalFile(path=Path("/x/thumb.png"), sha256="d" * 64),
    )
    record, thumbnail = local_pair_targets(row)
    assert record == ArtifactBinding(
        path="output/data/study-v06/atlas-source-pairs/" + "c" * 64 + ".json", sha256="c" * 64
    )
    assert thumbnail.path.endswith("d" * 64 + ".png")


def observations(frame: AtlasInputFrame, text: str, layer: str = "native") -> tuple[TextPageObservation, ...]:
    rows: list[TextPageObservation] = []
    for slot in frame.pages:
        evidence = binding(f"layer-{slot.issue_id}.json")
        if slot.status == "measured":
            rows.append(
                TextPageObservation(
                    issue_id=slot.issue_id,
                    pdf_sha256=slot.pdf_sha256,
                    page_index=slot.page_index,
                    status="measured",
                    reason="Generated text.",
                    source=SourceTextUnit(
                        unit_id=f"unit-{slot.issue_id}-{slot.page_index}",
                        issue_id=slot.issue_id,
                        pdf_sha256=slot.pdf_sha256,
                        page_index=slot.page_index,
                        text=text,
                        layer=layer,  # pyright: ignore[reportArgumentType]
                        layer_artifact_sha256=evidence.sha256,
                    ),
                    evidence=evidence,
                )
            )
        else:
            rows.append(
                TextPageObservation(
                    issue_id=slot.issue_id,
                    pdf_sha256=slot.pdf_sha256,
                    page_index=slot.page_index,
                    status="refused",
                    reason="No text opportunity.",
                    source=None,
                    evidence=evidence,
                )
            )
    return tuple(rows)


def language(frame: AtlasInputFrame, pages: tuple[TextPageObservation, ...], **changes: object) -> LanguageSelection:
    base = {
        "layer": "native",
        "view_name": "whole-page",
        "tokenizer_sha256": implementation_digest(),
        "source_frame_receipt": binding("input.json"),
        "targets": ("software", "testing"),
        "pages": pages,
    }
    base.update(changes)
    return LanguageSelection.model_validate(base)


def test_language_frame_counts_hits_and_leaves_absent_text_unmeasured() -> None:
    frame, _ = source_frame()
    text = "Software testing improves software quality"
    result = language_frame(frame, language(frame, observations(frame, text)))
    measured = [row for row in result.pages if row.status == "measured"]
    assert len(measured) == 4
    assert all(row.tokens == 5 for row in measured)
    assert {row.hits[0].count for row in measured} == {2}
    refused = [row for row in result.pages if row.status == "refused"]
    assert all(row.tokens is None and row.hits == () for row in refused)


def test_language_frame_refuses_inconsistent_inputs() -> None:
    frame, _ = source_frame()
    pages = observations(frame, "software testing")
    with pytest.raises(StudyError, match="tokenizer"):
        _ = language_frame(frame, language(frame, pages, tokenizer_sha256="0" * 64))
    with pytest.raises(StudyError, match="targets"):
        _ = language_frame(frame, language(frame, pages, targets=("two words",)))
    with pytest.raises(StudyError, match="targets"):
        _ = language_frame(frame, language(frame, pages, targets=("software", "software")))
    with pytest.raises(StudyError, match="exactly once"):
        _ = language_frame(frame, language(frame, pages[:-1]))
    with pytest.raises(StudyError, match="cannot be fused"):
        _ = language_frame(frame, language(frame, observations(frame, "x", layer="ocr")))
    with pytest.raises(ValueError, match="disagree"):
        _ = TextPageObservation(
            issue_id="synthetic-0",
            pdf_sha256="a" * 64,
            page_index=0,
            status="measured",
            reason="r",
            source=None,
            evidence=binding("e.json"),
        )
