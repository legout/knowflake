# 0001 · Source ingest and verifiable citations

**R4 · Accepted by the owner for planning on 2026-12-16.** Approval covers D1–D15 and the worked cases as the source for [Plan R1](../plans/2026-12-16-0001-document-ingest.md). It does not authorize implementation, probes or tests.

A reader can search a supplied manual immediately, quote one occurrence and locate the corresponding original page. A later edition must not change the answer to an old citation. When only a transcription is available, a reader can still quote it and see what cannot be checked.

See the [direction and decision map](../handoff.md), [vocabulary](../../CONTEXT.md) and ADRs on [identity](../adr/0001-source-identity-provenance-and-immutable-revisions.md), [storage](../adr/0002-portable-storage-and-rebuildable-indexes.md) and [passages](../adr/0003-stable-passage-identity-and-evidence-resolution.md). R4 consolidates E1–E61. D1–D13 cover intake, evidence and public interfaces. D14–D15 cover converter inputs and preservation of figures. This is the planning baseline, not documentation for the released package.

## Scope

The CLI and public Python API expose the same outcomes in one explicitly selected bundle. No generated article, embedding model, network connection or application is needed. A successful searchable intake makes its passages available without a second indexing command.

| Input | What the reader can expect |
| --- | --- |
| Plain text or Markdown original | Use the supplied text directly. Preserve the original bytes when permitted. |
| PDF or other binary original with a supplied reading copy | Search the reading copy. Navigate to original locations to the extent the supplied mapping supports them. |
| Reading copy or supplied statement alone | Search and cite the supplied text even without a filename, URL or original hash. |
| Supplied web content | Keep the captured text, known provenance and location history. No live fetch is needed. |
| Binary original without readable content | Report the missing reading copy. Archival alone is not searchable intake. |
| Only a reference, or no permission to retain text | No local text evidence. A link alone never qualifies as a capture of that content. |

This slice consumes supplied text, structure, coverage information and local assets. It does not need a converter to read or verify a finished bundle. Automatic PDF, Office, OCR and web conversion, bulk ingestion, large-manual benchmarking, cross-bundle discovery, vector ranking, automatic passage matching across editions and consumer snapshots are separate work. A revision of a maintained recommendation alone belongs to the later editorial contract.

## Acceptance criteria

### D1 · Preserve the original and the limits of provenance

- With permission to retain the original, archive its exact bytes by default. Verify the bytes actually kept against the original SHA-256. Record a separate digest of the exact reading text retained in the capture (D11, D15). Removing the input must not break access to the archived copy.
- Reuse identical archived bytes within the bundle without merging sources. Keep the publisher's edition separate from both digests. A hash, name or address alone is not an archive.
- If the original is unavailable or copying it is prohibited, allow permitted reading text alone. Preserve the supplied attribution and distinguish an original never archived from one expected but missing. Do not infer the original hash from a transcription.
- A full capture may hold the reading copy directly. Bind the versioned JSON companion, separate tables and document assets to the capture and exact content they describe. Neither a disposable index nor a second copy of the text is required to reconstruct the passage map.

### D2 · Find and cite the right occurrence

- Preserve the section hierarchy. Address paragraphs and numbered items with their continuations independently where structurally distinguishable. Retain nested context and coherent blocks. A page break changes the locator, not necessarily the passage.
- Prefer reliable supplied structure, then Markdown headings, paragraphs, lists and other coherent blocks. For unstructured prose longer than 4,000 Unicode code points, split at the last sentence boundary within that limit, otherwise the last word boundary, otherwise the limit itself. Repeat without dropping or duplicating text. For example, 4,001 consecutive letters yield 4,000 letters followed by a single letter. Count code points for splitting but store UTF-8 byte ranges (D11). Do not cut a table or code block to meet this initial evaluation limit.
- Assign sequential passage IDs within a capture. The portable identity is bundle ID, capture ID and passage ID. It resolves to the source and, when known, original revision. Two occurrences remain distinct even if heading, chapter number, list number and text all match.
- Persist passage boundaries and locators, not just parser settings. Rebuilding an index or changing the ranking must not change citations. Deliberate resegmentation creates another capture even if the original and reading text are unchanged.
- Search can use section names and broader windows. Return the exact passage separately from optional neighbors, section or parent context. Do not insert search terms or inherited headings into the quotation.
- Show known chapter path, one-based PDF page, printed label, item, table, row and figure as applicable. Preserve multiple locations and nonnumeric labels such as `iv` or `A-12`. Never manufacture a printed page from a PDF offset. For unpaginated sources use the supplied natural locator, such as a section or line range.

### D3 · Account for coverage and extraction limits

- Record scope as `full`, `excerpt` or `unknown`. Default a fully read plain text or Markdown original to `full`. A transcription, stdin or supplied text of unspecified extent defaults to `unknown`, even if saved as a Markdown file. Honor an explicit scope or an attributable conversion report declaring the extent; a known excerpt remains an excerpt.
- Independently record expected units when known, the supplied text-to-location mapping, extraction method and reported limitations. Declared scope does not prove coverage. The legacy `capture()` default remains `excerpt`.
- Given an expected page range, account for every page. Distinguish usable text, partial or broken extraction, visual-only content, confirmed blank pages, failed extraction and unaccounted pages. Flag gaps and inconsistent mappings. Unknown extent or missing mapping must not yield a claim of complete coverage or a guessed locator.
- Distinguish a supplied location from one checked against an original. OCR or a successful hash check alone does not establish transcription accuracy.
- Make a documented figure or table discoverable by its supplied label or caption. A drawing can support a reference to its location, not a fabricated text value. If only a caption is searchable, identify it as such.
- A miss means no matching evidence was found in the searched material. Report relevant known coverage gaps rather than asserting the information does not exist in the source.

