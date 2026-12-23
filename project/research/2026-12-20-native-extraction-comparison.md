# Native PDF extraction: text, order and structure — 2026-12-20

**Question:** Can PDFium supply a useful native evidence layer without adopting a universal parser, and what needs additional processing? **Verdict:** yes for page text and positions on this sample; no single order or Markdown representation reliably preserves structure. This is exploratory evidence, not an accepted specification, extraction policy or dependency decision.

## Design and controls

Used originals from the [local corpus](2026-12-19-conversion-corpus-and-tools.md) under OS network isolation, read-only inputs, no OCR or external vision. Analysis evidence is from [4504d48](2026-12-20-pdf-analysis-evaluation.md). No product code changes. Python 3.12, pypdfium2 5.15.2, LiteParse 2.26.0, Xberg 1.5.5. Reused [table associations and selective Docling results](2026-12-19-real-table-comparison.md) instead of rerunning expensive checks. No embedded files opened or pages imported for this probe.

100 different physical pages in 29 documents: 37 previously checked table targets, 62 ordered text cases (183 literal anchors) and a graphic without text (F07 p. 1). The 63 new pages were selected for visible content and layout variety, not proportional sampling. Annotations were read from local renders before this comparison, not transcribed from parser outputs. One correction after scoring: B04 p. 66 had been transcribed without the visible infix `zu`; checked the enlarged original, corrected the reference for all engines. The local final anchor list SHA-256 is `7b279eb1eba3b6d5944c8bb86f08c13f394564f068da1828ab6d54b83472a983`. One evaluator, no blind second annotation. Some pages were familiar from prior probes.

New page set (physical, 1-based): M03 1/25/28/31/117/406/533/594/1257/1269/1270/1430; M02 28/35; M05 141/618/678/776/1120; M08 25/70; M07 7/14/35; M16 4/5/14/15; M15 26/28/29; M09 140/271; B12 11/35; B01 4/99; B04 44/66; B05 72; B03 21/71; B02 31; B06 5/12; L06 18; L11 75; Q01 1/2; Q02 1; Q03 8/11; Q04 1; Q06 1; Q07 1; F01 1; F05 1; Q05 1/7/8; Q08 3/28; F07 1.

PDFium used `get_text_bounded()` on selected pages. LiteParse used `target_pages`, cap 2,000, page Markdown with text fallback. Xberg used full documents with page extraction and selected by returned page number. All engines returned all requested page IDs. Processing scopes differ, so timings are not a fair speed comparison. Xberg page content and its structured tables are **different output channels**. The earlier table experiment used isolated single-page inputs; do not identify its scores with this full-document test.

## Literal text vs order

An anchor is a visible string. A page passes if all its anchors occur in the reference sequence, non-overlapping, ignoring whitespace and normalizing NFC, preserving case. One extra diagnostic pass removes bold delimiters, ATX heading markers and Markdown escapes before periods. This is not a Markdown renderer; it does not judge intervening omissions, repeated matches, word boundaries, all page text, units or table membership. Smaller differences are not evidence of general superiority.

| Method | Raw pages in order /62 | After limited markup removal /62 | Individual anchors found /183 after cleanup | Two-column subset /8 after cleanup |
|---|---:|---:|---:|---:|
| PDFium bounded text | 54 | 54 | 172 | 8 |
| LiteParse | 51 | 52 | 172 | 6 |
| Xberg | 51 | 53 | 168 | 8 |

All three returned empty text on the text-free graphic. On five pages the tested text was in images (Q05 pp. 1, 7, 8; Q08 pp. 3, 28); no engine recovered those anchors. On the other 57 pages, PDFium preserved every selected anchor but missed order on Q01 pp. 1–2 and F05 p. 1. Xberg lacked two chart numbers in L11 p. 75 and heading anchors in Q06/Q07 p. 1. On M03 p. 594 both Markdown tools interrupted IP addresses with bold markers; these were not actual digit losses. B12 p. 11 had a heading split across two Xberg heading lines.

After defining the checks, added nine separate controls from two other documents (P01 pp. 1/3/5 and P02 pp. 1/2/4/6/8/9). All three passed 9/9 with limited cleanup. The local control list SHA-256 is `2bf44a86a3a6fa439b1adcba8a0dfd96f036e54c353b463dca07777ac2eecab6`. These are additional, not part of the 100; too small and homogeneous for an acceptance gate.

