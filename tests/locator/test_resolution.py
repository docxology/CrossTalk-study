"""Catalog locator resolution against a native loopback standing in for the DSpace host."""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING, override
from uuid import UUID

import httpx2
import pytest

from crosstalk.acquisition_http import ArchiveReader
from crosstalk.locator_http import LocatorBudgetExpiredError, LocatorContext, LocatorReader
from crosstalk.locator_queue import fair_locator_queue
from crosstalk.locator_records import LocatorBounds
from crosstalk.locator_resolution import resolve_with_reader
from crosstalk.locator_storage import (
    publish_metadata,
    read_locator_events,
    read_metadata,
)
from crosstalk.models import AcquisitionError, load_manifest
from crosstalk.signposting_import import import_signposting_snapshot
from crosstalk.signposting_parse import content_url
from crosstalk.signposting_records import SignpostingSnapshot
from crosstalk.signposting_store import read_catalog
from tests.test_acquire_http import Route
from tests.test_corpus_index import catalog_at

if TYPE_CHECKING:
    from pathlib import Path

    from tests.test_acquire_http import LoopbackArchive

pytest_plugins = ("tests.test_acquire_http",)
LINKSET = "/server/signposting/linksets/{item}/json"


class UnpacedArchive(ArchiveReader):
    """Records request times as production does, but never sleeps between requests."""

    @override
    def wait(self, host: str) -> None:
        self.last_request[host] = time.monotonic()


def item(index: int) -> str:
    return str(UUID(int=index))


def linkset(index: int, *pdfs: str) -> bytes:
    landing = f"https://calhoun.nps.edu/entities/publication/{item(index)}"
    body = {
        "linkset": [
            {
                "anchor": landing,
                "item": [{"href": href, "type": "application/pdf"} for href in pdfs],
                "cite-as": [{"href": "https://hdl.handle.net/10945/1"}],
                "license": [{"href": "https://example.org/license"}],
            }
        ]
    }
    return json.dumps(body).encode()


def published(index: int) -> str:
    return f"https://calhoun.nps.edu/bitstreams/{UUID(int=100 + index)}/download"


def run(
    archive: LoopbackArchive, root: Path, limit: int = 10
) -> tuple[object, LocatorReader]:
    def loopback(request: httpx2.Request) -> None:
        request.url = httpx2.URL(archive.origin + request.url.raw_path.decode("ascii"))

    with httpx2.Client(
        transport=httpx2.HTTPTransport(http2=False),
        follow_redirects=False,
        trust_env=False,
        event_hooks={"request": [loopback]},
    ) as client:
        bounds = LocatorBounds(limit=limit)
        context = LocatorContext(root, read_catalog(root).sha256, bounds)
        reader = LocatorReader(context, UnpacedArchive(client, bounds.delay))
        return resolve_with_reader(reader), reader


