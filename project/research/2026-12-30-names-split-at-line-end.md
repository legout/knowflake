# Names split at a line end

Measurement for [#128](https://github.com/legout/knowflake/issues/128), not a change to the conversion contract.

**Stop. Keep the current spelling.** I found 73 breaks inside literals in 64 cells, all in M03 and M02. The two rules found 45 of those breaks in 36 cells: **45 right, 0 wrong, 0 undecidable**. But every prediction outside M03 was in M02, a related edition. In 265 tables outside the development and edition sets, neither rule proposed a single join. That is not enough to recommend changing a quoted value. A generic notice or marker does not fix search.

## Breaks inside written cells

All 4,893 internal breaks were CRLF. None followed a soft hyphen; none was PDFium’s U+0002. The last five columns count **cells**, once per class; they can overlap. Name/code includes date-time literals and named states. Word = ordinary hyphenation, Real = a hyphen or separator to keep, ? = unresolved literal. Most breaks are between tokens.

| PDF | Tables | Cells | Multiline | Breaks | U+2010 / ASCII / none | Name/code | Number | Word | Real | ? |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M03 (development) | 288 | 5,008 | 699 | 1,556 | 451 / 0 / 1,105 | 31 | 1 | 300 | 0 | 1 |
| M01 (edition) | 3 | 42 | 0 | 0 | 0 / 0 / 0 | 0 | 0 | 0 | 0 | 0 |
| M02 (edition) | 296 | 5,042 | 658 | 1,519 | 422 / 1 / 1,096 | 31 | 1 | 286 | 1 | 1 |
| M04 (edition) | 16 | 435 | 7 | 7 | 0 / 0 / 7 | 0 | 0 | 0 | 0 | 0 |
| M05 | 71 | 1,179 | 128 | 337 | 0 / 0 / 337 | 0 | 0 | 0 | 0 | 0 |
| M06 | 55 | 771 | 136 | 336 | 0 / 0 / 336 | 0 | 0 | 0 | 0 | 0 |
| M09 | 32 | 779 | 170 | 305 | 0 / 1 / 304 | 0 | 0 | 0 | 1 | 0 |
| M10 | 5 | 116 | 15 | 22 | 0 / 0 / 22 | 0 | 0 | 0 | 0 | 0 |
| M13 | 32 | 256 | 19 | 42 | 0 / 0 / 42 | 0 | 0 | 0 | 0 | 0 |
| M14 | 61 | 1,171 | 299 | 723 | 0 / 1 / 722 | 0 | 0 | 0 | 1 | 0 |
| B01 | 1 | 12 | 0 | 0 | 0 / 0 / 0 | 0 | 0 | 0 | 0 | 0 |
| B02 | 3 | 96 | 0 | 0 | 0 / 0 / 0 | 0 | 0 | 0 | 0 | 0 |
| F06 | 1 | 4 | 0 | 0 | 0 / 0 / 0 | 0 | 0 | 0 | 0 | 0 |
| L11 | 1 | 30 | 23 | 46 | 0 / 0 / 46 | 0 | 0 | 0 | 0 | 0 |
| P02 | 3 | 18 | 0 | 0 | 0 / 0 / 0 | 0 | 0 | 0 | 0 | 0 |
| **Total** | **868** | **14,959** | **2,154** | **4,893** | **873 / 3 / 4,017** | **62** | **2** | **586** | **3** | **2** |

The other 39 readable PDFs each had **zero** written tables: B03–06, B12, F01–02, F04–05, F07, L06, L08, M07–08, M11–12, M15–16, P01, P03–06, Q01–10, T05–09 and T16.

## What counted

Physical pages from 1. I checked size and SHA-256 against the [catalogue](2026-12-19-conversion-corpus-and-tools.md). Of 55 PDFs, F03 required a password and is **not** a zero. The other 54 (11,584 pages, 77 without nonblank native text) include the five with [attachments](../specs/2026-12-30-0006-r8-attachments.md); page content only. On base `7be2422`, Python 3.12.8 with locked CPU packages (LiteParse 2.26.0, pdfplumber 0.11.11, pypdfium2 5.15.2), I ran inventory and the native first pass in 16-page batches, with the visual pass off. I reused the heading pass’s native extraction, kept the writer’s native block text and ranges, and discarded the asset payloads. This is the table population at that pass, not an export or a census of all printed grids. No [#119](2026-12-30-drawn-tables-without-raised-characters.md) extra tables.

[Verification](../../packages/knowflake-convert/src/knowflake_convert/tables.py) folds whitespace in each contiguous native cell. [Conversion](../../packages/knowflake-convert/src/knowflake_convert/conversion.py) first substitutes ASCII hyphen for [PDFium’s line-end character](../../packages/knowflake-convert/src/knowflake_convert/extraction.py), **not** a hyphen plus a space. The writer marks raised digits last and uses the same values for escaped Markdown and plain CSV. In native text blocks the special character becomes hyphen plus newline; a confirmed heading folds its lines onto one line.

The existing M03 export with OCR agreed on every native table and heading block and its ranges; native text blocks differed on p. 131 only. In its CSV files, `(?<=\S)[‐-] (?=\S)` found 490 occurrences in 132 tables. Only 451 were internal breaks (all U+2010, 122 tables). The other 39 were inline ASCII, including a suspended compound on p. 223. A flattened CSV search both overcounts and misses breaks without hyphens.

I read the adjacent tokens at every native break, grouping repeats. I used the printed role (e.g. operand, parameter, status label or syntactically continuous number), parallel fields and complete instances, not capitalization alone. I checked rendered pages for every prediction and its first unbroken witness, suspected split values, ambiguous punctuation and a sample of ordinary wraps. The rest were classified from native context, not independently transcribed. “Split” means that folding leaves a space or hyphen **inside** a literal. It doesn't mean I can reconstruct every spelling. I counted technical state labels but not descriptive prose or generic placeholders as names. A multiword caption, a list separated by slashes or two successive program commands are not one identifier. This doesn't test whether code line structure survives.

- **M03 p. 365:** the header splits `GetBlockName`. It is intact in prose on that very page. A document hit can hide the missing table hit.
- **No hyphen:** M03 pp. 104, 106, 363, 677 and M02 pp. 108, 110, 368, 692, 1055 show, in order, a split exponent before its sign, a date-time literal before a colon, a path component, a parameter and (M02 only) one final letter. M02 pp. 1054–55 also split an ordinary header word across three lines without hyphens.
- **Spaces to keep:** in each edition three other breaks inside values fall at an apparent space: grouped mantissa digits, grouped fractional seconds and a quoted name (M03 pp. 104, 106, 891; M02 pp. 108, 110, 910). Grouping or a parallel field supports the space. On the last page of each list a different escaped example disagrees with its row label; the space is undecidable. Both rules abstained.
- **Do not remove:** M02 p. 1192 has a compound with a length and unit; M09 p. 174 and M14 p. 274 have spaced separators. None is discretionary. Four PDFium hyphens in M05 p. 879 and M06 p. 904 (two each) are polarity signs paired with plus signs. They **end their cells**; the next digit starts another row. They are not internal breaks.

## Rules frozen on M03

Development: M03 only. Test the other catalogued PDFs without adjustment. Keep M01, M02 and M04 separate as related editions. Count occurrences, not unique spellings. Only **inside a written cell**, header included:

1. Slice the native UTF-8 by cell before whitespace folding. Break on CRLF, CR, LF or PDFium's U+0002 (hyphen plus line end; don't count an immediately following newline twice). Trim whitespace at the break. Take the maximal `\w+` on each side, skipping one terminal U+2010, ASCII hyphen, U+0002 or soft hyphen if present. Require both parts.
2. Concatenate them, case intact. Require at least six ASCII characters, a letter and either `_`, `[a-z][A-Z]` or `[A-Z]{2}`. Digits alone as the distinguishing feature were unsafe in development: a raised note can look like part of the name (M03 p. 1339).
3. Require this exact token elsewhere unbroken in the same PDF's native text. Scan left to right with `\w+(?:[-‐\xAD]\w+)*` (Python Unicode; the second hyphen is U+2010). Veto if either part joined to the other with any one of these three hyphens also occurs as such a token. No OCR, dictionaries, inferred corrections or cross-document evidence.
4. **A**: at one of the four hyphens, drop it and the break. **B**: with no such hyphen, drop the break only if the result also contains `_`. Otherwise abstain. These are separate predictions, not applied back to the text. Numbers and cases without witnesses remain in the census.

Judge predictions against rendered pages, including what the fragments denote in context. Record right, wrong and undecidable separately. One wrong join eliminates that rule. Check all if feasible; if more than 100, at minimum check 100 sampled with seed 128 from predictions ordered by document, physical page, output table, row, column and break. Running text and headings are diagnostics only, not additional proposals.

## Verdicts against print

[Freeze commit 06f729f](https://github.com/legout/knowflake/commit/06f729fe662bc0dcf76afa7b00913cebe8578a4c) preceded opening the test PDFs. No retuning. Checked **all** predictions; no sampling of joins. Numbers below count break locations; × means more than one on a page.

| Set | Rule | Right / wrong / undecidable | All right joins by physical page |
| --- | --- | ---: | --- |
| M03 | A | 21 / 0 / 0 | 355, 358, 360, 361, 363, 365, 371, 390, 540, 623, 677×7, 816, 1044×2, 1133 |
| M03 | B | 1 / 0 / 0 | 677 |
| M02 | A | 21 / 0 / 0 | 360, 363, 365, 366, 368, 370, 378, 380, 483×2, 665, 692×7, 832, 1102, 1174 |
| M02 | B | 2 / 0 / 0 | 692, 1055 |
| M01, M04 and each remaining readable PDF | A and B | 0 / 0 / 0 | None |

Of 873 U+2010 breaks, 809 were ordinary hyphenation. A found **42/64** literal splits at that hyphen. B found **3/9** literal splits without a hyphen. Together: M03 **22/37** breaks (17/32 cells), M02 **23/36** (19/32 cells). Fifteen joins were in headers. Twelve of M02’s 17 distinct predicted spellings also appeared among M03’s 18. No real code hyphen appeared at an internal break to challenge the rules.

**Missed, not wrong joins:** M03 pp. 104, 106, 363×2, 631, 659, 816, 817×5, 821×3; M02 pp. 108, 110, 368×2, 483, 673, 832, 834×4, 837×2. The screen misses short or plain-looking names and tokens never seen whole. A diagnostic code beside a split symbolic name shows the role of the text, not its exact spelling. Do not repair a possible source typo while joining.

## What the reader can find and cite

I used [Core](../../packages/knowflake/src/knowflake/reader.py) at the same revision, not a string search. In a small local bundle I ingested one synthetic page as separate captures with manually varied Markdown, byte mappings and a matching CSV. A header held the name, a data row the code. I used `Bundle.search(passages=True, capture_id=…)` with default settings, then `resolve(verify=True)`. The unchanged M03 p. 365 Markdown table alone also missed `GetBlockName` and matched both split queries.

| Presentation | Full name → target | Split query → target | What the citation says |
| --- | --- | --- | --- |
| Leave alone | No | Both tables | Printed hyphen plus folded space in both; no change. |
| Separate visible notice | No | Both tables | CSV and table unchanged. A generic warning adds no spelling. Naming the proposed spelling finds **only the notice**, not the table. |
| Visible break mark | No | Both tables | Tried `[↵]` instead of the space, retaining the hyphen. The mark becomes part of the CSV value and quotation. It shows the break, not whether the hyphen belongs. |
| Join in both | Both tables | Neither table | A different string in both quotations. The literal is easy to copy if right; the printed split is gone. |

“Both” means the Markdown and CSV **table** targets, not a data row. The [index](../../packages/knowflake/src/knowflake/index.py) searches plain terms with OR. Queries using either U+2010 or ASCII hyphen, then space, found both tables and also an unrelated paragraph containing just the second fragment. After joining, the split query still hit that control. A lone long first fragment got a partial hit after joining; that fallback is not a full-name match.

For the underscore code `MAIL_ADDR_PARAM`, the full query went from neither row to **CSV row only** after joining. Markdown escapes underscores; Core also requires literal code matches. The split query hit both rows before and after (afterwards by partial word). [Tables and rows are indexed separately](../../packages/knowflake/src/knowflake/common.py). A Markdown row resolved to its byte slice, a CSV row to its record and page, not a Markdown offset. All five saved baseline citations still resolved to their original quotes after the later intakes.

[Spec 0006 C4–C5](../specs/2026-12-21-0006-cpu-pdf-conversion.md) forbids silent dehyphenation. Do not change the native ranges or the [R5](../specs/2026-12-25-0006-r5-tables-on-their-own.md) evidence to make a revised reading appear native. A change would need an owner decision, explicit editorial provenance, new final Markdown offsets and any changed CSV hashes, then new intake. A notice needs its own generated block. Core can still quote that notice as reading-copy text, so it must say it is editorial. A marker could be additive like [R7](../specs/2026-12-30-0006-r7-raised-digits.md), but R7 does not authorize this one. None of the four gives both spellings as reliable search keys for unchanged evidence.

## Running text and headings

Yes in running text, but **a text block need not be prose**. Across 31,011 native text blocks, I counted 415,471 within-block line boundaries in the written Markdown. After undoing escapes, 9,756 followed U+2010 and 17,057 followed ASCII hyphen (including converted U+0002). Using the same shape and witness checks as a diagnostic gave 500 signals at hyphens and 31 without. By PDF: M01 182, M02 105, M03 96, M04 18, M05 46, M06 69, M08 5, B01 1, L08 5, L11 4. These are **not** 531 verified names. They exclude breaks between blocks and can include item boundaries.

I checked all signals in M03 and M05 against print. For search I ingested the affected instructions in M03 and the affected blocks in M05 as local Core excerpts:

- **M03:** 86/96 inside printed grids written as text, ten in instructions beside illustrations (992×3, 1087×2, 1121×2, 1153×2, 1177). Full queries returned the target block for **2/10**, both with an intact occurrence too. Split queries returned it for three; the seven misses all involved underscores. On p. 1177 the split network name was found only in parts.
- **M05:** 46/46 at native U+0002 in prose, instructions or lists. I counted 36 technical names or code tokens, eight interface labels and two ordinary capitalized words. In a capture of the 43 affected blocks separated by neutral headings, the full query returned the passage covering **21/36** technical splits; all 21 quotations contained the intact spelling too, ignoring case. The split query returned **36/36**; an OR match need not locate the name.
- **Headings:** 88 breaks in 8,091 confirmed headings. I found no split single identifier. Of these, 81 breaks lacked a hyphen; the seven with U+0002 were compounds (M01 1542; M02 593, 785, 1393; M03 770, 1362; M06 1302). In both M03 probes (each heading followed by a neutral paragraph), the full hyphenated query missed and the split query found section content. The heading was context, not the quotation.

One reader, repeated layouts, no estimate of undetected values. These are local default passage searches, not tests of ranking on a whole manual, other backends or OCR. No new OCR run, full conversion export, product suite or deployment. Offline measurement with read-only inputs. Planning contract v1, installed revision unknown.
