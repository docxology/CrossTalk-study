"""Pure publisher record, bound and policy admission rules."""

from __future__ import annotations

import errno
from datetime import datetime

import pytest
from pydantic import ValidationError

from crosstalk.models import AcquisitionError, DownloadReceipt
from crosstalk.publisher_limits import validate_publisher_bounds
from crosstalk.publisher_policy import (
    classify_publisher_failure,
    parse_publisher_policy,
    storage_unavailable,
)
from crosstalk.publisher_records import (
    BIBLIOGRAPHY_PAGE,
    PUBLISHER_PAGE,
    PublisherDateClaim,
    PublisherSnapshot,
    require_publisher_pdf,
)
from tests.publisher.fixtures import PDF_ONE, snapshot_json


@pytest.mark.parametrize(
    "value",
    [
        "http://afscsoftware.dso.mil/crossTalkIssues/a.pdf",
        "https://example.org/crossTalkIssues/a.pdf",
        "https://afscsoftware.dso.mil/other/a.pdf",
        "https://afscsoftware.dso.mil/crossTalkIssues/a.pdf?x=1",
        "https://afscsoftware.dso.mil/crossTalkIssues/a.pdf#frag",
        " https://afscsoftware.dso.mil/crossTalkIssues/a.pdf",
    ],
)
def test_publisher_pdf_refuses_aliases(value: str) -> None:
    with pytest.raises(AcquisitionError):
        _ = require_publisher_pdf(value)


def test_publisher_pdf_admits_exact_locator() -> None:
    assert require_publisher_pdf(PDF_ONE) == PDF_ONE


@pytest.mark.parametrize(
    ("origin", "url", "ok"),
    [
        ("card-label", PUBLISHER_PAGE, True),
        ("card-label", BIBLIOGRAPHY_PAGE, False),
        ("bibliography-label", BIBLIOGRAPHY_PAGE, True),
        ("bibliography-label", PUBLISHER_PAGE, False),
        ("filename-label", PDF_ONE, True),
    ],
)
def test_date_claim_requires_matching_evidence(origin: str, url: str, *, ok: bool) -> None:
    arguments = {"origin": origin, "value": "label", "evidence_url": url}
    if ok:
        assert PublisherDateClaim.model_validate(arguments).origin == origin
    else:
        with pytest.raises((AcquisitionError, ValidationError)):
            _ = PublisherDateClaim.model_validate(arguments)


def test_snapshot_requires_timezone() -> None:
    naive = snapshot_json().replace("+00:00", "")
    with pytest.raises((AcquisitionError, ValidationError)):
        _ = PublisherSnapshot.model_validate_json(naive)
    assert isinstance(PublisherSnapshot.model_validate_json(snapshot_json()).observed_at, datetime)


@pytest.mark.parametrize(
    "bounds",
    [
        (1, float("inf"), 10.0, 1, 3),
        (1, 9.0, 10.0, 1, 3),
        (1, 10.0, 0.0, 1, 3),
        (1, 10.0, 241.0, 1, 3),
        (0, 10.0, 10.0, 1, 3),
        (2001, 10.0, 10.0, 1, 3),
        (1, 10.0, 10.0, 0, 3),
        (1, 10.0, 10.0, 11, 3),
        (1, 10.0, 10.0, 1, 0),
        (1, 10.0, 10.0, 1, 11),
    ],
)
def test_unbounded_publisher_configuration_is_refused(
    bounds: tuple[int, float, float, int, int],
) -> None:
    with pytest.raises(AcquisitionError):
        validate_publisher_bounds(*bounds)


def test_bounded_publisher_configuration_is_admitted() -> None:
    validate_publisher_bounds(None, 10.0, 240.0, 10, 10)


@pytest.mark.parametrize(
    ("code", "expected"),
    [(errno.ENOSPC, True), (errno.EIO, True), (errno.EROFS, True), (errno.ENOENT, False)],
)
def test_storage_failures_are_environmental(code: int, *, expected: bool) -> None:
    assert storage_unavailable(OSError(code, "x")) is expected


@pytest.mark.parametrize(
    ("state", "kind"),
    [
        ("none", "source"),
        ("source-failed", "source"),
        ("local-refusal", "source"),
        ("policy-unavailable", "environment"),
        ("network-unavailable", "environment"),
        ("storage-unavailable", "environment"),
        ("budget-exhausted", "environment"),
    ],
)
def test_failure_classification(state: str, kind: str) -> None:
    failed = DownloadReceipt(issue_id="a", pdf_url=PDF_ONE, status="failed", path="x", error="e")
    assert classify_publisher_failure(state, failed) == kind  # pyright: ignore[reportArgumentType]
    ok = DownloadReceipt(
        issue_id="a", pdf_url=PDF_ONE, status="verified", path="x", sha256="a" * 64, byte_count=1
    )
    assert classify_publisher_failure(state, ok) is None  # pyright: ignore[reportArgumentType]


def test_policy_parses_plain_robots() -> None:
    policy = parse_publisher_policy(b"User-agent: *\nDisallow: /private\n", "text/plain")
    assert not policy.permits("https://afscsoftware.dso.mil/private/x")
    assert parse_publisher_policy(b"", None).permits(PDF_ONE)


@pytest.mark.parametrize(
    ("body", "mime"),
    [
        (b"User-agent: *", "text/html"),
        (b"<html>login</html>", "text/plain"),
        (b"Disallow: /x\nnothing useful", "text/plain"),
    ],
)
def test_policy_refuses_non_robots_content(body: bytes, mime: str) -> None:
    with pytest.raises(AcquisitionError):
        _ = parse_publisher_policy(body, mime)
