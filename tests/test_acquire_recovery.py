"""Real-file crash boundaries, fair queued batches and append-only evidence."""

from __future__ import annotations

import hashlib
import os
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from crosstalk.acquire import download_manifest
from crosstalk.acquisition_ledger import AcquisitionLedger, read_events
from crosstalk.acquisition_lock import project_lock
from crosstalk.acquisition_records import read_download_summary
from crosstalk.models import AcquisitionError, DownloadReceipt, Issue, file_digest, safe_directory

if TYPE_CHECKING:
    from pathlib import Path

PDF = b"%PDF-1.7\nprepared recovery fixture\n"


def inventory(root: Path, names: tuple[str, ...]) -> tuple[Path, tuple[Issue, ...]]:
    issues = tuple(
        Issue(
            issue_id=name,
            title=name,
            landing_url=f"https://calhoun.nps.edu/items/{name}",
            pdf_url=f"https://calhoun.nps.edu/server/api/core/bitstreams/{name}/content",
        )
        for name in names
    )
    path = safe_directory(root, "data/manifest") / "issues.jsonl"
    _ = path.write_text("\n".join(issue.model_dump_json() for issue in issues) + "\n")
    return path, issues


def prepared(root: Path, manifest: Path, issue: Issue) -> Path:
    """Materialize the exact durable boundary immediately before final PDF publication."""
    directory = safe_directory(root, "data/raw/pdf")
    partial = directory / f".{issue.issue_id}-fixture.part"
    _ = partial.write_bytes(PDF)
    target = directory / f"{issue.issue_id}.pdf"
    receipt = DownloadReceipt(
        issue_id=issue.issue_id,
        pdf_url=issue.pdf_url,
        status="downloaded",
        path=str(target),
        sha256=hashlib.sha256(PDF).hexdigest(),
        byte_count=len(PDF),
    )
    ledger = AcquisitionLedger(root, file_digest(manifest), uuid4().hex, read_events(root))
    ledger.begin(issue).prepare(partial, receipt)
    return partial


def test_published_pdf_recovers_without_finished_receipt_or_request(tmp_path: Path) -> None:
    # Given the real prepared-before-link boundary followed by a simulated interruption.
    manifest, issues = inventory(tmp_path, ("first",))
    partial = prepared(tmp_path, manifest, issues[0])
    target = partial.parent / "first.pdf"
    os.link(partial, target)
    before = target.stat().st_mtime_ns
    # When the full public entry point resumes without downloads.json or a finished event.
    run = download_manifest(manifest, tmp_path, limit=1)
    # Then live bytes are verified without rewrite or HTTP, and recovery is recorded durably.
    assert (run.verified_existing, run.attempted, run.receipts[0].status) == (1, 0, "verified")
    assert (target.read_bytes(), target.stat().st_mtime_ns) == (PDF, before)
    assert any(
        event.stage == "finished"
        and event.receipt is not None
        and event.receipt.status == "verified"
        for event in read_events(tmp_path)
    )


def test_repeated_small_batches_advance_past_verified_files(tmp_path: Path) -> None:
    # Given two complete prepared payloads and a one-item acquisition limit.
    manifest, issues = inventory(tmp_path, ("first", "second"))
    _ = prepared(tmp_path, manifest, issues[0])
    _ = prepared(tmp_path, manifest, issues[1])
    first = download_manifest(manifest, tmp_path, limit=1)
    first_path = tmp_path / "data/raw/pdf/first.pdf"
    before = first_path.stat().st_mtime_ns
    # When a second bounded batch resumes the same inventory.
    second = download_manifest(manifest, tmp_path, limit=1)
    # Then verified work consumes no queue slot and the next missing source is recovered.
    assert (first.attempted, first.deferred) == (1, 1)
    assert (second.verified_existing, second.attempted, second.deferred) == (1, 1, 0)
    assert (tmp_path / "data/raw/pdf/second.pdf").read_bytes() == PDF
    assert first_path.stat().st_mtime_ns == before


def test_unproven_existing_file_is_preserved_and_failed(tmp_path: Path) -> None:
    # Given a plausible PDF with no manifest or historical digest evidence.
    manifest, _issues = inventory(tmp_path, ("first",))
    target = safe_directory(tmp_path, "data/raw/pdf") / "first.pdf"
    _ = target.write_bytes(PDF)
    # When acquisition encounters the occupied source slot.
    run = download_manifest(manifest, tmp_path, limit=1)
    # Then byte identity is never inferred from a filename or magic header.
    assert (run.receipts[0].status, target.read_bytes()) == ("failed", PDF)
    assert tuple(event.stage for event in read_events(tmp_path)) == ("started", "finished")


