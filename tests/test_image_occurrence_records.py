"""Saved-asset fields cannot contradict the actual reference evidence after serialization."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, assert_never

import pytest
from pydantic import ValidationError

from crosstalk.extract import extract_corpus
from crosstalk.image_occurrences import ImageOccurrence

from .test_extractor_v3 import first_page, source_at
from .xref_fixtures import black_pair

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("kind", ["geometry", "asset", "skipped-asset", "resolved-gap", "inline"])
def test_parsed_occurrence_refuses_geometry_asset_or_status_contradiction(
    tmp_path: Path,
    kind: Literal["geometry", "asset", "skipped-asset", "resolved-gap", "inline"],
) -> None:
    # Given a real independently resolved and saved generated-PDF image occurrence.
    _ = source_at(tmp_path, black_pair().raw)
    _ = extract_corpus(tmp_path)
    image = first_page(tmp_path).images[0]
    match kind:
        case "geometry":
            altered = image.model_copy(update={"width": image.width + 1})
        case "asset":
            altered = image.model_copy(update={"path": None})
        case "skipped-asset":
            altered = image.model_copy(update={"status": "small-skipped"})
        case "resolved-gap":
            altered = image.model_copy(
                update={"status": "reference-unavailable", "path": None, "sha256": None}
            )
        case "inline":
            altered = image.model_copy(
                update={"status": "inline-unavailable", "path": None, "sha256": None}
            )
        case _:
            assert_never(kind)
    # When a serialized caller or seal contradicts its own resource and asset evidence.
    with pytest.raises(ValidationError):
        _ = ImageOccurrence.model_validate_json(altered.model_dump_json())
    # Then no geometry mismatch, invented inline identity or false saved status is admitted.
