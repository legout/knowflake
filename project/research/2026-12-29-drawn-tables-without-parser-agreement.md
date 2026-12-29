# Can a drawn table survive a LiteParse disagreement?

2026-12-29 · [#110](https://github.com/legout/knowflake/issues/110) · Research only. No change to [Spec 0006 R5, including its rulings](../specs/2026-12-25-0006-r5-tables-on-their-own.md).

**Stop. Keep the veto.** Even when the only disagreement was underline markup, a held-out table on M03 p1375 turned a footnote into another digit of a frequency. The grid was right. The extra digit was not. Both the native text and the other parser supported the wrong value.

Of the **173** gains in [#98](2026-12-28-structure-proposers.md), **157 were correct, 11 wrong and 5 undecidable**. Only **137** were disputed by LiteParse alone: **127 correct, 7 wrong, 3 undecidable**. Those seven were on 333, 339 (upper), 369, 370, 526, 581 and 1375. The veto prevents real errors, though it often fires in a different cell from the error. Neither of the two rules frozen before opening the holdout excluded all wrong tables. The recommended gain is **zero**.

## What would get through?

One table means one page-local grid, including its header. Pages are physical, starting at 1. Counts are additional tables / distinct pages bearing at least one addition. They are **not** pages becoming complete. C / W / ? are counts of correct, wrong and undecidable tables, not cells.

| Set | #98 gain | C / W / ? | LiteParse alone | C / W / ? | U | C / W / ? | U or P or both | C / W / ? |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M03 discovery | 88 / 78 | 83 / 3 / 2 | 71 / 61 | 67 / 3 / 1 | 41 / 33 | 40 / 0 / 1 | 55 / 46 | 54 / 0 / 1 |
| M03 holdout | 85 / 79 | 74 / 8 / 3 | 66 / 60 | 60 / 4 / 2 | 43 / 38 | 40 / 1 / 2 | 54 / 49 | 50 / 2 / 2 |
| **M03 total** | **173 / 157** | **157 / 11 / 5** | **137 / 121** | **127 / 7 / 3** | **84 / 71** | **80 / 1 / 3** | **109 / 95** | **104 / 2 / 3** |
| M05 | 23 / 22 | 23 / 0 / 0 | 17 / 17 | 17 / 0 / 0 | 13 / 13 | 13 / 0 / 0 | 13 / 13 | 13 / 0 / 0 |
| M06 | 26 / 24 | 26 / 0 / 0 | 15 / 14 | 15 / 0 / 0 | 10 / 9 | 10 / 0 / 0 | 10 / 9 | 10 / 0 / 0 |
| M09, M10, M14 (each) | 0 / 0 | — | 0 / 0 | — | 0 / 0 | — | 0 / 0 | — |
| **All six** | **222 / 203** | **206 / 11 / 5** | **169 / 152** | **159 / 7 / 3** | **107 / 93** | **103 / 1 / 3** | **132 / 117** | **127 / 2 / 3** |

Of those M03 pages, respectively 120, 91, 50 and 71 had no kept table before. Across the six manuals, U would add **107 tables on 93 pages** (67 previously without a table); the wider test **132 on 117** (88 previously without). Both fail even if all undecidable cases are set aside.

## Why the exceptions failed

The [current table check](../../packages/knowflake-convert/src/knowflake_convert/tables.py) compares both pdfplumber's and LiteParse's cell readings with native PDFium runs. It also checks LiteParse's body against the ruled bands before taking its header. **#98 disabled both parsers' per-cell vetoes and the body split/placement veto**, not just a LiteParse text check. In M03, 32 gains failed both parsers' checks and 4 failed pdfplumber alone. LiteParse alone means keeping pdfplumber agreement, not dropping LiteParse as a source of evidence.

I drew 78 of the 157 sorted M03 page numbers with Python 3.12 `Random(110).sample`, keeping all tables of a page together. After inspecting only the discovery set, I froze these two alternatives before examining the rest or the other manuals:

1. **U, the narrow test.** On a drawn grid only, allow a mismatch in LiteParse's cell string only if removing inserted, balanced, non-nested `<u>` and `</u>` pairs gives the exact native value. No such tags in the native value. Never change the native output.
2. **U with P, the wider test.** Also allow one header cell where LiteParse substitutes one space for a single run of exactly four ASCII periods. No other punctuation change. U and P can occur in different cells of the same table.

Both require a positioned, unspanned LiteParse header, the same full body split and placements, and exact pdfplumber agreement. In **every** cell the assigned LiteParse item IDs must be nonempty, their centres inside the corresponding drawn cell, and their texts joined in supplied order with spaces equal to the native cell under the existing whitespace fold. Together they must use the table's items exactly once. Check positioned body cell boxes against their own cells too. Do not ignore arbitrary whitespace, strip native markup, repair identifiers or infer missing rows.

Keep all other R5 checks: rectangular, filled and unmerged, one cell per touching native span, one uninterrupted native run per cell, exact character accounting, supported first row, letter and duplicate-number tests, no cut ends or separating strip. On native-order pages retain non-overlap, one matching block and one continuous table stretch. No changes to accepted pages, page order, notices, attribution or review policy. These are **failed experiments**, not permission to implement.

### Wrong in M03

- **333, 369, 370, 526, 581, 1375:** a raised note digit became part of a header word (333), a parameter identifier (369, 370), a header and a code (526), three port numbers (581) or a frequency (1375). The printed notes distinguish the markers from the values. **U admits 1375; adding P admits 526 too.** On 1375 the markup dispute was in the header, not the affected body cell.
- **108, 264, 339 (upper), 1032:** flattening a wrap put a space inside quoted escape sequences, a parameter name, an exponent in a quoted output, or a variable name, respectively. The equivalent examples, unbroken identifiers in the descriptions or the notation on the page disambiguate these from prose wrapping.
- **771:** the two body cells are illustrations with callouts. Two control characters do not represent them. Here pdfplumber, **not** LiteParse, supplied the veto.

**Undecidable in M03:** 387, 1246 and 1258 retain a separated digit but lose the distinction between reference and index in a flat label. On 933 two aligned pairs share a ruled band; the flat cells do not establish the pairings. On 1283 the word boundary after a suspended hyphen is uncertain in the flat label. None counts as verified.

No selected grid used data, a title or half a two-level header as its header. I found no two tables fused, headerless page continuation, cut first row or cut last row. A repeated header after a page break is not a join. On 1368 the drawn grid keeps the wrapped row together, unlike the model result in #98.

## Disagreements by check

Each row gives the **correct / wrong / undecidable** shares as counts out of its total. Pages without a mark are correct; **!** wrong, **?** undecidable. Repetition means multiple grids. On 339 the upper grid fails placement and the lower one is P; on 516 the upper is U and the lower fails placement.

| M03, disjoint cause | Total | C / W / ? | Pages |
| --- | ---: | ---: | --- |
| LiteParse only: U | 84 | 80 / 1 / 3 | 70, 74, 75, 79, 81×2, 144, 149, 151, 173, 174, 205, 217, 235, 236, 238, 240, 305, 308, 338, 387?, 389, 415×4, 416×3, 417×3, 418×4, 419×2, 424, 441, 446, 455, 459, 516, 530, 563, 633, 641, 642, 644, 647, 655, 662, 670, 671, 892, 895, 930, 943, 944, 954, 997×2, 1045, 1085, 1091, 1096, 1102, 1142, 1147, 1148, 1152, 1154, 1238, 1246?, 1251, 1258?, 1289, 1315, 1323, 1324, 1368, 1375!, 1426 |
| LiteParse only: P | 14 | 13 / 1 / 0 | 330, 339, 340, 381, 399, 401, 402, 404×2, 406, 489, 526!, 1098, 1110 |
| LiteParse only: U and P | 11 | 11 / 0 / 0 | 326, 949, 951, 956, 958, 960, 967, 991, 1104, 1106, 1120 |
| LiteParse only: itemless body slots | 3 | 3 / 0 / 0 | 707, 914, 1080 |
| LiteParse only: fewer rows | 3 | 3 / 0 / 0 | 249, 253, 946 |
| LiteParse only: displaced centres | 11 | 8 / 3 / 0 | 107, 279, 333!, 339!, 516, 518, 523, 581!, 645, 873, 1413 |
| LiteParse only: text stops early | 5 | 3 / 2 / 0 | 231, 354, 369!, 370!, 433 |
| LiteParse only: extra space at raised letters | 6 | 6 / 0 / 0 | 478, 488, 492, 495, 499, 515 |
| Both: space after a line-end hyphen | 30 | 25 / 3 / 2 | 108!, 161, 260, 264!, 265, 296, 344, 380, 391, 480, 510, 607, 624, 634, 646, 676, 692, 704, 705, 718, 933?, 961, 964, 1010, 1032!, 1052, 1079, 1129, 1168, 1283? |
| Both: subscript spacing / order | 2 | 2 / 0 / 0 | 1394, 1397 |
| pdfplumber only: callout or subscript | 4 | 3 / 1 / 0 | 771!, 1344, 1350, 1396 |

I counted the body gate first, then cell comparisons, assigning mixed text failures to the reason not covered by U or P. In `find_tables`, `_body` fails on itemless cells. Three shorter bodies omit items; all 11 placement failures have reused item IDs and the centre of at least one cell's item union outside its own column. In `_verify`, the five short readings are prefixes with omitted item IDs despite complete region-level accounting. In the U and P groups, the only differences are between the **cell string** and its own intact underlying items. These are observed paths at the converter boundary, not claims about LiteParse's internal intent. The 11 with both transformations are not a third blind test: picking them after seeing the misses would reuse the holdout.

**M05, all correct.** U: 72, 396, 798 (upper), 808, 809, 842, 843, 845, 855, 867, 923, 930, 977. Displaced centres: 406, 407. Itemless slots: 805, 807. Underlining plus pdfplumber spacing: 798 (lower), 810, 838. pdfplumber alone: 387, 566, 874 (spacing or displaced subscript).

**M06, all correct.** U: 73, 407, 821 (lower), 832, 833, 842×2, 867, 892, 957. Displaced centres: 418. Itemless slots: 825, 829, 831. Short reading: 822. Both parsers at a hyphen: 112, 657, 870, 950. Underlining plus pdfplumber spacing: 403, 821 (upper), 823, 834, 863, 958. pdfplumber spacing alone: 900.

## Single remaining obstacle, counts only

These are **unverified drawn proposals**, not printed-table counts. The first triple isolates one obstacle with the existing parser checks. The second isolates it **after** the #98 disagreement veto is already off. H = no evidenced header, E = empty cells, M = merged cells. No imputation or proposed policy.

| Manual | Disputed drawn grids | H / E / M alone, agreement retained | H / E / M alone, #98 baseline |
| --- | ---: | ---: | ---: |
| M03 | 1,297 | 12 / 125 / 0 | 69 / 147 / 81 |
| M05 | 109 | 0 / 3 / 0 | 6 / 5 / 1 |
| M06 | 125 | 0 / 2 / 0 | 3 / 5 / 0 |
| M09, M10, M14 (each) | 0 | 0 / 0 / 0 | 0 / 0 / 0 |

- H waives header evidence (including label contrast), not the letter or repeated-number safeguard. With agreement on, the body must still match **below** row one. Separately, 11 more in M03, 2 in M05 and 3 in M06 match if LiteParse calls the entire grid body: those also fail the body-length test and are not in the strict H column.
- E counts blank body slots only, with a fully supported header and no merge. For agreement, LiteParse must show the same empty slots, no assigned items there and exact positioned values elsewhere. Its automatic rejection of those same empty slots in `_body` is part of the empty-cell obstacle.
- M counts nonempty rectangular spans tiling the grid, with an ordinary header and no other holes. No M survivor had full text agreement. For both E and M, require a native text middle on every row of anchors to run the end checks. Keep item accounting, exact ownership and continuity for populated anchors, overlap, extent and separator checks. On M03 alone, 287 proposals had empty slots without holes, 472 holes without empty anchors, 123 both. A hole can also be misalignment and a visually occupied cell can lack native text. Those raw counts are **not** sole failures.

## Evidence and limits

- At `2abda1647016de5a316a5f83a4841f58bbbd9f34` I verified M03's SHA-256 against [#98](2026-12-28-structure-proposers.md), replayed its saved evidence with the locked converter and matched the **exact 173 page/region keys** out of 1,403 regions on 815 disputed pages. For the other manuals I used the [first pass](../../packages/knowflake-convert/src/knowflake_convert/conversion.py) in 16-page batches, through the table and structure checks. The 1,347 / 1,387 / 334 / 250 / 674 pages of M05 / M06 / M09 / M10 / M14 reproduced the R5 counts of 71 / 55 / 32 / 5 / 61 kept tables. Respectively 617 / 609 / 177 / 83 / 377 pages had a table dispute. I included only drawn proposals with text on table-dispute pages, excluding tables already kept. Zero gains does not mean no tables or no disputes.
- Reference first: render the **whole page** at 3 pixels/point. Find connected horizontal and vertical rules from pixels; measure long dividers and partial lines, and inspect shading independently of proposed boxes. Assign PDFMiner glyphs by position to these bands, order lines and words spatially, then match the reference grid by extent. PDFMiner is not LiteParse or the native PDFium reader, but is shared with pdfplumber; its table extraction was **not** the reference. I viewed every selected table with context, enlarging difficult cells and checking raised digits against the notes. For grids near a page edge (top 16.5% or bottom 20%) I inspected adjacent page strips as well. I replayed LiteParse to check actual cell item IDs and text, not just block totals.
- All **4,000 M03 cells** were compared, including headers. All 173 grid dimensions matched. After folding spaces, 36 positional readings differed at hyphen wraps and two at the callouts on 771. Agreement on a sequence of glyphs still misses fused markers, broken tokens and illustrations. I allowed ordinary layout whitespace, explicit printed hyphens and typographic variants of the same symbol per [C3–C4](../specs/2026-12-21-0006-cpu-pdf-conversion.md), not changes inside literal values. Every M03 cell admitted by either frozen rule matched the positional text exactly, including the wrong ones.
- With fewer than 60 gains elsewhere, I took **all 49 on 46 pages**, in random order within each manual (sorted page/region keys, Python `Random(110 + manual number).sample` without replacement). All 639 M05 cells and 742 M06 cells matched, allowing six hyphen-wrap differences on M06. Across all 222 tables the largest difference between a drawn cell edge and the corresponding pixel rule centre was 1.84 points. Every recorded cell range resolved in the native comparison text (line-end hyphen marker rendered as a hyphen, whitespace folded).
- This is a page split, not a template split; both halves reuse layouts. One reader, no independent second marking or recall estimate for undetected tables. No inference about general error rates or the status of whole pages. Offline CPU runs (Python 3.12.8, LiteParse 2.26.0, pdfplumber 0.11.11, PDFium binding 5.15.2). No OCR, model, end-to-end export, product tests or deployment workflows. No implementation or specification approval implied.
