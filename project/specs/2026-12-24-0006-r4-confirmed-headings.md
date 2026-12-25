# 0006 · R4 — Keep confirmed headings when the page layout is unresolved

**R4 · Owner-approved 2026-12-24.** Amends C4 of Spec 0006 R1. R2, R3 and all other guarantees stay binding. Reason: [#51 rejected](https://github.com/legout/knowflake/issues/51#issuecomment-8017435145), [diagnosis](https://github.com/legout/knowflake/issues/51#issuecomment-8017890299).

## Why

Today a heading is written only if the layout of its whole page is accepted. In the 1,456-page manual that left zero headings and therefore no sections in Core, although PDF bookmarks and page text agree on nearly all of them. A disputed table lower on a page says nothing about whether the title above it is a heading.

## C4a · What counts as a confirmed heading

A bookmark confirms a heading only if **all** of these hold. Otherwise the text stays ordinary text.

1. The bookmark names a page and a vertical position, and its page has native text.
2. Exactly one place near that position (the existing band, 33 points below to 8 points above it) consists of one or two complete consecutive native lines equal to the bookmark title, ignoring whitespace. Not part of a line, not similar text, not OCR.
3. **New:** the printed line may carry a decimal section number that the bookmark lacks, as in the bookmark "Die Software" and the line "1.1 Die Software". The heading keeps the printed line. A number that contradicts the parent's known number, or the bookmark's own number, does not confirm.
4. The line is not a running header or footer: it does not repeat in the page margin on other pages.
5. Only one bookmark claims the line.

Font size, a parser's opinion or a bookmark's target page alone never make a heading. No heading is invented for a document without bookmarks.

## C4b · Where it may be written

- **Independently of the page outcome:** accepted, resolved by a review, unresolved, or excluded under R3. The page's status, reasons, notices and table results do not change; confirming a heading neither triggers nor avoids a review.
- **Only at a safe boundary, by one rule for every page outcome** (tightened, owner-approved 2026-12-24). A heading is written only if everything printed above it comes before it, everything printed below it comes after it, and nothing stands beside it at its own height. No text below it may stand wholly left of it, and no text may stand wholly right of it both above and below, which would be a neighboring column. There is no such column if all text wholly right of the heading, above and below, has its centre in cells of drawn tables of at least two rows and two columns: above it in tables that lie wholly above the heading and reach over it, below it in tables that lie wholly below and reach under it (addition owner-approved 2026-12-24, narrowed the same day). Known limit: a title over one shared grid with a column per model, or beside unusual constructed layouts, can still be judged wrongly. Text with an unknown position makes the heading unsafe; an unsafe heading stays text at its place, because text of another section could otherwise end up under it, which C4 forbids. Repeated margin lines and bare page numbers are ignored for this comparison if the whole line stands in the margin. In this comparison only, such a line is also ignored if the same text, apart from one number at the same end of the line, stands in the same margin on another page and that number advances exactly with the page, as in "20 1 SUMMARY" and "22 1 SUMMARY"; not if a page could not be read (addition owner-approved 2026-12-24).
- The heading replaces its line at the same place, once, with the bookmark's depth (at most six). Words, order and native byte ranges of the page stay the same; the text around it becomes separate blocks with their own ranges.
- A heading does not claim that a disputed table below it is a table.

## C4c · What the reader learns

If the title of a bookmark appears on its page but was not written as a heading, the page lists `heading_unresolved` and shows the existing notice. The report stays version 1 with the existing `heading` block and codes. No change to Core, its schemas, the CLI or `inspect`, `analyze` and `extract`.

## Acceptance

1. **R4-A · Excluded page.** A confirmed heading above a table with a missing parent label: the heading is a Markdown heading, the table gap and `not_needed` with reasons stay, no row is claimed, no model is accessed.
2. **R4-B · Every outcome.** The same authored heading on an accepted, a resolved and an unresolved page gives the same heading text and depth.
3. **R4-C · Printed number.** Bookmark "Interface", line "9.10.1 Interface": heading "9.10.1 Interface". Wrong parent number, a contradicting number in the bookmark, or the title inside a sentence: no heading, `heading_unresolved`.
4. **R4-D · No wrong section.** A page whose native order puts text from above the title after it, and a repeated running header equal to a bookmark title: no heading there, visible notice, all text retained.
5. **R4-E · Core.** After intake a passage below the heading reports that heading and section; a passage before it on the same page reports the previous one.
6. **R4-F · Manual.** In the repeated #51, the 150 KB passage lies under the section of CPU 1214C and the 200 kB passage under CPU 1215C. Every written heading equals a native line on its bookmark's page. Report how many bookmarks became headings per document; no percentage is promised.

## Measured basis, read-only, not a promise

A prototype of these rules on public manuals (without the parent-number and shared-line checks, and without ignoring bare page numbers):

| Document | Bookmarks | Safe headings |
| --- | ---: | ---: |
| M03, German, 1,456 pages | 836 | 786 |
| M05, English, 1,347 pages | 2,060 | 2,039 |
| M06, German, 1,387 pages | 2,049 | 2,010 |
| M07, German, 39 pages | 63 | 56 |
| M14, English, 674 pages | 353 | 108 |
| M09, English, 334 pages | 204 | 48 |
| M10, English, 250 pages | 682 | 21 |
| B04, German record, 82 pages | 216 | 4 |

**Correction, 2026-12-24.** The prototype ignored every digit in repeated margin lines, which these rules never allowed. Headings actually written with these rules, including the tightened C4b and its additions, without Docling and OCR: M03 780, M05 1,851, M06 1,835, M07 56, M14 98, M09 48, M10 20, B04 1. In M03 the 150 KB passage lies under "A.6 CPU 1214C" and the 200 kB passage under "A.7 CPU 1215C", as R4-F requires; the repeated #51 has still to confirm it. In M09, M10 and M14 the drawn tables are not used for this, because PDFium and pdfplumber report page widths that differ by 0.22 points.

The low results come mainly from the safe-boundary rule: some manuals store page numbers, tables or columns in another order than printed. They stay text with a notice.

## Alternatives

- **Write every confirmed heading regardless of order.** More headings in M09, M10 and M14, but text could land under the wrong chapter. Rejected: a wrong section is worse than a missing one.
- **Accept C4 without headings on unresolved pages.** No work, but long manuals stay without chapters.
- **Take headings from the parser or Docling.** Covers documents without bookmarks, but is a guess about meaning and depends on the models. Not in this revision.

Planning contract v1, installed revision unknown. No new term, dependency or ADR.
