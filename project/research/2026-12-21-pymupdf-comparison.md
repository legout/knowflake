# PyMuPDF 2.3 on the existing PDF references — 2026-12-21

**Question:** What would PyMuPDF add beyond the native PDFium evidence layer and the parsers already tested? The strongest results were default `Page.find_tables()` (33/37 target associations) and layout grouping (199/203 comparable within-paragraph pairs). Neither API is a safe authority: a numeric cell lost its last digit, the layout grid fused distinct CPU models, and OCR changed a tolerance sign. The same candidate can help one task and damage another.

Research only, planning contract v1 (installed revision unknown). No backend selection, integration, licence conclusion or implementation approval. See [the corpus](2026-12-19-conversion-corpus-and-tools.md), [native comparison](2026-12-20-native-extraction-comparison.md), [structure benchmark](2026-12-21-pdf-structure-benchmark.md) and [table references](2026-12-19-real-table-comparison.md).

## Setup

- Separate temporary environment: Linux aarch64, Python 3.12.8, [PyMuPDF 2.3](https://pypi.org/project/pymupdf/2.3/), MuPDF 1.28.7, ONNX Runtime 1.32.0. The [4LLM distribution](https://pypi.org/project/pymupdf4llm/2.3/) is a compatibility package; the implementation ships in PyMuPDF. Layout was available and enabled. PyMuPDF lists AGPL v3 and commercial licensing; this evaluation does not settle terms for distribution with an MIT package.
- Staged packages before testing. Bubblewrap network isolation, read-only originals, local inference, no external vision, no embedded file contents requested, no product or workspace dependency changes. CPU identification warnings under isolation (no host sysfs); all measured runs used that environment. No page imports. Reused the prior 42 rendered-equivalent table excerpts. Outputs and scripts stay outside Git.
- 143 distinct physical pages from 39 original PDFs: the 100-page structure panel plus the 63 earlier anchor/graphic pages, 20 in common. Source hashes checked against the catalogue. For each file, selected pages in one call. Used ordinary `Page.get_text()` and the installed 4LLM `parse_document(force_text=True, use_ocr=False)` helper behind the public methods to serialize the same layout to JSON and Markdown page chunks. Checked physical page IDs in both. Headers and footers retained, no image files embedded or exported. Tested public `Document.to_json()` on table excerpts and `Document.to_markdown()` on the large manual. No full Docling rerun.
- One evaluator, previously selected cases and sparse references, no independent second annotation. The probes measure specific associations, **not** whole-document correctness. The earlier benchmarks were not all run under the same load. Several PyMuPDF jobs overlapped; the costs below describe these runs, not a speed ranking.

## Tables: two distinct APIs

Same 37 positive and five negative single-page PDFs, no OCR. Inspected each table's `extract()` from `Page.find_tables()` (including a reported external header where present) and the separate layout JSON `boxes[].table.extract` matrices. The default finder **also uses layout** to guide detection in 2.3; it is not a model-free baseline. The JSON path uses a predicted grid. No automatic selection between them.

A pass requires an isolated correct value with an intact row key and identifiable column in the same table. Allow whitespace, line-wrapping hyphens, digit grouping and equivalent hyphen/minus glyphs. Require distinguishing parent headings and requested units. Do not repair split identifiers or reorder chemical subscripts. Credit a spanning cell when its extent supports the association, not just because an adjacent cell is empty. Inspected emitted rectangles on five ambiguous finder examples; repeated matrices matched. A multi-level label centered in a separate flat cell without scope over the requested subcolumn is not a verified association.

| Method | Table present /37 | Association /37 | Manuals /17 | Reports /19 | Measurement /1 | Negative flagged /5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PyMuPDF `find_tables()` | 37 | 33 | 16 | 16 | 1 | 0 |
| PyMuPDF layout JSON | 37 | 30 | 15 | 14 | 1 | 0 |
| LiteParse 2.26.0, prior | 37 | 24 | 14 | 10 | 0 | 1 |
| Xberg 1.5.5, prior | 35 | 16 | 13 | 2 | 1 | 1 |

On the previously selected seven difficult positive targets, the finder passed 7/7, layout JSON 4/7 and the earlier full Docling run 7/7. This does **not** compare the finder with Docling on all 37. The finder batch took 50.4 s and reached 399 MiB peak process RSS; layout JSON took 55.7 s and reached 388 MiB, from before imports through the last page, one process per method.

- **Finder misses:** B01 p. 83, L06 pp. 70 and 110, M05 p. 670. On B01 p. 83 the 2019 total `11.835` became `11.83`; even the header lost its last letter. The original native text and layout cell contain the full number. L06's `N₂O` became `N O 2` and `CO₂-Äq.` became `CO -Äq. 2`; reconstructing the label would require interpretation. M05 split `button-7` across two columns. A targeted `refine=True` check on those four did not correct the extracted text.
- **Layout misses:** B01 pp. 79, 83, B03 pp. 99, 105 (parent header scope), L06 p. 70 (unit), M03 p. 27 (merged CPU labels), M05 p. 670 (split key). All 37 values were present as exact cells, including all seven failed associations. The finder had 36 exact values. The methods agreed on 29 passes and three failures.
- **Original-file check:** B01 p. 83, M03 p. 27 and M05 p. 670 returned the same target matrices as the excerpts through both APIs. On M03 p. 26 both separated CPU 1214C's 150 kB from CPU 1215C's 200 kB. On p. 27 the layout grid put CPU 1215C and CPU 1217C in one header above the 1 MHz range; the finder separated them. Both retained the signed deviation on Q01 p. 3.

## Reading order and grouping

Use the [corrected 100-page reference](2026-12-21-pdf-structure-benchmark.md#how-the-reference-was-made). Map each marked PDFium span center into top-left page coordinates after checking dimensions. Require its NFC, whitespace-stripped text exactly once among containing PyMuPDF text spans or table cells. Reject collisions; do not resolve multiple matches by first occurrence. Read JSON boxes in their returned order, text by returned line and span sequence, tables row-major, matches within one span or cell by character order. This last convention is the probe's, not a claim that every table has a semantic linear order. Small markers can still yield accidental matches.

- 1,398/1,446 occurrences mapped. Of the 48 unresolved, 37 had multiple matches, six lacked a matching literal at the location and five had no containing candidate. These are **not 48 proven omissions**. One screenshot page had no marked body pair.
- Of 1,042 required directions, **982 correct, eight inverted, 52 not comparable**. All marked directions passed on 67/99 pages; 27 had unmatched pairs, seven an inversion, with overlap. Of 24 column transitions, 19 passed, three inverted (B05 p. 72, B03 p. 21, B04 p. 29), two unresolved. Of the eight inversions, three were within one layout box, including two warning-label pairs on M10 p. 3.
- On the **same 990 comparable pairs**, native had 17 inversions, XY on native lines five, Docling rule stage on simple blocks seven and PyMuPDF eight. PyMuPDF corrected all 17 native inversions in that subset but introduced eight different ones. These small differences do not establish an overall winner.
- Treat a shared layout box as a grouping prediction. On 203 comparable within-paragraph pairs, PyMuPDF joined **199**, versus **122** with the simple native block rule. On 322 comparable boundaries it wrongly joined **35** (22 heading/content and 13 other blocks), versus **57** with the simple rule. A box is not necessarily a paragraph. This excludes 18 positive and ten negative links without a match.
- The earlier literal-only diagnostic on the same 93 attachment-free pages finds 221/221 correct comparable PyMuPDF Markdown pairs. Only 207/965 were comparable across all four outputs: PyMuPDF and LiteParse 207, Xberg 206, native 203. The geometry-aware comparison above exposes errors that the limited literal test misses.

## Headings, text, images and OCR

| Surface | Individual anchors /183 | Ordered pages /62 | Two columns /8 |
| --- | ---: | ---: | ---: |
| PyMuPDF native text | 172 | 54 | 8 |
| Layout Markdown, raw | 167 | 52 | 6 |
| Layout Markdown, earlier limited cleanup | 170 | 54 | 7 |
| Same cleanup, with local OCR on five image targets only | 181 | 59 | 7 |

The native figures equal the earlier PDFium results on these anchors, not necessarily on all text. The same three form pages failed sequence order. Earlier cleanup strips bold and heading markers and unescapes periods. The remaining non-image Markdown failures were B03 p. 21 (order), M09 p. 271 (underline markup inside the phrase) and Q01 p. 2 (a retention period split across two table cells). Removing underline and mark tags additionally recovers M09, not Q01.

Of 44 preselected titles on 27 pages, 43 matched a JSON `section-header` exactly after whitespace normalization; two of those also matched running headers. One matched only `page-header` (M16 p. 5). With the previous Markdown comparison, 33 matched ATX headings, ten occurred as spans and one did not match. After additionally stripping `<u>` and `<mark>` wrappers, 43 matched ATX headings. These are positive-only checks. On Siemens pp. 1257 and 1269, both parent/child pairs survived as headings. On p. 1269 the running header already names the new CPU while the preceding table still belongs to the old one. A matching title does not establish section ownership.

For Q05 pp. 1, 7, 8, Q08 pp. 3, 28 and graphic F07 p. 1, enabled local automatic OCR (`deu+eng`, default 150 dpi, installed Tesseract 5.5.0 fallback, no RapidOCR). The five text cases regained 11/11 anchors in order, yet on Q05 p. 8 the expected tolerance sign `±` became `#` or `=` while the 2011–2018 interval survived. F07 returned empty Markdown with and without OCR. Without OCR, F07 and Q05 p. 1 had no layout boxes, despite visual content. An independent page inventory still matters.

The parser reported OCR activity but the returned `full_ocred` field was false on all six pages. In the installed `pymupdf4llm/helpers/document_layout.py` the boolean starts false and is passed to the page record without being set in the OCR branch. Do not use it to establish absence of OCR. This probe does not validate automatic OCR selection beyond these examples.

## Full Siemens manual: coverage and batch dependence

Processed the original M03 in one open document, 61 consecutive `Document.to_markdown(page_chunks=True, use_ocr=False)` calls of up to 24 pages. Not a one-call memory test. Verified the digest before and after, then read the saved results back. Physical pages 1–1,456 occurred once in order, none empty after trimming. The output contained 3,103,235 UTF-8 bytes of Markdown, 19,461 box ranges (601 whitespace-only or empty) and all 34 selected anchors in order across 12 checked pages. The 1,513 boxes labelled table are not a count of verified tables. Wall time 761.3 s including startup and writing selected chunk fields; highest recorded Python process high-water RSS 703,724 KiB (687 MiB). Other probes overlapped part of the run. No cross-platform or throughput claim.

**Batch size changes the Markdown hierarchy.** Six of the 16 pages shared with the separate selected-page run had identical Markdown. Ten differed; all 16 matched exactly after removing only leading ATX hash runs before spaces. Box classes and geometry were identical on all 16. For example, the A.6 heading on p. 1257 was level 3 in the selected-page call and level 1 in the batch. The installed `update_header_tags` ranks observed header font sizes across the pages passed to that call. Do not equate these levels or resulting offsets with stable source structure.

On pp. 1257 and 1269 the top-margin CPU labels were classified as running headers and the later body titles as section headers. On pp. 1258 and 1270 the repeated margin labels at the same vertical band were classified as section headers. The 200 kB entry on p. 1270 is for CPU 1215C, not CPU 1214C. Counting headings or retaining all numbers cannot prove correct attribution.

## Provenance and isolation

All 2,025 Markdown box ranges on the 143 selected pages were contiguous and ended at the Python string length; 184 slices were whitespace-only or empty. On 130 pages the final index differed from the UTF-8 byte count. These are Markdown positions, **not** native text byte offsets. The layout JSON also includes filename, metadata and form fields, and page chunks carry a file path; do not copy raw reports into a bundle.

Installed 2.3 source: `pymupdf4llm/helpers/document_layout.py` builds cell text with `get_table_details`, creates chunk offsets with `make_page_chunk`, and removes `StructTreeRoot` from the in-memory PDF catalog in `parse_document`. The test opened separate read-only source files without saving. Do not assume a live document object is unchanged for subsequent structure inspection. `pymupdf/table.py` documents the default layout gate in `find_tables`.

Local evidence identifiers (SHA-256): corrected structure reference `395fd7006bbe9fe4c7a1bed0f74d03633bdd4f25013fae5f044fbe94a2e3fe09`; ordered digest lines for the 42 existing excerpts `d712ad5be5619a46510ed79e95028b9f837cf0e17179129019db58f18bbf8cc5`; local probe manifest (`sha256sum *.py box layout_marks | sha256sum`) `7ea33532d2add16f7315f8673f0569cb6f337dee476727ea73ab37ff99ba97c9`.

**Interpretation:** the strongest evidence for PyMuPDF here concerns table candidates and local block boundaries, not replacing the native text or treating Markdown headings as authoritative. Neither agreement between two outputs from the same package nor a nonempty page establishes completeness. No change to the converter follows from this report alone.
