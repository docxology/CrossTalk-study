"""Passive-SVG parsing, paint inheritance, semantics and serialization on generated sources."""

from __future__ import annotations

import pytest

from crosstalk.study_language_records import StudyError
from crosstalk.study_presentation_xml import (
    background,
    painted_nodes,
    parse,
    semantics,
    serialize,
    styles,
)

NS = "http://www.w3.org/2000/svg"


def svg(body: str, attributes: str = 'viewBox="0 0 100 50"') -> bytes:
    return f'<svg xmlns="{NS}" {attributes}>{body}</svg>'.encode()


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"\xff\xfe", "UTF8"),
        (b"<!DOCTYPE svg><svg/>", "DTD/entity"),
        (b"<svg", "malformed"),
        (b"<svg><rect/></svg>", "SVG namespace"),
        (svg("<script/>"), "passive vector"),
        (svg('<rect onclick="x()"/>'), "active/external"),
        (svg('<use href="https://example.org/x"/>'), "active/external|passive vector"),
        (svg('<rect fill="url(https://example.org/p)"/>'), "external SVG reference"),
        (svg('<rect style="fill:url(https://example.org/p)"/>'), "external SVG style"),
        (svg('<rect style="margin:1px"/>'), "unsupported/duplicate"),
        (svg('<rect style="fill:red;fill:blue"/>'), "unsupported/duplicate"),
        (svg('<rect style="fill red"/>'), "malformed SVG style"),
        (
            f'<svg xmlns="{NS}" xmlns:x="http://example.org/x"><rect x:key="1"/></svg>'.encode(),
            "foreign",
        ),
    ],
)
def test_active_or_malformed_sources_are_refused(raw: bytes, message: str) -> None:
    with pytest.raises(StudyError, match=message):
        _ = parse(raw, 100)


def test_element_and_depth_bounds() -> None:
    wide = svg("<rect/>" * 5)
    with pytest.raises(StudyError, match="capacity"):
        _ = parse(wide, 3)
    deep = svg("<g>" * 70 + "</g>" * 70)
    with pytest.raises(StudyError, match="depth"):
        _ = parse(deep, 1000)
    root = parse(svg("<g><rect/></g>"), 10)
    assert root.tag.endswith("svg")


def test_style_declarations_are_bounded_properties() -> None:
    assert styles("fill: #fff; stroke:#000;;") == {"fill": "#fff", "stroke": "#000"}
    assert styles("") == {}
    assert styles("fill:url(#gradient)") == {"fill": "url(#gradient)"}


def test_paint_resolution_inherits_overrides_and_reads_currentcolor() -> None:
    root = parse(
        svg(
            '<g fill="#112233" color="#445566">'
            + '<rect/><circle fill="currentColor" stroke="inherit"/>'
            + '<text style="fill:#abcdef">word</text><line stroke="#fedcba"/></g>'
            + '<stop stop-color="#010203"/><metadata><rect/></metadata>'
        ),
        100,
    )
    nodes = {node.element.tag.rsplit("}", 1)[1]: dict(node.values) for node in painted_nodes(root)}
    assert nodes["rect"] == {"fill": "#112233", "stroke": "none"}
    assert nodes["circle"] == {"fill": "#445566", "stroke": "none"}
    assert nodes["text"]["fill"] == "#abcdef"
    assert nodes["line"] == {"stroke": "#fedcba"}
    assert nodes["stop"] == {"stop-color": "#010203"}


def test_background_is_only_a_direct_full_canvas_rectangle() -> None:
    full = parse(
        svg(
            '<g/><rect x="0" y="0" width="bad" height="50"/>'
            + '<rect x="0" y="0" width="100" height="50"/>'
        ),
        100,
    )
    found = background(full)
    assert found is not None
    assert found.get("width") == "100"
    assert background(parse(svg('<rect x="1" y="0" width="100" height="50"/>'), 100)) is None
    for attributes, message in (
        ("", "explicit finite viewBox"),
        ('viewBox="0 0 x 5"', "invalid source SVG viewBox"),
        ('viewBox="0 0 0 5"', "invalid source SVG viewBox"),
        ('viewBox="0 0 inf 5"', "invalid source SVG viewBox"),
    ):
        with pytest.raises(StudyError, match=message):
            _ = background(parse(svg("<rect/>", attributes), 10))


def test_semantics_ignore_palette_but_not_text_or_alpha() -> None:
    base = parse(svg('<text fill="#000000">Alpha</text><rect fill="#ff0000"/>'), 10)
    recolored = parse(svg('<text fill="#123456">Alpha</text><rect fill="#00ff00"/>'), 10)
    edited = parse(svg('<text fill="#000000">Beta</text><rect fill="#ff0000"/>'), 10)
    translucent = parse(
        svg('<text fill="#000000">Alpha</text><rect fill="rgba(255,0,0,0.5)"/>'), 10
    )
    assert semantics(base) == semantics(recolored)
    assert semantics(base) != semantics(edited)
    assert semantics(base) != semantics(translucent)
    named = parse(svg('<rect fill="none"/><rect fill="red"/>'), 10)
    assert len(semantics(named)) == 64


def test_serialization_is_literal_and_reparseable() -> None:
    root = parse(svg('<text x="1" y="2">A &amp; B &lt;c&gt;</text>tail<rect id="q&quot;r"/>'), 10)
    text = serialize(root)
    assert text.startswith("<svg")
    assert "A &amp; B &lt;c&gt;" in text
    again = parse(text.encode(), 10)
    assert semantics(again) == semantics(root)
    xlinked = parse(
        (
            f'<svg xmlns="{NS}" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 1 1">'
            + '<text xlink:href="#a">x</text></svg>'
        ).encode(),
        10,
    )
    assert 'xmlns:xlink="http://www.w3.org/1999/xlink"' in serialize(xlinked)
    assert 'xlink:href="#a"' in serialize(xlinked)
