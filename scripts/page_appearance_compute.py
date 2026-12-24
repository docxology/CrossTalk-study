"""Isolated page-appearance batch entry point for its selected source tree."""

from __future__ import annotations

import sys
from argparse import ArgumentParser
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / "src"))

from crosstalk.appearance_batch import (
    run_batch,
)


def main() -> None:
    """Run one reviewed appearance batch against its isolated source and input snapshots."""
    parser = ArgumentParser(description=__doc__)
    _ = parser.add_argument("--source", type=Path, required=True)
    _ = parser.add_argument("--inputs", type=Path, required=True)
    _ = parser.add_argument("--outputs", type=Path, required=True)
    _ = parser.add_argument("--runtime-sha256", required=True)
    arguments = parser.parse_args()
    report = run_batch(
        arguments.source, arguments.inputs, arguments.outputs, arguments.runtime_sha256
    )
    _ = sys.stdout.write(
        f"appearance-batch.json pages={len(report.outcomes)} spec={report.spec_sha256}\n"
    )


if __name__ == "__main__":
    main()
