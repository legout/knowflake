# Headings without PDF bookmarks: keep the current rule

**30 December 2026 · Research for [#120](https://github.com/legout/knowflake/issues/120), not approval to build.**

**Stop.** The strictest rule required recurring emphasis, sequential numbering and an exact match in the printed contents, including the page number. It found 136 complete headings and no wrong ones in the held-out families. But **only two** were in PDFs that actually lacked bookmarks. Neither was safe to place in the reading copy. Of the 128 that passed placement, 125 came from one already bookmarked report. Looser rules split titles and would start sections at the wrong words. I would not change [0006 R4](../specs/2026-12-24-0006-r4-confirmed-headings.md), even for a particular document family, on this evidence.

The issue reports 31 of 54 readable PDFs without bookmarks, including L08 (306 pages) and L11 (356), and 109/168 heading-or-label hits plus 50/168 other texts called titles by Unstructured. Those are **issue figures**, not the reference or a baseline rerun here. All results below are **measured here** at `00fa4bdc4282b8b7a6d183947776864b45a02b5b`. Page numbers are physical, starting at 1.

## Two references

I checked the selected [public corpus](2026-12-19-conversion-corpus-and-tools.md) files against their catalogue digests. Predictions used only native lines and geometry, never outline titles, targets or levels.

- **A · Hide existing bookmarks.** All 317 pages of four PDFs. Separately, [Headings](../../packages/knowflake-convert/src/knowflake_convert/headings.py) confirmed 300 of 370 bookmarks under C4a, before placement. M07 56/63, B12 81/98, M16 14/50, L06 149/159. Q03 had 0/20 and was replaced by L06 before scoring. For the numbered and contents rules I checked **every** unmatched prediction on a rendered page: 41 of 50 were real, including ten licence headings on M07 pp. 36–39. These count for precision, not in the fixed recall denominator. A measures recovery of confirmations, not all printed headings.
- **B · No bookmarks.** Before computing candidate features I hand-marked all 107 sampled PDFium renders: 116 printed section starts, levels where discernible, and distracting text or regions. A section introduces material; cover titles, running furniture, captions, chart keys, table cells, field labels, inline leads and list items aren't sections. Count an entire wrapped title once; promoting either fragment is wrong. L08 had running heads and theorem statements but no separate body heading in this draw; I excluded the scan's text layer altogether. Q08 had 27 starts but native lines on just four sampled drawing pages, none corresponding to a heading. Only 77/116 starts aligned to a complete single native line. Misses stay in the denominator.
- **Draw and split.** Python 3.12 `Random(120)`, successive sorted samples without replacement from 1 through each page count, in this order: Q08 20, Q05 9, Q06 1, Q07 1, B02 16, B06 14, L11 22, L08 12, Q01 7, P01 5. Q05–07 are one 8D family. Six families per half, not pages split within a series. I froze the rules after development and scored the other six once. The same reader annotated both halves and adjudicated A; this is not independent replication.

## What counted as evidence

I used [native lines](../../packages/knowflake-convert/src/knowflake_convert/headings.py) in PDFium order with positions, on unrotated pages, rejecting missing or non-painting glyphs. Line style is the most common combination of face, transformed size (tenths of a point) and weight among non-space glyphs. Body is the document's most frequent style by letter count on lines of at least 30 characters outside the outer 10% top and bottom; fall back to line count. This is a proxy, particularly on forms.

Here each cue is tested **alone** on B, before any title filter. Cells are **true starts / lines with cue**, not proposed Markdown headings. Recall divides the numerator by 68 or 48, respectively. All 939 development and 2,723 test lines are eligible for this comparison.

| Cue | Development | Held out |
| --- | ---: | ---: |
| Size ≥1.12 times body | 9/22 | 30/92 |
| Heavier than body and ≥600 (bold, black or heavy face treated as 700; missing weight 400) | 35/162 | 29/251 |
| Gap above ≥0.65 body sizes | 37/367 | 36/609 |
| Gap below ≥0.30 body sizes | 22/457 | 21/1,316 |
| Same style on ≥3 pages | 32/918 | 36/2,537 |
| Decimal sibling in sequence | 1/34 | 22/50 |
| Printed contents match including folio | 0/0 | 2/2 |

Gaps are to the closest line overlapping horizontally, or the page edge. A decimal prefix has one to five components, at most two digits each, starts nonzero, optionally ends in a dot and precedes a space and a letter. Require a same-style previous or next sibling (same parent, final component ±1) in the corresponding direction within 25 pages, excluding contents.

I looked for a standalone English or German contents label in the first 20 pages and at least four title rows ending in Arabic folios, continuing on adjacent pages meeting that count. Strip leaders; require a unique case-folded, space-normalized title and folio match. The physical-minus-printed offset must win uniquely on at least three pages from margin numbers (isolated or at an end, including page counters), and the destination must itself show the folio. Q05's counter is too far inside the page. L11 pp. 152, 166 and 170 fuse the number with running text. Missing evidence is not permission to assume the physical number.

**Combined rules.** Require one whole native line (`_whole`), outside contents and both margin bands, 4–100 characters, ≥3 letters, no dotted leaders or final `.,;:!?`, recurring style and either size or weight above. Add **F** = decimal sequence, **C** = contents match, or **H** = both. **G** adds both gaps instead, a stress test on B only. H is the narrowest rule tried. One whole native line can still be part of a printed title.

## Results by family

**H precision** counts complete headings among finds; **recall** counts reference hits among known starts. The last column repeats both *after* placement. A dash means no denominator, not 100%. The middle columns show the alternatives before placement as **correct / all finds**.

| Half · reference · family | F | C | H precision | H recall | H placed: precision; recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Dev A · LinuxCNC M07 | 64/64 | 56/56 | 54/54 | 54/56 | 54/54; 54/56 |
| Dev A · ATE accounts B12 | 19/22 | 6/6 | — | 0/81 | —; 0/81 |
| Dev B · IHK project Q08 | — | — | — | 0/27 | —; 0/27 |
| Dev B · FMS instructions P01 | — | — | — | 0/12 | —; 0/12 |
| Dev B · DPMA report B02 | 1/1 | — | — | 0/29 | —; 0/29 |
| Dev B · Euclid L08 | — | — | — | — | —; — |
| Test A · Mitsubishi M16 | 3/3 | 16/17 | 3/3 | 3/14 | 3/3; 3/14 |
| Test A · UBA report L06 | 133/137 | 141/142 | 131/131 | 128/149 | 125/125; 122/149 |
| Test B · 8D Q05–07 | 15/15 | — | — | 0/18 | —; 0/18 |
| Test B · UNIT inspection Q01 | — | — | — | 0/3 | —; 0/3 |
| Test B · ECB minutes B06 | — | — | — | 0/7 | —; 0/7 |
| Test B · WHO report L11 | 6/10 | 2/2 | 2/2 | 2/20 | —; 0/20 |

Three H hits outside the A reference are genuine L06 headings on pp. 36, 41 and 42. The M16 hits all sit on p. 32. On B, F alone kept 15/18 starts in the 8D family after placement, **all from Q05**, not three independent successes. G found 17/45 correct in development and 16/56 on test; after placement just 11/22 and 1/7. Space and repeated emphasis do not identify a section.

## Placement and every wrong promotion

I replayed each combination separately through [the converter's page writer](../../packages/knowflake-convert/src/knowflake_convert/conversion.py), substituting predicted native ranges for confirmed ranges, rebuilding margin evidence without bookmarks, suppressing image reading and checking emitted heading ranges in memory. LiteParse layout (OCR off), drawn grids, [R5 kept tables](../specs/2026-12-25-0006-r5-tables-on-their-own.md) as units and R4 C4b stayed in the placement path, not recognition. This matters: [#86](https://github.com/legout/knowflake/issues/86) found both neighboring-column errors and valid titles between tables. Neither a row sort nor adjacency proves ownership ([earlier benchmark](2026-12-21-pdf-structure-benchmark.md)).

| Held out | Precision before → after | Reference recall before → after | Withheld correct / wrong |
| --- | ---: | ---: | ---: |
| F | 157/165 → 145/149 | 152/211 → 140/211 | 12 / 4 |
| C | 159/161 → 143/144 | 145/211 → 137/211 | 16 / 1 |
| H | 136/136 → 128/128 | 133/211 → 125/211 | 8 / 0 |

All eight H losses reached the order check: L06 pp. 22, 61, 112, 129 and twice on 149; L11 pp. 142 and 181. On 142 a chapter title printed above is stored after the candidate. On 181 a right column stands wholly to its right above and below. So **0/48** unbookmarked test starts would reach Core under H. No held-out H candidate shared a page with a kept table; this is not a new validation of the grid exception.

Wrong finds below are before placement; **kept** means they would still be written. H had none.

- **F:** first line of a wrapped heading on B12 pp. 57, 62, 69 and four on L11 p. 181 (all blocked); L06 pp. 23, 24, 26, 28 (**all four kept**).
- **C:** M16 p. 27 omits the second line of a qualified heading (blocked). L06 p. 26 matches the **second line alone** in both contents and body (**kept**). F and C can split the same heading in opposite ways.
- **G, development:** P01 p. 2 bold warning (**kept**). B02 p. 12 three table captions, three column headers and three totals; p. 38 QR callout; p. 50 two heading fragments, chart caption and total (**last two kept**); p. 58 two heading fragments (**both kept**); p. 78 two headers and a total, p. 89 total (**all four kept**); p. 93 six table labels/headers or totals (**two kept**); p. 94 one table header.
- **G, test:** Q05 pp. 3–9 two masthead lines each (**one kept on 3, both on 7 and 8**); Q01 p. 3 two column labels and pp. 3–7 one repeated field value each. L11 p. 4 copyright line on an all-white render (**kept**); table labels on pp. 258 (4), 260 (1), 270, 278, 281, 284 (3 each), 310 (1). A text object in a painting mode need not be visible.

## Depth and what a reader would know

On H hits with reference levels (bookmark depth for A, hand-marked for B), decimal component count was right **54/54 dev, 133/133 test**. Ranking distinct predicted styles by descending size then weight gave 0/54 and 131/133; ranking contents indents in six-point bins from the left gave 54/54 and 34/133. Flat level one gave 0/54 and 7/133. After placement the test counts are 125, 125, 31 and 7 correct out of 125, respectively. This is conditional on a restrictive selection. On F, four B12 reference hits had local one-part numbers but bookmark depth four. Missing parents cannot be recovered just by counting dots.

[Core segmentation](../../packages/knowflake/src/knowflake/write.py) pops equal or deeper levels. Flat headings would still delimit passages but all would be siblings: no parent path and no child content in the parent's [section context](../../packages/knowflake/src/knowflake/common.py). Even correct local depths can attach to the wrong surviving ancestor if intervening headings are missing.

If later authorized, add a **separate recognition path**, not a weaker definition of confirmation. R4 C4a 1–3 and 5 would need alternatives to destination, band/title, parent-number and unique bookmark claims; retain complete unique native occurrences, conflict rejection, margin exclusion (4), no OCR and no size-only inference. Revise the final no-bookmarks sentence, C4b's depth source and C4c's notice/report rules, not C4b's placement safeguards. No changes proposed to table decisions.

Keep the printed heading untouched. Put “Recognized heading — no bookmark confirmation” in a separate generated notice; identify its block separately from source text. In the report distinguish heading basis, evidence and depth source, retaining native ranges, box and final Markdown range. [C4–C5](../specs/2026-12-21-0006-cpu-pdf-conversion.md) mapping v1 can locate the heading and notice by separate final UTF-8 ranges on the physical page, **not** encode that distinction by itself. A machine-readable basis in the mapping would require an explicit schema and Core decision. A notice cannot repair a false section.

**Limits.** Offline probe, not end-to-end intake. No OCR, learned model, new dependency, Unstructured rerun, full-corpus estimate, product suite or deployment. No second annotator, no proof of every subsequent passage's ownership. Results concentrate in one family, like the numbered gains in the [earlier bookmark probe](2026-12-19-heading-and-layout-probes.md). A fresh unbookmarked family with repeated, safely placed hits would be needed before reconsidering.

Planning contract v1, installed revision unknown.