### D4 · Keep history and choose the current capture explicitly

- If there is no preference, automatically prefer the first full capture whose expected content is accounted for without known extraction gaps. Confirmed blank and visual-only pages count as accounted for. Partial, failed, missing or unknown coverage does not. A full non-paginated text original can be accounted for directly; declaring a PDF transcript full is not sufficient.
- An excerpt, material of unknown scope or a capture with coverage gaps never becomes preferred automatically. A reader may explicitly promote any of these after intake finishes. An interrupted write is not eligible. Preserve its scope, warnings and page gaps in current results. A later complete intake must not displace an explicit choice.
- If no capture is preferred, keep the source's available captures searchable and mark them as not preferred. With a preference, default source lookup uses that capture only. Never fill gaps silently from an older edition.
- Adding another edition, an older document or a corrected reading copy does not silently change the preferred capture. Expose the new capture for explicit lookup and historical search. Promotion changes ordinary current lookup, never saved citations. A preferred capture is not proof of external freshness.
- A new original revision and a corrected transcription of an existing revision are distinct events. Neither may borrow another edition's reading copy. A correction preserves the old wording and its original binding.
- Update the source record for a changed display title, publisher, address or preference. Archiving bytes later that match an already bound original digest changes availability, not identity. Do not retroactively assert an unknown binding. Changes to quoted text, supplied image or table content, historical attribution, page mapping, passage structure or coverage require a distinct capture.
- Identify maintained pages that depend on the older evidence through the existing impact capability. Do not rewrite those pages, mark every claim false or assume a corresponding passage in a new edition.

### D5 · Retry safely

- Repeating the same intake for the same source must converge on one usable capture and one archived copy of identical original bytes when permitted. Compare the original revision, reading content, supplied asset bytes and associations, scope, coverage, passage map and provenance. Ignore differences due solely to Knowflake's choice of storage paths. A new attempt time or changed location alone must not create another content capture.
- After interruption, previously usable evidence remains resolvable. A partial archive, uncopied required figure, missing companion or unfinished index update must not be reported as a successful searchable import.
- Recovery here starts from supplied inputs. Whether a converter can resume OCR is a separate concern. A completed intake with extraction gaps is not an interrupted write.
- Consider a stop after copying the original, after publishing capture material and during index replacement. On retry, reuse matching completed work, finish missing steps including indexing, and never overwrite unrelated or conflicting bytes. A duplicate result alone is insufficient if the first attempt left search incomplete.

### D6 · Identify the source without guessing

Generate portable bundle, source and capture identities as needed. A bundle move preserves identity. Accept known title, author, edition, source type, attribution, address and capture or retrieval time. Distinguish supplied facts from unknowns. Do not require a fictitious address for a personal observation.

Apply these rules in order, within the caller's authorized scope:

1. An explicit source ID selects or establishes that identity. For retryable independent creation, supply a fresh ID and repeat it on retry, even after losing the response. Bare `--new-source` bypasses matching and requests another source on every invocation, not an idempotent retry. Reject `--new-source` together with `--source-id` before writing. Independent sources may share archived bytes.
2. Within the selected source, or across visible sources if none was specified, reuse a single unambiguous exact repeat as defined by D5. Compare the submitted evidence and attribution, not freshly generated IDs. A byte match alone is insufficient. Multiple matching sources require a choice.
3. Without a selected identity or exact repeat, suggest candidates deterministically from equal original or reading hashes and known addresses. Matching titles and filenames are weak hints. Do not use fuzzy or semantic similarity. No match means a new source.
4. For candidates, allow the reader to select a source, create an independent one or cancel. An unresolved choice creates no capture and changes no preference. The API and noninteractive CLI return the candidates; the caller resubmits the decision. A redirect by itself does not authorize an association.

**Address history.**

- Keep the address at capture time. A confirmed move can add a current address without rewriting historical provenance. A web capture can record the requested and final safe addresses, retrieval time and documentation version when known. HTML archival is optional. Do not persist credentials or temporary access links.
- Checking a location, taking a fresh capture and promoting it are distinct actions. Ordinary search and resolution never contact the network. A later outage or removal does not invalidate retained text or establish that a different page is the same source.

### D7 · Resolve evidence without substitution

Extend `Bundle.resolve()` and expose equivalent evidence through the CLI. A passage result identifies the citation, source, edition when known, capture, exact text or visual reference, locators, preference and limitations. Distinguish integrity, provenance, extraction quality and freshness. A passage is the smallest durable text target; a shorter quotation can be checked against it without a separate identity.

