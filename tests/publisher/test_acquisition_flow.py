"""One paced acquisition run, then verified reuse, coverage, extraction and the CLI."""

from __future__ import annotations

import json
import os
import time
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from typer.testing import CliRunner

from crosstalk.acquire import PendingIssue
from crosstalk.acquisition_ledger import AcquisitionLedger
from crosstalk.models import AcquisitionError
from crosstalk.publisher_cli import publisher_app
from crosstalk.publisher_download import (
    _bounded_pending,
    _observations,
    _selected_work,
    acquire_publisher_with_client,
    download_publisher,
)
from crosstalk.publisher_history import failed_attempts, publisher_events
from crosstalk.publisher_index import (
    extract_publisher,
    publisher_pdf_paths,
    write_publisher_coverage,
)
from crosstalk.publisher_inventory import read_publisher_inventory
from tests.publisher.fixtures import prepared, publisher_client, text_pdf
from tests.publisher.test_reader import UnpacedReader
from tests.test_acquire_http import Route

if TYPE_CHECKING:
    from pathlib import Path

    from tests.test_acquire_http import LoopbackArchive

pytest_plugins = ("tests.test_acquire_http",)
ROBOTS = Route(200, b"User-agent: *\nCrawl-delay: 0\n")
PDF_PATH = "/crossTalkIssues/issue-one.pdf"


