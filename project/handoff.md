# Knowflake: one knowledge base, many readers

**2026-12-17 · Plan R1 approved · Execution not authorized.** The owner confirmed E1–E61, including E22a–f, and the converter and workspace decisions E62–E69 below. The owner accepted [Spec 0001 R4](specs/2026-12-16-0001-document-ingest.md) as the planning baseline. The owner approved [Plan 0001 R1](plans/2026-12-16-0001-document-ingest.md) on 2026-12-17. See the [vocabulary](../CONTEXT.md) and [current package](../README.md).

## Two ways to use the same evidence

Readers can look up an exact passage or consult a [curated wiki page](../CONTEXT.md#editorial-knowledge) that connects evidence across sources. A person or an LLM can draft an explanation, comparison or guide. Cite the relevant passages next to the claims, distinguish reported facts from editorial advice and make conflicting accounts visible. A reader must be able to go straight to the evidence without first generating a page.

For example, a guide might compare Blue's 12-minute limit in edition A with 15 minutes in B and explain a team's more conservative recommendation. Cite both editions separately. Promoting B changes current lookup, not the guide, the team's advice or the evidence behind either quotation.

## First milestone

A person or agent imports a long technical manual, searches it immediately, quotes the right occurrence and opens the corresponding page of the archived original. After a new edition becomes preferred, the earlier quotation still leads to the earlier page. A reading copy without an original remains useful, but cannot demonstrate original verification.

This must work locally before anyone writes a summary, without a data agent, LLM, vector store, external service or separate analytics engine. A document added through the public API must be just as accessible from the CLI.

Keep one editable home for each piece of knowledge. Project knowledge goes into the project's `knowledge/` bundle unless the owner explicitly selects a team bundle. No silent fallback to a personal bundle. Applications use Knowflake's public API rather than maintaining a parallel format. Do not mix writers with the independent `second-brain` skill.

## Starting point at 0.2.2

- [Bundle](../packages/knowflake/src/knowflake/reader.py) already exposes capture, search, reading, resolution, page revision and impact. [Capture](../packages/knowflake/src/knowflake/write.py) accepts supplied text, source identity, a version, scope and an optional original archive. Preserve existing behavior for existing callers.
- [Sections](../packages/knowflake/src/knowflake/common.py) keep repeated headings separate but omit ambiguous anchors. [Reading tests](../packages/knowflake/tests/test_reading.py) show both that limitation and historical resolution. Ordinary capture chains do not select a preferred edition.
- [Search](../packages/knowflake/src/knowflake/index.py) already has lexical passage search, identifier handling and optional trigram fallback. `Bundle.eval` ranks pages, not evidence. PDF extraction, large-manual performance and passage-level citation accuracy have not been established by this design work.

## Decision map

The identifiers below follow the owner's design review. The ADRs explain the trade-offs; the spec owns observable outcomes.

| Decisions | Agreed direction |
| --- | --- |
| E1, E2 | Distinguish reading copy and capture without duplicating text. Persist the passage map outside the index. |
| E3–E5 | Prefer the first complete edition, then switch explicitly. Allow missing originals and addresses. Use one source model for documents, web pages, messages, observations and supplied text. |
| E6–E9 | Archive by SHA-256 by default when permitted. For the web keep reading copy and provenance, HTML optional. Retain address history; separate check, refresh and promotion. No implicit network access. |
| E10–E12 | Distinguish full, excerpt and unknown scope. Report integrity, provenance, extraction quality and freshness separately. Assign a portable bundle ID automatically. |
| E13, E14 | Small structural passages, retrievable hierarchy and sequential IDs within a capture. |
| E15–E18 | Markdown with versioned JSON, optional CSV for suitable tables. Preserve historical segmentation. Address tables, reliable rows and figures. SQLite is rebuildable. |
| E19–E21 | Optional structured-read accelerators. Separate quotation, search representation and context. Defer matching passages across editions. |
| E22a–c | Put the stable Knowflake URI in a relative Markdown link's title. Use bundle and capture UUIDs, a capture-local passage number and the existing source ID convention. Reader compatibility still needs checking. |
| E22d–f | Resolve by identity, report conflicting paths and generate links relative to the citing page. Use qualified references between bundles; do not discover bundles implicitly. |
| E23–E25 | Extend `Bundle.resolve()`; distinguish resolution, integrity and claim support. Never substitute evidence. |
| E26–E28 | Full integrity checks on request. Passage is the smallest durable text target. Navigate to originals with a file-and-location fallback. |
| E29–E31 | One ingest contract for CLI and Python. Keep `capture()`; generate technical identities and metadata where possible. |
| E32–E34 | Suggest possible source matches, require explicit selection or confirmation, retry without duplication. Accept originals, reading copies and supplied text. |
| E35–E36 | Portable `bundle.json` and one versioned JSON companion per structured capture, not a central passage catalog. |
| E37–E38 | Zero-based UTF-8 byte ranges in the unmodified reading text, end exclusive. Allow multiple locations with optional finer ranges. |
| E39–E40 | Separate extraction status from method. Bind the companion and separate tables by hash as well as the text and original. |
| E41 | One authoritative JSON source record per source. Generate Markdown overviews for ordinary readers; no second editable catalog. |
| E42–E43 | Deterministic candidates; reuse only an unambiguous exact repeat. Support deliberate independent sources sharing bytes. |
| E44–E46 | Separate mutable source details from fixed evidence. Allow explicit promotion despite gaps. Recover ingest independently of conversion. |
| E47–E48 | Extend the public Bundle API and provide structured ingest outcomes, distinguishing interrupted writes from extraction gaps. |
| E49–E51 | Search by source, capture or history. Resolve, verify and retrieve context. Inspect sources and promote a capture. |
| E52–E53 | Noninteractive JSON for agents. Keep a flat Python API with a CLI using the same rules. |
| E54 | Use a caller-chosen source ID for retryable independent creation. Bare `--new-source` deliberately requests a fresh identity each time. |
| E55–E56 | Accept Markdown with optional mapping, tables and assets. Adapters translate converter-specific reports; Knowflake owns stored identities, validation and preference. |
| E57 | Keep all supplied, authorized document figures with working local references, integrity bindings and available provenance. Never replace an image with its description. |
| E58 | Prefer structural boundaries. Start with a deterministic 4,000-character fallback for long unstructured prose, not a universal chunk size. |
| E59 | Default complete text originals to full; supplied transcriptions and snippets of unspecified extent to unknown. Preserve legacy capture defaults. |
| E60 | Use structured outcomes and exit codes 0 success, 1 failure or interruption, 2 usage error, 3 selection needed for new CLI contracts. Preserve legacy behavior. |
| E61 | Version portable formats independently of the package. No migration on read or preview, no silent overwrite of newer formats. |
| E62–E63 | Develop the optional `knowflake-convert` Python package in the same repository as `knowflake`. Install and build each separately. The core must work without the converter or its dependencies. |
| E64–E66 | Use local, rule-based processing and existing engines without requiring an LLM. Web acquisition is explicit. Hand off reading copies, resources and optional mappings through Gate B, not internal capture files. |
| E67–E68 | Let the document and web skills consume the package in future. Report gaps and uncertainty separately from optional human or agent review. |
| E69 | Use one uv workspace with peer packages under `packages/`, independent versions and releases. Migrate the core separately before implementing Plan 0001. |

- [ADR 0001: Source identity, provenance and immutable revisions](adr/0001-source-identity-provenance-and-immutable-revisions.md)
- [ADR 0002: Portable storage and rebuildable indexes](adr/0002-portable-storage-and-rebuildable-indexes.md)
- [ADR 0003: Stable passage identity and evidence resolution](adr/0003-stable-passage-identity-and-evidence-resolution.md)

## Order of work

**Workspace migration · 2026-12-17.** The owner authorized the separate [ADR 0004](adr/0004-independent-packages-in-one-uv-workspace.md) migration only. The core is now in [packages/knowflake/](../packages/knowflake/), with a shared root lockfile. The isolated Python 3.12 wheel passed 178 CLI self-checks and 19 unit tests. No converter package was created. See the [checkout commands](../README.md#develop-from-a-checkout).

1. **Source ingest and citation.** Use the approved R4 two-edition example to establish the baseline through the existing public surfaces before adding interfaces. This slice starts with supplied content, not a converter.
2. **Document conversion and coverage.** Start with local text-based PDF extraction. Evaluate existing document-to-Markdown workflows against the same input contract. Add selective OCR, complex layouts, Office and explicit web retrieval as needed. Do not build an OCR engine or require an agent host. No automatic crawling or synchronization.
3. **Large-manual acceptance.** Prove the first milestone on a representative manual of hundreds to over a thousand pages and a second edition. The small example alone cannot establish scale or extraction quality.
4. **Human and LLM-assisted curation.** Build on [linked drafts](../docs/how-to/linked-drafts.md), [page revisions and review](../docs/how-to/write.md). Start with explicit requests and recurring questions worth keeping. Agents use the same public interfaces as people. Show proposed changes and supporting passages together, preserve human edits and revisit affected claims without rewriting them automatically. Whether ingest should proactively suggest drafts is open. No model or editorial step is required for ingest or retrieval.
5. **Authorized multi-bundle search.** Query only explicitly registered and authorized bundles. Registration is not permission. Respect private scopes, qualify hits by bundle and version, report unavailable collections and avoid counting identical evidence twice. No filesystem discovery or automatic personal copies.
6. **Consumer snapshots.** A client may pin a reviewed page revision and its exact evidence for offline use, subject to copying rights. Neither a source update nor an editorial revision silently changes that selection. A snapshot is read-only. The request and adoption protocol remains open.
7. **Optional semantic search.** Only if measured lexical misses justify it, compare hybrid retrieval at equal hit and context budgets. LanceDB is a candidate. Keep passage references and model versions in replaceable indexes, enforce identical access scope and resolve quotations from the bundle.

A dataset description may document meaning, provenance and limitations. Try an existing page kind first. Document tables are evidence; operational row data, connections, executable schemas, data access decisions and SQL execution belong to consumers.

## Evaluation for the first milestone

Use only synthetic or redistributable fixtures in this repository. Establish expected text, edition and locations from the originals independently of generated passage IDs. Compare the CLI and Python results, not just filenames.

- Reconcile every expected page, reporting usable text, omissions, visual-only content and errors separately. Sample transcription fidelity and check critical values against the original.
- Measure passage Hit@1, Recall@5/10 and MRR@10 separately for codes, terms, natural questions, paraphrases, tables and repeated headings. Report wrong editions and duplicate evidence separately.
- Check every required component of each gold citation. Reject any falsely verified result. Include missing evidence, damaged archives, corrected copies, offline resolution and rebuild after a move.
- Measure conversion, intake, reindexing, additional-edition cost, peak memory, storage, cold/warm search and resolution latency. Establish a lexical baseline before setting performance thresholds or adding dependencies.

## Converter boundary

The [workspace decision](adr/0004-independent-packages-in-one-uv-workspace.md) keeps the shared intake format independent of both package versions.

A static review of the `document-to-markdown` workflow found reusable outputs, not a single uniform export format. Its Docling route can write Markdown with relative references under `images/`, page files and a native Docling `document.json`. Its assembly helper can mark physical pages with `<!-- source page N -->`. A run report can contain local paths; a successful extraction is still a candidate, not an attestation of accuracy.

Use the supplied reading copy and figures directly where possible. An optional adapter can translate supported page mappings, table structure, extraction methods and gaps into [the intake contract](specs/2026-12-16-0001-document-ingest.md#d14--accept-converter-output-without-depending-on-a-converter). Do not copy raw reports into the bundle, treat a filename as a schema, infer original page numbers from excerpt numbering or reuse offsets from an earlier draft. Do not require the workflow, its host or a particular parser. No conversion or reader compatibility run is implied by this review.

## Scope and compatibility review

Related research: [Hermes grounded citations](research/2026-12-17-hermes-grounded-citations.md) compares report attribution with durable passage evidence. It does not change R4.

- **Keep one resolution rule.** Today's [link parser](../packages/knowflake/src/knowflake/common.py) accepts a quoted title but returns only label, path and fragment. [Citation checks](../packages/knowflake/src/knowflake/maintenance.py) use fragments. Resolving a URI alone would leave page revision protection, graph impact and diagnostics blind to the new links. Review these together against D8.
- **Preserve existing page paths.** B8 changes the target bundle layout, not the package workspace. Current page classification, writes, linked-draft recovery, indexing and validation assume top-level page folders. Reconcile these callers and relative citations before implementing the layout. The approved wiki design does not authorize moving existing pages or implementing new kinds.
- **Keep generated navigation out of evidence.** The current note scan includes most Markdown files. A generated source overview must not compete with source passages or count as a maintained page citing every edition. A separate reader or a second editable overview is unnecessary.
- **Keep the first acceptance small.** Demonstrate a supplied manual with a figure, two editions, stable citations and interruption recovery first. R4 also requires source selection, table evidence, generated overviews and CLI/API parity. Neither the first demonstration nor R4 alone proves the large-manual milestone.
- **Compare assets on retry.** The current [capture writer](../packages/knowflake/src/knowflake/write.py) compares text and original hashes. A new structured intake must also notice a replacement diagram at the same relative path, even when no original is available.
- **Preserve CLI compatibility.** The [existing search command](../packages/knowflake/src/knowflake/index.py) returns 1 for no hits. The new JSON contract distinguishes a successful empty search from failure without changing the existing invocation.
- **Measure before adding machinery.** Keep one JSON companion per capture and reuse SQLite FTS5. Compare ordinary and identifier queries on the large corpus before considering a different serialization, incremental indexing or accelerators.

## Resume here

The owner accepted [Gate B (B1–B21)](specs/2026-12-16-0001-document-ingest.md#gate-b-portable-fields-v1) on 2026-12-17, including the [portable records](specs/2026-12-16-0001-document-ingest.md#portable-records), extensible source types and capture-local section directory. The design review is complete. The workspace migration is on `main`. The owner approved Foreman setup and [Epic #1](https://github.com/legout/knowflake/issues/1) with eight sequential issues, not execution. Obtain explicit owner authorization before dispatching [step 1](https://github.com/legout/knowflake/issues/2). Gate A (Markdown title portability) remains open before step 6 and final acceptance. No Gate A probes, implementation work, application migration or release are authorized.

Planning contract v1 (installed skill revision unknown): [vocabulary](../CONTEXT.md) and ADRs 0001–0003 above capture the terms and decisions. [R4](specs/2026-12-16-0001-document-ingest.md) owns D1–D15 and exclusions. A change to observable behavior requires a revised, approved source and a reconciled plan before execution.
