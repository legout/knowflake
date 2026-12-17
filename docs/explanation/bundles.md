# Bundles and evidence

## Markdown and derived views

A Knowflake bundle stores knowledge as Markdown. Directory indexes and the
SQLite FTS5 database are generated views: they can be rebuilt from the
Markdown with `index`. Opening or reading a bundle never silently builds an
index. Search requires an existing index.

## Captures, pages and citations

A capture records source text and its identity. A canonical page can link to
captures as evidence; a citation may name a specific heading anchor.
Resolving a citation follows the specified capture, not a newer version.
Repeated headings remain separate and cannot be cited by an ambiguous anchor.

New bundles carry a `bundle.json` with their identity. An `ingest` stores a
structured capture under `sources/<source-id>/<capture-id>/`: the reading text
in `capture.md` and its section and passage map with UTF-8 byte ranges in the
bound `capture.json`. An archived original is stored once per digest under
`_raw/sha256/<digest>/` and named by the capture's `preserved_original`; supplied
page locations and coverage live in `capture.json`. Passage identities are stored, not recomputed, so a
rebuild keeps every citation. An existing bundle without `bundle.json` gets an
ID only on its first `ingest`; reading never adds one. An unsupported
`schema_version` is reported instead of being overwritten or ignored.
A recorded twin represents the same evidence, not independent confirmation.

Dated notes and ideas are not maintained canonical pages. The separate
`second-brain` skill in [legout/skills](https://github.com/legout/skills)
ships its own CLI; do not mix writers on one bundle.

## Write safety and sharing

Revisions use the previously observed file hash and a reason so an intervening
edit is not silently replaced. Linked draft batches are previewed against a
specific state and rechecked under a lock when applied. An interrupted batch
can block search and writes until diagnosed and explicitly resumed. These
safeguards do not replace the owner's approval.

The local `doctor` check and the staged `lint --share` check answer
different questions. Neither grants permission to share, and the staged check
does not inspect Git history, secrets in prose or distribution rights. Keep
pending jobs, local source mappings and original captures private.
