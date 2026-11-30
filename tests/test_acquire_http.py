"""Exercise the real HTTP adapter against a bounded native loopback server."""

from __future__ import annotations

import hashlib
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING
from uuid import uuid4

import httpx2
import pytest

from crosstalk.acquire import (
    MAX_PDF_BYTES,
    ArchiveReader,
    PendingIssue,
    RobotsPolicy,
    download_manifest,
    process_work,
)
from crosstalk.acquisition_ledger import AcquisitionLedger, read_events
from crosstalk.acquisition_lock import project_lock
from crosstalk.models import AcquisitionError, Issue, file_digest, safe_directory

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

PDF_URL = "https://calhoun.nps.edu/server/api/core/bitstreams/example/content"
PDF_BODY = b"%PDF-1.7\nreal loopback transfer fixture\n"


@dataclass(frozen=True, slots=True)
class Route:
    status: int = 200
    body: bytes = PDF_BODY
    headers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class LoopbackArchive:
    """Fixture route and request collections intentionally accumulate server state."""

    origin: str
    routes: dict[str, Route]
    paths: list[str]


@pytest.fixture
def archive() -> Iterator[LoopbackArchive]:
    routes: dict[str, Route] = {}
    paths: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            paths.append(self.path)
            route = routes.get(self.path, Route(status=404, body=b""))
            self.send_response(route.status)
            self.send_header("Connection", "close")
            for key, value in route.headers:
                self.send_header(key, value)
            if not any(key.lower() == "content-length" for key, _value in route.headers):
                self.send_header("Content-Length", str(len(route.body)))
            self.end_headers()
            self.wfile.write(route.body)

        def log_message(self, fmt: str, *args: str | int) -> None:
            """Keep fixture server request logs out of project output."""

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        thread.start()
        try:
            yield LoopbackArchive(f"http://127.0.0.1:{server.server_port}", routes, paths)
        finally:
            server.shutdown()
            thread.join(timeout=2)


@contextmanager
def reader_for(archive: LoopbackArchive) -> Iterator[ArchiveReader]:
    """Change only the test transport destination; use real sockets and HTTP parsing."""

    def route_to_loopback(request: httpx2.Request) -> None:
        request.url = httpx2.URL(archive.origin + request.url.raw_path.decode("ascii"))

    transport = httpx2.HTTPTransport(
        http2=True,
        retries=3,
        limits=httpx2.Limits(
            max_connections=200, max_keepalive_connections=40, keepalive_expiry=30.0
        ),
    )
    with httpx2.Client(
        transport=transport,
        timeout=httpx2.Timeout(connect=5.0, read=30.0, write=10.0, pool=10.0),
        follow_redirects=False,
        trust_env=False,
        event_hooks={"request": [route_to_loopback]},
    ) as client:
        yield ArchiveReader(client, delay=10.0)


def sample_issue() -> Issue:
    return Issue(
        issue_id="fixture",
        title="Local transfer fixture",
        landing_url="https://calhoun.nps.edu/entities/issue/fixture",
        pdf_url=PDF_URL,
    )


@pytest.mark.parametrize(
    ("status", "body"), [(200, b"User-agent: *\nDisallow: /blocked\nCrawl-delay: 12\n"), (404, b"")]
)
def test_policy_reads_real_response_once(
    archive: LoopbackArchive, status: int, body: bytes
) -> None:
    # Given an actual HTTP robots endpoint with a permitted or absent policy.
    archive.routes["/robots.txt"] = Route(status, body)
    with reader_for(archive) as reader:
        # When the same host policy is requested twice.
        first = reader.policy(PDF_URL)
        second = reader.policy(PDF_URL)
    # Then the parsed policy is cached without another HTTP request.
    assert first is second
    assert archive.paths == ["/robots.txt"]
    assert first.permits("https://calhoun.nps.edu/blocked") is (status == 404)


@pytest.mark.parametrize(
    "route",
    [
        Route(503, b"unavailable"),
        Route(302, b"", (("Location", "https://outside.invalid/policy"),)),
        Route(200, b"x" * 1_000_001),
        Route(200, b"\xff"),
    ],
)
def test_policy_refuses_unavailable_or_malformed_response(
    archive: LoopbackArchive, route: Route
) -> None:
    # Given an unavailable, redirected, oversized or malformed robots response.
    archive.routes["/robots.txt"] = route
    # When the actual HTTP adapter loads the policy.
    with (
        reader_for(archive) as reader,
        pytest.raises((AcquisitionError, httpx2.HTTPStatusError, UnicodeDecodeError)),
    ):
        reader.policy(PDF_URL)
    # Then no redirected or subsequent resource is requested.
    assert archive.paths == ["/robots.txt"]


