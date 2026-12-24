"""Actual HTTP sockets and generated PDF/source captures, without mocked clients."""

from __future__ import annotations

import hashlib
import socket
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Final

import httpx2
import pymupdf
from pydantic import TypeAdapter

from crosstalk.archival_http import ArchivalBody, ArchivalHttp
from crosstalk.archival_links import observed_candidates
from crosstalk.archival_records import ArchivalCandidate, ArchivalResponse
from crosstalk.archival_store import save_response
from crosstalk.holdings_records import IssueAssertion, IssuePeriod

if TYPE_CHECKING:
    from collections.abc import Generator

    from tests.test_acquire_http import LoopbackArchive

HTML_URL: Final = (
    "https://web.archive.org/web/20171218072610/http://www.crosstalkonline.org/back-issues/"
)
PDF_PATH: Final = "/web/20171218072610/http://www.crosstalkonline.org/storage/issue-archives/2001/200101/200101-0-Issue.pdf"
PDF_URL: Final = "https://web.archive.org" + PDF_PATH


@contextmanager
def reader_for(
    archive: LoopbackArchive, *, state_root: Path | None = None, max_seconds: float = 120.0
) -> Generator[ArchivalHttp]:
    """Rewrite only the actual transport destination for the native loopback server."""

    def loopback(request: httpx2.Request) -> None:
        request.url = httpx2.URL(archive.origin + request.url.raw_path.decode("ascii"))

    transport = httpx2.HTTPTransport(
        http2=True,
        retries=3,
        limits=httpx2.Limits(
            max_connections=200, max_keepalive_connections=40, keepalive_expiry=30.0
        ),
        socket_options=[(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)],
    )
    observed: list[ArchivalBody] = []
    with (
        TemporaryDirectory(prefix="archival-control-") as temporary,
        httpx2.Client(
            transport=transport,
            timeout=httpx2.Timeout(connect=5.0, read=30.0, write=10.0, pool=10.0),
            follow_redirects=False,
            trust_env=False,
            event_hooks={"request": [loopback]},
        ) as client,
    ):
        yield ArchivalHttp(
            client,
            observed.append,
            state_root=state_root or Path(temporary).resolve(),
            max_seconds=max_seconds,
        )


def expected_issue() -> IssueAssertion:
    """One explicit fixture assertion; its date never generates the target filename."""
    return IssueAssertion(
        assertion_id="fixture-january2001",
        source_id="fixture",
        source_lines=(1,),
        raw_label="January 2001",
        period=IssuePeriod(year=2001, months=(1,)),
        evidence_kind="issue-listing",
    )


def source_body(raw: bytes | None = None) -> ArchivalBody:
    """A retained HTML body with its independently measured response record."""
    raw = raw if raw is not None else f'<html><a href="{PDF_PATH}">January 2001</a></html>'.encode()
    return ArchivalBody(
        ArchivalResponse(
            request_url=HTML_URL,
            observed_at=datetime.now(UTC),
            status_code=200,
            body_sha256=hashlib.sha256(raw).hexdigest(),
            byte_count=len(raw),
            complete=True,
        ),
        raw,
    )


def candidate_at(root: Path) -> ArchivalCandidate:
    """Publish actual fixture source bytes before deriving a candidate from the anchor."""
    body = source_body()
    _ = save_response(root, body)
    return observed_candidates(body, (expected_issue(),))[0]


def native_pdf(text: str = "CrossTalk January 2001\nOriginal generated control") -> bytes:
    """Generate a genuine parseable PDF whose native date can be observed independently."""
    with pymupdf.open() as document:
        page = document.new_page(width=612, height=792)
        _ = TypeAdapter(float).validate_python(
            getattr(page, "insert_textbox")(  # noqa: B009 - parsed dependency boundary.
                pymupdf.Rect(30, 30, 580, 700), text, fontsize=12
            )
        )
        return TypeAdapter(bytes).validate_python(getattr(document, "tobytes")())  # noqa: B009 - parsed dependency boundary.
