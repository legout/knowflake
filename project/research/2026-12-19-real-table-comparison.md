# Does a grid predict usable evidence from real tables?

2026-12-19 · Offline research only. No product, dependency, approval or release change. Follows the [synthetic comparison](2026-12-19-grid-parser-comparison.md) and [precision sweep](2026-12-19-grid-precision.md). **Do not require a ruled candidate before attempting extraction.** At PR #34 head `2448be5`, that gate would have skipped 19 pages with a recoverable reference association.

## Method and scope

Selected 37 table-page targets from ten public PDFs in the [local corpus](2026-12-19-conversion-corpus-and-tools.md), plus five negative pages. M03 pp. 26–27 are two parts of one table, not independent designs. The selection favours pages with many rules and technical manuals, including familiar pilot cases. It is not random, blinded, independently double-annotated or a population accuracy estimate.

Viewed original page renders and enlarged crops. Recorded one row key, column and value per target before examining comparison outputs; corrected one transcription of the German error term on M03 p. 958 against the source. All selected PDFs reported zero document attachments. Made local one-page copies with pypdf 7.4.0 excluding annotations, additional actions and metadata. RGB renders at 1.6× matched originals pixel for pixel on all 42 pages. Tested M03 pp. 26–27 together separately. No originals, output tables or screenshots included here.

Ran LiteParse 2.26.0 (table blocks including headers), Xberg 1.5.5 (table cells) and Docling 2.159.1 (grid cells) in separate network-isolated Bubblewrap runs on Linux aarch64, Python 3.12.8. No OCR or external inference. Docling used cached local models. The eight-page subset was chosen before scoring because of the [pilot cost](2026-12-19-conversion-pilot.md). Compared structural outputs, not Markdown appearance or prose search.

**Pass:** the requested value is isolated in its own cell, with its row key and identifying column heading aligned in the same returned table. Require distinguishing parent headings where needed (e.g. two years with the same subheading). Accept line wrapping, typographical hyphens, markup wrappers, whitespace and digit grouping. Preserve signs, units where requested, operators and identifiers. No guessing a missing header from neighbouring blocks. One correct lookup does not certify other cells. Manual adjudication with machine-assisted value and row checks. A failure includes missing or ambiguous associations, not necessarily incorrect text.

## Results

| Observable | LiteParse | Xberg |
| --- | ---: | ---: |
| At least one table anywhere on a positive page | 37/37 | 35/37 |
| Reference association retained | 24/37 | 16/37 |
| Manuals only | 14/17 | 13/17 |
| Statistical, environmental and public health reports | 10/19 | 2/19 |
| Measurement report | 0/1 | 1/1 |
| Negative pages with a table output | 1/5 | 1/5 |
| Elapsed for all 42 pages, seconds | 0.911 | 5.202 |
| Peak process RSS, MiB | 65.6 | 88.7 |

Eleven associations survived in both, 13 only in LiteParse, five only in Xberg, eight in neither. The union (29/37) requires an oracle; it is **not** a working selection algorithm. Xberg returned no table on M05 p. 670 or L11 p. 236. A page hit can still miss the target entirely: on M09 p. 60 Xberg returned footer text rather than the homing table. LiteParse turned a chart on L11 p. 75 into a table, Xberg did so for diagram labels on M09 p. 271. Neither emitted a table on B04 p. 44 or M03 pp. 31 and 533. These controls do not measure false positives on the positive pages.

### Page ledger

Physical page followed by LiteParse and Xberg outcomes in that order. Plus means the selected lookup survived, minus means it did not.

| Source | Page:outcomes |
| --- | --- |
| B01 | 79:--, 83:--, 87:++, 91:--, 96:-+ |
| B03 | 49:--, 95:+-, 99:--, 101:+-, 105:--, 108:+- |
| L06 | 66:+-, 70:--, 92:--, 110:+-, 134:+- |
| L11 | 236:+-, 254:+-, 351:+- |
| M03 | 26:-+, 27:-+, 333:++, 562:++, 958:++, 1258:++ |
| M05 | 403:-+, 670:+-, 798:++, 817:++, 923:++ |
| M09 | 60:+-, 114:++, 189:++ |
| M13 | 76:+-, 108:++ |
| M15 | 10:+- |
| Q01 | 3:-+ |

### Shared cost and quality subset

| Engine | Target associations | Negative controls flagged | Elapsed, s | Peak RSS, MiB |
| --- | ---: | ---: | ---: | ---: |
| LiteParse | 1/7 | 0/1 | 0.190 | 57.2 |
| Xberg | 4/7 | 0/1 | 2.519 | 82.9 |
| Docling | 7/7 | 0/1 | 164.436 | 1,597.9 |

B01 p. 79, B03 p. 99, L06 p. 66, M03 pp. 26–27, M05 p. 403, Q01 p. 3; M03 p. 31 negative. Both fast tools returned the same arrays in their eight- and 42-page batches. One fresh process per engine and batch, sequential single-page files; elapsed from before engine imports through final structured output, including model startup. RSS is process high-water, not incremental memory. No repeated timing pairs; background CPU contention and cache state uncontrolled. First Docling environment setup was incomplete; the measured successful run used a fresh environment from the prior pinned package list. Do not extrapolate throughput or rank Docling across the untested 30 targets.

- B01 p. 79: both fast parsers retained the application count but lost the year above two identically named columns. Docling preserved both levels. B03 p. 99 showed a similar issue.
- M03 pp. 26–27: for CPU 1214C, LiteParse combined 150 kB and 4 MB, while Xberg and Docling kept the memory types separate. On the continuation page LiteParse detached the 1 MHz range from the CPU 1217C heading. In the two-page run LiteParse produced one plus four blocks; Xberg one per page. The two example associations remained separate in Xberg. Neither result proves reconstruction of a single cross-page table. Docling was run on individual pages only.
- Q01 p. 3: for position 7 the deviation is −0.15 mm. LiteParse fused it with tolerances and the unit. Xberg and Docling isolated the signed deviation. Docling nevertheless combined the measurement type and actual value elsewhere in that row. On M13 p. 108 both fast tools retained setting 001 and its unit. On L06 p. 70 neither reliably attached the first less-than value to its full column context.
- L11 p. 254: LiteParse preserved the selected country, year and delivery count. Xberg split the grouped number across cells. This and the year-header cases explain why the synthetic Xberg advantage does not generalise.

## What this says about PR #34

Only 13/37 positive pages and 0/5 controls had any connected candidate. These are optimistic page hits, not box matches: on M03 p. 1258 the lower grid does not cover the upper lookup. Among the 24 positive pages without any grid, LiteParse passed 17 lookups and Xberg eight, including six shared successes. Conversely, counting at least four horizontal and two vertical segments anywhere without connectivity admitted 36/37 positives but also 2/5 controls.

A diagnostic extended both ends of each already-qualified, clipped rule before testing contacts. The same 13 pages qualified at 0, 0.00001, 0.001 and 0.1 units; at 1 unit M15 p. 10 joined them. This is **not** an implementation or validation of [draft R3](../specs/2026-12-19-0004-r3-grid-resolution.md): it does not change length filtering, coincidence or uncertainty handling. The synthetic regressions remain real. Small contact tolerances alone did not rescue a page here.

**Recommendation:** retain geometry as optional evidence. Do not spend the extraction budget on perfecting grid recall. Keep candidate and verified cell claims separate. Evaluate cheap extraction plus checks for missing year groups, fused values and lost row keys, with local Docling as a selective second opinion. Measure that policy on held-out documents before authorising automatic routing. No parser is accepted as an authority and no production dependency is approved.
