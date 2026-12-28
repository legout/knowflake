# 0004 · Analyse PDF structure and layout without choosing a parser

**R4 · Retired · owner decision 2026-12-26 ([#93](https://github.com/legout/knowflake/issues/93)).** The `analyze` command and `analyze_pdf` are removed from the unreleased converter; nothing outside the package used them. `inspect` and `extract` are unchanged. The geometry and heading-number helpers that extraction and conversion share stay, in `knowflake_convert/geometry.py`. Only this analysis surface is retired: the command, the function, their report and what L1 and L3–L5 require of them. The L2 box conventions that [Spec 0005](./2026-12-20-0005-native-pdf-text-extraction.md) N3/N4 and [Spec 0006](./2026-12-21-0006-cpu-pdf-conversion.md) C5 refer to stay valid; L2's analysis page fields and coverage fractions are retired with the report. The other text below is history.

**R2 · Owner-approved amendment to R1 on 2026-12-19.** Only L2, L5, A2 and A6 change. [PDFium probe](https://github.com/legout/knowflake/issues/31#issuecomment-7871088915): a valid inherited Letter page and a malformed inherited media box can produce identical geometry. Analysis reports effective geometry, not validation of the PDF page tree. No schema change.

## Outcome

A reader can locate the image beneath a native header, distinguish it from the surrounding text and see why a bookmark might point to a numbered heading. A program can select regions for later examination without treating the whole page as a scan or assigning a table to a controller.

[Inspection](./2026-12-19-0002-pdf-inspection.md) flagged visual content on [99.1% of the evaluated pages](../research/2026-12-19-pdf-inspection-evaluation.md). The [two offline probes](../research/2026-12-19-heading-and-layout-probes.md) found 7,200 additional heading candidates, but also matched running headers and a child under the wrong parent. The measured 91.1% is **candidate coverage among bookmarks**, not accuracy or an acceptance threshold.

**Boundary:** one supplied local PDF, the existing converter and PDFium. No Core dependency, new runtime dependency, network, model, OCR, embedded-file access, image export, Markdown, reading order, cell reconstruction, table ownership, automatic routing or publication. No headings invented for pages without bookmarks. This report is neither a reading copy nor a Gate B mapping.

## L1 · A separate, opt-in operation

```sh
knowflake-convert analyze manual.pdf
knowflake-convert analyze manual.pdf --json
```

```python
from knowflake_convert import analyze_pdf

report = analyze_pdf("manual.pdf")
```

`inspect` and `inspect_pdf` retain their existing contract, including strict support and abstention. They must not run the additional layout analysis. A caller of `analyze` need not first run `inspect` or save a report. Both analysis surfaces use the same local input restrictions, path-like Python arguments, snapshot binding, operational errors, exit codes and privacy rules as [I1–I5](./2026-12-19-0002-pdf-inspection.md#public-contract). Use one input snapshot for every observation. No side files or persistent cache.

Return one JSON-compatible dictionary; JSON stdout contains the same object. Top-level fields are `schema_version: 1`, `kind: "pdf_analysis"`, `status`, `inspection`, `pages`, `heading_candidates` and `issues`. `inspection` is the complete, unchanged `pdf_inspection` result for those bytes, including digest, page count, outline and original issues. Embed it once rather than defining a competing inspection schema. `pages` contains the additional measurements for every physical page in order. References are local to this report, not durable identifiers. The human summary shows status, physical page count, incomplete page numbers, page counts per observed region kind, heading candidate counts with and without conflicts, and issues. Counts may overlap. Do not print body text, field values, file paths or image bytes. Bookmark titles in the nested inspection remain sensitive.

## L2 · Coordinates and coverage

Each page has `pdf_page`, `status` (`analyzed`, `partial` or `failed`), `page_box`, `regions`, `coverage` and `issues`. Coordinates are PDF canvas units in the **unrotated** page frame, x rightward and y upward. `page_box` is PDFium’s effective crop/media intersection. Validate explicit page-local media and crop boxes strictly. For a box with no local declaration, accept PDFium’s effective geometry: it may silently substitute Letter for invalid inherited media or the media box for an invalid inherited crop. Never import or copy a page graph to recover declarations; embedded files remain off limits. Preserve nonzero origins. A `box` is `[left, bottom, right, top]` with finite coordinates and positive width and height. Apply enclosing form transforms before clipping to `page_box`. Use the smallest axis-aligned enclosing rectangle after transformation; ignore fully outside or zero-area rectangles. Do not round before clipping or testing membership. The nested inspection supplies display rotation. Never present display-oriented coordinates as unrotated ones.

`coverage` contains `image`, `text` and `overlap` as fractions of the entire effective page area in [0, 1]. Measure the union of clipped image rectangles, the union of clipped native text rectangles, and the intersection of those unions. Do not sum overlapping areas or divide overlap by image area. Measure rectangle coverage, not ink, readability, scan probability or the quality of an OCR layer. Derive fractions from the reported boxes; allow absolute error of 0.0001 for numeric comparisons. The prototype's coarse grid is not a required algorithm.

Example: on a 200 × 200 page, adjacent 80 × 100 image tiles cover 0.40 together. A 100 × 20 text rectangle entirely inside that area covers 0.05; overlap is 0.05. Repeating a tile changes none of these fractions. Text confined to a header above the tiles instead gives zero overlap.

## L3 · Regions, not competing page labels

Each region has `kind`, `box` and `evidence`. Preserve overlapping kinds. Use one-based region positions in the page array for local references. Sort by descending top, ascending left, descending bottom, ascending right, then kind; retain discovery order for exact ties. This is deterministic presentation, not reading order.

| Kind | Observable basis | Evidence fields |
| --- | --- | --- |
| `text` | A bounded native text rectangle, not a reconstructed paragraph | `source: "native_text"` |
| `image` | An image placement, including each tile and reuse of the same image | `source: "image_object"` |
| `widget` | An interactive form annotation | `source: "form_widget"`; no names or values |
| `table_candidate` | A local group of intersecting horizontal and vertical rules | `horizontal`, `vertical` distinct rule positions in the group |

Use the probe's thin path bounds as a conservative starting point: thickness at most 2 units, horizontal length at least 8% of page width or vertical length at least 3% of page height. Include zero-thickness rules for intersections even though they are not area regions. Use clipped centre lines; count an intersection when the two segments meet, including endpoints. Group connected rules through these intersections. Only emit a group's bounding box for at least four distinct horizontal and two distinct vertical positions **in that group**. Count coincident positions once. Do not combine disconnected page decorations to reach the threshold. This proposed local grouping goes beyond the page-wide probe and needs independent checks. It is not a detector for borderless tables. Keep the existing vector path count even if no grid qualifies.

A large image, dense grid and interactive fields may coexist. No `scan`, `blank`, `needs_ocr` or `verified_table` assertion follows from them. Keep the measured boxes even for tiny images. Do not adopt the probe's 40% image threshold as a routing policy.

## L4 · Additional evidence for unresolved bookmarks

Only examine strict `text_mismatch` or `ambiguous` entries with an unambiguous local destination, readable native positions and safe unrotated coordinates. Exclude duplicate destinations at the same page and height. Never follow actions or borrow evidence from another page. Preserve every original `support` and `reason`, even when a candidate is found. Emit at most one candidate per outline entry, in traversal order.

1. Start with the same clipped full-width band as I4 (33 units below to 8 above). Compare the first nonempty native line or the first two consecutive nonempty lines joined by a space. Collapse whitespace only. Require a unique whole match in the band: competing matching spans, a match only later in the band or an uncertain line order mean abstention. No fuzzy matching, case folding, dehyphenation or wider band.
2. If the bookmark has no leading decimal section number, allow one printed prefix of decimal components separated by dots, optionally ending in a dot and followed by whitespace. Retain the components as a string, including leading zeroes. Never strip or replace a conflicting number already present in the bookmark. A printed prefix alone is not evidence that the line is a heading.
3. Compare the observed number with that of the immediate outline parent, using either a strict numbered heading or a matched candidate. `parent_check` is `agrees` only when removing the final component yields exactly the parent's number, `conflicts` when both numbers are known but disagree, and `unknown` otherwise. Do not compare the number of components with absolute bookmark depth. Agreement does not validate the full ancestor chain.
4. Record `additional_lines` for nonempty text outside the matched span in the band, `parent_conflict` for disagreement and `repeated_margin` for a matched line in the top or bottom 10% of the page repeated at the same margin on another physical page. Compare whitespace-normalized full lines, including numbers. Use the first matched line's baseline for the margin test. Missing comparison pages must not imply a clean margin check (L5).

Each entry contains `outline_index` (one-based in `inspection.outline`), `pdf_page`, `box` enclosing the matched text, `line_count` (1 or 2), `match` (`exact` or `printed_prefix`), `section_number` (string or null), `parent_check` and `conflicts` (sorted unique codes). Do not copy native lines into the report. An empty conflicts list means no listed conflict was observed, **not** a confirmed boundary. Never upgrade an unresolved bookmark, demote a strict match, rewrite a title or infer ownership of following rows.

## L5 · Incomplete observations and failures

Keep known observations. A missing measurement is `null`, not zero. When an image walk is truncated, retain accessible sibling boxes, set image and overlap coverage to null and flag `image_incomplete`. Likewise `text_incomplete` invalidates text and overlap, `rules_incomplete` limits grid evidence, and `widgets_incomplete` limits widget evidence. A missing local declaration or possible inherited substitution alone is not an issue. If a local box is degenerate, the effective box is invalid or geometry cannot be measured, use `page_box: null`, no regions, null coverage fields and `geometry_unavailable`. Mark an inaccessible page `failed`; otherwise a page with any analysis issue is `partial`. A valid absence of objects is measured zero, not an error.

Top-level `issues` combines inspection issues with `layout_incomplete` for any incomplete analysis page and `heading_analysis_incomplete` for interrupted outline or incomplete heading comparisons. Mark affected margin candidates `margin_unchecked` in `conflicts` if comparison is incomplete and repetition is not already established. Omit a candidate when its own target cannot be checked. All issue lists are sorted and unique. Top-level status is `partial` (exit 1) if inspection is partial or any analysis issue exists, otherwise `ok` (exit 0). An absent outline, an unknown parent number or a conflicting candidate alone is not an operational failure. Fatal inputs use the I5 error envelope with `kind: "pdf_analysis"` and the same Python `InspectionError` codes. Invalid CLI invocation exits 2.

## Independent acceptance examples

Use small synthetic PDFs with known placements, titles and destinations, not generated reports as expectations. Retain [Plan 0002](../plans/2026-12-19-0002-pdf-inspection.md) evidence for unchanged behaviour. No public corpus downloads or private originals are required.

| Case | Expected observation |
| --- | --- |
| A1 · Standalone | Installed converter without Core, offline: Python and CLI JSON agree, nested inspection equals ordinary inspection, renamed identical input gives identical data, no path or body leakage and no changed files. Check plain summary and operational exits. |
| A2 · Geometry | L2 tile example, repeated placement, disjoint header and overlapping text. Repeat with shifted crop, nested transform, off-page objects and display rotation. Check coordinates, fractions and overlap independently. With valid and degenerate inherited boxes that yield identical usable PDFium geometry, expect identical page boxes and coverage, not an inferred error. |
| A3 · Mixed page | Header above an image of a report plus a widget and a ruled table. Preserve all kinds. Two disconnected groups below threshold do not combine. A borderless table, a drawing and a full-page text scan do not trigger automatic processing. |
| A4 · Hierarchy | Bookmark `Interface` points at `9.10.1 Interface` below `9.10`, with an extra outline level. Preserve strict mismatch, printed number and relative agreement. Repeat with wrong parent, missing parent number, explicit mismatching title number and a two-line title. |
| A5 · Counterexamples | Repeated running header, nearby conflicting text, duplicated destination, a title found only on a different page, rotated target, remote action and no outline. Flag or abstain as specified. A bookmark matching a table row does not assign that row to a section. |
| A6 · Partial | Truncated nested form before and after a visible sibling; failed middle page; missing label versus failed measurement; interrupted outline. Reject degenerate local media and crop boxes even when PDFium substitutes usable dimensions; expect `geometry_unavailable`. Known evidence survives, unknown fractions stay null, later physical pages keep their numbers and process status reflects limitations. |

Report elapsed time, peak memory and output size for a representative large manual if permitted, separately for inspection and analysis. Do not make an unmeasured speed promise. Before using these candidates to automate conversion, evaluate false assignments and misses on independently annotated, held-out document families.

## Approved scope

The approved choices are a separate operation with nested strict inspection, unrotated geometry with union areas and local grid candidates, and supplementary heading evidence without automatic promotion. An alternative is to expose only raw rectangles and leave all heuristics to callers; that avoids a shared rule but makes callers reproduce the ambiguity checks. The 55-unit window, automatic routing and unbookmarked heading discovery are deferred.

Planning contract v1 (installed revision unknown). [Existing vocabulary](../../CONTEXT.md) and [ADR 0004](../adr/0004-independent-packages-in-one-uv-workspace.md) apply. Regions and candidates are report-local observations, not new bundle entities. No new ADR needed. The [implementation plan](../plans/2026-12-19-0004-pdf-structure-and-layout.md) requires separate approval before dispatch.
