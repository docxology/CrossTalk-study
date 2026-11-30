from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from crosstalk.holdings_reconcile import record_sha256
from crosstalk.holdings_records import HoldingsDecision, HoldingsError, InputBinding
from crosstalk.holdings_source import load_holdings, recheck_holdings_inputs
from tests.holdings.fixtures import fixture_project, rows, seal

if TYPE_CHECKING:
    from pathlib import Path


def test_review_witness_bytes_remain_bound_after_admission(tmp_path: Path) -> None:
    # Given a source-bound decision and an explicitly synthetic software witness file.
    fixture_project(tmp_path)
    original = load_holdings(tmp_path)
    relative = "data/manifest/fixture-witness.json"
    raw = b'{"kind":"software-fixture"}\n'
    _ = (tmp_path / relative).write_bytes(raw)
    decision = HoldingsDecision(
        assertion_id=original.assertions[0].assertion_id,
        catalog_issue_id=original.catalog[0].issue_id,
        assertion_sha256=record_sha256(original.assertions[0]),
        catalog_row_sha256=record_sha256(original.catalog[0]),
        relation="same-issue",
        reviewer="software fixture",
        rationale="Generated witness for the file-custody control",
        evidence_receipts=(InputBinding(path=relative, sha256=seal(raw)),),
    )
    rows(tmp_path / "data/manifest/historical-decisions.jsonl", (decision,))
    admitted = load_holdings(tmp_path)
    _ = (tmp_path / relative).write_bytes(b"changed\n")
    # When a consumer rechecks its independent review receipt.
    with pytest.raises(HoldingsError, match="changed"):
        recheck_holdings_inputs(tmp_path, admitted)
