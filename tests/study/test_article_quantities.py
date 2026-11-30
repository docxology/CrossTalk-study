"""Generated source fixtures test lexical custody, not CrossTalk semantic accuracy."""

from __future__ import annotations

from typing import Literal

import pytest
from pydantic import ValidationError

from crosstalk.article_quantities import quantitative_expressions
from crosstalk.article_quantities_records import (
    QuantityLayerSummary,
    QuantityMention,
    QuantityRun,
    QuantitySettings,
)
from crosstalk.article_quantities_validation import validate_quantity_run
from crosstalk.article_records import ArticleError, ArticlePage, witness


def source(text: str, index: int = 0, layer: Literal["native", "ocr"] = "native") -> ArticlePage:
    """A synthetic page has explicit PDF/layer provenance and no invented printed folio."""
    return ArticlePage(
        issue_id="synthetic",
        pdf_sha256="a" * 64,
        page_index=index,
        page_label="unverified-label",
        layer=layer,
        artifact_path="data/synthetic/" + layer + ".jsonl",
        artifact_sha256=("b" if layer == "native" else "c") * 64,
        text=text,
        blocks=(),
        flags=("synthetic-not-corpus-evidence",),
    )


def test_percent_and_percentage_points_remain_separate_literal_forms() -> None:
    page = source("Coding changed from 43% to 73%, an increase of 30 percentage points.")
    run = quantitative_expressions((page,))
    assert [(row.form, row.value_observed) for row in run.expressions] == [
        ("percent-form", "43"),
        ("percent-form", "73"),
        ("percentage-point-form", "30"),
    ]
    assert all(row.evidence_status == "unassessed" for row in run.expressions)
    assert not any(row.effect_estimate_calculated for row in run.expressions)
    assert validate_quantity_run((page,), run)["expressions"] == 3


def test_longer_percentage_point_form_is_not_double_counted_as_percent() -> None:
    run = quantitative_expressions((source("50 percentage points and 12 PER CENT."),))
    assert [row.source.text for row in run.expressions] == ["50 percentage points", "12 PER CENT"]
    assert [row.form for row in run.expressions] == ["percentage-point-form", "percent-form"]


def test_unit_counts_preserve_distinct_exposures_without_rate_arithmetic() -> None:
    page = source("4 deliveries over 40 months; 69 deliveries over 16.5 months.")
    run = quantitative_expressions((page,))
    assert [row.value_observed for row in run.expressions] == ["4", "40", "69", "16.5"]
    assert [row.unit_observed for row in run.expressions] == [
        "deliveries",
        "months",
        "deliveries",
        "months",
    ]
    assert all(row.form == "count-unit-form" for row in run.expressions)
    assert all(row.source.text in page.text for row in run.expressions)


def test_fold_range_and_ratio_word_forms_preserve_raw_values() -> None:
    page = source("The model suggested 10-times improvement, 20\u201330% and ratio of 6.361.")
    run = quantitative_expressions((page,))
    assert [(row.form, row.value_observed) for row in run.expressions] == [
        ("fold-form", "10"),
        ("percent-form", "20\u201330"),
        ("ratio-word-form", "6.361"),
    ]
    assert run.expressions[1].source.text == "20\u201330%"


def test_colon_notation_stays_ambiguous_with_clock_and_aspect_examples() -> None:
    run = quantitative_expressions((source("At 12:30 the display used 16:9."),))
    assert [row.value_observed for row in run.expressions] == ["12:30", "16:9"]
    assert all("colon-may-be-time-aspect-or-other-notation" in row.flags for row in run.expressions)
    assert all(row.evidence_status == "unassessed" for row in run.expressions)


def test_unsupported_number_notations_do_not_create_tail_unit_matches() -> None:
    page = source("1e3 hours; 1e-3 hours; 2,5 months; 10,000,000,000,000,000 hours; 1998.")
    assert quantitative_expressions((page,)).expressions == ()


