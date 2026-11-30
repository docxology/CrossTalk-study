"""Real source dictionaries exercise image/mask admission before any raster rendering."""

import pymupdf
import pytest

from crosstalk.appearance_audit import audit_page
from crosstalk.appearance_audit_images import (
    AppearanceAuditError as AppearanceAuditRefusal,
)
from crosstalk.appearance_records import AppearanceSettings
from crosstalk.appearance_render import render_pdf_bytes

from .audit_fixtures import declared_pdf, image_object


def test_dead_large_resource_is_policy_refused_without_raster_decode() -> None:
    # Given an unused header declaration that exceeds the fixed100M pixel source policy.
    raw = declared_pdf("<< /XObject << /Dead 4 0 R >> >>", (image_object(100_001, 100_001),))
    # When only metadata is audited, never get_pixmap or extract_image.
    with (
        pymupdf.open(stream=raw, filetype="pdf") as document,
        pytest.raises(AppearanceAuditRefusal) as caught,
    ):
        _ = audit_page(document, document[0], AppearanceSettings())
    # Then resource policy refusal preserves observed dimensions and does not invent occurrence0.
    assert caught.value.audit.status == "policy-refused"
    assert caught.value.audit.code == "source-image-pixel-bound"
    assert caught.value.audit.image_declarations[0].width == 100_001
    assert caught.value.audit.native_inventory_entries is None


def test_separate_soft_mask_dimensions_are_checked_before_render() -> None:
    # Given a small base image and an independently oversized soft-mask dictionary.
    raw = declared_pdf(
        "<< /XObject << /Im 4 0 R >> >>",
        (image_object(2, 3, "/SMask 5 0 R"), image_object(100, 100)),
    )
    # When the actual public renderer uses a smaller explicit source image policy.
    with pytest.raises(AppearanceAuditRefusal) as caught:
        _ = render_pdf_bytes(raw, 0, AppearanceSettings(max_source_image_pixels=100))
    # Then both base and mask observations survive the refusal; no successful pixels exist.
    assert caught.value.audit.code == "source-image-pixel-bound"
    assert tuple(row.role for row in caught.value.audit.image_declarations) == ("image", "mask")


@pytest.mark.parametrize("mask", ["/Mask [0 255]", "/SMask /None", "/Mask /None", ""])
def test_safe_unused_image_mask_declarations_preserve_true_zero_painted_entries(mask: str) -> None:
    # Given a valid unused2x3resource and a supported mask declaration.
    raw = declared_pdf("<< /XObject << /Im 4 0 R >> >>", (image_object(2, 3, mask),))
    # When the actual source's complete visible page is rendered.
    result = render_pdf_bytes(raw, 0, AppearanceSettings())
    # Then a real zero painted inventory is distinct from the one resource dictionary.
    assert result.record.resource_audit.status == "passed"
    assert result.record.resource_audit.native_inventory_entries == 0
    assert len(result.record.resource_audit.image_declarations) == 1
    assert result.record.pixels.dark_pixels == 0


@pytest.mark.parametrize(
    "mask", ["/SMask 4 0 R", "/Mask 42", "/SMask [0 1]", "/Mask /Mystery", "/Mask [0 /Bad]"]
)
def test_unproved_raster_masks_refuse_instead_of_assuming_small_source(mask: str) -> None:
    # Given a cyclic or unsupported actual image mask context.
    raw = declared_pdf("<< /XObject << /Im 4 0 R >> >>", (image_object(2, 3, mask),))
    # When metadata coverage is required before native paint.
    with pytest.raises(AppearanceAuditRefusal) as caught:
        _ = render_pdf_bytes(raw, 0, AppearanceSettings())
    # Then the explicit source context is unavailable rather than measured zero.
    assert caught.value.audit.status == "unproved"
    assert caught.value.audit.code == "unsupported-context"


@pytest.mark.parametrize(
    "resource",
    [
        "<< /Font << /F << /Subtype /Type3 >> >> >>",
        "<< /Pattern << /P << /PatternType 1 >> >> >>",
        "<< /ExtGState << /G << /SMask << /S /Alpha >> >> >> >>",
        "<< /Mystery << >> >>",
        "<< /XObject << /X << /Subtype /Unknown >> >> >>",
    ],
)
def test_unproved_resource_contexts_cannot_authorize_page_paint(resource: str) -> None:
    # Given a real resource table whose raster coverage is not implemented.
    raw = declared_pdf(resource)
    # When appearance admission reads actual parsed objects.
    with pytest.raises(AppearanceAuditRefusal) as caught:
        _ = render_pdf_bytes(raw, 0, AppearanceSettings())
    # Then no output pixels or semantic claims replace the missing metadata proof.
    assert caught.value.audit.status == "unproved"


@pytest.mark.parametrize(
    ("settings", "code"),
    [
        (AppearanceSettings(max_source_pixel_sum=5), "source-pixel-sum-bound"),
        (AppearanceSettings(max_metadata_nodes=1), "metadata-work-bound"),
        (AppearanceSettings(max_audit_depth=1), "metadata-work-bound"),
    ],
)
def test_metadata_and_declaration_sum_policies_are_independently_enforced(
    settings: AppearanceSettings, code: str
) -> None:
    # Given a modest real image and a deliberately restrictive traversal or source budget.
    raw = declared_pdf("<< /XObject << /Im 4 0 R >> >>", (image_object(2, 3),))
    # When the public render is admitted under those exact settings.
    with pytest.raises(AppearanceAuditRefusal) as caught:
        _ = render_pdf_bytes(raw, 0, settings)
    # Then a source-policy failure cannot be hidden by the tiny output-page size.
    assert caught.value.audit.code == code


def test_nonpositive_declarations_remain_unproved_without_dimension_clamping() -> None:
    # Given an actual image dictionary with zero intrinsic width.
    raw = declared_pdf("<< /XObject << /Im 4 0 R >> >>", (image_object(0, 3),))
    # When the source is admitted for page paint.
    with pytest.raises(AppearanceAuditRefusal) as caught:
        _ = render_pdf_bytes(raw, 0, AppearanceSettings())
    # Then no positive dimensions are manufactured to complete a render.
    assert caught.value.audit.code == "nonpositive-dimensions"


def test_unsupported_annotation_appearance_is_unproved_only_when_enabled() -> None:
    # Given an actual text annotation requiring an appearance context not audited here.
    raw = declared_pdf("<< >>", page_fields="/Annots [<< /Subtype /Text /Rect [0 0 10 10] >>]")
    # When annotation appearance is part of the requested pixel estimand.
    with pytest.raises(AppearanceAuditRefusal) as caught:
        _ = render_pdf_bytes(raw, 0, AppearanceSettings())
    # Then missing source coverage is explicit rather than a failed journal/native-text claim.
    assert caught.value.audit.status == "unproved"


def test_excluded_annotations_do_not_change_the_base_page_estimand() -> None:
    # Given the same unsupported annotation with annotations explicitly excluded.
    raw = declared_pdf("<< >>", page_fields="/Annots [<< /Subtype /Text /Rect [0 0 10 10] >>]")
    # When only base-page appearance is measured.
    record = render_pdf_bytes(raw, 0, AppearanceSettings(include_annotations=False)).record
    # Then the complete blank base page is measured under its explicit setting.
    assert record.resource_audit.status == "passed"
    assert record.pixels.dark_pixels == 0
