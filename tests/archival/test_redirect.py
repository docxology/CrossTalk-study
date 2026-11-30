"""Record-bound one-hop resolution uses genuine HTTP redirects and retained ordinary files."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

import pytest

from crosstalk.acquisition_policy import RobotsPolicy
from crosstalk.archival_records import ArchivalCandidate, ArchivalError
from crosstalk.archival_redirect import resolve_observed_redirect
from crosstalk.archival_store import download_archival_candidate, save_response
from tests.test_acquire_http import Route

from .fixtures import PDF_PATH, PDF_URL, candidate_at, native_pdf, reader_for

if TYPE_CHECKING:
    from pathlib import Path

    from tests.test_acquire_http import LoopbackArchive

pytest_plugins = ("tests.test_acquire_http",)
TARGET: Final = PDF_URL.replace("20171218072610", "20180425151442")
TARGET_PATH: Final = PDF_PATH.replace("20171218072610", "20180425151442")


def redirect_at(
    root: Path, archive: LoopbackArchive, target: str = TARGET
) -> tuple[ArchivalCandidate, str]:
    """Retain a genuine original-resource302 before the one-hop policy can inspect its Location."""
    candidate = candidate_at(root)
    archive.routes[PDF_PATH] = Route(302, b"", (("Location", target),))
    with reader_for(archive) as reader:
        reader.policy_value = RobotsPolicy(())
        failed = download_archival_candidate(root, candidate, reader)
        assert failed.stage == "failed"
        digest = save_response(root, reader.responses[0])
    return candidate, digest


def test_same_original_resource_redirect_downloads_exact_observed_target(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given a retained actual302 and its same-original-resource Location.
    candidate, digest = redirect_at(tmp_path, archive)
    reviewed = resolve_observed_redirect(tmp_path, candidate, digest)
    archive.routes[TARGET_PATH] = Route(200, native_pdf())
    with reader_for(archive) as reader:
        reader.policy_value = RobotsPolicy(())
        # When explicitly requesting the independently reconstructed one-hop target.
        result = download_archival_candidate(tmp_path, reviewed, reader)
    # Then only the two explicit URLs were requested, with original href and witness retained.
    assert result.stage == "published"
    assert reviewed.href == candidate.href
    assert archive.paths == [PDF_PATH, TARGET_PATH]


@pytest.mark.parametrize(
    "target",
    [
        TARGET.replace("200101-0-Issue", "200102-0-Issue"),
        "https://outside.invalid/file.pdf",
        PDF_URL,
    ],
)
def test_changed_original_host_or_resource_is_refused(
    tmp_path: Path, archive: LoopbackArchive, target: str
) -> None:
    # Given an actual redirect that changes the original resource, widens the host or loops.
    candidate, digest = redirect_at(tmp_path, archive, target)
    # When applying the explicit Root-reviewed equivalence rule.
    with pytest.raises(ArchivalError):
        _ = resolve_observed_redirect(tmp_path, candidate, digest)
    # Then the unsupported target has never been requested.
    assert archive.paths == [PDF_PATH]


def test_second_redirect_is_not_automatically_followed(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given one admitted hop whose actual target responds with another302.
    candidate, digest = redirect_at(tmp_path, archive)
    reviewed = resolve_observed_redirect(tmp_path, candidate, digest)
    archive.routes[TARGET_PATH] = Route(
        302, b"", (("Location", TARGET.replace("20180425151442", "20190525151442")),)
    )
    with reader_for(archive) as reader:
        reader.policy_value = RobotsPolicy(())
        # When retrieving the one-hop target with automatic redirects disabled.
        result = download_archival_candidate(tmp_path, reviewed, reader)
    # Then the second redirect is retained as a failure and no third URL is requested.
    assert result.stage == "failed"
    assert archive.paths == [PDF_PATH, TARGET_PATH]


def test_resolver_refuses_an_already_resolved_candidate(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given a candidate already bound to its one allowed response witness.
    candidate, digest = redirect_at(tmp_path, archive)
    reviewed = resolve_observed_redirect(tmp_path, candidate, digest)
    # When trying to turn it into a redirect chain.
    with pytest.raises(ArchivalError):
        _ = resolve_observed_redirect(tmp_path, reviewed, digest)
    # Then no extra request or inferred replay timestamp is allowed.
    assert archive.paths == [PDF_PATH]


def test_changed_candidate_invalidates_retained_redirect_authority(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given a resolved candidate then independently changed assertion identity.
    candidate, digest = redirect_at(tmp_path, archive)
    reviewed = resolve_observed_redirect(tmp_path, candidate, digest)
    altered = reviewed.model_copy(update={"source_assertion_sha256": "a" * 64})
    with reader_for(archive) as reader, pytest.raises(ArchivalError):
        # When download admission rechecks the original candidate SHA.
        _ = download_archival_candidate(tmp_path, altered, reader)
    # Then a valid redirect response cannot authorize a different source candidate.
    assert archive.paths == [PDF_PATH]


def test_changed_retained_redirect_receipt_refuses_target_request(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given a real redirect witness whose immutable response bytes were then changed.
    candidate, digest = redirect_at(tmp_path, archive)
    reviewed = resolve_observed_redirect(tmp_path, candidate, digest)
    path = tmp_path / f"output/data/archival/responses/{digest}.json"
    _ = path.write_bytes(b"{}")
    with reader_for(archive) as reader, pytest.raises(ArchivalError):
        # When the source relation is independently admitted immediately before retrieval.
        _ = download_archival_candidate(tmp_path, reviewed, reader)
    # Then stale redirect evidence cannot trigger a target request.
    assert archive.paths == [PDF_PATH]