| Condition | Required result |
| --- | --- |
| Original never retained | Return intact reading text and its provenance limits. |
| Expected original missing or hash mismatch on verification | Distinguish missing from changed. Return intact reading text if available, but no verified original. |
| Bound text changed or passage map damaged | Do not attest a quotation or locator that relies on the broken binding. Explain the failure. |
| Expected image missing or changed | Identify the affected figure and gap. Do not present another image, caption or generated description as the verified visual evidence. |
| Unknown passage, unavailable bundle or denied access | Do not substitute another target or expose protected content. |
| A later edition is preferred | Return the cited capture and indicate its historical status. |

Resolution locates evidence. Explicit full verification checks the bound material, including the original if retained. Ordinary search need not hash a large archive. Distinguish an earlier check and its time from a check performed now. No integrity result certifies that a claim follows from the evidence.

### D8 · Keep citations usable outside Knowflake

Generate the relative link from the citing page. Its destination opens the reading copy in an ordinary Markdown reader; an optional unique heading fragment can help navigation. Put the fixed identity in the quoted link title: `knowflake://<bundle-uuid>/<capture-uuid>/<passage-id>`. The URI needs no local path or separate source lookup by the caller.

```markdown
[Manual A, printed p. 1](../sources/manual-a.md "knowflake://bc46dbcb-790b-49fa-9114-73152ae170b3/14573e90-fc73-4e31-b467-350004ff0c97/p000042")
```

- A bundle move preserving the layout keeps both routes. If the file moves inside the bundle, resolve the identity and flag the stale link. If the path now names another capture, report the conflict. Never return the other capture's text.
- An invalid, missing or inaccessible target of a present Knowflake URI cannot fall back to the file, heading or preferred capture. Cross-bundle references use the qualified URI; this slice does not search for or open another bundle.
- If an editor removes the title, the remaining link has only ordinary file or legacy heading semantics. Without a previous version there is no basis for reconstructing the lost identity. During managed revision, losing or replacing a bound URI counts as removing that evidence even if the file link remains.
- Reading a maintained page, validating it, reporting impact and resolving the citation must agree about the bound target. Ordinary descriptive link titles remain ordinary titles.
- Provide the authorized archived file and known location even if a viewer cannot jump there. Exact scrolling outside Knowflake and viewer integration are not required. Opening a live address is always a separate action.

### D9 · Preserve table meaning

Keep small tables in Markdown. A large rectangular table may live in a referenced CSV when that preserves its meaning. Search must still find its contents. Given two rows with the same code in different tables, a row citation must distinguish the table, row and capture. Preserve literal identifiers such as `0012`.

Offer row-level evidence only for reliably mapped rows. If merged cells, footnotes or visual associations cannot be preserved, expose the table location and limitation instead of inventing cell associations. No general SQL interface is required.

### D10 · Preserve existing bundles and public behavior

Keep ordinary `Bundle.capture()`, excerpt capture, existing archive layouts and valid path or heading citations usable without forced migration. An ambiguous legacy anchor still fails rather than selecting the first match. Do not claim original verification for a legacy capture lacking an archive.

New bundles receive an ID at initialization. Assign a legacy bundle its missing ID only when executing its first authorized structured intake. Opening, resolving, previewing, returning candidates or cancelling selection does not assign an ID, migrate files or rebuild indexes. Do not resegment old captures as a side effect.

Use integer schema versions starting at 1 independently of the package version. Report unsupported versions rather than overwriting them or treating them as absent. An explicit rebuild restores searchable views from the portable materials. CLI and Python must agree on identity, preferred versus historical results, quotations, locations and failure conditions. Existing visibility and authorization rules apply to both.

### D11 · Preserve a portable, inspectable bundle

| Material | Authority and binding |
| --- | --- |
| `bundle.json` | Format version and automatically assigned bundle UUID. A move or clone of the same bundle retains its ID. No machine paths or local access settings. |
| Source record | One authoritative JSON file per logical source: version, source ID, current description, addresses and optional preferred capture UUID. Retain the existing source ID convention. Derive edition membership from captures. |
| Capture Markdown | Existing readable text and capture metadata, including source ID, capture UUID, scope, known original digest, text digest and companion digest. |
| Capture companion | One versioned JSON document beside each structured capture. Bind the capture UUID and text digest. Store section hierarchy, passage IDs, ranges, locators, coverage, table and figure references. No second copy of the passage text. |
| Separate table | A capture-bound reference to a portable CSV with table identity, digest and available row locations. A row is not a byte range in the enclosing Markdown. |
| Figure | Retained local bytes with capture-bound relative reference, digest, occurrence and known source location. Captions and generated descriptions have distinct provenance. |
| Derived views | Regenerate human-readable Markdown source overviews and SQLite search indexes. Removing either must not lose addresses, preference or any passage identity. An overview is navigation, not a second source, editorial page or independent citation. |

Use SHA-256 over the actual stored bytes: the capture binds the companion; the companion binds the text, tables and retained images. No file contains its own digest. Changing only a page label in the companion, a row in a CSV or the bytes of a referenced image must fail the corresponding integrity check. These bindings detect inconsistency, not coordinated forgery.

