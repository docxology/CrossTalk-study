"""Actual interrupted filesystem states retain owned custody without mocked faults or contexts."""

from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal, assert_never
from uuid import uuid4

import pytest
from pydantic import ValidationError

from crosstalk.acquisition_policy import RobotsPolicy
from crosstalk.archival_pdf import inspect_archival_pdf
from crosstalk.archival_publication import (
    complete_prepared,
    stage_payload,
)
from crosstalk.archival_records import ArchivalAttempt, ArchivalError, PreparedPayload
from crosstalk.archival_store import candidate_key, download_archival_candidate, read_attempt_paths
from crosstalk.locator_storage import publish_metadata
from crosstalk.models import safe_directory
from tests.test_acquire_http import Route

from .fixtures import PDF_PATH, candidate_at, native_pdf, reader_for

if TYPE_CHECKING:
    from pathlib import Path

    from tests.test_acquire_http import LoopbackArchive

pytest_plugins = ("tests.test_acquire_http",)


def prepared_at(root: Path, *, stage: bool = True, commit: bool = True) -> ArchivalAttempt:
    """Create a real prepared control using the same public staging and record boundaries."""
    candidate = candidate_at(root)
    raw = native_pdf()
    digest = hashlib.sha256(raw).hexdigest()
    identity = uuid4().hex
    bound = PreparedPayload(
        attempt_id=identity,
        candidate_key=candidate_key(candidate),
        pdf_sha256=digest,
        byte_count=len(raw),
        partial_path=f"output/data/archival/partials/{identity}-{digest}.part",
        target_path=f"output/data/archival/pdfs/{digest}.pdf",
    )
    if stage:
        stage_payload(root, bound, raw)
    row = ArchivalAttempt(
        attempt_id=identity,
        candidate_key=candidate_key(candidate),
        candidate=candidate,
        observed_at=datetime.now(UTC),
        stage="prepared",
        pdf_sha256=digest,
        inspection=inspect_archival_pdf(raw, candidate),
        publication=bound,
    )
    if commit:
        _ = publish_metadata(
            safe_directory(root, f"output/data/archival/attempts/{row.candidate_key}"),
            f"{identity}-prepared.json",
            row.model_dump_json().encode() + b"\n",
        )
    return row


@pytest.mark.parametrize("state", ["before-link", "after-link"])
def test_owned_prepared_states_recover_without_http_or_byte_replacement(
    tmp_path: Path, archive: LoopbackArchive, state: Literal["before-link", "after-link"]
) -> None:
    # Given durable prepared provenance and its genuine staged PDF.
    row = prepared_at(tmp_path)
    bound = row.publication
    assert bound is not None
    partial, target = tmp_path / bound.partial_path, tmp_path / bound.target_path
    before = partial.stat()
    target.parent.mkdir(parents=True)
    match state:
        case "before-link":
            assert not target.exists()
        case "after-link":
            os.link(partial, target)
            assert target.stat().st_nlink == 2
        case _:
            assert_never(state)
    # When a new actual client resumes either real interruption boundary.
    with reader_for(archive) as reader:
        result = download_archival_candidate(tmp_path, row.candidate, reader)
        repeated = download_archival_candidate(tmp_path, row.candidate, reader)
    # Then only the exact owned link is removed and published content is unchanged.
    assert (result.stage, repeated.stage) == ("reused", "reused")
    assert archive.paths == []
    assert not partial.exists()
    after = target.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert after.st_nlink == 1
    assert hashlib.sha256(target.read_bytes()).hexdigest() == bound.pdf_sha256


@pytest.mark.parametrize("state", ["unknown-name", "third-link", "changed-bytes"])
def test_unproven_or_corrupt_publication_links_are_preserved(
    tmp_path: Path,
    archive: LoopbackArchive,
    state: Literal["unknown-name", "third-link", "changed-bytes"],
) -> None:
    # Given the exact post-link state plus an unsupported change.
    row = prepared_at(tmp_path)
    bound = row.publication
    assert bound is not None
    partial, target = tmp_path / bound.partial_path, tmp_path / bound.target_path
    target.parent.mkdir(parents=True)
    os.link(partial, target)
    unknown = partial.with_name("independent-unknown.part")
    match state:
        case "unknown-name":
            _ = partial.rename(unknown)
        case "third-link":
            os.link(partial, unknown)
        case "changed-bytes":
            _ = target.write_bytes(b"corrupt preserved PDF")
        case _:
            assert_never(state)
    before = (target.read_bytes(), target.stat().st_nlink)
    # When recovery cannot prove an exact two-name owned publication.
    with reader_for(archive) as reader, pytest.raises((OSError, ValueError)):
        _ = download_archival_candidate(tmp_path, row.candidate, reader)
    # Then no unrelated link or corrupt original is removed or replaced.
    assert (target.read_bytes(), target.stat().st_nlink) == before
    assert archive.paths == []
    if state != "changed-bytes":
        assert unknown.exists()


