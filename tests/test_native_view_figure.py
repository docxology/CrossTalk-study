"""Actual native producers exercise conditional intervals, unavailable points and SVG custody."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from crosstalk.dossier_figures import SVG_NAMESPACE, parse_static_svg
from crosstalk.dossier_native_layers import current_native_layer_appendix
from crosstalk.models import AcquisitionError
from crosstalk.native_layer_read import current_native_layer_report
from crosstalk.native_view_figure import NativeFigureProof, native_view_svg
from crosstalk.native_view_store import publish_native_view

from .native_figure_fixtures import chart_source

if TYPE_CHECKING:
    from pathlib import Path

PROOF = NativeFigureProof(
    native_report_sha256="a" * 64,
    implementation_sha256="b" * 64,
    settings_sha256="c" * 64,
    input_bindings_sha256="d" * 64,
)


def test_five_real_sources_show_intervals_and_each_marks_actual_eligible_n(tmp_path: Path) -> None:
    # Given five distinct generated source PDFs and the real native resampling producer.
    run = chart_source(
        tmp_path, tuple("may " * index + "software should test" for index in range(5))
    )
    # When drawing all seven actual declared views with their own eligibility.
    root = parse_static_svg(native_view_svg(run, PROOF).encode())
    points = root.findall(f"{SVG_NAMESPACE}circle")
    intervals = [node for node in root if node.get("data-role") == "diagnostic-interval"]
    # Then no line joins across views, and every available point retains its exact n and status.
    assert len(run.variants) == 7
    assert len(points) == len(intervals) == 16
    assert tuple(len(view.cohort.eligible_complete_nonzero_issue_ids) for view in run.variants) == (
        5,
        5,
        0,
        0,
        0,
        5,
        5,
    )
    assert all(node.get("data-eligible-n") == "5" for node in points)
    assert all(node.get("data-status") == "available-diagnostic" for node in points)
    assert root.get("data-native-report-sha256") == PROOF.native_report_sha256
    assert "No paired difference" in " ".join(root.itertext())
    metadata = root.find(f"{SVG_NAMESPACE}metadata")
    assert metadata is not None
    assert NativeFigureProof.model_validate_json(metadata.text or "") == PROOF


def test_single_real_source_keeps_below_gate_points_without_bars(tmp_path: Path) -> None:
    # Given a real one-source software control with positive native-token denominators.
    run = chart_source(tmp_path, ("Software may test systems.",))
    # When the actual whole-issue minimum cannot be reached.
    root = parse_static_svg(native_view_svg(run, PROOF).encode())
    points = [node for node in root if node.get("data-status") == "below-resampling-gate"]
    # Then square points survive, with one eligible source and no invented intervals.
    assert len(points) == 16
    assert all(node.tag == SVG_NAMESPACE + "rect" for node in points)
    assert all(node.get("data-eligible-n") == "1" for node in points)
    assert not any(node.get("data-role") == "diagnostic-interval" for node in root)


def test_native_zero_control_has_undefined_points_not_observed_zero_rates(tmp_path: Path) -> None:
    # Given a generated image-only source, without even a native repository wrapper.
    run = chart_source(tmp_path, ("",), repository_wrapper=False)
    # When all seven views have undefined native-token rate denominators.
    root = parse_static_svg(native_view_svg(run, PROOF).encode())
    unavailable = [node for node in root if node.get("data-status") == "no-eligible-data"]
    # Then undefined points remain NA with n=0, rather than plotted observations at zero.
    assert len(unavailable) == 28
    assert all(node.tag == SVG_NAMESPACE + "text" and node.text == "NA" for node in unavailable)
    assert all(node.get("data-eligible-n") == "0" for node in unavailable)
    assert not any(node.get("data-role") == "diagnostic-interval" for node in root)


def test_current_native_figure_is_immutable_and_dossier_binds_derived_bytes(tmp_path: Path) -> None:
    # Given a current real native report, its sealed source inputs and a held guarded reader.
    _ = chart_source(tmp_path, ("Software may test systems.",))
    with current_native_layer_report(tmp_path) as current:
        first = publish_native_view(tmp_path, current)
    path = tmp_path / first.path
    version = path.stat().st_mtime_ns
    original = path.read_bytes()
    # When adopting the same observation again into the dossier.
    appendix = current_native_layer_appendix(tmp_path)
    # Then the vector plate and complete source provenance are retained without rewriting it.
    assert appendix.figures == (first,)
    assert path.read_bytes() == original
    assert path.stat().st_mtime_ns == version
    assert any(row.path == first.path and row.sha256 == first.sha256 for row in appendix.bindings)
    _ = path.write_bytes(original + b"\n")
    with (
        current_native_layer_report(tmp_path) as current,
        pytest.raises(AcquisitionError, match="size bound"),
    ):
        _ = publish_native_view(tmp_path, current)
    assert path.read_bytes() == original + b"\n"


def test_chart_refuses_missing_view_or_conflicting_resampling_settings(tmp_path: Path) -> None:
    # Given an actual native run and a contradictory caller projection.
    run = chart_source(tmp_path, ("Software may test systems.",))
    with pytest.raises(AcquisitionError, match="one to twelve"):
        _ = native_view_svg(run.model_copy(update={"variants": ()}), PROOF)
    settings = run.settings.model_copy(
        update={"bootstrap": run.settings.bootstrap.model_copy(update={"seed": 999})}
    )
    # When settings and per-view interval settings differ, no shared-confidence figure is emitted.
    with pytest.raises(AcquisitionError, match="resampling settings differ"):
        _ = native_view_svg(run.model_copy(update={"settings": settings}), PROOF)
