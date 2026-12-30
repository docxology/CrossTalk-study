# Render the study manuscript

The maintained [manuscript](../manuscript/README.md) contains the ordered sections, configuration, preamble and bibliography. The [edition manifest](template-render-inputs-v0.1.0.csv) binds the published inventory, four graphical abstracts, ten body figures, derived inputs and prepared display values to the study edition.

Start in a clean, committed checkout named `CrossTalk-study` on disk so Stage 04 can find `CrossTalk-study_combined.pdf`. Use an empty output directory and an unused sibling path for the renderer.

Install uv, Python 3.15.2 for study input preparation, Python 3.14 for Template, Pandoc 3.14, pandoc-crossref 0.3.26 built with Pandoc 3.14, and XeLaTeX with the packages listed by Template's render preflight. The commands below use the Template revision verified with this release kit. [Template prerequisites](https://github.com/docxology/template/blob/a3b72e74b11c6f6a9ab7e734715bdc92e58ca962/docs/RUN_GUIDE.md)

```sh
set -eu
study="$(pwd -P)"
git clone https://github.com/docxology/template.git ../CrossTalk-template
git -C ../CrossTalk-template checkout --detach a3b72e74b11c6f6a9ab7e734715bdc92e58ca962
uv run --locked python scripts/z_generate_manuscript_variables.py --release
uv run --locked python .github/scripts/check_manuscript.py

cd ../CrossTalk-template
uv sync --locked --no-dev --extra rendering --python 3.14
project=working/CrossTalk-study
mkdir -p "projects/$(dirname "$project")"
ln -s "$study" "projects/$project"
export TEMPLATE_SKIP_LINK_SYNC=1
export SOURCE_DATE_EPOCH=1794873600
uv run --no-sync python scripts/pipeline/stage_03_render.py \
  --project "$project" --skip-manuscript-hydration
uv run --no-sync python scripts/pipeline/stage_04_validate.py \
  --project "$project"
```

Template's locked `rendering` extra installs `pdfplumber`, which the PDF
page-bounds check uses to measure text glyphs, including retained figure labels.

The source check compares the eight numbered sections in the source and
resolved configurations and verifies projection digests before rendering.
The [study citation](../../publication/CrossTalk-v0.1.0-CITATION.cff) and
edition `0.1.0` stay fixed across changes to the Python tooling.

The hydration step checks the build kit and manifest hashes, then extracts the exact manifest-listed data and figures into `output/`. It writes resolved sections and configuration to `output/manuscript/`. The bundle carries study-authored figures and coarse aggregate page maps. The render consumes these inputs without acquiring journal scans.

Open `output/pdf/CrossTalk-study_combined.pdf` in the study checkout. Check the cover, four graphical abstracts, methods, results, discussion, ten body figures, appendix and resolved bibliography. Stage 04 writes validation and provenance reports in `output/reports/`. Hydration writes a separate receipt under `output/reports/template-projection/`.

## Verify the current output

From the Template checkout, keep `project` set to the key used in both stages.
The following check compares the current outputs to the recorded provenance and
prints the local PDF checksum after validation succeeds.

```sh
uv run --no-sync python - "$project" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

from infrastructure.validation.publication.rendered_provenance import (
    validate_current_rendered_provenance,
)

root = Path.cwd()
project = sys.argv[1]
validation = validate_current_rendered_provenance(root, project)
print(validation)
if not validation.valid:
    raise SystemExit(1)

pdf = root / "projects" / project / "output/pdf/CrossTalk-study_combined.pdf"
print(f"{sha256(pdf.read_bytes()).hexdigest()}  {pdf}")
PY
```

Record that checksum with the study commit, the hydration receipt, and the
Stage 04 reports. The archived checksum identifies the PDF distributed with the
published edition.

The [claim ledger](../manuscript/claim_ledger.yaml) records the source for selected reported figures. It links archived historical observations to their positions in the published 0.1.0 study and display statistics to their retained data or figures. The PDF archived on Zenodo has SHA-256 `286a6b3a13d333145cc78148886182d850f1112b1771df85ef985b902ed0bcef`. [Published PDF](https://zenodo.org/records/24297224/files/CrossTalk-on-the-Page-v0.1.0.pdf#page=10)

The release source checker is specific to the eight chapters and manifest
of edition `0.1.0`. Its [signed results](../manuscript/claim_ledger.yaml)
cite the archived PDF on [page 10](https://zenodo.org/records/24297224/files/CrossTalk-on-the-Page-v0.1.0.pdf#page=10) and
[page 11](https://zenodo.org/records/24297224/files/CrossTalk-on-the-Page-v0.1.0.pdf#page=11).
The ledger retains earlier magnitude records separately.

For independently reviewed study inputs, put the declared data and figures in their manifest paths and set `CROSSTALK_TEMPLATE_MANIFEST` to the manifest's absolute path and `CROSSTALK_TEMPLATE_MANIFEST_SHA256` to its independently verified digest. Run the hydration command without `--release`, verify that projection against the reviewed custom manifest, then use the same Template render and validation steps.

The 0.1.0 [build kit](../../publication/CrossTalk-v0.1.0-preprint-build-inputs.zip) and [versioned source snapshot](https://github.com/docxology/CrossTalk-study/tree/v0.1.0) record the inputs for the published PDF. The [Zenodo version record](https://doi.org/10.5281/zenodo.24297224) supplies that edition and its associated data.

## Archived build-kit instructions

The `BUILD.md` bundled inside the 0.1.0 build kit is a historical record of the
original preprint build and is superseded by this guide. It pins an earlier
Template revision (`f89cd527c7c688b9d67a995d584e026b2b5ccaab`), omits the
`rendering` extra, uses project key `working/Preprint`, and expects the combined
PDF at `output/pdf/Preprint_combined.pdf`. For the maintained reproduction, use
the Template commit, install command, project key `working/CrossTalk-study`, and
`output/pdf/CrossTalk-study_combined.pdf` path given above.

[Documentation index](../README.md)
