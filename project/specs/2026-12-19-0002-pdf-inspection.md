# 0002 · Inspect a PDF before choosing how to convert it

**R1 · Approved by the owner on 2026-12-19.** The owner's “freigabe” in response to the R1 review request covers I1–I5, A1–A7 and all three decisions below, including `pypdfium2` for the converter only. This authorizes implementation planning, not execution or release.

## Outcome

A person or a program can ask, offline: **Which physical pages does this file contain, what can we observe on each one, and where might a new section start?** A caller can distinguish a page with no detectable text from a page that could not be inspected. It can also tell when a heading is supported by a local PDF destination and nearby text rather than repeated page furniture.

This is the first useful operation of the independent [converter package](../adr/0004-independent-packages-in-one-uv-workspace.md). The [pilot](../research/2026-12-19-conversion-pilot.md) found three distinct failures: an unreported 1,000-page limit, a scan hidden behind a readable header and a table associated with the previous controller. A successful parser exit did not catch any of them.

**Boundary:** inspect one supplied local PDF. Do not write Markdown, create a bundle, extract attachments, render pages, run OCR, select a conversion engine, call a model or change search. The report is not a reading copy, a review certificate or a [Gate B mapping](2026-12-16-0001-document-ingest.md#d14--accept-converter-output-without-depending-on-a-converter). In particular, inspection does not establish that a page is blank, readable in order or fully transcribed.

## Public contract

### I1 · One operation, two callers

```sh
knowflake-convert inspect manual.pdf
knowflake-convert inspect manual.pdf --json
```

```python
from knowflake_convert import inspect_pdf

report = inspect_pdf("manual.pdf")
```

The Python function accepts a string or path-like filesystem path and returns a JSON-compatible dictionary. In JSON mode stdout holds one UTF-8 JSON object, equivalent to the Python result, without progress lines. Without `--json`, show the inspection status, expected/inspected/partial/failed page counts, page numbers grouped by review reason (ranges allowed), corroborated versus unresolved outline counts and document issues. Do not dump the source text. Neither interface creates an output directory or persists state. Redirecting output is the caller's choice.

Operate without Knowflake Core, an agent host, network access, model downloads or credentials. Accept only a local regular file; do not read URLs, stdin, devices or directories. Treat the PDF as data. Do not follow actions, links or external destinations. Leave the original unchanged. Do not include machine paths, credentials, exception dumps or the page body in the report. Bookmark titles can themselves be sensitive: keep the report with the input's audience.

### I2 · Account for the actual input

A report carries `schema_version: 1`, `kind: "pdf_inspection"`, `status`, `source_sha256` (64 lowercase hexadecimal characters over the inspected file bytes), `page_count`, `pages`, `outline` and `issues`. Bind the digest and observations to the same bytes. Refuse to combine observations from different input revisions. Repeating the operation on unchanged bytes with the same tool versions produces the same data, independent of path, time and locale.

Use the PDF's physical page count, not the number of records returned by a parser, the highest bookmark or a printed label. A usable report has exactly one entry per physical page in ascending order, numbered 1 through `page_count`. An inspection failure does not shift later pages. Never return the first N pages as a complete report. A caller supplying a standalone excerpt receives local physical numbers only; the relationship to any longer original is unknown.

### I3 · Report observations, not guessed content

Every page has `pdf_page`, `status`, `native_chars`, `images`, `paths`, `widgets`, `rotation`, `page_label` and `review`. The following is an illustrative page, not a whole report:

```json
{
  "pdf_page": 8,
  "status": "inspected",
  "native_chars": 250,
  "images": 6,
  "paths": 4,
  "widgets": 0,
  "rotation": 0,
  "page_label": null,
  "review": ["visual_content"]
}
```

- Count Unicode code points in decoded native page text, including whitespace as in the skill's inspection result. Count image and vector path objects reported on the page, and interactive form widgets. These are object counts, not detected figures, tables or answers. `rotation` is the clockwise PDF page rotation in degrees (0, 90, 180 or 270). Unknown measurements are `null`, never zero.
- `page_label` is the explicit PDF page-label string, or `null` when not supplied or not readable. Do not synthesise a label from the array index. A PDF label need not match a number printed in the page image and must not automatically become `printed_label`.
- `status` is `inspected` when all applicable measurements succeeded, `partial` when the page loaded but at least one observation failed, and `failed` when it could not be loaded. An absent optional label is not an error. On a failed page return null observations and `review: ["page_failed"]`.
- `review` is a sorted, duplicate-free list. Include `no_native_text` for known empty or whitespace-only text; `visual_content` for any detected image, path or widget; `form_fields` for widgets; and `unknown_observation` on partial pages. Combine independent reasons. No reason is an instruction to OCR the entire page. Empty `review` does not mean visually checked.

### I4 · Preserve the outline without inventing sections

Keep PDF bookmarks in document traversal order. Each entry has `title` (decoded string), `depth` (top level 1), `pdf_page` (local destination or `null`), `support` and `reason`. Preserve repeated titles as separate occurrences. Do not turn a running header, a table row, a font change or a page label into a bookmark. No bookmarks is a valid result: `outline: []`.

- `support: "corroborated"`, `reason: null` requires a destination with a usable vertical position on a successfully read, unrotated page, and an unambiguous matching native heading at that position. Compare the entire title, including numbering, after collapsing whitespace only. Keep the original title. Do not match by substring, fuzzy similarity or searching the whole document for the first occurrence.
- For R1, use a conservative positional test: in the unrotated PDF's coordinate system (points, y increasing upwards), take the full-width band from 33 points below to 8 points above the destination, clipped to the page. The band must contain just the title after whitespace normalization. Require one line only. A matching line in the band is sufficient even if repeated elsewhere on the page. If the coordinates cannot be interpreted safely, abstain. This is the [pilot rule](../research/2026-12-19-conversion-pilot.md#does-the-original-pdf-contain-enough-evidence-to-recover-section-boundaries), not a claim about all document layouts.
- Otherwise use `support: "unresolved"` and the first applicable reason: `no_local_page`, `page_unavailable`, `no_usable_position` (including rotated pages), `ambiguous` (duplicate targets at the same position or conflicting lines), `text_mismatch` (including absent text). Retain a known local page even if support is unresolved. A bookmark without a usable local page cannot create a new page or trigger an external read.
- Corroboration supports a **candidate boundary**, not ownership of subsequent rows. Do not rewrite any Markdown or assign a section to a passage here. Later assembly must check the final text, position, order and surrounding hierarchy independently. Never carry a previous section across an uncertain transition just because corroboration is missing.

### I5 · Make partial results unambiguous

`status: "ok"` means the inspection ran to completion, not that extraction is complete. A scan, an absent outline or a readable but uncorroborated bookmark can have `ok` status. `status: "partial"` means the count is known but a page is partial/failed or outline traversal failed. Return all page slots, retain successful observations and report the applicable sorted, unique document `issues`: `page_incomplete`, `outline_incomplete`. Do not present an incomplete outline as complete. For `ok`, `issues` is empty.

| Outcome | CLI exit | Python |
| --- | ---: | --- |
| `ok` | 0 | Report |
| `partial` | 1 | Report, with explicit limitations |
| No trustworthy report | 1 | `InspectionError` with a stable `code` |
| Invalid CLI invocation | 2 | Not applicable |

For operational failures JSON mode returns only `{"schema_version":1,"kind":"pdf_inspection","status":"error","code":"…"}`. Human mode names the code and remedy on stderr. Codes: `input_unavailable` (missing, unreadable or unsupported input path), `password_required` (cannot open without a password), `invalid_pdf` (unreadable PDF structure or no positive page count), `source_changed` (detected input inconsistency) and `inspection_failed` (other operation failure). No prompting, password handling, retry loop or fabricated zero-page success. No durable partial output to clean up; re-run on the intended original.

## Acceptance examples

Use synthetic or explicitly redistributable fixtures in the repository. Define expected pages, titles, positions and content independently of the converter. The industrial documents in the [research catalogue](../research/2026-12-19-conversion-corpus-and-tools.md) are local evidence, not required downloads or public fixtures.

| Case | Input and action | Observable expectation |
| --- | --- | --- |
| A1 · Standalone | Install only the converter wheel; inspect the same PDF offline via Python and CLI, then under a different filename. | Same JSON data and independently computed digest; no original modification, network or bundle. Existing core wheel still works without the converter. |
| A2 · Ceiling | Inspect a 1,001-page synthetic PDF with exceptional content on page 1,001. Compare to a provider stopping at 1,000. | The original count is 1,001. The final page has its own observations, or is explicitly failed with `partial` and exit 1. Returning 1,000 slots or silently filling the last with zeros fails. A normal readable fixture must inspect all 1,001. |
| A3 · Header over scan | Page 1 has a native heading and an image of a measurement report. Page 2 has only an image. Page 3 has neither text nor objects. | Page 1 has text **and** `visual_content`; page 2 has both `no_native_text` and `visual_content`; page 3 has `no_native_text`, not a confirmed blank. None certifies the measurements. |
| A4 · Scope | The first page of a supplied extract bears PDF label `iv`, visibly prints `37` and has no original mapping. | `pdf_page: 1`, `page_label: "iv"`. No inference of original page 37 or printed-label verification. |
| A5 · Controller change | Two bookmarked sections with numbered child headings start mid-page. A running header repeats the new title. The new controller's table continues on the next page. | Both parent/child pairs retain their depth and correct starting pages. The destination bands corroborate the true titles, not the running header. No table is assigned to either controller by inspection. |
| A6 · Counterexamples | Move the destination away from the title, put a second line in the band, rotate the page, remove the outline, or provide an external destination. | Respectively unresolved mismatch, ambiguity, unusable position, empty outline, or no local page. Never retrieve a link. A second same-named section on another page is not a substitute. |
| A7 · Faults | Fail the middle page of a three-page input; separately give an unavailable input, a password-required PDF and a non-PDF. | Page 3 stays page 3. The first call returns `partial` with a failed page 2; the other calls return the distinct I5 error codes. Both surfaces agree. |

## Approved decisions

1. **Inspection only.** Prefer this read-only operation over bundling inspection with Markdown generation or fixing headings inside Knowflake. It is independently usable, can inform the existing skill and avoids coupling the core to a parser. A later conversion contract must decide how to reuse native text, handle figures and uncertain tables, and map final output. No automatic fallback chain here.
2. **One converter dependency:** `pypdfium2` for local PDF observations, as used in the pilot. Confirm licence notices, supported platforms and shared lock compatibility before adoption. It is not a core dependency. No Pillow, OCR, LLM or second parser is required by this design. Alternative: delegate inspection to an installed skill; rejected as a default because standalone callers would require an agent setup.
3. **Conservative outline support.** The narrow positional rule is reproducible and can abstain, but misses multiline and rotated titles. The alternative is to report raw destinations only and defer all corroboration to a later stage. The owner chose the conservative positional check for R1.

Planning contract v1 (installed revision unknown). [Existing vocabulary](../../CONTEXT.md) and [ADR 0004](../adr/0004-independent-packages-in-one-uv-workspace.md) apply. Inspection states are local operational results, not new coverage states or durable bundle entities. No new ADR proposed. See the [implementation plan](../plans/2026-12-19-0002-pdf-inspection.md) for sequencing and verification. Plan approval and dispatch are separate decisions.
