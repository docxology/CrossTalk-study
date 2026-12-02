"""Real PDFs plus explicitly synthetic manager envelopes for unit parser tests only."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import JsonValue, TypeAdapter

import crosstalk
from crosstalk import appearance_context
from crosstalk.appearance_batch import run_batch
from crosstalk.appearance_batch_records import (
    AppearanceArtifact,
    AppearanceBatchSpec,
    AppearanceEngine,
    AppearanceOutcome,
    AppearanceTask,
    PriorAppearance,
)
from crosstalk.appearance_context import SOURCE_FILES, engine_binding
from crosstalk.ocr_files import canonical_digest
from crosstalk.ocr_records import BoundFile, PriorArtifact

from .pdf_fixtures import vector_pdf

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = Path(appearance_context.__file__).resolve().parent
CORE = Path(crosstalk.__file__).resolve().parent


@dataclass(frozen=True, slots=True)
class BatchFixture:
    source: Path
    inputs: Path
    outputs: Path
    spec: AppearanceBatchSpec


def bound(root: Path, name: str) -> BoundFile:
    raw = (root / name).read_bytes()
    return BoundFile(path=name, sha256=hashlib.sha256(raw).hexdigest(), size=len(raw))


def save_spec(fixture: BatchFixture, spec: AppearanceBatchSpec) -> None:
    _ = (fixture.inputs / "batch.json").write_text(spec.model_dump_json() + "\n")


def batch_fixture(tmp_path: Path) -> BatchFixture:
    source, inputs, outputs = (tmp_path / name for name in ("source", "inputs", "outputs"))
    for directory in (source, inputs, outputs):
        directory.mkdir()
    for name in SOURCE_FILES:
        destination = source / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if name.startswith("scripts/"):
            origin = ROOT / name
        elif Path(name).name.startswith("appearance_"):
            origin = PACKAGE / Path(name).name
        else:
            origin = CORE / Path(name).name
        if origin.is_file():
            _ = shutil.copyfile(origin, destination)
        else:
            # The isolated entry point is not shipped in every checkout; bind a stand-in.
            _ = destination.write_text(f"# Generated stand-in for {name}\n", encoding="utf-8")
    for name in ("pdf", "deps"):
        (inputs / name).mkdir()
    _ = (inputs / "pdf/toy.pdf").write_bytes(vector_pdf())
    _ = (inputs / "deps/unit-marker.txt").write_text(
        "Unit parser fixture only; not an isolated runtime dependency closure."
    )
    task = AppearanceTask(
        issue_id="toy",
        source_kind="synthetic-fixture",
        pdf=bound(inputs, "pdf/toy.pdf"),
        page_index=0,
    )
    spec = AppearanceBatchSpec(
        runtime_sha256="f" * 64,
        source_files=tuple(bound(source, name) for name in SOURCE_FILES),
        dependencies=(bound(inputs, "deps/unit-marker.txt"),),
        tasks=(task,),
    )
    fixture = BatchFixture(source, inputs, outputs, spec)
    save_spec(fixture, spec)
    return fixture


def first_page(fixture: BatchFixture) -> AppearanceOutcome:
    report = run_batch(fixture.source, fixture.inputs, fixture.outputs, "f" * 64)
    outcome = report.outcomes[0]
    assert outcome.status == "appearance-produced"
    assert outcome.record is not None
    assert outcome.thumbnail is not None
    return outcome


def envelope(path: Path, payload: JsonValue, *, valid_seal: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(
        json.dumps(
            {
                "payload": payload,
                "sha256": canonical_digest(payload) if valid_seal else "0" * 64,
            }
        )
    )


def manager_payload(fixture: BatchFixture, file: BoundFile) -> dict[str, JsonValue]:
    outer = TypeAdapter(dict[str, JsonValue]).validate_json(
        (fixture.inputs / file.path).read_bytes()
    )
    return TypeAdapter(dict[str, JsonValue]).validate_python(outer["payload"])


def replace_payload(
    fixture: BatchFixture,
    prior: PriorAppearance,
    field: Literal["results", "compute_exit", "run_use"],
    payload: JsonValue,
    *,
    valid_seal: bool = True,
) -> PriorAppearance:
    files = {
        "results": prior.record.results,
        "compute_exit": prior.record.compute_exit,
        "run_use": prior.record.run_use,
    }
    selected = files[field]
    envelope(fixture.inputs / selected.path, payload, valid_seal=valid_seal)
    changed = prior.record.model_copy(update={field: bound(fixture.inputs, selected.path)})
    return prior.model_copy(update={"record": changed})


def prior_fixture(fixture: BatchFixture) -> tuple[PriorAppearance, AppearanceEngine]:
    """Data-schema envelopes exercise parser guards; they are not actual managed-run proof."""
    outcome = first_page(fixture)
    assert outcome.record is not None
    assert outcome.thumbnail is not None
    artifact = AppearanceArtifact.model_validate_json(
        (fixture.outputs / outcome.record.path).read_bytes()
    )
    engine = engine_binding(fixture.source, fixture.inputs, fixture.spec)
    run_id = "a" * 32
    prefix = f"prior/{run_id}/"
    copied: dict[str, BoundFile] = {}
    for file in (outcome.record, outcome.thumbnail):
        destination = prefix + "outputs/" + file.path
        target = fixture.inputs / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        _ = shutil.copyfile(fixture.outputs / file.path, target)
        copied[file.path] = bound(fixture.inputs, destination)
    sources: list[JsonValue] = [
        {
            "name": row.path,
            "sha256": row.sha256,
            "size": row.size,
            "executable": bool((fixture.source / row.path).stat().st_mode & 0o111),
        }
        for row in sorted(fixture.spec.source_files, key=lambda row: row.path)
    ]
    selected: list[JsonValue] = [
        {"name": row.path, "sha256": row.sha256, "size": row.size, "executable": False}
        for row in sorted(
            (
                *fixture.spec.dependencies,
                fixture.spec.tasks[0].pdf,
                bound(fixture.inputs, "batch.json"),
            ),
            key=lambda row: row.path,
        )
    ]
    bindings: dict[str, JsonValue] = {
        "source": engine.source_selection_sha256,
        "inputs": canonical_digest(selected),
        "runtime": engine.runtime_sha256,
        "configuration": "c" * 64,
    }
    envelope(
        fixture.inputs / (prefix + "results.json"),
        {
            "bindings": bindings,
            "outputs": [
                {"name": name, "sha256": row.sha256, "size": row.size, "executable": False}
                for name, row in copied.items()
            ],
        },
    )
    envelope(
        fixture.inputs / (prefix + "compute-exit.json"),
        {
            "reaped": True,
            "returncode": 0,
            "interrupted": False,
            "state": "process_succeeded",
            "pid": 123,
        },
    )
    envelope(
        fixture.inputs / (prefix + "run-use.json"),
        {
            "run_id": run_id,
            "bindings": bindings,
            "source_selection": {"files": sources},
            "input_selection": {"files": selected},
        },
    )
    prior = PriorAppearance(
        record=PriorArtifact(
            run_id=run_id,
            results=bound(fixture.inputs, prefix + "results.json"),
            compute_exit=bound(fixture.inputs, prefix + "compute-exit.json"),
            run_use=bound(fixture.inputs, prefix + "run-use.json"),
            artifact=copied[outcome.record.path],
            output_name=outcome.record.path,
        ),
        thumbnail=copied[outcome.thumbnail.path],
        thumbnail_output_name=outcome.thumbnail.path,
    )
    assert prior.thumbnail.sha256 == artifact.page.thumbnail_sha256
    return prior, engine


def replace_pair(
    fixture: BatchFixture,
    prior: PriorAppearance,
    artifact: AppearanceArtifact,
    png: bytes,
) -> PriorAppearance:
    """Reseal only synthetic unit envelopes to exercise downstream contradictory-data guards."""
    _ = (fixture.inputs / prior.record.artifact.path).write_text(artifact.model_dump_json() + "\n")
    _ = (fixture.inputs / prior.thumbnail.path).write_bytes(png)
    changed = prior.model_copy(
        update={
            "record": prior.record.model_copy(
                update={"artifact": bound(fixture.inputs, prior.record.artifact.path)}
            ),
            "thumbnail": bound(fixture.inputs, prior.thumbnail.path),
        }
    )
    payload = manager_payload(fixture, changed.record.results)
    payload["outputs"] = [
        {"name": name, "sha256": file.sha256, "size": file.size, "executable": False}
        for name, file in (
            (changed.record.output_name, changed.record.artifact),
            (changed.thumbnail_output_name, changed.thumbnail),
        )
    ]
    return replace_payload(fixture, changed, "results", payload)
