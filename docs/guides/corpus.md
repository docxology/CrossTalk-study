# Corpus research workflow

Use a separate research directory to retain source captures, reviewed inventories and generated receipts. The companion deposit provides derived measurements and locators. Recalculating from the historical corpus requires the archival PDFs and source provenance. [Companion data](https://doi.org/10.5281/zenodo.24297224)

Each example assumes the package is installed in the active checkout and `research` is your existing research directory.

| Task | Command after `uv run --locked crosstalk` | Inputs and outputs |
| --- | --- | --- |
| Normalize a rendered-series catalog capture | `import-catalog CAPTURE --root research` | Writes `data/manifest/catalog.jsonl` and a catalog report. Preserves observed date conflicts. |
| Check a reviewed issue inventory | `validate --root research` | Reads `data/manifest/issues.jsonl` and reports the validated record count. |
| Resolve publisher locators | `resolve --root research` | Uses catalog records and published Signposting to check permitted PDF locators. |
| Acquire issue PDFs | `download --root research --limit 5` | Attempts a bounded set of reviewed URLs and retains verified PDFs and their acquisition evidence. |
| Extract page evidence | `extract --root research --max-pages 200` | Reads local PDFs and writes source-bound records in `data/processed/pages/`. |
| Build the current index | `index --root research` | Rebuilds catalog and page indexes in `data/processed/index/` and writes `output/reports/corpus-index.html`. |
| Retrieve indexed pages | `search "software process" --root research` | Finds pages matching all supplied literal terms and returns bounded excerpts. |
| Produce exploratory measures | `analyze --root research` | Writes the analysis report to `output/reports/analysis.html`. |
| Measure vocabulary and repetition | `linguistics --root research` | Writes the linguistic report to `output/reports/linguistics.html`. |
| Compute issue-level diagnostics | `statistics --root research` | Writes issue and page tables, resampling diagnostics, figures and `output/reports/statistics.html`. |

`import-publisher CAPTURE --root research` ingests official publisher cards. Use the `publisher download`, `publisher extract` and `publisher index` subcommands for the separate publisher dataset under `data/publisher/`. Use `uv run --locked crosstalk publisher --help` to list its subcommands. Both acquisition paths respect host policy and bounded request intervals.

Keep the PDF checksum, physical page index and admitted text layer together when interpreting results. Physical page coverage, exact article counts for attested issue scopes and complete appraisals of distinct works have different denominators. Review the [study methods](../manuscript/02_methods.md) and [source and evidence units](../manuscript/90_appendix_inventory.md) before comparing coverage.

## Run isolated OCR or appearance batches

The OCR and page-appearance producers run against a closed, isolated source
snapshot rather than a host checkout. Copy every path declared by
`crosstalk.ocr_source.SOURCE_FILES` or
`crosstalk.appearance_context.SOURCE_FILES` into a source root, then place the
reviewed `batch.json`, selected PDFs, native pages, model and dependencies in a
separate inputs root. Each batch declares the runtime SHA-256 supplied by its
supervisor.

```sh
python SOURCE/scripts/ocr_compute.py \
  --source SOURCE --inputs INPUTS --outputs OUTPUTS --runtime-sha256 RUNTIME_SHA256

python SOURCE/scripts/page_appearance_compute.py \
  --source SOURCE --inputs INPUTS --outputs OUTPUTS --runtime-sha256 RUNTIME_SHA256
```

The entry points place the snapshot's `src` directory ahead of the host
environment and run the declared producer closure. OCR reads a `BatchSpec`
with a model at `model/eng.traineddata`; page appearance reads an
`AppearanceBatchSpec`. They publish `ocr-batch.json` or
`appearance-batch.json` and the selected per-page derivatives under the
outputs root. The supervisor remains responsible for isolation and for sealing
prior outputs; see the [local API reference](../api/README.md).

## Compare derived measurements

For a comparison between `statistics` runs, record each reviewed inventory's
SHA-256, its `validate` issue count, the selected period, and the issue or page
table used for the reported value. Describe differences in coverage alongside
the numerical results. The [edition kit](../reproduction/manuscript.md) supplies
the retained aggregate values for a manuscript rebuild.

[Documentation index](../README.md)
