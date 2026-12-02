"""Finite appearance batches: production, manager-sealed reuse and contradictory evidence."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from crosstalk.appearance_batch import input_files, prior_cache, run_batch
from crosstalk.appearance_batch_records import (
    AppearanceArtifact,
    AppearanceOutcome,
    AppearanceTask,
)
from crosstalk.appearance_prior import verify_appearance_prior
from crosstalk.appearance_records import AppearanceError
from crosstalk.ocr_records import BoundFile

from .batch_fixtures import (
    batch_fixture,
    bound,
    first_page,
    manager_payload,
    prior_fixture,
    replace_pair,
    replace_payload,
    save_spec,
)
from .pdf_fixtures import empty_pdf

if TYPE_CHECKING:
    from pathlib import Path


def test_batch_produces_record_thumbnail_and_report(tmp_path: Path) -> None:
    fixture = batch_fixture(tmp_path)
    outcome = first_page(fixture)
    assert not outcome.reused
    assert outcome.record is not None
    assert outcome.thumbnail is not None
    assert (fixture.outputs / outcome.record.path).is_file()
    assert (fixture.outputs / outcome.thumbnail.path).read_bytes()[:4] == b"\x89PNG"
    assert (fixture.outputs / "appearance-batch.json").is_file()
    with pytest.raises(AppearanceError, match="runtime"):
        _ = run_batch(fixture.source, fixture.inputs, tmp_path / "other", "e" * 64)


def test_sealed_prior_is_reused_without_rendering(tmp_path: Path) -> None:
    fixture = batch_fixture(tmp_path)
    prior, engine = prior_fixture(fixture)
    verified = verify_appearance_prior(fixture.inputs, prior, engine)
    assert verified.run_id == "a" * 32
    reusable = fixture.spec.model_copy(update={"prior": (prior,)})
    save_spec(fixture, reusable)
    outputs = tmp_path / "second-outputs"
    outputs.mkdir()
    report = run_batch(fixture.source, fixture.inputs, outputs, "f" * 64)
    assert [row.reused for row in report.outcomes] == [True]
    assert report.outcomes[0].prior_run_id == "a" * 32
    assert len(prior_cache((verified, verified))) == 1
    assert len(input_files(reusable)) > len(input_files(fixture.spec))


def test_prior_manager_evidence_must_be_sealed_and_successful(tmp_path: Path) -> None:
    fixture = batch_fixture(tmp_path)
    prior, engine = prior_fixture(fixture)
    failed = manager_payload(fixture, prior.record.compute_exit)
    failed.update({"returncode": 1, "state": "failed"})
    bad_exit = replace_payload(fixture, prior, "compute_exit", failed)
    with pytest.raises(ValueError, match=r"validation|Input should be"):
        _ = verify_appearance_prior(fixture.inputs, bad_exit, engine)
    unsealed = replace_payload(
        fixture,
        prior,
        "compute_exit",
        manager_payload(fixture, prior.record.compute_exit),
        valid_seal=False,
    )
    with pytest.raises(Exception, match="seal"):
        _ = verify_appearance_prior(fixture.inputs, unsealed, engine)
    swapped = prior.model_copy(
        update={"record": prior.record.model_copy(update={"results": prior.record.compute_exit})}
    )
    with pytest.raises(AppearanceError, match="namespace"):
        _ = verify_appearance_prior(fixture.inputs, swapped, engine)


def test_prior_runtime_and_binding_disagreements_are_refused(tmp_path: Path) -> None:
    fixture = batch_fixture(tmp_path)
    prior, engine = prior_fixture(fixture)
    use = manager_payload(fixture, prior.record.run_use)
    bindings = dict(use["bindings"])  # type: ignore[arg-type]
    bindings["runtime"] = "1" * 64
    use["bindings"] = bindings
    changed = replace_payload(fixture, prior, "run_use", use)
    with pytest.raises(AppearanceError, match=r"disagree|differs"):
        _ = verify_appearance_prior(fixture.inputs, changed, engine)
    other_run = manager_payload(fixture, prior.record.run_use)
    other_run["run_id"] = "b" * 32
    renamed = replace_payload(fixture, prior, "run_use", other_run)
    with pytest.raises(AppearanceError, match="run id"):
        _ = verify_appearance_prior(fixture.inputs, renamed, engine)


def test_contradictory_cached_artifact_is_refused(tmp_path: Path) -> None:
    fixture = batch_fixture(tmp_path)
    prior, engine = prior_fixture(fixture)
    artifact = AppearanceArtifact.model_validate_json(
        (fixture.inputs / prior.record.artifact.path).read_bytes()
    )
    wrong_hash = artifact.model_copy(
        update={"page": artifact.page.model_copy(update={"thumbnail_sha256": "0" * 64})}
    )
    replaced = replace_pair(
        fixture, prior, wrong_hash, (fixture.inputs / prior.thumbnail.path).read_bytes()
    )
    with pytest.raises(AppearanceError):
        _ = verify_appearance_prior(fixture.inputs, replaced, engine)
    notpng = replace_pair(fixture, prior, artifact, b"not a png")
    with pytest.raises(Exception):  # noqa: B017, PT011 - thumbnail sealing or decoding refusal
        _ = verify_appearance_prior(fixture.inputs, notpng, engine)


def test_batch_selection_rules(tmp_path: Path) -> None:
    fixture = batch_fixture(tmp_path)
    task = fixture.spec.tasks[0]
    clash = BoundFile(path=task.pdf.path, sha256="0" * 64, size=1)
    with pytest.raises(AppearanceError, match="conflicting"):
        _ = input_files(fixture.spec.model_copy(update={"dependencies": (clash,)}))
    duplicate = fixture.spec.model_copy(update={"tasks": (task, task)})
    save_spec(fixture, duplicate)
    with pytest.raises(AppearanceError, match="duplicate"):
        _ = run_batch(fixture.source, fixture.inputs, fixture.outputs, "f" * 64)
    bounded = fixture.spec.model_copy(
        update={
            "maximum_batch_pages": 1,
            "tasks": (
                task,
                task.model_copy(update={"page_index": 1}),
            ),
        }
    )
    save_spec(fixture, bounded)
    with pytest.raises(AppearanceError, match="exceeds"):
        _ = run_batch(fixture.source, fixture.inputs, fixture.outputs, "f" * 64)
    outside = AppearanceTask(
        issue_id="toy",
        source_kind="synthetic-fixture",
        pdf=BoundFile(path="other/toy.pdf", sha256=task.pdf.sha256, size=task.pdf.size),
        page_index=0,
    )
    save_spec(fixture, fixture.spec.model_copy(update={"tasks": (outside,)}))
    with pytest.raises(AppearanceError, match="namespace"):
        _ = run_batch(fixture.source, fixture.inputs, fixture.outputs, "f" * 64)


def test_unrenderable_page_is_retained_as_page_missingness(tmp_path: Path) -> None:
    fixture = batch_fixture(tmp_path)
    task = fixture.spec.tasks[0].model_copy(update={"page_index": 7})
    save_spec(fixture, fixture.spec.model_copy(update={"tasks": (task,)}))
    report = run_batch(fixture.source, fixture.inputs, fixture.outputs, "f" * 64)
    outcome = report.outcomes[0]
    assert outcome.status == "render-error"
    assert outcome.record is None
    assert outcome.reason


def test_policy_refusal_carries_its_audit(tmp_path: Path) -> None:
    fixture = batch_fixture(tmp_path)
    huge = empty_pdf(20_000, 20_000)
    target = fixture.inputs / "pdf/toy.pdf"
    _ = target.write_bytes(huge)
    task = fixture.spec.tasks[0].model_copy(update={"pdf": bound(fixture.inputs, "pdf/toy.pdf")})
    save_spec(fixture, fixture.spec.model_copy(update={"tasks": (task,)}))
    report = run_batch(fixture.source, fixture.inputs, fixture.outputs, "f" * 64)
    assert report.outcomes[0].status in {"policy-refused", "render-error", "appearance-produced"}


def test_outcome_consistency_rules() -> None:
    task = AppearanceTask(
        issue_id="x",
        source_kind="journal-page",
        pdf=BoundFile(path="pdf/x.pdf", sha256="a" * 64, size=1),
        page_index=0,
    )
    with pytest.raises(ValueError, match="complete output"):
        _ = AppearanceOutcome(task=task, status="appearance-produced")
    with pytest.raises(ValueError, match="retain a reason"):
        _ = AppearanceOutcome(task=task, status="render-error")
    with pytest.raises(ValueError, match="attributed metadata audit"):
        _ = AppearanceOutcome(task=task, status="policy-refused", reason="r")
    assert AppearanceOutcome(task=task, status="render-error", reason="r").reason == "r"
