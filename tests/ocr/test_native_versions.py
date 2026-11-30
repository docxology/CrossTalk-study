"""Schema-only version/header fixtures; actual v3 corpus admission remains a separate proof."""

from __future__ import annotations

import json

import pytest
from pydantic import JsonValue, ValidationError

from crosstalk.ocr_source import NativePage


def producer() -> dict[str, JsonValue]:
    """Finite parser data, not a claimed current extraction or manager receipt."""
    return {
        "method": "native-text-resource-reference-v3",
        "library": "PyMuPDF",
        "library_version": "schema-fixture",
        "library_wrapper_sha256": "1" * 64,
        "library_distribution_sha256": "2" * 64,
        "library_distribution_files": 1,
        "library_distribution_bytes": 1,
        "implementation_sha256": "3" * 64,
    }


def row(version: str) -> dict[str, JsonValue]:
    value: dict[str, JsonValue] = {
        "issue_id": "schema-fixture",
        "source_sha256": "4" * 64,
        "page_index": 0,
        "text": "schema-only text",
        "extractor_version": version,
    }
    if version == "3":
        value["producer"] = producer()
        value["image_inventory"] = {
            "status": "enumerated",
            "occurrence_count": 0,
            "occurrence_count_basis": "native-occurrence-inventory",
            "reference_status_counts": [],
            "reason": None,
        }
    return value


@pytest.mark.parametrize("version", ["2", "3", "synthetic-raster-fixture-1"])
def test_explicit_version_schema_accepts_only_its_declared_shape(version: str) -> None:
    parsed = NativePage.model_validate_json(json.dumps(row(version)))
    assert parsed.extractor_version == version


@pytest.mark.parametrize("field", ["producer", "image_inventory"])
def test_v3_string_alone_cannot_promote_legacy_record(field: str) -> None:
    value = row("3")
    _ = value.pop(field)
    with pytest.raises(ValidationError, match="explicit producer and inventory"):
        _ = NativePage.model_validate_json(json.dumps(value))


def test_legacy_and_fixture_versions_cannot_carry_v3_evidence() -> None:
    for version in ("2", "synthetic-raster-fixture-1"):
        value = row(version)
        value["producer"] = producer()
        with pytest.raises(ValidationError, match="cannot carry v3"):
            _ = NativePage.model_validate_json(json.dumps(value))


@pytest.mark.parametrize("known", [False, True])
def test_unavailable_inventory_keeps_unknown_or_observed_count_explicit(*, known: bool) -> None:
    value = row("3")
    value["image_inventory"] = {
        "status": "unavailable",
        "occurrence_count": 2 if known else None,
        "occurrence_count_basis": "native-occurrence-inventory" if known else None,
        "reason": "software parser limitation",
        "reference_status_counts": [],
    }
    parsed = NativePage.model_validate_json(json.dumps(value))
    assert parsed.image_inventory is not None
    assert parsed.image_inventory.occurrence_count == (2 if known else None)


@pytest.mark.parametrize("kind", ["basis", "sum", "duplicate", "limitation"])
def test_contradictory_inventory_metadata_refuses(kind: str) -> None:
    value = row("3")
    inventories: dict[str, dict[str, JsonValue]] = {
        "basis": {"status": "enumerated", "occurrence_count": 0},
        "sum": {
            "status": "enumerated",
            "occurrence_count": 1,
            "occurrence_count_basis": "native-occurrence-inventory",
        },
        "duplicate": {
            "status": "enumerated",
            "occurrence_count": 2,
            "occurrence_count_basis": "native-occurrence-inventory",
            "reference_status_counts": [
                {"status": "same", "count": 1},
                {"status": "same", "count": 1},
            ],
        },
        "limitation": {"status": "unavailable"},
    }
    value["image_inventory"] = inventories[kind]
    with pytest.raises(ValidationError, match=r"inventory|limitation"):
        _ = NativePage.model_validate_json(json.dumps(value))