Text ranges are zero-based, start inclusive and end exclusive, on UTF-8 character boundaries in the exact captured reading text. Exclude wrapper metadata, generated headings and footers. Preserve line endings. In `Höhe: 12 m.`, the whole text occupies bytes [0, 12) and `12` occupies [7, 9). Reject out-of-range or split-character boundaries. A multi-page passage can carry finer ranges per location in the same coordinate system. Without reliable offsets, report the known pages only.

For paginated inputs keep expected page count when known, unit status, extraction method and reported issues. Status is one of `text`, `partial`, `visual_only`, `blank`, `failed`, `unknown`; method is independently `native`, `ocr`, `manual`, `vision`, `mixed` or `unknown`. Missing expected units remain visible as gaps. An unreadable or unsupported companion is not a legacy capture: do not regenerate its historical boundaries by guessing.

### D12 · Expose one public contract

Keep the flat Python `Bundle` interface. The CLI uses the same decisions and results. The following proposed calls show the intended surface, not exhaustive signatures. CLI examples omit the selected bundle and the `knowflake` prefix.

| Python | CLI | Observable outcome |
| --- | --- | --- |
| `ingest(path, reading_copy=..., metadata=..., source_id=..., edition=...)` | `ingest FILE --reading-copy TEXT --metadata MAP --source-id ID --edition LABEL` | Take a reading copy and optional intake mapping (D14), not a stored companion. Text originals can use the file alone. |
| `ingest(path, reading_copy_only=True, original_name=...)` | `ingest TEXT --reading-copy-only --original-name NAME` | Keep a transcription, not a fictitious archived original. The name is optional. |
| `ingest(text=..., title=..., scope=...)` | `ingest - --title TITLE --scope excerpt` | Accept supplied text or stdin without an address. |
| `ingest(path, new_source=True)` | `ingest FILE --new-source` | Request an independent identity under D6. |
| `search(q, passages=True, source_id=...)` | `search QUERY --passages --source-id ID` | Restrict hits to one source. Preserve existing page versus passage modes. |
| `search(q, capture_id=...)` or `search(q, history=True)` | `search QUERY --capture-id ID` or `search QUERY --history` | Target one capture regardless of preference, or include history. History does not override private scope or replace the existing `--all` status filter. |
| `read(path)` | `read PATH` | Inspect the requested document. |
| `resolve(citation, verify=True)` | `evidence CITATION --verify` | Resolve and check integrity. Omit verification for ordinary resolution. This is not the editorial `verify(path, by=...)` operation. |
| `context(citation, scope=...)` | `context CITATION --scope section` | Request `neighbors`, `section` or `parent` within the cited capture. Keep added context distinct from the quote. |
| `cite(citation, from_page=...)` | `cite CITATION --from-page PATH` | Return the Markdown citation relative to that page. |
| `sources()`, `source(source_id)` | `sources`, `source ID` | List sources or inspect one with captures, edition labels, coverage, archive state and preference. Distinguish captures from original revisions. |
| `promote(capture_id)` | `promote CAPTURE_ID` | Persist the explicit choice for that source only; show retained warnings. |

A passage hit provides the citation, source and capture identity, edition when known, heading context, snippet, available locations, preference and relevant warnings. The snippet is not the quotation. Preserve the existing `evidence PATH` JSON output, `capture()` defaults and legacy search behavior for unstructured captures.

### D13 · Make results usable without prompting or parsing prose

An ingest result exposes `status`, `source_id`, `capture_id`, `path`, `preferred`, `coverage`, `warnings` and `candidates` where applicable. Paths into the bundle are relative. Do not claim a capture ID or preference before one exists.

| Status | Meaning |
| --- | --- |
| `created` | New capture is searchable, even if the coverage report contains gaps. |
| `reused` | The matching capture is usable, including after any necessary recovery. |
| `needs_selection` | Candidates are available; no choice or write has been made. |
| `error` | Rejected request or failure. Supply a stable machine-readable `code` and a human-readable `message`, for example `reading_copy_required` for a PDF without reading text. |
| `incomplete` | Intake started but did not finish. Report how to retry, not a searchable success. A hard interruption may return nothing; D5 applies on retry. |

Support `--json` on ingest and the new or extended query commands. Emit one machine-readable result or error on stdout, progress only on stderr, no prompts. Preserve existing defaults otherwise. Invalid input, denied access and an interrupted write are not search misses. Return structured error information without unnecessary local paths or private candidate details.

For new commands and the new JSON mode, use exit 0 for success (including an empty hit list), 1 for a failed or incomplete operation, 2 for invalid CLI usage and 3 when selection is required. Returning candidates is not success. A completed intake with coverage warnings is success. Preserve existing invocations, including the legacy plain search miss and `evidence PATH` output.

### D14 · Accept converter output without depending on a converter

A Markdown reading copy is sufficient for text intake. A producer may supply a separate original, an optional JSON mapping, CSV tables and local images. No mandatory export directory, engine installation or run log. In particular, a converter's `document.json` is not a Knowflake companion merely because it sits beside `document.md`.

| Supplied when available | Knowflake's responsibility |
| --- | --- |
| Reading text, headings and proposed ranges | Validate against the exact text. Assign passage IDs and record final boundaries. |
| Original digest, physical page map, printed labels, page count, method and issues | Check the digest against supplied bytes when available. Preserve known gaps and distinguish excerpt numbering from original pages. |
| Table and figure occurrences, relative resources, captions and optional crop locations | Keep the relationships, validate the resources and compute stored digests. |
| Tool name, version and review information | Retain relevant provenance, not machine paths, credentials or entire working reports. A tool's success does not certify coverage or accuracy. |

