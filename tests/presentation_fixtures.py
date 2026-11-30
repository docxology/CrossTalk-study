"""Explicit synthetic vector controls do not claim current CrossTalk scientific custody."""

import hashlib

from crosstalk.study_presentation_records import (
    FigureCaption,
    LegendArea,
    LegendEdit,
    LegendWord,
    PlotChannel,
    RedFocus,
    SvgPresentation,
)

LEGEND = "Teal: pooled | Coral: equal-issue"


def plot(*, busy: bool = False) -> bytes:
    """A real two-mark SVG has an intentionally clear lower legend region."""
    extra = '<line x1="400" y1="559" x2="402" y2="561" stroke="#000000"/>' if busy else ""
    return (
        (
            '<svg xmlns="http://www.w3.org/2000/svg" widt'
            + 'h="1200" height="600" viewBox="0 0 1200 600"'
            + '><rect width="1200" height="600" fill="#ffff'
            + 'ff"/><text x="40" y="80" font-family="Helvet'
            + 'ica" font-size="32" fill="#000000">Control N'
            + '=4</text><rect x="80" y="150" width="350" he'
            + 'ight="80" fill="#008080"/><circle cx="700" c'
            + 'y="200" r="25" fill="#cf684e"/><line x1="40"'
            + ' x2="1150" y1="440" y2="440" stroke="#000000'
            + '"/><text x="40" y="500" font-family="Courier'
            + '" font-size="22" fill="#000000">'
        )
        + LEGEND
        + "</text>"
        + extra
        + "</svg>"
    ).encode()


def request(raw: bytes, *, red: bool = False) -> SvgPresentation:
    """Every categorical role and exact permitted color-word edit is supplied explicitly."""
    expected = ("Red" if red else "Black") + ": pooled | Gray: equal-issue"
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
    return SvgPresentation(
        name="synthetic-briefing",
        source_svg_sha256=hashlib.sha256(raw).hexdigest(),
        source_measurement_identity="synthetic-numerical-control",
        encoding="categorical",
        text_color_semantics="not-a-data-channel",
        channels=(
            PlotChannel(
                channel="pooled", source_paint="#008080", tone="black", legend_text="pooled"
            ),
            PlotChannel(
                channel="equal-issue",
                source_paint="#cf684e",
                tone="gray",
                legend_text="equal-issue",
            ),
        ),
        decorative_strokes=("#000000",),
        annotation_edits=(edit,),
        inherited_caption="Synthetic input caption.",
        caption=FigureCaption(
            shown="Two synthetic observed counts.",
            unit="supplied control units",
            eligibility="Four supplied units; no source exclusions.",
            takeaway="The control checks presentation only.",
        ),
        red_focus=RedFocus(source_paint="#008080", channel="pooled") if red else None,
        legend_area=LegendArea(x=40, y=540, width=800, height=45) if red else None,
    )
