"""Curated case ledgers admitted against generated native extraction and PDF geometry."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING

import pytest

from crosstalk.case_files import parse_ledger, read_bytes
from crosstalk.case_records import CaseError, ValidatedCases
from crosstalk.case_validation import recheck_cases, validate_case_ledger
from crosstalk.extract import extract_corpus
from crosstalk.records import PageRecord
from tests.pipeline.fixtures import build_corpus

if TYPE_CHECKING:
    from pathlib import Path


def page_evidence(root: Path, issue_id: str, index: int, key: str) -> dict[str, object]:
    artifact = root / f"data/processed/pages/{issue_id}.jsonl"
    raw = artifact.read_bytes()
    page = PageRecord.model_validate_json(raw.splitlines()[index])
    manifest = [
        json.loads(line) for line in (root / "data/manifest/issues.jsonl").read_text().splitlines()
    ]
    issue = next(row for row in manifest if row["issue_id"] == issue_id)
    return {
        "key": key,
        "issue_id": issue_id,
        "catalog_title": issue["title"],
        "source_url": issue["landing_url"],
        "source_pdf_sha256": page.source_sha256,
        "page_index": index,
        "reviewed_native_artifact_sha256": hashlib.sha256(raw).hexdigest(),
        "reviewed_extractor_version": page.extractor_version,
        "page_text_sha256": hashlib.sha256(page.text.encode()).hexdigest(),
        "width": page.width,
        "height": page.height,
        "printed_folio": None,
        "region_roles": ["running head"],
        "inspection": "native-text-only",
        "review_render_sha256": None,
    }


def write_ledger(root: Path, evidence: list[dict[str, object]]) -> Path:
    ledger = {
        "schema_version": 1,
        "review_process": "Generated software fixture review",
        "selection": "Generated pages",
        "reviewed_at": "2026-11-05",
        "admission_rule": "Exact PDF, page text and geometry identities",
        "evidence": evidence,
        "claims": [
            {
                "key": "claim-one",
                "evidence_keys": [row["key"] for row in evidence],
                "statement": "Generated statement about a software fixture page.",
                "claim_kind": "source-observation-and-method-implication",
                "scope": "Generated fixture only",
            }
        ],
    }
    path = root / "ledger.json"
    _ = path.write_text(json.dumps(ledger), encoding="utf-8")
    return path


@pytest.fixture
def corpus(tmp_path: Path) -> tuple[Path, str]:
    root = build_corpus(tmp_path)
    _ = extract_corpus(root)
    issue_id = json.loads((root / "data/manifest/issues.jsonl").read_text().splitlines()[0])[
        "issue_id"
    ]
    return root, issue_id


def test_ledger_is_admitted_against_current_sources(corpus: tuple[Path, str]) -> None:
    root, issue_id = corpus
    ledger = write_ledger(
        root,
        [
            page_evidence(root, issue_id, 0, "page-zero"),
            page_evidence(root, issue_id, 2, "page-two"),
        ],
    )
    result = validate_case_ledger(root, ledger)
    assert isinstance(result, ValidatedCases)
    assert [row.compatibility for row in result.evidence] == ["exact-reviewed-native-artifact"] * 2
    paths = [binding.path for binding in result.native_bindings]
    assert "data/manifest/issues.jsonl" in paths
    assert f"data/raw/pdf/{issue_id}.pdf" in paths
    assert result.human_review_verified is None
    recheck_cases(root, result)
    pages = root / f"data/processed/pages/{issue_id}.jsonl"
    _ = pages.write_bytes(pages.read_bytes() + b"\n")
    with pytest.raises(CaseError, match="changed"):
        recheck_cases(root, result)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("page_text_sha256", "0" * 64, "changed"),
        ("width", 301.0, "changed"),
        ("source_pdf_sha256", "0" * 64, "unavailable"),
        ("catalog_title", "A different catalog title", "differs from current manifest"),
        ("page_index", 40, "unavailable"),
    ],
)
def test_changed_review_identity_is_refused(
    corpus: tuple[Path, str], field: str, value: object, message: str
) -> None:
    root, issue_id = corpus
    evidence = page_evidence(root, issue_id, 1, "page-one")
    evidence[field] = value
    with pytest.raises(CaseError, match=message):
        _ = validate_case_ledger(root, write_ledger(root, [evidence]))


def test_older_native_version_needs_the_explicit_content_rule(corpus: tuple[Path, str]) -> None:
    root, issue_id = corpus
    evidence = page_evidence(root, issue_id, 1, "page-one")
    evidence["reviewed_native_artifact_sha256"] = "0" * 64
    with pytest.raises(CaseError, match="outside the explicit"):
        _ = validate_case_ledger(root, write_ledger(root, [evidence]))
    evidence["reviewed_extractor_version"] = "2"
    result = validate_case_ledger(root, write_ledger(root, [evidence]))
    assert result.evidence[0].compatibility == "native-text-geometry-v2-to-v3"


def test_unknown_issue_and_duplicate_keys_are_refused(corpus: tuple[Path, str]) -> None:
    root, issue_id = corpus
    evidence = page_evidence(root, issue_id, 1, "page-one")
    stranger = {**evidence, "issue_id": "ct-00000000-0000-0000-0000-0000000000ff"}
    stranger["source_url"] = (
        "https://calhoun.nps.edu/entities/publication/00000000-0000-0000-0000-0000000000ff"
    )
    with pytest.raises(CaseError, match="differs from current manifest"):
        _ = validate_case_ledger(root, write_ledger(root, [stranger]))
    duplicate = b'{"schema_version": 1, "schema_version": 1}'
    with pytest.raises(CaseError, match="duplicate JSON key"):
        _ = parse_ledger(duplicate)
    with pytest.raises(CaseError, match="object"):
        _ = parse_ledger(b"null")


def test_case_reads_are_bounded_and_ordinary(tmp_path: Path) -> None:
    target = tmp_path / "file.bin"
    _ = target.write_bytes(b"1234")
    with pytest.raises(CaseError, match="nonregular"):
        _ = read_bytes(target, 2)
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(CaseError, match="ordinary absolute"):
        _ = read_bytes(link)
    with pytest.raises(CaseError, match="ordinary absolute"):
        _ = read_bytes(tmp_path.relative_to(tmp_path) / "file.bin")
