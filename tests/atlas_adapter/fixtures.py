"""Real generated PDF/pixel controls are software fixtures, never manager or corpus-
admission evidence.
"""

import hashlib
from collections.abc import Callable
from pathlib import Path

import pymupdf
from pydantic import TypeAdapter

from crosstalk.appearance_batch_records import AppearanceArtifact, AppearanceEngine
from crosstalk.appearance_context import appearance_key
from crosstalk.appearance_records import AppearanceSettings
from crosstalk.appearance_render import render_pdf_bytes
from crosstalk.atlas_records import ArtifactBinding, PageImage
from crosstalk.study_atlas_adapter_records import (
    AcceptedAppearance,
    AtlasInputFrame,
    AtlasPageSlot,
    AtlasUnit,
)


def binding(name: str) -> ArtifactBinding:
    """Synthetic local pointers exercise contracts, without inventing successful external
    receipts.
    """
    return ArtifactBinding(
        path="output/data/unit/" + name, sha256=hashlib.sha256(name.encode()).hexdigest()
    )


def source_frame(
    root: Path | None = None, grid_side: int = 4
) -> tuple[AtlasInputFrame, tuple[tuple[str, bytes], ...]]:
    """Two original PDFs supply actual native render pixels plus explicit synthetic refusal
    slots.
    """
    slots: list[AtlasPageSlot] = []
    units: list[AtlasUnit] = []
    pngs: list[tuple[str, bytes]] = []
    epoch = ""
    for number in range(2):
        issue = f"synthetic-{number}"
        with pymupdf.open() as document:
            for index in range(3):
                page = document.new_page(width=300, height=400)
                draw_rect = TypeAdapter(Callable[..., object]).validate_python(
                    getattr(page, "draw_rect")  # noqa: B009 -- Parsed native callback.
                )
                _ = draw_rect(
                    pymupdf.Rect(20, 30, 80 + number * 20, 120 + index * 10),
                    color=(0, 0, 0),
                    fill=(0, 0, 0),
                )
            raw = TypeAdapter(bytes).validate_python(getattr(document, "tobytes")())  # noqa: B009 -- Parsed native bytes.
        if root is not None:
            destination = root / f"data/raw/pdf/{issue}.pdf"
            destination.parent.mkdir(parents=True, exist_ok=True)
            _ = destination.write_bytes(raw)
        pdf = ArtifactBinding(
            path=f"data/raw/pdf/{issue}.pdf", sha256=hashlib.sha256(raw).hexdigest()
        )
        units.append(
            AtlasUnit(
                unit_id="nps:" + issue,
                issue_id=issue,
                pdf=pdf,
                physical_pages=3,
                catalog_label=issue,
                issued_metadata=None,
            )
        )
        for index in range(3):
            if index == 2:
                slots.append(
                    AtlasPageSlot(
                        issue_id=issue,
                        pdf_sha256=pdf.sha256,
                        page_index=index,
                        status="refused",
                        reason=(
                            "Explicit synthetic refusal state; not an observed corpus policy "
                            + "outcome."
                        ),
                        appearance=None,
                        layout=None,
                        layout_unavailable_reason="Native layout omitted in this fixture.",
                    )
                )
                continue
            rendered = render_pdf_bytes(raw, index, AppearanceSettings(grid_side=grid_side))
            page = rendered.record
            engine = AppearanceEngine(
                producer_sha256="0" * 64,
                source_selection_sha256="1" * 64,
                runtime_sha256="2" * 64,
                dependency_sha256="3" * 64,
                settings_sha256=hashlib.sha256(
                    page.settings.model_dump_json().encode()
                ).hexdigest(),
                pymupdf_version=page.renderer_version,
                mupdf_version=page.renderer_version,
                pillow_version=page.pillow_version,
                python_version=page.python_version,
                antialias=page.antialias,
            )
            epoch = hashlib.sha256(engine.model_dump_json().encode()).hexdigest()
            artifact = AppearanceArtifact(
                cache_key=appearance_key(pdf.sha256, index, engine), engine=engine, page=page
            )
            record = ArtifactBinding(
                path=f"output/data/unit/{issue}-{index}.json",
                sha256=hashlib.sha256(artifact.model_dump_json().encode()).hexdigest(),
            )
            image_binding = ArtifactBinding(
                path=f"output/data/unit/{issue}-{index}.png", sha256=page.thumbnail_sha256
            )
            image = PageImage(
                issue_id=issue,
                pdf_sha256=pdf.sha256,
                page_index=index,
                total_pdf_pages=3,
                source_pdf=pdf,
                source_evidence=record,
                image=image_binding,
                rendering_identity=epoch,
                width=page.thumbnail_width,
                height=page.thumbnail_height,
                image_basis="accepted-appearance-thumbnail",
            )
            slots.append(
                AtlasPageSlot(
                    issue_id=issue,
                    pdf_sha256=pdf.sha256,
                    page_index=index,
                    status="measured",
                    reason="Actual pixels from generated PDF control.",
                    appearance=AcceptedAppearance(
                        artifact=artifact, record_binding=record, image=image
                    ),
                    layout=None,
                    layout_unavailable_reason="Native layout omitted in this fixture.",
                )
            )
            pngs.append((image_binding.sha256, rendered.thumbnail_png))
    return AtlasInputFrame(
        receipt=binding("input.json"),
        appearance_projection=binding("projection.json"),
        rendering_identity=epoch,
        layout_reconciliation=binding("layout.json"),
        units=tuple(units),
        pages=tuple(slots),
    ), tuple(pngs)