def test_raw_unicode_offsets_are_not_nfkc_token_offsets() -> None:
    page = source("ﬃ β 50\uff05")
    (row,) = quantitative_expressions((page,)).expressions
    assert row.source.start == 4
    assert row.source.text == "50\uff05"
    assert row.unit_observed == "\uff05"
    assert page.text[row.source.start : row.source.end] == row.source.text


def test_model_and_observation_cues_do_not_assign_a_claim_status() -> None:
    page = source(
        "Assuming 50% yield, the model was not measured; "
        + "according to a cited survey it may improve."
    )
    (row,) = quantitative_expressions((page,)).expressions
    forms = {cue.form for cue in row.nearby_cues}
    assert {
        "assumption-or-estimation-word",
        "model-or-simulation-word",
        "observation-word",
    } <= forms
    assert {"qualification-word", "attribution-or-source-word", "comparison-word"} <= forms
    assert row.evidence_status == "unassessed"
    assert all(not cue.semantic_attachment_verified for cue in row.nearby_cues)


def test_cue_display_capacity_discloses_omitted_pairs() -> None:
    page = source("if model if model 50% if model if model")
    settings = QuantitySettings(maximum_cues_per_expression=1)
    (row,) = quantitative_expressions((page,), settings).expressions
    assert len(row.nearby_cues) == 1
    assert row.omitted_nearby_cues > 0


def test_clipped_context_does_not_turn_a_word_suffix_into_a_cue() -> None:
    page = source("motif" + " " * 18 + "50%")
    (row,) = quantitative_expressions(
        (page,), QuantitySettings(context_characters_each_side=20)
    ).expressions
    assert row.context.text.startswith("if")
    assert not any(cue.form == "assumption-or-estimation-word" for cue in row.nearby_cues)


def test_clipped_context_does_not_turn_a_word_prefix_into_a_cue() -> None:
    page = source("50%" + " " * 17 + "maybe")
    (row,) = quantitative_expressions(
        (page,), QuantitySettings(context_characters_each_side=20)
    ).expressions
    assert row.context.text.endswith("may")
    assert not any(cue.form == "qualification-word" for cue in row.nearby_cues)


@pytest.mark.parametrize(
    "notation",
    [
        "2 \u00d7 10^3 hours",
        "2 x 10^-3 hours",
        "2 * 10^{3} hours",
        "2 \\times 10^{\u22123} hours",
        "2 \u00d7 10³ hours",
        "10^3 hours",
        "10⁻³ hours",
    ],
)
def test_explicit_exponent_forms_do_not_leak_fold_or_count_unit_tails(notation: str) -> None:
    page = source(notation + "; independently reported 50%.")
    run = quantitative_expressions((page,))
    assert [row.source.text for row in run.expressions] == ["50%"]
    assert validate_quantity_run((page,), run)["expressions"] == 1


def test_layer_and_no_match_opportunities_are_not_pooled() -> None:
    native = source("10%")
    ocr = source("10%", layer="ocr")
    empty = source("", index=1)
    no_match = source("A page without supported numerical expressions.", index=2)
    run = quantitative_expressions((native, ocr, empty, no_match))
    a, b = run.layers
    assert (a.pages, a.expression_pages, a.no_expression_pages) == (3, 1, 2)
    assert (b.pages, b.expression_pages, b.no_expression_pages) == (1, 1, 0)
    assert len({row.mention_id for row in run.expressions}) == 2
    assert not run.semantic_accuracy_validated


def test_input_order_does_not_change_identity_context_or_output_order() -> None:
    pages = source("1%", 2), source("2%", 1), source("3%", 0, "ocr")
    assert quantitative_expressions(pages) == quantitative_expressions(tuple(reversed(pages)))


def test_expressions_do_not_bridge_physical_pages() -> None:
    assert quantitative_expressions((source("50"), source("%", 1))).expressions == ()


def test_high_physical_index_has_no_silent_500_page_cutoff() -> None:
    run = quantitative_expressions((source("95%", 700),))
    (row,) = run.expressions
    assert row.source.page_index == 700
    assert row.source.text == "95%"
    assert run.sources[0].page_label == "unverified-label"


