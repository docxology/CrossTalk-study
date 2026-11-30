"""Exercise real HTTP status, streaming and policy behavior at a loopback server."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from crosstalk.acquisition_policy import RobotsPolicy
from crosstalk.archival_records import ArchivalError, archive_url
from tests.test_acquire_http import Route

from .fixtures import PDF_PATH, PDF_URL, reader_for

if TYPE_CHECKING:
    from tests.test_acquire_http import LoopbackArchive

pytest_plugins = ("tests.test_acquire_http",)


def test_404_html_means_missing_robots_policy(archive: LoopbackArchive) -> None:
    # Given a genuine404 HTML response, matching the existing production readers.
    archive.routes["/robots.txt"] = Route(404, b"<html>Not found</html>")
    with reader_for(archive) as reader:
        # When policy is observed through the actual HTTP adapter.
        policy = reader.policy()
    # Then absence permits the path, independent of the404 body's MIME/markup.
    assert policy.permits(PDF_URL)
    assert archive.paths == ["/robots.txt"]


def test_observed_policy_is_reused_without_request(archive: LoopbackArchive) -> None:
    # Given a successful actual policy observation in this same finite client.
    archive.routes["/robots.txt"] = Route(
        200, b"User-agent: *\nCrawl-delay: 12\nDisallow: /denied\n"
    )
    with reader_for(archive) as reader:
        first = reader.policy()
        # When a second policy lookup serves the same source host.
        second = reader.policy()
    # Then retained observed rules and pacing remain current without a redundant request.
    assert second is first
    assert second.delay == 12
    assert archive.paths == ["/robots.txt"]


@pytest.mark.parametrize(
    "route",
    [
        Route(200, b"<html>maintenance</html>"),
        Route(500, b"failed"),
        Route(301, b"", (("Location", "https://outside.invalid/robots.txt"),)),
        Route(200, b"\xff"),
        Route(200, b"x" * 1_000_001),
    ],
)
def test_unavailable_policy_never_requests_pdf(archive: LoopbackArchive, route: Route) -> None:
    # Given an unavailable, redirected, nonpolicy or oversized robots resource.
    archive.routes["/robots.txt"] = route
    with reader_for(archive) as reader, pytest.raises(ArchivalError):
        # When attempting an otherwise valid observed PDF locator.
        _ = reader.fetch(PDF_URL)
    # Then the forbidden follow-up and any redirected host are never requested.
    assert archive.paths == ["/robots.txt"]


def test_disallowed_archive_path_stops_before_pdf_request(archive: LoopbackArchive) -> None:
    # Given a real successful policy disallowing archive replay paths.
    archive.routes["/robots.txt"] = Route(200, b"User-agent: *\nDisallow: /web/\n")
    with reader_for(archive) as reader, pytest.raises(ArchivalError):
        # When evaluating a source-family URL.
        _ = reader.fetch(PDF_URL)
    # Then no issue bytes are requested.
    assert archive.paths == ["/robots.txt"]


@pytest.mark.parametrize(
    "route",
    [
        Route(302, b"", (("Location", "https://outside.invalid/file.pdf"),)),
        Route(200, b"oversized response"),
    ],
)
def test_redirect_and_streamed_byte_bound_fail_explicitly(
    archive: LoopbackArchive, route: Route
) -> None:
    # Given a cached actual policy and a real redirected or oversized response.
    archive.routes[PDF_PATH] = route
    with reader_for(archive) as reader:
        reader.policy_value = RobotsPolicy(())
        with pytest.raises(ArchivalError):
            # When the finite reader observes at most eight bytes.
            _ = reader.fetch(PDF_URL, maximum=8)
        evidence = reader.responses[0]
    # Then original response evidence remains bounded and no redirect is followed.
    assert len(evidence.raw) <= 8
    assert archive.paths == [PDF_PATH]


@pytest.mark.parametrize(
    "url",
    [
        "https://calhoun.nps.edu/file.pdf",
        "https://web.archive.org:443/robots.txt",
        "https://web.archive.org/web/20171218072610/https://outside.invalid/file.pdf",
        PDF_URL + "?bypass=1",
        PDF_URL + "#part",
    ],
)
def test_unreviewed_source_family_is_rejected(url: str) -> None:
    # Given a host, path, port or selector outside the reviewed acquisition family.
    # When crossing the typed URL boundary.
    with pytest.raises(ArchivalError):
        _ = archive_url(url)
    # Then refusal occurs before a client or socket is needed.
