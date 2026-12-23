# PDF structure benchmark: 100 rendered pages — 2026-12-21

**Question:** Does a different reading order improve on native extraction without losing correct relationships? **Not consistently.** XY on lines corrected all 18 sampled native inversions but introduced six, including four column transitions. Docling's isolated rule stage on simple blocks corrected 17 and introduced six different errors. Both passed all marked precedence checks on 93 of 99 scorable pages, versus 88 for native. Neither result certifies a whole page. Paragraph grouping and unsupported relationships remain separate problems.

Research for a possible 0006, not an approved interface, default algorithm, dependency or implementation plan. Planning contract v1, installed revision unknown. See the [earlier order probes](2026-12-20-pdf-reading-order.md), [native evidence contract](../specs/2026-12-20-0005-native-pdf-text-extraction.md) and [corpus catalogue](2026-12-19-conversion-corpus-and-tools.md).

## Sample and reference

Selected 100 physical pages from 33 PDFs before scoring. All selected source hashes matched the local catalogue. The comparison set for prior exposure is the [earlier 100 pages and nine controls](2026-12-20-native-extraction-comparison.md), not the entire history of corpus inspection. No random draw, blind holdout, human adjudication or independent second annotation. Related editions and templates are correlated. The last two cohorts split the 30 additional pages by family for reporting.

| Cohort | Pages | Scorable | Ordered pairs | Native errors | XY lines | Docling lines | Docling blocks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Previously scored pages, new markers | 20 | 20 | 189 | 4 | 3 | 4 | 2 |
| New pages from previously sampled PDFs | 50 | 49 | 511 | 5 | 2 | 6 | 3 |
| Other PDFs, related Mitsubishi manuals | 8 | 8 | 80 | 5 | 0 | 0 | 0 |
| Other families: exams, transaction forms, illustrated historical works | 22 | 22 | 262 | 4 | 1 | 2 | 2 |

The 11 additional PDFs were M10, M14, Q09, Q10, T05–T08, T16, F04 and L08. The family distinction is descriptive, not a claim of statistical independence. Fourteen sampled documents (42 pages) had the PDFium catalog tagged flag. No tag-based sorting. M05 p. 782 has a screenshot, running furniture and a caption; no defensible native body pair. It contributes to extraction and permutation checks, **not** to the 99-page order denominator. There are no native-empty pages here. No claim about scans or the amount of missing visible text.

### How the reference was made

1. Fix the sample and relation vocabulary. Render every original locally with PDFium. Overlay numbers beside candidate horizontal runs selected from span geometry, not an ordering prediction. One visual reading pass selected occurrences on those sheets. Verify marker identities against the text slices and freeze the references **before** computing candidate orders. Occurrences retain source digest, physical page, native span index, UTF-8 byte interval and box. This tests ordering of recoverable material; the markers depend on native extraction and cannot measure its recall. Small print, sparse markings and ambiguous figure labels limit precision.
2. Mark 1,446 distinct occurrences and 1,042 direct precedence pairs: 221 within a paragraph, 140 between separate blocks, 168 heading or label to content, 24 column transitions and 489 order-only pairs. The last category includes selected list, field, diagram and table conventions, not necessarily a unique semantic order. Also mark 14 pairs with no required order. Leave other relationships unspecified. Check for duplicate pairs and cycles in the expected precedence graph. Do not score transitive closure or turn unmarked pairs into negatives.
3. Score each direct ordered pair once by **identity**, not the first matching string. A page passes only when every marked precedence is present and correct. For a partial order, abstaining does not pass that pair. The 14 explicitly independent pairs are separate diagnostics: a linear output chooses a direction by construction, which need not be a semantic claim. No automatic penalty for a permissible display choice.
4. **Post-score transcription correction:** a spatial audit exposed B04 p. 29 marker 58 in the lower **right** column, not the intended lower left. Replaced only `58 → 3` with `56 → 3` (left coordinates 318 → 68, target 318 in PDF units). Preserved the original reference and predictions. Before correction native had 19 inversions, XY lines seven, Docling lines 13, Docling blocks eight, majority three and unanimity one. The corrected pair is right in all six; both row sorts still fail it. The zero observed unanimous errors below therefore depend on an explained correction, not an independent replication.

## Orders on the same native spans

