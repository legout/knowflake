# Source identity, provenance and immutable revisions

**Decision confirmed by the owner · 2026-12-16.** Identify a source within its bundle independently of its address, title and file contents. A new address need not mean a new source, and a reused address need not mean the same source.

A publisher can replace a manual without renaming it. Conversely, two separately attributed sources can supply identical bytes. A digest lets us share storage, not merge their identities or count those bytes as independent corroboration. A suggested association needs confirmation unless the caller selected the source. Reusing the only exact match for a repeated intake is not a merge: it creates no new association.

Keep original revisions, reading copies and captures distinct. A corrected transcript is a new capture of the same original; a new edition can change the original without changing the extracted text. Captures retain the provenance known at intake. An address or original is optional: a supplied statement is still quotable, but a reader must be able to tell what could not be checked.

Import time is a poor proxy for authority. The first complete edition establishes a preference if none exists. Readers may explicitly prefer an incomplete capture: it may be the applicable edition even when a page failed extraction. Preference never erases that gap. Checking a location, taking a new capture and promoting it are separate actions. None retargets a historical citation.

See [the vocabulary](../../CONTEXT.md) and [the ingest proposal](../specs/2026-12-16-0001-document-ingest.md).
