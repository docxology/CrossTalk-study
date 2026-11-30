"""Real CSV and token controls preserve missingness and prevent source-text injection."""

from __future__ import annotations

import pytest

from crosstalk.template_inventory import INVENTORY_HEADER, inventory_table, parse_inventory
from crosstalk.template_records import ProjectionError
from crosstalk.template_text import Target, TokenValue, graphical_frontmatter, substitute

from .template_fixtures import csv_bytes

VALID = ("fixture-family", "fixture-source", "Software <fixture>", "", "", "current", "", "")


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        (0, "", "missing or duplicate"),
        (2, "x" * 2001, "oversized"),
        (2, "x\tbad", "control characters"),
        (4, "-1", "nonnegative integers"),
        (6, "file:///tmp/fixture", "public HTTP"),
        (6, "https://user:pass@example.org/fixture", "without credentials"),
        (7, "wrong", "SHA"),
    ],
)
def test_invalid_inventory_source_fields_refuse(field: int, value: str, message: str) -> None:
    values: list[str] = list(VALID)
    values[field] = value
    with pytest.raises(ProjectionError, match=message):
        _ = parse_inventory(csv_bytes((INVENTORY_HEADER, tuple(values))))


def test_malformed_header_row_and_repeated_identity_refuse() -> None:
    with pytest.raises(ProjectionError, match="header"):
        _ = parse_inventory(csv_bytes((("wrong",), VALID)))
    with pytest.raises(ProjectionError, match="malformed"):
        _ = parse_inventory(csv_bytes((INVENTORY_HEADER, VALID[:-1])))
    with pytest.raises(ProjectionError, match="duplicate"):
        _ = parse_inventory(csv_bytes((INVENTORY_HEADER, VALID, VALID)))


def test_compact_table_retains_missing_fields_and_explicit_full_csv_reference() -> None:
    rows = parse_inventory(csv_bytes((INVENTORY_HEADER, VALID)))
    table = inventory_table(rows, "software-fixture.csv")
    assert "NA" in table
    assert "software-fixture.csv" in table
    assert "fixtur" in table
    assert r"\fontsize{7.5}{9}" in table


def test_token_contexts_escape_plain_metadata_and_preserve_declared_structure() -> None:
    assert substitute("{{X}}", (TokenValue("X", "a_b<q>"),), Target.MARKDOWN) == r"a\_b\<q\>"
    assert substitute("{{X}}", (TokenValue("X", 'a"b'),), Target.YAML) == r"a\"b"
    assert (
        substitute("{{X}}", (TokenValue("X", "**fixture**", structural=True),), Target.MARKDOWN)
        == "**fixture**"
    )
    with pytest.raises(ProjectionError, match="collide"):
        _ = substitute("{{X}}", (TokenValue("X", "a"), TokenValue("X", "b")), Target.MARKDOWN)
    with pytest.raises(ProjectionError, match="unprovided variable"):
        _ = substitute("{{UNDECLARED}}", (), Target.MARKDOWN)
    with pytest.raises(ProjectionError, match="cannot enter YAML"):
        _ = substitute("{{X}}", (TokenValue("X", "**fixture**", structural=True),), Target.YAML)
    with pytest.raises(ProjectionError, match="four declared"):
        _ = graphical_frontmatter(())
