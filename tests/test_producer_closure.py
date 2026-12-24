"""Producer source closures resolve to real checkout files and runnable entry points."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from crosstalk import appearance_context, ocr_source

from .batch_fixtures import batch_fixture

ROOT = Path(__file__).resolve().parents[1]


def test_declared_producer_closures_exist_in_checkout() -> None:
    missing = [
        name
        for name in (*ocr_source.SOURCE_FILES, *appearance_context.SOURCE_FILES)
        if not (ROOT / name).is_file()
    ]
    assert missing == []


def test_page_appearance_entry_point_runs_selected_closure(tmp_path: Path) -> None:
    fixture = batch_fixture(tmp_path)
    script = fixture.source / "scripts/page_appearance_compute.py"
    completed = subprocess.run(  # noqa: S603 -- Fixed interpreter and literal argument list.
        [
            sys.executable,
            str(script),
            "--source",
            str(fixture.source),
            "--inputs",
            str(fixture.inputs),
            "--outputs",
            str(fixture.outputs),
            "--runtime-sha256",
            "f" * 64,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert (fixture.outputs / "appearance-batch.json").is_file()