def test_run_reuse_coverage_extraction_and_cli(archive: LoopbackArchive, tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    archive.routes["/robots.txt"] = ROBOTS
    archive.routes[PDF_PATH] = Route(200, text_pdf("Publisher body text for extraction."))
    with publisher_client(archive) as client:
        run = acquire_publisher_with_client(inventory, client, (4, 10.0, 200.0, 3))
    assert (run.attempted, run.verified_existing, run.environment_state) == (
        1,
        0,
        "batch-finished",
    )
    assert (run.captured_cards, run.public_pdf_candidates, run.contact_only) == (2, 1, 1)
    assert run.receipts[0].status == "downloaded"
    assert not run.archive_complete
    # A second run only verifies local bytes and sends no request.
    before = list(archive.paths)
    with publisher_client(archive) as client:
        again = acquire_publisher_with_client(inventory, client, (4, 10.0, 200.0, 3))
    assert (again.attempted, again.verified_existing) == (0, 1)
    assert archive.paths == before
    assert len(publisher_events(inventory.root)) == 3
    # Coverage reports verified bytes and an extraction that has not run.
    coverage = write_publisher_coverage(inventory.root)
    assert coverage.summary.verified_local_pdfs == 1
    assert coverage.summary.current_extractions == 0
    assert "Printed date unreviewed" in (
        inventory.root / "output/reports/publisher-coverage.html"
    ).read_text(encoding="utf-8")
    # Extraction rebinds coverage to the measured result.
    result = extract_publisher(inventory.root, 5)
    assert result.issues
    assert write_publisher_coverage(inventory.root).summary.current_extractions == 1
    runner = CliRunner()
    indexed = runner.invoke(publisher_app, ["index", "--root", str(tmp_path)])
    assert indexed.exit_code == 0
    assert json.loads(indexed.stdout)["verified_local_pdfs"] == 1
    extracted = runner.invoke(
        publisher_app, ["extract", "--root", str(tmp_path), "--max-pages", "3"]
    )
    assert extracted.exit_code == 0


def test_unknown_local_pdf_blocks_extraction(archive: LoopbackArchive, tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    pdfs = inventory.root / "data/raw/pdf"
    pdfs.mkdir(parents=True, exist_ok=True)
    _ = (pdfs / "stray.pdf").write_bytes(text_pdf())
    coverage = write_publisher_coverage(inventory.root)
    assert coverage.summary.unknown_local_pdf_ids == ("stray",)
    with pytest.raises(AcquisitionError, match="integrity review"):
        _ = extract_publisher(inventory.root)
    assert publisher_pdf_paths(pdfs) == (pdfs / "stray.pdf",)
    with pytest.raises(AcquisitionError, match="bound"):
        _ = publisher_pdf_paths(pdfs, 0)


def test_failure_streak_and_retry_cap(archive: LoopbackArchive, tmp_path: Path) -> None:
    extra = [
        {
            "card_key": f"extra-{n}",
            "title": f"Extra {n}",
            "access": "public-pdf",
            "pdf_url": f"https://afscsoftware.dso.mil/crossTalkIssues/extra-{n}.pdf",
        }
        for n in range(3)
    ]
    inventory = prepared(tmp_path, extra=extra)
    archive.routes["/robots.txt"] = ROBOTS
    pending = tuple(PendingIssue(source, None) for source in inventory.sources)
    run_id = uuid4().hex
    ledger = AcquisitionLedger(inventory.root, inventory.proof.sources_sha256, run_id, ())
    with publisher_client(archive) as client:
        reader = UnpacedReader(client, 10.0, time.monotonic() + 200.0, inventory, run_id)
        receipts, state = _selected_work(pending, reader, ledger, 2)
    assert state == "failure-cap"
    assert [row.status for row in receipts] == ["failed", "failed"]
    events = publisher_events(inventory.root)
    assert failed_attempts(events) == 2
    # The per-source retry cap withholds sources that already failed enough times.
    refreshed = AcquisitionLedger(
        inventory.root, inventory.proof.sources_sha256, uuid4().hex, events
    )
    selected, capped = _bounded_pending(pending, refreshed, inventory.root / "data/raw/pdf", 1)
    assert len(capped) == 2
    assert len(selected) == len(pending) - 2
    assert all("retry cap" in (row.error or "") for row in capped)


def test_network_failure_stops_the_batch(archive: LoopbackArchive, tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    archive.routes["/robots.txt"] = ROBOTS
    archive.routes[PDF_PATH] = Route(503, b"")
    pending = (PendingIssue(inventory.sources[0], None),)
    run_id = uuid4().hex
    ledger = AcquisitionLedger(inventory.root, inventory.proof.sources_sha256, run_id, ())
    with publisher_client(archive) as client:
        reader = UnpacedReader(client, 10.0, time.monotonic() + 200.0, inventory, run_id)
        _, state = _selected_work(pending, reader, ledger, 3)
    assert state == "network-unavailable"
    # Environmental failures never consume a source retry slot.
    assert failed_attempts(publisher_events(inventory.root)) == 0


def test_short_budget_exhausts_before_new_work(archive: LoopbackArchive, tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    with publisher_client(archive) as client:
        run = acquire_publisher_with_client(inventory, client, (None, 10.0, 30.0, 3))
    assert run.environment_state == "budget-exhausted"
    assert run.time_budget_exhausted
    assert run.attempted == 0
    assert archive.paths == []


def test_acquire_refuses_changed_inventory_and_redirecting_client(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    inventory = prepared(tmp_path)
    sources = inventory.root / "data/manifest/publisher-sources.jsonl"
    original = sources.read_text(encoding="utf-8")
    with publisher_client(archive) as client:
        _ = sources.write_text(original.replace("Issue One", "Edited"), encoding="utf-8")
        with pytest.raises(AcquisitionError):
            _ = acquire_publisher_with_client(inventory, client, (1, 10.0, 100.0, 1))
    with pytest.raises(AcquisitionError):
        _ = download_publisher(tmp_path, 1, 1.0)


def refusals(root: Path, inventory_root: Path) -> list[str]:
    """Run the local observation pass and return the retained refusal reasons."""
    inventory = read_publisher_inventory(inventory_root)
    ledger = AcquisitionLedger(inventory.root, inventory.proof.sources_sha256, uuid4().hex, ())
    observed, pending, capped = _observations(inventory, ledger, 3)
    assert root.exists()
    assert not observed
    assert not capped
    return [row.refusal or "" for row in pending]


def test_unpinned_local_payload_is_preserved_and_refused(tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    target = inventory.root / "data/raw/pdf/ct-afsc-issue-one.pdf"
    target.parent.mkdir(parents=True, exist_ok=True)
    _ = target.write_bytes(text_pdf("Unattributed local bytes."))
    reasons = refusals(tmp_path, inventory.root)
    assert any("digest evidence" in reason for reason in reasons)
    assert target.read_bytes().startswith(b"%PDF-")


def test_directory_hardlink_and_symlink_payloads_are_refused(tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    pdfs = inventory.root / "data/raw/pdf"
    pdfs.mkdir(parents=True, exist_ok=True)
    target = pdfs / "ct-afsc-issue-one.pdf"
    target.mkdir()
    assert any("regular file" in reason for reason in refusals(tmp_path, inventory.root))
    target.rmdir()
    original = tmp_path / "original.pdf"
    _ = original.write_bytes(text_pdf("Aliased bytes."))
    os.link(original, target)
    assert any("hardlink alias" in reason for reason in refusals(tmp_path, inventory.root))
    target.unlink()
    target.symlink_to(original)
    assert any("symlink" in reason for reason in refusals(tmp_path, inventory.root))
    assert original.exists()
