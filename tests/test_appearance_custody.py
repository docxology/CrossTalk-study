"""Parsed appearance records cannot convert source uncertainty into completed measurements."""

from __future__ import annotations

from typing import Literal, assert_never

import pytest
from pydantic import ValidationError

from crosstalk.appearance_audit_records import ResourceAudit
from crosstalk.appearance_records import AppearanceSettings, PageAppearance
from crosstalk.appearance_render import render_pdf_bytes

from .audit_fixtures import declared_pdf, image_object, inline_pdf
from .pdf_fixtures import empty_pdf, vector_pdf


@pytest.mark.parametrize(
    "kind",
    [
        "unknown-count",
        "unknown-sum",
        "error-on-pass",
        "inconsistent-sum",
        "false-zero",
        "reason-absent",
    ],
)
def test_contradictory_source_audit_records_cannot_certify_page_measurement(
    kind: Literal[
        "unknown-count",
        "unknown-sum",
        "error-on-pass",
        "inconsistent-sum",
        "false-zero",
        "reason-absent",
    ],
) -> None:
    # Given a real passed metadata observation, independently changed after serialization.
    audit = render_pdf_bytes(vector_pdf(), 0, AppearanceSettings()).record.resource_audit
    match kind:
        case "unknown-count":
            changed = audit.model_copy(update={"native_inventory_entries": None})
        case "unknown-sum":
            changed = audit.model_copy(update={"native_declared_pixel_sum": None})
        case "error-on-pass":
            changed = audit.model_copy(update={"code": "native-metadata-unproved"})
        case "inconsistent-sum":
            changed = audit.model_copy(update={"conservative_declared_pixel_sum": 1})
        case "false-zero":
            changed = audit.model_copy(update={"native_declared_pixel_sum": 1})
        case "reason-absent":
            changed = audit.model_copy(update={"status": "unproved"})
        case _:
            assert_never(kind)
    # When the claimed metadata observations cross the parsed artifact boundary.
    with pytest.raises(ValidationError):
        # Then uncertainty and impossible declaration sums cannot become completed evidence.
        _ = ResourceAudit.model_validate_json(changed.model_dump_json())


def test_unproved_resource_audit_cannot_be_attached_to_measured_page() -> None:
    # Given a real measured page with its source audit replaced by explicit missingness.
    record = render_pdf_bytes(vector_pdf(), 0, AppearanceSettings()).record
    refused = record.resource_audit.model_copy(
        update={
            "status": "unproved",
            "code": "unsupported-context",
            "detail": "Unit contradiction fixture",
        }
    )
    forged = record.model_copy(update={"resource_audit": refused})
    # When the outer physical-page artifact is parsed.
    with pytest.raises(ValidationError):
        # Then successful pixels cannot be attributed to an unadmitted source context.
        _ = PageAppearance.model_validate_json(forged.model_dump_json())


def test_rgb_matrix_identity_includes_shape_in_addition_to_equal_sample_bytes() -> None:
    # Given blank3x2and2x3renders with the same eighteen white channel samples.
    wide, tall = empty_pdf(3, 2), empty_pdf(2, 3)
    # When both exact native pixel matrices are measured under identical settings.
    first = render_pdf_bytes(wide, 0, AppearanceSettings()).record
    second = render_pdf_bytes(tall, 0, AppearanceSettings()).record
    # Then matrix provenance distinguishes geometry even though sample bytes are equal.
    assert first.pixels.pixels == second.pixels.pixels == 6
    assert first.pixels.mean_rgb == second.pixels.mean_rgb == (255, 255, 255)
    assert first.render_pixel_sha256 != second.render_pixel_sha256


@pytest.mark.parametrize("bound", ["resource-object", "native-object", "sum", "native-count"])
def test_passed_audit_cannot_be_relabelled_under_a_stricter_violated_policy(
    bound: Literal["resource-object", "native-object", "sum", "native-count"],
) -> None:
    # Given real source observations relabelled under tighter limits.
    match bound:
        case "resource-object":
            raw = declared_pdf("<< /XObject << /Im 4 0 R >> >>", (image_object(2, 3),))
            settings = AppearanceSettings(max_source_image_pixels=5)
        case "native-object":
            raw, settings = inline_pdf(), AppearanceSettings(max_source_image_pixels=5)
        case "sum":
            raw, settings = inline_pdf(), AppearanceSettings(max_source_pixel_sum=5)
        case "native-count":
            raw, settings = inline_pdf(4), AppearanceSettings(max_metadata_nodes=3)
        case _:
            assert_never(bound)
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    forged = record.model_copy(update={"settings": settings})
    # When selected artifact bytes cross the parsed physical-page boundary.
    with pytest.raises(ValidationError):
        # Then a passed observation cannot certify a source policy it actually violates.
        _ = PageAppearance.model_validate_json(forged.model_dump_json())
