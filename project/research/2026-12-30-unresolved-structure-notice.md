# Can the unresolved-structure notice identify bad reading order?

**30 December 2026 · [#118](https://github.com/legout/knowflake/issues/118) · Research only.** Stop short of removing notices. The frozen rule kept the warnings on all four wrongly ordered pages in the held-out sample, but would silence **F05 p. 1** in the existing benchmark. It mistook a form title for page furniture. The title comes after the first field in native order. This was the page's only issue.

Tell readers **what was not verified**, not that the order is probably wrong. Keep the table notice, the coverage gap and both existing codes. A table dispute explains why the check stopped; it does not establish that the text is in order. Even on the four whole documents, bypassing that stop lets just **7 of 1,633** disputed pages through the remaining check.

All counts below were measured here, including the recheck of the issue's figures. Page numbers are physical, starting at 1. The proposed messages and status changes are projections, not changes to the converter.

## What stops verification?

[Converter 0.1.0 at `00fa4bd`](../../packages/knowflake-convert/src/knowflake_convert/conversion.py), Python 3.12.8, PDFium binding 5.15.2, LiteParse 2.26.0, pdfplumber 0.11.11. Ran `convert_pdf` on each complete [catalogued original](2026-12-19-conversion-corpus-and-tools.md), including bookmarks. Disabled the visual pass (`no_visuals`), not just recognition. Thus these are **not** default export coverage rates. Local CPU, locked cache, no network during measurement, read-only inputs. Source hashes matched the catalogue.

**First failing check, mutually exclusive.** “Warn” counts `structure_unresolved`, not all `partial` pages. Pass means the layout check succeeded, not that native order was right. Three pages never entered it (two blank, one without native text).

| Document | Pages | Warn | Table | Text accounting | Between blocks | Within block | No usable block text | Hyphen | Pass | Not run |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M03 | 1,456 | 1,295 | 815 | 38 | 23 | 398 | 21 | 0 | 161 | 0 |
| M05 | 1,347 | 1,089 | 617 | 135 | 4 | 245 | 87 | 1 | 258 | 0 |
| M09 | 334 | 325 | 177 | 19 | 3 | 90 | 36 | 0 | 7 | 2 |
| B12, annual report | 72 | 53 | 24 | 2 | 21 | 6 | 0 | 0 | 18 | 1 |
| **Total** | **3,209** | **2,762** | **1,633** | **194** | **51** | **739** | **144** | **1** | **444** | **3** |

`_convert_page` skips `_structure` when [`find_tables`](../../packages/knowflake-convert/src/knowflake_convert/tables.py) reports a dispute. Traced actual returns, calling the unchanged check separately on those skipped inputs, **without removing table blocks**. After a dispute the next stop was unusable block text on 1,038 pages, disagreement within a block on 292, text accounting on 281 and between-block order on 15. The seven passes were M03 pp. 47, 49, 51, 53, 169, 589, 1351. This checks a proposed layout; it does **not** certify the fallback native sequence.

**All detectable failures, overlapping pages.** A separate scan continued past each failure. Its first result agreed with the traced return sites. It skipped incomparable blocks (no usable members/text or mixed table ownership), comparing consecutive usable tops. A failed earlier check can invalidate later evidence; these are diagnostics, not independent votes. 1,968 pages hit multiple categories.

| Document | Table dispute | Text accounting | Between | Within | No usable block text | Hyphen | Mixed table edge |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M03 | 815 | 117 | 92 | 1,015 | 813 | 0 | 0 |
| M05 | 617 | 308 | 13 | 709 | 846 | 20 | 4 |
| M09 | 177 | 48 | 18 | 323 | 215 | 0 | 0 |
| B12 | 24 | 2 | 32 | 19 | 23 | 0 | 0 |
| **Total** | **1,633** | **475** | **155** | **2,066** | **1,897** | **20** | **4** |

- Text accounting: character inventory differs (191), item text not found (269), or missing/repeated item assignment (230), overlapping. This does not prove that the reading copy omitted text. Of the 144 first stops for unusable block text, 105 were code blocks and 39 merged tables.
- Between: a following block starts more than 0.5 points higher. Within: words read down measured columns disagree with LiteParse's block text. The separate hyphen check cannot locate a possible line break. A mixed edge crosses a verified table boundary. On disputed pages alone, 1,603 also had unusable blocks, 1,082 within-block disagreement and 86 a between-block reversal.
- **OCR is unmeasured, not zero, on the four-document pass.** Matched the supplied M03 0.1.0 export with real OCR and images by source digest and physical page; mapping and report agreed. Of 20 `ocr_native_conflict` pages, nine already failed on tables, ten on accounting and **one** otherwise passed. That explains exactly the change to 1,296 structure notices. All 815 table flags matched. `partial` rose from 1,296 to 1,376 pages; do not attribute every gap to order.

## What was actually out of order?

**Earlier reference.** Checked the 145 archived one-page reports against their excerpt hashes and repeated the no-visual gate probe: 137 warned, 84 stopped first at a table, one of those 84 passed on bypass. Recovered the [corrected benchmark](2026-12-21-pdf-structure-benchmark.md) by its published digest. Fresh original-page extraction matched the 1,446 marker identities, ranges and boxes; the excerpt text and span positions also matched. Scored 1,042 directed pairs by occurrence, not string search, ignoring 14 independent pairs. M05 p. 782 has no ordered pair. Of 99 scorable pages, 97 were warned: **86 passed every mark, 11 had 18 inversions**. Both unwarned pages passed. Only 18 scorable pages belong to these four whole documents: 17 warned, one inversion page (M09 p. 101).

A pair cannot see unmarked material between its ends, a lost line, all cell or section assignments, or whether another diagram traversal is equally valid. Some pairs specify a display convention. A pair pass is **not** a page verdict. The earlier, deliberately selected pages are a separate challenge, not the held-out set.

**New visual reference.** Excluded all 145 excerpt pages. Drew 32 further warned pages per document. Within each, shuffled physical-page lists by first cause with Python `Random("118:" + document ID)` in alphabetical key order (`between`, `block`, `coverage`, `dispute`, `hyphen`, `within`), then took one from each nonempty list in turn, from the end. `Random(118)` shuffled M03, M05, M09, B12 into **M09, M03** for design and **B12, M05** for test. No document family crossed halves.

Read source renders for the intended flows, then compared numbered native run starts on those renders, checking ambiguous fragments against their occurrences. No converter layout as truth. Required headings and qualifiers with their material, continuous sentences, instructions, columns, row labels and values. Did not require an order among independent labels or a particular place for detached running matter. Marked wrong for a definite interruption or inversion, undecidable for insufficient or ambiguous flow, otherwise right for the flows inspected. One visual pass, no second adjudicator. Fixed the rule after the design reads and before opening the test renders; fixed **all 128 verdicts before scoring any signal**.

| First stop | Right | Wrong | Undecidable |
| --- | ---: | ---: | ---: |
| Table | 23 | 9 | 0 |
| Text accounting | 13 | 6 | 2 |
| Between | 24 | 3 | 0 |
| Within | 19 | 4 | 2 |
| No usable block text | 16 | 6 | 0 |
| Hyphen | 1 | 0 | 0 |
| **Total** | **96** | **28** | **4** |

Of the 28 wrong, 25 risked misattribution or changing an instruction, three were local disruptions. This is native order, not a check of encoding, OCR, image contents or table reconstruction. Five sampled pages had kept tables; native order need not match the interior of a rendered table.

- **M09:** pp. 16, 17, 26, 34, 48, 75, 78, 87, 96, 149, 165, 178, 206, 242, 261, 277, 319, 326 bring a later heading, condition or procedure before the preceding data or illustration labels. On pp. 128, 268, 285 state labels and their explanations separate. On p. 316 steps interrupt an example before its table (local). Diagram order undecidable on pp. 30, 38, 54, 171.
- **M03:** pp. 544, 552 detach states from a trace or interleave counter levels. By contrast, the five sampled back-of-book index pages finish the left column correctly before returning to the top right.
- **B12:** p. 6 puts the introductory paragraph after the continuation; p. 46 puts breakdown labels before the corresponding totals. On p. 40 a word's last letter moves to the end of the paragraph group; on p. 56 an amount placeholder interrupts a wrapped row label (both local). **M05:** no observed inversion in the 32 pages.

## Can native positions distinguish them?

Only native PDFium positions, no LiteParse agreement, words or font metadata. Let *h* be median native span height. In native sequence merge adjacent spans into a run while their centres vertically differ by at most 0.4*h* from the growing box and the next left edge lies between its left minus 0.1*h* and right plus *h*. Test run centres; for body checks omit the outer 7.5% at top and bottom **only in the diagnostic**, never from the text.

Each entry is **wrong pages missed / right pages still warned** (counts, not fractions). The last column uses only the 97 currently warned pair pages, where “right” means all marked pairs passed.

| Warn if… | Design: 24 wrong, 36 right | Held out: 4 wrong, 60 right | Pairs: 11 wrong, 86 pass |
| --- | ---: | ---: | ---: |
| Rise over *h*, including margins | 0 / 36 | 0 / 27 | 0 / 75 |
| Early footer or late header position | 0 / 36 | 0 / 26 | 0 / 50 |
| Same, position recurs on another page | 0 / 36 | 0 / 26 | 2 / 45 |
| Body rises over 0.5*h* | 0 / 18 | 0 / 27 | 1 / 62 |
| Body moves left over *h* within half a height | 18 / 0 | 4 / 0 | 10 / 6 |
| Body switches sides at least twice | 4 / 5 | 1 / 19 | 1 / 41 |
| Three rows straddle a clear gutter | 13 / 8 | 1 / 19 | 3 / 48 |
| **Frozen rule: any of the last four body tests** | **0 / 19** | **0 / 36** | **1 / 67** |

An early footer precedes body text or a late header follows it. Recurrence uses the same vertical band (round centre to 1/500 of page height) in the same document, not the words. Only benchmark pages were available to that recurrence check in the pair panel. For side switches, ignore runs crossing the midpoint and count changes among the rest. For gutters, group top-down centres within half a height of each row's first. Require text on both sides and no intrusion into the same *h*-wide strip for three consecutive rows, testing 25–75% of page width in steps of five percentage points.

**Everything the frozen rule would wrongly clear:** none on design, none held out, **F05 p. 1** on the pair panel. The top band excluded a real title, stored after the form fields it introduces. On B12 the side-switch test alone missed p. 40 and the gutter test missed p. 6. The rule retains warnings on rotation, missing/degenerate boxes or fewer than two body runs, and kept all four undecidable pages. No retuning.

The apparent success on the test half is mostly a difference between documents. The rule cleared 17 right pages in design (all M03) and 24 in test: **23 of 24** cleared pages are M05; **all four** errors are B12. Only B12 p. 4 cleared there. A raw upward jump missed no marked or newly observed error, but warned on **every** design page, including correctly read columns. Even without counting insufficient geometry as safe, 1,043 of its 1,050 whole-document negatives are M05. That is a lead for independent validation, not evidence that quiet pages are safe. Drawing by cause and document cannot estimate population error rates. Four wrong test pages are too few to establish safety.

## What should the notice and Core say?

Prefer wording such as **“Layout could not be verified. Outside verified tables, text follows the PDF's stored order, which may differ from reading order.”** When a table prevented verification, say **“The table check stopped layout verification. Outside verified tables, text follows the PDF's stored order.”** Keep the separate notice about unresolved cells. A disputed table and an unverified order can both be true. They already have separate signals: `table_unresolved` **plus** `structure_unresolved`. Renaming the latter could clarify its meaning but adds no discrimination. Making them exclusive would remove the order warning from nine newly observed wrong pages and eight failing pair pages.

Projected **pages changed** against the 3,209-page no-visual baseline, then separately against the real M03 export. Each triple counts changed issue lists / changed reading-copy notices (including rewording) / pages leaving `partial`. Other issues, headings and tables stay fixed. Baseline `partial`: 2,788 and 1,376 respectively.

| Option, not a proposal to implement | Four documents | M03 with OCR | Contract affected |
| --- | ---: | ---: | --- |
| No change | 0 / 0 / 0 | 0 / 0 / 0 | None |
| Reword only, as above | 0 / 2,762 / 0 | 0 / 1,296 / 0 | Clarify R6 notices; no R1 relaxation |
| Rename structure to `order_unverified` and reword; allow both codes | 2,762 / 2,762 / 0 | 1,296 / 1,296 / 0 | Revise R6 codes and notices |
| Keep just the table warning on disputed pages | 1,633 / 1,633 / 0 | 815 / 815 / 0 | Revise R6; reconcile R1 C4 on competing orders |
| Drop structure only where the bypass passed | 7 / 7 / 0 | 7 / 7 / 0 | Revise R6; native order still unproved |
| Suppress structure on frozen negatives | 1,299 / 1,299 / 743 | 409 / 409 / 182 | Revise R6 and R1 C4–C5; fails the safety limit |
| Keep warnings but count structure-only pages as complete | 0 / 0 / 984 | 0 / 0 / 281 | Revise R1 C5; hides known gaps |

The suppression row is deliberately mechanical: 522 of the 1,299 pages still have a table dispute. Two of the 409 real M03 pages also have an OCR conflict (pp. 41, 1189). These are not verified pages. [R6](../specs/2026-12-26-0006-r6-no-second-opinion.md) requires the visible fallback notice and keeps the codes. Any change on disputed pages must also reconcile [R5 C4e](../specs/2026-12-25-0006-r5-tables-on-their-own.md); [R4](../specs/2026-12-24-0006-r4-confirmed-headings.md) heading checks remain independent.

`partial` is poor triage but still useful for honesty about coverage. [R1 C4–C5](../specs/2026-12-21-0006-cpu-pdf-conversion.md) requires visible limitations and an intake-visible gap. Core [accepts issue strings](../../packages/knowflake/src/knowflake/write.py) but [derives coverage warnings from status](../../packages/knowflake/src/knowflake/common.py). A gap prevents automatic preference, not search ([D3–D4](../specs/2026-12-16-0001-document-ingest.md)). Keep it. No new OCR run, Core intake, product tests or deployment; no inputs, extracts, scripts or verdict files published. Planning contract v1, installed revision unknown.
