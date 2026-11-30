"""Generate distinct named PDF image resources without encoder or insertion deduplication."""

from dataclasses import dataclass
from typing import Final

import pymupdf
from pydantic import TypeAdapter

INT: Final = TypeAdapter(int)
NONE: Final = TypeAdapter(type(None))
BYTES: Final = TypeAdapter(bytes)


@dataclass(frozen=True, slots=True)
class PairPdf:
    """Known resource identities in a generated PDF, never a journal extraction claim."""

    raw: bytes
    xrefs: tuple[int, int]
    masks: tuple[int, int]


def _image(document: pymupdf.Document, width: int, height: int, mask: int = 0) -> int:
    """Create a real base-image stream with known black samples and a separate optional mask."""
    xref = INT.validate_python(getattr(document, "get_new_xref")())  # noqa: B009
    masking = f" /SMask {mask} 0 R" if mask else ""
    _ = NONE.validate_python(
        getattr(document, "update_object")(  # noqa: B009
            xref,
            f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} "
            + f"/ColorSpace /DeviceRGB /BitsPerComponent 8{masking} >>",
        )
    )
    _ = NONE.validate_python(
        getattr(document, "update_stream")(  # noqa: B009
            xref,
            b"\x00" * (width * height * 3),
        )
    )
    return xref


def _mask(document: pymupdf.Document, width: int, height: int, sample: int) -> int:
    """Keep mask streams distinct from the identical base-image sample streams."""
    xref = INT.validate_python(getattr(document, "get_new_xref")())  # noqa: B009
    _ = NONE.validate_python(
        getattr(document, "update_object")(  # noqa: B009
            xref,
            f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} "
            + "/ColorSpace /DeviceGray /BitsPerComponent 8 >>",
        )
    )
    _ = NONE.validate_python(
        getattr(document, "update_stream")(  # noqa: B009
            xref,
            bytes([sample]) * (width * height),
        )
    )
    return xref


def black_pair(
    *,
    same_shape: bool = False,
    overlap: bool = False,
    masked: bool = False,
    inline_overlay: bool = False,
    repeat_first: bool = False,
) -> PairPdf:
    """Use direct named XObjects whose sample bytes agree even when geometry or masks differ."""
    first = 126, 163
    second = first if same_shape else (163, 126)
    with pymupdf.open() as document:
        page = document.new_page(width=612, height=792)
        masks = (_mask(document, *first, 64), _mask(document, *second, 192)) if masked else (0, 0)
        xrefs = _image(document, *first, masks[0]), _image(document, *second, masks[1])
        resources = INT.validate_python(getattr(document, "get_new_xref")())  # noqa: B009
        _ = NONE.validate_python(
            getattr(document, "update_object")(  # noqa: B009
                resources,
                f"<< /XObject << /A {xrefs[0]} 0 R /B {xrefs[1]} 0 R >> >>",
            )
        )
        page_xref = INT.validate_python(getattr(page, "xref"))  # noqa: B009
        _ = NONE.validate_python(
            getattr(document, "xref_set_key")(  # noqa: B009
                page_xref,
                "Resources",
                f"{resources} 0 R",
            )
        )
        contents = INT.validate_python(getattr(document, "get_new_xref")())  # noqa: B009
        _ = NONE.validate_python(getattr(document, "update_object")(contents, "<< >>"))  # noqa: B009
        x, y = (40, 50) if overlap else (220, 250)
        operators = (
            f"q {first[0]} 0 0 {first[1]} 40 50 cm /A Do Q\n"
            + f"q {second[0]} 0 0 {second[1]} {x} {y} cm /B Do Q\n"
        ).encode()
        first_only = f"q {first[0]} 0 0 {first[1]} 40 50 cm /A Do Q\n".encode()
        if inline_overlay:
            operators = (
                first_only
                + f"q {first[0]} 0 0 {first[1]} 40 50 cm\n".encode()
                + f"BI /W {first[0]} /H {first[1]} /CS /RGB /BPC 8 ID\n".encode()
                + b"\x00" * (first[0] * first[1] * 3)
                + b"\nEI\nQ\n"
            )
        if repeat_first:
            operators = first_only + first_only
        _ = NONE.validate_python(getattr(document, "update_stream")(contents, operators))  # noqa: B009
        _ = NONE.validate_python(
            getattr(document, "xref_set_key")(  # noqa: B009
                page_xref,
                "Contents",
                f"{contents} 0 R",
            )
        )
        raw = BYTES.validate_python(getattr(document, "tobytes")())  # noqa: B009
    return PairPdf(raw, xrefs, masks)
