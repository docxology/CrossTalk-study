"""Unknown visual coverage and attributed native counts remain distinct parsed evidence."""

from typing import Literal, assert_never

import pymupdf
import pytest
from pydantic import ValidationError

from crosstalk.extraction_method import current_extraction_producer
from crosstalk.image_inventory import ImageInventory, scan_image_references

from .xref_fixtures import black_pair


@pytest.mark.parametrize("kind", ["version", "wrapper"])
def test_unqualified_backend_is_explicitly_unavailable_with_unknown_occurrence_count(
    kind: Literal["version", "wrapper"],
) -> None:
    # Given a real PDF and producer metadata outside the independently qualified runtime branch.
    actual = current_extraction_producer()
    match kind:
        case "version":
            foreign = actual.model_copy(update={"library_version": "0.0.0"})
        case "wrapper":
            foreign = actual.model_copy(update={"library_wrapper_sha256": "0" * 64})
        case _:
            assert_never(kind)
    fixture = black_pair()
    with pymupdf.open(stream=fixture.raw, filetype="pdf") as document:
        # When the reference provider checks that runtime qualification boundary.
        result = scan_image_references(document[0], foreign)
    # Then unavailable coverage is not a measured zero or a guessed pair of asset references.
    assert result.inventory.status == "unavailable"
    assert result.inventory.occurrence_count is None
    assert result.inventory.occurrence_count_basis is None
    assert result.inventory.reason is not None
    assert result.references == ()


@pytest.mark.parametrize("kind", ["missing", "invented"])
def test_parsed_native_count_requires_matching_observation_basis(
    kind: Literal["missing", "invented"],
) -> None:
    # Given an explicitly unavailable scan with either a known attributed count or unknown count.
    inventory = ImageInventory(
        status="unavailable",
        occurrence_count=2,
        occurrence_count_basis="native-occurrence-inventory",
        reason="Reference work refused",
    )
    match kind:
        case "missing":
            altered = inventory.model_copy(update={"occurrence_count_basis": None})
        case "invented":
            altered = inventory.model_copy(update={"occurrence_count": None})
        case _:
            assert_never(kind)
    # When a serialized record contradicts its count/basis relationship.
    with pytest.raises(ValidationError):
        _ = ImageInventory.model_validate_json(altered.model_dump_json())
    # Then missingness cannot be silently relabeled as a measured zero or invented observation.
