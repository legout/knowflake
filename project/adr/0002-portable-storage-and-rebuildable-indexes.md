# Portable storage and rebuildable indexes

**Decision confirmed by the owner · 2026-12-16.** Keep readable text in Markdown, durable passage structure and locations in versioned JSON beside the capture, and large rectangular tables in CSV when a separate file preserves their meaning. Keep original bytes separately by SHA-256 when archival is permitted.

A full capture can hold the reading copy itself. The distinction between the two does not require storing the same text twice. Bind the companion metadata, separate tables and retained images to the capture. A figure can change while its filename, caption and surrounding text stay identical. An external link or a generated description cannot stand in for the supplied pixels. An archive digest identifies bytes but cannot recover a missing file.

Converter output is input, not a second bundle format. A converter can supply a reading copy, page mappings and resources without knowing Knowflake's identities or storage layout. Keeping local image references portable lets an ordinary Markdown reader show the figures offline without requiring a converter or a dedicated viewer.

Keep mutable source information in one JSON record per source. Generate ordinary Markdown overviews from the record and captures. This gives Markdown readers a route to the editions without making a generated list a second authority on membership or preference. A dedicated reader is optional.

Inline markers would alter the supplied text. A single authoritative database would make selective reads and transactions convenient, but two independent contributions would edit the same binary file in Git. Separate files preserve readable diffs and let a reader inspect the collection without Knowflake. The cost is that intake must keep related files consistent across interruption and retry.

SQLite FTS5 can index text, metadata and table content. Losing every index must lose no knowledge, identity, location or preference. DuckDB or Polars may accelerate structured reads later; neither defines the file format nor belongs on the required path. Storing a document table as evidence does not make Knowflake a general SQL execution environment.

Local archival and permission to redistribute are separate. A portable bundle does not imply that every original may be committed or shared.

See [the ingest proposal](../specs/2026-12-16-0001-document-ingest.md).
