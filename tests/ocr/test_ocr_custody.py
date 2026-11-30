"""Failing real-file custody cases preserve partials and reject unaccepted reuse."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest

from crosstalk.ocr_files import publish, read_bytes, verify_selection
from crosstalk.ocr_records import BoundFile, OcrError, relative_file

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "relative", ["../secret", "/absolute", "a/../b", "a//b", ".git/config", "x\\y"]
)
def test_ambiguous_selected_paths_refuse(relative: str) -> None:
    # Given an ambiguous name, when parsed, then it cannot become an OCR selection.
    with pytest.raises(OcrError):
        _ = relative_file(relative)


def test_partial_output_is_not_adopted(tmp_path: Path) -> None:
    # Given an unsealed partial left by a previous failed producer.
    partial = tmp_path / ".old.partial"
    _ = partial.write_bytes(b"unfinished")
    # When publishing a new complete file in this single-writer namespace.
    publish(tmp_path / "complete.json", b"complete")
    # Then the partial is preserved separately and never becomes accepted output.
    assert partial.read_bytes() == b"unfinished"
    assert (tmp_path / "complete.json").read_bytes() == b"complete"


def test_input_size_and_duplicate_selection_bounds(tmp_path: Path) -> None:
    # Given one real regular file and a repeated declaration.
    path = tmp_path / "small"
    _ = path.write_bytes(b"data")
    file = BoundFile(path="small", size=4, sha256=hashlib.sha256(b"data").hexdigest())
    # When declaring it twice, then the closed selection refuses.
    with pytest.raises(OcrError, match="unique"):
        verify_selection(tmp_path, (file, file))


def test_oversized_read_is_bounded(tmp_path: Path) -> None:
    # Given a regular input bigger than the explicit read cap.
    path = tmp_path / "data"
    _ = path.write_bytes(b"12345")
    # When reading under a four-byte cap, then it is refused before adoption.
    with pytest.raises(OcrError, match="oversized"):
        _ = read_bytes(path, maximum=4)