def test_equal_independent_target_does_not_authorize_unlinking_its_prepared_peer(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given independently published equal bytes, rather than the prepared partial's inode.
    row = prepared_at(tmp_path)
    bound = row.publication
    assert bound is not None
    partial, target = tmp_path / bound.partial_path, tmp_path / bound.target_path
    target.parent.mkdir(parents=True)
    _ = target.write_bytes(partial.read_bytes())
    before = (target.stat().st_ino, target.stat().st_mtime_ns, partial.stat().st_ino)
    # When the proven equal target is reused.
    with reader_for(archive) as reader:
        result = download_archival_candidate(tmp_path, row.candidate, reader)
    # Then the independently owned retained partial is preserved, without another request.
    assert result.stage == "reused"
    assert (target.stat().st_ino, target.stat().st_mtime_ns, partial.stat().st_ino) == before
    assert target.stat().st_nlink == partial.stat().st_nlink == 1
    assert archive.paths == []


def test_payload_cannot_publish_before_its_real_prepared_receipt(tmp_path: Path) -> None:
    # Given real staged bytes but no independently persisted prepared record.
    row = prepared_at(tmp_path, commit=False)
    # When publication is requested directly.
    with pytest.raises(FileNotFoundError):
        _ = complete_prepared(tmp_path, row)
    # Then in-memory intent cannot authorize the final PDF slot.
    assert row.publication is not None
    assert not (tmp_path / row.publication.target_path).exists()


def test_changed_prepared_record_refuses_before_link(tmp_path: Path) -> None:
    # Given a persisted prepared record and a different caller-provided projection.
    row = prepared_at(tmp_path)
    changed = row.model_copy(update={"observed_at": datetime.now(UTC)})
    # When the publication helper independently rereads its receipt.
    with pytest.raises(ArchivalError, match="attempt changed"):
        _ = complete_prepared(tmp_path, changed)
    # Then the unconfirmed projection cannot create a target.
    assert row.publication is not None
    assert not (tmp_path / row.publication.target_path).exists()


def test_corrupt_peer_attempt_does_not_block_a_distinct_candidate(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given a malformed record scoped to another candidate, with its bytes preserved.
    candidate = candidate_at(tmp_path)
    peer = safe_directory(tmp_path, "output/data/archival/attempts/" + "b" * 64)
    bad = peer / ("a" * 32 + "-prepared.json")
    _ = bad.write_bytes(b"incomplete retained peer record")
    archive.routes[PDF_PATH] = Route(200, native_pdf())
    # When acquiring one independently valid candidate through the real HTTP server.
    with reader_for(archive) as reader:
        reader.policy_value = RobotsPolicy(())
        result = download_archival_candidate(tmp_path, candidate, reader)
    # Then a failed peer remains explicit without blocking successful independent work.
    assert result.stage == "published"
    assert bad.read_bytes() == b"incomplete retained peer record"
    assert archive.paths == [PDF_PATH]


@pytest.mark.parametrize("ordinary_file", [False, True])
def test_unavailable_attempt_scan_is_not_empty_history(
    tmp_path: Path, *, ordinary_file: bool
) -> None:
    # Given a genuinely unavailable or non-directory history location.
    directory = tmp_path / "unavailable"
    if ordinary_file:
        _ = directory.write_bytes(b"preserved occupied history")
    # When reading exact attempt history, scan errors must reach the caller.
    error = NotADirectoryError if ordinary_file else FileNotFoundError
    with pytest.raises(error):
        _ = read_attempt_paths(directory)
    assert directory.exists() == ordinary_file


@pytest.mark.parametrize("legacy", [False, True])
def test_malformed_selected_or_legacy_history_prevents_new_http(
    tmp_path: Path, archive: LoopbackArchive, *, legacy: bool
) -> None:
    # Given malformed bytes in the selected candidate or preserved flat ledger.
    candidate = candidate_at(tmp_path)
    relative = "output/data/archival/attempts"
    if not legacy:
        relative += "/" + candidate_key(candidate)
    directory = safe_directory(tmp_path, relative)
    bad = directory / ("c" * 32 + "-prepared.json")
    _ = bad.write_bytes(b"malformed selected history")
    # When attempting a download, history admission must fail before the real client GET.
    with reader_for(archive) as reader, pytest.raises(ValidationError):
        _ = download_archival_candidate(tmp_path, candidate, reader)
    assert archive.paths == []
    assert bad.read_bytes() == b"malformed selected history"


def test_attempt_directory_alias_and_unknown_partial_are_preserved(tmp_path: Path) -> None:
    # Given an alias that could otherwise make an empty selected ledger appear ordinary.
    actual = tmp_path / "actual"
    actual.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(actual, target_is_directory=True)
    with pytest.raises(ArchivalError, match="alias"):
        _ = read_attempt_paths(alias)
    partial = actual / ".locator-interrupted"
    _ = partial.write_bytes(b"preserved partial")
    with pytest.raises(ArchivalError, match="unknown"):
        _ = read_attempt_paths(actual)
    assert partial.read_bytes() == b"preserved partial"
    assert alias.is_symlink()


def test_owned_path_model_refuses_arbitrary_cleanup_authority(tmp_path: Path) -> None:
    # Given actual prepared custody with a traversal substituted into the partial locator.
    row = prepared_at(tmp_path)
    assert row.publication is not None
    wrong = row.publication.model_dump() | {"partial_path": "../../unrelated.pdf"}
    # When crossing the typed persistence boundary.
    with pytest.raises(ValidationError):
        _ = PreparedPayload.model_validate(wrong)
    # Then a caller cannot turn an independent path into an owned temporary.
