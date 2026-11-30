"""Small real PDF objects expose metadata policies without allocating large source rasters."""


def declared_pdf(
    resources: str, extra: tuple[bytes, ...] = (), *, page_fields: str = "", parent_fields: str = ""
) -> bytes:
    """Build ordinary PDF cross-reference offsets from independently authored object bytes."""
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        ("<< /Type /Pages /Kids [3 0 R] /Count 1 " + parent_fields + " >>").encode(),
        (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 80] /Resources "
            + resources
            + " "
            + page_fields
            + " >>"
        ).encode(),
        *extra,
    )
    raw = bytearray(b"%PDF-1.7\n")
    offsets: list[int] = []
    for index, body in enumerate(objects, 1):
        offsets.append(len(raw))
        raw.extend(f"{index} 0 obj\n".encode() + body + b"\nendobj\n")
    start = len(raw)
    raw.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        raw.extend(f"{offset:010d} 00000 n \n".encode())
    raw.extend(
        f"trailer\n<< /Root 1 0 R /Size {len(objects) + 1} >>\nstartxref\n{start}\n%%EOF\n".encode()
    )
    return bytes(raw)


def image_object(width: int, height: int, fields: str = "") -> bytes:
    """A six-byte sample stream keeps header-only refusal tests independent from source size."""
    return (
        f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} "
        + f"/ColorSpace /DeviceGray /BitsPerComponent 8 /Length 6 {fields} >>\nstream\n"
    ).encode() + b"\0\0\0\0\0\0\nendstream"


def inline_pdf(count: int = 1) -> bytes:
    """Paint actual inline grayscale image entries without an indirect image dictionary."""
    content = b"q 40 0 0 60 0 0 cm BI /W 2 /H 3 /CS /G /BPC 8 ID \0\0\0\0\0\0 EI Q\n" * count
    stream = f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"endstream"
    return declared_pdf("<< >>", (stream,), page_fields="/Contents 4 0 R")
