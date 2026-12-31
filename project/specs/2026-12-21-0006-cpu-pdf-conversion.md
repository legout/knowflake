# 0006 · Local CPU PDF conversion

> **Amended 2026-12-31:** Owner decision on [#104](https://github.com/legout/knowflake/issues/104#issuecomment-8254584536), characters without a reliable Unicode mapping. It amends C4 and C5.
> 1. A native character counts if PDFium reports a Unicode mapping error for it (`FPDFText_HasUnicodeMapError` returns 1) and did not generate it itself. Each occurrence in the native page text counts. OCR text is not counted.
> 2. A page with at least one such character gets the issue `unmapped_characters` and one notice: "the PDF does not say reliably which text N characters stand for; they can be wrong here, compare them with the original" ("1 character stands for; it can be wrong here, compare it with the original" for one). The page is `partial`; a failed page stays `failed`.
> 3. The characters stay as they are in the reading copy, headings, tables and CSV files. No replacement, no guessed offset, no OCR in their place. `extract`, `inspect` and `schema_version` stay as they are. Private-use characters keep their own notice.
> 4. The README states the limit: no notice does not prove that the text is right, because a font can name a wrong character without PDFium reporting an error.

> **Amended 2026-12-30:** [R8](./2026-12-30-0006-r8-attachments.md) converts a PDF with a reported attachment instead of refusing it, without opening the attachment; such a PDF is `partial`. It amends C1 and C5.

> **Amended 2026-12-30:** [R7](./2026-12-30-0006-r7-raised-digits.md) shows digits that the PDF prints raised, and that touch the word or number beside them, as raised in the reading copy and the CSV files (`400[↑1]`). It amends C4 and C5.

> **Amended 2026-12-28:** Owner decision of 2026-12-26 on [#92](https://github.com/legout/knowflake/issues/92): Unicode private-use characters (U+E000 to U+F8FF) in a page's native text stay unchanged in the reading copy and the CSV files. Such a page gets the issue `private_use_characters` and one notice, "N characters can only be shown by the document's font" ("1 character" for one), and is `partial`. N counts each occurrence in the native text; OCR text is not counted. No replacement is guessed; `extract` and `inspect` are unchanged.

> **Amended 2026-12-26:** [R6](./2026-12-26-0006-r6-no-second-opinion.md) removes the Docling second opinion. Its rules in C2, C3, C5, C6 and the acceptance examples below are history.

**R1 · Owner-approved for implementation planning · 2026-12-21.** The owner selected “R1 freigeben” for the written C1–C6 and acceptance examples. The owner requested implementation of PDFium + LiteParse + pdfplumber + RapidOCR with Docling as a selective second opinion. The owner selected one converter-only `cpu` extra subject to licence and compatibility checks, a portable folder with opt-in images, and aborting when required Docling models are absent. This revision defines the interface, routing and acceptance below. No release, model redistribution or change to Core.

## Outcome

A person or agent converts one local PDF to a portable Markdown reading copy and can inspect what was retained, uncertain or missing on each physical page. A separate caller can supply the result to [existing intake, D14–D15](2026-12-16-0001-document-ingest.md#d14--accept-converter-output-without-depending-on-a-converter). The converter never writes a bundle, assigns passage IDs, archives originals or selects preferred captures. It does not certify transcription, visibility, redaction or factual correctness.

### C1 · One request, one source

**Amendment:** [Approved R2](./2026-12-21-0006-r2-page-only-conversion.md) supersedes the attachment rule below. All other R1 requirements remain in effect.

```sh
knowflake-convert convert manual.pdf --output reading [--images] [--json]
```

```python
from knowflake_convert import convert_pdf
result = convert_pdf('manual.pdf', output='reading', images=False)
```

`output` names a new directory in an existing local directory. `images` is a boolean, false by default. Process the entire PDF, no page selection in R1. Use [0005](./2026-12-20-0005-native-pdf-text-extraction.md) input, snapshot, digest and native text rules. All engines see the same bytes or renderings derived from them. Never follow PDF links, execute actions, open attachments or import pages into a second PDF. If attachments are reported or their absence cannot be established, stop before invoking external parsers (`unsupported_input`). No web, Office, cloud, remote models or LLM. Keep existing APIs, commands and schemas unchanged.

### C2 · Installation and CPU operation

`knowflake-convert` alone retains its PDFium-only runtime. `knowflake-convert[cpu]` adds LiteParse, pdfplumber, RapidOCR, CPU ONNX Runtime and Docling together. Only `convert` requires this extra; missing packages give `cpu_unavailable` with an installation remedy. No silent native-only substitute. **C2 packaging addendum, owner-approved 2026-12-21 (“CPU-Builds freigeben”, [#45](https://github.com/legout/knowflake/issues/45)):** On Linux only, also require the CPU builds of `torch` and `torchvision` directly in this extra, with the official PyTorch CPU index and a documented installation command. Do not narrow workspace platform or Python support. First verify shared resolution, supported CPU wheels, licences of transitive software and required weights, and an explicit local model staging procedure. Stop for owner review on incompatible terms, unsupported runtime requirements or additional direct dependencies. Do not bundle weights, select GPU runtimes for inference, or require CUDA, a daemon or a service. Document the tested platform and exact engine/model versions. Do not use PyMuPDF, LightOnOCR or alternative OCR fallbacks.

No network attempts or automatic downloads during conversion. Use locally provisioned models only. Load OCR and Docling models only when required, reusing them within a conversion. Process pages or bounded page batches in physical order; do not retain all decoded pages, rasters, character details or parser output in memory. Document-wide source bytes, compact metadata and outstanding references are allowed. Never silently accept a parser page cap, duplicate, reordered identity or missing result. Do not require several full passes through the public inspect/analyze/extract commands.

### C3 · First pass and escalation

Use PDFium for the page inventory, native text, positions and visual evidence. Keep native observations distinct from inferred structure. Use LiteParse with OCR off for digital structure, including borderless table candidates. Use pdfplumber for ruled table candidates; a drawn line is not a table and a missing grid is not a veto. Use RapidOCR on visible image regions without equivalent positioned text, and on the page if no usable native text exists and it is not demonstrably blank. A native running header must not hide a scanned body. Do not OCR an ordinary digital page just because it has text. Preserve regions in their page frame and suppress duplicate transcription only for matching content at the same location.

Require one Docling second pass for affected pages when first-pass evidence shows any of:

- incomplete, fused, spanning or multi-level candidate table structure, ambiguous key/header scope, conflicting values or missing positioned content in a table;
- incompatible reading orders for corresponding body blocks, competing column assignments or overlapping blocks with no reliable ordering;
- a selected first-pass engine failed to account for a page or dropped visible text that cannot be reconciled, or OCR and native text disagree on a value at the same location.

A column count, image alone, arbitrary page percentage or a single rule hint does not trigger Docling. A clearly readable single-column page with agreeing content and no unresolved structure must not initialize it. Pass only affected pages, not an entire manual for one conflict. Use CPU, local layout/table models, no autonomous OCR or remote enrichment. Record the trigger, engines used and outcome per page. No retry loop, majority vote or unconditional replacement with the second result.

**A required engine or model that cannot be loaded is a fatal error**, including `docling_unavailable` when a required Docling model is missing and `ocr_unavailable` for unavailable required OCR models. An unavailable Docling model is irrelevant on a run that never needs it. A required Docling call that fails to return a result is fatal (`docling_failed`). A completed second opinion that cannot resolve a conflict is different: keep the supported evidence, mark `partial`, and explain the limitation. Never convert an engine failure into an apparent successful check.

### C4 · Reading copy and assets

Write `document.md` as UTF-8 with LF, recognizable page boundaries and separate paragraphs. Preserve native wording, numbers, signs, units, identifiers, repeated occurrences and source language. Formatting and layout whitespace may differ; no silent spelling correction, dehyphenation, inferred values or generated descriptions. Escape literal source Markdown/HTML so it cannot introduce active content, headings, links or asset references. Do not emit parser logs or unvalidated parser Markdown. Mark OCR-derived content and unresolved regions distinctly from native body text. Ensure limitations are visible in the reading copy as editorial notices, not fabricated quotations. Generated notices alone are not usable source content.

Use supported body headings, including unambiguous in-body matches for corroborated bookmarks. Never let a running header, a bookmark target page alone or changing batch boundaries assign preceding text to a new section. For distinct columns with supported order, finish a column before starting the next. If competing orders survive review, preserve native order where available and signal uncertainty. Preserve independent form fields without asserting a reading relationship. Do not omit repeated margins solely because they repeat.

For an unambiguous rectangular table with one header row, aligned row keys and columns, and intact positioned cell text, emit a readable Markdown table and `tables/NNNN.csv` (ordinal in reading order starting at 1, minimum four digits). Use UTF-8 CSV with a header, consistent field count and standard quoting. Keep literal values, including leading zeroes, quotes and signs. Require evidence for each association, not just value presence or parser agreement. Do not infer missing keys, split a fused value, fill down ambiguous spans or join pages. If any row or header lacks support after review, retain the available text as a visibly unresolved block; no CSV or row claims for that table. No CSV from OCR alone in R1.

`--images` authorizes local PNG renderings of visible image regions, not reading arbitrary files. Use `images/NNNN.png` in occurrence order, relative Markdown embeds and page/crop provenance. For a visual page without separable regions use a page rendering and identify it as such. Render the visible crop, not hidden source image data. If images are not requested, never persist or link them; identify omitted visual content and mark gaps where text alone does not account for it. Never claim a visual page is blank just because OCR found nothing. Assets must not depend on the input directory. No original PDF copy in the export.

### C5 · Portable mapping and review

`mapping.json` is **only** the existing Core schema-version-1 intake mapping: `original_sha256`, `capture_scope: full`, `extraction` (tool and version), `coverage` (physical `page_count` and one `pages` entry per page), and `items`. Use physical `pdf_page` starting at 1, never infer `printed_label` from PDF labels. Use existing methods `native`, `ocr`, `mixed` or `unknown` and existing statuses. `text` means accounted-for text, `visual_only` requires preserved visual evidence, `blank` requires positive evidence; unresolved or omitted material is `partial`, a failed page `failed`, unknown extent of page content `unknown`. An unresolved issue must produce an intake-visible gap, not just a note in a report. Map nonempty text and exact figure embeds with zero-based half-open UTF-8 byte ranges in the **final** reading copy; map CSV files and their 1-based data rows to supported locations. Never pass native offsets as Markdown offsets. Do not invent text for a failed page.

`report.json` is a separate `schema_version: 1`, `kind: pdf_conversion` report. Include `status`, `source_sha256`, `page_count`, `engines` (used names and versions, model identifiers where applicable), `pages` in order and `assets` (relative paths, types and SHA-256). Each page includes `pdf_page`, coverage `status` and `method`, ordered engine names, issue codes, second-pass reasons and outcome (`not_needed`, `resolved`, `unresolved`), plus output block provenance: final Markdown byte range, producing method, known unrotated PDF boxes per [0004](./2026-12-19-0004-pdf-structure-and-layout.md) and native page byte ranges where known, otherwise explicitly unknown. Identify generated notices separately. Never include machine paths, raw parser reports or credentials. Reports and assets inherit the input's sensitivity. Core must consume the reading copy and mapping with separately authorized assets without needing this report, the converter or model files.

### C6 · Completion, failure and retry

Publish the folder as a unit only after validating output files, ranges, page accounting and references. Reject an existing destination (including a symlink or empty directory), do not overwrite or merge it. Never use PDF-provided paths for writes. Fatal errors or interruption before publication leave no completed destination. A retry after such failure can use the same path. Clean up private staging on handled failures. A hard kill may leave private staging, never a partial destination. A failed stdout after publication does not delete a valid folder.

Python returns the report; CLI `--json` emits that object, otherwise a short status, page/issue counts and remedy when applicable. `ok` exits 0. Accounted-for output with unresolved gaps exits 1 with `partial`; no useful text or authorized visual evidence anywhere is fatal (`no_usable_content`). Failures raise `InspectionError` with the applicable existing input code or a new conversion code from C1–C3 or `output_unavailable`, `conversion_failed`, `no_usable_content`; JSON errors emit only `schema_version: 1`, `kind: pdf_conversion`, `status: error`, `code`. Invalid CLI usage exits 2; invalid Python arguments raise `ValueError`. No excerpts, filenames, model paths or backend exception text on diagnostic streams. No generated identities, timestamps or absolute paths in portable output.

## Independent acceptance

1. **C1–C3, C6:** Installed base wheel still inspects, analyzes and extracts offline without new engines. CPU wheel environment converts a digital page with umlauts, supplementary Unicode, repeated phrases and literal Markdown syntax without OCR, Docling model access or network. A different file replacing the input cannot mix revisions. Existing targets and inaccessible originals are untouched.
2. **C3–C5:** On a hand-authored fixture with a clear headed grid, exactly preserve `001`, `-5`, `+8`, a comma and embedded quotes in their cells. Verify the table and row locations after actual Core intake. An otherwise identical table with a missing parent header must get a second opinion; if still ambiguous it produces a gap, not a row claim. A line drawing must not become a data table.
3. **C3–C6:** A running header above a scanned body must not suppress OCR. Verify `±`, the value, unit and page separately against a visible fixture. Preserve a figure with `--images`, no file or dangling embed without it. A text-free graphic is not a blank page. On a two-column example verify the column transition and that a repeated margin title does not move earlier content under a later heading.
4. **C2–C3, C6:** Withhold Docling weights. An easy input still succeeds. A late ambiguous table after successful earlier pages fails with `docling_unavailable`, no destination, no network attempts. Restore local weights and retry at the same path. Observe a real targeted Docling invocation. A returned inconclusive result produces `partial`, not a fatal missing-model error. Also exercise an interrupted write and an existing destination.
5. **C4–C6:** Move the folder, read its Markdown and assets, ingest with the matching original and explicit asset list using unmodified Core, then resolve text, figure and CSV row with correct physical pages. Verify non-ASCII ranges, hashes and that incomplete coverage cannot silently become preferred. No product tests depend on private PDFs or remote downloads.
6. **Practical CPU check:** On the local 1,456-page M03 verify exact physical-page accounting beyond 1,000, no dropped native values, no misattribution of CPU 1215C's 200 kB to 1214C (150 kB), especially across pp. 1257–1270. Report unresolved cases separately. Record wall time, peak RSS and per-engine page counts, not a throughput promise. Verify a real scan and real table against local rendered references. No redistribution of source material.

## Design context

A single heavy parser would pay model costs on easy pages. An unconditional cascade would repeat extraction and could overwrite stronger native evidence. Selective second review preserves the cheap path while making unresolved relationships observable. See [CPU table and OCR findings](../research/2026-12-21-cpu-tables-and-ocr.md), [table references](../research/2026-12-19-real-table-comparison.md) and [structure benchmark](../research/2026-12-21-pdf-structure-benchmark.md).

Planning contract v1, installed revision unknown. Existing [vocabulary](../../CONTEXT.md) covers the reading copy, assets, coverage and native spans. The second opinion is an engine role, not a new evidence identity. [ADR 0004](../adr/0004-independent-packages-in-one-uv-workspace.md) remains binding; replaceable engines do not alter the package boundary or stored evidence model. Plan approval and Foreman execution authority remain separate from this design approval.