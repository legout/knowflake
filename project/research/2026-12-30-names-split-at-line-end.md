# Names split at a line end

Measurement for [#128](https://github.com/legout/knowflake/issues/128), not a change to the conversion contract.

## Rules frozen on M03

Development: M03 only. Test the other catalogued PDFs without adjustment. Keep M01, M02 and M04 separate as related editions. Count occurrences, not unique spellings. Only **inside a written cell**, header included:

1. Slice the native UTF-8 by cell before whitespace folding. Break on CRLF, CR, LF or PDFium's U+0002 (hyphen plus line end; don't count an immediately following newline twice). Trim whitespace at the break. Take the maximal `\w+` on each side, skipping one terminal U+2010, ASCII hyphen, U+0002 or soft hyphen if present. Require both parts.
2. Concatenate them, case intact. Require at least six ASCII characters, a letter and either `_`, `[a-z][A-Z]` or `[A-Z]{2}`. Digits alone as the distinguishing feature were unsafe in development: a raised note can look like part of the name (M03 p. 1339).
3. Require this exact token elsewhere unbroken in the same PDF's native text. Scan left to right with `\w+(?:[-‐\xAD]\w+)*` (Python Unicode; the second hyphen is U+2010). Veto if either part joined to the other with any one of these three hyphens also occurs as such a token. No OCR, dictionaries, inferred corrections or cross-document evidence.
4. **A**: at one of the four hyphens, drop it and the break. **B**: with no such hyphen, drop the break only if the result also contains `_`. Otherwise abstain. These are separate predictions, not applied back to the text. Numbers and cases without witnesses remain in the census.

Judge predictions against rendered pages, including what the fragments denote in context. Record right, wrong and undecidable separately. One wrong join eliminates that rule. Check all if feasible; if more than 100, at minimum check 100 sampled with seed 128 from predictions ordered by document, physical page, output table, row, column and break. Running text and headings are diagnostics only, not additional proposals.
