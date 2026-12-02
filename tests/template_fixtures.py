"""Real tiny PNG/CSV files exercise the projection; they are explicitly software-only fixtures."""

from __future__ import annotations

import csv
import io
import shutil
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from crosstalk.template_io import sha256
from crosstalk.template_manifest import HEADER
from crosstalk.template_projection import IMPLEMENTATION_FILES, MANUSCRIPT_DIR
from crosstalk.template_records import ManifestSelection, ProjectionRequest

PROPOSAL: Final = Path(__file__).absolute().parents[1]


def csv_bytes(rows: tuple[tuple[str, ...], ...]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    _ = writer.writerows(rows)
    return stream.getvalue().encode()


def png(red: int) -> bytes:
    """Encode one genuine RGB PNG pixel without a graphics dependency."""

    def chunk(kind: bytes, raw: bytes) -> bytes:
        return struct.pack(">I", len(raw)) + kind + raw + struct.pack(">I", zlib.crc32(kind + raw))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes((0, red, 20, 40))))
        + chunk(b"IEND", b"")
    )


@dataclass(frozen=True, slots=True)
class Fixture:
    request: ProjectionRequest
    manifest_rows: tuple[tuple[str, ...], ...]


def project(root: Path) -> Fixture:
    """Construct an independent real software project, including exact current producer bytes."""
    root.mkdir()
    for relative in IMPLEMENTATION_FILES:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        _ = shutil.copyfile(PROPOSAL / relative, path)
    # Software fixtures declare exactly their supplied variables; live scientific
    # manuscript edits must not silently enlarge this synthetic source frame.
    manuscript = root / MANUSCRIPT_DIR
    manuscript.mkdir(parents=True)
    documents = {
        "config.yaml": 'paper:\n  title: "Software fixture"\n  date: "{{SNAPSHOT_DATE}}"\n'
        + '  cover:\n    image: "{{GA01_PATH}}"\n    alt: "{{GA01_ALT}}"\n',
        "preamble.md": "# Static software fixture preamble\n",
        "00_abstract.md": "# Software fixture\n\n{{ABSTRACT_SCOPE}}\n{{ABSTRACT_TEXT}}\n"
        + "{{ABSTRACT_VISUAL}}\n{{ABSTRACT_REVIEW}}\n",
        "80_evidence_figures.md": "# Software fixture figures\n\n{{BODY_FIGURES}}\n",
        "90_appendix_inventory.md": "# Software fixture inventory\n\n{{INVENTORY_TABLE}}\n",
    }
    for name, content in documents.items():
        _ = (manuscript / name).write_text(content)
    _ = (manuscript / "01_fixture.md").write_text("# Fixture\n\n{{CATALOG_ITEMS}} units.\n")
    rows: list[tuple[str, ...]] = [HEADER]
    variables = (
        ("integer", "CATALOG_ITEMS", "2"),
        ("text", "SNAPSHOT_DATE", "2026-11-06"),
        ("text", "ABSTRACT_SCOPE", "Software fixture only."),
        ("text", "ABSTRACT_TEXT", "No journal accuracy claim."),
        ("text", "ABSTRACT_VISUAL", "Generated pixel fixtures."),
        ("text", "ABSTRACT_REVIEW", "No article review inferred."),
    )
    rows.extend((kind, key, "", "", value, "", "", "") for kind, key, value in variables)
    inventory = csv_bytes(
        (
            (
                "source_family",
                "issue_id",
                "title",
                "issued",
                "pages",
                "status",
                "source_url",
                "pdf_sha256",
            ),
            ("fixture", "one", "A & B_#", "", "3", "current", "https://example.org/one", "a" * 64),
            ("fixture", "two", "Unavailable", "", "", "unavailable", "", ""),
        )
    )
    data = root / "output/data"
    data.mkdir(parents=True)
    _ = (data / "inventory.csv").write_bytes(inventory)
    receipt = b'{"scope":"software-fixture; not an actual manager envelope"}\n'
    _ = (data / "receipt.json").write_bytes(receipt)
    rows.append(
        (
            "inventory",
            "source_inventory",
            "output/data/inventory.csv",
            sha256(inventory),
            "",
            "",
            "",
            "",
        )
    )
    rows.append(
        ("receipt", "fixture_receipt", "output/data/receipt.json", sha256(receipt), "", "", "", "")
    )
    figures = root / "output/figures"
    figures.mkdir()
    for index in range(1, 5):
        raw = png(index)
        relative = "output/figures/fixture-" + str(index) + ".png"
        _ = (root / relative).write_bytes(raw)
        rows.append(
            (
                "ga0" + str(index),
                "ga_" + str(index),
                relative,
                sha256(raw),
                "",
                "Fixture",
                "Pixel fixture",
                "A colored software pixel",
            )
        )
    rows.append(
        (
            "figure",
            "body_fixture",
            rows[-1][2],
            rows[-1][3],
            "",
            "Body fixture",
            "Explicit software image",
            "Colored pixel",
        )
    )
    raw_manifest = csv_bytes(tuple(rows))
    manifest_path = data / "build.csv"
    _ = manifest_path.write_bytes(raw_manifest)
    return Fixture(
        ProjectionRequest(root, ManifestSelection(manifest_path, sha256(raw_manifest))), tuple(rows)
    )