Installed converter 0.1.0 at `617b395`, Python 3.12.8, Linux aarch64, pypdfium2 5.15.2. All 100 selected pages returned `extracted`. Separate network namespaces, read-only originals, local scratch, no OCR, external vision, PDF page import or new packages. PDFium reported one attachment in each of T05–T08 and T16. No attachment contents were requested. These five documents were excluded from the separate parser runs.

As in the [first experiment](2026-12-20-pdf-reading-order.md), form native lines at CR/LF boundaries, or split additionally at large gaps, restarts or absent vertical overlap for fragments. For blocks, join successive native lines only when left edges differ by at most one median span height, centers descend by 0.65–1.55 such heights, horizontal projections overlap and the height ratio is 0.8–1.25. No linguistic or font rules. Preserve native order inside units. **34,955 spans, 5,203 lines, 7,294 fragments, 3,083 simple blocks.** Checked every full permutation for lost or duplicated span IDs. Of the 1,042 pairs, 119 were within a native line, all already correct; line sorting cannot change them.

Rows use top-down center bins of 0.4 median span heights, then left to right. XY recursively splits at the widest unobstructed gap, minimum one median height between columns or half a height between bands, falling back to rows. These are local probes. Docling 2.159.1 uses only the installed internal `ReadingOrderPredictor` with bottom-left boxes, native IDs, all labels `TEXT`, no layout inference, separators or actual Docling conversion. No timing comparison.

| Order | Correct /1,042 | Inversions | Fixed vs native | New errors | Passing pages /99 | Column transitions /24 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Native | 1,024 | 18 | — | — | 88 | 24 |
| Rows, lines | 1,016 | 26 | 18 | 26 | 73 | 0 |
| Rows, blocks | 1,013 | 29 | 18 | 29 | 71 | 1 |
| XY, lines | 1,036 | 6 | 18 | 6 | 93 | 20 |
| XY, blocks | 1,036 | 6 | 18 | 6 | 93 | 20 |
| XY, fragments | 1,024 | 18 | 16 | 16 | 82 | 21 |
| Docling, lines | 1,030 | 12 | 17 | 11 | 88 | 23 |
| Docling, blocks | 1,035 | 7 | 17 | 6 | 93 | 24 |
| Docling, fragments | 1,018 | 24 | 17 | 23 | 80 | 23 |

- **Native:** 15 of its 18 inversions are order-only, two concern heading or label before content, one crosses a block boundary. Five are on two pages of M14 alone. Do not extrapolate the aggregate difference to arbitrary PDFs.
- **XY lines:** lost the column transition on B12 pp. 11, 35, 44 and B03 p. 71, a caution-label relation on M15 p. 19 and a table-header pair on Q10 p. 7. A smaller inversion count can mask a broken reading flow.
- **Docling blocks:** errors on Q01 pp. 1–2 (report heading relative to form), M03 p. 760 (heading relative to content), M16 p. 12 (two menu transitions), T05 and T06 p. 2 (totals relative to the next section). None of these seven pairs was missed by XY lines. This does not supply a selector.

## Group boundaries and heading proximity

For grouping only, predict a link if the endpoints share one unit. The 221 within-paragraph pairs are positives; the 140 separate-block, 168 heading/content and 24 column pairs are negatives. These sparse endpoints do not label every intervening line.

| Unit | Correct joins /221 | Split positives | Wrong joins /332 |
| --- | ---: | ---: | ---: |
| Fragment | 0 | 221 | 0 |
| Native line | 16 | 205 | 0 |
| Simple block | 135 | 86 | 61 |

Of the 61 wrong block joins, 40 merge heading/label with content and 21 merge other distinct blocks. None crosses a marked column boundary. This makes the simple grouping rule unsuitable as a reliable paragraph detector even when its ordering score looks good.

On 168 marked heading/content pairs, the target lay on the immediately following line 130 times natively, 124 with XY, 131 with Docling and 115 with rows. Respectively 36, 43, 35 and 52 targets were later but not next; 2, 1, 2 and 1 were earlier. **Proximity is not attachment.** These positive relations test a next-line shortcut, not discovery precision, heading levels or the extent of a section. Some markers fall within a multi-line heading or target.

### Denser visual check after the main comparison

On B12 pp. 11, 35, 44 (two columns) and B06 pp. 6, 17, 25 (one column), marked 52 visual text groups using column and horizontal band boundaries against the renders. Excluded running furniture and the separate B12 p. 35 footnote. Assigned 2,472 span centers to groups. Use **all** selected spans: for each adjacent group transition, the last span of the earlier group must precede the first of the later one. Also count extra runs when a group is interrupted and resumed. Test order on the original pages, then separately feed the visual group boxes in native first-occurrence order to the sorters. This is a targeted follow-up by the same reader, not a blind or exhaustive paragraph gold set.

