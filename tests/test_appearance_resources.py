"""Resource graphs and native-object boundaries use actual small PDF dictionaries."""

import pymupdf
import pytest

from crosstalk.appearance_audit import audit_page
from crosstalk.appearance_audit_images import AppearanceAuditError
from crosstalk.appearance_records import AppearanceError, AppearanceSettings
from crosstalk.appearance_render import render_pdf_bytes

from .audit_fixtures import declared_pdf, image_object


def test_nested_form_resources_audit_independent_raster_dimensions() -> None:
    # Given an unused named form with an independently declared image resource.
    form = (
        b"<< /Type /XObject /Subtype /Form /BBox [0 0 10 10] "
        + b"/Resources << /XObject << /Im 5 0 R >> >> >>"
    )
    raw = declared_pdf("<< /XObject << /Fm 4 0 R >> >>", (form, image_object(2, 3)))
    # When metadata is observed before painting the real page.
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    # Then form ancestry is retained separately from a genuine zero painted inventory.
    assert (
        record.resource_audit.image_declarations[0].context
        == "Resources/XObject/Fm/Resources/XObject/Im"
    )
    assert record.resource_audit.native_inventory_entries == 0


def test_cyclic_form_resources_are_unproved_without_recursive_native_render() -> None:
    # Given a real resource cycle which is dead for page paint but unsafe to claim complete.
    form = b"<< /Type /XObject /Subtype /Form /Resources << /XObject << /Self 4 0 R >> >> >>"
    raw = declared_pdf("<< /XObject << /Fm 4 0 R >> >>", (form,))
    # When the declared resource graph is traversed.
    with (
        pymupdf.open(stream=raw, filetype="pdf") as document,
        pytest.raises(AppearanceAuditError) as caught,
    ):
        _ = audit_page(document, document[0], AppearanceSettings())
    # Then source coverage is explicitly unavailable rather than an image-resolution guess.
    assert caught.value.audit.code == "unsupported-context"


def test_shared_named_image_resource_counts_one_dictionary_declaration() -> None:
    # Given two names for the same actual image dictionary.
    raw = declared_pdf("<< /XObject << /A 4 0 R /B 4 0 R >> >>", (image_object(2, 3),))
    # When resource metadata is admitted.
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    # Then object deduplication does not imply that either resource was actually painted.
    assert len(record.resource_audit.image_declarations) == 1
    assert record.resource_audit.conservative_declared_pixel_sum == 6


def test_direct_dictionary_mask_context_is_audited_without_inventing_xref() -> None:
    # Given an inline dictionary mask declaration within a valid image object.
    mask = "/SMask << /Subtype /Image /Width 2 /Height 3 >>"
    raw = declared_pdf("<< /XObject << /Im 4 0 R >> >>", (image_object(2, 3, mask),))
    # When only declared intrinsic dimensions are read.
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    # Then the mask keeps its genuine absent indirect identity and distinct role.
    assert record.resource_audit.image_declarations[1].object_xref is None
    assert record.resource_audit.image_declarations[1].role == "mask"


@pytest.mark.parametrize(
    "fields", ["/F (external.bin)", "/SMask << /Subtype /Form >>", "/Mask [0 1 2 3 4 5 6 7 8 9]"]
)
def test_unproved_external_or_invalid_mask_contexts_cannot_authorize_paint(fields: str) -> None:
    # Given a real external stream declaration or an unsupported raster-mask dictionary.
    raw = declared_pdf("<< /XObject << /Im 4 0 R >> >>", (image_object(2, 3, fields),))
    # When the public producer performs metadata admission.
    with pytest.raises(AppearanceAuditError) as caught:
        _ = render_pdf_bytes(raw, 0, AppearanceSettings())
    # Then uncertainty stays explicit while observed base-image dimensions remain retained.
    assert caught.value.audit.status == "unproved"
    assert caught.value.audit.image_declarations[0].width == 2


@pytest.mark.parametrize(
    "resources",
    [
        "42",
        "<< /XObject << /Im << /Subtype /Image /Width /Bad /Height 3 >> >> >>",
        "<< /XObject << /Im << /Subtype 42 >> >> >>",
    ],
)
def test_native_metadata_type_errors_are_explicit_unproved_observations(resources: str) -> None:
    # Given actual dictionaries with invalid primitive types at the native boundary.
    raw = declared_pdf(resources)
    # When the parsed boundary refuses an integer/name/dictionary contradiction.
    with pytest.raises(AppearanceAuditError) as caught:
        _ = render_pdf_bytes(raw, 0, AppearanceSettings())
    # Then no guessed integer or fabricated metadata completeness is admitted.
    assert caught.value.audit.code == "native-metadata-unproved"


def test_supported_nondrawing_resources_and_link_annotation_allow_blank_measurement() -> None:
    # Given known no-image resource tables and a link without its own appearance stream.
    resources = (
        "<< /Font << /F << /Subtype /Type1 >> >> /Pattern << /P << /PatternType 2 >> >> "
        + "/ColorSpace << >> /Properties << >> /Shading << >> /ProcSet [/PDF] >>"
    )
    raw = declared_pdf(resources, page_fields="/Annots [<< /Subtype /Link /Rect [0 0 10 10] >>]")
    # When complete base-page paint is measured under default annotation settings.
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    # Then an observed true zero is available rather than a missing descriptor.
    assert record.resource_audit.status == "passed"
    assert record.pixels.dark_pixels == 0


def test_inherited_page_resources_are_audited_from_actual_parent_dictionary() -> None:
    # Given a page whose resources are inherited from its actual page-tree parent.
    raw = declared_pdf(
        "null", (image_object(2, 3),), parent_fields="/Resources << /XObject << /Im 4 0 R >> >>"
    )
    # When the native page metadata is admitted.
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    # Then the ancestor resource remains visible to the dimension guard.
    assert len(record.resource_audit.image_declarations) == 1


def test_missing_resource_tree_retains_observed_zero_without_inventing_a_dictionary() -> None:
    # Given a valid page with no resources on either page or page-tree parent.
    raw = declared_pdf("null")
    # When its blank physical-page appearance is measured.
    record = render_pdf_bytes(raw, 0, AppearanceSettings()).record
    # Then complete native observation supplies the zero denominator evidence.
    assert record.resource_audit.native_inventory_entries == 0
    assert record.resource_audit.image_declarations == ()


def test_native_page_tree_cycle_refuses_public_render_before_measurement() -> None:
    # Given an actual page-tree parent whose own parent points to itself.
    raw = declared_pdf("null", parent_fields="/Parent 2 0 R")
    # When the native loader rejects this actual malformed page tree before audit can start.
    with pytest.raises(AppearanceError):
        # Then the public boundary retains native failure without inventing an appearance.
        _ = render_pdf_bytes(raw, 0, AppearanceSettings())


def test_resource_inheritance_depth_policy_stops_before_native_inventory() -> None:
    # Given a real resource-less child page and a one-level inheritance budget.
    raw = declared_pdf("null")
    # When only that explicit finite ancestry depth is authorized.
    with (
        pymupdf.open(stream=raw, filetype="pdf") as document,
        pytest.raises(AppearanceAuditError) as caught,
    ):
        _ = audit_page(document, document[0], AppearanceSettings(max_audit_depth=1))
    # Then resource coverage is unknown instead of a fabricated zero native count.
    assert caught.value.audit.code == "metadata-work-bound"
    assert caught.value.audit.native_inventory_entries is None
