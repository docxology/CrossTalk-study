"""Real generated PDF fixtures; synthetic supervisor envelopes test parsing, not isolation."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Callable  # noqa: TC003 -- Pydantic resolves this field at runtime.
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

import pymupdf
import pytest
from pydantic import BaseModel, ConfigDict, JsonValue, TypeAdapter

from crosstalk.ocr_files import canonical_digest, read_bytes
from crosstalk.ocr_records import BatchSpec, BoundFile, PriorArtifact, Settings, Task
from crosstalk.ocr_source import SOURCE_FILES, engine_binding

if TYPE_CHECKING:
    from collections.abc import Iterator

    from crosstalk.ocr_records import PageResult

PROPOSAL = Path(__file__).resolve().parents[2]
GOLD = "CrossTalk software review\nAlpha beta gamma delta."


class RenderedPixmap(BaseModel):
    """Parse the live renderer's callable at a typed dependency boundary."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True, frozen=True)
    tobytes: Callable[[str], bytes]


def bound(root: Path, path: str) -> BoundFile:
    raw = (root / path).read_bytes()
    return BoundFile(path=path, sha256=hashlib.sha256(raw).hexdigest(), size=len(raw))


def save_spec(inputs: Path, spec: BatchSpec) -> None:
    _ = (inputs / "batch.json").write_text(spec.model_dump_json() + "\n")


@dataclass(frozen=True, slots=True)
class Fixture:
    source: Path
    inputs: Path
    outputs: Path
    spec: BatchSpec


@pytest.fixture(scope="session")
def ocr_model_bytes() -> Iterator[bytes]:
    """Use only an explicit existing model and guard its original bytes across tests."""
    configured = os.environ.get("CROSSTALK_OCR_MODEL")
    if not configured:
        pytest.skip("CROSSTALK_OCR_MODEL must select an existing local English model")
    origin = Path(configured).expanduser().resolve(strict=True)
    raw = read_bytes(origin)
    digest = hashlib.sha256(raw).hexdigest()
    yield raw
    assert hashlib.sha256(read_bytes(origin)).hexdigest() == digest


@pytest.fixture
def fixture(tmp_path: Path, ocr_model_bytes: bytes) -> Fixture:
    source, inputs, outputs = (tmp_path / name for name in ("source", "inputs", "outputs"))
    for directory in (source, inputs, outputs):
        directory.mkdir()
    for name in SOURCE_FILES:
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if (PROPOSAL / name).is_file():
            _ = shutil.copyfile(PROPOSAL / name, target)
        else:
            # The isolated entry point is not shipped in every checkout; bind a stand-in.
            _ = target.write_text(f"# Generated stand-in for {name}\n", encoding="utf-8")
    for name in ("model", "deps", "pdf", "native"):
        (inputs / name).mkdir()
    _ = (inputs / "model/eng.traineddata").write_bytes(ocr_model_bytes)
    (inputs / "model/eng.traineddata").chmod(0o400)
    _ = (inputs / "deps/fixture.txt").write_text(
        "Unit parser fixture; not an isolated runtime closure"
    )
    with pymupdf.open() as native:
        page = native.new_page(width=612, height=792)
        _ = TypeAdapter(int).validate_python(
            getattr(page, "insert_text")((50, 80), GOLD, fontsize=20)
        )
        pixmap = RenderedPixmap.model_validate(getattr(page, "get_pixmap")(dpi=150))
        png = TypeAdapter(bytes).validate_python(pixmap.tobytes("png"))
    with pymupdf.open() as document:
        for _index in range(2):
            page = document.new_page(width=612, height=792)
            _ = TypeAdapter(int).validate_python(
                getattr(page, "insert_image")((0, 0, 612, 792), stream=png)
            )
        getattr(document, "save")(str(inputs / "pdf/toy.pdf"))
    pdf = bound(inputs, "pdf/toy.pdf")
    lines = tuple(
        json.dumps(
            {
                "issue_id": "toy",
                "source_sha256": pdf.sha256,
                "page_index": index,
                "text": "",
                "extractor_version": "synthetic-raster-fixture-1",
            }
        ).encode()
        for index in range(2)
    )
    _ = (inputs / "native/toy.jsonl").write_bytes(b"\n".join(lines) + b"\n")
    native_file = bound(inputs, "native/toy.jsonl")
    task = Task(
        issue_id="toy",
        source_kind="synthetic-fixture",
        pdf=pdf,
        native=native_file,
        page_index=0,
        native_page_sha256=hashlib.sha256(lines[0]).hexdigest(),
    )
    spec = BatchSpec(
        runtime_sha256="f" * 64,
        source_files=tuple(bound(source, name) for name in SOURCE_FILES),
        dependencies=(bound(inputs, "deps/fixture.txt"),),
        model=bound(inputs, "model/eng.traineddata"),
        settings=Settings(),
        tasks=(task,),
    )
    save_spec(inputs, spec)
    return Fixture(source, inputs, outputs, spec)


def envelope(path: Path, payload: JsonValue) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _ = path.write_text(json.dumps({"payload": payload, "sha256": canonical_digest(payload)}))


def prior_fixture(fixture: Fixture, result: PageResult, *, failed: bool = False) -> PriorArtifact:
    """Construct real envelope bytes with independently selected hashes for parser tests."""
    run_id = "a" * 32
    prefix = f"prior/{run_id}/"
    output_name = f"pages/{result.cache_key}.json"
    artifact_path = prefix + "outputs/" + output_name
    target = fixture.inputs / artifact_path
    target.parent.mkdir(parents=True)
    _ = target.write_text(result.model_dump_json() + "\n")
    artifact = bound(fixture.inputs, artifact_path)
    engine = engine_binding(fixture.source, fixture.inputs, fixture.spec)
    source_files: list[JsonValue] = [
        {"name": row.path, "sha256": row.sha256, "size": row.size, "executable": False}
        for row in sorted(fixture.spec.source_files, key=lambda row: row.path)
    ]
    task = fixture.spec.tasks[0]
    files = (*fixture.spec.dependencies, fixture.spec.model, task.pdf, task.native)
    input_files: list[JsonValue] = [
        {"name": row.path, "sha256": row.sha256, "size": row.size, "executable": False}
        for row in sorted(files, key=lambda row: row.path)
    ]
    bindings: dict[str, JsonValue] = {
        "source": engine.source_selection_sha256,
        "inputs": canonical_digest(input_files),
        "runtime": engine.runtime_sha256,
        "configuration": "c" * 64,
    }
    envelope(
        fixture.inputs / (prefix + "results.json"),
        {
            "bindings": bindings,
            "outputs": [
                {
                    "name": output_name,
                    "sha256": artifact.sha256,
                    "size": artifact.size,
                    "executable": False,
                }
            ],
        },
    )
    envelope(
        fixture.inputs / (prefix + "compute-exit.json"),
        {
            "reaped": True,
            "returncode": 1 if failed else 0,
            "interrupted": False,
            "state": "failed" if failed else "process_succeeded",
            "pid": 123,
        },
    )
    envelope(
        fixture.inputs / (prefix + "run-use.json"),
        {
            "run_id": run_id,
            "bindings": bindings,
            "source_selection": {"files": source_files},
            "input_selection": {"files": input_files},
        },
    )
    return PriorArtifact(
        run_id=run_id,
        results=bound(fixture.inputs, prefix + "results.json"),
        compute_exit=bound(fixture.inputs, prefix + "compute-exit.json"),
        run_use=bound(fixture.inputs, prefix + "run-use.json"),
        artifact=artifact,
        output_name=output_name,
    )
