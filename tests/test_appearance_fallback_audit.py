"""Portable strict-plus-fallback appearance coverage over generated, reconciled tables."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from statistics import median
from typing import TYPE_CHECKING

import pytest

from crosstalk.appearance_fallback_audit import (
    CONTROLS,
    FALLBACK,
    AppearanceProjectionError,
    validate_coverage,
)

if TYPE_CHECKING:
    from collections.abc import Callable

GRID = 2
METRIC = "nonwhite_fraction"


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def table(rows: list[dict[str, str]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def ledger_row(page: int, family: str, status: str) -> dict[str, str]:
    return {
        "pdf_sha256": f"{page:064x}",
        "page_index_zero_based": "0",
        "family": family,
        "issue_id": f"issue-{page}",
        "appearance_status": status,
        "appearance_refusal_reason": "policy bound" if status == "policy-refused" else "",
        "width_points": "100",
        "height_points": "80",
    }


def measurement(
    ledger: dict[str, str], dark: float, *, errors: int = 0, **extra: str
) -> dict[str, str]:
    row = {
        "pdf_sha256": ledger["pdf_sha256"],
        "page_index_zero_based": ledger["page_index_zero_based"],
        "family": ledger["family"],
        "issue_id": ledger["issue_id"],
        "strict_appearance_status": ledger["appearance_status"],
        "strict_appearance_refusal_reason": ledger["appearance_refusal_reason"],
        "width": "100",
        "height": "80",
        "pixels": "8000",
        METRIC: repr(dark),
        "render_rgb_sha256": "a" * 64,
        "grayscale_entropy_bits": "3.5",
        "mean_red": "200",
        "mean_green": "201",
        "mean_blue": "202",
        "renderer_error_or_unclassified_lines": str(errors),
        "renderer_stderr_lines": str(errors + 1),
        "fallback_appearance_status": "rendered-with-errors" if errors else "measured",
    }
    row.update({f"grid_row_{r}_column_{c}": repr(dark) for r in range(GRID) for c in range(GRID)})
    row.update(extra)
    return row


def summary(deltas: list[float]) -> dict[str, float]:
    absolute = sorted(abs(value) for value in deltas)
    return {
        "median_signed_delta": median(deltas),
        "median_absolute_delta": median(absolute),
        "p90_absolute_delta_nearest_rank": absolute[math.ceil(0.9 * len(absolute)) - 1],
        "maximum_absolute_delta": absolute[-1],
    }


def build() -> tuple[bytes, bytes, bytes, dict[str, object]]:
    pages = [
        ledger_row(1, "alpha", "measured"),
        ledger_row(2, "alpha", "measured"),
        ledger_row(3, "beta", "measured"),
        ledger_row(4, "alpha", "policy-refused"),
        ledger_row(5, "beta", "policy-refused"),
        ledger_row(6, "beta", "policy-refused"),
    ]
    fallback = [
        measurement(pages[3], 0.25),
        measurement(pages[4], 0.5),
        measurement(pages[5], 0.5, errors=2),
    ]
    controls = [
        measurement(
            pages[0], 0.5, strict_width="100", strict_height="80", **{f"strict_{METRIC}": "0.4"}
        ),
        measurement(
            pages[1], 0.5, strict_width="100", strict_height="80", **{f"strict_{METRIC}": "0.7"}
        ),
        measurement(
            pages[2], 0.5, strict_width="101", strict_height="80", **{f"strict_{METRIC}": "0.5"}
        ),
    ]
    for row, family in zip(controls, ("alpha", "alpha", "beta"), strict=True):
        assert row["family"] == family
    deltas = {"alpha": [0.5 - 0.4, 0.5 - 0.7], "beta": [0.5 - 0.5]}
    ledger_raw, fallback_raw, control_raw = table(pages), table(fallback), table(controls)
    report: dict[str, object] = {
        "schema": 1,
        "source_page_ledger_sha256": digest(ledger_raw),
        "outputs": {FALLBACK: digest(fallback_raw), CONTROLS: digest(control_raw)},
        "renderer": {"grid_side": GRID},
        "controls": {
            "count": 3,
            "count_by_family": {"alpha": 2, "beta": 1},
            "same_dimensions": 2,
            "delta_summaries": {METRIC: summary([0.5 - 0.4, 0.5 - 0.7, 0.5 - 0.5])},
            "delta_summaries_by_family": {
                family: {METRIC: summary(values)} for family, values in deltas.items()
            },
        },
        "coverage": {
            "retained_pages": 6,
            "strict_measured_pages": 3,
            "strict_refused_pages": 3,
            "fallback_rendered_pages": 3,
            "fallback_measured_pages": 2,
            "any_whole_page_appearance_measured": 5,
        },
    }
    return ledger_raw, fallback_raw, control_raw, report


def validate(report: dict[str, object], raws: tuple[bytes, bytes, bytes]) -> object:
    return validate_coverage(*raws, json.dumps(report).encode())


def test_reconciled_tables_report_family_coverage() -> None:
    ledger, fallback, controls, report = build()
    audit = validate(report, (ledger, fallback, controls))
    assert audit.unresolved_pages == 1  # type: ignore[attr-defined]
    assert audit.control_count == 3  # type: ignore[attr-defined]
    alpha = audit.coverage_by_family["alpha"]  # type: ignore[attr-defined]
    assert (alpha.retained_pages, alpha.strict_measured, alpha.fallback_measured) == (3, 2, 1)
    beta = audit.coverage_by_family["beta"]  # type: ignore[attr-defined]
    assert (beta.combined_measured, beta.retained_pages) == (2, 3)


def raws_with(index: int, change: Callable[[list[dict[str, str]]], None]) -> tuple[bytes, ...]:
    originals = build()[:3]
    rows = list(csv.DictReader(io.StringIO(originals[index].decode(), newline="")))
    change(rows)
    return tuple(table(rows) if i == index else raw for i, raw in enumerate(originals))


def refresh(report: dict[str, object], raws: tuple[bytes, ...]) -> None:
    report["source_page_ledger_sha256"] = digest(raws[0])
    report["outputs"] = {FALLBACK: digest(raws[1]), CONTROLS: digest(raws[2])}


def refuse(report: dict[str, object], raws: tuple[bytes, ...], message: str) -> None:
    refresh(report, raws)
    with pytest.raises(AppearanceProjectionError, match=message):
        _ = validate(report, raws)  # type: ignore[arg-type]


def test_digest_mismatch_is_refused() -> None:
    ledger, fallback, controls, report = build()
    with pytest.raises(AppearanceProjectionError, match="digest mismatch"):
        _ = validate(report, (ledger + b"\n", fallback, controls))


def test_invalid_physical_keys_are_refused() -> None:
    _, _, _, report = build()
    refuse(report, raws_with(0, lambda rows: rows.append(dict(rows[0]))), "duplicate physical")
    _, _, _, report = build()
    refuse(
        report,
        raws_with(0, lambda rows: rows[0].update(pdf_sha256="zz")),
        "Invalid or duplicate",
    )


def test_fallback_and_control_selection_must_match_strict_status() -> None:
    _, _, _, report = build()
    refuse(report, raws_with(1, lambda rows: rows.pop()), "keys disagree")
    _, _, _, report = build()
    refuse(
        report,
        raws_with(1, lambda rows: rows[0].update(strict_appearance_status="measured")),
        "source identity",
    )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("pixels", "7999", "physical or numeric bounds"),
        ("width", "5000", "physical or numeric bounds"),
        ("nonwhite_fraction", "1.5", "physical or numeric bounds"),
        ("render_rgb_sha256", "bad", "physical or numeric bounds"),
        ("mean_red", "300", "physical or numeric bounds"),
        ("grid_row_0_column_0", "0.9", "does not reconstruct"),
        ("grid_row_0_column_1", "-0.5", "Invalid spatial|does not reconstruct"),
        ("renderer_error_or_unclassified_lines", "9", "diagnostic counts"),
        ("fallback_appearance_status", "rendered-with-errors", "diagnostic policy"),
    ],
)
def test_fallback_measurements_must_satisfy_physical_and_diagnostic_policy(
    field: str, value: str, message: str
) -> None:
    _, _, _, report = build()
    refuse(report, raws_with(1, lambda rows: rows[0].update({field: value})), message)


def test_unsupported_grid_and_empty_controls_are_refused() -> None:
    ledger, fallback, controls, report = build()
    report["renderer"] = {"grid_side": 40}
    with pytest.raises(AppearanceProjectionError, match="grid"):
        _ = validate(report, (ledger, fallback, controls))
    _, _, _, report = build()
    only_ledger = table(
        [ledger_row(1, "alpha", "measured"), ledger_row(2, "alpha", "policy-refused")]
    )
    fallback_rows = table([measurement(ledger_row(2, "alpha", "policy-refused"), 0.5)])
    header_only = b"pdf_sha256,page_index_zero_based\n"
    report["source_page_ledger_sha256"] = digest(only_ledger)
    report["outputs"] = {FALLBACK: digest(fallback_rows), CONTROLS: digest(header_only)}
    with pytest.raises(AppearanceProjectionError, match="No strict renderer controls"):
        _ = validate(report, (only_ledger, fallback_rows, header_only))


def test_reported_counts_and_control_summaries_must_reconcile() -> None:
    ledger, fallback, controls, report = build()
    report["coverage"]["fallback_measured_pages"] = 3  # type: ignore[index]
    with pytest.raises(AppearanceProjectionError, match="counts do not reconcile"):
        _ = validate(report, (ledger, fallback, controls))
    _, _, _, report = build()
    report["controls"]["same_dimensions"] = 3  # type: ignore[index]
    with pytest.raises(AppearanceProjectionError, match="control count or dimensions"):
        _ = validate(report, (ledger, fallback, controls))
    _, _, _, report = build()
    report["controls"]["delta_summaries"][METRIC]["maximum_absolute_delta"] = 9.0  # type: ignore[index]
    with pytest.raises(AppearanceProjectionError, match="summaries do not reconcile"):
        _ = validate(report, (ledger, fallback, controls))


def test_malformed_tables_are_refused() -> None:
    ledger, fallback, controls, report = build()
    bad = b"a,a\n1,2\n"
    refuse(report, (bad, fallback, controls), "Invalid table header")
    _, _, _, report = build()
    short = ledger.decode().splitlines()
    short[1] = short[1] + ",extra"
    refuse(report, ("\n".join(short).encode() + b"\n", fallback, controls), "Incomplete table")
