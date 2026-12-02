"""Generated publisher captures and a real loopback transport for the AFSC host."""

from __future__ import annotations

import json
from contextlib import contextmanager
from typing import TYPE_CHECKING, Final

import httpx2
import pymupdf

from crosstalk.publisher_catalog import import_publisher_catalog
from crosstalk.publisher_inventory import PublisherInventory, prepare_publisher_inventory
from crosstalk.publisher_records import PUBLISHER_PAGE

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from tests.test_acquire_http import LoopbackArchive

PDF_ONE: Final = "https://afscsoftware.dso.mil/crossTalkIssues/issue-one.pdf"
PDF_TWO: Final = "https://afscsoftware.dso.mil/crossTalkIssues/issue-two.pdf"
ROBOTS: Final = "https://afscsoftware.dso.mil/robots.txt"


def text_pdf(text: str = "Generated publisher fixture text.") -> bytes:
    """A real one-page text PDF produced at test time."""
    with pymupdf.open() as document:
        page = document.new_page(width=200, height=200)
        _ = getattr(page, "insert_text")((20, 40), text)  # noqa: B009
        return bytes(getattr(document, "tobytes")())  # noqa: B009


def snapshot_json(*, extra: list[dict[str, object]] | None = None) -> str:
    """One public card with date claims, one contact-only card and optional extras."""
    records: list[dict[str, object]] = [
        {
            "card_key": "issue-one",
            "title": "Issue One",
            "access": "public-pdf",
            "pdf_url": PDF_ONE,
            "date_claims": [
                {"origin": "card-label", "value": "Jan 2020", "evidence_url": PUBLISHER_PAGE},
                {"origin": "filename-label", "value": "issue-one", "evidence_url": PDF_ONE},
            ],
        },
        {"card_key": "contact-card", "title": "Contact Only", "access": "contact-only"},
    ]
    records.extend(extra or [])
    return json.dumps(
        {
            "source": PUBLISHER_PAGE,
            "observed_at": "2026-01-02T03:04:05+00:00",
            "method": "public-rendered-page-metadata",
            "records": records,
        }
    )


def prepared(project: Path, *, extra: list[dict[str, object]] | None = None) -> PublisherInventory:
    """Import a generated capture and prepare its isolated publisher dataset."""
    snapshot = project / "snapshot.json"
    _ = snapshot.write_text(snapshot_json(extra=extra), encoding="utf-8")
    _ = import_publisher_catalog(snapshot, project)
    return prepare_publisher_inventory(project)


@contextmanager
def publisher_client(archive: LoopbackArchive) -> Iterator[httpx2.Client]:
    """Rewrite only the transport destination; sockets and HTTP parsing are real."""

    def loopback(request: httpx2.Request) -> None:
        request.url = httpx2.URL(archive.origin + request.url.raw_path.decode("ascii"))

    with httpx2.Client(
        transport=httpx2.HTTPTransport(http2=False),
        timeout=httpx2.Timeout(connect=5.0, read=30.0, write=10.0, pool=10.0),
        follow_redirects=False,
        trust_env=False,
        event_hooks={"request": [loopback]},
    ) as client:
        yield client
