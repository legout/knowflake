# Can native text prove a proposed grid or reading order?

2026-12-28 · [#98](https://github.com/legout/knowflake/issues/98) · Research only, not a change to [R5](../specs/2026-12-25-0006-r5-tables-on-their-own.md) or [R6](../specs/2026-12-26-0006-r6-no-second-opinion.md).

**Stop.** On all 815 disputed M03 pages, LynxTSR added **zero** tables with parser agreement. Removing that veto admitted 160 tables on 144 pages, **at least four wrong**. The same relaxation on drawn grids without a model admitted 173 on 157 pages. Neither result is safe to publish. The order model had no complete set of verified blocks to reorder on the 20 reference pages.

Counts, times, sizes and hashes below are **measured here** unless marked prior measurement or publisher claim. Page numbers are physical, starting at 1. No throughput or accuracy extrapolation.

## Where wrong tables got through

| M03, same unresolved regions | Tables passing | Pages with a pass |
| --- | ---: | ---: |
| Lynx, keep parser agreement | 0 | 0 |
| Lynx, drop parser agreement | 160 | 144 |
| Drawn grid alone, drop parser agreement | 173 | 157 |
| Same dimensions and identical native cell ranges in both relaxed results | 154 | 138 |

A random check of **20/160** found **0 wrong** across 471 cells, including header and extent. All 20 also passed with the same cells without a model. Checking **all six differences** instead found:

- **p1:** the first entry of a cover index became the header. The numbering starts in that row. A letter in the first cell and distinct numbers are not sufficient.
- **pp150 and 1174:** the model fused four and two right-hand cells respectively beside a spanning left cell. Every word still fits exactly once.
- **p1368:** it split a wrapped row in two. The print has 12 rows, not 13. Even the drawn grid passed the relaxed check here, with different cells.
- **pp685 and 1366:** a narrow blank strip and a shifted header divider respectively. The model's text alignment looks plausible; the rulings do not prove a regular grid. Count neither as a confirmed gain.

Thus **at least 4/160** are wrong, not an estimated error rate. The six account for just **five pages** absent from the model-free result. Requiring the two proposals to agree would discard the differences, not establish that the other 154 are correct. Pages with a passing table can still have other gaps.

## What the gaps contain

I joined the accepted [#51](https://github.com/legout/knowflake/issues/51) reasons to the current export by page and source SHA-256 (`8a9cfb1a8ea26da7a371006793585e67c9fb73ec5b6918f8b05d464188a440d5`). The same 815 pages carry the current table notice. The old report also identifies 421 order conflicts. I sampled each sorted list independently with Python 3.12 `Random(9828).sample`, 80 and 40 pages respectively, before model inference.

**Table disputes, by page.** Inspecting rendered geometry and the first pass gave 129 regions on 80 pages. Count a page in the first applicable group:

| Observation | Pages |
| --- | ---: |
| At least one simple drawn grid fits all spans, cell runs, header character checks and a single native stretch | 31 |
| Other obstacle on a filled grid (p1319) | 1 |
| Only merged, empty or both among the remaining table candidates | 44 (23 merged only, 9 empty only, 12 both) |
| No convincing unresolved data table: diagram labels, boxed drawings or separated lines (176, 725, 924, 1292) | 4 |

The 31 are headroom, not verified headers. Of their 39 grids, keeping parser agreement gave **0**; dropping it gave **17 on 14 pages**. Also assuming a header gave 24 on 19, and additionally dropping the single matching LiteParse block requirement gave 38 on 30. These are diagnostic counts, not proposed rules. Empty means no native span centre, which includes cells occupied by pictures. An absent grid slot can also reflect misaligned lines rather than a deliberate merge.

**Order conflicts.** All 40 still failed a check *within* a block after sorting by top to remove between-block inversions. The 63 mismatches were 29 three-item footer paragraphs at the same height, 22 other paragraphs and 12 list items. On 17 pages only the footer failed; 16 had no inversion and p1452 also had a two-column return to the top. On 12 pages both body and footer failed; 11 had only body failures. So 16 look harmless for body order, but **0/40** are fixed by a permutation alone. This is not a finding about every one of the 421 pages.

## Blind comparison

Before seeing predictions I marked row and column boundaries, merged rectangles, header depth and outer extent on 30 disputed tables. I used 2× page renders with glyphs masked: long rules and shading from pixels, bars for native spans, enlarged crops and measured line positions. The check is geometric, not a transcription or an independent review of word meanings. I compared the native span IDs in each proposed cell with those in the marked cells, including the first and last rows. I also marked top-to-bottom order for 220 block IDs on the first 20 sampled order pages, tables atomic, margins included. They were already in that visual sequence; this does not verify their internal text.

The table set is deliberately mixed, not a random accuracy sample. I picked 18 targets from the seeded M03 pages and 12 from disputes on 18 random pages per other manual (seed 9828 plus manual number, page 20 through the penultimate page). It includes multiline cells, 11 grids with merges, 3 with empties and 2 unruled alignments without a proven header. Categories overlap.

- M03: 107, 261, 319, 417, 558, 563, 615, 663, 693, 820 twice, 1011, 1014, 1031, 1087, 1257 twice, 1323.
- M05: 653, 807, 919. M06: 438, 442, 1215. M09: 166, 243, 273. M14: 268, 579, 619.
- Order, M03: 746, 1186, 864, 761, 1081, 918, 899, 768, 875, 783, 779, 713, 870, 826, 865, 496, 82, 8, 652, 128.

| Candidate | Proposals | Pass with agreement | Pass without agreement | Wrong among those passing, respectively |
| --- | ---: | ---: | ---: | ---: |
| LynxTSR 0.2.0 | 30 grids | 2 | 8 | 0/2, 0/8 |
| PP-DocLayoutV3 via RapidLayout 1.2.1 | 20 orders | 0 permutations | — | no passes |
| RapidTable 3.0.2 SLANet-plus | 30 grids, 28 at least 2 × 2 | 0 | 0 | no passes |

- **Lynx:** 26/30 matched dimensions and 25 matched the whole logical grid. It missed 2 of 23 merged rectangles and added 3, affecting 2 tables. Of 2,998 native spans touching the crops, 10 fit no cell, none fit several. Both agreement-preserving passes were M09 (166, 273): on the original tight text bands, some LiteParse cell centres fell in gaps. A different geometry can help there without changing cell readings.
- **Order:** RapidLayout returns boxes sorted by the model. For each box I took block centres inside it in first-pass order, without filling holes or deduplicating. Even allowing unverified blocks lost 41 of 220 IDs, doubled none and got 0/20 complete, hence 0/20 right. This tests that matching rule too, not the detector in isolation.
- **SLANet:** 21/30 matched dimensions, 19 the logical grid. It missed 5 merged rectangles and added 10 on 8 affected tables. Of the same spans, 494 fit no cell and 24 fit several using the bounding rectangles of its cell polygons. As a sensitivity check, replacing each internal boundary by the median of the adjacent predicted edges and using the crop perimeter gave 2 and 4 passes respectively (0 wrong among the 4). This is not the raw model output.

**Native span errors against print.** Counting a missing, extra, ambiguously contained or differently indexed span once, Lynx had 272 errors and SLANet 1,028 against 3,022 reference spans. A single missed row can shift every subsequent index. These are not character errors. The two crop errors below count against both systems.

**Regions.** I used the first pass, not hand crops: each disputed pdfplumber grid containing text, then LiteParse table blocks not covered by a grid or a kept table, including their positioned items and any qualifying separate header. Of the 30, 22 came from drawn grids and 8 from LiteParse. All had crops, but **2/30 had no usable complete extent**: M05 p653 started late and M09 p243 included material above the table. The other 28 covered the reference native spans; this does not certify whitespace or artwork. Across M03, 1,297 drawn and 106 LiteParse regions gave a crop on every disputed page, not necessarily every printed table. There is no independent census of missed tables.

## What was validated

I ran the installed converter's [first-pass checks](../../packages/knowflake-convert/src/knowflake_convert/conversion.py) and [table rules](../../packages/knowflake-convert/src/knowflake_convert/tables.py) at `42ccb99c5f007b219de341b30058dc34c64c7fab`. No OCR, full conversion, heading change or second opinion. The prototype was exercised before loading models.

1. Fix the region before inference. Require a rectangular grid, at least two rows and columns, no merged or empty cells. Every touching PDFium span must fit exactly one cell (existing 1-point slack); each cell is one contiguous native run. Use only native bytes. Require exact LiteParse character accounting, no foreign or interleaved text, no overlap and one matching table block on fallback pages.
2. Require one positioned LiteParse header or the existing separate-line and label test, a letter in its first cell, no repeated bare number, and the existing cut-off and between-table separator checks. Keep agreement on cell text and body placement, including the drawn grid where available. Lynx `TableReader.read` predicts geometry; `assign` receives native word boxes. Its centre-based assignment is **not** the proof. SLANet supplies logic points and boxes, not text.
3. The relaxed experiment removes **R5 C4d(1), “the parsers agree”**: no veto for different parser cell readings or splits. It still rejects merges and empties *in the proposed grid*. This is why a model can conceal a printed merge. No relaxation of C4d(2–5) was needed for these counts. Correctly representing actual merges or empty cells would independently change C4d(1).
4. For order, retain all first-pass accounting, within-block and hyphen checks. Require a permutation of the complete verified block IDs, each exactly once. Never treat a page-sized fallback text block as proof of the layout.

Controls: all 288 current M03 CSVs and native cell ranges on 242 pages matched, including 42 tables on accepted pages under their existing exception. The agreement-preserving check rejected a shifted column, fused rows, split header and missing last row on p77. Missing, foreign and repeated order IDs failed. For the post-run audit I drew 20 from the 160 passes in page/region order with the same seed: 662, 1096, 692, 1238, 1154, 707, 1129, 930, 895, 634, 1120, 997, 1102, 418, 235, 74, 526, 305, 1289, 516.

## CPU cost and staging

Linux aarch64 Neoverse N1, four CPUs, Python 3.12.8, locked converter CPU environment outside the checkout, LiteParse 2.26.0, pdfplumber 0.11.11, PDFium binding 5.15.2, ONNX Runtime 1.32.0. Separate serial processes, fresh homes, network isolated with `bwrap --unshare-net`, read-only root, inputs and weights, private scratch. Timings are single observations, not end-to-end conversion times.

| Model | Timed calls | Load s | Calls s | s/region | s/page | Peak process MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Lynx FP32 | 86 on 59 pages | 0.83 | 92.60 | 1.077 | 1.569 | 360 |
| PP-DocLayoutV3 | 70 pages | 3.10 | 299.57 | — | 4.280 | 863 |
| SLANet-plus | 86 on 59 pages | 0.89 | 20.09 | 0.234 | 0.341 | 232 |

Calls use pre-rendered images, excluding load, first pass and validation. The union includes the [#58 P1.1 sample and P1.4 subset](https://github.com/legout/knowflake/issues/58#issuecomment-7961801454), counting overlaps once:

- P1.1: 50 pages, 33 with 59 disputed crops. Lynx 62.09 s, 0 passes with agreement and 3 without; SLANet 16.02 s, none either way. Layout 211.56 s, 0 permutations on 7 order conflicts.
- P1.4: 7 pages, 4 with 10 disputed crops. Lynx 10.19 s and SLANet 2.14 s, no passes; layout 26.53 s, 0 permutations on 3 conflicts. **Prior measurement**, not comparable inference: Docling Accurate 83.51 s for the 7 reviews, of which TableFormer 56.65 s; only p32 validated under the old review rule. It split a parent on pp1257 and 1270. [Prior staging and hashes](https://github.com/legout/knowflake/issues/51#issuecomment-7950192871); no new TableFormer run or proposer score.
- M03 extension: **815/815**, no failed pages, 1,403 Lynx calls, 1,388 grids at least 2 × 2. 530 predicted a merge, 572 had a centre-assignment empty, 205 both. Calls totalled **1,099.68 s** (0.784 per crop, 1.349 per page). The bounded sweep took **1,324.67 s wall**, 718 MiB peak, including page work and checks but reusing 74 earlier calls (80.96 s) and saved evidence. Do not add these times together.

**Publisher licence claims**, checked against the three PyPI wheels' Apache-2.0 licence files and the publishers' model listings: [Lynx code](https://pypi.org/project/lynxtsr/0.2.0/) and [weights](https://huggingface.co/Torvexlabs/lynxtsr/tree/9a985514171f39415ec3fbc7f21082254da95d97), [RapidLayout code](https://pypi.org/project/rapid-layout/1.2.1/) and [weights](https://www.modelscope.cn/models/RapidAI/RapidLayout), [RapidTable code](https://pypi.org/project/rapid-table/3.0.2/) and [weights](https://www.modelscope.cn/models/RapidAI/RapidTable). All three ran offline on aarch64 with explicit local ONNX paths. Installed wheels without dependency resolution, reusing headless OpenCV; no Hub client needed. RapidTable needed its empty model directory created before mounting read-only. No pickle, remote code or model account.

| ONNX artifact and publisher revision | Bytes | SHA-256, matched to package pins |
| --- | ---: | --- |
| Lynx splitter, `9a985514171f39415ec3fbc7f21082254da95d97` | 43,789,130 | `49fce9ac7aed286352c6590e5e3fd954039b309ada764f92d6a0c49566402198` |
| Lynx merger, same revision | 4,194,299 | `f1e88cd6255c7083ce0a49fbd0210949686a0be921984e21e5507d9b114103bb` |
| PP-DocLayoutV3, `v1.2.0` | 130,502,330 | `250dbad1dfb9e4983fab75e1bf5085cd56ec3f41d5c7d0f8623ec74856e7aa67` |
| SLANet-plus, `v2.0.0` | 7,758,305 | `d57a942af6a2f57d6a4a0372573c696a2379bf5857c45e2ac69993f3b334514b` |

[Previously recorded licences](2026-12-26-long-pdf-pipelines-on-cpu.md): Docling code MIT, TableFormer weights CDLA-Permissive-2.0 and Apache-2.0. `lineless_table_rec` code Apache-2.0, weight licence unclear; OCRia-nano weights modified OpenRAIL-M with commercial and competition restrictions. Neither was staged. No full order sweep, second model sweep, semantic transcription audit, OCR, suites or publication workflows. The measured failures are enough to reject this proposed proof, not to rank general-purpose parsers.
