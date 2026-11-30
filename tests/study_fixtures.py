"""Small real source-text/PDF fixtures; no journal text or mocked decoding."""

import hashlib
from pathlib import Path

import pymupdf
from pydantic import TypeAdapter

from crosstalk.study_language_records import Layer, SourceTextUnit


def source(issue: str, text: str, layer: Layer = "native") -> SourceTextUnit:
    """Give each synthetic issue its own physical source and explicit derivative binding."""
    return SourceTextUnit(
        unit_id=issue + "-0",
        issue_id=issue,
        pdf_sha256=hashlib.sha256(issue.encode()).hexdigest(),
        page_index=0,
        text=text,
        layer=layer,
        layer_artifact_sha256="1" * 64,
    )


def generated_pdf(path: Path, *, rotated: bool = False, blank: bool = False) -> str:
    """Generate an ordinary independently hashed PDF with observable text geometry."""
    with pymupdf.open() as document:
        page = document.new_page(width=400, height=500)
        if not blank:
            _ = TypeAdapter(float).validate_python(
                getattr(page, "insert_text")(  # noqa: B009 -- Parse native fixture return.
                    (50, 80), "Alpha beta", fontsize=12
                )
            )
            _ = TypeAdapter(float).validate_python(
                getattr(page, "insert_text")(  # noqa: B009 -- Parse native fixture return.
                    (50, 110), "Gamma delta", fontsize=12
                )
            )
            _ = TypeAdapter(float).validate_python(
                getattr(page, "insert_text")(  # noqa: B009 -- Parse native fixture return.
                    (230, 80), "Other column", fontsize=10
                )
            )
        if rotated:
            _ = TypeAdapter(type(None)).validate_python(
                getattr(page, "set_cropbox")(  # noqa: B009 -- Native fixture boundary.
                    pymupdf.Rect(20, 30, 380, 470)
                )
            )
            _ = TypeAdapter(type(None)).validate_python(
                getattr(page, "set_rotation")(90)  # noqa: B009 -- Native fixture boundary.
            )
        raw = TypeAdapter(bytes).validate_python(
            getattr(document, "tobytes")()  # noqa: B009 -- Parse native serialized bytes.
        )
    _ = path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()