@pytest.mark.parametrize("fault", ["duplicate", "issue-pdf", "pdf-issue", "artifact-version"])
def test_conflicting_source_frames_refuse(fault: str) -> None:
    first = source("10%")
    second = source("20%", 1)
    frames = {
        "duplicate": (first, first),
        "issue-pdf": (first, second.model_copy(update={"pdf_sha256": "d" * 64})),
        "pdf-issue": (first, second.model_copy(update={"issue_id": "other"})),
        "artifact-version": (first, second.model_copy(update={"artifact_sha256": "d" * 64})),
    }
    with pytest.raises(ArticleError):
        _ = quantitative_expressions(frames[fault])


@pytest.mark.parametrize(
    "settings",
    [
        QuantitySettings(maximum_pages=1),
        QuantitySettings(maximum_characters=1),
        QuantitySettings(maximum_expressions=1),
        QuantitySettings(maximum_expressions_per_page=1),
    ],
)
def test_capacity_failure_never_returns_a_truncated_accepted_census(
    settings: QuantitySettings,
) -> None:
    with pytest.raises(ArticleError, match="capacity"):
        _ = quantitative_expressions((source("10% 20%"), source("30%", 1)), settings)


def test_empty_supplied_frame_has_explicit_zero_layer_opportunities() -> None:
    run = quantitative_expressions(())
    assert tuple(layer.pages for layer in run.layers) == (0, 0)
    assert run.sources == run.expressions == ()
    assert not run.historical_completeness_inferred


def test_stale_artifact_and_missing_expression_page_refuse_validation() -> None:
    page = source("50%")
    run = quantitative_expressions((page,))
    with pytest.raises(ArticleError, match="exact current source"):
        _ = validate_quantity_run((page.model_copy(update={"artifact_sha256": "d" * 64}),), run)
    with pytest.raises(ArticleError, match="unavailable source page"):
        _ = validate_quantity_run((page.model_copy(update={"page_index": 1}),), run)


def test_replay_detects_deleted_expression_even_if_surviving_passages_are_valid() -> None:
    page = source("50%")
    run = quantitative_expressions((page,))
    changed = run.model_copy(update={"expressions": ()})
    with pytest.raises(ArticleError, match="complete current-source replay"):
        _ = validate_quantity_run((page,), changed)


def test_replay_rejects_relabelled_unit_or_edited_settings() -> None:
    page = source("50%")
    run = quantitative_expressions((page,))
    row = run.expressions[0].model_copy(update={"unit_observed": "percentage points"})
    variants = (
        run.model_copy(update={"expressions": (row,)}),
        run.model_copy(update={"settings": QuantitySettings(context_characters_each_side=20)}),
    )
    for changed in variants:
        with pytest.raises(ArticleError, match="complete current-source replay"):
            _ = validate_quantity_run((page,), changed)


def test_serialized_summary_cannot_hide_denominator_or_layer_changes() -> None:
    run = quantitative_expressions((source("50%"),))
    layer = run.layers[0].model_copy(update={"no_expression_pages": 5})
    with pytest.raises(ValidationError, match="denominators"):
        _ = QuantityLayerSummary.model_validate_json(layer.model_dump_json())
    with pytest.raises(ValidationError, match="separate native and OCR"):
        _ = QuantityRun.model_validate_json(
            run.model_copy(update={"layers": tuple(reversed(run.layers))}).model_dump_json()
        )
    with pytest.raises(ValidationError, match="repeats an expression"):
        _ = QuantityRun.model_validate_json(
            run.model_copy(update={"expressions": run.expressions * 2}).model_dump_json()
        )


def test_context_cannot_adopt_a_different_source_layer() -> None:
    page = source("50%")
    (row,) = quantitative_expressions((page,)).expressions
    other = source("50%", layer="ocr")
    with pytest.raises(ValidationError, match="context crosses"):
        _ = QuantityMention(
            mention_id=row.mention_id,
            form=row.form,
            value_observed=row.value_observed,
            unit_observed=row.unit_observed,
            source=row.source,
            context=witness(other, 0, len(other.text)),
            nearby_cues=row.nearby_cues,
            omitted_nearby_cues=0,
            flags=row.flags,
        )
