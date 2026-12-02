"""Reviewed supplemental figure manifests are admitted only with immutable evidence."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Final

import pytest

from crosstalk.dossier_supplement import supplemental_evidence
from crosstalk.models import AcquisitionError

if TYPE_CHECKING:
    from pathlib import Path

MANIFEST: Final = "manuscript/supplemental-figures.json"
SVG: Final = "output/figures/statistics/plate-one.svg"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def project(root: Path, extra: dict[str, object] | None = None) -> dict[str, bytes]:
    """Generate the reviewed scientific frame: catalog, raw/native pair, method and proof."""
    files = {
        "data/manifest/catalog.jsonl": b"{}\n",
        "data/manifest/issues.jsonl": b"{}\n",
        "data/raw/pdf/one.pdf": b"%PDF-1.7 generated\n",
        "data/processed/pages/one.jsonl": b"{}\n",
        "src/crosstalk/method.py": b"VALUE = 1\n",
        "output/data/proof.json": b"{}\n",
        SVG: b"<svg xmlns='http://www.w3.org/2000/svg'/>",
    }
    for name, raw in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        _ = path.write_bytes(raw)
    figure = {
        "title": "Generated plate",
        "path": SVG,
        "sha256": sha(files[SVG]),
        "caption": "Generated software fixture plate.",
    }
    bindings = [
        {"path": name, "sha256": sha(raw)} for name, raw in files.items() if name != SVG
    ]
    manifest = {"schema_version": 1, "figures": [figure], "source_bindings": bindings}
    manifest.update(extra or {})
    _ = (root / MANIFEST).parent.mkdir(parents=True, exist_ok=True)
    _ = (root / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
    return files


def test_no_configured_supplement_is_empty(tmp_path: Path) -> None:
    result = supplemental_evidence(tmp_path, None, {})
    assert (result.figures, result.bindings) == ((), ())


def test_reviewed_supplement_binds_every_source_and_rechecks(tmp_path: Path) -> None:
    files = project(tmp_path)
    result = supplemental_evidence(tmp_path, MANIFEST, {})
    assert [figure.path for figure in result.figures] == [SVG]
    names = {binding.path for binding in result.bindings}
    assert {MANIFEST, SVG, *files} == names
    result.recheck(tmp_path)
    _ = (tmp_path / "src/crosstalk/method.py").write_text("VALUE = 2\n", encoding="utf-8")
    with pytest.raises(AcquisitionError, match="changed before publication"):
        result.recheck(tmp_path)


def test_changed_source_or_svg_disagrees_with_its_reviewed_digest(tmp_path: Path) -> None:
    _ = project(tmp_path)
    _ = (tmp_path / SVG).write_bytes(b"<svg/>")
    with pytest.raises(AcquisitionError, match="reviewed digest"):
        _ = supplemental_evidence(tmp_path, MANIFEST, {})


def test_earlier_observations_must_agree_and_figures_cannot_repeat(tmp_path: Path) -> None:
    files = project(tmp_path)
    earlier = {tmp_path / "output/data/proof.json": "0" * 64}
    with pytest.raises(AcquisitionError, match="conflicts with an earlier"):
        _ = supplemental_evidence(tmp_path, MANIFEST, earlier)
    agreeing = {tmp_path / "output/data/proof.json": sha(files["output/data/proof.json"])}
    assert supplemental_evidence(tmp_path, MANIFEST, agreeing)
    with pytest.raises(AcquisitionError, match="duplicates an earlier"):
        _ = supplemental_evidence(tmp_path, MANIFEST, {tmp_path / SVG: "x"})


def amend(root: Path, edit: object) -> None:
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    edit(manifest)  # type: ignore[operator]
    _ = (root / MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda m: m["source_bindings"].pop(0), "reviewed catalog"),
        (lambda m: m["source_bindings"].append(m["source_bindings"][0]), "reviewed catalog"),
        (
            lambda m: m["source_bindings"].append(
                {"path": "output/reports/extraction.jsonl", "sha256": "a" * 64}
            ),
            "mutable index|reviewed catalog",
        ),
        (
            lambda m: m["source_bindings"].append({"path": MANIFEST, "sha256": "a" * 64}),
            "self-declare",
        ),
        (
            lambda m: m["source_bindings"].append({"path": SVG, "sha256": "a" * 64}),
            "conflicts with its source binding",
        ),
        (lambda m: m["figures"].append(m["figures"][0]), "repeats a figure"),
    ],
)
def test_manifest_scope_rules(tmp_path: Path, edit: object, message: str) -> None:
    _ = project(tmp_path)
    amend(tmp_path, edit)
    with pytest.raises(AcquisitionError, match=message):
        _ = supplemental_evidence(tmp_path, MANIFEST, {})


def test_mutable_report_bindings_are_refused_even_with_a_complete_frame(tmp_path: Path) -> None:
    files = project(tmp_path)
    report = tmp_path / "output/reports/statistics.jsonl"
    report.parent.mkdir(parents=True)
    _ = report.write_bytes(b"{}\n")
    amend(
        tmp_path,
        lambda m: m["source_bindings"].append(
            {"path": "output/reports/statistics.jsonl", "sha256": sha(b"{}\n")}
        ),
    )
    assert files
    with pytest.raises(AcquisitionError, match="mutable index/report"):
        _ = supplemental_evidence(tmp_path, MANIFEST, {})


def test_null_aliased_and_special_sources_are_refused(tmp_path: Path) -> None:
    _ = project(tmp_path)
    original = (tmp_path / MANIFEST).read_text(encoding="utf-8")
    _ = (tmp_path / MANIFEST).write_text("null", encoding="utf-8")
    with pytest.raises(AcquisitionError, match="object"):
        _ = supplemental_evidence(tmp_path, MANIFEST, {})
    _ = (tmp_path / MANIFEST).write_text(original, encoding="utf-8")
    proof = tmp_path / "output/data/proof.json"
    twin = tmp_path / "output/data/twin.json"
    twin.hardlink_to(proof)
    with pytest.raises(AcquisitionError, match="special, aliased"):
        _ = supplemental_evidence(tmp_path, MANIFEST, {})
    twin.unlink()
    proof.unlink()
    proof.symlink_to(tmp_path / "src/crosstalk/method.py")
    with pytest.raises(AcquisitionError, match="symlink"):
        _ = supplemental_evidence(tmp_path, MANIFEST, {})
