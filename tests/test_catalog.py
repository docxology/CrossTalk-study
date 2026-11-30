"""Real metadata transformations preserve uncertain and conflicting dates."""

import json
from pathlib import Path

import pytest

from crosstalk.catalog import CatalogIssue, import_catalog
from crosstalk.models import SERIES_ID, AcquisitionError


def snapshot(path: Path, **changes: str | int | list[dict[str, str]]) -> Path:
    """Write a small real-format catalog export for boundary tests."""
    row = {
        "title": "CrossTalk / January 1990",
        "url": "https://calhoun.nps.edu/entities/publication/e6a82a1d-cf21-4728-841a-44fc5bf17911",
        "context": "CrossTalk / January 1990 (Publisher, 1989-01) Show more",
    }
    payload = {
        "observed_at": "2026-11-05",
        "source": f"https://calhoun.nps.edu/entities/series/{SERIES_ID}",
        "reported_total": 1,
        "method": "rendered catalog",
        "records": [row],
    }
    payload.update(changes)
    path.write_text(json.dumps(payload))
    return path


def test_conflicting_date_is_retained(tmp_path: Path) -> None:
    # Given contradictory title and displayed issue metadata.
    source = snapshot(tmp_path / "snapshot.json")
    # When importing the original observation.
    summary = import_catalog(source, tmp_path)
    # Then both observations survive with an explicit flag.
    row = CatalogIssue.model_validate_json((tmp_path / "data/manifest/catalog.jsonl").read_text())
    assert row.issued_metadata == "1989-01"
    assert row.title.endswith("1990")
    assert row.flags == ("title-metadata-year-conflict",)
    assert summary.matches_reported_total
    assert not summary.archive_complete


def test_missing_date_does_not_become_zero(tmp_path: Path) -> None:
    # Given a catalog record without displayed date metadata.
    source = snapshot(
        tmp_path / "snapshot.json",
        records=[
            {
                "title": "CrossTalk",
                "url": "https://calhoun.nps.edu/entities/publication/e6a82a1d-cf21-4728-841a-44fc5bf17911",
                "context": "CrossTalk (Publisher)",
            }
        ],
        reported_total=2,
    )
    # When the snapshot has fewer rows than its own stated total.
    summary = import_catalog(source, tmp_path)
    # Then coverage is partial and the unknown remains explicit.
    row = CatalogIssue.model_validate_json((tmp_path / "data/manifest/catalog.jsonl").read_text())
    assert row.issued_metadata is None
    assert not summary.matches_reported_total


@pytest.mark.parametrize(
    "bad", ["https://example.com/", "https://calhoun.nps.edu/entities/publication/"]
)
def test_wrong_series_is_refused(tmp_path: Path, bad: str) -> None:
    # Given unrelated catalog metadata.
    source = snapshot(tmp_path / "snapshot.json", source=bad)
    # When importing into the project.
    with pytest.raises(AcquisitionError):
        import_catalog(source, tmp_path)
    # Then no normalized inventory is published.
    assert not (tmp_path / "data/manifest/catalog.jsonl").exists()


def test_duplicate_identity_is_refused(tmp_path: Path) -> None:
    # Given duplicate displayed records with the same UUID.
    source = snapshot(tmp_path / "snapshot.json")
    data = json.loads(source.read_text())
    data["records"] *= 2
    source.write_text(json.dumps(data))
    # When normalizing the inventory.
    with pytest.raises(AcquisitionError, match="duplicate"):
        import_catalog(source, tmp_path)
