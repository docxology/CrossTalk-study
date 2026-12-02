"""Publisher catalog import, dataset custody and inventory proofs on real files."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

import pytest

from crosstalk.models import AcquisitionError
from crosstalk.publisher_catalog import import_publisher_catalog, read_publisher_catalog
from crosstalk.publisher_dataset import (
    publish_publisher_records,
    publisher_dataset,
    publisher_path,
    read_publisher_bytes,
)
from crosstalk.publisher_inventory import prepare_publisher_inventory, read_publisher_inventory
from crosstalk.publisher_records import PublisherCatalogRow
from tests.publisher.fixtures import PDF_ONE, PDF_TWO, prepared, snapshot_json

if TYPE_CHECKING:
    from pathlib import Path


def write_snapshot(project: Path, extra: list[dict[str, object]] | None = None) -> Path:
    path = project / "snapshot.json"
    _ = path.write_text(snapshot_json(extra=extra), encoding="utf-8")
    return path


def test_import_counts_cards_and_is_idempotent(tmp_path: Path) -> None:
    snapshot = write_snapshot(tmp_path)
    first = import_publisher_catalog(snapshot, tmp_path)
    catalog = tmp_path / "data/manifest/publisher-catalog.jsonl"
    stamp = catalog.stat().st_mtime_ns
    second = import_publisher_catalog(snapshot, tmp_path)
    assert (first.records, first.public_pdf_locators, first.contact_only) == (2, 1, 1)
    assert second.catalog_sha256 == first.catalog_sha256
    assert catalog.stat().st_mtime_ns == stamp
    frame = read_publisher_catalog(tmp_path)
    assert [row.record_id for row in frame.rows] == ["ct-afsc-issue-one", "ct-afsc-contact-card"]
    assert all(isinstance(row, PublisherCatalogRow) and not row.pdf_verified for row in frame.rows)


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ([{"card_key": "issue-one", "title": "Dup", "access": "contact-only"}], "duplicate"),
        (
            [{"card_key": "other", "title": "Dup", "access": "public-pdf", "pdf_url": PDF_ONE}],
            "duplicate publisher PDF",
        ),
    ],
)
def test_import_refuses_duplicate_cards(
    tmp_path: Path, extra: list[dict[str, object]], message: str
) -> None:
    with pytest.raises(AcquisitionError, match=message):
        _ = import_publisher_catalog(write_snapshot(tmp_path, extra), tmp_path)


def test_import_refuses_input_aliasing_an_output(tmp_path: Path) -> None:
    _ = import_publisher_catalog(write_snapshot(tmp_path), tmp_path)
    alias = tmp_path / "alias.json"
    os.link(tmp_path / "data/manifest/publisher-catalog.jsonl", alias)
    with pytest.raises(Exception, match=r"alias|json|Invalid|independent"):
        _ = import_publisher_catalog(alias, tmp_path)


def test_stale_catalog_is_refused(tmp_path: Path) -> None:
    _ = import_publisher_catalog(write_snapshot(tmp_path), tmp_path)
    catalog = tmp_path / "data/manifest/publisher-catalog.jsonl"
    lines = catalog.read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    row["candidate"]["title"] = "Edited"
    _ = catalog.write_text(json.dumps(row) + "\n" + lines[1] + "\n", encoding="utf-8")
    with pytest.raises(AcquisitionError, match="stale"):
        _ = read_publisher_catalog(tmp_path)


def test_dataset_marker_and_path_custody(tmp_path: Path) -> None:
    root = publisher_dataset(tmp_path)
    assert publisher_dataset(tmp_path) == root
    assert read_publisher_bytes(root, "publisher-dataset.json").endswith(b"\n")
    with pytest.raises(AcquisitionError):
        _ = publisher_path(root, "../escape")
    with pytest.raises(AcquisitionError):
        _ = publisher_path(root, "/absolute")
    with pytest.raises(AcquisitionError, match="bound"):
        _ = read_publisher_bytes(root, "publisher-dataset.json", 0)
    link = root / "link"
    link.symlink_to(root / "publisher-dataset.json")
    with pytest.raises(AcquisitionError, match="symlink"):
        _ = publisher_path(root, "link")
    _ = (root / "publisher-dataset.json").write_text("{}", encoding="utf-8")
    with pytest.raises(Exception, match=r"marker|valid|conflicting"):
        _ = publisher_dataset(tmp_path)


def test_unmarked_occupied_dataset_is_preserved(tmp_path: Path) -> None:
    root = tmp_path / "data/publisher"
    root.mkdir(parents=True)
    _ = (root / "stray.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(AcquisitionError, match="occupied"):
        _ = publisher_dataset(tmp_path)
    assert (root / "stray.txt").read_text(encoding="utf-8") == "keep"


def test_oversized_and_aliased_metadata_is_refused(tmp_path: Path) -> None:
    root = publisher_dataset(tmp_path)
    big = root / "big.bin"
    _ = big.write_bytes(b"x" * 20)
    with pytest.raises(AcquisitionError, match="oversized"):
        _ = read_publisher_bytes(root, "big.bin", 5)
    os.link(big, root / "twin.bin")
    with pytest.raises(AcquisitionError, match="independent"):
        _ = read_publisher_bytes(root, "big.bin")


def test_records_publish_only_when_changed(tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    target = inventory.root / "data/manifest/publisher-inventory.jsonl"
    stamp = target.stat().st_mtime_ns
    publish_publisher_records(
        inventory.root, "data/manifest/publisher-inventory.jsonl", (inventory.proof,)
    )
    assert target.stat().st_mtime_ns == stamp


def test_inventory_separates_public_and_contact_cards(tmp_path: Path) -> None:
    inventory = prepared(
        tmp_path,
        extra=[
            {"card_key": "issue-two", "title": "Two", "access": "public-pdf", "pdf_url": PDF_TWO}
        ],
    )
    assert [row.issue_id for row in inventory.sources] == ["ct-afsc-issue-one", "ct-afsc-issue-two"]
    assert (inventory.proof.cards, inventory.proof.public_pdf_candidates) == (3, 2)
    assert inventory.proof.contact_only == 1
    assert not inventory.proof.archive_complete
    assert read_publisher_inventory(inventory.root) == inventory
    assert prepare_publisher_inventory(tmp_path) == inventory


def test_inventory_detects_edited_sources(tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    sources = inventory.root / "data/manifest/publisher-sources.jsonl"
    _ = sources.write_text(
        sources.read_text(encoding="utf-8").replace("Issue One", "Changed"), encoding="utf-8"
    )
    with pytest.raises(AcquisitionError, match="disagrees"):
        _ = read_publisher_inventory(inventory.root)
