"""Painted native inventories retain dimension counts without hashes or guessed xrefs."""

import pymupdf
import pytest

from crosstalk.appearance_audit import audit_page
from crosstalk.appearance_audit_images import AppearanceAuditError
from crosstalk.appearance_records import AppearanceSettings
from crosstalk.appearance_render import render_pdf_bytes

from .audit_fixtures import declared_pdf, image_object, inline_pdf


def test_painted_indirect_image_has_distinct_resource_and_native_declaration_units() -> None:
    # Given a real2x3blackimage painted over40x60visible page points.
    content = b"q 40 0 0 60 0 0 cm /Im Do Q"
    stream = f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream"
    raw = declared_pdf(
        "<< /XObject << /Im 4 0 R >> >>",
        (image_object(2, 3), stream),
        page_fields="/Contents 5 0 R",
    )
    # When whole-page paint is measured independently of image-reference resolution.
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    # Then native6pixels and resource6pixels remain an explicitly conservative sum.
    assert record.resource_audit.native_inventory_entries == 1
    assert record.resource_audit.native_declared_pixel_sum == 6
    assert record.resource_audit.conservative_declared_pixel_sum == 12
    assert record.pixels.dark_pixels == 2400


def test_inline_image_is_observed_without_a_fabricated_resource_xref() -> None:
    # Given a real painted inline image without an indirect resource dictionary.
    raw = inline_pdf()
    # When native metadata and final physical-page appearance are observed.
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    # Then occurrence dimensions are known independently from any indirect image declaration.
    assert record.resource_audit.image_declarations == ()
    assert record.resource_audit.native_inventory_entries == 1
    assert record.resource_audit.native_declared_pixel_sum == 6
    assert record.pixels.dark_pixels == 2400


def test_inline_image_source_policy_is_enforced_before_page_pixmap() -> None:
    # Given a modest actual inline image under an intentionally smaller source-pixel policy.
    raw = inline_pdf()
    # When metadata admission is requested without rendering.
    with (
        pymupdf.open(stream=raw, filetype="pdf") as document,
        pytest.raises(AppearanceAuditError) as caught,
    ):
        _ = audit_page(document, document[0], AppearanceSettings(max_source_image_pixels=5))
    # Then an attributed native entry survives the refusal, rather than becoming unknown/zero.
    assert caught.value.audit.code == "source-image-pixel-bound"
    assert caught.value.audit.native_inventory_entries == 1


def test_native_inventory_entry_limit_retains_observed_count_before_refusal() -> None:
    # Given four actual inline-image paint entries without a resource table to exceed traversal.
    raw = inline_pdf(4)
    # When native metadata observation exceeds a separately configured three-entry policy.
    with (
        pymupdf.open(stream=raw, filetype="pdf") as document,
        pytest.raises(AppearanceAuditError) as caught,
    ):
        _ = audit_page(document, document[0], AppearanceSettings(max_metadata_nodes=3))
    # Then the known count is retained while pixel metrics and coverage admission stay absent.
    assert caught.value.audit.code == "metadata-work-bound"
    assert caught.value.audit.native_inventory_entries == 4
