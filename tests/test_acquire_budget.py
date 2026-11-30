"""Finite acquisition defers untouched records without manufacturing failed attempts."""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx2
import pytest

from crosstalk.acquire import download_manifest
from crosstalk.acquisition_http import ArchiveReader
from crosstalk.acquisition_ledger import read_events
from crosstalk.models import AcquisitionError
from tests.test_acquire_recovery import inventory

if TYPE_CHECKING:
    from pathlib import Path


def test_short_budget_defers_without_network_or_failed_event(tmp_path: Path) -> None:
    # Given missing sources and a budget too short to reserve another request.
    manifest, _ = inventory(tmp_path, ("first", "second"))
    # When a finite public acquisition batch runs.
    run = download_manifest(manifest, tmp_path, limit=2, max_seconds=0.001)
    # Then nothing was attempted or mislabeled as a transport failure.
    assert run.attempted == 0
    assert run.deferred == 2
    assert run.time_budget_exhausted
    assert read_events(tmp_path) == ()


def test_expired_deadline_refuses_wait_before_http() -> None:
    # Given an explicitly expired monotonic network deadline.
    with httpx2.Client() as client:
        reader = ArchiveReader(client, delay=10.0, deadline=-1.0)
        # When a request asks for host pacing admission.
        with pytest.raises(AcquisitionError, match="budget"):
            reader.wait("calhoun.nps.edu")
        # Then response streaming is also marked expired without contacting the host.
        assert reader.response_expired(-1.0)


@pytest.mark.parametrize("seconds", [0.0, -1.0, float("nan"), float("inf"), 241.0])
def test_invalid_budget_refuses_before_inventory_read(tmp_path: Path, seconds: float) -> None:
    # Given invalid finite-work bounds and no manifest file.
    # When validating the public acquisition boundary.
    with pytest.raises(AcquisitionError, match="budget"):
        download_manifest(tmp_path / "missing.jsonl", tmp_path, max_seconds=seconds)
    # Then invalid bounds cannot initiate source observation or network work.
