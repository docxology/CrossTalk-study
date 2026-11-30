"""Two observed relations retain exact private queries without live-CDN or automatic requests."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

import pytest

from crosstalk.acquisition_policy import RobotsPolicy
from crosstalk.archival_cdn import effective_archive_url, resolve_publisher_cdn
from crosstalk.archival_records import ArchivalCandidate, ArchivalError
from crosstalk.archival_redirect import resolve_observed_redirect
from crosstalk.archival_store import download_archival_candidate, save_response
from tests.test_acquire_http import Route

from .fixtures import PDF_PATH, candidate_at, native_pdf, reader_for
from .test_redirect import TARGET_PATH, redirect_at

if TYPE_CHECKING:
    from pathlib import Path

    from tests.test_acquire_http import LoopbackArchive

pytest_plugins = ("tests.test_acquire_http",)
CDN_PUBLIC: Final = "https://web.archive.org/web/20180425151442/http://static1.1.sqspcdn.com/static/f/702523/9452203/1289968950407/200101-0-Issue.pdf"


def cdn_at(
    root: Path, archive: LoopbackArchive, target: str | None = None
) -> tuple[ArchivalCandidate, str]:
    """Retain both genuine302 responses before the separate CDN relation is admitted."""
    candidate, digest = redirect_at(root, archive)
    first = resolve_observed_redirect(root, candidate, digest)
    target = target if target is not None else CDN_PUBLIC + "?" + urlencode({"token": uuid4().hex})
    archive.routes[TARGET_PATH] = Route(302, b"", (("Location", target),))
    with reader_for(archive) as reader:
        reader.policy_value = RobotsPolicy(())
        result = download_archival_candidate(root, first, reader)
        assert result.stage == "failed"
        digest = save_response(root, reader.responses[0])
    return first, digest


def test_two_bound_relations_fetch_exact_archived_cdn_resource(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given two actual redirects from publisher anchor to replay snapshot to archived CDN.
    first, digest = cdn_at(tmp_path, archive)
    resolved = resolve_publisher_cdn(tmp_path, first, digest)
    target = effective_archive_url(tmp_path, resolved)
    parsed = urlsplit(target)
    final_path = parsed.path + "?" + parsed.query
    archive.routes[final_path] = Route(200, native_pdf())
    with reader_for(archive) as reader:
        reader.policy_value = RobotsPolicy(())
        # When explicitly requesting the exact retained CDN Location under fresh client policy.
        result = download_archival_candidate(tmp_path, resolved, reader)
    # Then both source relations remain, and the private query is not repeated in public metadata.
    assert result.stage == "published"
    assert resolved.publisher_cdn_witness is not None
    assert resolved.publisher_cdn_witness.public_target_url == CDN_PUBLIC
    assert archive.paths == [PDF_PATH, TARGET_PATH, final_path]


@pytest.mark.parametrize(
    "target",
    [
        CDN_PUBLIC.replace("200101-0-Issue", "200102-0-Issue"),
        CDN_PUBLIC.replace("702523", "999999"),
        "https://static1.1.sqspcdn.com/static/f/702523/9452203/1289968950407/200101-0-Issue.pdf",
        CDN_PUBLIC + "?unreviewed=value",
    ],
)
def test_unreviewed_cdn_relation_is_rejected(
    tmp_path: Path, archive: LoopbackArchive, target: str
) -> None:
    # Given an actual Location with wrong issue/account, live CDN host or unexpected query field.
    first, digest = cdn_at(tmp_path, archive, target)
    # When applying only the separately approved publisher/CDN relation.
    with pytest.raises(ArchivalError):
        _ = resolve_publisher_cdn(tmp_path, first, digest)
    # Then no unsupported target is requested.
    assert archive.paths == [PDF_PATH, TARGET_PATH]


def test_cdn_admission_requires_first_hop_source_witness(tmp_path: Path) -> None:
    # Given an original publisher candidate with no admitted snapshot redirect.
    candidate = candidate_at(tmp_path)
    # When attempting to attach a CDN relation without its source chain.
    with pytest.raises(ArchivalError):
        _ = resolve_publisher_cdn(tmp_path, candidate, "a" * 64)
    # Then a raw receipt identifier cannot skip a required source relationship.


def test_third_redirect_is_retained_without_following(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given two admitted relations but another redirect at the final archived resource.
    first, digest = cdn_at(tmp_path, archive, CDN_PUBLIC)
    resolved = resolve_publisher_cdn(tmp_path, first, digest)
    final_path = urlsplit(effective_archive_url(tmp_path, resolved)).path
    archive.routes[final_path] = Route(
        302, b"", (("Location", CDN_PUBLIC.replace("20180425151442", "20190525151442")),)
    )
    with reader_for(archive) as reader:
        reader.policy_value = RobotsPolicy(())
        # When making the single explicit final-resource request.
        result = download_archival_candidate(tmp_path, resolved, reader)
    # Then the third hop stays a failed observation, with no fourth request.
    assert result.stage == "failed"
    assert archive.paths == [PDF_PATH, TARGET_PATH, final_path]


def test_changed_cdn_witness_refuses_before_request(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given a resolved relation whose exact target digest is independently changed.
    first, digest = cdn_at(tmp_path, archive)
    resolved = resolve_publisher_cdn(tmp_path, first, digest)
    assert resolved.publisher_cdn_witness is not None
    changed = resolved.publisher_cdn_witness.model_copy(update={"target_url_sha256": "a" * 64})
    candidate = resolved.model_copy(update={"publisher_cdn_witness": changed})
    with reader_for(archive) as reader, pytest.raises(ArchivalError):
        # When actual candidate and response bytes are re-admitted before download.
        _ = download_archival_candidate(tmp_path, candidate, reader)
    # Then unrelated witness metadata cannot authorize a new request.
    assert archive.paths == [PDF_PATH, TARGET_PATH]


def test_existing_cdn_relation_cannot_be_extended(tmp_path: Path, archive: LoopbackArchive) -> None:
    # Given a candidate already bound through both approved relations.
    first, digest = cdn_at(tmp_path, archive)
    resolved = resolve_publisher_cdn(tmp_path, first, digest)
    # When a caller tries to append another CDN redirect.
    with pytest.raises(ArchivalError):
        _ = resolve_publisher_cdn(tmp_path, resolved, digest)
    # Then no unbounded redirect chain can form.
    assert archive.paths == [PDF_PATH, TARGET_PATH]
