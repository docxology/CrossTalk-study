"""Real resource ambiguity, legacy custody and image-inventory work limits."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Literal, assert_never

import pymupdf
import pytest
from pydantic import TypeAdapter, ValidationError

from crosstalk.extract import extract_corpus
from crosstalk.image_native import native_pixels
from crosstalk.image_references import RESOURCES
from crosstalk.models import AcquisitionError
from crosstalk.records import ExtractionSummary, PageRecord, write_records

from .xref_fixtures import black_pair

if TYPE_CHECKING:
    from pathlib import Path


def source_at(root: Path, raw: bytes, *, many_resources: bool = False) -> Path:
    """Use a real native text layer and optionally an excessive real resource dictionary."""
    with pymupdf.open(stream=raw, filetype="pdf") as document:
        page = document[0]
        _ = TypeAdapter(float).validate_python(
            getattr(page, "insert_text")((30, 30), "Native software evidence remains available.")  # noqa: B009 -- Typed native boundary.
        )
        if many_resources:
            images = RESOURCES.validate_python(getattr(page, "get_images")(full=True))  # noqa: B009
            xref = images[0][0]
            resources = (
                f"<< /A {images[0][0]} 0 R /B {images[1][0]} 0 R "
                + " ".join(f"/R{i} {xref} 0 R" for i in range(127))
                + " >>"
            )
            page_xref = TypeAdapter(int).validate_python(getattr(page, "xref"))  # noqa: B009
            kind, value = TypeAdapter(tuple[str, str]).validate_python(
                getattr(document, "xref_get_key")(page_xref, "Resources")  # noqa: B009
            )
            assert kind == "xref"
            _ = TypeAdapter(type(None)).validate_python(
                getattr(document, "xref_set_key")(int(value.split()[0]), "XObject", resources)  # noqa: B009
            )
        encoded = TypeAdapter(bytes).validate_python(getattr(document, "tobytes")())  # noqa: B009
    path = root / "data/raw/pdf/pair.pdf"
    path.parent.mkdir(parents=True)
    _ = path.write_bytes(encoded)
    return path


def first_page(root: Path) -> PageRecord:
    return PageRecord.model_validate_json(
        (root / "data/processed/pages/pair.jsonl").read_bytes().splitlines()[0]
    )


def test_extraction_and_native_decoder_share_actual_resource_identity(tmp_path: Path) -> None:
    # Given equal sample streams with different source-image shapes.
    fixture = black_pair()
    _ = source_at(tmp_path, fixture.raw)
    # When the current extractor publishes resource-bound occurrences.
    result = extract_corpus(tmp_path)
    page = first_page(tmp_path)
    # Then exact known resource IDs and the same live provider authorize native decoding.
    assert result.issues[0].status == "complete"
    assert tuple(image.xref for image in page.images) == fixture.xrefs
    for image in page.images:
        assert image.path is not None
        raster = native_pixels(tmp_path, page, image, (tmp_path / image.path).read_bytes())
        assert raster.source_xref == image.xref
    assert page.producer is not None
    assert page.producer.library_version == "1.28.2"


def test_ambiguous_images_preserve_native_text_and_all_occurrence_gaps(tmp_path: Path) -> None:
    # Given two coincident equal-shape resources whose identities cannot be distinguished.
    _ = source_at(tmp_path, black_pair(same_shape=True, overlap=True).raw)
    # When native page extraction succeeds independently of image-reference resolution.
    result = extract_corpus(tmp_path)
    page = first_page(tmp_path)
    # Then text and both missing references remain explicit without invented assets.
    assert result.issues[0].status == "complete"
    assert "software evidence" in page.text
    assert len(page.images) == 2
    assert all(image.status == "reference-unavailable" for image in page.images)
    assert all(image.xref == 0 and image.path is None for image in page.images)
    assert page.image_inventory is not None
    assert page.image_inventory.occurrence_count == 2
    assert "image-reference-gaps" in page.quality


def test_inventory_work_bound_keeps_native_text_without_claiming_zero_images(
    tmp_path: Path,
) -> None:
    # Given129 actual named PDF resources, exceeding the128-report native-work bound.
    _ = source_at(tmp_path, black_pair().raw, many_resources=True)
    # When image inventory refuses the excessive native reporting workload.
    result = extract_corpus(tmp_path)
    page = first_page(tmp_path)
    # Then native text succeeds, while image coverage is unknown with an explicit reason.
    assert result.issues[0].status == "complete"
    assert "software evidence" in page.text
    assert page.images == ()
    assert page.image_inventory is not None
    assert page.image_inventory.status == "unavailable"
    assert page.image_inventory.occurrence_count == 2
    assert page.image_inventory.occurrence_count_basis == "native-occurrence-inventory"
    assert page.image_inventory.reason is not None


def test_version2_cache_is_preserved_before_version3_regeneration(tmp_path: Path) -> None:
    # Given genuine PDF extraction rewritten into an explicit sealed legacy2 derivative.
    pdf = source_at(tmp_path, black_pair().raw)
    initial = extract_corpus(tmp_path)
    page = first_page(tmp_path)
    legacy = page.model_copy(
        update={
            "extractor_version": "2",
            "producer": None,
            "image_inventory": None,
            "images": tuple(image.model_copy(update={"reference": None}) for image in page.images),
        }
    )
    _ = PageRecord.model_validate_json(legacy.model_dump_json())
    artifact = tmp_path / "data/processed/pages/pair.jsonl"
    write_records(artifact, (legacy,))
    old = artifact.read_bytes()
    digest = hashlib.sha256(old).hexdigest()
    outcome = initial.issues[0].model_copy(update={"page_artifact_sha256": digest})
    write_records(
        tmp_path / "output/reports/extraction.jsonl",
        (initial.model_copy(update={"issues": (outcome,)}),),
    )
    original = pdf.read_bytes()
    assets = {
        path.name: path.read_bytes() for path in (tmp_path / "data/processed/images").iterdir()
    }
    # When version3 evaluates the old independently sealed cache.
    result = extract_corpus(tmp_path)
    # Then exact legacy/raw/image bytes survive and only a new current derivative is admitted.
    assert result.issues[0].cache_action == "regenerated"
    assert (tmp_path / f"data/processed/page-history/{digest}.jsonl").read_bytes() == old
    assert pdf.read_bytes() == original
    assert all(
        (tmp_path / "data/processed/images" / name).read_bytes() == raw
        for name, raw in assets.items()
    )
    assert first_page(tmp_path).extractor_version == "3"


@pytest.mark.parametrize("change", ["producer", "count", "reference"])
def test_parsed_version3_refuses_incomplete_custody(
    tmp_path: Path, change: Literal["producer", "count", "reference"]
) -> None:
    # Given a real current extraction with complete reference custody.
    _ = source_at(tmp_path, black_pair().raw)
    _ = extract_corpus(tmp_path)
    page = first_page(tmp_path)
    # When serialized evidence removes or contradicts a required v3 fact.
    match change:
        case "producer":
            altered = page.model_copy(update={"producer": None})
        case "count":
            assert page.image_inventory is not None
            inventory = page.image_inventory.model_copy(update={"occurrence_count": 9})
            altered = page.model_copy(update={"image_inventory": inventory})
        case "reference":
            altered = page.model_copy(
                update={
                    "images": (
                        page.images[0].model_copy(update={"reference": None}),
                        *page.images[1:],
                    )
                }
            )
        case _:
            assert_never(change)
    # Then the parsed boundary rejects it before a consumer can authorize image decoding.
    with pytest.raises(ValidationError):
        _ = PageRecord.model_validate_json(altered.model_dump_json())


def test_native_decoder_refuses_changed_source_after_valid_extraction(tmp_path: Path) -> None:
    # Given a current source-bound occurrence, then different original PDF bytes.
    pdf = source_at(tmp_path, black_pair().raw)
    _ = extract_corpus(tmp_path)
    page = first_page(tmp_path)
    image = page.images[0]
    assert image.path is not None
    encoded = (tmp_path / image.path).read_bytes()
    _ = pdf.write_bytes(pdf.read_bytes() + b"\n% changed\n")
    # When the native fallback tries to decode the former reference.
    with pytest.raises(AcquisitionError):
        _ = native_pixels(tmp_path, page, image, encoded)
    # Then source identity cannot be replaced by a valid image header or xref alone.


def test_sealed_cache_with_different_native_runtime_identity_is_regenerated(tmp_path: Path) -> None:
    # Given valid source/page/image bytes but a sealed cache attributed to another native runtime.
    _ = source_at(tmp_path, black_pair().raw)
    _ = extract_corpus(tmp_path)
    page = first_page(tmp_path)
    assert page.producer is not None
    former = page.producer.model_copy(update={"library_distribution_sha256": "0" * 64})
    artifact = tmp_path / "data/processed/pages/pair.jsonl"
    write_records(artifact, (page.model_copy(update={"producer": former}),))
    changed = artifact.read_bytes()
    digest = hashlib.sha256(changed).hexdigest()
    receipt = tmp_path / "output/reports/extraction.jsonl"
    prior = ExtractionSummary.model_validate_json(receipt.read_bytes())
    outcome = prior.issues[0].model_copy(update={"page_artifact_sha256": digest})
    write_records(receipt, (prior.model_copy(update={"issues": (outcome,)}),))
    # When cache admission compares actual native distribution content with the producer record.
    result = extract_corpus(tmp_path)
    # Then a matching page seal and unchanged version/wrapper cannot authorize native-runtime reuse.
    assert not result.issues[0].resumed
    assert result.issues[0].cache_action == "regenerated"
    assert (tmp_path / f"data/processed/page-history/{digest}.jsonl").read_bytes() == changed
    assert first_page(tmp_path).producer == page.producer
