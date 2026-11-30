"""Real filesystem distribution tampering must invalidate native runtime custody."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import os
from pathlib import Path
from typing import Literal, assert_never

import pymupdf
import pytest
from pydantic import TypeAdapter

from crosstalk.extraction_runtime import runtime_identity
from crosstalk.models import AcquisitionError


def distribution_at(site: Path) -> Path:
    """A real bounded wheel-shaped namespace includes separate wrapper and native bytes."""
    files = {
        "pymupdf/__init__.py": b"wrapper identity unchanged\n",
        "pymupdf/_mupdf.so": b"native extension bytes\n",
        "pymupdf/libmupdf.dylib": b"shared library bytes\n",
        "pymupdf-1.28.2.dist-info/METADATA": b"Name: PyMuPDF\nVersion: 1.28.2\n",
    }
    with io.StringIO(newline="") as stream:
        writer = csv.writer(stream)
        for name, raw in files.items():
            target = site / name
            target.parent.mkdir(parents=True, exist_ok=True)
            _ = target.write_bytes(raw)
            digest = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
            _ = TypeAdapter(int).validate_python(
                writer.writerow((name, "sha256=" + digest, len(raw)))
            )
        _ = TypeAdapter(int).validate_python(
            writer.writerow(("pymupdf-1.28.2.dist-info/RECORD", "", ""))
        )
        record = site / "pymupdf-1.28.2.dist-info/RECORD"
        _ = record.write_text(stream.getvalue())
    return record


def test_actual_installed_runtime_identity_includes_native_shared_libraries() -> None:
    # Given the actual installed package used by the qualified PDF renderer.
    wrapper = Path(TypeAdapter(str).validate_python(getattr(pymupdf, "__file__")))  # noqa: B009
    # When the distribution's declared namespace is independently hashed and verified.
    identity = runtime_identity(wrapper.parent.parent, "1.28.2")
    # Then wrapper identity alone cannot stand in for the actual native extension/shared bytes.
    assert "pymupdf/_mupdf.so" in identity.files
    shared = [
        name
        for name in identity.files
        if name.startswith("pymupdf/libmupdf")
        and (name.endswith(".dylib") or ".so" in name.rsplit("/", 1)[-1])
    ]
    assert shared, "the shared MuPDF library (.dylib on macOS, .so on Linux) must be hashed"
    assert identity.byte_count > 40_000_000


@pytest.mark.parametrize("kind", ["extension", "shared"])
def test_changed_native_binary_cannot_reuse_same_wrapper_version_identity(
    tmp_path: Path, kind: Literal["extension", "shared"]
) -> None:
    # Given a valid real-file distribution with unchanged wrapper/version/RECORD.
    _ = distribution_at(tmp_path)
    _ = runtime_identity(tmp_path, "1.28.2")
    match kind:
        case "extension":
            native = tmp_path / "pymupdf/_mupdf.so"
        case "shared":
            native = tmp_path / "pymupdf/libmupdf.dylib"
        case _:
            assert_never(kind)
    _ = native.write_bytes(b"changed native implementation\n")
    # When the same version's current runtime bytes are admitted again.
    with pytest.raises(AcquisitionError):
        _ = runtime_identity(tmp_path, "1.28.2")
    # Then recorded binary content, not an unchanged wrapper/version, governs admission.


def test_unrecorded_native_file_cannot_shadow_distribution_identity(tmp_path: Path) -> None:
    # Given recorded bytes plus a new ABI-specific extension outside RECORD membership.
    _ = distribution_at(tmp_path)
    _ = (tmp_path / "pymupdf/_mupdf.cpython-315-darwin.so").write_bytes(b"shadow native\n")
    # When namespace identity is checked before cache reuse.
    with pytest.raises(AcquisitionError):
        _ = runtime_identity(tmp_path, "1.28.2")
    # Then an unrecorded import candidate cannot inherit the older runtime fingerprint.


@pytest.mark.parametrize("kind", ["symlink", "fifo"])
def test_native_distribution_alias_or_nonregular_file_is_finite_refusal(
    tmp_path: Path, kind: Literal["symlink", "fifo"]
) -> None:
    # Given a current RECORD whose native source has become an alias or unwritten FIFO.
    _ = distribution_at(tmp_path)
    native = tmp_path / "pymupdf/_mupdf.so"
    native.unlink()
    match kind:
        case "symlink":
            native.symlink_to(tmp_path / "pymupdf/libmupdf.dylib")
        case "fifo":
            os.mkfifo(native)
        case _:
            assert_never(kind)
    # When the bounded actual runtime reader examines it.
    with pytest.raises(AcquisitionError):
        _ = runtime_identity(tmp_path, "1.28.2")
    # Then neither alias following nor waiting for a FIFO writer is permitted.


@pytest.mark.parametrize(
    "kind",
    ["malformed", "duplicate", "digest-kind", "missing-digest", "negative-size", "wrong-size"],
)
def test_native_distribution_record_cannot_authorize_malformed_or_conflicting_members(
    tmp_path: Path,
    kind: Literal[
        "malformed", "duplicate", "digest-kind", "missing-digest", "negative-size", "wrong-size"
    ],
) -> None:
    # Given a real distribution whose installer record has a contradictory member declaration.
    record = distribution_at(tmp_path)
    rows = list(csv.reader(io.StringIO(record.read_text())))
    match kind:
        case "malformed":
            rows[0] = rows[0][:2]
        case "duplicate":
            rows.append(rows[0])
        case "digest-kind":
            rows[0][1] = "md5=unsupported"
        case "missing-digest":
            rows[0][1] = ""
        case "negative-size":
            rows[0][2] = "-1"
        case "wrong-size":
            rows[0][2] = "1"
        case _:
            assert_never(kind)
    with io.StringIO(newline="") as stream:
        _ = TypeAdapter(type(None)).validate_python(csv.writer(stream).writerows(rows))
        _ = record.write_text(stream.getvalue())
    # When native content custody parses that record before declaring a runtime identity.
    with pytest.raises(AcquisitionError):
        _ = runtime_identity(tmp_path, "1.28.2")
    # Then an installer declaration alone cannot erase bytes, size or digest contradictions.


def test_oversized_record_is_refused_before_unbounded_parsing(tmp_path: Path) -> None:
    # Given a real sparse metadata file larger than the declared1MB RECORD limit.
    record = distribution_at(tmp_path)
    with record.open("wb") as stream:
        _ = stream.seek(1_000_000)
        _ = stream.write(b"x")
    # When a runtime identity is requested.
    with pytest.raises(AcquisitionError):
        _ = runtime_identity(tmp_path, "1.28.2")
    # Then metadata parsing cannot allocate an unbounded installer record.


def test_nonregular_record_is_refused_without_a_fifo_writer(tmp_path: Path) -> None:
    # Given an unwritten FIFO occupying the installer metadata slot.
    record = distribution_at(tmp_path)
    record.unlink()
    os.mkfifo(record)
    # When bounded runtime custody opens metadata.
    with pytest.raises(AcquisitionError):
        _ = runtime_identity(tmp_path, "1.28.2")
    # Then no writer or timeout is needed to obtain a finite refusal.


@pytest.mark.parametrize("kind", ["empty", "overbound"])
def test_record_without_a_finite_unique_member_inventory_is_refused(
    tmp_path: Path, kind: Literal["empty", "overbound"]
) -> None:
    # Given empty installer metadata or more than1000 declared members within its byte bound.
    record = distribution_at(tmp_path)
    first = record.read_text().splitlines()[0]
    match kind:
        case "empty":
            _ = record.write_text("")
        case "overbound":
            _ = record.write_text((first + "\n") * 1001)
        case _:
            assert_never(kind)
    # When the finite runtime-inventory contract is enforced.
    with pytest.raises(AcquisitionError):
        _ = runtime_identity(tmp_path, "1.28.2")
    # Then neither an empty proof nor an excessive member list can authorize cache reuse.


def test_distribution_root_alias_cannot_authorize_native_identity(tmp_path: Path) -> None:
    # Given real bytes reachable through a symlink to a separate installation directory.
    actual = tmp_path / "actual"
    _ = distribution_at(actual)
    alias = tmp_path / "alias"
    alias.symlink_to(actual, target_is_directory=True)
    # When runtime identity is requested through that alias.
    with pytest.raises(AcquisitionError):
        _ = runtime_identity(alias, "1.28.2")
    # Then external namespace aliases cannot inherit an ordinary-file custody record.
