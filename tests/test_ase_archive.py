"""Exercise the archived index with real ZIP, PDF, image and SQLite bytes."""

from __future__ import annotations

import hashlib
import sqlite3
import stat
import zipfile
from contextlib import closing
from io import BytesIO
from typing import TYPE_CHECKING

import pymupdf
import pytest
from PIL import Image

from crosstalk.ase_archive import build

if TYPE_CHECKING:
    from pathlib import Path

_PDF = "xtalk/Xtalk96.pdf"
_COVER = "xtalk/1999/11cov.gif"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def archive(tmp_path: Path) -> Path:
    path = tmp_path / "xtalk.zip"
    with pymupdf.open() as document:
        first = document.new_page(width=200, height=180)
        _ = first.insert_text((12, 24), "Acquisition methods")
        _ = document.new_page(width=200, height=180)
        pdf = document.tobytes()
    encoded = BytesIO()
    with Image.new("RGB", (8, 6), (95, 95, 95)) as cover:
        cover.save(encoded, format="GIF")
    with zipfile.ZipFile(path, "w") as output:
        output.writestr(_PDF, pdf)
        output.writestr("xtalk/1999/", b"")
        output.writestr(_COVER, encoded.getvalue())
    return path


def test_index_is_exactly_reproducible(archive: Path, tmp_path: Path) -> None:
    index = tmp_path / "index.sqlite"
    first = build(archive, _sha(archive), index)
    assert first == {
        "archive_sha256": _sha(archive),
        "index_sha256": _sha(index),
        "members": 2,
        "pdfs": 1,
        "covers": 1,
        "positions": 3,
        "pdf_pages": 2,
        "text_pages": 1,
    }
    with closing(sqlite3.connect(index)) as db:
        assert db.execute(
            "SELECT path, media_type, positions FROM members ORDER BY rowid"
        ).fetchall() == [
            (_COVER, "cover", 1),
            (_PDF, "pdf", 2),
        ]
        assert db.execute(
            "SELECT width, height, mean_gray, dark_pixels, total_pixels "
            "FROM positions WHERE path = ?",
            (_COVER,),
        ).fetchone() == (8.0, 6.0, 95.0, 48, 48)
        assert db.execute(
            "SELECT path, ordinal FROM text_search WHERE text_search MATCH ?",
            ("Acquisition",),
        ).fetchall() == [(_PDF, 1)]
        assert db.execute(
            "SELECT tokens FROM positions WHERE path = ? AND ordinal = 2", (_PDF,)
        ).fetchone() == (0,)
    before = index.stat()
    independent = tmp_path / "independent.sqlite"
    assert build(archive, _sha(archive), independent) == first
    assert independent.read_bytes() == index.read_bytes()
    assert build(archive, _sha(archive), index) == first
    after = index.stat()
    assert (before.st_ino, before.st_mtime_ns) == (after.st_ino, after.st_mtime_ns)
    assert not list(tmp_path.glob(".ase-index-*"))


def test_bad_source_digest_does_not_publish(archive: Path, tmp_path: Path) -> None:
    index = tmp_path / "index.sqlite"
    with pytest.raises(ValueError, match="checksum does not match"):
        _ = build(archive, "0" * 64, index)
    assert not index.exists()
    assert not list(tmp_path.glob(".ase-index-*"))


def test_conflicting_bytes_and_symlinks_are_retained(archive: Path, tmp_path: Path) -> None:
    destination = tmp_path / "occupied.sqlite"
    destination.write_bytes(b"already retained")
    with pytest.raises(ValueError, match="existing nonmatching archive index"):
        _ = build(archive, _sha(archive), destination)
    assert destination.read_bytes() == b"already retained"

    index = tmp_path / "index.sqlite"
    first = build(archive, _sha(archive), index)
    linked = tmp_path / "link.sqlite"
    linked.symlink_to(index)
    with pytest.raises(ValueError, match="existing nonmatching archive index"):
        _ = build(archive, _sha(archive), linked)
    assert linked.is_symlink()
    assert _sha(index) == first["index_sha256"]
    assert not list(tmp_path.glob(".ase-index-*"))


@pytest.mark.parametrize("entry", ["xtalk/unlisted.pdf", "xtalk/unlisted/", "xtalk/2000/05.pdf"])
def test_unsupported_entries_fail_before_index_publication(tmp_path: Path, entry: str) -> None:
    source = tmp_path / "unadmitted.zip"
    item = zipfile.ZipInfo(entry)
    if entry == "xtalk/2000/05.pdf":
        item.create_system = 3
        item.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(source, "w") as output:
        output.writestr(item, b"unadmitted")
    index = tmp_path / "index.sqlite"
    with pytest.raises(ValueError, match="Unsupported or duplicate archive entry"):
        _ = build(source, _sha(source), index)
    assert not index.exists()
    assert not list(tmp_path.glob(".ase-index-*"))


def test_duplicate_member_is_refused(tmp_path: Path) -> None:
    source = tmp_path / "duplicate.zip"
    with zipfile.ZipFile(source, "w") as output:
        output.writestr(_PDF, b"first")
        with pytest.warns(UserWarning, match="Duplicate name"):
            output.writestr(_PDF, b"second")
    with pytest.raises(ValueError, match="Unsupported or duplicate archive entry"):
        _ = build(source, _sha(source), tmp_path / "index.sqlite")


def test_member_count_envelope_is_enforced(tmp_path: Path) -> None:
    source = tmp_path / "many.zip"
    with zipfile.ZipFile(source, "w") as output:
        for ordinal in range(65):
            output.writestr(f"xtalk/1999/{ordinal:02d}.pdf", b"")
    with pytest.raises(ValueError, match="CD-ROM analysis envelope"):
        _ = build(source, _sha(source), tmp_path / "index.sqlite")


def test_raw_archive_bound_is_checked_before_decoding(tmp_path: Path) -> None:
    source = tmp_path / "oversized.zip"
    with source.open("wb") as stream:
        _ = stream.truncate(128 * 1024 * 1024 + 1)
    with pytest.raises(ValueError, match="raw byte limit"):
        _ = build(source, "0" * 64, tmp_path / "index.sqlite")


def test_directory_only_archive_preserves_nullable_aggregates(tmp_path: Path) -> None:
    source = tmp_path / "directories.zip"
    with zipfile.ZipFile(source, "w") as output:
        output.writestr("xtalk/1999/", b"")
    receipt = build(source, _sha(source), tmp_path / "index.sqlite")
    assert receipt["members"] == receipt["pdf_pages"] == 0
    assert (
        receipt["pdfs"]
        is receipt["covers"]
        is receipt["positions"]
        is receipt["text_pages"]
        is None
    )
