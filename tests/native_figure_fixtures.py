"""Actual generated PDFs supply native-view plotting controls, never journal observations."""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

from crosstalk.catalog import CatalogIssue
from crosstalk.extract import extract_corpus
from crosstalk.models import SERIES_ID, Issue
from crosstalk.native_layer_records import NativeRunSettings
from crosstalk.native_layer_run import analyze_native_layers
from crosstalk.records import write_records
from crosstalk.statistical_records import BootstrapSettings

from .test_layers import TITLE, source_at, wrapper

if TYPE_CHECKING:
    from pathlib import Path

    from crosstalk.native_layer_records import NativeLayerRun


def chart_source(
    root: Path, texts: tuple[str, ...], *, repository_wrapper: bool = True
) -> NativeLayerRun:
    """Produce current native analysis with source-distinct real physical software controls."""
    catalog: list[CatalogIssue] = []
    manifest: list[Issue] = []
    directory = root / "data/raw/pdf"
    directory.mkdir(parents=True)
    for index, text in enumerate(texts):
        name = f"control-{index}"
        work = root / "controls" / name
        identity, _ = source_at(work, (wrapper() if repository_wrapper else "", text), name)
        _ = shutil.copyfile(work / f"data/raw/pdf/{name}.pdf", directory / f"{name}.pdf")
        item = f"00000000-0000-4000-8000-{index:012d}"
        landing = f"https://calhoun.nps.edu/entities/publication/{item}"
        catalog.append(
            CatalogIssue(
                issue_id=name,
                item_id=item,
                title=TITLE,
                issued_metadata="1996-05",
                landing_url=landing,
                series_id=SERIES_ID,
                raw_context="Explicit vector chart software control, not journal evidence",
                source_snapshot_sha256="a" * 64,
                flags=(),
                acquisition_status="pdf-unresolved",
            )
        )
        manifest.append(
            Issue(
                issue_id=name,
                item_id=item,
                title=TITLE,
                issued="1996-05",
                landing_url=landing,
                pdf_url=f"https://calhoun.nps.edu/server/api/core/bitstreams/{item}/content",
                sha256=identity.pdf_sha256,
            )
        )
    write_records(root / "data/manifest/catalog.jsonl", tuple(catalog))
    write_records(root / "data/manifest/issues.jsonl", tuple(manifest))
    _ = extract_corpus(root)
    return analyze_native_layers(
        root,
        NativeRunSettings(
            max_issues=10,
            source_kind="software-fixture",
            bootstrap=BootstrapSettings(resamples=100, minimum_issues=5),
        ),
    )
