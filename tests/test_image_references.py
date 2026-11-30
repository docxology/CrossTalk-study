"""Actual PDF objects prove resource resolution or explicit ambiguity without mocked lookups."""

import hashlib
from typing import ClassVar

import pymupdf
from pydantic import BaseModel, ConfigDict, TypeAdapter

from crosstalk.image_references import image_references

from .xref_fixtures import black_pair


class NativeSamples(BaseModel):
    """Read native geometry and actual samples at a typed dependency boundary."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)
    width: int
    height: int
    samples: bytes


def test_equal_black_samples_with_different_shapes_resolve_actual_named_objects() -> None:
    # Given two real distinct XObjects with the same RGB samples but different image shapes.
    fixture = black_pair()
    before = hashlib.sha256(fixture.raw).hexdigest()
    with pymupdf.open(stream=fixture.raw, filetype="pdf") as document:
        samples = tuple(
            NativeSamples.model_validate(pymupdf.Pixmap(document, xref)) for xref in fixture.xrefs
        )
        assert samples[0].samples == samples[1].samples
        assert (samples[0].width, samples[0].height) != (samples[1].width, samples[1].height)
        # When resolution uses independent actual resource positions instead of pixel digests.
        references = image_references(document[0])
    # Then the exact known resource identities survive and no decoded digest is needed.
    assert tuple(row.resolved_xref for row in references) == fixture.xrefs
    assert all(row.resolution_status == "resolved-xobject" for row in references)
    assert all(row.reported_xref is None for row in references)
    assert hashlib.sha256(fixture.raw).hexdigest() == before


def test_same_shape_different_masks_at_distinct_positions_preserve_mask_context() -> None:
    # Given equal base samples and dimensions with distinct separate masks and positions.
    fixture = black_pair(same_shape=True, masked=True)
    with pymupdf.open(stream=fixture.raw, filetype="pdf") as document:
        # When actual resource positions uniquely distinguish the two named references.
        references = image_references(document[0])
    # Then no base-pixel equivalence can erase the actual separate mask references.
    assert tuple(row.resolved_xref for row in references) == fixture.xrefs
    assert tuple(row.resolved_smask_xref for row in references) == fixture.masks


def test_matching_dimensions_and_position_do_not_choose_first_candidate() -> None:
    # Given two named references with identical base pixels, dimensions and placement.
    fixture = black_pair(same_shape=True, overlap=True, masked=True)
    with pymupdf.open(stream=fixture.raw, filetype="pdf") as document:
        # When occurrence metadata cannot independently identify which reference produced a row.
        references = image_references(document[0])
    # Then both candidate identities remain explicit and neither becomes a resolved asset.
    assert len(references) == 2
    assert all(row.resolution_status == "ambiguous-reference" for row in references)
    assert all(row.candidate_xrefs == tuple(sorted(fixture.xrefs)) for row in references)
    assert all(row.resolved_xref is None for row in references)
    assert all(row.resolved_resource_name is None for row in references)


def test_unproved_rotated_frame_never_promotes_a_shifted_geometry_match() -> None:
    # Given the real generated source, then an unqualified rotated coordinate frame.
    fixture = black_pair()
    with pymupdf.open(stream=fixture.raw, filetype="pdf") as document:
        page = document[0]
        _ = TypeAdapter(type(None)).validate_python(
            getattr(page, "set_rotation")(90)  # noqa: B009 -- Typed native fixture boundary.
        )
        # When native occurrence/resource coordinate equivalence has not been proved.
        references = image_references(page)
    # Then geometry alone cannot silently assign a different resource in another frame.
    assert references
    assert all(row.resolved_xref is None for row in references)
    assert all(
        candidate.position_status == "coordinate-frame-unproved"
        for row in references
        for candidate in row.candidates
    )