def test_download_streams_real_pdf_and_publishes_digest(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    # Given a real HTTP PDF response and an already read host policy.
    archive.routes["/server/api/core/bitstreams/example/content"] = Route()
    target = tmp_path / "fixture.pdf"
    with reader_for(archive) as reader:
        reader.policies["calhoun.nps.edu"] = RobotsPolicy(())
        # When the adapter streams and publishes the PDF.
        receipt = reader.download(sample_issue(), target)
    # Then receipt integrity agrees with the actual published bytes.
    assert target.read_bytes() == PDF_BODY
    assert (receipt.status, receipt.sha256, receipt.byte_count) == (
        "downloaded",
        hashlib.sha256(PDF_BODY).hexdigest(),
        len(PDF_BODY),
    )
    assert tuple(tmp_path.glob("*.part")) == ()


def test_download_refuses_policy_denial_without_pdf_request(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    # Given an already obtained policy denying PDF access.
    with reader_for(archive) as reader:
        reader.policies["calhoun.nps.edu"] = RobotsPolicy(((False, "/"),))
        # When the adapter attempts acquisition.
        with pytest.raises(AcquisitionError, match="disallows"):
            reader.download(sample_issue(), tmp_path / "fixture.pdf")
    # Then the adapter sends no PDF request.
    assert archive.paths == []


@pytest.mark.parametrize(
    "route",
    [
        Route(503, b"unavailable"),
        Route(302, b"", (("Location", "https://outside.invalid/forbidden"),)),
        Route(200, b"", (("Content-Length", str(MAX_PDF_BYTES + 1)),)),
    ],
)
def test_download_refuses_status_redirect_and_advertised_oversize(
    archive: LoopbackArchive, tmp_path: Path, route: Route
) -> None:
    # Given a real endpoint whose response cannot be accepted.
    archive.routes["/server/api/core/bitstreams/example/content"] = route
    target = tmp_path / "fixture.pdf"
    with reader_for(archive) as reader:
        reader.policies["calhoun.nps.edu"] = RobotsPolicy(())
        # When the adapter receives the response.
        with pytest.raises((AcquisitionError, httpx2.HTTPStatusError)):
            reader.download(sample_issue(), target)
    # Then no final file appears and no redirect is followed.
    assert not target.exists()
    assert archive.paths == ["/server/api/core/bitstreams/example/content"]


@pytest.mark.parametrize(("body", "expected"), [(b"not a PDF", None), (PDF_BODY, "0" * 64)])
def test_download_retains_invalid_bytes_for_inspection(
    archive: LoopbackArchive, tmp_path: Path, body: bytes, expected: str | None
) -> None:
    # Given a malformed document or a mismatching independently recorded digest.
    archive.routes["/server/api/core/bitstreams/example/content"] = Route(200, body)
    target = tmp_path / "fixture.pdf"
    issue = sample_issue().model_copy(update={"sha256": expected})
    with reader_for(archive) as reader:
        reader.policies["calhoun.nps.edu"] = RobotsPolicy(())
        # When downloaded bytes fail integrity checks.
        with pytest.raises(AcquisitionError, match="invalid PDF or digest mismatch"):
            reader.download(issue, target)
    # Then no final PDF is published and the failed payload remains inspectable.
    assert not target.exists()
    partials = tuple(tmp_path.glob("*.part"))
    assert len(partials) == 1
    assert partials[0].read_bytes() == body


def test_download_never_replaces_existing_final_file(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    # Given a destination populated after inventory selection.
    archive.routes["/server/api/core/bitstreams/example/content"] = Route()
    target = tmp_path / "fixture.pdf"
    target.write_bytes(b"original")
    with reader_for(archive) as reader:
        reader.policies["calhoun.nps.edu"] = RobotsPolicy(())
        # When final publication encounters the occupied slot.
        with pytest.raises(FileExistsError):
            reader.download(sample_issue(), target)
    # Then existing bytes survive and newly transferred bytes remain a partial.
    assert target.read_bytes() == b"original"
    assert next(iter(tmp_path.glob("*.part"))).read_bytes() == PDF_BODY


def test_real_http_attempt_persists_prepared_evidence_before_publication(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    # Given a real loopback PDF transfer and an explicit source-bound attempt.
    issue = sample_issue()
    manifest = safe_directory(tmp_path, "data/manifest") / "issues.jsonl"
    _ = manifest.write_text(issue.model_dump_json() + "\n")
    archive.routes["/server/api/core/bitstreams/example/content"] = Route()
    with project_lock(tmp_path), reader_for(archive) as reader:
        reader.policies["calhoun.nps.edu"] = RobotsPolicy(())
        ledger = AcquisitionLedger(tmp_path, file_digest(manifest), uuid4().hex, ())
        _ = process_work((PendingIssue(issue, None),), reader, ledger)
    target = tmp_path / "data/raw/pdf/fixture.pdf"
    before = target.stat().st_mtime_ns
    # When the full entry point resumes without a batch summary.
    result = download_manifest(manifest, tmp_path, limit=1)
    # Then every immutable stage exists and validated bytes need no second request or write.
    assert tuple(event.stage for event in read_events(tmp_path)) == (
        "started",
        "prepared",
        "finished",
    )
    assert (result.verified_existing, result.attempted, target.stat().st_mtime_ns) == (1, 0, before)
    assert archive.paths == ["/server/api/core/bitstreams/example/content"]
