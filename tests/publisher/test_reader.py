"""The publisher reader against a native loopback server standing in for the AFSC host."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, override
from uuid import uuid4

import httpx2
import pytest

from crosstalk.acquire import PendingIssue, process_work
from crosstalk.acquisition_ledger import AcquisitionLedger
from crosstalk.models import AcquisitionError, Issue
from crosstalk.publisher_http import PublisherArchiveReader
from tests.publisher.fixtures import prepared, publisher_client, text_pdf
from tests.test_acquire_http import Route

if TYPE_CHECKING:
    from pathlib import Path

    from crosstalk.publisher_inventory import PublisherInventory
    from tests.test_acquire_http import LoopbackArchive

pytest_plugins = ("tests.test_acquire_http",)
PDF_PATH = "/crossTalkIssues/issue-one.pdf"
FAST = Route(200, b"User-agent: *\nCrawl-delay: 0\n")


class UnpacedReader(PublisherArchiveReader):
    """Records request times like the production reader but never sleeps between requests."""

    @override
    def wait(self, host: str) -> None:
        self.last_request[host] = time.monotonic()


def run_once(
    inventory: PublisherInventory, client: httpx2.Client
) -> tuple[PublisherArchiveReader, str]:
    reader = UnpacedReader(client, 10.0, time.monotonic() + 200.0, inventory, uuid4().hex)
    ledger = AcquisitionLedger(inventory.root, inventory.proof.sources_sha256, reader.run_id, ())
    receipt = process_work((PendingIssue(inventory.sources[0], None),), reader, ledger)[0]
    return reader, f"{receipt.status}:{receipt.error}"


def test_download_publishes_pdf_and_policy_evidence(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    inventory = prepared(tmp_path)
    archive.routes["/robots.txt"] = Route(
        200, b"User-agent: *\nDisallow: /nothing\nCrawl-delay: 0\n"
    )
    archive.routes[PDF_PATH] = Route(200, text_pdf())
    with publisher_client(archive) as client:
        reader, outcome = run_once(inventory, client)
    assert outcome == "downloaded:None"
    assert reader.last_failure == "none"
    observation = next(iter(reader.observations.values()))[0]
    assert observation.state == "parsed"
    assert (inventory.root / "data/raw/pdf/ct-afsc-issue-one.pdf").read_bytes()[:5] == b"%PDF-"
    assert archive.paths == ["/robots.txt", PDF_PATH]


def test_absent_robots_permits_download(archive: LoopbackArchive, tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    run_id = uuid4().hex
    with publisher_client(archive) as client:
        reader = PublisherArchiveReader(client, 10.0, time.monotonic() + 100.0, inventory, run_id)
        ledger = AcquisitionLedger(inventory.root, inventory.proof.sources_sha256, run_id, ())
        reader.attempt = ledger.begin(inventory.sources[0])
        policy = reader.policy(inventory.sources[0].pdf_url)
    assert policy.permits(inventory.sources[0].pdf_url)
    assert next(iter(reader.observations.values()))[0].state == "missing"


@pytest.mark.parametrize(
    ("route", "state"),
    [
        (Route(503, b"down"), "http-error"),
        (Route(302, b"", (("Location", "https://elsewhere.invalid/"),)), "redirected"),
        (Route(200, b"x" * 1_000_001), "oversized"),
        (Route(200, b"\xff\xfe"), "malformed"),
        (Route(200, b"<html>sign in</html>", (("Content-Type", "text/html"),)), "malformed"),
    ],
)
def test_unavailable_policy_blocks_the_pdf_request(
    archive: LoopbackArchive, tmp_path: Path, route: Route, state: str
) -> None:
    inventory = prepared(tmp_path)
    archive.routes["/robots.txt"] = route
    with publisher_client(archive) as client:
        reader, outcome = run_once(inventory, client)
    assert outcome.startswith("failed:")
    assert reader.last_failure == "policy-unavailable"
    assert next(iter(reader.observations.values()))[0].state == state
    assert archive.paths == ["/robots.txt"]


def test_robots_disallow_is_a_source_failure(archive: LoopbackArchive, tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    archive.routes["/robots.txt"] = Route(200, b"User-agent: *\nDisallow: /crossTalkIssues\n")
    with publisher_client(archive) as client:
        reader, outcome = run_once(inventory, client)
    assert outcome.startswith("failed:robots policy disallows")
    assert reader.last_failure == "source-failed"
    assert archive.paths == ["/robots.txt"]


@pytest.mark.parametrize(
    ("status", "kind"),
    [(404, "source-failed"), (429, "network-unavailable"), (503, "network-unavailable")],
)
def test_pdf_status_classification(
    archive: LoopbackArchive, tmp_path: Path, status: int, kind: str
) -> None:
    inventory = prepared(tmp_path)
    archive.routes["/robots.txt"] = FAST
    archive.routes[PDF_PATH] = Route(status, b"")
    with publisher_client(archive) as client:
        reader, outcome = run_once(inventory, client)
    assert outcome == f"failed:HTTP response {status}"
    assert reader.last_failure == kind


def test_pdf_redirect_is_refused(archive: LoopbackArchive, tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    archive.routes["/robots.txt"] = FAST
    archive.routes[PDF_PATH] = Route(302, b"", (("Location", "https://elsewhere.invalid/x"),))
    with publisher_client(archive) as client:
        reader, outcome = run_once(inventory, client)
    assert "redirect" in outcome
    assert reader.last_failure == "source-failed"


def test_reader_construction_bounds(archive: LoopbackArchive, tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    with publisher_client(archive) as client:
        for delay, deadline in ((9.0, 100.0), (float("nan"), 100.0), (10.0, 1000.0)):
            with pytest.raises(AcquisitionError, match="finite pacing"):
                _ = PublisherArchiveReader(
                    client, delay, time.monotonic() + deadline, inventory, "r"
                )
    with (
        httpx2.Client(follow_redirects=True) as following,
        pytest.raises(AcquisitionError, match="refuse redirects"),
    ):
        _ = PublisherArchiveReader(following, 10.0, time.monotonic() + 100, inventory, "r")


def test_reader_refuses_foreign_sources_and_unbound_policy(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    inventory = prepared(tmp_path)
    with publisher_client(archive) as client:
        reader = PublisherArchiveReader(client, 10.0, time.monotonic() + 100, inventory, "r")
        nps = Issue(
            issue_id="x",
            title="t",
            landing_url="https://calhoun.nps.edu/entities/issue/x",
            pdf_url="https://calhoun.nps.edu/server/api/core/bitstreams/x/content",
        )
        with pytest.raises(AcquisitionError, match="NPS"):
            _ = reader.download(nps, tmp_path / "x.pdf")
        with pytest.raises(AcquisitionError, match="source-bound"):
            _ = reader.policy(inventory.sources[0].pdf_url)


def test_budget_refusal_is_environmental(archive: LoopbackArchive, tmp_path: Path) -> None:
    inventory = prepared(tmp_path)
    run_id = uuid4().hex
    with publisher_client(archive) as client:
        reader = PublisherArchiveReader(client, 10.0, time.monotonic() + 65.0, inventory, run_id)
        reader.delay = 500.0
        ledger = AcquisitionLedger(inventory.root, inventory.proof.sources_sha256, run_id, ())
        receipts = process_work((PendingIssue(inventory.sources[0], None),), reader, ledger)
    assert receipts[0].status == "failed"
    assert reader.last_failure == "budget-exhausted"
    assert archive.paths == ["/robots.txt"]