def test_failed_first_source_cannot_starve_unseen_work(tmp_path: Path) -> None:
    # Given an older failed first source and a recoverable second source.
    manifest, issues = inventory(tmp_path, ("first", "second"))
    _ = prepared(tmp_path, manifest, issues[0])
    _ = prepared(tmp_path, manifest, issues[1])
    _ = (safe_directory(tmp_path, "data/raw/pdf") / "first.pdf").write_bytes(b"unproven")
    first = download_manifest(manifest, tmp_path, limit=1)
    # When a bounded retry reconsiders the remaining work by last-attempt age.
    second = download_manifest(manifest, tmp_path, limit=1)
    # Then the second source progresses rather than retrying the first forever.
    assert first.receipts[0].status == "failed"
    assert any(
        receipt.issue_id == "second" and receipt.status == "verified" for receipt in second.receipts
    )


def test_prior_failed_event_does_not_erase_prepared_digest(tmp_path: Path) -> None:
    # Given complete prepared bytes and a later failed publication observation.
    manifest, issues = inventory(tmp_path, ("first",))
    partial = prepared(tmp_path, manifest, issues[0])
    target = partial.parent / "first.pdf"
    os.link(partial, target)
    ledger = AcquisitionLedger(tmp_path, file_digest(manifest), uuid4().hex, read_events(tmp_path))
    ledger.begin(issues[0]).finish(
        DownloadReceipt(
            issue_id="first",
            pdf_url=issues[0].pdf_url,
            status="failed",
            path=str(target),
            error="interrupted observation",
        )
    )
    # When current bytes are checked against the preserved content evidence.
    run = download_manifest(manifest, tmp_path)
    # Then failure remains historical while the independently verified source is usable.
    assert run.receipts[0].status == "verified"


def test_missing_previously_published_file_is_not_reported_verified(tmp_path: Path) -> None:
    # Given a prior acquired source whose final file disappears.
    manifest, issues = inventory(tmp_path, ("first",))
    _ = prepared(tmp_path, manifest, issues[0])
    _ = download_manifest(manifest, tmp_path)
    (tmp_path / "data/raw/pdf/first.pdf").unlink()
    # A second independently prepared payload allows offline repair without fabricating bytes.
    _ = prepared(tmp_path, manifest, issues[0])
    # When the next run observes the missing file.
    repaired = download_manifest(manifest, tmp_path, limit=1)
    # Then repair is queued work, not a stale verified skip.
    assert (repaired.verified_existing, repaired.attempted) == (0, 1)
    assert (tmp_path / "data/raw/pdf/first.pdf").read_bytes() == PDF


def test_attempt_files_are_append_only(tmp_path: Path) -> None:
    # Given one immutable started/prepared attempt.
    manifest, issues = inventory(tmp_path, ("first",))
    _ = prepared(tmp_path, manifest, issues[0])
    directory = tmp_path / "output/data/acquisition-ledger"
    before = {path.name: path.read_bytes() for path in directory.glob("*.json")}
    # When another verification run completes that interrupted acquisition.
    _ = download_manifest(manifest, tmp_path)
    # Then earlier receipts are unchanged while new event identities are appended.
    assert all((directory / name).read_bytes() == payload for name, payload in before.items())
    assert len(tuple(directory.glob("*.json"))) > len(before)


def test_summary_reader_handles_extended_current_summary(tmp_path: Path) -> None:
    # Given a successful zero-work current run.
    manifest, _issues = inventory(tmp_path, ())
    expected = download_manifest(manifest, tmp_path)
    # When backward-compatible index/observer code reads its summary.
    observed = read_download_summary(tmp_path / "output/data/downloads.json")
    # Then the original DownloadSummary interface remains usable.
    assert observed.manifest_sha256 == expected.manifest_sha256


def test_held_os_lock_refuses_nested_writer_and_preserves_inode(tmp_path: Path) -> None:
    # Given a real held kernel lock, with no owner-metadata assumptions.
    with project_lock(tmp_path):
        path = tmp_path / "output/data/project-operation.lock"
        inode = path.stat().st_ino
        # When another independently opened writer attempts admission.
        with pytest.raises(AcquisitionError, match="busy"), project_lock(tmp_path):
            pytest.fail("busy lock admitted a second writer")
    # Then the held lock file was never removed/replaced and admission works after release.
    with project_lock(tmp_path):
        assert path.stat().st_ino == inode


def test_fifo_event_refuses_without_waiting(tmp_path: Path) -> None:
    # Given an event filename containing a FIFO rather than regular immutable JSON.
    directory = safe_directory(tmp_path, "output/data/acquisition-ledger")
    os.mkfifo(directory / ("a" * 32 + "-started.json"))
    # When the bounded event reader opens it without waiting for a producer.
    with pytest.raises(AcquisitionError, match="not a regular file"):
        read_events(tmp_path)
    # Then malformed history cannot block the finite observation.
