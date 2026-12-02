"""Prior-result admission, reuse and selection, using no recognition engine or model."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from crosstalk.ocr_batch import input_files, prior_cache, run_batch
from crosstalk.ocr_records import (
    Block,
    BoundFile,
    OcrError,
    PageResult,
    Task,
)
from crosstalk.ocr_resume import VerifiedPrior, verify_prior
from crosstalk.ocr_selection import select_tasks
from crosstalk.ocr_source import engine_binding, page_key, prepare_pages

from .conftest import Fixture, bound, prior_fixture, save_spec

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(scope="session")
def ocr_model_bytes() -> bytes:
    """Synthetic bytes stand in for model custody; the recognizer is never invoked here."""
    return b"synthetic model bytes for custody binding only"


def sealed(fixture: Fixture, status: str = "ocr-produced") -> PageResult:
    engine = engine_binding(fixture.source, fixture.inputs, fixture.spec)
    source = prepare_pages(fixture.inputs, fixture.spec)[0].source
    produced = status == "ocr-produced"
    return PageResult(
        cache_key=page_key(source, engine),
        source=source,
        engine=engine,
        status=status,  # pyright: ignore[reportArgumentType]
        native_characters=0,
        native_extractor_version="synthetic-raster-fixture-1",
        text="Synthetic recognized text" if produced else "",
        blocks=(Block(bbox=(1.0, 1.0, 50.0, 20.0), text="Synthetic", number=0),)
        if produced
        else (),
        page_width_points=612.0,
        page_height_points=792.0,
        rotation=0,
        cropbox_unrotated=(0.0, 0.0, 612.0, 792.0),
        geometry_tolerance_points=0.5,
        geometry_status="within-declared-bounds" if produced else "no-text-blocks",
        rendered_width_pixels=1275,
        rendered_height_pixels=1650,
        elapsed_seconds=0.25,
    )


def with_prior(fixture: Fixture, *, failed: bool = False) -> Fixture:
    prior = prior_fixture(fixture, sealed(fixture), failed=failed)
    spec = fixture.spec.model_copy(update={"prior": (prior,)})
    save_spec(fixture.inputs, spec)
    return Fixture(fixture.source, fixture.inputs, fixture.outputs, spec)


def test_sealed_prior_is_verified_and_reused_without_recognition(fixture: Fixture) -> None:
    reusable = with_prior(fixture)
    report = run_batch(reusable.source, reusable.inputs, reusable.outputs, "f" * 64)
    assert [row.reused for row in report.outcomes] == [True]
    assert report.outcomes[0].status == "ocr-produced"
    assert report.outcomes[0].prior_run_id == "a" * 32
    assert (reusable.outputs / "ocr-batch.json").is_file()
    assert (reusable.outputs / report.outcomes[0].output.path).is_file()
    with pytest.raises(OcrError, match="occupied"):
        _ = run_batch(reusable.source, reusable.inputs, reusable.outputs, "f" * 64)


def test_runtime_and_spec_identity_are_checked(fixture: Fixture) -> None:
    reusable = with_prior(fixture)
    with pytest.raises(OcrError, match="runtime binding"):
        _ = run_batch(reusable.source, reusable.inputs, reusable.outputs, "e" * 64)
    (reusable.inputs / "batch.json").unlink()
    (reusable.inputs / "batch.json").write_text(json.dumps({"schema_version": "9"}))
    with pytest.raises(ValueError, match="validation"):
        _ = run_batch(reusable.source, reusable.inputs, reusable.outputs, "f" * 64)


def test_failed_prior_run_is_refused(fixture: Fixture) -> None:
    failed = with_prior(fixture, failed=True)
    engine = engine_binding(failed.source, failed.inputs, failed.spec)
    with pytest.raises(ValueError, match="validation|Input should be"):
        _ = verify_prior(failed.inputs, failed.spec.prior[0], engine)


def test_prior_evidence_must_share_one_namespace(fixture: Fixture) -> None:
    reusable = with_prior(fixture)
    engine = engine_binding(reusable.source, reusable.inputs, reusable.spec)
    prior = reusable.spec.prior[0]
    swapped = prior.model_copy(update={"results": prior.compute_exit})
    with pytest.raises(OcrError, match="namespace"):
        _ = verify_prior(reusable.inputs, swapped, engine)
    wrong_output = prior.model_copy(update={"output_name": "pages/other.json"})
    with pytest.raises(OcrError):
        _ = verify_prior(reusable.inputs, wrong_output, engine)


def test_prior_engine_mismatch_is_refused(fixture: Fixture) -> None:
    reusable = with_prior(fixture)
    engine = engine_binding(reusable.source, reusable.inputs, reusable.spec)
    changed = engine.model_copy(update={"mupdf_version": "different"})
    with pytest.raises(OcrError, match="runtime|incompatible|disagree"):
        _ = verify_prior(reusable.inputs, reusable.spec.prior[0], changed)
    other_runtime = engine.model_copy(update={"runtime_sha256": "1" * 64})
    with pytest.raises(OcrError, match="runtime/source identity"):
        _ = verify_prior(reusable.inputs, reusable.spec.prior[0], other_runtime)


def test_tampered_envelope_seal_is_refused(fixture: Fixture) -> None:
    reusable = with_prior(fixture)
    engine = engine_binding(reusable.source, reusable.inputs, reusable.spec)
    prior = reusable.spec.prior[0]
    path = reusable.inputs / prior.compute_exit.path
    envelope = json.loads(path.read_text())
    envelope["payload"]["pid"] = 999
    path.write_text(json.dumps(envelope))
    refreshed = prior.model_copy(update={"compute_exit": bound(reusable.inputs, prior.compute_exit.path)})
    with pytest.raises(OcrError, match="seal"):
        _ = verify_prior(reusable.inputs, refreshed, engine)
    path.write_text(json.dumps({"payload": {}, "sha256": "0" * 64, "extra": 1}))
    refreshed = prior.model_copy(update={"compute_exit": bound(reusable.inputs, prior.compute_exit.path)})
    with pytest.raises(OcrError, match="unexpected fields"):
        _ = verify_prior(reusable.inputs, refreshed, engine)


def test_prior_cache_accepts_only_text_outcomes_and_detects_conflicts(fixture: Fixture) -> None:
    result = sealed(fixture)
    empty = sealed(fixture, "ocr-empty")
    retry = result.model_copy(update={"status": "engine-error"})
    cache = prior_cache((VerifiedPrior(retry, "b" * 32), VerifiedPrior(result, "a" * 32)))
    assert set(cache) == {result.cache_key}
    assert cache[result.cache_key].run_id == "a" * 32
    conflicting = empty.model_copy(update={"cache_key": result.cache_key})
    with pytest.raises(OcrError, match="conflicting"):
        _ = prior_cache((VerifiedPrior(result, "a" * 32), VerifiedPrior(conflicting, "c" * 32)))
    wrong_key = result.model_copy(update={"cache_key": "0" * 64})
    with pytest.raises(OcrError, match="cache key"):
        _ = prior_cache((VerifiedPrior(wrong_key, "a" * 32),))


def test_input_closure_refuses_conflicting_paths(fixture: Fixture) -> None:
    reusable = with_prior(fixture)
    files = input_files(reusable.spec)
    assert [row.path for row in files] == sorted(row.path for row in files)
    task = reusable.spec.tasks[0]
    other = BoundFile(path=task.pdf.path, sha256="0" * 64, size=1)
    conflict = reusable.spec.model_copy(update={"dependencies": (other,)})
    with pytest.raises(OcrError, match="conflicting"):
        _ = input_files(conflict)


def make_task(index: int, issue: str, page: int, pdf_digest: str) -> Task:
    file = BoundFile(path=f"pdf/{issue}.pdf", sha256=pdf_digest, size=1)
    native = BoundFile(path=f"native/{issue}.jsonl", sha256="b" * 64, size=1)
    return Task(
        issue_id=issue,
        source_kind="journal-page",
        pdf=file,
        native=native,
        page_index=page,
        native_page_sha256=f"{index:064x}",
    )


def test_selection_round_robins_issues_and_retries_failures_last(fixture: Fixture) -> None:
    tasks = tuple(
        make_task(10 * (letter == "b") + page, issue, page, f"{ord(letter):064x}")
        for letter, issue in (("a", "issue-a"), ("b", "issue-b"))
        for page in range(3)
    )
    order = select_tasks(tasks, (), 4)
    assert [(row.issue_id, row.page_index) for row in order] == [
        ("issue-a", 0),
        ("issue-b", 0),
        ("issue-a", 1),
        ("issue-b", 1),
    ]
    base = sealed(fixture)
    source = base.source.model_copy(
        update={
            "issue_id": "issue-a",
            "source_kind": "journal-page",
            "pdf_sha256": tasks[0].pdf.sha256,
            "native_artifact_sha256": tasks[0].native.sha256,
            "native_page_sha256": tasks[0].native_page_sha256,
            "page_index": 0,
        }
    )
    done = base.model_copy(update={"source": source, "native_extractor_version": None})
    failed = done.model_copy(update={"status": "engine-error"})
    skipped = select_tasks(tasks, (VerifiedPrior(done, "a" * 32),), 6)
    assert (tasks[0].issue_id, 0) not in [(row.issue_id, row.page_index) for row in skipped]
    retried = select_tasks(tasks, (VerifiedPrior(failed, "a" * 32),), 6)
    assert [row.page_index for row in retried if row.issue_id == "issue-a"] == [1, 2, 0]


def test_selection_bounds_and_duplicates() -> None:
    task = make_task(1, "issue-a", 0, "a" * 64)
    with pytest.raises(OcrError, match="bound"):
        _ = select_tasks((task,), (), 0)
    with pytest.raises(OcrError, match="duplicate"):
        _ = select_tasks((task, task), (), 1)
    assert select_tasks((), (), 5) == ()
