"""Test statistical CSV publication against real files."""

from pathlib import Path

import pytest

from crosstalk.statistical_csv import write_csv


def test_failed_replace_removes_owned_staging_file(tmp_path: Path) -> None:
    destination = tmp_path / "statistics.csv"
    destination.mkdir()
    prior = destination / "prior.txt"
    prior.write_bytes(b"previous contents")

    with pytest.raises(IsADirectoryError):
        write_csv(destination, ("item",), (("fixture",),))

    assert list(tmp_path.iterdir()) == [destination]
    assert list(destination.iterdir()) == [prior]
    assert prior.read_bytes() == b"previous contents"
