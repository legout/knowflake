# Wrong character codes in PDF diagrams

Measurement for [#104](https://github.com/legout/knowflake/issues/104),
not a decision or authorization to implement.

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
