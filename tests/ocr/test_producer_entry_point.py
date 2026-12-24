"""OCR producer entry point runs against the declared source closure."""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from .test_reuse_without_model import with_prior

if TYPE_CHECKING:
    from .conftest import Fixture


@pytest.fixture(scope="session")
def ocr_model_bytes() -> bytes:
    """Synthetic bytes let a sealed prior run without a host recognition model."""
    return b"synthetic model bytes for producer entry point only"


def test_ocr_entry_point_runs_selected_closure(fixture: Fixture) -> None:
    reusable = with_prior(fixture)
    script = reusable.source / "scripts/ocr_compute.py"
    completed = subprocess.run(  # noqa: S603 -- Fixed interpreter and literal argument list.
        [
            sys.executable,
            str(script),
            "--source",
            str(reusable.source),
            "--inputs",
            str(reusable.inputs),
            "--outputs",
            str(reusable.outputs),
            "--runtime-sha256",
            "f" * 64,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert (reusable.outputs / "ocr-batch.json").is_file()