## What geometry changes

A disposable spatial alternative grouped non-space characters by rounded baseline inside the effective page box, then sorted by descending baseline and ascending x. It recovered the three PDFium order failures, but broke **all eight** column cases (B12 11/35, B04 44/66, B05 72, B03 21/71, B02 31) and Q04 p. 1. Overall 48/62. Applying it only on pages with widget regions gave 55/62 in-sample, but Q01 pp. 1–2 are printed forms without widgets. Not an approved heuristic. Neither object order nor a global spatial sort is authoritative.

On 63 pages, 121,531 internal character slots; six pages had a bounded-text length different from the internal count. Concatenating raw Unicode slot values differed from `get_text_range()` on 25 pages despite equal lengths throughout this sample. The independent installed API source check located the warnings in `pypdfium2/_helpers/textpage.py:23–30,104–123,174–221,241–252`; `pageobjects.py:181–219,245–278` exposes font evidence. Internal slots, decoded string offsets, normalized offsets and UTF-8 bytes must not be interchanged. A text object can be absent, and a font is not a semantic label. No rotated-page quality conclusion.

## Combining analysis with parser results

Joined 44 selected visible heading references by page and outline ID (11 strict, 33 supplementary). Compared the expected title plus any printed prefix to output after limited cleanup. This is an alignment probe **conditioned on known evidence**, not heading recall or an automatic rewrite. Reference indices: M03 6/70/270/321/379/714/715/723/724; M05 1027/1028/1123/1273/1274/1275; M07 7/8/9/62; M08 34/35/36/191/193; M16 5/6/7/9/10/23/25; M15 18/19/20/21/22/24; M09 67; B12 12/47; B01 2/43; L06 6/7.

- PDFium: 40 whole-line matches and four spans. These are textual matches, not semantic heading tags or necessarily unique locations.
- LiteParse: 37 single matching ATX headings, one plain line, two spans and four exact pipe-row matches. The four rows are the strict parent and child pairs on M03 pp. 1257 and 1269. The repeating header also contains the product label, so matching the first occurrence would be unsafe. On M05 p. 776 a two-line title was split into bold body and an ATX heading.
- Xberg: 38 single matching ATX headings, five plain lines and one span. Escaped periods accounted for eight initial comparison failures, not missing titles. It preserved the M03 parent and child headings as headings. The M16 spaced-number caveat still applies to Knowflake's hierarchy evidence.

## Checks that do not suffice

- Four in ten page-area units as an exploratory minimum image fraction flagged all five image-text misses **and** Q02 p. 1 (native anchors present) and F07 p. 1 (no text expected). Checking only empty text misses Q05 pp. 7–8: both have native headers but raster report content. Neither test establishes an OCR requirement.
- A raw digit-run comparison (distinct runs of at least three digits per page) found 59 of 647 PDFium page/run pairs absent in LiteParse and 84 in Xberg. Headers and page numbers are included. These are review signals, not measured errors.
- With whitespace removed and two hyphen/minus variants mapped solely for comparison, PDFium and LiteParse contained all 37 table target strings; Xberg page output contained 35. This can match a substring or the wrong cell. In the earlier structured results, **11 of 13** failed LiteParse associations and **13 of 21** failed Xberg associations still had the target as an exact cell somewhere. Conversely one correct LiteParse association lacked that exact standalone cell. Checking values alone cannot verify relationships. In L11 p. 254 the Xberg page output split a six-digit value across cells. In Q01 p. 3 the sign is represented by a Unicode hyphen in native text. Never normalize away sign evidence in the source.
- The earlier selected Docling subset recovered seven of seven targeted relationships but had adjacent-cell errors. No new Docling run or universal ranking. No autonomous escalation threshold derived.

## Recommendation for discussion

Start with an opt-in native page-text and provenance boundary in the converter, without a new runtime dependency. Preserve physical pages, original text including separators and signs, source identity, measurement limits and links to positions where reliable. Distinguish an empty native layer from an extraction failure and from verified absence of visible text. Keep raw text independent of derived order and heading evidence. Avoid forcing a full analysis JSON round-trip. Treat layout reconstruction, checked table associations, external engines, OCR, Markdown and Core ingestion as later consumers. Decide the public representation and resource budget separately before implementation.
