"""The clean release check must inspect the same chapters as the renderer."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _command(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 -- Fixed local scripts and literal flags only.
        [sys.executable, "-I", "-S", *args],
        cwd=root,
        capture_output=True,
        check=False,
        text=True,
        timeout=60,
    )


def test_release_source_check(tmp_path: Path) -> None:
    prepare = "scripts/z_generate_manuscript_variables.py"
    check = ".github/scripts/check_manuscript.py"
    for rel in (
        prepare,
        check,
        "src/crosstalk/__init__.py",
        "docs/reproduction/template-render-inputs-v0.1.0.csv",
        "publication/CrossTalk-v0.1.0-preprint-build-inputs.zip",
    ):
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dest)
    for module in (ROOT / "src/crosstalk").glob("template_*.py"):
        shutil.copyfile(module, tmp_path / "src/crosstalk" / module.name)
    shutil.copytree(ROOT / "docs/manuscript", tmp_path / "docs/manuscript")
    assert _command(tmp_path, check).returncode == 1
    projected = _command(tmp_path, prepare, "--release")
    assert projected.returncode == 0, projected.stderr
    result = _command(tmp_path, check)
    assert result.returncode == 0, result.stderr
    assert "8 section(s)" in result.stdout
    section = "manuscript/03_results.md"
    for folder in ("docs", "output"):
        file = tmp_path / folder / section
        missing = file.rename(file.with_suffix(".missing"))
        stale = _command(tmp_path, check)
        assert stale.returncode == 1
        assert f"{folder}/{section}" in stale.stderr
        missing.rename(file)
    assert _command(tmp_path, check).returncode == 0