| Input and order | Transitions /46 | Complete group sequences /6 | Extra runs |
| --- | ---: | ---: | ---: |
| Native, or Docling on lines | 46 | 6 | 0 |
| Rows or XY on lines | 43 | 3 | 144 |
| Rows or XY on simple blocks | 43 | 3 | 0 |
| Docling on simple blocks | 45 | 5 | 1 |
| Rows or XY on visual groups | 43 | 3 | 0 |
| Docling on visual groups | 46 | 6 | 0 |

All three two-column pages failed XY even on these manually delimited groups. Identical transition scores hid very different fragmentation. Docling on visual groups preserved all six, **as did native**. This small panel cannot establish an improvement over native or isolate the impact of removing furniture.

## Agreement, abstention and cycles

Compare native, XY lines and Docling lines. A majority got **1,040/1,042** sampled directions right, missing Q01 p. 2 and M15 p. 19. But over all 208,073 line pairs on the 99 scorable pages, majority produced **113,104 cyclic triples on 21 pages**: seven previously scored pages, nine new pages of familiar PDFs and five pages of other PDFs. Used the [previous tournament count and acyclicity cross-check](2026-12-20-pdf-reading-order.md#why-not-vote-on-every-pair). No total order can satisfy a cycle.

Retaining only unanimous directions gives an acyclic intersection of orders. It returned **1,008 correct, zero observed wrong, 34 undecided** (96.7% coverage) and answered every marked precedence on 74/99 pages. It abstained on all 18 native mistakes **and 16 correct native pairs**. It still imposed a direction on nine of the 14 explicitly independent pairs. Agreement can identify candidates for inspection; it neither repairs native order nor proves that an order is required.

## Why parser text was scored separately

LiteParse 2.26.0 and Xberg 1.5.5: reuse 20 earlier outputs and obtain 73 more per parser with OCR disabled. LiteParse requested pages; Xberg extracted whole documents and retained selected page output. Both runs ended successfully. The 93 eligible pages contained 1,328 marked occurrences and 965 ordered pairs. Search for the single marked native span literally, case-sensitive after NFC and whitespace removal, without guessing Markdown joins. Require unique, non-overlapping hits in both native and candidate text. This is deliberately strict and biased toward native spelling. A repeated string does not mean duplicated extraction; a missing literal need not mean omitted visible content.

| Text | Unique | Multiple | Absent | Correct / comparable pairs | Correct on common 207 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native | 612 | 716 | 0 | 219/223 | 203 |
| LiteParse | 605 | 658 | 65 | 210/210 | 207 |
| Xberg | 603 | 656 | 69 | 213/214 | 206 |

Only **207/965** directions were comparable across all three. This is not a parser ranking or a substitute for position-aware evaluation. Neither parser output here proves the correct source occurrence, grouping or cell association.

## Reproduction and limits

Local research scratch only, not product code. The original source catalogue, private marker maps, prepared pages, ordered IDs and both reference versions are retained outside Git. No originals, page images, extracted content or machine paths are published. SHA-256 identifiers:

- Selection `3ca37d9b457e8432e7f6201b12fec41f5aa1b7e5c3a952ec44d9eb08ac1155ae`; frozen reference `632e95c8a563e9ac27cebc92292f926d38efd283e88a17c3ad776c337c69c58b`; corrected `395fd7006bbe9fe4c7a1bed0f74d03633bdd4f25013fae5f044fbe94a2e3fe09`.
- Visual panel `6a395968c71ac37bd9e47ff261b26ec7ceec4b563e6f60c1038ae2bb2e7f2b45`; local script and input manifest (`sha256sum *.py box selection labels rules | sha256sum`) `532eb513155b747f5902c189330925273b84f850c5020470c54103b145da28cd`.

**Recommendation, not a decision:** preserve native text and occurrence pointers. Evaluate block continuity and heading boundaries before selecting an order algorithm. A useful next test would independently adjudicate ambiguous diagram, form and column relationships and compare full-block continuity on harder pages. Do not infer a production routing rule, calibrated confidence, correct table semantics or readiness for automatic Markdown generation from this sample.
