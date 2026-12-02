"""Historical acquisition views and the archival host window, over real files and locks."""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from crosstalk.acquisition_ledger import AcquisitionLedger, read_events
from crosstalk.archival_cooldown import (
    HostCooldown,
    HostObservation,
    _host_lock,
    read_host_observations,
    require_host_lock,
)
from crosstalk.archival_records import ArchivalError
from crosstalk.index_history import issue_history, read_history
from crosstalk.index_observe import IndexReader
from crosstalk.models import DownloadReceipt, Issue

if TYPE_CHECKING:
    from pathlib import Path

PDF_URL = "https://calhoun.nps.edu/server/api/core/bitstreams/example/content"


def issue(sha: str | None = None) -> Issue:
    return Issue(
        issue_id="fixture",
        title="History fixture",
        landing_url="https://calhoun.nps.edu/entities/issue/fixture",
        pdf_url=PDF_URL,
        sha256=sha,
    )


def receipt(status: str, sha: str | None = None, error: str | None = None) -> DownloadReceipt:
    return DownloadReceipt(
        issue_id="fixture",
        pdf_url=PDF_URL,
        status=status,  # pyright: ignore[reportArgumentType]
        path="data/raw/pdf/fixture.pdf",
        sha256=sha,
        byte_count=5 if sha else 0,
        error=error,
    )


def ledger(root: Path) -> AcquisitionLedger:
    return AcquisitionLedger(
        root,
        "a" * 64,
        uuid4().hex,
        read_events(root) if (root / "output/data/acquisition-ledger").exists() else (),
    )


def test_unfinished_and_finished_attempts_are_distinct_history(tmp_path: Path) -> None:
    source = issue()
    attempt = ledger(tmp_path).begin(source)
    history = read_history(IndexReader(tmp_path))
    assert history.ledger_available
    interrupted = issue_history(history, source).last
    assert interrupted is not None
    assert (interrupted.status, interrupted.stage) == ("interrupted", "started")
    attempt.finish(receipt("failed", error="HTTP response 503"))
    failed = issue_history(read_history(IndexReader(tmp_path)), source)
    assert failed.last is not None
    assert (failed.last.status, failed.last.error) == ("failed", "HTTP response 503")
    assert failed.expected_sha256 is None
    again = ledger(tmp_path).begin(source)
    again.finish(receipt("downloaded", "b" * 64))
    final = issue_history(read_history(IndexReader(tmp_path)), source)
    assert final.last is not None
    assert (final.last.status, final.expected_sha256) == ("downloaded", "b" * 64)
    pinned = issue_history(read_history(IndexReader(tmp_path)), issue("c" * 64))
    assert pinned.last is None
    assert pinned.expected_sha256 == "c" * 64


def test_finished_event_for_another_issue_is_not_a_match(tmp_path: Path) -> None:
    source = issue()
    attempt = ledger(tmp_path).begin(source)
    other = receipt("downloaded", "d" * 64).model_copy(update={"issue_id": "other"})
    attempt.finish(other)
    result = issue_history(read_history(IndexReader(tmp_path)), source)
    assert result.last is not None
    assert result.last.status == "failed"
    assert "no matching issue receipt" in (result.last.error or "")


def test_missing_issue_and_unavailable_ledger_stay_explicit(tmp_path: Path) -> None:
    history = read_history(IndexReader(tmp_path))
    assert issue_history(history, None).last is None
    root = tmp_path / "project"
    directory = root / "output/data/acquisition-ledger"
    directory.mkdir(parents=True)
    _ = (directory / "broken.json").write_text("{}", encoding="utf-8")
    broken = read_history(IndexReader(root))
    assert not broken.ledger_available
    assert broken.failures
    unavailable = issue_history(broken, issue("e" * 64))
    assert unavailable.last is None
    assert unavailable.expected_sha256 == "e" * 64


