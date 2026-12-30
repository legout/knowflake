# Drawn tables without raised characters

2026-12-30 · [#119](https://github.com/legout/knowflake/issues/119) · Research only.

**Stop.** On documents outside the six #110 manuals and their other editions I found **one gain**, M07 p24, correct. That is too little to recommend a change. The other editions supply counterexamples, not independent confirmation: **15 of 123 gains are wrong**. Even excluding *every* detected raised group leaves **14 wrong**, including a header on M02 p359. A name wraps inside the header; the flat cell keeps a hyphen and adds a space. The same page prints the name intact.

The problem isn't deciding which row is the header. In these cases the row and column boundaries are right. The text in a cell can still be wrong even when pdfplumber matches the native text exactly. No change to R5, R7 or the converter.

## What the rule would add

One gain = one additional page-local grid, not a complete page. **Before** = passes except for LiteParse's objection, before checking raised characters. **Out** = blocked only by the frozen raised-character check. C / W / ? = correct / wrong / not established against print, counting tables. IDs grouped on a row with zero gains **each** gave zero. Pages and existing tables are totals for that row.

| PDFs | Pages | Already kept | Before | Out | Gain | C / W / ? |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| M07 | 39 | 0 | 1 | 0 | 1 | 1 / 0 / 0 |
| M08 | 83 | 0 | 0 | 0 | 0 | — |
| M11, M12 | 4 | 0 | 0 | 0 | 0 | — |
| M13 | 244 | 32 | 0 | 0 | 0 | — |
| M15 | 44 | 0 | 0 | 0 | 0 | — |
| M16 | 34 | 0 | 0 | 0 | 0 | — |
| B01–B06, B12 | 582 | 4 | 0 | 0 | 0 | — |
| Q01–Q10 | 132 | 0 | 0 | 0 | 0 | — |
| L06, L08, L11 | 834 | 1 | 0 | 0 | 0 | — |
| P01–P06 | 19 | 3 | 0 | 0 | 0 | — |
| F01, F02, F04–F07, T09 | 12 | 1 | 0 | 0 | 0 | — |
| **New set, 40 measured** | **2,027** | **41** | **1** | **0** | **1** | **1 / 0 / 0** |
| M01, other edition | 1,644 | 3 | 1 | 0 | 1 | 1 / 0 / 0 |
| M02, other edition | 1,498 | 296 | 136 | 14 | 122 | 105 / 15 / 2 |
| M04, other edition | 958 | 16 | 0 | 0 | 0 | — |
| **Other editions** | **4,100** | **315** | **137** | **14** | **123** | **106 / 15 / 2** |

Six more new PDFs were **refused, not zeroes**: F03 requires a password; T05–T08 and T16 failed the converter's attachment/annotation safety check. No bypass. Of 55 catalogued PDFs, the remaining six are the #110 manuals: three used for the sanity check below, three with no prior gains (M09, M10, M14), not a new test. “New” is relative to #110, not a claim that nobody has looked at these PDFs before.

There were 794 table-dispute pages in the new set and 2,311 in the editions. Zero gains need not mean no disputes: M08 and M13 had 22 and 194 such pages but no text-bearing drawn grid on them, M15 and M16 had 29 and 18 such grids but none passed.

## Rule frozen before opening the PDFs

- Measure additions only, on physical pages (from 1) with a table dispute in the [current first pass](../../packages/knowflake-convert/src/knowflake_convert/conversion.py). Leave kept tables and page order alone. Use [R5](../specs/2026-12-25-0006-r5-tables-on-their-own.md) on drawn grids as on native-order pages. Remove **only** LiteParse's cell-text and body split/placement vetoes. Keep pdfplumber's exact per-cell agreement with the native reading after the converter's whitespace fold and line-end hyphen representation. No inferred or repaired text.
- Still require positive **LiteParse header evidence** from the overlapping table block. Its own unspanned header must have one positioned item union per column, centred in the corresponding first-band cell, independent of the body split. Without an explicit header require the existing separate-line test against its positioned body, first-band placement and label contrast. No header from shading or row one by default. Keep the letter and duplicate-number checks.
- Retain the other [table checks](../../packages/knowflake-convert/src/knowflake_convert/tables.py): filled rectangle without spans, unique ownership of every touching native span, one uninterrupted native run per cell, exact LiteParse item character accounting over the region, one matching block, no overlap or intervening text, no cut ends or separating strip.
- Veto a **whole grid**, header included, on a raised run in any cell by native UTF-8 byte range. Use [R7](../specs/2026-12-30-0006-r7-raised-digits.md) digits exactly as [PageMarks](../../packages/knowflake-convert/src/knowflake_convert/raised.py) finds them (including signed numbers and lists), plus raised letters and signs (non-numeric groups) by [#114](2026-12-29-raised-note-digits.md) geometry. Also count separately what changes if “no raised characters” includes **all** geometric groups, even separated numeric runs R7 does not mark. Do not equate absence of a mark with absence of raised type.
- Use known horizontal upright glyphs. Group across whitespace only, baseline difference ≤0.5 pt, loose height difference ≤10%, gap −30% to +45% of previous height. Compare the near edge with the preceding or following neighbour across at most whitespace; require both font names, height 35–85%, rise 15–70%, gap −18% to +50% of neighbour height. R7 additionally requires contact with a preceding alphanumeric or following digit. Mark only after verification.
- Sanity check against [#110](2026-12-29-drawn-tables-without-parser-agreement.md), not a tuning set. Check all new gains or, above 60, at least 60 by Python 3.12 `Random(119).sample` on sorted document, page and top-to-bottom grid keys. Separate other editions; inspect line breaks, raised type and pictures deliberately. Judge the entire printed grid including labels, extent and literal values. **One wrong table blocks.** Too few independent gains cannot support a recommendation.

## Sanity check, not new evidence

I reran the [#98](2026-12-28-structure-proposers.md) relaxation as a control **only** on the 203 pages listed in #110. The counts and physical page lists match, including multiplicity and which grids passed pdfplumber (upper/lower distinguished on M03 p339, M05 p798 and M06 p821). The judgments below are #110's, **before** R7 formatting. I used the printed lists, not any lost per-table data.

| Control | #98 | pdfplumber agrees | R7 digits + raised letters/signs: correct / wrong / unclear | All geometric runs: correct / wrong / unclear |
| --- | ---: | ---: | ---: | ---: |
| M03 | 173 | 137 | 121 / 1 / 1 | 121 / 0 / 0 |
| M05 | 23 | 17 | 17 / 0 / 0 | 17 / 0 / 0 |
| M06 | 26 | 15 | 15 / 0 / 0 | 15 / 0 / 0 |
| **Total** | **222** | **169** | **153 / 1 / 1** | **153 / 0 / 0** |

- Exact pdfplumber agreement already excludes 53: 47 correct (30, 6, 11 respectively), four wrong (M03 pp108, 264, 771, 1032) and two unclear (933, 1283). These include the illustration failure on 771. No credit to a raised-character veto.
- Among the 169, R7 finds runs in eight grids, all M03: **333, 369, 370, 526, 581, 1375** (wrong) and **1246, 1258** (unclear). Six more, **478, 488, 492, 495, 499, 515**, are lost **correct** tables: raised letters, not R7 digits. No losses on M05 or M06 from raised type.
- **339 upper (wrong) and 387 (unclear) get through.** Each has a raised but separated digit in its header. Neither triggers R7. On 339 the error is in a *different* cell: a wrap inserts a space inside an exponent. The lower table passes correctly. On 387 flattening loses the reference/index distinction.
- Only counting **all** geometric groups reproduces the issue's retrospective 153 vs 16 split (6 correct / 7 wrong / 3 unclear excluded). Even then, catching the exponent is accidental. These figures cannot validate the filter that was selected from them.

## Print verdicts, all gains

**M07 p24**: correct, two columns, one bold header row and five body rows. All 12 cells, including literal punctuation, match. No wrap, raised run or illustration. **M01 p1591**: correct, 6 × 3. The break before a version is between tokens; M02 p1443 prints it on one line. **M04:** none.

### M02: 122 tables on 110 pages

**15 wrong.** Physical page; row:column from 1, including the header. All but the exponent retain a printed U+2010 hyphen **and** a space partway through a literal. The table counts once even for repeated damage.

| Page | Cell | What broke |
| --- | --- | --- |
| 274, 275 | 4:3 each | Quoted destination name and array keyword; intact in the adjacent operand and type examples. |
| 314 | 5:2 | Quoted parameter name twice; intact in the key. |
| 345 upper | 2:3 | Space after the exponent letter before its sign. The raised digit is in the header, separated by a space. |
| 359 | **1:2** | Instruction name in the header. |
| 550 | 15:1 | Field name; intact earlier in the description column. |
| 618 | 4:2 | Protocol name; intact in the row key. |
| 646 | 21:3 | Parameter name in a quoted table title; intact above. |
| 655 | 7:3 | Keyword. |
| 661 | 4:3 | Parameter name; intact elsewhere on the page. |
| 686 | 7:3 | Structure type name. |
| 1012 | 17:2 | Instruction name; also printed intact in that cell. |
| 1067 | 6:2 | Quoted counter name; see also 1037. |
| 1101 | 2:2 | Instruction name; intact further down. |
| 1154 | 9:2 | Address operand in a sum. |

On 655, 686 and 1154 the keyword designation, parallel type names and operand syntax respectively establish that a space inside the token is wrong. I did not find an intact repeat to establish the author's exact spelling. No reconstruction is needed to reject these. Even setting all borderline readings aside, **550 alone** defeats both interpretations of the veto.

**Two not established.** On **395** the header's separated raised digit becomes an ordinary digit, leaving reference vs index unclear. On **1383** all three state labels match, but the three indicator drawings beside them disappear. The labels describe the states; I did not count the table as a wrong text reading or certify the cells from text alone. These were the only unexplained drawings I found inside gained cells.

**105 correct** (× = multiplicity): 74, 78, 80, 83, 85, 86, 111, 153, 175, 176, 207, 219, 233, 237, 238, 240, 242, 332, 336, 344, 345 lower, 346, 388, 397, 407, 409, 410, 412×2, 414, 422, 423×2, 424×3, 425×4, 426×3, 427×2, 428, 432, 442, 450, 455, 464, 468, 499, 525, 527, 532, 573, 654, 658, 659, 669, 677, 685, 722, 802, 892, 911, 914, 933, 948, 961, 962, 964, 967, 969, 972, 974, 976, 978, 985, 1018×2, 1106, 1112, 1117, 1119, 1123, 1125, 1127, 1131, 1145, 1168, 1173, 1174, 1178, 1180, 1269, 1282, 1320, 1346, 1354, 1355, 1399, 1443, 1458.

### Can a broken value be recognized?

The **position** can be checked before whitespace folding. I found 673 internal line breaks in 335 cells of 102 edition gains, in both print and native text. Of these, 166 followed a hyphen across 56 tables (164 U+2010, two ASCII). That identifies all 14 hyphen failures here but also **42 correct tables**: prose hyphenation and suspended compounds are not necessarily broken literals. Rejecting every multiline cell would lose 85 correct tables. Conversely, searching only for the converter's special line-end hyphen misses the ordinary Unicode hyphen followed by a line break.

The exponent is different. A digit followed by the exponent letter at line end, with a sign and digits starting the next line, is a warning even without a hyphen. I found that boundary once in these gains, on 345 upper. I found no other split number. All-geometry exclusion removes this example by coincidence and the ambiguity on 395, not the other failures: **121 edition gains, 106 / 14 / 1**.

A later exception would need **independent protection against broken values**, including names in headers. Parser agreement and an R7 mark elsewhere cannot provide it. An uncertain literal would need its own rejection, not an automatic join or silent dehyphenation under [C4](../specs/2026-12-21-0006-cpu-pdf-conversion.md). These are retrospective diagnostics, not another tuned or validated rule.

## Would the R7 mark rescue the excluded tables?

**None excluded solely for raised type on the new set.** On M02, 14 were excluded. I applied `PageMarks.put` to each verified native byte range and read the plain cell spelling as the [writer](../../packages/knowflake-convert/src/knowflake_convert/conversion.py) would, then compared with print. All 11 R7 runs in eight grids were placed. **Three** whole grids became usable, **six** were already usable, **two** still wrong, **three** not established. The corresponding 14 M03 controls give the same breakdown (12 marks). The comparison below is by whole grid, not just the cell that triggered the veto. These are judgments *with* R7, not a revision of #110's original labels.

| M02 | M03 control | With R7 |
| --- | --- | --- |
| 339, 593, 1406 | 333, 581, 1375 | Recovered: header, ports, frequency respectively. |
| 488, 498, 502, 505, 508, 524 | 478, 488, 492, 495, 499, 515 | Already readable: ordinal letters. No R7 mark. |
| 376, 377 | 369, 370 | Parameter marker fixed, **type name still split** at 2:3. Intact on M02 p398 and M03 p390. |
| 535 | 526 | Code fixed, header digit after punctuation still flat. |
| 1277, 1289 | 1246, 1258 | Frequencies fixed, separated label digit still flat. |

Counting all geometric groups instead excludes **16** grids in each manual. The extra two in M02 (345 upper and 395), like M03 (339 upper and 387), have **no** R7 marks. This recovers no further grid.

## Evidence and limits

- Frozen at `0dad6f3` before opening the PDFs. Locked CPU converter at `fefa18e`, Python 3.12.8, LiteParse 2.26.0 (16-page batches, OCR off), pdfplumber 0.11.11, pypdfium2 5.15.2. Checked size and SHA-256 against the 2026-12-19 catalogue. Used inventory, native extraction, original table and structure checks to establish the baseline, then replayed the disputed candidates in memory. Of 6,127 measured pages outside the controls, 71 had no nonblank native text. No failed native pages or missing parsed pages with native text. Counts describe the first pass, not an export or a census of printed tables.
- I checked **every gain**, not a sample: **124 tables on 112 pages, 2,835 cells**, plus the 14 excluded M02 grids (371 cells). Also revisited the 16 M03 controls with detected raised type. Rendered whole pages at three pixels per point. Located connected horizontal and vertical strokes and measured separators from pixels, not proposal boxes. Assigned PDFMiner glyphs spatially to the resulting bands, ordered lines and characters, then matched grids by extent. PDFMiner is shared with pdfplumber; its table extraction and the converter's cells were **not** the reference. I inspected each table with surrounding print for headers, continuation, pictures, raised marks and broken tokens. No wrong row count, column count, header selection or extent found. The largest cell-edge difference in the gains was 2.01 points.
- The positional readings agreed on non-space characters in every gained cell. The spacing estimate missed 162 spaces in 16 M02 cells; all 162 had explicit space glyphs. I checked the native ranges and the flat readings too. As in #110, layout whitespace and printed hyphens in prose are not errors; splitting a literal is. Masking glyphs inside the pixel borders left three symbol-bearing cells on 1383, despite no embedded image there. A check for image objects alone would miss them.
- One reader, many repeated layouts and no independent estimate of missed tables or raised runs. This cannot establish a general error rate. Offline, network-isolated measurement with read-only inputs. No OCR, second opinion, end-to-end export, product tests or deployment. No approval to change the converter or specification.
