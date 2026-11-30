"""Real interruption and version controls cannot grant cleanup of unverified files."""

from __future__ import annotations

import hashlib
import os
from typing import TYPE_CHECKING, Literal, assert_never

import pytest

from crosstalk.acquisition_lock import project_lock
from crosstalk.archival_publication import complete_prepared, require_payload_versions
from crosstalk.archival_records import ArchivalError

from .test_publication import prepared_at

if TYPE_CHECKING:
    from pathlib import Path

    from crosstalk.archival_publication import FileVersion


def file_version(path: Path) -> FileVersion:
    """Observe all actual filesystem version fields used by the publication commit guard."""
    facts = path.lstat()
    return (
        facts.st_dev,
        facts.st_ino,
        facts.st_mode,
        facts.st_nlink,
        facts.st_size,
        facts.st_mtime_ns,
        facts.st_ctime_ns,
    )


def test_missing_durably_prepared_payload_is_not_fabricated(tmp_path: Path) -> None:
    # Given durable provenance, but neither the staged nor published bytes.
    row = prepared_at(tmp_path, stage=False)
    assert row.publication is not None
    with project_lock(tmp_path):
        assert not complete_prepared(tmp_path, row)
    assert not (tmp_path / row.publication.partial_path).exists()
    assert not (tmp_path / row.publication.target_path).exists()


def test_published_record_is_not_prepared_cleanup_authority(tmp_path: Path) -> None:
    # Given a genuine partial, but a caller supplying another stage of its record.
    row = prepared_at(tmp_path)
    assert row.publication is not None
    partial = tmp_path / row.publication.partial_path
    before = partial.read_bytes()
    with project_lock(tmp_path), pytest.raises(ArchivalError, match="explicit prepared"):
        _ = complete_prepared(tmp_path, row.model_copy(update={"stage": "published"}))
    assert partial.read_bytes() == before
    assert partial.stat().st_nlink == 1


def test_equal_target_never_authorizes_an_aliased_independent_partial(tmp_path: Path) -> None:
    # Given equal independent target bytes and an extra hard alias of the original partial.
    row = prepared_at(tmp_path)
    assert row.publication is not None
    partial = tmp_path / row.publication.partial_path
    target = tmp_path / row.publication.target_path
    target.parent.mkdir(parents=True)
    raw = partial.read_bytes()
    _ = target.write_bytes(raw)
    unknown = tmp_path / "unowned-alias.part"
    os.link(partial, unknown)
    with project_lock(tmp_path), pytest.raises(ArchivalError, match=r"independent.*alias"):
        _ = complete_prepared(tmp_path, row)
    assert target.read_bytes() == raw
    assert target.stat().st_nlink == 1
    assert partial.samefile(unknown)


@pytest.mark.parametrize("change", ["paired-replacement", "mode-change"])
def test_two_current_names_cannot_replace_their_individual_digest_checked_versions(
    tmp_path: Path, change: Literal["paired-replacement", "mode-change"]
) -> None:
    # Given actual digest-checked files and their complete pre-commit version observations.
    row = prepared_at(tmp_path)
    bound = row.publication
    assert bound is not None
    partial, target = tmp_path / bound.partial_path, tmp_path / bound.target_path
    target.parent.mkdir(parents=True)
    os.link(partial, target)
    raw = target.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == bound.pdf_sha256
    target_before, partial_before = file_version(target), file_version(partial)
    history = tmp_path / "retained-before-race"
    match change:
        case "paired-replacement":
            history.mkdir()
            _ = partial.rename(history / "partial.part")
            _ = target.rename(history / "target.pdf")
            _ = partial.write_bytes(b"x" * len(raw))
            os.link(partial, target)
        case "mode-change":
            target.chmod(0o640)
        case _:
            assert_never(change)
    # Both latest names still agree with each other; that alone is not the old SHA observation.
    assert file_version(target) == file_version(partial)
    after = (target.read_bytes(), partial.read_bytes(), target.stat().st_nlink)
    # When the actual final validation step checks each name against its own earlier version.
    with pytest.raises(ArchivalError, match="after its digest observation"):
        require_payload_versions(
            target, partial, target_version=target_before, partial_version=partial_before
        )
    # Then no unverified pair is unlinked and the original source remains preserved.
    assert (target.read_bytes(), partial.read_bytes(), target.stat().st_nlink) == after
    if change == "paired-replacement":
        assert (history / "target.pdf").read_bytes() == raw
