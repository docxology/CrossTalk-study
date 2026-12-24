"""The native manuscript projection over a generated software project."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

import pytest

from crosstalk.template_io import (
    digest,
    directory,
    immutable,
    project_path,
    read_file,
    selected,
    sha256,
)
from crosstalk.template_manifest import HEADER, parse_manifest, scalar
from crosstalk.template_projection import generate_projection
from crosstalk.template_records import (
    Binding,
    ManifestSelection,
    ProjectionError,
    ProjectionRequest,
    ScalarKind,
)
from scripts.z_generate_manuscript_variables import (
    RELEASE_KIT,
    RELEASE_KIT_SHA,
    RELEASE_MANIFEST,
    RELEASE_MANIFEST_SHA,
    ROOT,
)

from .template_fixtures import csv_bytes, project

if TYPE_CHECKING:
    from pathlib import Path


def test_release_pins_match_published_artifacts() -> None:
    assert sha256((ROOT / RELEASE_KIT).read_bytes()) == RELEASE_KIT_SHA
    assert sha256((ROOT / RELEASE_MANIFEST).read_bytes()) == RELEASE_MANIFEST_SHA


def test_projection_hydrates_publishes_and_replays(tmp_path: Path) -> None:
    fixture = project(tmp_path / "project")
    root = fixture.request.root
    run = generate_projection(fixture.request)
    assert run.inventory_rows == 2
    assert run.body_figures == 1
    hydrated = (root / "output/manuscript/00_abstract.md").read_text(encoding="utf-8")
    assert "Software fixture only." in hydrated
    assert "{{" not in hydrated
    variables = json.loads((root / "output/data/manuscript_variables.json").read_text())
    assert variables["CATALOG_ITEMS"] == "2"
    registry = json.loads((root / "output/figures/figure_registry.json").read_text())
    assert "fig:body_fixture" in registry
    assert any(row.path.startswith("output/reports/template-projection/") for row in run.outputs)
    # An identical replay publishes the same bytes and leaves no history behind.
    again = generate_projection(fixture.request)
    assert again.projection_sha256 == run.projection_sha256
    assert not (root / "output/template-history").exists()


def test_projection_changed_sources_preserve_previous_generation(tmp_path: Path) -> None:
    fixture = project(tmp_path / "project")
    root = fixture.request.root
    _ = generate_projection(fixture.request)
    source = root / "docs/manuscript/01_fixture.md"
    _ = source.write_text("# Fixture\n\nChanged {{CATALOG_ITEMS}} units.\n", encoding="utf-8")
    run = generate_projection(fixture.request)
    assert "Changed 2 units." in (root / "output/manuscript/01_fixture.md").read_text()
    archived = tuple((root / "output/template-history").glob("*/manuscript/01_fixture.md"))
    assert len(archived) == 1
    assert "Changed" not in archived[0].read_text()
    assert run.outputs


def test_projection_refuses_wrong_manifest_digest(tmp_path: Path) -> None:
    fixture = project(tmp_path / "project")
    wrong = ProjectionRequest(
        fixture.request.root,
        ManifestSelection(fixture.request.selection.path, digest("0" * 64)),
    )
    with pytest.raises(ProjectionError, match="independently supplied"):
        _ = generate_projection(wrong)


def test_projection_refuses_tampered_figure(tmp_path: Path) -> None:
    fixture = project(tmp_path / "project")
    figure = fixture.request.root / "output/figures/fixture-2.png"
    _ = figure.write_bytes(b"not the pinned bytes")
    with pytest.raises(ProjectionError, match="pinned SHA-256"):
        _ = generate_projection(fixture.request)


def test_projection_requires_manuscript_sources_and_static_preamble(tmp_path: Path) -> None:
    fixture = project(tmp_path / "project")
    root = fixture.request.root
    preamble = root / "docs/manuscript/preamble.md"
    _ = preamble.write_text("{{CATALOG_ITEMS}}", encoding="utf-8")
    with pytest.raises(ProjectionError, match="static"):
        _ = generate_projection(fixture.request)
    preamble.unlink()
    with pytest.raises(ProjectionError, match="absent"):
        _ = generate_projection(fixture.request)


def test_projection_archives_a_hand_edited_generation(tmp_path: Path) -> None:
    fixture = project(tmp_path / "project")
    root = fixture.request.root
    (root / "output/manuscript").mkdir(parents=True)
    _ = (root / "output/manuscript/stray.md").write_text("hand edit", encoding="utf-8")
    _ = generate_projection(fixture.request)
    archived = tuple((root / "output/template-history").glob("*/manuscript/stray.md"))
    assert [path.read_text(encoding="utf-8") for path in archived] == ["hand edit"]
    assert not (root / "output/manuscript/stray.md").exists()


def test_projection_refuses_nested_prior_generation(tmp_path: Path) -> None:
    fixture = project(tmp_path / "project")
    root = fixture.request.root
    (root / "output/manuscript/nested").mkdir(parents=True)
    with pytest.raises(ProjectionError, match="nested or special"):
        _ = generate_projection(fixture.request)


def test_projection_requires_physical_root(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    manifest = tmp_path / "m.csv"
    _ = manifest.write_bytes(b"")
    request = ProjectionRequest(link, ManifestSelection(manifest, digest("0" * 64)))
    with pytest.raises(ProjectionError, match="symlink"):
        _ = generate_projection(request)
    missing = ProjectionRequest(tmp_path / "gone", ManifestSelection(manifest, digest("0" * 64)))
    with pytest.raises(ProjectionError, match="unavailable"):
        _ = generate_projection(missing)


def rows_without(fixture_rows: tuple[tuple[str, ...], ...], kind: str) -> bytes:
    return csv_bytes(tuple(row for row in fixture_rows if row[0] != kind))


def test_manifest_parser_accepts_and_refuses(tmp_path: Path) -> None:
    fixture = project(tmp_path / "project")
    manifest = parse_manifest(csv_bytes(fixture.manifest_rows))
    assert len(manifest.graphical_abstracts) == 4
    assert manifest.inventory.key == "source_inventory"
    for kind in ("inventory", "receipt", "figure", "ga04"):
        with pytest.raises(ProjectionError):
            _ = parse_manifest(rows_without(fixture.manifest_rows, kind))
    with pytest.raises(ProjectionError, match="header"):
        _ = parse_manifest(csv_bytes((("bad",),)))
    with pytest.raises(ProjectionError, match="repeats"):
        _ = parse_manifest(csv_bytes((*fixture.manifest_rows, fixture.manifest_rows[1])))
    with pytest.raises(ProjectionError, match="unknown manifest row kind"):
        _ = parse_manifest(csv_bytes((HEADER, ("mystery", "k", "", "", "", "", "", ""))))
    with pytest.raises(ProjectionError, match="artifact fields"):
        _ = parse_manifest(csv_bytes((HEADER, ("text", "K", "p", "", "v", "", "", ""))))
    with pytest.raises(ProjectionError, match="exceeds"):
        _ = parse_manifest(b"x" * (16 * 1024 * 1024 + 1))


@pytest.mark.parametrize(
    ("kind", "value", "message"),
    [
        (ScalarKind.TEXT, "bad\nline", "single-line"),
        (ScalarKind.INTEGER, "01", "canonical"),
        (ScalarKind.DECIMAL, "abc", "malformed"),
        (ScalarKind.DECIMAL, "NaN", "finite"),
    ],
)
def test_scalar_refusals(kind: ScalarKind, value: str, message: str) -> None:
    with pytest.raises(ProjectionError, match=message):
        _ = scalar("KEY", kind, value)
    with pytest.raises(ProjectionError, match="invalid scalar"):
        _ = scalar("lower", ScalarKind.TEXT, "x")


def test_scalar_accepts_canonical_values() -> None:
    assert scalar("A", ScalarKind.DECIMAL, "-1.50").value == "-1.50"
    assert scalar("B", ScalarKind.INTEGER, "0").value == "0"


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (("figure", "k", "output/data/x.png", "a" * 64, "", "t", "c", "a"), "generated figure"),
        (
            ("figure", "k", "output/figures/frontmatter-page-1.png", "a" * 64, "", "t", "c", "a"),
            "prior rendered",
        ),
        (("figure", "k", "output/figures/x.svg", "a" * 64, "", "t", "c", "a"), "PDF/PNG/JPEG"),
        (("figure", "k", "output/figures/x.png", "a" * 64, "", "", "c", "a"), "alternative text"),
        (("inventory", "k", "output/other/x.csv", "a" * 64, "", "", "", ""), "retained beneath"),
        (("figure", "k", "../x.png", "a" * 64, "", "t", "c", "a"), "invalid name"),
    ],
)
def test_artifact_references_are_restricted(row: tuple[str, ...], message: str) -> None:
    with pytest.raises(ProjectionError, match=message):
        _ = parse_manifest(csv_bytes((HEADER, row)))


def test_io_guards(tmp_path: Path) -> None:
    with pytest.raises(ProjectionError, match="lowercase"):
        _ = digest("ABC")
    with pytest.raises(ProjectionError, match="ordinary"):
        _ = project_path(tmp_path, "../x")
    with pytest.raises(ProjectionError, match="ordinary"):
        _ = project_path(tmp_path, "a//b")
    with pytest.raises(ProjectionError, match="absolute physical"):
        _ = read_file(tmp_path.relative_to(tmp_path))
    target = tmp_path / "file.bin"
    _ = target.write_bytes(b"abcdef")
    with pytest.raises(ProjectionError, match="byte bound"):
        _ = read_file(target, 3)
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(ProjectionError, match="symlink"):
        _ = read_file(link)
    with pytest.raises(ProjectionError, match="pinned"):
        _ = selected(tmp_path, Binding("file.bin", digest("0" * 64)))
    assert selected(tmp_path, Binding("file.bin", sha256(b"abcdef"))) == b"abcdef"
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    with pytest.raises(ProjectionError, match="special"):
        _ = read_file(fifo)
    _ = (tmp_path / "occupied").write_text("x", encoding="utf-8")
    with pytest.raises(ProjectionError, match="non-directory"):
        _ = directory(tmp_path, "occupied/child")


def test_immutable_publication_preserves_originals(tmp_path: Path) -> None:
    first = immutable(tmp_path, "out/a.bin", b"one")
    assert immutable(tmp_path, "out/a.bin", b"one") == first
    with pytest.raises(ProjectionError, match="differs"):
        _ = immutable(tmp_path, "out/a.bin", b"two")
    assert (tmp_path / "out/a.bin").read_bytes() == b"one"
    assert not tuple((tmp_path / "out").glob(".template-artifact-*"))
