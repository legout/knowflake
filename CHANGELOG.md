# Changelog

Notable changes to the `knowflake` package. A version is released
only when its matching Git tag exists. The PDF converter has its own
[changelog](packages/knowflake-convert/CHANGELOG.md).

## Unreleased

## 0.3.0 - 2026-12-23

### Document intake and citations

- Install with `python -m pip install "knowflake==0.3.0"`. Use `ingest` to
  keep text or a reading copy alongside its original, page map, images and
  CSV tables. For a PDF, supply the reading copy yourself. Originals are
  archived once per digest unless you choose `--no-archive-original`.
- An exact repeat can reuse a capture. If the source needs confirmation,
  `ingest` lists candidates and exits 3 without writing. Choose a source or
  start a new one. Inspect editions with `source` and choose the preferred
  capture with `promote`.
- Use `cite` to link a passage, figure or table row in Markdown. The
  `knowflake://` citation still resolves to that capture after promotion or
  reindexing. Use `evidence` for the quotation, page locations and coverage
  warnings, `--verify` to check archived bytes, and `context` for surrounding text.

### Passage search

- Narrow `search --passages` with `--source-id` or `--capture-id`. By default
  you search the preferred capture, or all captures if none is preferred.
  Use `--history` to include earlier editions. Search now checks a capture
  once per query rather than once per matching passage.
- For a separate full-text index of structured captures only, run `index
  --backend sqlite` (no extra) or install `knowflake[lancedb]` and use
  `--backend lancedb`. Pass the same backend to `search --passages`. Refresh
  after capture changes. These indexes retain text even after `retract`;
  [remove them separately](docs/reference/cli.md#optional-sqlite-passage-search).
- For hybrid ranking, install `knowflake[sqlite-hybrid]` or
  `knowflake[lancedb-hybrid]`. Supply the [multilingual E5-small files](docs/reference/cli.md#hybrid-search)
  with `--model DIR` on each build and `--mode hybrid --model DIR` on search.
  Knowflake never downloads the model.

### Publishing and remote reading

- Review the files, originals, destination and index recipe offline with
  `publish --preview`. Install `knowflake[s3,lancedb]` to publish the approved
  fingerprint as a version and search it, or `knowflake[s3,lancedb-hybrid]`
  for vectors. Reuse the operation ID on retries. Use one trusted publisher
  and an initially empty prefix; bucket readers can see interrupted uploads too.
- Everyone who can read the bucket can see the full text in reading copies and
  the index even if you withhold the originals; [preview](docs/reference/cli.md#publication-preview)
  neither scans for secrets nor redacts them.
- Use `search --passages --remote` and `evidence --remote` without a local
  bundle. For evidence alone, install `knowflake[s3]`. Pin `--publication ID`
  to revisit the same version. Resolve citations before quoting: index damage
  that leaves file sizes unchanged can go unnoticed by search.

### Changed

- After upgrading from 0.2.2, run `knowflake index` once for each existing
  bundle. Until then, `lint` and `doctor` report an outdated index and exit 1.
  Rebuilding also enables source and capture filters.
- The public Python signatures and bundle and index readers remain compatible
  with 0.2.2.
  Python 3.12+ is still required. Existing calls, captures and path citations
  need no migration. New search options are keyword-only in Python. A plain
  search miss still exits 1; the new `--json` form exits 0 with no hits.
- New bundles have a `bundle.json` identity. Older bundles get one on first
  structured intake, not on read.

Release checks exercised only Linux aarch64 with Python 3.12 and a local S3
simulator, not a real S3 provider.

`knowflake-convert` is developed in this repository but is not part of this release.

## 0.2.2 - 2026-12-16

- Updated the README with PyPI installation and added Zensical documentation organized by Diátaxis, including a tutorial, guides, CLI and Python references, and bundle concepts.
- Added design notes proposing document intake and verifiable citations; these describe future work, not current functionality.

## 0.2.1 - 2026-12-16

- Published on PyPI as `knowflake`: added package metadata (author, project URLs, classifiers, keywords) and a publish workflow (`.github/workflows/publish.yml`) that builds on version tags, runs the selftest and unittest gates against the built wheel and uploads with the `PYPI_API_TOKEN` secret. No code changes.

## 0.2.0 - 2026-12-16

- **Breaking:** renamed from `second-brain`. The distribution is `knowflake`, the import is
  `knowflake`, and the CLI is `knowflake` (log prefix `[knowflake]`). New entries record
  `knowflake/1.0` as the actor.
- The default personal bundle is `~/knowflake` instead of `~/second-brain`; set
  `KNOWFLAKE_DIR` instead of `SECOND_BRAIN_DIR`. Existing bundles stay valid: move the
  directory or set the variable to keep using them.
- The project hook written by `init` now points at the `knowflake` CLI itself. The catalog
  skill `second-brain` in legout/skills is independent of this package and ships its own CLI;
  do not mix writers on one bundle.

## 0.1.0 - 2026-12-15

- Initial release. `second-brain` provides the `sb` CLI and the
  `second_brain` Python API for local Markdown knowledge bundles with a
  rebuildable SQLite FTS5 index: reading with search, evidence and
  linked navigation; `lint`, `doctor`, `orphans`, `dedup`, `eval` and
  `check_share`; linked drafts with preview, apply and resume; writing
  with revisions; repair migration of legacy captures; `sb selftest`.
- The CLI and its self-tests originate from legout/skills at c9a8ebb
  (`sb.py`, `sb_lib/`, MIT). The agent skill stays in that catalog and
  requires this package as `second-brain >=0.1.0,<0.2.0`.
- Python 3.12+, standard library only; Git for sharing checks.
  Not on PyPI: install from this repository or a release wheel.