def test_legacy_download_summary_is_a_fallback(tmp_path: Path) -> None:
    summary = {
        "manifest_sha256": "a" * 64,
        "observed_at": datetime.now(UTC).isoformat(),
        "selected": 1,
        "inventory_count": 1,
        "receipts": [receipt("downloaded", "f" * 64).model_dump(mode="json")],
    }
    target = tmp_path / "output/data/downloads.json"
    target.parent.mkdir(parents=True)
    _ = target.write_text(json.dumps(summary), encoding="utf-8")
    history = read_history(IndexReader(tmp_path))
    assert history.legacy is not None
    result = issue_history(history, issue())
    assert result.last is not None
    assert (result.last.status, result.expected_sha256) == ("downloaded", "f" * 64)
    _ = target.write_text("not json", encoding="utf-8")
    assert read_history(IndexReader(tmp_path)).failures


def observation(stage: str, when: datetime, delay: float = 10.0) -> HostObservation:
    return HostObservation(
        request_id=uuid4().hex,
        stage=stage,  # pyright: ignore[reportArgumentType]
        observed_at=when,
        request_url_sha256="a" * 64,
        delay_seconds=delay,
    )


def test_host_window_is_exclusive_and_records_start_and_finish(tmp_path: Path) -> None:
    with _host_lock(tmp_path) as directory:
        assert read_host_observations(directory) == ()
        with pytest.raises(ArchivalError, match="busy"), _host_lock(tmp_path):
            pass
    with _host_lock(tmp_path) as directory:
        lock = directory / "host.lock"
        descriptor = os.open(lock, os.O_RDONLY)
        try:
            require_host_lock(lock, descriptor)
            twin = directory / "twin.lock"
            twin.hardlink_to(lock)
            with pytest.raises(ArchivalError, match="disagree"):
                require_host_lock(lock, descriptor)
            twin.unlink()
        finally:
            os.close(descriptor)


def test_observation_scan_refuses_unknown_or_renamed_records(tmp_path: Path) -> None:
    with _host_lock(tmp_path) as directory:
        row = observation("started", datetime.now(UTC) - timedelta(minutes=5))
        good = directory / f"{row.request_id}-{row.stage}.json"
        _ = good.write_text(row.model_dump_json(), encoding="utf-8")
        assert read_host_observations(directory) == (row,)
        renamed = directory / f"{uuid4().hex}-started.json"
        _ = renamed.write_text(row.model_dump_json(), encoding="utf-8")
        with pytest.raises(ArchivalError, match="filename disagrees"):
            _ = read_host_observations(directory)
        renamed.unlink()
        stray = directory / "notes.txt"
        _ = stray.write_text("x", encoding="utf-8")
        with pytest.raises(ArchivalError, match="unknown archival host observation"):
            _ = read_host_observations(directory)


def test_future_observation_and_exhausted_budget_make_pacing_unavailable(tmp_path: Path) -> None:
    cooldown = HostCooldown(tmp_path)
    url = "https://web.archive.org/robots.txt"
    with _host_lock(tmp_path) as directory:
        future = observation("finished", datetime.now(UTC) + timedelta(minutes=30))
        _ = (directory / f"{future.request_id}-finished.json").write_text(
            future.model_dump_json(), encoding="utf-8"
        )
    with (
        pytest.raises(ArchivalError, match="future archival host observation"),
        cooldown.request_window(url, 10.0, time.monotonic() + 300),
    ):
        pass
    (
        tmp_path / "output/data/archival/http-requests" / f"{future.request_id}-finished.json"
    ).unlink()
    recent = observation("finished", datetime.now(UTC), delay=60.0)
    path = tmp_path / "output/data/archival/http-requests" / f"{recent.request_id}-finished.json"
    _ = path.write_text(recent.model_dump_json(), encoding="utf-8")
    with (
        pytest.raises(ArchivalError, match="exceeds remaining request budget"),
        cooldown.request_window(url, 10.0, time.monotonic() + 20),
    ):
        pass
