# CrossTalk local API reference

The installed `crosstalk` command uses the Python package’s
[`crosstalk.cli:app`](../../src/crosstalk/cli.py) entry point.
Use [Getting started](../guides/getting-started.md) for the locked environment
and [Corpus workflow](../guides/corpus.md) for the broader workflow.
This reference covers supplied local document fixtures and the interfaces
that read or produce their records.

## Command contracts

From the installed checkout, use
`uv run --locked crosstalk COMMAND --help` to inspect parameters.
`--root` selects the research directory for input and output paths. Its
default is the current working directory.

| Command and options | Local contract |
| --- | --- |
| `validate --root research` | Parses `data/manifest/issues.jsonl` and prints JSON with `manifest_records` and `archive_complete: false`. A successful parse establishes an inventory count. |
| `extract --root research --max-pages 200` | The CLI defaults to 200 pages per issue and the extractor caps the request at 500. It produces provenance-bearing page records under `data/processed/pages/` and an extraction receipt at `output/reports/extraction.jsonl`. |
| `index --root research` | Builds the catalog index and page-search cache under `data/processed/index/`, writes `output/reports/corpus-index.html`, and prints their summary and the report path as JSON. |
| `search "sample heading" --root research --limit 20` | Uses the current page-search database. All distinct literal word terms must match one page. A query can contain up to 1,000 characters and 1–16 distinct terms. The result limit is 1–100, with a default of 20. |

The index retains extracted pages from source-verified, current,
nonduplicate PDFs. The search result reports the total matching page
count separately from its bounded `hits` list. Each hit carries the
issue ID, source URL and SHA-256, zero-based physical page index, page label,
and an excerpt. A validated empty result has zero matches. A stale source,
a changed index binding, an invalid search bound or unavailable SQLite
FTS5 raises the common input or custody error. Rebuild the index after
changing its source inputs.

## Python call boundaries

The CLI delegates to these importable implementation modules. Their
returned records expose `model_dump(mode="json")` where shown below.
Keep calls tied to the installed tooling version.

| Import and call | Result and boundary |
| --- | --- |
| [`crosstalk.models.load_manifest(path)`](../../src/crosstalk/models.py) | Tuple of `Issue` records from a regular JSONL file. Blank lines are skipped and invalid rows or duplicate issue IDs raise `AcquisitionError`. |
| [`crosstalk.extract.extract_corpus(root, max_pages=None)`](../../src/crosstalk/extract.py) | `ExtractionSummary`. Holds the project lock during extraction. The Python default uses the 500-page ceiling. |
| [`crosstalk.corpus_index.build_corpus_index(root)`](../../src/crosstalk/corpus_index.py) | `CorpusIndexSummary`. Publishes the current catalog-index snapshot under the project lock. |
| [`crosstalk.text_index.build_text_index(root, max_pages=100_000)`](../../src/crosstalk/text_index.py) | [`TextIndexSummary`](../../src/crosstalk/search_records.py). Reuses an unchanged valid cache or writes `page-search.sqlite` and `page-search.jsonl`. A build exceeding its page limit refuses partial success. |
| [`crosstalk.text_search.search_pages(root, query, limit=20)`](../../src/crosstalk/text_search.py) | [`SearchResult`](../../src/crosstalk/search_records.py). Its index digest identifies the local retrieval snapshot. |
| [`crosstalk.corpus_report.write_corpus_report(root)`](../../src/crosstalk/corpus_report.py) | `Path` to the HTML report from the current catalog index. |

Use a separate temporary research root for synthetic fixtures. The
[CLI pipeline tests](../../tests/pipeline/test_cli_pipeline.py) exercise
extraction, indexing and search with such inputs, and the
[text search tests](../../tests/test_text_search.py) cover source
changes and stale-cache refusal. The [manuscript reproduction guide](../reproduction/manuscript.md)
covers a different route from the published, digest-bound study inputs.