def test_resolution_admits_unique_pdf_and_retains_refusals(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    _ = catalog_at(tmp_path, 4)
    archive.routes["/robots.txt"] = Route(200, b"User-agent: *\nDisallow: /private\n")
    archive.routes[LINKSET.format(item=item(1))] = Route(
        200, linkset(1, published(1)), (("Content-Type", "application/linkset+json"),)
    )
    archive.routes[LINKSET.format(item=item(2))] = Route(
        200,
        linkset(2, published(2), published(3)),
        (("Content-Type", "application/json"),),
    )
    archive.routes[LINKSET.format(item=item(3))] = Route(
        200, linkset(3), (("Content-Type", "application/json"),)
    )
    # Item four has no route and returns 404.
    summary, reader = run(archive, tmp_path)
    assert (summary.attempted, summary.failed, summary.resolved) == (4, 3, 1)  # type: ignore[attr-defined]
    assert not summary.archive_complete  # type: ignore[attr-defined]
    manifest = load_manifest(tmp_path / "data/manifest/issues.jsonl")
    assert [row.item_id for row in manifest] == [item(1)]
    assert manifest[0].pdf_url == content_url(published(1))
    events = read_locator_events(tmp_path)
    assert sorted({row.stage for row in events}) == ["finished", "response", "started"]
    assert reader.robots_sha256 is not None
    # A rerun admits nothing new from the failures but reports the resolved inventory.
    again, _ = run(archive, tmp_path)
    assert again.verified_existing == 1  # type: ignore[attr-defined]


def test_recovery_replays_retained_response_after_lost_manifest(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    _ = catalog_at(tmp_path, 1)
    archive.routes["/robots.txt"] = Route(404, b"")
    archive.routes[LINKSET.format(item=item(1))] = Route(
        200, linkset(1, published(1)), (("Content-Type", "application/json"),)
    )
    _ = run(archive, tmp_path)
    (tmp_path / "data/manifest/issues.jsonl").unlink()
    before = len(archive.paths)
    summary, _ = run(archive, tmp_path)
    assert summary.recovered == 1  # type: ignore[attr-defined]
    assert summary.attempted == 0  # type: ignore[attr-defined]
    assert len(archive.paths) == before
    assert len(load_manifest(tmp_path / "data/manifest/issues.jsonl")) == 1


def test_disallowing_policy_stops_before_any_item_request(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    _ = catalog_at(tmp_path, 2)
    archive.routes["/robots.txt"] = Route(200, b"User-agent: *\nDisallow: /server\n")
    summary, _ = run(archive, tmp_path, limit=2)
    assert summary.resolved == 0  # type: ignore[attr-defined]
    assert summary.failed == 2  # type: ignore[attr-defined]
    assert archive.paths.count("/robots.txt") >= 1
    assert not any(path.startswith("/server/signposting") for path in archive.paths)


def test_robots_error_is_a_failed_attempt(archive: LoopbackArchive, tmp_path: Path) -> None:
    _ = catalog_at(tmp_path, 1)
    archive.routes["/robots.txt"] = Route(503, b"")
    summary, _ = run(archive, tmp_path)
    assert (summary.failed, summary.resolved) == (1, 0)  # type: ignore[attr-defined]


def test_oversized_body_is_retained_as_a_partial_and_refused(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    _ = catalog_at(tmp_path, 1)
    archive.routes["/robots.txt"] = Route(404, b"")
    archive.routes[LINKSET.format(item=item(1))] = Route(200, b"x" * 1_000_100)
    summary, _ = run(archive, tmp_path)
    assert summary.failed == 1  # type: ignore[attr-defined]
    assert tuple((tmp_path / "data/raw/metadata/failed").glob("*.part"))


def test_budget_exhaustion_is_reported(archive: LoopbackArchive, tmp_path: Path) -> None:
    _ = catalog_at(tmp_path, 1)
    with httpx2.Client(follow_redirects=False, trust_env=False) as client:
        bounds = LocatorBounds(limit=1, max_seconds=80.0)
        context = LocatorContext(tmp_path, read_catalog(tmp_path).sha256, bounds)
        reader = LocatorReader(context, ArchiveReader(client, bounds.delay))
        reader.deadline = time.monotonic() + 5.0
        assert not reader.available()
        summary = resolve_with_reader(reader)
    assert summary.time_budget_exhausted
    assert summary.attempted == 0
    with pytest.raises(LocatorBudgetExpiredError):
        _ = reader.refresh_policy()


def test_queue_orders_unattempted_before_retries(tmp_path: Path) -> None:
    _ = catalog_at(tmp_path, 3)
    catalog = read_catalog(tmp_path)
    assert [row.issue_id for row in fair_locator_queue(catalog, frozenset(), ())] == sorted(
        row.issue_id for row in catalog.rows
    )
    resolved = frozenset({catalog.rows[0].issue_id})
    queue = fair_locator_queue(catalog, resolved, ())
    assert catalog.rows[0].issue_id not in {row.issue_id for row in queue}


def test_storage_refuses_mismatched_immutable_bytes(tmp_path: Path) -> None:
    _ = publish_metadata(tmp_path, "a.json", b"one")
    assert publish_metadata(tmp_path, "a.json", b"one").read_bytes() == b"one"
    with pytest.raises(AcquisitionError, match="disagrees"):
        _ = publish_metadata(tmp_path, "a.json", b"two")
    with pytest.raises(AcquisitionError, match="single path"):
        _ = publish_metadata(tmp_path, "../a.json", b"one")
    with pytest.raises(AcquisitionError, match="exceeds"):
        _ = read_metadata(tmp_path / "a.json", 1)
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "a.json")
    with pytest.raises(OSError, match="symbolic|Too many|loop"):
        _ = read_metadata(link)


def test_import_requires_a_matching_catalog_binding(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    _ = catalog_at(tmp_path, 1)
    archive.routes["/robots.txt"] = Route(404, b"")
    archive.routes[LINKSET.format(item=item(1))] = Route(
        200, linkset(1, published(1)), (("Content-Type", "application/json"),)
    )
    _, reader = run(archive, tmp_path)
    snapshots = sorted((tmp_path / "output/data/locator-snapshots").glob("*.json"))
    snapshot = SignpostingSnapshot.model_validate_json(snapshots[0].read_text())
    stale = snapshot.model_copy(update={"catalog_sha256": "0" * 64})
    with pytest.raises(AcquisitionError, match="different current catalog"):
        _ = import_signposting_snapshot(tmp_path, stale)
    elsewhere = f"https://calhoun.nps.edu/server/signposting/linksets/{UUID(int=999)}/json"
    outside = snapshot.model_copy(update={"request_url": elsewhere, "final_url": elsewhere})
    with pytest.raises(AcquisitionError, match="outside"):
        _ = import_signposting_snapshot(tmp_path, outside)
    assert reader.robots_sha256 == snapshot.robots_sha256
    # Importing the identical retained response again is idempotent.
    assert import_signposting_snapshot(tmp_path, snapshot).added is False


@pytest.mark.parametrize(
    "href",
    [
        "https://calhoun.nps.edu/bitstreams/not-a-uuid/download",
        "https://calhoun.nps.edu/other/path",
        "https://calhoun.nps.edu/bitstreams/00000000-0000-0000-0000-000000000001/download?x=1",
    ],
)
def test_unsupported_bitstream_routes_are_refused(href: str) -> None:
    with pytest.raises((AcquisitionError, ValueError)):
        _ = content_url(href)


def test_supported_bitstream_routes_normalize() -> None:
    expected = "https://calhoun.nps.edu/server/api/core/bitstreams/00000000-0000-0000-0000-000000000001/content"
    for href in (
        "https://calhoun.nps.edu/bitstreams/00000000-0000-0000-0000-000000000001/download",
        expected,
    ):
        assert content_url(href) == expected


def test_retained_handle_requires_a_resolved_event_and_exact_cite_as(
    archive: LoopbackArchive, tmp_path: Path
) -> None:
    from crosstalk.native_layers.handle_source import retained_handle

    _ = catalog_at(tmp_path, 3)
    archive.routes["/robots.txt"] = Route(404, b"")
    archive.routes[LINKSET.format(item=item(1))] = Route(
        200, linkset(1, published(1)), (("Content-Type", "application/json"),)
    )
    landing = f"https://calhoun.nps.edu/entities/publication/{item(2)}"
    two_handles = {
        "linkset": [
            {
                "anchor": landing,
                "item": [{"href": published(2), "type": "application/pdf"}],
                "cite-as": [
                    {"href": "https://hdl.handle.net/10945/2"},
                    {"href": "https://hdl.handle.net/10945/3"},
                ],
            }
        ]
    }
    archive.routes[LINKSET.format(item=item(2))] = Route(
        200, json.dumps(two_handles).encode(), (("Content-Type", "application/json"),)
    )
    _ = run(archive, tmp_path, limit=2)
    catalog = read_catalog(tmp_path)
    rows = {row.item_id: row for row in catalog.rows}
    evidence = retained_handle(tmp_path, rows[item(1)], catalog.sha256)
    assert evidence is not None
    assert evidence.handle_url == "https://hdl.handle.net/10945/1"
    assert evidence.provenance == "retained-exact-publication-signposting"
    assert evidence.publication_url == rows[item(1)].landing_url
    assert retained_handle(tmp_path, rows[item(2)], catalog.sha256) is None
    assert retained_handle(tmp_path, rows[item(3)], catalog.sha256) is None
    assert retained_handle(tmp_path, rows[item(1)], "0" * 64) is None
