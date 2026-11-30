"""Pure SVG reader controls refuse semantic paint collapse and unapproved numeric legend edits."""

import hashlib

import pytest
from pydantic import ValidationError

from crosstalk.study_language_records import StudyError
from crosstalk.study_presentation_admit import admit
from crosstalk.study_presentation_legend import amend_legends
from crosstalk.study_presentation_records import (
    LegendEdit,
    LegendWord,
    PlotChannel,
    SvgPresentation,
)
from crosstalk.study_presentation_xml import parse, semantics

from .presentation_fixtures import LEGEND, plot, request


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (b'fill="#ffffff"', b'fill="#000000"'),
        (b'fill="#000000"', b'fill="#ffffff"'),
        (b'fill="#008080"', b'fill="rgba(0,128,128,0.5)"'),
        (b"<circle ", b'<circle opacity="0.5" '),
        (b"<circle ", b'<circle transform="translate(1,1)" '),
        (b'fill="#008080"', b'fill="#123456"'),
    ],
)
def test_refusal_when_light_canvas_dark_annotations_or_explicit_roles_are_violated(
    before: bytes, after: bytes
) -> None:
    # Given
    raw = plot().replace(before, after)
    # When / Then
    with pytest.raises(StudyError):
        _ = admit(parse(raw, 100), request(raw))


def test_refusal_when_red_and_gray_categorical_channels_share_the_same_mark_form() -> None:
    # Given
    raw = plot().replace(
        b'<circle cx="700" cy="200" r="25" fill="#cf684e"/>',
        b'<rect x="700" y="150" width="100" height="80" fill="#cf684e"/>',
    )
    # When / Then
    with pytest.raises(StudyError, match="share mark forms"):
        _ = admit(parse(raw, 100), request(raw, red=True))


def test_refusal_when_discrete_channels_would_collapse_to_one_gray() -> None:
    # Given
    raw = plot()
    selected = request(raw).model_copy(
        update={
            "channels": (
                PlotChannel(
                    channel="pooled", source_paint="#008080", tone="black", legend_text="pooled"
                ),
                PlotChannel(
                    channel="equal-issue",
                    source_paint="#cf684e",
                    tone="black",
                    legend_text="equal-issue",
                ),
            )
        }
    )
    # When / Then
    with pytest.raises(StudyError, match="collapse"):
        _ = admit(parse(raw, 100), selected)


@pytest.mark.parametrize("encoding", ["sequential", "diverging", "continuous"])
def test_refusal_when_the_declared_encoding_needs_a_bound_data_redraw(encoding: str) -> None:
    # Given
    payload = request(plot()).model_dump()
    payload["encoding"] = encoding
    # When / Then
    with pytest.raises(ValidationError):
        _ = SvgPresentation.model_validate(payload)


def test_refusal_when_a_semantic_legacy_color_legend_has_no_approved_amendment() -> None:
    # Given
    raw = plot()
    root, selected = parse(raw, 100), request(raw).model_copy(update={"annotation_edits": ()})
    mapping = admit(root, selected).mapping
    # When / Then
    with pytest.raises(StudyError, match="color-name legend"):
        amend_legends(root, selected, mapping)


@pytest.mark.parametrize(
    "expected", ["Black: pooled N=99 | Gray: equal-issue", "Black: modal | Gray: equal-issue"]
)
def test_refusal_when_an_approved_legend_map_would_change_numeric_or_role_text(
    expected: str,
) -> None:
    # Given
    raw = plot()
    edit = LegendEdit(
        text_node_index=1,
        original_text=LEGEND,
        original_text_sha256=hashlib.sha256(LEGEND.encode()).hexdigest(),
        expected_text=expected,
        replacements=(
            LegendWord(old_word="Teal", channel="pooled"),
            LegendWord(old_word="Coral", channel="equal-issue"),
        ),
    )
    root, selected = parse(raw, 100), request(raw).model_copy(update={"annotation_edits": (edit,)})
    mapping = admit(root, selected).mapping
    # When / Then
    with pytest.raises(StudyError, match="more than"):
        amend_legends(root, selected, mapping)


def test_refusal_when_the_same_legend_text_moves_to_another_text_node() -> None:
    # Given
    raw = plot().replace(
        b'<text x="40" y="500"',
        b'<text x="50" y="100" font-size="22">Extra</text><text x="40" y="500"',
    )
    root, selected = parse(raw, 100), request(raw)
    mapping = admit(root, selected).mapping
    # When / Then
    with pytest.raises(StudyError, match="node location"):
        amend_legends(root, selected, mapping)


def test_refusal_when_red_is_declared_without_reserved_area() -> None:
    # Given
    payload = request(plot(), red=True).model_dump()
    payload["legend_area"] = None
    # When / Then
    with pytest.raises(ValidationError):
        _ = SvgPresentation.model_validate(payload)


def test_attribute_fingerprint_when_only_the_requested_color_words_are_amended() -> None:
    # Given
    raw, selected = plot(), request(plot())
    root = parse(raw, 100)
    mapping = admit(root, selected).mapping
    original = semantics(root)
    # When
    amend_legends(root, selected, mapping)
    # Then
    assert semantics(root) != original
    first_text = root.find("{http://www.w3.org/2000/svg}text")
    assert first_text is not None
    assert first_text.text == "Control N=4"


@pytest.mark.parametrize(
    "content",
    [
        b'<!DOCTYPE svg [<!ENTITY x "unsafe">]><svg xmlns="http://www.w3.org/2000/svg"/>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><image href="external.png"/></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg" onload="bad()"/>',
        b'<svg xmlns="http://www.w3.org/2000/svg"><use href="#symbol"/></svg>',
    ],
)
def test_refusal_when_source_is_active_or_embeds_image_evidence(content: bytes) -> None:
    # Given / When / Then
    with pytest.raises(StudyError):
        _ = parse(content, 100)
