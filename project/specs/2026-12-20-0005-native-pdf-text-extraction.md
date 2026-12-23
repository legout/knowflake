# 0005 · Native PDF text extraction and provenance

**R1 · Owner-approved for implementation planning · 2026-12-20.** The owner replied “ja. sehr gut.” to the explicit request to approve this written revision (N1–N5, A1–A7 and practical acceptance) for planning. See the [0005 handoff](../handoff.md#native-pdf-extraction-0005--completed-2026-12-20). This approval does not authorize implementation, integration or release.

## Outcome and boundary

A reader can stream the native text of a manual, select physical pages and trace a substring back to the original revision, page and measured position. A missing measurement must not change the text or silently move a reference to a different occurrence.

The [native extraction comparison](../research/2026-12-20-native-extraction-comparison.md) found all 172 tested native anchors in PDFium text, but not always in the intended order. A global spatial sort broke all eight two-column cases. Two raster reports had readable native headers but no native report body. The [layout evaluation](../research/2026-12-20-pdf-analysis-evaluation.md) also showed why retaining all page details is costly. Preserve observations first. Add derived structure to the common document model only when its behavior is specified.

This is an opt-in operation in `knowflake-convert`, independent of Core under [ADR 0004](../adr/0004-independent-packages-in-one-uv-workspace.md). Keep [inspection](./2026-12-19-0002-pdf-inspection.md) and [analysis](./2026-12-19-0004-pdf-structure-and-layout.md) unchanged. Neither is a prerequisite. Do not require a full layout pass or a serialized report from either operation.

No new runtime dependency, network, agent, model, rendering, OCR, specialist parser, reading-order repair, semantic blocks, heading decisions, section ownership, table reconstruction, image export, Markdown, bundle writes or ingestion. No new durable IDs. This is neither a reading copy nor a Gate B mapping.

## N1 · Request and source identity

```sh
knowflake-convert extract manual.pdf
knowflake-convert extract manual.pdf --json
knowflake-convert extract manual.pdf --jsonl
knowflake-convert extract manual.pdf --pages 26-28,1258 --json
knowflake-convert extract manual.pdf --pages 26 --characters --jsonl
```

```python
from knowflake_convert import extract_pdf

with extract_pdf("manual.pdf", pages=[28, 26, 27, 26], characters=True) as document:
    print(document.source_sha256, document.page_count)
    for page in document:
        print(page.pdf_page, page.text)
    print(document.summary)
```

`extract_pdf(path, *, pages=None, characters=False)` accepts a string or filesystem path-like object. Apply the local regular file, snapshot and source-change rules of [I1–I2](./2026-12-19-0002-pdf-inspection.md#public-contract). Open one original revision. The digest covers the entire file even when selecting one page. Bind metadata, outline, all pages and optional detail to those same bytes. Once bound, replacing the path must not switch later pages to another revision. Never reopen the path for character detail in that request.

- Omitted `pages` means every physical page. Python otherwise takes a nonempty finite iterable of integers, excluding booleans. `characters` is a boolean. CLI `--pages` takes a comma-separated list of positive ASCII decimal numbers or inclusive ascending ranges (`3`, `3-5`, `3-3`); no signs, whitespace, empty items or open ends. Numbers are decimal even with leading zeroes.
- Validate the entire selection against `1..page_count` before emitting a header or page. Reject an empty, malformed, descending or out-of-range selection, never clip or silently drop a request. Validate range endpoints before expansion. Deduplicate and return ascending **physical** numbers. Labels, bookmark targets and selection ordinals never renumber pages. No implicit cap.
- `--json` and `--jsonl` are mutually exclusive. `--characters` requests the extra measurements on all selected pages, not an additional set of pages. Without a machine mode, summarize the requested operation; do not dump document contents.

## N2 · Document and stream

The JSON result is one UTF-8 object with the following header fields at the top level, followed logically by `pages` (array of N3 records) and `summary` (N5). Object key order and JSON escape choices do not carry meaning.

| Header field | Meaning |
| --- | --- |
| `schema_version`, `kind` | `1`, `"pdf_extraction"` |
| `source_sha256` | 64 lowercase hexadecimal characters over the source bytes |
| `page_count`, `selected_pages` | Positive physical count and explicit sorted list of requested physical numbers |
| `characters` | Whether character detail was requested |
| `extractor` | `name: "knowflake-convert"`, installed `version`, `backend: "pypdfium2"`, installed `backend_version`, bundled or loaded `pdfium_version`; version values are strings |
| `outline` | All document bookmarks in traversal order, including targets outside the selection. Each has only `title`, `depth` and `pdf_page` as in I4. Preserve titles and hierarchy; nonlocal or unusable page targets are `null`. No corroboration pass. |

JSONL is a single sequence of UTF-8 JSON objects, one per line. Each record has exactly `record` and `data`:

1. `"header"`: the header object above, without `pages` or `summary`.
2. `"page"`: one N3 object per selected page in order, including failures.
3. `"summary"`: the N5 summary object, exactly once, last.

Assemble the header, page array and summary to obtain the same data as `--json`. No progress output on machine stdout. A consumer must reject a missing or duplicate header or summary, a malformed record, missing, duplicate, reordered or extra pages, inconsistent counts or records after the summary. A complete stream with `partial` status is **not** an interrupted stream. A complete JSON object also requires a summary and all selected pages. No resume, append or cross-run stitching contract.

The Python context exposes the header fields as attributes and yields page objects with the same field names as attributes. Use JSON-compatible values for nested records, arrays and `document.summary`. In Python as on the wire, `characters` on the **document** is the request flag; on a **page** it is the optional detail array. The document is a single forward iterator. `summary` is `None` until iteration reaches exhaustion, including after an early break followed by close. A completed summary and already yielded page data remain usable after close. Leaving the context releases resources even on early exit or an exception. Closing does not drain remaining pages or manufacture success.

Produce the header before processing the entire selection and make each JSONL page available as it is produced. Neither machine mode nor the Python iterator may require accumulating all page payloads. The input snapshot, PDFium's own state, document metadata, selection and summary counters may remain resident. Release converter-owned per-page text, mappings and character objects as iteration advances unless retained by the caller. This is not a constant total RSS guarantee.

## N3 · Native page text

Each selected page has `pdf_page`, `page_label`, `page_box`, `rotation`, `status`, `text`, `spans`, `issues` and, only when requested, `characters`. Unknown metadata is `null`. `page_label` is the explicit PDF label, not a verified printed number. `rotation` is clockwise display rotation in degrees. Use [L2 effective geometry](./2026-12-19-0004-pdf-structure-and-layout.md): unrotated PDF canvas units, x right, y up, nonzero origins preserved, finite `[left, bottom, right, top]` of positive area. Validate local boxes; accept effective PDFium geometry for inherited boxes. Do not import page graphs to inspect inherited declarations.

`text` is PDFium's Unicode bounded text over the effective page box, equivalent on valid input to `get_text_bounded(*page_box, errors="strict")`. Keep the decoded sequence exactly, including existing OCR layers returned by PDFium, whitespace, CR/LF, soft hyphens, leading zeroes, case, signs, units, running headers and footers. Never silently discard undecodable data. Do not substitute `get_text_range()`, a concatenation of character slots or a visually sorted reconstruction. No normalization, correction, inferred separators or dehyphenation. An inspection character count can differ; it is not an extraction length or an offset map.

- Successful empty result: `text: ""`. Whitespace-only text stays verbatim. Both carry `no_native_text`, not a claim that the page is blank. A header alone is still native text, not proof of body coverage.
- No trustworthy bounded text because the page, effective bounds or text cannot be read or decoded: `text: null`, `spans: []`, and `characters: []` if requested. Never widen the extraction area to recover text. Keep known page metadata.
- A valid text result survives failures in provenance or metadata. Do not silently drop a difficult page, change the text to simplify mapping or shift later physical numbers.

Bounded text is a backend observation, not proof of visibility, reading order or safe redaction. Within the page PDFium can return hidden or covered text. Machine results, including the full outline even with a page selection, must be handled with the source's access restrictions.

## N4 · Compact provenance and optional character positions

`byte_range: [start, end]` always refers to the decoded **page text encoded as UTF-8**, starting at zero, end exclusive. Require `0 <= start < end <= len(text.encode("utf-8"))` and code point boundaries. Never index the original PDF bytes, escaped JSON, a normalized copy, PDFium's internal slots or the eventual reading copy with this range. A reference needs the document revision, extraction context and physical page as well as the range.

A span has `byte_range`, `box` and `font`. Store text once. Spans are ordered, non-overlapping runs of consecutive non-whitespace code points. Split at whitespace, a change of source text object, font evidence or mapping availability. Coalesce consecutive equally attributable characters within the same object; group adjacent unmappable characters without suggesting shared origin. Whitespace remains in `text` between spans. Cover every non-whitespace code point exactly once. Use Python Unicode `str.isspace()` semantics. These boundaries are not linguistic word, line or paragraph judgments.

- For reliable mappings, `box` is the smallest axis-aligned enclosure of the run's measured loose character boxes in page coordinates, clipped to `page_box`. Account for nested transformations once. No rounding before clipping. If a location is ambiguous, unavailable or has no usable intersection, do not claim a position for it. Split off the affected range with `box: null` and an issue; retain the other measurements.
- `font` has `name`, `size`, `weight`: reported base font name (keep subset prefixes), native text object's font size in PDF canvas units and reported numeric font weight. Unknown properties are individually `null`. Do not infer styling, heading level or missing font values. Lack of optional font data alone does not make extraction partial.
- With `characters=True` or `--characters`, return one `{byte_range, box}` per Unicode code point in text order, including separators. No duplicate character strings. Whitespace and generated separators need no measured rectangle and use `null`. A missing position for non-whitespace must be visible in the compact output too. Without the option omit the page field, not an empty detail array. Requesting detail must not change text, spans or page identity.

Require evidence that each reported position belongs to that occurrence. Direct one-to-one mappings in simple text must be reported. A match in string length, a repeated substring or a nearby glyph alone is insufficient. Where PDFium inserts, excludes or transforms characters, retain only reliably aligned evidence. Never shift every subsequent character to compensate for an unknown offset; retain independently established later positions. No invented zero boxes, placeholders in the text or non-finite numbers.

For `Maß: 10 µm`, `[0,4)` decodes to `Maß`, `[6,12)` to `10 µm` and `[9,11)` to `µ`. These are example slices, not required span boundaries. The same bytes must be recoverable whether the JSON writer escapes `µ` or emits it literally.

## N5 · Completion, errors and privacy

Page `issues` and summary `issues` are sorted, duplicate-free code lists. Report page outcomes as follows:

| Page status | Meaning and codes |
| --- | --- |
| `extracted` | Bounded text obtained, no required measurements missing. `no_native_text` alone is informational. |
| `partial` | Text obtained, but one or more positions cannot be assigned (`position_incomplete`) or label/rotation retrieval failed (`metadata_incomplete`). An absent label is normal. |
| `failed` | Could not load page (`page_failed`), determine usable bounds (`geometry_unavailable`) or obtain valid text (`text_unavailable`). Report the failing stage. Do not infer `no_native_text`. |

`summary` has `status`, `selected_count`, `extracted_count`, `partial_count`, `failed_count`, `no_native_text_count` and `issues`. The three page status counts sum to `selected_count`, not necessarily `page_count`. The notice count overlaps status counts. Include `page_incomplete` for any partial or failed selected page, `outline_incomplete` for interrupted bookmark traversal (keep known entries). `status` is `partial` if any summary issue exists, otherwise `ok`. A selection with all pages failed still has a partial report if identity and page accounting are reliable. Unselected pages contribute no page failures.

- Completed `ok`: CLI exit 0. Completed `partial`: exit 1, keep every selected record. Python provides the same summary without raising for local failures. The default CLI shows status, physical and selected counts, all outcome counts, no-native-text count and summary issues only.
- Invalid request: CLI exit 2 with usage on stderr, no machine report. Python raises `ValueError` for invalid selection or detail option. A valid selection on a file that cannot be opened is an input failure, not a page-range error.
- Fatal before output: exit 1. Reuse `InspectionError` and I5 codes for `input_unavailable`, `password_required`, `invalid_pdf`, `source_changed` and `inspection_failed` for an otherwise untrustworthy document. Python raises with `.code`. JSON uses `{"schema_version":1,"kind":"pdf_extraction","status":"error","code":"invalid_pdf"}` with the actual code. JSONL emits one `record: "error"` with this object in `data`, no header or summary. Human errors give a code and remedy on stderr.
- If a fatal error interrupts an already started stream, stop with failure, never emit a completion summary or append a second document. Previously emitted records are not a completed extraction. Report a controlled diagnostic on stderr where possible. Retrying starts a fresh request. A caller stopping early is not a page failure.

Do not mutate inputs, create output directories, temporary plaintext files or persistent caches. Do not follow PDF actions or links, open attachments or read out interactive field values separately. Text already present in the bounded text layer is not sanitized. No added paths, timestamps, credentials, exception dumps or content-bearing diagnostics. Keep source-derived strings out of the default summary. With identical bytes, effective selection, detail setting and tool versions, results are reproducible across renames and independent of locale and clock.

## Acceptance examples

These are observable requirements, not a mandate to duplicate equivalent evidence across test layers.

| ID | Starting state and action | Expected observation |
| --- | --- | --- |
| A1 · N1–N2 | Four-page original with a bookmark to page 2. Request `--pages 4,1,3-4` and Python `[4,1,3,4]`. | Same digest of all bytes, count 4, selection `[1,3,4]`, bookmark still targets 2. Exactly pages 1, 3, 4 and selected count 3. Empty selection, `0`, `4-2` or `1,5` fails before output. |
| A2 · N3–N4 | Independently positioned mixed-font text containing `Maß: 10 µm`, repeated words at different locations, a line break and `001`, `−0,15` and `±`. Request both detail modes. | Verbatim bounded text, UTF-8 slices above, distinct locations for the repeated words, correct font changes where known. Compact and detailed geometry agree; gaps cannot split a code point. A fabricated one-slot shift after an exclusion must not pass. |
| A3 · N3–N4 | Nonzero crop origin, text wholly outside the crop, text inside a transformed form, display rotation and an existing OCR layer. Compare to known placements and PDFium bounded text. | No off-page addition, no display-frame substitution, bounded OCR text retained. Clipped boxes agree with independent placements within 0.01 PDF unit; missing reliable position keeps text with `partial`. Invalid local geometry is not replaced with guessed bounds. |
| A4 · N3–N5 | Five pages: native header over a raster body, image only, unreadable page, readable text with one deliberately unavailable position, then a readable final page. | Header only, `""` with notice, `null` with failure, intact text with a null box, then correct page 5. Counts 3 extracted, 1 partial, 1 failed, 1 no-native-text. Complete `partial` report, exit 1. Whitespace-only input separately retains whitespace. |
| A5 · N1–N2, N5 | Read the same input through Python, JSON and JSONL; break Python iteration early, remove the last JSONL record, and separately interrupt the outline. | Complete results agree. Early close gives no summary; all page lines without the final record are still incomplete. Outline failure retains known entries and pages, ends with a partial summary. Invalid/encrypted files give the defined pre-output errors. |
| A6 · N1, N5 | Run an installed converter without Core under OS network isolation. Rename identical input, replace its path after the header, and check a subsequent fresh request. | Rename leaves results unchanged. Existing stream remains bound to the initial digest and text; fresh request sees replacement. No input writes, plaintext side files, field dump or sensitive content on human output or diagnostics. Existing `inspect` and `analyze` contracts still hold. |
| A7 · N2–N4 | Stream a short and a much longer repeated-page document with a discarding consumer, with and without character detail. Include more than 1,000 pages. | First records available before final page work, no silent cap, correct final counts. Show page payloads are released rather than retained cumulatively. Separate input/backend costs and caller retention from converter-owned detail. |

For practical acceptance, use the authorized local corpus and the [100 reference pages](../research/2026-12-20-native-extraction-comparison.md) when available. Compare default page accounting, bounded text and gaps; measure selected pages with and without character detail. Record revision, versions, input scope, wall time through serialization, peak process RSS and output bytes. Use the existing inspection and research measurements for context, not as extraction oracles. Report missing access and unresolved discrepancies explicitly. No absolute speed, memory or semantic accuracy threshold. Publish only aggregate observations, never source content, machine paths or raw reports.
