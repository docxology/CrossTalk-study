"""The observed full-frame magnitudes remain readable in actual vector PDF layout controls."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pymupdf

from crosstalk.dossier_figures import SVG_NAMESPACE, parse_static_svg
from crosstalk.dossier_native_layers import current_native_layer_appendix
from crosstalk.dossier_pdf import build_dossier
from crosstalk.native_layer_run import analyze_native_layers
from crosstalk.pdf_adapter import text_blocks

from . import test_dossier as dossier_fixtures
from .native_figure_fixtures import chart_source

if TYPE_CHECKING:
    from pathlib import Path

    from crosstalk.dossier_records import DossierInput

dossier_content = dossier_fixtures.dossier_content


def _text(page: pymupdf.Page) -> str:
    """Normalize actual dependency text blocks without losing words across visual line wraps."""
    return " ".join(" ".join(row[4] for row in text_blocks(page)).split())


def test_native_sensitivity_plate_follows_four_abstracts_and_preserves_vector_geometry(
    tmp_path: Path, dossier_content: DossierInput
) -> None:
    # Given one real current generated-PDF native report and the dossier's bound evidence source.
    _ = chart_source(tmp_path, ("Software may test systems.",))
    appendix = current_native_layer_appendix(tmp_path)
    content = dossier_content.model_copy(
        update={
            "figures": appendix.figures,
            "source_bindings": (*dossier_content.source_bindings, *appendix.bindings),
        }
    )
    # When rendering the newly source-bound statistical plate.
    result = build_dossier(tmp_path, content)
    # Then page five is a vector sensitivity chart; the first four remain graphical abstracts.
    with pymupdf.open(tmp_path / result.pdf_path) as document:
        assert len(document) >= 6
        plate = _text(document[4])
        assert "Native-text view sensitivity" in plate
        assert "n=1" in plate
        assert "Hedge lexicon proxy" in plate
        assert "Modal lexicon proxy" in plate
        assert not document[4].get_images()
        assert all("GRAPHICAL ABSTRACT" in _text(document[index]).upper() for index in range(4))
        assert all(
            0 <= row[0] < row[2] <= 595.1 and 0 <= row[1] < row[3] <= 842.1
            for page in document
            for row in text_blocks(page)
        )


def test_twelve_real_native_views_keep_axis_clear_of_last_row_and_caption_inside_pdf(
    tmp_path: Path, dossier_content: DossierInput
) -> None:
    # Given a real source and the maximum ten declared thresholds plus two baseline views.
    first = chart_source(tmp_path, ("Software may test systems.",))
    settings = first.settings.model_copy(
        update={"thresholds": tuple(index / 10 for index in range(10))}
    )
    expanded = analyze_native_layers(tmp_path, settings)
    assert len(expanded.variants) == 12
    # When the guarded appendix draws all supported rows and the explanatory page-fraction caption.
    appendix = current_native_layer_appendix(tmp_path)
    figure = appendix.figures[0]
    tree = parse_static_svg((tmp_path / figure.path).read_bytes())
    height = float(tree.attrib["height"])
    separators = tuple(
        float(node.attrib["y1"])
        for node in tree.findall(SVG_NAMESPACE + "line")
        if node.attrib["x1"] == "290.000"
    )
    assert len(separators) == 12
    assert max(separators) + 5 <= height - 39
    assert "Wrapper-minus: low-text <= 90%" in " ".join(tree.itertext())
    assert "physical pages retained in that view" in figure.caption
    content = dossier_content.model_copy(
        update={
            "figures": appendix.figures,
            "source_bindings": (*dossier_content.source_bindings, *appendix.bindings),
        }
    )
    result = build_dossier(tmp_path, content)
    # Then the actual vector PDF preserves the final row and complete caption without clipping.
    with pymupdf.open(tmp_path / result.pdf_path) as document:
        assert "Wrapper-minus: low-text <= 90%" in _text(document[4])
        assert "physical pages retained in that view" in _text(document[4])
        assert not document[4].get_images()
        assert all(
            0 <= row[0] < row[2] <= 595.1 and 0 <= row[1] < row[3] <= 842.1
            for row in text_blocks(document[4])
        )
