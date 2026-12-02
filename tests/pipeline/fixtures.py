"""A generated multi-issue corpus whose PDFs, manifest and images are produced at test time."""

from __future__ import annotations

import hashlib
import io
from typing import TYPE_CHECKING, Final
from uuid import UUID

import pymupdf
from PIL import Image

from crosstalk.catalog import CatalogLink, CatalogSnapshot, import_catalog
from crosstalk.models import SERIES_ID, Issue
from crosstalk.records import write_records

if TYPE_CHECKING:
    from pathlib import Path

BODY: Final = (
    "Software security testing may improve quality. Teams should verify systems and data. "
    "Developers could possibly measure risk, and managers might review the process. "
    "Reliable software requires careful engineering, testing and measurement of change."
)
ISSUES: Final = (
    ("alpha", "1996-05"),
    ("bravo", "1999-10"),
    ("charlie", "2003-03"),
    ("delta", "2008"),
    ("echo", None),
)


def png(size: tuple[int, int], color: tuple[int, int, int]) -> bytes:
    with Image.new("RGB", size, color) as image:
        stream = io.BytesIO()
        image.save(stream, format="PNG")
        return stream.getvalue()


def make_pdf(path: Path, seed: int, pages: int = 3) -> None:
    """Pages carry shared running heads, varied body text and one or two saved images."""
    path.parent.mkdir(parents=True, exist_ok=True)
    shared = png((64, 40), (180, 40, 20))
    own = png((50 + seed * 7, 30 + seed * 3), (20 * seed % 255, 90, 200))
    with pymupdf.open() as document:
        for number in range(pages):
            page = document.new_page(width=300, height=420)
            page.insert_text((20, 14), "CrossTalk generated running head", fontsize=7)
            text = f"{BODY} Section {number} of issue {seed}. " + "Word " * (seed * 5 + number)
            page.insert_textbox(pymupdf.Rect(20, 20, 280, 200), text, fontsize=9)
            page.insert_image(pymupdf.Rect(20, 220, 148, 300), stream=shared)
            if number % 2 == 0:
                page.insert_image(pymupdf.Rect(150, 220, 250, 300), stream=own)
        document.save(path)


def build_corpus(root: Path) -> Path:
    """Write generated PDFs, a catalog and a software-fixture manifest; no historical claims."""
    links: list[CatalogLink] = []
    issues: list[Issue] = []
    for seed, (name, issued) in enumerate(ISSUES, start=1):
        item = str(UUID(int=seed))
        issue_id = f"ct-{item}"
        make_pdf(root / f"data/raw/pdf/{issue_id}.pdf", seed)
        digest = hashlib.sha256((root / f"data/raw/pdf/{issue_id}.pdf").read_bytes()).hexdigest()
        landing = f"https://calhoun.nps.edu/entities/publication/{item}"
        links.append(
            CatalogLink(
                title=f"CrossTalk Fixture {name}",
                url=landing,
                context=f"CrossTalk ({issued or 'Publisher'}, {issued}) Show more"
                if issued
                else "CrossTalk (Publisher)",
            )
        )
        issues.append(
            Issue(
                issue_id=issue_id,
                item_id=item,
                title=f"Generated software fixture {name}",
                issued=issued,
                landing_url=landing,
                pdf_url="https://calhoun.nps.edu/server/api/core/bitstreams/1/content",
                sha256=digest,
            )
        )
    snapshot = CatalogSnapshot(
        observed_at="2026-11-05T00:00:00+00:00",
        source=f"https://calhoun.nps.edu/entities/series/{SERIES_ID}",
        reported_total=len(links),
        method="generated real-format test export",
        records=tuple(links),
    )
    _ = (root / "snapshot.json").write_text(snapshot.model_dump_json(), encoding="utf-8")
    _ = import_catalog(root / "snapshot.json", root)
    write_records(root / "data/manifest/issues.jsonl", tuple(issues))
    return root