An adapter translates native reports into these inputs. It need not generate a source record, stored companion or search index. Only the authorized caller selects a source or requests promotion. Converter metadata cannot set bundle, capture or passage identities, overwrite stored material or change preference.

Use the same range and location conventions as D11. Page markers can inform a mapping, but a marker alone proves neither coverage nor correct original numbering. If an excerpt's first page corresponds to PDF page 37, report 37 only with a supported mapping. Otherwise leave the original page unknown. Never reuse positions from a superseded draft. Reject contradictory hashes or invalid ranges rather than attaching them to different content.

### D15 · Retain supplied figures as evidence

A producer need not render every page or extract every image. **Once supplied, each authorized document figure must be retained**, including diagrams and screenshots without captions. This applies even when no original is available.

- Keep the image bytes unchanged and ordinary relative Markdown embeds usable after removing the input directory and moving the bundle. Retain the figure's occurrence, label, caption, page and crop provenance where supplied. Repeated filenames in different captures must not collide. Multiple occurrences may share bytes but keep their own locations.
- Prefer preserving the supplied relative layout. If a link must change, keep any archived original unchanged and bind the final reading text, digest and all byte ranges together. Changing the length of an image destination must not move a quotation onto the wrong text. Never rewrite a historical capture in place.
- Only take resources within the authorized input set. A Markdown reference is not permission to read unrelated files, follow a symlink outside that set or fetch a remote image. If a supplied required asset cannot be copied, report the failure and allow retry; do not silently publish a text-only success. If no image was supplied, retain any known locator and report the limitation without fabricating a file.
- Keep source pixels, original caption, OCR and generated interpretation distinguishable. A generated description is never an original quotation. No automatic captioning, image embeddings or whole-document page rendering are required.

## Worked acceptance example

Use a synthetic eight-page manual. In edition A, two sections named “Limits” each start with item 1. PDF page 3 (printed 1) says “Blue: 12 minutes”; PDF page 7 (printed 5) says “Green: 20 minutes”. Page 8 is a drawing labeled “Figure 1” with no extractable value. Supply the figure as a relative Markdown embed followed by the caption “Figure 1: Layout”. Edition B changes only Blue to 15 minutes.

1. Supply A with a full-scope reading copy, the local figure, a known source address and all eight pages accounted for. Remove the inputs. Before any synthesis, find both items, save their distinct citations and open the correct archived pages. A hit on the right file alone fails.
2. In a separate source omit page 7 from the supplied mapping. Expect a searchable capture with a gap, not a confirmed blank page or an interrupted write. It has no automatic preference. Promote it explicitly; the gap stays visible. For Figure 1 expect page 8 and a visual limitation, never a value inferred from nearby text.
3. Submit B at A's known address without selecting a source. Expect A as a candidate, not an automatic merge. Cancel once: A is unchanged. Confirm the association and import B: current Blue still says 12. Promote B: current Blue now says 15.
4. Supply a corrected transcription of A under the same original revision. Confirm a distinct capture and unchanged preference for B. Move the bundle and rebuild the index. The saved A citation still quotes 12 on PDF page 3, not the correction or B.
5. Damage A's archived bytes. Full verification reports the mismatch; B is not a replacement. Separately ingest the text “Blue: 12 minutes” as an unattributed excerpt without an address. It is searchable and quotable as supplied, not verified against A.

## Additional acceptance cases

- **Offline figures:** after the move in step 4, follow the embed in an ordinary Markdown reader. Compare the local image digest to the supplied image and resolve “Figure 1: Layout” exactly. In an isolated copy replace the image without changing its name or Markdown. Verification must flag the image. Supplying that replacement as a new authorized intake must not reuse or alter the old capture.
- **Mapping and relocation:** take the UTF-8 input `![A](a.png)` followed by two LF bytes and `Limit: 12`. The image is on PDF page 37 and the text at [13, 22) on page 38. A separate CSV's first data row has code `0012` on page 38. The companion must associate the figure with page 37 and its image digest, the text passage with page 38 and the row with its table, code and page. If the stored link becomes `![A](images/a.png)`, the text moves to [20, 29); its quotation and page must not change.
- **Retry versus new identity:** retry the same input under a caller-chosen source ID after losing the first response. Expect one usable capture. Two deliberate `--new-source` invocations instead yield separate identities. Combining both options returns 2 with no write.
- **Agent interaction:** request JSON for step 3. Expect `needs_selection` and exit 3 without a prompt or write. Retry with A's source ID; expect `created` and exit 0. An empty JSON search returns an empty hit list and exit 0, not an ingest or access error.
- **Legacy bundle:** inspect an existing bundle without an ID, then cancel a candidate selection. Both leave it unchanged. Complete an authorized structured intake and observe a stable bundle ID. The old heading citation still resolves, and a repeated legacy heading remains ambiguous.

## Review before implementation

