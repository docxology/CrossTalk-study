"""Continuation witness validation and its schematic drawing."""

from __future__ import annotations

import pytest

from crosstalk.study_continuation import continuation_diagram
from crosstalk.study_continuation_records import (
    ContinuationEdge,
    ContinuationPage,
    ContinuationWitness,
)
from crosstalk.study_graphical_records import AbstractBinding
from crosstalk.study_language_records import StudyError

PDF = "a" * 64


def binding(name: str = "output/data/witness.json") -> AbstractBinding:
    return AbstractBinding(path=name, sha256=PDF)


def page(step: str, index: int, label: str | None, note: str | None = None) -> ContinuationPage:
    return ContinuationPage(
        step_id=step,
        physical_page_index=index,
        printed_label=label,
        label_basis="source-text-reference" if label else "unknown",
        witness=binding(),
        shared_page_note=note,
    )


def edge(source: str, target: str, basis: str = "explicit-text-marker") -> ContinuationEdge:
    return ContinuationEdge(
        source_step=source,
        target_step=target,
        basis=basis,  # pyright: ignore[reportArgumentType]
        marker="continued on a later page",
        witness=binding(),
    )


def witness(**changes: object) -> ContinuationWitness:
    base = {
        "issue_id": "synthetic",
        "article_label": "Generated article",
        "pdf_sha256": PDF,
        "pdf_source": binding("data/raw/pdf/synthetic.pdf"),
        "pages": (page("a", 3, "5"), page("b", 9, None, "Shared with another article")),
        "edges": (edge("a", "b"),),
    }
    base.update(changes)
    return ContinuationWitness.model_validate(base)


def test_diagram_draws_pages_in_physical_order_with_red_explicit_edges() -> None:
    drawing = continuation_diagram(
        witness(
            pages=(page("c", 12, "7"), page("a", 3, "5"), page("b", 9, None, "Shared page")),
            edges=(edge("a", "b"), edge("b", "c", "source-reading-sequence")),
        )
    )
    assert drawing.index("3") < drawing.index("12")
    assert "Printed unknown" in drawing
    assert "Shared-page text witness" in drawing
    assert drawing.count("<polygon") == 2
    assert "Schematic text-located edges" in drawing


@pytest.mark.parametrize(
    "changes",
    [
        {"pages": (page("a", 3, "5"), page("b", 3, "6"))},
        {"pages": (page("a", 3, "5"), page("a", 4, "6"))},
        {"edges": (edge("a", "a"),)},
        {"edges": (edge("a", "b"), edge("a", "b", "source-reading-sequence"))},
        {"pdf_source": binding("data/raw/pdf/other.pdf").model_copy(update={"sha256": "b" * 64})},
        {
            "pages": (page("a", 3, "5"), page("b", 4, "6"), page("c", 5, "7")),
            "edges": (edge("a", "b"), edge("b", "a")),
        },
    ],
)
def test_witness_refuses_inconsistent_graphs(changes: dict[str, object]) -> None:
    with pytest.raises((StudyError, ValueError)):
        _ = witness(**changes)


def test_unknown_label_requires_unknown_basis() -> None:
    with pytest.raises((StudyError, ValueError)):
        _ = ContinuationPage(
            step_id="a",
            physical_page_index=1,
            printed_label="3",
            label_basis="unknown",
            witness=binding(),
        )
