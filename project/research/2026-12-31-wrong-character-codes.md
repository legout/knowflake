# Wrong character codes in PDF diagrams

Measurement for [#104](https://github.com/legout/knowflake/issues/104),
not a decision or authorization to implement.

**Recommend a notice, not substitution.** On 11,584 readable pages PDFium
reported a Unicode mapping error on 606. Every one showed a discrepancy
in print, but not always a lost word: 215 have only the hook of a
continuation arrow at issue. The M-series manuals account for **604 of
606** flagged pages (9,996 pages examined). In the three controller editions, 385
pages have damaged labels or callouts, **110 in M03**, not just two.
A control-character test misses 39 of those 385. The fonts in the two
reported diagrams do not say what Unicode text to substitute.

Use **E** below for a factual warning, not a declaration that all the
page's text is wrong. It also finds note marks and a lost ligature that
the narrower font test misses. It won't catch a symbol font that gives a
plausible letter instead of an arrow: L11 p124 is a counterexample.

## What happened on M03 pp1297–1298

I compared the PDF streams and embedded fonts to the rendered page, then
to PDFium, `extract_pdf`, the reading copy and Core. This reproduces the
[#92 observation](https://github.com/legout/knowflake/pull/103#issuecomment-8166531265)
but changes the explanation:

| Physical page | Type 0 object → descendant → embedded stream | Arial subset | Text codes = PDFium errors | In non-whitespace spans | C0 excluding CR/LF | Still C0 in body Markdown, excluding LF |
|---|---|---|---:|---:|---:|---:|
| 1297 | 15281 → 15282 → 15285 | KHAAQA | 535 | 520 | 128 | 118 |
| 1298 | 15299 → 15300 → 15303 | IUBLDU | 563 | 550 | 116 | 104 |

- Each form's R11 is a subset of `ArialUnicodeMS-KSCms-UHC-H`. Despite
  that suffix the actual Encoding is **Identity-H**, not a Korean text
  mapping. **ToUnicode is absent** in both: zero entries, not a map with
  the wrong offset. Each CIDFontType0 and its embedded CIDFontType0C
  (FontFile3) use Adobe–Identity, supplement 0.
- The two-byte codes select CIDs. Each CFF charset contains 61 used
  CIDs plus .notdef; it relates local glyph indices to CIDs, not to
  Unicode. For example, 0x0026 prints `C` but PDFium returns U+0026
  (`&`) with a map error. Its local glyph index is **20** on one page
  and **18** on the other, not 38. The complete CID frequency tables
  match the respective PDFium error values. For ordinary ASCII the
  observed difference is 29, but 0x00A6 prints `ä`; adding 29 doesn't
  recover it. The numbers are fallback CIDs, not a reversible text encoding.
- Generated breaks and spaces don't count. Some actual codes look like
  whitespace to Python: 15 and 13 are absent from spans. Line trimming
  removes some again. A glyph need not even have a text code: at the
  resistor values checked on each page, Ω is a drawn path. It remained
  when I disabled text objects in memory and rendered again.
- Both pages are `partial`: `structure_unresolved` on both and
  `table_unresolved` on 1297, nothing about the encoding. On each, the
  heading is separate and the wrong labels are in native body text. The
  other fonts on these pages raised no map error. No private-use notice,
  no table or CSV, no image object and no OCR pass here.
- I also used the existing whole M03 export with real OCR enabled
  (R7, mapping tool version 0.1.0, matching source digest). I ingested
  the original, reading copy, mapping and all CSVs in a fresh Core bundle
  without archiving the original or retaining images. Core
  [passage search](../../packages/knowflake/src/knowflake/reader.py)
  for `Feldkabel` returned **0** hits; `)HOGNDEHO` returned **2**,
  resolving to 1297 and 1298. The text is searchable, but under the
  wrong spelling. This was a fresh intake of an existing export.

## Counts

[Corpus catalogue](2026-12-19-conversion-corpus-and-tools.md), 2026-12-19:
all 55 PDF hashes checked, 54 opened, **F03 password required**, excluded
rather than treated as zero. Included 77 pages with empty bounded text;
23,465,684 bounded code points in total, before exclusions. Physical pages
are counted per file, not deduplicated across editions. M01 and M02 are
related to M03. M04 is shown separately as requested; it is LinuxCNC,
**not** another edition of M03.

Triples are **pages / native occurrences / distinct font names**.
E = PDFium map error; F = Identity CID font without ToUnicode;
C = unexpected C0; X = C and E at that position. C and X coincided
exactly. Totals sum document-local font counts. Signals overlap; the
union here is E.

| PDF | Pages | E | F | C = X |
|---|---:|---:|---:|---:|
| M01 | 1,644 | 153 / 17,503 / 4 | 153 / 17,503 / 4 | 138 / 4,194 / 2 |
| M02 | 1,498 | 122 / 13,239 / 106 | 122 / 13,239 / 106 | 109 / 3,159 / 93 |
| M03 (development) | 1,456 | 110 / 11,171 / 91 | 110 / 11,171 / 91 | 99 / 2,722 / 80 |
| M04 | 958 | 53 / 137 / 1 | 0 / 0 / 0 | 0 / 0 / 0 |
| M05 | 1,347 | 64 / 124 / 1 | 0 / 0 / 0 | 0 / 0 / 0 |
| M06 | 1,387 | 96 / 290 / 2 | 0 / 0 / 0 | 0 / 0 / 0 |
| M08 | 83 | 2 / 3 / 2 | 0 / 0 / 0 | 0 / 0 / 0 |
| M11 | 2 | 2 / 133 / 3 | 1 / 79 / 1 | 2 / 41 / 2 |
| M12 | 2 | 2 / 128 / 3 | 1 / 76 / 1 | 2 / 60 / 2 |
| B01 | 100 | 1 / 2 / 1 | 0 / 0 / 0 | 0 / 0 / 0 |
| B02 | 100 | 1 / 2 / 1 | 0 / 0 / 0 | 0 / 0 / 0 |
| **All 54** | **11,584** | **606 / 42,732 / 215** | **387 / 42,068 / 203** | **350 / 10,176 / 179** |

Each PDF below had **0 / 0 / 0 on each signal**. Parentheses give page counts.

- M07 (39), M09 (334), M10 (250), M13 (244), M14 (674), M15 (44), M16 (34).
- B03 (111), B04 (82), B05 (88), B06 (29), B12 (72).
- F01 (1), F02 (1), F04 (6), F05 (1), F06 (1), F07 (1).
- L06 (172), L08 (306), L11 (356).
- P01 (5), P02 (9), P03 (2), P04 (1), P05 (1), P06 (1).
- Q01 (7), Q02 (1), Q03 (20), Q04 (2), Q05 (9), Q06 (1), Q07 (1), Q08 (55), Q09 (29), Q10 (7).
- T05 (2), T06 (3), T07 (1), T08 (1), T09 (1), T16 (2).

## What the pages actually show

The [frozen protocol](https://github.com/legout/knowflake/commit/2aabec7c418d9e30e5ca2a3c10f335d5a2c84e55)
predates opening the other PDFs. No signal was adjusted. I used rendered
PDFium pixels at character positions, not another extractor's opinion.
For the 64 seeded pages I compared examples of distinct codes in each
implicated font to print, with wider crops for composed signs. **64/64**
had a mismatch: 43 controller pages, two M12 pages, one ligature page,
18 hook pages. I also checked a printed example on **every remaining
positive page** (generally a large glyph or the complete arrow). That
second check establishes the presence of a mismatch, not the accuracy
of every occurrence.

| Print verdict on E pages | Pages | Evidence |
|---|---:|---|
| Wrong label or callout codes | 385 | M01–03: digits, letters, punctuation or circled numbers; not confined to wiring diagrams. |
| Wrong note marks, also a wrong label on p2 | 4 | M11 and M12: controls in place of stars, note digits or diamonds; MS Gothic labels on p2. Even U+0002 occurs as a bad code here. |
| Part of a word lost | 2 | B01 p29 and B02 p31: U+0089 for the double-f ligature, twice each. |
| Part of a composite sign wrong | 215 | M04–06 and M08: the return arrow's left part survives; its hook is a hyphen in text. All 554 occurrences read `←-` in native text and Markdown. |
| Entirely correct / no way to tell | 0 / 0 | No page-level false alarms for a **mapping** warning. “Unreadable labels” would be false on the hook-only cases. |

**Misses.** Against those 606 pages, C and X miss 256 (39 EF pages,
215 hook pages and both ligature pages); F misses 219 (all E-only pages
plus M11 and M12 p1). E covers them all by construction. The appendix
identifies each of these pages. Outside the union:

- **L11 p124** is a genuine miss for all four signals. Left and right
  arrows give `J` and `D` in a dingbat font with WinAnsiEncoding and no
  ToUnicode. PDFium reports no error. Absence of an error is not proof.
- **L08 pp24, 207** also have partly wrong text (long s and other
  misreadings, currency signs over colored shapes). All checked native
  objects are invisible text over a scan, not a visible glyph whose CID
  leaked through. Count these as two more missed pages for *any*
  wrong text, not as confirmed font-map defects.
- **B12 p2** renders blank despite native text: unjudgeable. **M13 p122**
  and **M14 p149** showed the private-use dash of #92, not this failure.
  No mismatch seen on the other 42 sampled negatives. Thus 1 confirmed
  font miss, or 3 broader discrepancies, out of 47 judgeable negatives.

This is not a recall estimate. There were 10,901 text-bearing negatives;
I inspected the rarest font and a common one where available, not every
letter. The examples repeat across editions. There are too few unrelated
font families to infer reliability on new PDFs, especially when an
encoding maps to plausible but incorrect Unicode.

## What would change in the reading copy

**One notice on E, where the count is known:** “The PDF reader could
not map 535 native characters to Unicode reliably. Check the original
before using this text.” Count non-generated, bounded code points with
a positive map-error result, not characters judged wrong, characters
left in Markdown, missing drawings or OCR text. On these pages the slot
replay was exact and every non-generated error was in bounds. Where a
future replay fails, this method cannot supply an exact N. Don't guess
one or silently count all characters in the font.

| Signal | Flagged | Already partial | Newly partial |
|---|---:|---:|---:|
| E | 606 | 600 | 6 |
| F | 387 | 387 | 0 |
| C or X | 350 | 350 | 0 |

Only **M04 pp166, 507, 576, 586, 590, 598** move from `text`, all
for hooks. M04 already contains partial pages. On the other 600 pages
`structure_unresolved` is universal. Overlapping reasons:
`table_unresolved` 448, `ocr_layout_unresolved` 95,
`heading_unresolved` 86, `ocr_uncertain` 59, `ocr_native_conflict` 53,
`private_use_characters` 4. None of those identifies the failed mapping.
If the owner wants to avoid 215 low-impact warnings, F is narrower but
requires font inspection and misses real text. Stopping leaves the
diagram search failure unexplained even on already partial pages.

I ran the current [conversion page path](../../packages/knowflake-convert/src/knowflake_convert/conversion.py)
on all 606 pages, with whole-file inventory, heading confirmation and
normal LiteParse batches, images enabled and real OCR where selected.
Only flagged pages went through `_convert_page`; image bytes were hashed
but not saved, and export ordinals/offsets are local to the probe.
On M03 the 110 statuses and issue sets agreed with the existing export;
the two reported pages' native output blocks and native ranges matched
it exactly. The affected bytes on 1297 and 1298 are inside native body
ranges `[72,1200)` and `[72,1004)`; both headings are `[0,70)`.

**No flagged position in headings, verified tables or CSVs.** I intersected
the E positions' native UTF-8 ranges with all **383** heading blocks and
the cell ranges of **22** kept tables on those pages. All those ranges
were present, none overlapped; the table writer uses the same cells for
CSV, and the 22 CSV hashes checked out. Unresolved grids kept as body
text are not verified tables. This is not a guarantee about unflagged
material.

## What a repair could and could not do

| Evidence in the suspect fonts | E positions | Font-only action |
|---|---:|---|
| Adobe–Identity without ToUnicode | 42,068 | Abstain. CID-keyed CFF gives numbers, not character names. The five TrueType resources encountered in M02/M03 have identity CID-to-glyph maps but neither a cmap nor a post table. No recovery on the two known diagrams. |
| CMMI9/10 | 554 | Abstain. `arrowhookright` is part of a symbol, not a standalone character. Substituting a complete arrow would duplicate the left part. |
| SymbolMT / Wingdings | 106 | Abstain. Names such as `g13` or `rhombus6` give no unambiguous Unicode in the locked name lookup. M12 even has a ToUnicode stream for SymbolMT, but its two entries don't cover the error codes. |
| HelveticaNeueLTW1G-Cn | 4 | Encoding Differences at 137 and the embedded CFF agree on `f_f`; the locked glyph-name lookup gives `ff`. |

That last test would replace four codes with **eight letters: 8 right,
0 wrong, 0 undecidable** at the four print locations. The other **42,728
positions are abstentions**, not successful repairs. The four ligatures
repeat on the same map in two files: too little evidence for a general
repair, and no help for the diagrams. No inferred offset or lookup in a
different font was tried.

**Region OCR.** I rendered the two M03 pages at four pixels per PDF unit
and sent the diagram crop (pixels x 144–1900, y 440–2400 from top left)
to the converter's locked [Recognizer](../../packages/knowflake-convert/src/knowflake_convert/visual.py).
At score ≥0.5 there were 84 and 56 candidate lines. On a diagnostic set
of 18 labels (four TX/RX polarities, two terminal identifiers and the
cable label on each page, plus all four resistor values), 16 matched
ignoring spacing. All four Ω signs came back. On 1297 the positive input
identifier used a lowercase l for I (score 0.978); the pair shares the
same printed prefix and CIDs. On 1298 `TX+` became `+X⊥` (0.987).
The apparent Q/O difference on the output pair is **in print**.
These are selected examples, not a whole-page accuracy score. OCR could
give a separately identified reading, not safe automatic substitution.
Today OCR targets image regions, a page without native text or incomplete
image inventory, not this vector drawing.

**Contract.** [0006 C4/C5 and the #92 amendment](../specs/2026-12-21-0006-cpu-pdf-conversion.md)
and [R7](../specs/2026-12-30-0006-r7-raised-digits.md) preserve native
evidence. Unlike raised-digit wrappers, replacing codes changes the
source wording exposed to readers, search and potentially table cells.
That requires a separate decision on C4, attribution and representation.
Keep original native UTF-8 ranges against the unchanged extraction;
never use them as final Markdown offsets. Recompute final ranges and
changed asset hashes, keep OCR distinct and don't infer CSV rows from
it. A notice alone can be generated without native ranges, leaving
source blocks and CSV values unchanged but shifting later Markdown
offsets. Either change needs a new conversion and intake; old captures
and citations stay bound to the old text.

## Measurement details and limits

- Converter 0.2.0 and Core source at `13f0971`, Python 3.12.8, locked
  CPU extra (pypdfium2 5.15.2, PDFium 159.0.8149.0, pdfminer.six
  20260107, LiteParse 2.26.0, pdfplumber 0.11.11, RapidOCR 3.10.1).
  PDF dictionaries, CFF charsets and text operators were read from the
  files themselves; the glyph-name test used pdfminer’s `name2unicode`.
  Read-only inputs, offline under network isolation. No new dependencies.
- For E, query each PDFium slot; for the join use the same bounded
  text and exact slot replay as [native extraction](../../packages/knowflake-convert/src/knowflake_convert/extraction.py).
  The flag is not presently a native issue or a
  [gap notice](../../packages/knowflake-convert/src/knowflake_convert/conversion.py).
  The [font notice](../../packages/knowflake-convert/README.md#conversion)
  counts only BMP private use, not errors mapping ordinary characters.
  C excludes U+0002 because the converter uses it for line hyphens;
  E still detects that value in wrongly coded marks.
- For F inspect page and form resources, matching the **descendant**
  BaseFont that PDFium reports, not a Type 0 wrapper name that may add
  an encoding suffix. Several resources can share one name; none of
  those joins disagreed on F. In M01, 194 qualifying references share
  four descendant names, hence the low font count. Simple-font names
  can be reported without subset tags. The counts are names as exposed,
  not distinct binaries. No contradiction detector for otherwise usable
  maps was fitted or tested.
- Python `Random(104)`: sort strata by group (development, related
  comparison, other) then flag string in C,E,F,X order; sort candidates
  by ID and numeric page. Draw one per stratum with `choice`, fill with
  `sample`, then repeat weighted `choices` removing each negative draw.
  M04 was in the comparison group. Font frequencies used the union of
  text-object base names and font names sampled every 40 slots, excluding
  unknowns. On L11 p309 the rare name's subset prefix was absent in the
  slot API; the same face was checked there.
- No full fresh export or second Core intake, exhaustive negative-page
  audit, other engines/platforms, product tests, spec changes or
  implementation. A wrong repair rules out its rule; absence of a false
  alarm in this set is not proof beyond it.

## Protocol frozen on M03

Use physical pages. Test **any** occurrence, not a threshold, a particular
typeface or a language model. Count Unicode code points in the converter's
bounded native page text, before Markdown or OCR. Exclude PDFium-generated
spacing and breaks. Join to character slots by the converter's exact replay
(`_aligned_slots`); disclose failures. Count distinct PDFium base names
including subset tags per document, not families or object references.

- **C**: U+0000–001F except tab, CR, LF and PDFium's U+0002 line hyphen.
- **E**: `FPDFText_HasUnicodeMapError` returns 1 for the slot.
- **F**: a used font has Identity-H or Identity-V, Adobe–Identity CID
  collection and **no** ToUnicode entry. Match the full base name to font
  resources including forms; report ambiguous joins. This is one specific
  missing-map mechanism, not a claim that every absent map is suspect.
- **X**: both C and E on the same character. Compare this conservative
  trigger with E alone. Count X occurrences, not the whole font.

Develop on M03 only (including the two known pages); report M01, M02,
M04 as related editions. Freeze before opening other PDFs. Check catalogue
hashes. No fitting on the rest. On M03 alone E finds 110 pages, C only 99.

**Print check.** Check all positives if at most 60, otherwise draw 64
(or all if fewer), seed 104, from sorted document/page keys. Cover each
observed signal combination in each of M03, related editions and the rest
first (one random page per stratum), then sample uniformly without
replacement. Also draw 48 negatives with native text, without replacement,
giving more weight to pages with rare fonts (inverse square root of the
smallest corpus page frequency among their text object font names). Use
the same random stream. Compare displayed glyphs at matched positions with
native characters; check all implicated fonts on sampled positives and
target the least common font plus ordinary text on negatives. Wrong =
wrong runs, mixed = wrong and correct within the suspect text; correct =
false alarm. Keep illegible or unlocatable cases separate. A confirmed
wrong code on a negative is a miss. Ignore reading order and layout
spacing; distinguish private-use symbols already covered by #92.
A flag on a correct page disqualifies that wrong-text notice.

**Alternatives.** Inspect suspect font programs. Only consider substitutions
with an unambiguous Unicode target supplied by that font (Unicode cmap
through a known glyph ID, standard glyph name or documented CID mapping).
No offsets, visual guesses, cross-font inference or dictionary correction.
One wrong substitution rejects the rule; abstain where evidence runs out.
Separately try the locked recognizer on the two known diagrams, comparing
to print. Check current gap reasons and destinations of flagged text.
These tests do not address every possible false but well-formed ToUnicode
mapping.

## Page verdicts

Physical pages, inclusive ranges. The letters are the **complete set** of
signals on those pages. Thus the EF rows, for example, are the diagram
pages C/X miss. All listed positives have a print mismatch; none was
wholly correct or unjudgeable. This is a page verdict, not a judgment
that every character in a flagged font or on the page is wrong.

| PDF | Flags | What is wrong | Pages |
|---|---|---|---|
| M01 | CEFX | Label / callout | 28, 31–32, 39, 54, 56, 73–74, 79, 101, 115, 149, 170, 181–182, 186, 236–237, 279–281, 284–285, 287, 289–290, 293–294, 376, 421, 428, 483–484, 558, 560–561, 563–564, 568–571, 587, 596–598, 644, 649–651, 653, 663, 703–704, 718, 723, 729, 731, 733, 736, 738, 749–751, 753–755, 757–759, 807, 815–816, 922–923, 925–927, 929, 933, 950, 952, 968, 1011, 1015, 1096–1097, 1132, 1148–1149, 1152, 1154, 1156, 1175, 1241, 1257, 1277–1278, 1285–1286, 1329, 1344–1347, 1392, 1412–1413, 1423–1425, 1435–1437, 1447–1449, 1460, 1462–1463, 1476, 1478–1479, 1481, 1486, 1492–1494, 1523, 1526–1527, 1544, 1564, 1566, 1576–1577, 1579, 1595 |
| M01 | EF | Label / callout | 87, 193, 230–231, 277, 286, 485, 702, 719, 903, 912, 1107, 1110–1111, 1380 |
| M02 | CEFX | Label / callout | 28, 31–32, 39, 44, 46, 65, 87, 100, 135, 157, 162, 177–178, 182, 226–227, 268, 270–271, 274–275, 277, 279–280, 283–284, 364, 408, 415, 473–474, 552, 554–555, 557–558, 562–565, 614, 622–623, 739–740, 742–744, 746, 750, 769, 771, 786, 844, 857, 861, 942–943, 978, 994–995, 998, 1000, 1002, 1021, 1090, 1106, 1126–1127, 1133, 1135, 1178, 1193–1196, 1243, 1262–1263, 1273–1275, 1285–1287, 1297–1299, 1310, 1312–1313, 1326, 1328–1329, 1331, 1336, 1342–1343, 1374, 1377–1378, 1395, 1416, 1418, 1428–1429, 1431, 1447 |
| M02 | EF | Label / callout | 73, 189, 220–221, 267, 276, 475, 720, 729, 953, 956–957, 1231 |
| M03 | CEFX | Label / callout | 26, 29–30, 34, 38, 41, 60, 83, 96, 131, 154–155, 159, 175–176, 180, 224–225, 359, 400, 407, 464–465, 542, 544–545, 547–548, 552–555, 603, 610–612, 724–725, 727–729, 731, 735, 753, 755, 771, 819, 821–822, 828, 840, 843, 924–925, 960, 977–978, 981, 983, 999, 1069, 1085, 1105–1106, 1112, 1152, 1210, 1222, 1231–1232, 1242–1244, 1254–1256, 1266–1268, 1279, 1281–1282, 1295, 1297–1298, 1300, 1305, 1311–1312, 1343, 1347–1348, 1364, 1385, 1387, 1397–1398, 1400, 1417 |
| M03 | EF | Label / callout | 69, 187, 218–219, 466, 705, 714, 935, 938–939, 1199 |
| M04 | E | Hook only | 163, 165–166, 168–169, 179, 195–196, 214, 218–221, 245–246, 269–271, 282, 290, 318, 480, 496, 498, 507, 521, 568–569, 576, 579, 586–587, 590–591, 593–594, 596, 598–599, 610, 612–613, 619, 622, 634, 657, 671, 673–674, 753–754, 812, 883 |
| M05 | E | Hook only | 338, 351, 391, 401–403, 408, 410–411, 414, 426–429, 462, 498–499, 581, 584, 594, 608, 649, 651–652, 654–655, 665–666, 680–681, 716, 720–721, 730, 741, 752–753, 758, 818, 1050–1052, 1099–1102, 1120–1121, 1134, 1148, 1165, 1223, 1239, 1244, 1260, 1263–1264, 1268, 1270, 1285–1286, 1297, 1306, 1318 |
| M06 | E | Hook only | 82, 246–247, 249–250, 346, 356, 359–360, 402, 412–414, 420, 422, 425, 439–442, 472, 476, 478–480, 512–513, 524, 585, 598, 601, 611, 625, 629, 669–672, 674–675, 686–687, 701–702, 737–738, 742–743, 752, 763, 775–776, 781–782, 785, 842, 916–920, 959, 968, 979, 983, 988, 1004, 1016, 1081–1084, 1131, 1133–1134, 1153–1154, 1168, 1182, 1199, 1259, 1275, 1280, 1296, 1299, 1301, 1305, 1307, 1314, 1321, 1323, 1334–1335, 1344, 1348, 1356 |
| M08 | E | Hook only | 34, 60 |
| M11 | CEFX | Note marks and label | 2 |
| M11 | CEX | Note marks | 1 |
| M12 | CEFX | Note marks and label | 2 |
| M12 | CEX | Note marks | 1 |
| B01 | E | Ligature | 29 |
| B02 | E | Ligature | 31 |

### Seeded checks

The 64 positives below received the detailed check. On negatives the
exceptions are L11:124, L08:24 and 207, B12:2 and the two private-use
examples described above. Elsewhere no discrepancy was seen in the
characters checked. A dash means not drawn.

| PDF | Positive | Negative |
|---|---|---|
| B01 | — | 47, 54 |
| B02 | 31 | 40 |
| B05 | — | 55 |
| B12 | — | 2, 4, 25 |
| L06 | — | 149 |
| L08 | — | 24, 207 |
| L11 | — | 85, 124, 126, 225, 309 |
| M01 | 186, 290, 484–485, 558, 702, 718, 753, 759, 1096, 1148, 1175, 1392, 1435, 1437, 1476, 1566, 1577, 1595 | 5, 1146, 1226 |
| M02 | 157, 178, 220, 268, 280, 283, 364, 720, 740, 746, 861, 994, 1286, 1328, 1343, 1374 | 102 |
| M03 | 30, 219, 553, 843, 977, 1222, 1256, 1387 | 952 |
| M04 | 179, 282, 598, 619, 753 | 92, 455, 487, 621, 766 |
| M05 | 651, 818, 1050, 1100, 1260 | 98, 451, 454, 714, 1150, 1238, 1275 |
| M06 | 672, 776, 781, 916, 968, 1168, 1299 | 44, 158, 1245, 1315 |
| M08 | 60 | 11, 19, 68 |
| M12 | 1–2 | — |
| M13 | — | 116, 122 |
| M14 | — | 149, 166, 170, 343, 656 |
| M15 | — | 44 |
| Q04 | — | 1 |
