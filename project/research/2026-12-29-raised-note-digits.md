# When a raised digit changes a value

2026-12-29 · [#114](https://github.com/legout/knowflake/issues/114) · Evidence for an owner decision, not approval of a treatment or implementation.

**Show the raised run where it occurs, in both Markdown and CSV. Don't guess what the digit means.** A page notice alone leaves `4001` on M03 p1375. Print shows `400` with a raised 1. A short, delimited indication of position, for example `400[↑1]`, keeps both facts. A bare caret can read as a power; a space can read as two values.

Across 5,557 pages I found **160 note references fused to a word, code or number on 98 pages**. On M03 alone, 21 change a numeric reading and 31 change an identifier or code. Seven of the latter occur in four kept tables. The other 45 are in ordinary output, often where a table was **not** kept. Fixing CSV alone misses every changed number.

## Counts

Physical pages from 1. A candidate is a raised **run**, not one vote per digit. The first table includes separated marks, note labels, powers and false candidates. A / D / P = after a letter / digit / punctuation or other character; B = before only. Body includes unresolved tables, margins and captions. T = runs in kept tables; affected = distinct kept tables with a candidate / all kept tables. **No candidate in any of the 4,656 written headings.**

| PDF | Native pages / pages | Runs / pages with runs | A / D / P / B | Body | T | Affected | Table pages | Fused notes / pages |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M03 | 1,456 / 1,456 | 363 / 173 | 238 / 43 / 58 / 24 | 321 | 42 | 30 / 288 | 27 | 127 / 84 |
| M05 | 1,347 / 1,347 | 101 / 45 | 23 / 14 / 29 / 35 | 101 | 0 | 0 / 71 | 0 | 1 / 1 |
| M06 | 1,387 / 1,387 | 79 / 35 | 18 / 11 / 24 / 26 | 79 | 0 | 0 / 55 | 0 | 1 / 1 |
| M09 | 332 / 334 | 414 / 98 | 247 / 75 / 92 / 0 | 384 | 30 | 7 / 32 | 7 | 0 |
| M10 | 248 / 250 | 103 / 24 | 58 / 29 / 16 / 0 | 103 | 0 | 0 / 5 | 0 | 0 |
| M14 | 672 / 674 | 793 / 242 | 418 / 158 / 217 / 0 | 729 | 64 | 16 / 61 | 16 | 0 |
| B01 | 99 / 100 | 100 / 21 | 54 / 0 / 1 / 45 | 100 | 0 | 0 / 1 | 0 | 31 / 12 |
| Q05 | 8 / 9 | 0 / 0 | 0 / 0 / 0 / 0 | 0 | 0 | 0 / 0 | 0 | 0 |
| **Total** | **5,549 / 5,557** | **1,953 / 638** | **1,056 / 330 / 437 / 130** | **1,817** | **136** | **53 / 513** | **50** | **160 / 98** |

**Fusion** here means a printed reference starting with a digit with no intervening native character after a letter (133) or digit (16), or touching a following number (11 more, all after a slash). A visible star or an intervening space does not count as digit fusion. The two sides matter: a raised 1 between a slash and `80` reads as `180`. A wrapped list can contribute two runs; I did not join across lines. The count is of positions at risk, not wrong whole pages or reader mistakes.

| Print judgment | M03 | M05 | M06 | M09 | M10 | M14 | B01 | Q05 | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Note reference | 302 | 36 | 27 | 373 | 61 | 740 | 55 | 0 | 1,594 |
| Label introducing note text | 14 | 33 | 23 | 0 | 0 | 0 | 45 | 0 | 115 |
| Exponent or unit power | 33 | 18 | 18 | 39 | 42 | 50 | 0 | 0 | 200 |
| Index or name component | 0 | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 10 |
| Ordinal | 8 | 8 | 5 | 0 | 0 | 0 | 0 | 0 | 21 |
| Other | 6 | 1 | 1 | 2 | 0 | 3 | 0 | 0 | 13 |

Of the 330 after digits, **288 are references, 29 powers, 13 ordinals**. Restrict that to a digit starting the raised run with no space: **16 references and 17 powers**. A small raised digit after a digit is not enough. “Other” includes transpose notation, diagram punctuation, literal symbols and a fraction numerator. Index cases include left superscripts on matrices. Two malformed raised ranges (M05 p1066, M06 p1098) count as power contexts, not as clean numeric runs.

**Kept tables.** M03: all 42 are references. Of these, 38 touch a preceding letter, in 28 tables on 26 pages (12 header cells, 26 body cells); two are spaced and two follow punctuation. M09: 26 references with stars and four powers, including a signed exponent. M14: 63 starred references and one power. The [initial count](https://github.com/legout/knowflake/issues/114) is reproduced on the narrower, unspaced digit-after-letter slice: 38 / 3 / 1 respectively. **No unspaced note digit after a digit in a kept table.** Counting all 131 table references as corrupt values would be wrong.

## Where the reading changes

These are print-to-output comparisons, not claims about the author's intended engineering values. Multiplicity counts occurrences. All numeric and literal code cases are M03.

- **21 numbers, 13 pages.** After a slash before the second frequency: 27×2, 1233, 1246×2, 1258×2, 1270×2, 1284×2. Other integer fields: 84, 376. Ports: 581×3. Hexadecimal or decimal limits: 1327×2, 1369, 1370. Frequency: 1375. For instance, `32767` becomes `327671`.
- **31 codes or identifiers, 20 pages.** Parameters, keyword or status names: 195×2, 305, 322, 369, 370, 371, 373, 440, 446, 561×4, 562, 948×4, 988, 990, 1117, 1119. Condition codes or addresses: 394, 467×5, 468, 526. **Kept:** 305 (keyword inside prose), 371, 561×4, 562. On 561 the CSV has `CV1`, `RV1`, `PERIOD1` and a list beginning on `DIR`. These seven cases are in today's output, not the hypothetical additions in [#110](2026-12-29-drawn-tables-without-parser-agreement.md).
- **Five further ambiguous abbreviations or units**, not counted as literal code changes: M03 27, 211, 422; B01 77, 87. The remaining 103 attach to ordinary words or labels, including M05 334 and M06 342. A glued header is still searchable under a different string.

## Measurement and separation from judgment

At `5fc63faa7e210bac67b64662cdcd9ba076aab484`, I checked the M03 source SHA-256 (`8a9cfb1a8ea26da7a371006793585e67c9fb73ec5b6918f8b05d464188a440d5`) and validated its existing export, including asset hashes, mapping and block ranges. For the other seven I ran the locked [conversion first pass](../../packages/knowflake-convert/src/knowflake_convert/conversion.py) with visual recognition suppressed, not a second M03 conversion. Python 3.12.8, pypdfium2 5.15.2, LiteParse 2.26.0 (16-page batches, OCR off), pdfplumber 0.11.11. Offline CPU, read-only sources. Native means nonblank bounded text, not a guarantee of body coverage.

1. **Find, without deciding meaning.** Use PDFium's aligned bounded-text slots as in [extraction](../../packages/knowflake-convert/src/knowflake_convert/extraction.py), loose character boxes, baseline origins and reported fonts. Take consecutive positioned non-space glyphs, allowing only whitespace between.
   - Group while neighboring baselines differ by ≤0.5 pt, loose heights by ≤10% of the previous height and horizontal gap is −0.30 to +0.45 previous heights.
   - Require a font name on both sides of the comparison. Against the preceding normal glyph, or failing that the following one, require the near edge glyph of the run to be 35–85% as tall, its baseline higher by 15–70%, gap −18% to +50%, all relative to that neighbor's height. Prefer the left comparison when both pass.
   - No character whitelist. This allows comma lists, signed powers, letters and stars. B01 uses transformed text with the same nominal size at different heights. In 1,940 of 1,953 comparisons even the font names match.
2. **Locate.** Join the run's first native UTF-8 byte to the report's heading-line or table-cell ranges and check containment, not occurrence of a string elsewhere. I checked each affected cell against the CSV in row order. All 331 runs starting with a digit and touching a preceding alphanumeric or a following number were present in output: 289 in native-order Markdown blocks, 42 in both Markdown and CSV. No inference of tables from printed rules alone. A printed heading that R4 leaves plain is body here.
3. **Judge.** Before content inspection split each PDF's physical pages with Python `Random("114-" + ID).sample(range(1, n+1), n//2)` for discovery (2,777 pages); hold out the complement (2,780). The issue and #110 had already named examples. I froze the rule on discovery before opening the complement.

   One reader inspected **all** runs on enlarged PDFium page renderings (typically 2.55–2.8 pixels/point, crops around the measured position, widening for context). Compare baseline, adjacent rows, mathematical relation, repeated labels and printed notes, not parser agreement. Includes all 330 after digits, all 136 in tables and a seeded draw of 240 held-out runs (Python `Random(114).sample`, in the document order above then page and native position; 147 pages, 16 kept-table runs, all seven documents with candidates, all classes). No second grader. A label and the reference it explains count separately; classification does not establish a unique link.

## How well can a note be recognized?

The **frozen rule** predicts note marks (references **or** their labels). Ignore whitespace inside a run.

1. Accept one or more stars each optionally followed by digits, or a closing parenthesis following a star. Otherwise require one or more comma-separated groups of one or two digits, optionally ending in a comma or closing parenthesis.
2. Reject 2 or 3 after a whole, case-sensitive `s`, `sec`, `m`, `mm`, `cm`, `inch`, `A`, `I`, `IPS` or `Sin`, or before `=` or `/`.
3. After a digit, reject whole bases `2`, `10` and `1000` unless the same raised mark starts a line lower on the page. Context tests trim intervening whitespace. A lower match uses the same geometry before larger text with up to three heights of indentation, no close left neighbor and no prior non-space on that native line. Context is the preceding 24 and following 20 native code points.

| Held out | Runs | True notes found | False alarms | Missed notes | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| M03 | 177 | 150 | 1 | 0 | 99.3% | 100% |
| M05 | 51 | 35 | 0 | 0 | 100% | 100% |
| M06 | 44 | 28 | 0 | 0 | 100% | 100% |
| M09 | 188 | 174 | 0 | 0 | 100% | 100% |
| M10 | 49 | 35 | 2 | 0 | 94.6% | 100% |
| M14 | 371 | 339 | 1 | 0 | 99.7% | 100% |
| B01 | 37 | 37 | 0 | 0 | 100% | 100% |
| Q05 | 0 | 0 | 0 | 0 | — | — |
| **Total** | **917** | **798** | **4** | **0** | **99.5%** | **100%** |

- **Every held-out error was a real square**: M03 61 (parenthesized derivative), M10 193 and 202, M14 45 (sine with different case or a missing word boundary). None in a kept table. Discovery: 910/911 notes, no false positives in 1,036 runs; B01 12 missed a note label grouped with a stray sign. No tuning on the held-out pages. Removing previously named M03 333, 369, 370, 526, 561, 581 and 1375 leaves 786 true positives and the same four errors on the remaining 905 held-out runs.
- **Recall is conditional on finding a candidate.** Of the 798 held-out positives, 51 are labels and 551 begin with a star. Without stars: 247/251 precision, 247/247 recall. Among unspaced digit-first runs touching a preceding alphanumeric or a following digit, 70/73 precision (95.9%) and 70/70 recall. A matching lower label alone finds only 132/798, though all 132 are notes. Labels can be unraised, on another page or above a different table. On discovery even powers have coincidental matches (M03 241, M05 792). Of 448 held-out candidates after letters, 70 are powers. Similar templates recur on both sides.

### Work backwards from printed notes

Independently of raised-run detection, take native line starts in the left 160 pt: optional star, one or two digits, optional closing parenthesis, whitespace optional, then at least two letters starting a line remainder of ≥15 characters. First glyph height ≤7.5 pt unless starred. In physical and native order shuffle by full-length `Random("114-notes-" + ID).sample`, first 12 per document with matches. Of 84 inspected starts, 79 were note texts; five were callouts or references.

For each, inspect printed positions more than a point above it on that page for the same digit (also superscript code points) or star-number, including inside other tokens. Count each distinct printed reference position once, even if the number recurs on the page. This checks detection, not which note a reused number belongs to.

For 66 starts I saw at least one such call; 13 had none confirmed above on that page. **83 of 93 distinct calls detected, 10 missed (10.8%)**: M06 477×2 (later digits in a spaced list), M09 79, 88×2, 132×2 and M14 107×2, 503 (detached, diagram or wrapped starred marks). Found / inspected: M03 6/6, M05 9/9, M06 9/11, M09 19/24, M10 20/20, M14 7/10, B01 13/13. None of the ten was an unseparated digit on a number.

This checks a different population from the classifier table. It cannot estimate all misses: same-page, same-symbol, native and layout selection, repeated labels and small samples. It misses image-only marks, OCR-only output, absent mappings, different encodings and calls on other pages. B01 had 47 unpositioned non-space characters. Same-size glyphs drawn high inside the font and marks without a raised baseline escape the geometric test.

## Treatment choices, not implemented

Compare the same **1,712 predicted runs on 556 pages** (including false alarms and labels). Of these, 131 are in 124 cells of 52 tables on 49 pages. Count status changes relative to the measured export / first pass, assuming no other decisions change.

| Treatment | Reader and CSV | Status and provenance |
| --- | --- | --- |
| A. One notice per flagged page as in [#92](../specs/2026-12-21-0006-cpu-pdf-conversion.md) | Body, heading and CSV values unchanged. The warning can be far from the token or absent from a row citation. | 556 notices, **one** new `partial` (M03 803); 555 already partial. Add a generated block, issue and coverage gap. Following Markdown offsets move, CSV hashes don't. |
| B. Inline mark, e.g. `CV^1`, including headings and CSV | Separates the identifier, but `400^1` suggests exponentiation. Delimit a list and its end or the marker can still run into a following number. | **Zero** status changes if treated as supported formatting. Recompute final block and mapping ranges and changed assets' hashes. |
| C. Space, or omit in CSV | `400 1` can still be read as two measurements. A space on only the left fails after the slash. Dropping the digit loses the link and can delete a real exponent; the CSV row no longer says what the reading copy says. | **Zero** automatic status changes for formatting alone. CSV-only deletion changes hashes, not Markdown offsets. It is not faithful formatting. Withholding uncertain tables instead would need an explicit gap policy; of the 49 pages, one isn't partial already. |

**All three need a 0006 amendment.** A changes visible notices, issue codes and coverage. B and C change representation of literal values, editorial characters or spacing inside tokens; omission also contradicts character accounting. Relevant constraints:

- [0005 N3–N4](../specs/2026-12-20-0005-native-pdf-text-extraction.md) stays verbatim. Keep `extract`, native offsets, PDF boxes, source hash and bookmark titles untouched. Under [R4](../specs/2026-12-24-0006-r4-confirmed-headings.md), match the original lines first, including uniqueness, margin, number and order checks. A caret before matching can lose a heading; a space can change word boundaries. Format only the confirmed heading at its own position. No empirical heading example here.
- Keep [R5](../specs/2026-12-25-0006-r5-tables-on-their-own.md) on the original evidence. [Cell verification](../../packages/knowflake-convert/src/knowflake_convert/tables.py) compares proposing LiteParse and pdfplumber readings with the native run after whitespace folding. **Adding** internal whitespace isn't folding an existing gap. A caret, space or deletion before comparison can veto a good grid or change header tests; normalizing it away can hide real disagreement. Change presentation only after verification, and only at a grounded occurrence. No second opinion under [R6](../specs/2026-12-26-0006-r6-no-second-opinion.md).
- [C4–C5](../specs/2026-12-21-0006-cpu-pdf-conversion.md) and the [writer](../../packages/knowflake-convert/src/knowflake_convert/conversion.py) distinguish final UTF-8 bytes from native ranges. Escape literal versus editorial notation, preserve row order and physical page locations, rebuild changed output and re-ingest as a new capture.
- Don't patch existing [Core citations](../../packages/knowflake/src/knowflake/reader.py). They quote the old capture. New quotations, headings, row text and [search](../../packages/knowflake/src/knowflake/index.py) will reflect new strings. For example, `400` lacks a whole-token boundary in `4001`; space, caret or brackets restore one but add another searchable digit. Notices add searchable prose, not a correction. No ranking or compatibility test here.

**Smallest treatment I would put to the owner:** use a neutral, bounded raised-text convention only for digit runs (including comma lists) touching a preceding alphanumeric or a following digit in the same output field. Not a note classifier and not an inferred link. As a retrospective count on native adjacency this selects **329 runs on 173 pages: 160 notes and 169 real powers**, including 42 cells in 31 tables. The reader sees raised type without being told it is a note. No new partial pages if supported as formatting.

If instead restricted to predicted notes, 163 runs on 101 pages, including three real squares misclassified as notes, would be marked. The neutral choice changes more strings but avoids guessing their meaning. It leaves separated marks, nonnumeric signs, wider or split lists and unsupported geometry unresolved; literal collisions with the notation and uncertain output alignment need a rule before implementation.

No new OCR run, layout model, prototype writer, Core ingestion/search run, product tests or deployment. Outside M03, every candidate page with an inventoried image was already in unresolved native order without visual recognition. Measurements do not certify every cell or all possible manuals. Treatment, syntax, acceptance criteria and implementation remain with the owner.
