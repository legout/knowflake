# Changelog

Notable changes to the `second-brain` package. A version is released
only when its matching Git tag exists.

## Unreleased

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
