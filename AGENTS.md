# Working on CrossTalk

CrossTalk studies the language and visual design of the CrossTalk journal.
See the [documentation index](docs/README.md) for the corpus, tooling, and
manuscript guides.

- The Python package defines the `crosstalk` command. Use
  [Getting started](docs/guides/getting-started.md) to set up the locked
  environment. Run `uv run --locked crosstalk --help` to inspect the command
  and `uv run --locked pytest` to verify changes with synthetic inputs.
- For documentation and manuscript changes, follow the
  [documentation guide](docs/AGENTS.md) and
  [manuscript guide](docs/manuscript/AGENTS.md). Preserve source locators,
  coverage limits, and the distinction between the study and tooling versions.
- Follow the [manuscript reproduction guide](docs/reproduction/manuscript.md)
  in a clean checkout with its own output directory. Preserve the archived
  edition's build kit, manifest, and outputs. Check the
  [license scope](docs/license-scope.md) before reusing figures, data, or excerpts.

## Maintenance

- Never put secrets in tracked files.
- Do not force-push or move existing tags.
- Do not bypass failing validation checks. Fix the failure and rerun the checks.
- Never edit generated artifacts by hand. Regenerate them from their sources.
