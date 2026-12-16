# Changelog

Notable changes to the `knowflake` package. A version is released
only when its matching Git tag exists.

## Unreleased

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
