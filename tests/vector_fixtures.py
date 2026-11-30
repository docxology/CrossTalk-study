"""Real native SVG conversion for synthetic vector software controls."""

from __future__ import annotations

import pymupdf
from pydantic import ConfigDict, TypeAdapter

from crosstalk.pdf_adapter import document_info

BYTES = TypeAdapter(bytes)
IMAGES = TypeAdapter(tuple[tuple[int | float | str, ...], ...])


class VectorFixtureError(ValueError):
    """A generated vector conversion violates its declared software fixture contract."""


def vector_pdf(raw: bytes) -> bytes:
    """Require an accessible one-page native PDF without raster image resources."""
    if b"<svg" not in raw or b"<image" in raw:
        raise VectorFixtureError("only bounded vector SVG figures are admitted by this conversion")
    with pymupdf.open(stream=raw, filetype="svg") as source:
        converted = BYTES.validate_python(getattr(source, "convert_to_pdf")())  # noqa: B009 -- Parse native conversion bytes.
    with pymupdf.open(stream=converted, filetype="pdf") as document:
        info = document_info(document)
        if info.page_count != 1 or not info.is_pdf or info.needs_pass:
            raise VectorFixtureError("converted figure is not an accessible one-page PDF")
        page = TypeAdapter(
            pymupdf.Page, config=ConfigDict(arbitrary_types_allowed=True)
        ).validate_python(
            getattr(document, "load_page")(0)  # noqa: B009 -- Parse the partial native page boundary.
        )
        if IMAGES.validate_python(getattr(page, "get_images")()):  # noqa: B009 -- Parse native resource tuples.
            raise VectorFixtureError("converted SVG unexpectedly contains raster image resources")
        return BYTES.validate_python(
            getattr(document, "tobytes")(garbage=4, deflate=True, no_new_id=True)  # noqa: B009 -- Parse native PDF bytes.
        )
