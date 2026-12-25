# 0006 · R5 — Each table counts on its own

**R5 · Owner-approved 2026-12-25.** Amends C4 of Spec 0006 R1 and the page-wide table outcome of R3 (C4–C5). R2, R4 and all other guarantees stay binding. Basis: [measurement on #88](https://github.com/legout/knowflake/issues/88#issuecomment-8062665049).

**Foreman rulings, 2026-12-25** ([#90](https://github.com/legout/knowflake/issues/90#issuecomment-8068034080)):

1. Rules 2 and 3 of C4d concern pages written in native order. Accepted pages keep their tables as today; only the header rule 4 is new there.
2. A table rejected by the header rule is an unclear table, so its page becomes a table dispute.

## Why

Today a page gives up all its tables as soon as one table, or the reading order of the page, is unclear. In the 1,456-page manual 42 tables are written, although far more pass every check. C4 already demands evidence per table ("no CSV or row claims for **that** table"); the page-wide loss comes from the implementation and R3, not from a doubt about the good table.

## C4d · Which tables are kept

A table is kept, whatever happens to the rest of its page, if **all** of these hold:

1. It passes every existing check on its own: rectangular grid, no merged or empty cell, all text inside exactly one cell, the parsers agree, proven header. No check is relaxed. *Clarified 2026-12-25:* a table is complete only if no text of its last or first row stands outside it, also where its column lines run on past its outer row lines and text stands between them.
2. It overlaps no other proposed table.
3. Its text is one unbroken stretch of the native page text. If other text of the page lies in between, it is not kept.
4. **New:** the first header cell contains a letter, and no bare number occurs twice in the header row. This stops a first data row such as "9 | 7 | 5 | 3 | 1" from becoming a header. It applies to all tables, also on accepted pages.
5. **Safety addition 2026-12-25 after a finding on M10 page 237, owner-confirmed the same day:** drawn lines do not show that the table ends between two of its rows. It ends there if a blank strip parts a line closing the upper part from a line opening the lower part, both over the whole table width and with no text between them. A blank of up to 0.8 points is one row separator, such as a thick line or the doubled borders of adjacent cells. The rule applies to every proposed table, also on accepted pages; such a table is unclear as a whole and is not split. If the lines cannot be read, it has no effect. In the finding, two tables printed 4 points apart with the same columns had been read as one, so the lower rows stood under the wrong header.

## C4e · How the page is written

- On a page in native text order a kept table replaces exactly its own stretch of text, once, as a Markdown table with its CSV and row mapping. The text before and after it stays unchanged, in the same order, with its own ranges.
- An unclear table stays ordinary text without rows. The page stays `partial`, with the same reasons and notices as today. The table notice says that **a** table on this page is unresolved, not that every table is.
- Headings follow R4 unchanged. A kept table counts as one piece in the order check, as on accepted pages today.
- Reviews: a kept table neither triggers nor avoids a Docling call. On the few pages whose text a review settles, nothing changes: no table there.
- Report and mapping stay version 1. No change to Core, the CLI, `inspect`, `analyze` or `extract`.

## Acceptance

1. **R5-A** A good and an unclear table on one page: the good one with exact cells, CSV and row locations, the other as text with a notice, page `partial`, no model access.
2. **R5-B** A good table on a page with an unclear reading order: table kept, text around it unchanged and in order, exactly one review as today.
3. **R5-C** Not kept: other text stored between its cells, overlap with a second table, a merged cell, a first row without a letter in its first cell, a repeated bare number in the header. All text stays, with a notice.
4. **R5-D** Every native character of a page appears exactly once, in a table or in text. Byte ranges resolve.
5. **R5-E** In Core a row of a kept table resolves to its page and values; the page's gap stays visible.
6. **R5-F** Public manuals: every cell of a stated sample of at least 100 newly kept tables is compared with the printed page. A wrong cell blocks the merge. M03: 150 KB under CPU 1214C and 200 kB under CPU 1215C.

## Measured basis, read-only prototype, not a promise

First pass without Docling and OCR on main `217fe5b`, rules 1 to 4:

| Document | Tables today | With R5 |
| --- | ---: | ---: |
| M03, German, 1,456 pages | 42 | 289 |
| M05, English, 1,347 pages | 9 | 73 |
| M06, German, 1,387 pages | 7 | 58 |
| M14, English, 674 pages | 1 | 75 |
| M09, English, 334 pages | 0 | 38 |
| M10, English, 250 pages | 0 | 6 |
| B01, German, 100 pages | 1 | 2 |
| M07, B04, Q01, Q05, Q08 | 0 | 0 |

**Measured on 2026-12-25 with the implementation**, rules 1 to 5 and the clarification of rule 1: M03 288, M05 71, M06 55, M14 61, M09 32, M10 5, B01 1, the others 0; 513 tables together. Nineteen tables counted in the prototype ended inside their last printed cell (M09 6, M14 13), and five drawn tables at a page break lacked their last printed row (M05 2, M06 3); all are text now. One overlap each in M03, M14 and B01 (rule 2) and M10 page 237 (rule 5) make up the rest of the difference.

Rule 4 rejects four tables here, one of them written today (M05 page 148, first row "Speed 1: | 0 | PWM 1: | 0"). The headers and first rows were read for plausibility; the cells were **not** yet compared with the printed pages. Most remaining drawn tables have merged or empty cells and stay text.

**Not improved by this:** pages stay `partial`, so the share of complete pages hardly changes. Tables with merged or empty cells need a separate decision about how to show them without guessing.

## Alternatives

- **Keep the page-wide rule.** No work, but most good tables stay text.
- **Also accept empty or merged cells.** More tables, but it needs rules for missing keys and spans, where a wrong assignment is easy. Not in this revision.
- **Take tables from Docling.** Rejected in #58 so far: the model split rows on checked pages, and its values are not evidence.

Planning contract v1, installed revision unknown. No new term, dependency or ADR.
