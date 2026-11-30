"""Coincident inline/repeated paints and contradictory parsed records cannot invent identity."""

from typing import Literal, assert_never

import pymupdf
import pytest
from pydantic import ValidationError

from crosstalk.image_reference_records import ImageReference
from crosstalk.image_references import image_references

from .xref_fixtures import black_pair


def test_inline_image_and_xobject_at_same_position_do_not_share_a_resolved_xref() -> None:
    # Given one actual named XObject and a real inline RGB image with equal dimensions/bbox.
    fixture = black_pair(inline_overlay=True)
    with pymupdf.open(stream=fixture.raw, filetype="pdf") as document:
        # When occurrence metadata lacks independent inline/resource identity.
        references = image_references(document[0])
    # Then neither coincident occurrence is guessed to be the sole named resource.
    assert len(references) == 2
    assert all(row.candidate_xrefs == (fixture.xrefs[0],) for row in references)
    assert all(row.coincident_occurrence_count == 2 for row in references)
    assert all(row.resolution_status == "ambiguous-reference" for row in references)
    assert all(row.resolved_xref is None for row in references)


def test_repeated_resource_at_identical_position_keeps_occurrence_context_unproved() -> None:
    # Given one named resource painted twice at an identical location.
    fixture = black_pair(repeat_first=True)
    with pymupdf.open(stream=fixture.raw, filetype="pdf") as document:
        # When a bbox accessor proves a location but cannot prove occurrence multiplicity.
        references = image_references(document[0])
    # Then one matching xref cannot be promoted independently for both metadata rows.
    assert len(references) == 2
    assert all(row.coincident_occurrence_count == 2 for row in references)
    assert all(row.resolution_status == "ambiguous-reference" for row in references)
    assert all(row.resolved_xref is None for row in references)


@pytest.mark.parametrize(
    "change",
    [
        "dimensions",
        "bbox",
        "owner",
        "name-count",
        "reference-set",
        "multiplicity",
        "status",
    ],
)
def test_parsed_resolved_record_refuses_contradictory_evidence(
    change: Literal[
        "dimensions", "bbox", "owner", "name-count", "reference-set", "multiplicity", "status"
    ],
) -> None:
    # Given a genuine generated-PDF resolution rather than a hand-authored success record.
    fixture = black_pair()
    with pymupdf.open(stream=fixture.raw, filetype="pdf") as document:
        reference = image_references(document[0])[0]
    candidate = reference.candidates[0]
    # When any independently required part of the serialized record is contradicted.
    match change:
        case "dimensions":
            altered = reference.model_copy(update={"width": reference.width + 1})
        case "bbox":
            bbox = candidate.bbox
            assert bbox is not None
            moved = candidate.model_copy(
                update={"bbox": (bbox[0] + 2, bbox[1], bbox[2] + 2, bbox[3])}
            )
            altered = reference.model_copy(update={"candidates": (moved,)})
        case "owner":
            altered = reference.model_copy(
                update={"candidates": (candidate.model_copy(update={"referencer_xref": 1}),)}
            )
        case "name-count":
            altered = reference.model_copy(
                update={"candidates": (candidate.model_copy(update={"resource_name_count": 2}),)}
            )
        case "reference-set":
            altered = reference.model_copy(update={"candidate_xrefs": (999,)})
        case "multiplicity":
            altered = reference.model_copy(update={"coincident_occurrence_count": 2})
        case "status":
            altered = reference.model_copy(update={"resolution_status": "unclassified-reference"})
        case _:
            assert_never(change)
    # Then a parsed seal/caller record must fail even before live-source recomputation.
    with pytest.raises(ValidationError):
        _ = ImageReference.model_validate_json(altered.model_dump_json())
