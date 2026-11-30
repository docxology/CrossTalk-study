"""Real HTTP observations exercise explicit resource relations, loop detection and hop bounds."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import pytest

from crosstalk.acquisition_policy import RobotsPolicy
from crosstalk.archival_chain import effective_chain_url, resolve_chain_step
from crosstalk.archival_records import ArchivalError
from crosstalk.archival_store import download_archival_candidate, save_response
from tests.test_acquire_http import Route

from .fixtures import PDF_URL, candidate_at, native_pdf, reader_for
from .test_cdn import CDN_PUBLIC
from .test_redirect import TARGET

if TYPE_CHECKING:
    from pathlib import Path

    from tests.test_acquire_http import LoopbackArchive

pytest_plugins = ("tests.test_acquire_http",)


def request_path(url: str) -> str:
    """Mirror the actual server's exact request target, retaining query bytes."""
    parsed = urlsplit(url)
    return parsed.path + ("?" + parsed.query if parsed.query else "")


def observe_hop(root: Path, archive: LoopbackArchive, source: str, target: str) -> str:
    """Capture one genuine302 over native sockets without following its Location."""
    archive.routes[request_path(source)] = Route(302, b"", (("Location", target),))
    with reader_for(archive) as reader:
        reader.policy_value = RobotsPolicy(())
        with pytest.raises(ArchivalError):
            _ = reader.fetch(source)
        return save_response(root, reader.responses[0])


def test_publisher_cdn_and_cdn_retiming_chain_fetches_exact_final_uri(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given three actual redirects: publisher retiming, publisher/CDN and CDN retiming.
    candidate = candidate_at(tmp_path)
    targets = (TARGET, CDN_PUBLIC, CDN_PUBLIC.replace("20180425151442", "20180427003414"))
    current = PDF_URL
    for target in targets:
        digest = observe_hop(tmp_path, archive, current, target)
        candidate = resolve_chain_step(tmp_path, candidate, digest)
        current = target
    archive.routes[request_path(current)] = Route(200, native_pdf())
    with reader_for(archive) as reader:
        reader.policy_value = RobotsPolicy(())
        # When the admitted chain is independently reconstructed before final retrieval.
        result = download_archival_candidate(tmp_path, candidate, reader)
    # Then all observed relations remain distinct and no target was invented or skipped.
    assert result.stage == "published"
    assert tuple(hop.relation for hop in candidate.redirect_chain) == (
        "replay-retiming",
        "publisher-to-reviewed-cdn",
        "replay-retiming",
    )
    assert archive.paths == [request_path(url) for url in (PDF_URL, *targets)]


def test_redirect_loop_is_rejected_before_repeating_resource(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given an observed forward step then an actual Location back to its original URI.
    candidate = candidate_at(tmp_path)
    candidate = resolve_chain_step(
        tmp_path, candidate, observe_hop(tmp_path, archive, PDF_URL, TARGET)
    )
    digest = observe_hop(tmp_path, archive, TARGET, PDF_URL)
    # When admitting that second response as a new step.
    with pytest.raises(ArchivalError):
        _ = resolve_chain_step(tmp_path, candidate, digest)
    # Then the original URI is not requested a second time.
    assert archive.paths == [request_path(PDF_URL), request_path(TARGET)]


def test_seventh_observed_step_exceeds_fixed_chain_bound(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given six independently observed same-resource replay adjustments.
    candidate = candidate_at(tmp_path)
    current = PDF_URL
    for index in range(6):
        target = PDF_URL.replace("20171218072610", str(20180425151442 + index))
        candidate = resolve_chain_step(
            tmp_path, candidate, observe_hop(tmp_path, archive, current, target)
        )
        current = target
    digest = observe_hop(
        tmp_path, archive, current, PDF_URL.replace("20171218072610", "20190525151442")
    )
    # When trying to admit a seventh actual redirect.
    with pytest.raises(ArchivalError):
        _ = resolve_chain_step(tmp_path, candidate, digest)
    # Then the six-edge source object remains unchanged and cannot become unbounded.
    assert len(candidate.redirect_chain) == 6


@pytest.mark.parametrize(
    "target",
    [
        TARGET.replace("200101-0-Issue", "200102-0-Issue"),
        CDN_PUBLIC.replace("702523", "999999"),
        "https://outside.invalid/file.pdf",
    ],
)
def test_unreviewed_relation_refuses_observed_target(
    tmp_path: Path, archive: LoopbackArchive, target: str
) -> None:
    # Given an actual Location that changes issue, account or request host.
    candidate = candidate_at(tmp_path)
    digest = observe_hop(tmp_path, archive, PDF_URL, target)
    # When applying only the reviewed relation set.
    with pytest.raises(ArchivalError):
        _ = resolve_chain_step(tmp_path, candidate, digest)
    # Then no unsupported target is requested.
    assert archive.paths == [request_path(PDF_URL)]


def test_retiming_cannot_change_private_query(tmp_path: Path, archive: LoopbackArchive) -> None:
    # Given a valid publisher/CDN relation with a specific retained query value.
    candidate = candidate_at(tmp_path)
    initial = CDN_PUBLIC + "?token=first"
    candidate = resolve_chain_step(
        tmp_path, candidate, observe_hop(tmp_path, archive, PDF_URL, initial)
    )
    changed = initial.replace("20180425151442", "20180427003414").replace(
        "token=first", "token=second"
    )
    digest = observe_hop(tmp_path, archive, initial, changed)
    # When a replay adjustment also changes the private original resource query.
    with pytest.raises(ArchivalError):
        _ = resolve_chain_step(tmp_path, candidate, digest)
    # Then that unsupported change is not treated as an equivalent timestamp adjustment.
    assert len(archive.paths) == 2


def test_changed_chain_basis_refuses_before_request(
    tmp_path: Path, archive: LoopbackArchive
) -> None:
    # Given one valid edge whose independent source-candidate digest is subsequently changed.
    candidate = candidate_at(tmp_path)
    candidate = resolve_chain_step(
        tmp_path, candidate, observe_hop(tmp_path, archive, PDF_URL, TARGET)
    )
    edge = candidate.redirect_chain[0].model_copy(update={"candidate_basis_sha256": "a" * 64})
    altered = candidate.model_copy(update={"redirect_chain": (edge,)})
    # When the exact chain is reconstructed immediately before retrieval.
    with pytest.raises(ArchivalError):
        _ = effective_chain_url(tmp_path, altered, PDF_URL)
    # Then unrelated or stale identity evidence cannot authorize the target.
    assert len(archive.paths) == 1
