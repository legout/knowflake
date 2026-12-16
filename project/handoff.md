# Knowflake: one knowledge base, many readers

**Direction agreed 2026-12-16 · Knowflake first.** This is a design handoff, not a feature announcement or permission to implement. Start with the [document ingest proposal](specs/2026-12-16-0001-document-ingest.md). See the [vocabulary](../CONTEXT.md) and [current API](../README.md).

## What must work without a downstream application

A reader imports a long manual once, asks a question, sees the exact passage and opens the corresponding page of the archived original. This must work before anyone writes a summary, without a data agent, SQL engine, vector database or running service. A document added by another application must be equally accessible from Knowflake.

Keep one editable home for each piece of knowledge. Project knowledge goes into the project's `knowledge/` bundle unless the owner explicitly selects a team bundle. This is **one knowledge system, not one global folder**. No silent fallback to a personal bundle. Use Knowflake's public API for writes, not another application writing its own Markdown format or the independent `second-brain` skill writing into the same bundle.

## Starting point at 0.2.0

- [Bundle](../src/knowflake/reader.py) provides capture, page maintenance, passage search, evidence resolution and impact analysis. [Capture](../src/knowflake/write.py) already accepts supplied text, source identity, edition metadata and an optional original archive in `_raw/`. Reuse these capabilities.
- The package does not extract text from a PDF. Repeated headings remain separate, but a heading alone cannot cite one occurrence. Existing `Bundle.eval` measures page ranks, not whether the right passage or original page survived.
- Keep Markdown authoritative and the standard-library core usable with SQLite FTS5 alone. The following capabilities are proposed, not current commands.

## Order of work

1. **Document intake and citation.** Start with an original and a supplied reading copy. Prove coverage, unambiguous addresses, retry and historical resolution. Then add optional conversion adapters, not a new OCR engine.
2. **Use and curate.** Search source passages directly. Compile recurring questions into maintained pages only when useful. Show supporting original passages alongside the synthesis. Flag impacted claims on revision; distinguish conflicting sources from a change of edition.
3. **Search across bundles.** Query explicitly registered, authorized bundles without copying them into a personal one. Qualify hits by bundle and version, respect private scopes, report unavailable collections and do not count identical evidence twice. Registration does not grant access.
4. **Support consumers.** A client can retain an approved revision of a page and its exact evidence for offline use. Updating the source or just the recommendation must not silently change a client's approved position. A read-only evidence snapshot is not another editable wiki. How clients request a snapshot is open.
5. **Evaluate optional semantic search.** Measure lexical retrieval first. If paraphrases still miss, compare it with combined lexical and vector ranking at the same budget. LanceDB is a candidate, not a dependency decision. Index passage references and model versions; resolve quotations from the bundle. Enforce the same scope in both paths and keep search usable without vectors.

A data catalog is one possible client: it may create a minimal, human-editable dataset description. Meaning, provenance and known limitations belong here; connection settings, executable schemas, data access decisions and row data do not. Decide whether an existing page kind suffices before adding a new one.

## Where to resume

Review the first proposal against a small redistributable manual with repeated headings, two editions and a figure. Establish what the existing API already passes before adding interfaces. Compare expected evidence, not just page hits. Use only synthetic or redistributable fixtures here. No migration of existing applications, automatic synchronization or central server is part of this first step.