The owner completed the Gate B design review on 2026-12-17. Gate A is still open. See the [plan prerequisites](../plans/2026-12-16-0001-document-ingest.md#two-prerequisites-not-implementation-tasks) for their scope. The proposed link-title encoding in D8 remains conditional on checking navigation and editing in the intended Markdown readers. Existing Knowflake parsing recognizes a title but does not yet retain it.

D14 and the relocation example define what must survive the exchange, not a released JSON schema. The [Gate B contract](#gate-b-portable-fields-v1) records the approved field names and version handling. Keep engine-specific serialization outside the core. The first large-manual milestone also needs separate conversion and retrieval acceptance; these synthetic examples do not demonstrate scale.

## Gate B portable fields v1

**B1–B21 · Accepted by the owner on 2026-12-17.** This design decision completes Gate B for D11, D14 and D15. It does not authorize implementation or publish a schema.

**Owner decision · 2026-12-17 · B1–B4 accepted.** B1: keep the optional input mapping separate from the authoritative stored companion. B2: use `items` for supplied structure and `passages` for stored targets. B3: use one passage ID scheme for text, figures, tables and reliably mapped rows. B4: version each JSON format independently with integer `schema_version`.

The following example illustrates the approved [bundle layout](#bundle-layout) and [portable records](#portable-records). It is not an executed check. Producers do not know final storage paths, segmentation or IDs at intake.

### Input from a producer

Use the relocation case above. The caller selects source `limits-manual` and supplies an excerpt, not the original PDF. The allowed files are the reading copy, `a.png`, `limits.csv` and the optional mapping. The two text files contain exactly the following UTF-8 bytes, shown as escaped strings:

- Reading copy: `"![A](a.png)\n\nLimit: 12"`
- CSV: `"code,limit\n0012,12\n"`

The mapping describes the supplied files **before** any move. The producer knows two physical pages, not the PDF page count or printed labels. The visual on page 37 has no supplied caption. The alt text is not a transcription.

```json
{
  "schema_version": 1,
  "capture_scope": "excerpt",
  "coverage": {
    "pages": [
      {"pdf_page": 37, "status": "visual_only", "method": "unknown"},
      {"pdf_page": 38, "status": "text", "method": "native"}
    ]
  },
  "items": [
    {"kind": "figure", "byte_range": [0, 11], "path": "a.png",
     "locations": [{"pdf_page": 37}]},
    {"kind": "text", "byte_range": [13, 22],
     "locations": [{"pdf_page": 38}]},
    {"kind": "table", "path": "limits.csv", "locations": [{"pdf_page": 38}],
     "rows": [{"row": 1, "locations": [{"pdf_page": 38}]}]}
  ]
}
```

The mapping is optional. Its items are hints, not a whitelist of the text to keep. Validate ranges and references against the authorized inputs. Resolve input resource paths relative to the reading copy, not the process directory. A producer may supply `original_sha256` for comparison, never IDs, preference or permission to read additional files.

### Companion after intake

Prefer unchanged links. To illustrate the harder case, suppose storage requires the body `"![A](images/a.png)\n\nLimit: 12"`. The companion sits beside the capture Markdown. Resource paths now refer to files relative to that pair. The UUID is illustrative; angle-bracketed values stand for computed SHA-256 digests, not literal file contents. No original digest can be inferred here.

```json
{
  "schema_version": 1,
  "capture_id": "14573e90-fc73-4e31-b467-350004ff0c97",
  "content_sha256": "<stored reading body>",
  "coverage": {
    "pages": [
      {"pdf_page": 37, "status": "visual_only", "method": "unknown"},
      {"pdf_page": 38, "status": "text", "method": "native"}
    ]
  },
  "passages": [
    {"passage_id": "p000001", "kind": "figure", "byte_range": [0, 18],
     "path": "images/a.png", "sha256": "<unchanged image>",
     "locations": [{"pdf_page": 37}]},
    {"passage_id": "p000002", "kind": "text", "byte_range": [20, 29],
     "locations": [{"pdf_page": 38}]},
    {"passage_id": "p000003", "kind": "table", "path": "limits.csv",
     "sha256": "<stored CSV>", "locations": [{"pdf_page": 38}],
     "rows": [{"passage_id": "p000004", "row": 1, "locations": [{"pdf_page": 38}]}]}
  ]
}
```

### Bundle layout

**Owner decision · 2026-12-17 · B5–B8 accepted, option B for B8.** This is a data directory, not the repository workspace. The example shows two sources and the nine standard page kinds under `wiki/`. The full manual has two editions; the excerpt above is a separate source without an archived original. Angle brackets abbreviate UUIDs and hashes. Unrelated files and generated directory indexes are omitted.

```text
knowledge/
  bundle.json
  index.md
  sources/
    manual/
      source.json
      index.md
      <capture-A>/
        capture.md
        capture.json
        images/layout.png
      <capture-B>/
        capture.md
        capture.json
        images/layout.png
    limits-manual/
      source.json
      index.md
      <capture-excerpt>/
        capture.md
        capture.json
        images/a.png
        limits.csv
  _raw/sha256/
    <digest-A>/original.pdf
    <digest-B>/original.pdf
  wiki/
    concepts/operating-modes.md
    entities/
    references/operating-limits.md
    topics/
    playbooks/
    decisions/
    analyses/
    questions/
    maps/
  notes/
  personal/
  index.db
```

- **B5 · Group new captures by source.** Keep one mutable `source.json` per source. Prefer the stable source ID as the directory name when portable and available. Never infer identity from the path or overwrite an unrelated entry. A title change or new address does not move captures. Leave existing dated captures and their links in place; associate by recorded source ID, not directory or title.
- **B6 · Isolate each capture.** Use the capture UUID as its directory name. Pair `capture.md` and `capture.json` with that capture's local resources. Keep safe relative names where possible, not a mandatory asset tree. A corrected transcription of A gets a third directory, even if it shares A's original and edition label.
- **B7 · Reuse the original archive.** For new archived bytes, use `_raw/sha256/<digest>/original.<ext>` with the full lowercase SHA-256 and a safe extension when known. The digest, not the suffix, determines reuse. Keep the actual bundle-relative path in `preserved_original`; reuse a verified existing archive copy in its old location. Retaining a digest alone does not mean a file was archived.
- **B8 · Group maintained pages under `wiki/`.** Render the source summary and links to all its captures in the managed block of its existing directory `index.md`. Do not replace human content outside the block. The summary is not a search hit or an independent citation. Place the curated page folders under `wiki/`, not alongside `sources/`. Dated notes and private material stay outside it. Existing root-level pages and their citations must remain usable without a forced move or a second editable copy. Apply the same visibility rules to navigation as to retrieval.

**Review example:** promote B and rebuild. The manual's source record now selects B and its overview shows B as preferred. Neither capture nor a guide citing A is rewritten. Both local images still resolve to their own bytes. Rebuilding the generated views does not require the converter or the input directory.

### Curated page kinds

**Owner decision · 2026-12-17 · B9–B15 accepted.** These decisions describe the target wiki, not new implementation steps in Plan 0001.

| Decision | Folder under `wiki/` | When to use it |
| --- | --- | --- |
| B9 | `concepts/` | Explain an idea, method or pattern. |
| B9 | `entities/` | Describe a specific person, product, organization, place or project. |
| B9 | `references/` | Look up facts, parameters or specifications. |
| B9 | `topics/` | Synthesize an evolving theme across sources. |
| B9 | `playbooks/` | Follow a repeatable procedure. |
| B10 | `decisions/` | Explain a choice, its alternatives, rationale and consequences. Link to dated notes and authoritative records rather than duplicating an ADR. |
| B11 | `analyses/` | Evaluate evidence against a specific question or compare alternatives. |
| B12 | `questions/` | Preserve a reusable question, its sourced answer and any unresolved points. Not a log of every conversation. |
| B13 | `maps/` | Guide readers through related pages in a meaningful order. A curated map is not a generated directory index. |

**B14 · Prefer existing kinds and tags for special cases.** A troubleshooting procedure belongs in `playbooks/` with a troubleshooting tag; a comparison belongs in `analyses/`.

**B15 · Allow bundle-specific page kinds.** A bundle may define additional kinds for its domain without changing the defaults of another bundle. B16 defines the declaration and compatibility rules.

### Portable records

**B16–B21 · Accepted by the owner on 2026-12-17.** The four records describe the [same excerpt](#input-from-a-producer). UUIDs, timestamp and title are illustrative. Angle brackets stand for digests, not values to persist.

#### B16 · Bundle identity and local page kinds

`bundle.json` needs only `schema_version` and `bundle_id`. The optional `page_types` object adds to the nine built-in kinds; do not copy the defaults into every bundle.

```json
{
  "schema_version": 1,
  "bundle_id": "bc46dbcb-790b-49fa-9114-73152ae170b3",
  "page_types": {
    "policy": {
      "folder": "policies",
      "description": "Rules adopted by this organization"
    }
  }
}
```

Here `policy` is the page kind and `wiki/policies/` is its only destination. Use lowercase identifiers for the kind and a single portable directory name for the folder. Reject duplicate keys, collisions with another kind or folder (including built-ins), absolute paths and traversal. The description is explanatory text, not instructions. An invalid or unsupported declaration must not redirect a write or cause an existing page to be reclassified silently. Keep the bundle ID across moves. Machine paths, credentials and access settings do not belong here.

#### B17 · Current source record

`sources/limits-manual/source.json` describes the logical source. This example has no known address, and the excerpt has not been explicitly promoted.

```json
{
  "schema_version": 1,
  "source_id": "limits-manual",
  "title": "Operating limits",
  "source_type": "document",
  "addresses": []
}
```

Keep `source_id` stable. The display `title`, optional `source_type` and `publisher` describe the source today. Each known address is an object such as `{"address":"https://example.org/manual","current":true}`. Keep confirmed former addresses with `current: false`; never infer a move from a redirect. The source record does not list editions or passages.

Omit `preferred_capture_id` when no capture is preferred. If the owner explicitly promotes this excerpt, set it to `14573e90-fc73-4e31-b467-350004ff0c97`. The target must belong to this source and have completed intake. A broken preference is an error, not permission to select another edition. The excerpt remains marked as such.

#### B18 · Fixed capture and reading body

`capture.md` records attribution at intake, not the current source description. Use the existing capture frontmatter conventions. The following illustrates the relocated copy:

```markdown
---
type: "source"
generated: { by: knowflake/1.0, at: 2026-12-17T10:00:00Z }
source_id: "limits-manual"
capture_id: "14573e90-fc73-4e31-b467-350004ff0c97"
capture_scope: "excerpt"
content_bytes: 29
content_sha256: "<stored reading body>"
companion_sha256: "<stored capture.json>"
---

# Operating limits

![A](images/a.png)

Limit: 12
```

For structured captures, the reading body starts after the closing frontmatter delimiter, a blank line, the single generated title line and one blank line. Read exactly `content_bytes` UTF-8 bytes from there without trimming or converting line endings. Here byte 0 is `!` and byte 28 is `2`; no trailing newline belongs to this example's body. A heading such as `## Original` inside the supplied text is not a delimiter. A short body, split character or failed digest check prevents attesting the affected quotation. Legacy captures keep their existing interpretation.

When known, keep the edition in `source_version`, the address at intake in `source_address`, and the original's safe display name in `original_name`. Retain known `author`, `attribution`, `requested_url`, `final_url` and `retrieved_at` separately from the local capture time. Omit unknown facts; do not manufacture a URL or original for supplied text.

| Fields on the capture | Meaning |
| --- | --- |
| Neither `original_sha256` nor `preserved_original` | No known original digest or archived copy. |
| `original_sha256` only | Known digest, no archive promised by this capture. |
| Both | Expect a retained original at the bundle-relative path. Verification distinguishes missing from changed bytes. |

A path without a digest is invalid for a new structured capture. Later archival of bytes matching a known digest can establish availability by digest without changing the historical body. Only a supplied or independently known original digest can establish that link.

#### B19 · Bound companion and intake mapping

Use the [input mapping](#input-from-a-producer) and [stored companion](#companion-after-intake) above as the field examples. Keep `capture.json` beside `capture.md`. Bind the exact JSON file bytes with `companion_sha256`; the companion's `capture_id` and `content_sha256` must match the capture. Store SHA-256 values as 64 lowercase hexadecimal characters. Never put a self-digest in the companion.

- **Version.** Each JSON document carries its own integer `schema_version`, initially `1`. Its role comes from the intake argument or storage slot. An absent mapping is valid; a supplied mapping with a missing or unsupported version is not. Report unsupported stored versions without rewriting them or falling back to legacy parsing. Existing unstructured captures remain unchanged.
- **Provenance.** Optional `extraction` metadata can name the `tool`, `version` and reported `review`. Preserve the distinction between producer reports and original checks. A figure or table can carry a supplied `label`. Keep supplied crop coordinates with their units and origin, not as text offsets. Never turn generated descriptions into source captions.
- **Coordinates.** `byte_range` is the D11 half-open UTF-8 range in the appropriate reading body, never the Markdown wrapper. Rebase all affected ranges together, including any finer ranges in `locations`. For nested headings, use the capture-local section directory in B21. Optional `caption_range` points to the supplied caption, never to generated interpretation.
- **Locations.** Use one-based `pdf_page` and optional string `printed_label` per location. Keep a supplied mapping distinct from an independent review. Omit unknown `coverage.page_count`; retain reported per-page `issues` when present. Missing pages in a known extent remain gaps. Unknown page count is not evidence that page 38 is the last page.
- **Targets.** Assign consecutive capture-local `passage_id` values, starting at `p000001` (at least six digits). Use the same identity scheme for a figure occurrence, a table and each reliably mapped row. The enclosing table passage identifies the table. In this CSV profile `row` counts logical data records from 1 after the header, not physical lines. If row correspondence is uncertain, omit row targets and report the limitation. No CSV cell values are duplicated in JSON.

**Expected result for the excerpt:** the second target resolves to exactly `Limit: 12` on PDF page 38, not the original offsets applied to the longer link. The fourth resolves to the first data record of the third, preserving `0012`. Changing the PNG alone breaks the first target's image check. A retry differing only in Knowflake's storage layout is not a new edition. None of these conclusions requires a generated wiki page.

#### B20 · Extensible source types

`source_type` is an optional descriptive string, not a closed enumeration. Values such as `document`, `webpage`, `conversation` and `observation` are examples. Preserve unfamiliar values without requiring new code. A type does not establish identity, provenance or permission to fetch a source.

#### B21 · Capture-local section directory

Store each heading occurrence once in `capture.json` under `sections`. Its integer `id` is unique within this capture. Its `byte_range` points into the stored reading body. A nested heading names its enclosing section via `parent`. A passage references its immediate section via `section_id`, not a repeated heading path. Parent links must resolve within the capture and cannot form cycles. Omit the association for content outside a section. The excerpt above has no headings and needs no directory.

For example, the body `"# System\n\n## Limits\n\nBlue: 12"` gives this companion fragment:

```json
{
  "sections": [
    {"id": 1, "byte_range": [0, 8]},
    {"id": 2, "parent": 1, "byte_range": [10, 19]}
  ],
  "passages": [
    {"passage_id": "p000001", "section_id": 2, "kind": "text", "byte_range": [21, 29]}
  ]
}
```

The context is “System → Limits”; the quotation is only “Blue: 12”. Repeated headings get distinct IDs. Section IDs do not replace passage IDs in citations.
