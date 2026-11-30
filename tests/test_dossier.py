"""Real PDF rendering and custody checks for the paginated research dossier."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pymupdf
import pytest

from crosstalk.dossier_pdf import build_dossier
from crosstalk.dossier_records import (
    DossierAuthor,
    DossierEvidence,
    DossierInput,
    DossierReference,
    DossierSection,
    SourceBinding,
    YearCount,
)
from crosstalk.models import AcquisitionError
from crosstalk.pdf_adapter import text_blocks

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def dossier_content(tmp_path: Path) -> DossierInput:
    """Bind a small synthetic evidence source, never invented research findings."""
    source = tmp_path / "evidence.txt"
    source.write_text("Synthetic document fixture\n")
    return DossierInput(
        subtitle="Literature, linguistic and visual research",
        observed_at="2026-11-05",
        version="test",
        authors=(DossierAuthor(name="Research Fixture", orcid="0000-0000-0000-0000"),),
        evidence=DossierEvidence(
            catalog_records=1729,
            catalog_reported_total=1729,
            catalog_capture_matches_reported=True,
            downloaded_issues=13,
            analyzed_issues=11,
            pages=29,
            images=31,
            tokens=12345,
            unresolved_records=1716,
            date_conflicts=1,
            low_text_pages=2,
            year_counts=(YearCount(year=2000, count=15), YearCount(year=2001, count=3)),
            pilot_title="Synthetic issue fixture",
        ),
        sections=(
            DossierSection(
                title="Fixture methods",
                paragraphs=(
                    "A finite fixture demonstrates document layout and custody "
                    + "without journal claims.",
                ),
            ),
        ),
        references=(DossierReference(label="Journal", url="https://crosstalk.nps.edu/"),),
        source_revision="fixture-source",
        source_bindings=(
            SourceBinding(
                path="evidence.txt", sha256=hashlib.sha256(source.read_bytes()).hexdigest()
            ),
        ),
    )


def test_dossier_renders_four_distinct_vector_abstracts(
    tmp_path: Path, dossier_content: DossierInput
) -> None:
    # Given source-bound synthetic data and an author identity.
    # When generating the actual paginated document.
    result = build_dossier(tmp_path, dossier_content)
    # Then the first four pages are populated distinct vector compositions.
    with pymupdf.open(tmp_path / result.pdf_path) as document:
        assert len(document) == result.pages
        assert result.pages >= 5
        assert document.metadata["author"] == dossier_content.authors[0].name
        frontmatter = [document[index].get_text() for index in range(4)]
        assert len(set(frontmatter)) == 4
        assert dossier_content.authors[0].name in frontmatter[0]
        assert dossier_content.authors[0].orcid in frontmatter[0]
        assert "1,729" in frontmatter[0]
        assert all(len(document[index].get_drawings()) > 10 for index in range(4))
        assert all(not document[index].get_images() for index in range(4))
        assert all(text_blocks(page) for page in document)
    assert len(result.preview_paths) == 4
    assert all(
        (tmp_path / path).read_bytes().startswith(b"\x89PNG") for path in result.preview_paths
    )
    assert (
        hashlib.sha256((tmp_path / result.pdf_path).read_bytes()).hexdigest() == result.pdf_sha256
    )


def test_dossier_paginates_long_sections_without_losing_units(
    tmp_path: Path, dossier_content: DossierInput
) -> None:
    # Given prose exceeding one body page, including a long unsplit source locator.
    witnesses = tuple(f"witness{number:04d}" for number in range(250))
    text = " ".join(witnesses) + " https://example.org/" + "identifier" * 50
    content = dossier_content.model_copy(
        update={"sections": (DossierSection(title="Long methods", paragraphs=(text,)),)}
    )
    # When flowing the section into the document.
    result = build_dossier(tmp_path, content)
    # Then every distinct prose unit survives pagination inside valid page geometry.
    with pymupdf.open(tmp_path / result.pdf_path) as document:
        complete = "\n".join(page.get_text() for page in document)
        assert all(witness in complete for witness in witnesses)
        assert result.pages > 5
        assert all(
            0 <= block[0] < block[2] <= 595.1 and 0 <= block[1] < block[3] <= 842.1
            for page in document
            for block in text_blocks(page)
        )


def test_changed_bound_source_preserves_previous_document(
    tmp_path: Path, dossier_content: DossierInput
) -> None:
    # Given a completed build whose supporting source later changes.
    first = build_dossier(tmp_path, dossier_content)
    before = (tmp_path / first.pdf_path).read_bytes()
    (tmp_path / "evidence.txt").write_text("Changed source\n")
    # When attempting to render the stale evidence values.
    with pytest.raises(AcquisitionError, match="source changed"):
        build_dossier(tmp_path, dossier_content)
    # Then the previous complete PDF remains byte-for-byte intact.
    assert (tmp_path / first.pdf_path).read_bytes() == before


def test_dossier_refuses_output_alias_without_overwriting_target(
    tmp_path: Path, dossier_content: DossierInput
) -> None:
    # Given a terminal output symlink aimed at an unrelated file.
    target = tmp_path / "preserved.bin"
    target.write_bytes(b"preserved")
    directory = tmp_path / "output/pdf"
    directory.mkdir(parents=True)
    (directory / "CrossTalk-research-dossier.pdf").symlink_to(target)
    # When building the document.
    with pytest.raises(AcquisitionError, match="symlink"):
        build_dossier(tmp_path, dossier_content)
    # Then target bytes remain unchanged.
    assert target.read_bytes() == b"preserved"


def test_empty_evidence_keeps_unknown_coverage_finite(
    tmp_path: Path, dossier_content: DossierInput
) -> None:
    # Given no acquired data and no unambiguous catalog years.
    evidence = dossier_content.evidence.model_copy(
        update={
            "catalog_records": 0,
            "downloaded_issues": 0,
            "analyzed_issues": 0,
            "pages": 0,
            "images": 0,
            "tokens": 0,
            "year_counts": (),
        }
    )
    content = dossier_content.model_copy(update={"evidence": evidence})
    # When rendering the absence of observations.
    result = build_dossier(tmp_path, content)
    # Then the document remains valid without a fabricated ratio or trend.
    with pymupdf.open(tmp_path / result.pdf_path) as document:
        assert len(document) == result.pages
        assert result.archive_complete is False


def test_unfittable_frontmatter_refuses_before_pdf_publication(
    tmp_path: Path, dossier_content: DossierInput
) -> None:
    # Given a valid but excessively long large-type title.
    content = dossier_content.model_copy(update={"title": "W" * 100})
    # When attempting the fixed cover design.
    with pytest.raises(AcquisitionError, match="clipped"):
        build_dossier(tmp_path, content)
    # Then a document with missing title text is never published.
    assert not (tmp_path / "output/pdf/CrossTalk-research-dossier.pdf").exists()


def test_source_binding_refuses_parent_escape(
    tmp_path: Path, dossier_content: DossierInput
) -> None:
    # Given an attempted source binding outside the project.
    content = dossier_content.model_copy(
        update={"source_bindings": (SourceBinding(path="../outside", sha256="0" * 64),)}
    )
    # When admitting the renderer's source evidence.
    with pytest.raises(AcquisitionError, match="project-local"):
        build_dossier(tmp_path, content)
    # Then no document is generated from unrelated data.
    assert not (tmp_path / "output/pdf/CrossTalk-research-dossier.pdf").exists()
