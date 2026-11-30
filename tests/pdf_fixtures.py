"""Small actual PDF fixtures with controlled native vector paint and optional transparency."""

from typing import ClassVar, Final

import pymupdf
from pydantic import BaseModel, ConfigDict, TypeAdapter

BYTES: Final = TypeAdapter(bytes)
NONE: Final = TypeAdapter(type(None))


class NativePoint(BaseModel):
    """Parse the actual last point returned by the native vector fixture writer."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        frozen=True, from_attributes=True, allow_inf_nan=False
    )
    x: float
    y: float


def vector_pdf(*, translucent: bool = False, cropped_rotated: bool = False) -> bytes:
    """A black or translucent red half-page has no embedded raster asset requirement."""
    with pymupdf.open() as document:
        page = document.new_page(width=100, height=80)
        _ = NativePoint.model_validate(
            getattr(page, "draw_rect")(  # noqa: B009 -- Parsed native fixture return.
                pymupdf.Rect(0, 0, 50, 80),
                color=None,
                fill=(1, 0, 0) if translucent else (0, 0, 0),
                fill_opacity=0.5 if translucent else 1,
                width=0,
            )
        )
        if cropped_rotated:
            _ = NONE.validate_python(
                getattr(page, "set_cropbox")(pymupdf.Rect(10, 10, 90, 70))  # noqa: B009
            )
            _ = NONE.validate_python(getattr(page, "set_rotation")(90))  # noqa: B009
        return BYTES.validate_python(getattr(document, "tobytes")())  # noqa: B009


def empty_pdf(width: int, height: int) -> bytes:
    """A real blank page exercises geometry and allocation without a source-content fiction."""
    with pymupdf.open() as document:
        _ = document.new_page(width=width, height=height)
        return BYTES.validate_python(getattr(document, "tobytes")())  # noqa: B009
