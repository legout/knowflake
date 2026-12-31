# Knowflake: one knowledge base, many readers

**2026-12-29 · Plans 0001–0005 and 0007 complete on `main` · `knowflake` 0.3.0 released 2026-12-23 · Plan 0006 integrated, final acceptance accepted 2026-12-25 · converter cleanup merged, Docling review removed and accepted on a full M03 run (#97), font-character notice done (#92), proposer spike closed with stop (#98) · `knowflake-convert` 0.1.0 released 2026-12-29.** See [Resume here](#resume-here), the [vocabulary](../CONTEXT.md) and the [current package](../README.md). The owner confirmed E1–E61, including E22a–f, and the converter and workspace decisions E62–E69 below. The owner accepted [Spec 0001 R4](specs/2026-12-16-0001-document-ingest.md) as the planning baseline and approved [Plan 0001 R1](plans/2026-12-16-0001-document-ingest.md) on 2026-12-17.

## Two ways to use the same evidence

Readers can look up an exact passage or consult a [curated wiki page](../CONTEXT.md#editorial-knowledge) that connects evidence across sources. A person or an LLM can draft an explanation, comparison or guide. Cite the relevant passages next to the claims, distinguish reported facts from editorial advice and make conflicting accounts visible. A reader must be able to go straight to the evidence without first generating a page.

For example, a guide might compare Blue's 12-minute limit in edition A with 15 minutes in B and explain a team's more conservative recommendation. Cite both editions separately. Promoting B changes current lookup, not the guide, the team's advice or the evidence behind either quotation.

## First milestone

A person or agent imports a long technical manual, searches it immediately, quotes the right occurrence and opens the corresponding page of the archived original. After a new edition becomes preferred, the earlier quotation still leads to the earlier page. A reading copy without an original remains useful, but cannot demonstrate original verification.

This must work locally before anyone writes a summary, without a data agent, LLM, vector store, external service or separate analytics engine. A document added through the public API must be just as accessible from the CLI.

Keep one editable home for each piece of knowledge. Project knowledge goes into the project's `knowledge/` bundle unless the owner explicitly selects a team bundle. No silent fallback to a personal bundle. Applications use Knowflake's public API rather than maintaining a parallel format. Do not mix writers with the independent `second-brain` skill.

## Starting point before Plan 0001 (0.2.2)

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
| E22a–c | Put the stable Knowflake URI in a relative Markdown link's title. Use bundle and capture UUIDs, a capture-local passage number and the existing source ID convention. [Gate A](https://github.com/legout/knowflake/issues/7#issuecomment-7840231234) was accepted for the tested reader set. |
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

*History: the order agreed before Plan 0001. Statements below about what does not exist yet or is not authorized describe that time. [Resume here](#resume-here) has today's state.*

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

## Scope and compatibility review before Plan 0001

Related research: [Hermes grounded citations](research/2026-12-17-hermes-grounded-citations.md) compares report attribution with durable passage evidence. It does not change R4.

- **Keep one resolution rule.** Today's [link parser](../packages/knowflake/src/knowflake/common.py) accepts a quoted title but returns only label, path and fragment. [Citation checks](../packages/knowflake/src/knowflake/maintenance.py) use fragments. Resolving a URI alone would leave page revision protection, graph impact and diagnostics blind to the new links. Review these together against D8.
- **Preserve existing page paths.** B8 changes the target bundle layout, not the package workspace. Current page classification, writes, linked-draft recovery, indexing and validation assume top-level page folders. Reconcile these callers and relative citations before implementing the layout. The approved wiki design does not authorize moving existing pages or implementing new kinds.
- **Keep generated navigation out of evidence.** The current note scan includes most Markdown files. A generated source overview must not compete with source passages or count as a maintained page citing every edition. A separate reader or a second editable overview is unnecessary.
- **Keep the first acceptance small.** Demonstrate a supplied manual with a figure, two editions, stable citations and interruption recovery first. R4 also requires source selection, table evidence, generated overviews and CLI/API parity. Neither the first demonstration nor R4 alone proves the large-manual milestone.
- **Compare assets on retry.** The current [capture writer](../packages/knowflake/src/knowflake/write.py) compares text and original hashes. A new structured intake must also notice a replacement diagram at the same relative path, even when no original is available.
- **Preserve CLI compatibility.** The [existing search command](../packages/knowflake/src/knowflake/index.py) returns 1 for no hits. The new JSON contract distinguishes a successful empty search from failure without changing the existing invocation.
- **Measure before adding machinery.** Keep one JSON companion per capture and reuse SQLite FTS5. Compare ordinary and identifier queries on the large corpus before considering a different serialization, incremental indexing or accelerators.

## Resume here

State on 2026-12-31, `main` at `ec1f325d83ace44b6543474a3e3055ed24f79bcb`.

| Plan | State |
| --- | --- |
| 0001 source ingest and citations | Complete, [Epic #1](https://github.com/legout/knowflake/issues/1) closed |
| 0002 PDF inspection, 0003 search speed, 0004 structure and layout | Complete, [#18](https://github.com/legout/knowflake/issues/18), [#22](https://github.com/legout/knowflake/issues/22) and [#30](https://github.com/legout/knowflake/issues/30) closed |
| 0005 native PDF text | Complete, [Epic #36](https://github.com/legout/knowflake/issues/36) closed |
| 0006 CPU PDF conversion | Complete through step 6h ([#52](https://github.com/legout/knowflake/pull/52)–[#57](https://github.com/legout/knowflake/pull/57), [#69](https://github.com/legout/knowflake/pull/69), [#85](https://github.com/legout/knowflake/pull/85), [#87](https://github.com/legout/knowflake/pull/87), [#89](https://github.com/legout/knowflake/pull/89), [#91](https://github.com/legout/knowflake/pull/91), [#102](https://github.com/legout/knowflake/pull/102), [#121](https://github.com/legout/knowflake/pull/121), [#127](https://github.com/legout/knowflake/pull/127)). Final acceptance [#51](https://github.com/legout/knowflake/issues/51) accepted and closed 2026-12-25. Epic [#44](https://github.com/legout/knowflake/issues/44) closed 2026-12-31 ([R6](specs/2026-12-26-0006-r6-no-second-opinion.md) removed the Docling review in [#97](https://github.com/legout/knowflake/issues/97), done, [#98](https://github.com/legout/knowflake/issues/98) closed with stop). Open: [#58](https://github.com/legout/knowflake/issues/58) (cost; Phase 2), not authorized. Cleanup [#93](https://github.com/legout/knowflake/issues/93)–[#95](https://github.com/legout/knowflake/issues/95) authorized 2026-12-26 |
| 0007 passage retrieval and S3 publication | Complete, [Epic #60](https://github.com/legout/knowflake/issues/60) closed |

**Raised digits (2026-12-30).** 0.1.0 writes a raised note digit directly after the word or number before it, so 400 with note 1 reads `4001`. The owner approved [Spec R7](specs/2026-12-30-0006-r7-raised-digits.md); [#114](https://github.com/legout/knowflake/issues/114) implemented it (Plan 0006 step 6g), merged as [PR #121](https://github.com/legout/knowflake/pull/121). Released in 0.1.1 ([#124](https://github.com/legout/knowflake/issues/124)).

**Attachments (2026-12-30).** 0.1.0 refuses a PDF with a reported attachment, which stops electronic invoices. The owner approved [Spec R8](specs/2026-12-30-0006-r8-attachments.md); [#117](https://github.com/legout/knowflake/issues/117) implements it (Plan 0006 step 6h): the pages are converted, the attachment is not opened and the result is `partial`. [PR #127](https://github.com/legout/knowflake/pull/127) is merged (`7be2422`), its installed-wheel check accepted. Released in 0.2.0 ([#131](https://github.com/legout/knowflake/issues/131)).

**Unmapped characters (2026-12-31).** Some fonts do not say which text their characters stand for, so a printed label can be wrong in the reading copy. [#104](https://github.com/legout/knowflake/issues/104) adds a notice and `partial` where PDFium reports it, with no repair; merged as [PR #136](https://github.com/legout/knowflake/pull/136) and closed. Released in 0.2.1 ([#137](https://github.com/legout/knowflake/issues/137)).

**Released.** `knowflake` 0.3.0 on 2026-12-23. `knowflake-convert` 0.1.0 on 2026-12-29 ([#106](https://github.com/legout/knowflake/issues/106), [PyPI](https://pypi.org/project/knowflake-convert/0.1.0/), tag `convert-v0.1.0`), 0.1.1 on 2026-12-30 ([#124](https://github.com/legout/knowflake/issues/124), [PyPI](https://pypi.org/project/knowflake-convert/0.1.1/), tag `convert-v0.1.1`), 0.2.0 on 2026-12-30 ([#131](https://github.com/legout/knowflake/issues/131), [PyPI](https://pypi.org/project/knowflake-convert/0.2.0/), tag `convert-v0.2.0`), 0.2.1 on 2026-12-31 ([#137](https://github.com/legout/knowflake/issues/137), [PyPI](https://pypi.org/project/knowflake-convert/0.2.1/), tag `convert-v0.2.1`).

**Verified since:** 0.3.0 against a real S3 provider, Cloudflare R2 ([#83](https://github.com/legout/knowflake/issues/83)). Total request counts were not measured.

**Not verified:** `knowflake` on platforms other than the tested Linux aarch64 with Python 3.12. The converter suite also passed on a GitHub Linux x86_64 runner; other platforms are untested.

**What [#51](https://github.com/legout/knowflake/issues/51) established.** The [full M03 run](https://github.com/legout/knowflake/issues/51#issuecomment-8079301456) on `09edb70` finished in 1 h 40 min: all 1,456 pages once and in order, 782 bookmark-confirmed headings, 288 tables as CSV, every checked Markdown and native range resolved, and Core sections under the right CPU headings. 1,365 pages stay `partial`, most with a visible structure gap. Docling reviewed 470 pages in 57 min and settled 11 (footer and running-header order); RapidOCR took 32 min on 613 pages. Follow-ups, not blocking: the chapter numeral before its title (page 25), a caption separated from its figure by the footer (page 1057), private-use font characters in [#92](https://github.com/legout/knowflake/issues/92).

**Converter review 2026-12-26.** Byte ranges, escaping, CSV, the R5 table logic, heading matching, per-page memory and the validation before publication hold against the spec. The complexity is architectural: two design generations in one package (the Spec 0004 `inspect`/`analyze`/`extract` tools and the 0006 `convert` pipeline), three ordering paths per page with the heading placement written three times, and a Docling second opinion that costs 57 % of the run for 11 pages. Three operational holes: publication depends on an exclusive rename that is checked only after the whole run, a fatal conversion keeps no cause, and `inspect` echoes stray arguments.

**`analyze` retired ([#93](https://github.com/legout/knowflake/issues/93)).** `knowflake-convert analyze` and `analyze_pdf` are removed ([Spec 0004 R4](specs/2026-12-19-0004-pdf-structure-and-layout.md)); `inspect`, `extract` and `convert` are unchanged.

**Next:**

1. Cleanup, authorized by the owner on 2026-12-26: [#93](https://github.com/legout/knowflake/issues/93) retire `analyze` (done), [#94](https://github.com/legout/knowflake/issues/94) simplify conversion (done), [#95](https://github.com/legout/knowflake/issues/95) preflight publication and keep fatal causes (done). Lanes and dispatch: the foreman. Stop before each merge.
2. [#97](https://github.com/legout/knowflake/issues/97) removed the Docling second opinion ([Spec 0006 R6](specs/2026-12-26-0006-r6-no-second-opinion.md), done): merged as [PR #102](https://github.com/legout/knowflake/pull/102), and its full M03 run passed with 46 min, 1.51 GB peak, 782 headings, 288 tables and 1,376 `partial` pages.
3. [#92](https://github.com/legout/knowflake/issues/92) (done): pages with private-use characters say so and are `partial`, merged as [PR #103](https://github.com/legout/knowflake/pull/103).
4. [#98](https://github.com/legout/knowflake/issues/98) (spike, closed): **stop**. The note on table and order proposers is in [PR #105](https://github.com/legout/knowflake/pull/105); there is no Spec 0006 R7 for a model.
5. [#108](https://github.com/legout/knowflake/issues/108) (done): Ctrl-C reliably stops `extract` and `convert`, merged as [PR #109](https://github.com/legout/knowflake/pull/109), `main` at `113557c1f035cd7e5fdfc2f5718c6a199388d4d2`.
6. The converter release ([#106](https://github.com/legout/knowflake/issues/106)) is done: merged as [PR #107](https://github.com/legout/knowflake/pull/107), checked with a fresh install from PyPI.
7. Measurements of 2026-12-29, both closed without a change: [#110](https://github.com/legout/knowflake/issues/110) (drawn tables that only the text parser disputes, note in [PR #113](https://github.com/legout/knowflake/pull/113)) and [#111](https://github.com/legout/knowflake/issues/111) (faster text recognition, note in [PR #115](https://github.com/legout/knowflake/pull/115)).
8. [#114](https://github.com/legout/knowflake/issues/114) (done): raised digits, merged as [PR #121](https://github.com/legout/knowflake/pull/121).
9. Measurements of 2026-12-30, owner decisions the same day. [#118](https://github.com/legout/knowflake/issues/118) (closed, note in [PR #122](https://github.com/legout/knowflake/pull/122)): the notice, its codes and `partial` stay; the owner approved a clearer wording, [#129](https://github.com/legout/knowflake/issues/129). [#120](https://github.com/legout/knowflake/issues/120) (closed, note in [PR #123](https://github.com/legout/knowflake/pull/123)): no headings without bookmarks.
10. [#117](https://github.com/legout/knowflake/issues/117) (done): PDFs with an attachment, merged as [PR #127](https://github.com/legout/knowflake/pull/127), installed check accepted. [#119](https://github.com/legout/knowflake/issues/119) (drawn tables that only LiteParse disputes) is closed: its note is merged and Spec 0006 R5 stays unchanged. The notice wording [#129](https://github.com/legout/knowflake/issues/129) is merged as [PR #130](https://github.com/legout/knowflake/pull/130) (`85f391c`). `knowflake-convert` 0.2.0 with #117 and #129 is released ([#131](https://github.com/legout/knowflake/issues/131)). The measurement [#128](https://github.com/legout/knowflake/issues/128) (names split at a line end in table cells) is closed: note in [PR #133](https://github.com/legout/knowflake/pull/133), the spelling stays. No further work is approved.
11. [#104](https://github.com/legout/knowflake/issues/104): measured ([note](research/2026-12-31-wrong-character-codes.md), 606 of 11,584 pages) and implemented as a notice, no repair, merged as [PR #136](https://github.com/legout/knowflake/pull/136) and closed. `knowflake-convert` 0.2.1 with it is released ([#137](https://github.com/legout/knowflake/issues/137)). Not authorized: [#58](https://github.com/legout/knowflake/issues/58).

Anything further, including steps 4–6 of the [order of work](#order-of-work), needs its own approval.

## Work so far

*History. Approvals, limits and "not authorized" statements below applied at the time they were written.*

[Epic #1](https://github.com/legout/knowflake/issues/1) closed after steps 1–7 merged in order and the [integrated offline journey](https://github.com/legout/knowflake/issues/9#issuecomment-7846074788) passed on `7304a1b`. Gate A was accepted before step 6; [Gate B](specs/2026-12-16-0001-document-ingest.md#gate-b-portable-fields-v1) remains the producer/consumer boundary. This was not a release or a large-manual quality claim.

The [document catalogue](research/2026-12-19-conversion-corpus-and-tools.md) and [local conversion pilot](research/2026-12-19-conversion-pilot.md) motivate [Spec 0002 R1](specs/2026-12-19-0002-pdf-inspection.md): inspect one local PDF, account for every physical page and check bookmark destinations before choosing a parser. The owner approved R1 on 2026-12-19, including the positional rule and `pypdfium2` as the converter's only runtime dependency. The owner approved [Plan 0002 R1](plans/2026-12-19-0002-pdf-inspection.md) and tracker preparation. The [retrieval profile](research/2026-12-19-retrieval-profile.md) identified two bottlenecks. The owner prioritised passage search performance before converter dispatch. The owner approved [Spec 0003 R1](specs/2026-12-19-0003-passage-search-performance.md) including its measurement gate. The owner approved [Plan 0003 R1](plans/2026-12-19-0003-passage-search-performance.md) and Foreman execution before Plan 0002. The [performance gate](https://github.com/legout/knowflake/issues/25#issuecomment-7867875752) passed at `7b5562f` (16.71× and 11.09× on the two synthetic sources). The [offline two-wheel gate](https://github.com/legout/knowflake/issues/21#issuecomment-7869112207) passed at `69f3509` on Linux aarch64 with Python 3.12.8. Both epics are closed. Inspection does not produce Markdown or assign tables to sections. Other platforms, real-world boundary precision and retrieval relevance remain unverified. No PyPI release or skill changes.

The owner approved [Spec 0004 R1](specs/2026-12-19-0004-pdf-structure-and-layout.md) for planning on 2026-12-19. The owner subsequently approved [Plan 0004 R1](plans/2026-12-19-0004-pdf-structure-and-layout.md) and Foreman execution, including up to two targeted correction rounds per PR. For PR #34 only, the owner authorised a third correction and [Spec 0004 R2](specs/2026-12-19-0004-pdf-structure-and-layout.md): validate local boxes, use effective PDFium geometry for inherited boxes, never import page graphs. After the [real-table comparison](research/2026-12-19-real-table-comparison.md), the owner approved keeping line hints and deferring grid reconstruction. The owner approved [R3](specs/2026-12-19-0004-r3-grid-resolution.md) and factory continuation on 2026-12-20. [PR #34](https://github.com/legout/knowflake/pull/34) merged at `7678b6a`; [PR #35](https://github.com/legout/knowflake/pull/35) merged at `4504d48`. [Integrated offline acceptance](https://github.com/legout/knowflake/issues/33#issuecomment-7884090070) passed on `4504d48` (Linux aarch64, Python 3.12.8). M03: all 1,456 pages, identical strict inspection, inspect/analyze 9.83/42.77 s, peak RSS 331,168/1,059,344 KiB including JSON production. Single-document observations only. No release. The [heading and layout probes](research/2026-12-19-heading-and-layout-probes.md) are evidence, not acceptance thresholds. Candidate coverage is not accuracy. No new glossary entry or ADR proposed; analysis observations are local to the report.

## Native PDF extraction (0005) · completed 2026-12-20

The owner chose to grow a common document model in stages (“B ist freigegeben”), starting with native page text, positions and provenance, and approved [Spec 0005 R1](specs/2026-12-20-0005-native-pdf-text-extraction.md) and [Plan 0005 R1](plans/2026-12-20-0005-native-pdf-text-extraction.md). Sections, tables, images and relationships follow only as their behavior is defined. [Epic #36](https://github.com/legout/knowflake/issues/36) and #37–#40 are closed; [#41](https://github.com/legout/knowflake/pull/41), [#42](https://github.com/legout/knowflake/pull/42) and [#43](https://github.com/legout/knowflake/pull/43) merged at `38c1192`, `38b1da2` and `617b395`. No additional runtime dependency or release.

[Offline acceptance](https://github.com/legout/knowflake/issues/40#issuecomment-7892540681) and the [fixture, placement checks and measurements](https://github.com/legout/knowflake/issues/40#issuecomment-7892979837) passed at `617b395` on Linux aarch64, Python 3.12.8. One of 55 corpus inputs required a password. Some character positions could not be verified independently. Native extraction does not establish reading order, table relationships or safe redaction. Further structure or parser work needs separate approval.

[Native page text and text span](../CONTEXT.md#document-extraction) distinguish extraction observations from passages. ADR 0004 still governs the package boundary.

## Local CPU PDF conversion (0006) · integrated, accepted 2026-12-25

[Spec R1](specs/2026-12-21-0006-cpu-pdf-conversion.md), amended by [R2](specs/2026-12-21-0006-r2-page-only-conversion.md), [R3](specs/2026-12-21-0006-r3-selective-docling-review.md), [R4](specs/2026-12-24-0006-r4-confirmed-headings.md), [R5](specs/2026-12-25-0006-r5-tables-on-their-own.md) and [R6](specs/2026-12-26-0006-r6-no-second-opinion.md), and [Plan 0006](plans/2026-12-21-0006-cpu-pdf-conversion.md) own the contract. Steps 1–6 ([#52](https://github.com/legout/knowflake/pull/52)–[#57](https://github.com/legout/knowflake/pull/57)) and 6a ([#59](https://github.com/legout/knowflake/issues/59), [#69](https://github.com/legout/knowflake/pull/69)) are integrated. Final acceptance [#51](https://github.com/legout/knowflake/issues/51) was rejected at `396fc3a` for missing headings and [accepted](https://github.com/legout/knowflake/issues/51#issuecomment-8079301456) at `09edb70` on 2026-12-25 after steps 6b–6e. The [2026-12-26 research round](research/2026-12-26-long-pdf-pipelines-on-cpu.md) prepared the owner's decision of 2026-12-26 to remove the Docling review ([#97](https://github.com/legout/knowflake/issues/97)). See [Resume here](#resume-here).

## Passage retrieval and publication (0007) · completed 2026-12-23

The owner approved [ADR 0005](adr/0005-passage-retrieval-backends.md), [ADR 0006](adr/0006-read-only-bundle-publications.md), [Spec 0007 R1](specs/2026-12-22-0007-passage-retrieval-and-publication.md) and [Plan 0007 R2](plans/2026-12-22-0007-passage-retrieval-and-publication.md): optional local SQLite (with `sqlite-vec`) and LanceDB passage search, local E5-small and explicit read-only [bundle publications](../CONTEXT.md#sources-and-versions) on S3. [Epic #60](https://github.com/legout/knowflake/issues/60) and #61–#68 are closed; [#70](https://github.com/legout/knowflake/pull/70)–[#76](https://github.com/legout/knowflake/pull/76) and [#78](https://github.com/legout/knowflake/pull/78) are merged, ending at `5a50dd85`. The [integrated acceptance](https://github.com/legout/knowflake/issues/68#issuecomment-8003166884) used synthetic data and a local S3 emulator. No release or live-provider claim.
