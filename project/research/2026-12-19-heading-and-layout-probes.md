# Can PDFium recover more headings and guide region selection?

19 December 2026 · Two offline prototypes, not a behaviour change or an approved design. Same [inspection snapshot](2026-12-19-pdf-inspection-evaluation.md), Linux aarch64, Python 3.12.8, pypdfium2 5.15.2. Read the 54 accessible PDFs (11,584 physical pages) in a network-isolated sandbox; F03 remained locked. Used the installed converter's reports from `69f3509` as the baseline. Only the visual checks used Pillow to assemble contact sheets. No OCR, new product dependency, external model or document upload. Local probe data and source renders are not redistribution assets.

## 1. Which unresolved destinations have plausible heading text?

Keep the 2,878 corroborated entries unchanged. For unresolved text mismatches and ambiguities only, skip shared destination heights on a page, rotated pages and missing or out-of-range vertical positions. Read full-width bounded native text from 33 points below to 8 above the destination, clipped to the page. Collapse whitespace. Require a unique whole match starting on the first nonempty line, allowing one or two consecutive lines and additional text afterwards. Where the bookmark has no leading decimal section number, also try separating a dotted decimal prefix from the printed heading. Never replace a conflicting explicit number. If unsuccessful, extend the lower edge to 55 points and retry. This uses PDFium bounded text, not the production character-origin test; gains cannot be attributed solely to one threshold.

| Outcome | Entries |
| --- | ---: |
| Already corroborated | 2,878 |
| New one-line candidate, printed number separated | 5,753 |
| New two-line candidate, printed number separated | 6 |
| New one-line candidate, exact normalized text | 1,218 |
| New two-line candidate, exact normalized text | 223 |
| Still unresolved | 986 |
| Total | 11,064 |

Only 45 candidates required the wider band, all exact two-line matches. The 7,200 additions raise **candidate coverage** from 26.0% to 91.1% of bookmarks, not of headings. This says nothing about the 31 documents without bookmarks. All 5,759 separated-number cases came from one family (LinuxCNC M04–M08). Do not extrapolate their prevalence.

**Hierarchy matters.** Requiring the count of number components to equal absolute outline depth and matching the parent prefix retained only 149 numbered candidates. M05 puts `1.1` at depth 3. Comparing the prefix with the immediate parent's independently read printed number instead supported 5,284 pairs. Of these, 3,692 had no extra lines in the child's band, and 3,321 had none in either band. This is local agreement, not validation of the whole ancestor chain. A parent without a collected number is unknown, not necessarily inconsistent.

**Visual check.** Viewed 20 destination crops, four each for one-line numbers with and without parent evidence, exact one-line, exact two-line, and numbered two-line matches. All 20 showed the expected heading at the target, including M05 p. 513, M03 p. 752 and M13 p. 98. The sample deliberately varied document IDs within groups; it includes related editions and is neither blinded nor a precision estimate.

**Counterexamples.** On disposable variations of the three-page `test_outline.py` fixture, the relaxed matcher accepted a repeated running header on page 3, a heading followed by a conflicting line and `1.1 Inputs` below parent `2`. Relative hierarchy rejects the last case; the other two need separate checks. An explicitly conflicting `3 Controller B` was rejected. Even the current strict inspector corroborated a bookmark named exactly like a table row pointing to that row. This is consistent with the literal rule: local text agreement is not proof of section ownership.

**Verdict:** preserve the strict result. Keep the printed number, full observed lines, parent agreement and conflicts as separate candidate evidence. Start with the narrow band. Check repeated margin text, sibling numbering and table context before considering promotion. Validate on unseen document families and deliberately wrong targets before changing the public support decision.

## 2. Can geometry distinguish pages that need different processing?

Approximate unions of clipped image bounds and native text rectangles on a 100 × 100 grid per page. Transform nested image bounds through enclosing form matrices. Count distinct rounded horizontal and vertical positions of thin path bounds (up to 2 points thick, spanning at least 8% of page width or 3% of height, respectively). These are bounds, not rendered pixels, glyph legibility or actual line intersections. On 21 pages image objects yielded no measurable grid area; absence of coverage does not imply absence of images.

The following diagnostic buckets are **first match wins**, not production labels. No threshold was calibrated on an independent reference set.

| First applicable observation | Pages |
| --- | ---: |
| At least one widget | 4 |
| Image area ≥40%, zero native characters | 55 |
| Image area ≥40%, native text area outside images ≤3% of page | 466 |
| ≥4 horizontal and ≥2 vertical positions | 4,345 |
| Image area ≥15% | 1,221 |
| Native text area ≥5% | 5,158 |
| Remaining pages | 335 |

**Sensitivity:** before prioritization, 1,109 pages reached 30% image area, 721 reached 40%, 501 reached 50%. The grid signal fell from 4,351 pages at 4/2 positions to 3,575 at 6/3 and 2,252 at 10/4. Among pages with at least 40% image area, 319 had measurable native text with over 80% of its area overlapping images. Overlap alone cannot distinguish an OCR layer from a caption, invisible text or a decorative background.

**Rendered checks.** Viewed five additional pages per non-widget bucket (30 pages; seed 434, shuffled within group, distinct files preferred). This checks examples, not population accuracy. The four interactive pages were already counted in the prior study. Selected observations:

- Q05 p. 8 (known 8D control) has 61.49% image area and 1.94% text area, with no overlap. The native header does not cover the scanned body. Q08 p. 3 has 33 tiles covering 100% and no native text. F07 p. 1 has the same area and text measurements but is a graphic. Q08 p. 47 is a drawing; L08 p. 304 is nearly blank paper. A full-page raster is not an OCR instruction.
- M05 p. 781 is a screenshot with a caption. F04 p. 1 has native text rectangles over 22.74% of the page, entirely inside image bounds. B03 p. 1 is a photographic cover. All enter the same large-image-with-text bucket. Compare the text layer with the image before transcribing it again.
- All five grid samples showed tabular structure (M01 p. 1533, M03 p. 345, M13 p. 121, Q03 p. 10, M02 p. 1119). L06 p. 66 had a visible table but only two horizontal positions and no vertical ones. M03 p. 791 entered the text bucket despite a screenshot covering 8.8%. M09 p. 206 contained diagrams in the remaining bucket.

**Verdict:** useful for prioritising regions, insufficient for exclusive routing. Expose measured bounds, overlap and incomplete observations before deriving candidate types. Keep native text, images, vector content and widgets independently available on the same page. Test tables without borders, drawings, text over photographs, tiled scans and mixed headers against independently marked regions before automating OCR or table extraction. No claim about reading order or extraction accuracy follows from this experiment.
