# Faster text recognition without worse readings — 2026-12-29

**Keep the current reader.** Each detector cap lost or damaged real text. So did skipping orientation and rendering at a lower resolution. The one change worth considering separately is **reuse within one conversion for small, byte-identical inputs**. Expect tens of seconds on the long manual, not the apparent difference between two timed runs.

Research for [#111](https://github.com/legout/knowflake/issues/111), not approval to implement. **Evidence convention:** all observations, counts, judgments and timings below are **measured here** unless marked **earlier** or **extrapolated**. Settings, seeds and page numbers identify the experiment.

## Ranked recommendation

1. **If a small saving is worth a change**, keep the first 64 distinct inputs up to 128 KiB each, keyed by shape and exact BGR bytes. Reuse only the reader result; repeat positioning, native comparison and uncertainty checks for each occurrence. This caps retained pixel payload at 8 MiB, not including results or object overhead. M03 used 4.15 MiB and had 52 hits. Those calls cost 46.92 s wall / 94.24 s CPU; lookup and insertion cost 0.018 / 0.012 s. The same call positions cost 30.64 s **earlier**. **Extrapolated M03 saving: about 31–47 s** at those two loads, about 1–2% of the earlier conversion. Not a confidence interval. Q05 benefits much more; the other two manuals have no eligible repeats.
2. **Leave thread selection alone for latency.** Two threads cut CPU use but did not reliably cut elapsed time. Four explicit threads beat automatic in two subset rounds and lost in one. Identical results here do not prove numerical identity on other inputs or runtimes.
3. **Stop on the accuracy-changing settings.** No combination of failed settings qualifies. Even pages whose status stays the same can lose identifiers. The only combination timed was the fastest full explicit thread setting with bounded reuse; it did not consistently beat the default.

## Full M03 results

Each row is one complete pass over the same 1,128 calls on 613 physical pages. Current means scale 4, minimum detector side 736, orientation on, automatic threads. Each variant changes one setting; scale 3 uses a fresh rendering. Times cover OCR only. **Do not subtract rows to estimate savings.** In particular, bounded reuse avoided less than 47 s of baseline work, not the 979 s gap in wall times. Mean one-minute load was 9.84 for current versus 7.06 for reuse; the largest other process averaged at most 0.21 core in these full M03 runs.

| M03 setting | Wall s | CPU s | Peak MiB | Changed crops / pages¹ | Better / equal / worse² |
| --- | ---: | ---: | ---: | ---: | ---: |
| Current | 2,415 | 5,959 | 1,030 | — | reference |
| ONNX 1 | 3,422 | 3,252 | 1,005 | 0 / 0 | identical |
| ONNX 2 | 2,441 | 3,852 | 1,020 | 0 / 0 | identical |
| ONNX 4 | 2,163 | 5,512 | 1,088 | 0 / 0 | identical |
| Bounded reuse | 1,436 | 4,767 | 1,030 | 0 / 0 | identical |
| Max 960 | 1,251 | 3,519 | 425 | 802 / 489 | 33 / 11 / 21 |
| Max 1216 | 1,246 | 3,602 | 474 | 756 / 459 | 33 / 12 / 20 |
| Max 1600 | 1,317 | 3,793 | 646 | 697 / 419 | 33 / 12 / 20 |
| No orientation | 1,944 | 5,446 | 1,099 | 265 / 207 | 56 / 0 / 9 |
| Scale 3 | 1,695 | 5,022 | 1,015 | 724 / 460 | 38 / 6 / 21 |

¹ Changed **kept text**, not just scores or boxes. ² Same 65 differing crop occurrences per setting, judged against the enlarged print. A single loss fails; improvements do not offset it.

**Earlier:** the [accepted conversion](https://github.com/legout/knowflake/pull/102#issuecomment-8165140260) took 2,773 s wall including 2,162 s of OCR on a shared machine. Its per-call log sums to 2,162.36 s. The [first study](https://github.com/legout/knowflake/issues/58#issuecomment-7961801454) timed 19 M03 reads after startup; its four-thread comparison was for a different engine.

## Where the time went

The current reader spent **1,168.92 s detecting and cutting out lines, 65.38 s orienting them and 1,175.26 s recognizing them** (CPU: 2,765.02 / 165.27 / 3,022.42 s). Reader setup took 2.37 s wall / 1.45 s CPU; lazy model construction added 0.91 / 0.60 s, counted separately from the stages. The other 2.04 / 4.65 s were preprocessing, result handling and timing overhead. The first call alone took 11.27 s after setup; most of that was detection, not load.

| Input pixels | Calls | No lines / none kept | Detection s | Orientation s | Recognition s | Wall / CPU s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| <50,000 | 300 | 27 / 53 | 259.9 | 4.3 | 59.9 | 324.4 / 748.9 |
| 50,000–199,999 | 342 | 27 / 43 | 345.2 | 10.8 | 162.5 | 520.1 / 1,234.4 |
| 200,000–999,999 | 380 | 4 / 7 | 434.8 | 35.8 | 653.7 | 1,125.1 / 2,776.4 |
| ≥1,000,000 | 106 | 0 / 0 | 129.0 | 14.4 | 299.3 | 442.9 / 1,198.2 |

Stage columns are wall time. Row totals include lazy loads, not setup. **58** calls returned no lines (72.32 s); **103** kept nothing (117.44 s, including the 58). No unread-only returns. Pages with no lines from any call: 50, 116, 714, 717, 735, 831, 1190. Post-filter empty pages also include 47, 51, 713, 870, 1205, 1347, 1348. Empty OCR does **not** prove an empty image.

- The detector saw 1,328 megapixels including padding and resize. In the installed [RapidOCR 3.10.1 wheel](https://pypi.org/project/rapidocr/3.10.1/), `main.py` applies global bounds (30–2000) and padding **before** `ch_ppocr_det/utils.py` applies the configured side rule and rounds dimensions to multiples of 32. The default `min 736` enlarges small regions. Switching to `max` also removes that enlargement; it does not just shrink large images. At 960, detection took 203 s and recognition still took 987 s. This qualifies the [earlier resize hypothesis](2026-12-26-long-pdf-pipelines-on-cpu.md#rapidocr-our-use-and-the-ecosystem-around-it).
- Exact unrestricted reuse: 1,060 distinct arrays, 68 later occurrences (only four on the same page), **90.74 s wall / 194.44 s CPU** on hits, 3.76% of OCR wall, versus **72.48 s earlier**. Hashing and checking bytes took 0.66 s wall. Retaining every distinct array cost 1,133 MiB of pixels alone; the separate proof process peaked at 1,236 MiB without models. All repeated results matched. Do not retain all images for this return.
- With figures requested, 1,095 of 2,453 crop copies repeated the same raster slice on that page. The repeated copies took 0.21 s wall / 0.21 s CPU; PNG encoding is separate. There is already one render per page.
- A cheap exact test for one uniform BGR colour cost 0.48 s wall / 0.48 s CPU on all calls, skipped **zero**, hence no differences. **Extrapolated** total with the test: 2,415.36 s wall, 5,959.87 s CPU. No separate full inference pass for a branch never taken; measured subset peak below. No low-contrast or small-area shortcut.

## What changed after filtering

The baseline kept 1,025 blocks / 16,480 lines on 599 pages. Of the 613 pages, 604 were already partial. Page flags: 238 `ocr_uncertain`, 20 `ocr_native_conflict`, 512 `ocr_layout_unresolved`. Counts below are losses / gains relative to the baseline, not net changes. A page may lose a flag on one crop but keep it on another.

| Setting | Blocks / lines kept | Crops turning empty / nonempty | Same text, changed box¹ | Uncertain pages | Layout pages | Any issue changed, pages | Status changed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Max 960 | 1,007 / 16,581 | 35 / 17 | 166 | 65 / 61 | 11 / 12 | 144 | 3 |
| Max 1216 | 1,006 / 16,772 | 35 / 16 | 169 | 63 / 62 | 10 / 13 | 144 | 3 |
| Max 1600 | 1,006 / 16,805 | 35 / 16 | 171 | 51 / 47 | 10 / 13 | 117 | 3 |
| No orientation | 1,024 / 16,577 | 2 / 1 | 0 | 27 / 5 | 0 / 1 | 33 | 0 |
| Scale 3 | 1,011 / 16,296 | 29 / 15 | 316 | 44 / 59 | 4 / 4 | 111 | 0 |

¹ Crop count. Only uncertainty and layout flags changed. **No** native-conflict flag changed at either level. At crop level the uncertain losses/gains were 144/125, 139/124, 130/111, 39/6, 102/123 in table order; layout 19/26, 18/27, 18/27, 0/2, 4/7. Each detector cap changed pages 115 and 121 to partial for layout and 717 for uncertainty. Nothing moved from partial to text. Method changes (mixed → native / reverse) were 9/6, 9/5, 9/5, 1/1, 2/1.

### Print check and failures

Compared ordered retained lines, not raw strings. Of 193 crops differing under all five settings, 65 had at most eight distinct changed line strings across the sequence diffs. Drew 60 of those without replacement (Python seed 111), then checked the other five too: 61 distinct arrays on 58 pages. Inspected enlarged changed regions against the original scale-4 pixels. A lost or corrupted reading or new spurious text counted as worse even if another line improved. A correction without regression counted as better; ties include equally unusable readings. This deliberately selects short, disputed regions. It finds counterexamples, **not** an error rate; the rest were compared mechanically, not graded visually.

**Worse M03 pages** (a page can have multiple judged calls):

- **Max 1216:** 208, 213, 248, 250, 266, 294, 313, 482, 504, 572, 588, 784, 916, 983, 999, 1098, 1392. **960:** same plus 1213. **1600:** same as 1216 except remove 482 and add 908.
- **No orientation:** 255, 266, 313, 321, 588, 909, 912, 983, 1392. Separate numeric spot checks also found losses on 41 and 145.
- **Scale 3:** 209, 213, 216, 231, 248, 250, 255, 266, 359, 485, 504, 573, 588, 909, 912, 983, 999, 1069, 1213.

For example, the detector caps dropped real labels on 588 and 999 and lost an identifier separator on 784. Scale 3 lost a model identifier on 999. Without orientation, a rotated number lost a digit on 41 and vertical labels were corrupted on 145. More lines or fewer warnings would have missed these failures.

## Other documents

Only bounded reuse at default settings advanced. Same capture, filters, page checks and timing units; one pass per row and setting. Times are wall / CPU seconds. “Hits” means bounded hits / all repeated occurrences.

| Input | Calls / pages | No lines / none kept | Hits | Current s | Reuse s | Peak MiB current / reuse |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Q05 | 27 / 9 | 8 / 8 | 21 / 21 | 52.4 / 171.5 | 29.8 / 96.5 | 717 / 715 |
| M05 | 536 / 418 | 12 / 24 | 0 / 15 | 1,268.7 / 4,177.2 | 1,249.4 / 4,146.5 | 968 / 970 |
| M09 | 8 / 5 | 1 / 2 | 0 / 0 | 29.4 / 97.4 | 28.9 / 95.1 | 467 / 465 |

No changed reader tuples, kept text, boxes, issues, methods or page statuses. Current detection / orientation / recognition wall seconds were 28.1 / 1.1 / 21.7 on Q05, 546.0 / 31.7 / 687.8 on M05 and 4.1 / 1.0 / 22.9 on M09. Three small repeated inputs account for 21.76 s of the Q05 baseline. M05 repeats cost 41.70 s but were too large for this rule. Neither no-hit manual supplies evidence of a speedup. No uniform input on any of the three. Did not retest rejected settings here.

## Paired timing and limits

Measured on Linux aarch64, four visible CPUs, CPython 3.12.8, PDFium binding 5.15.2, RapidOCR 3.10.1 and ONNX Runtime 1.32.0 CPU. Locked CPU extra from cache, network namespace isolated, telemetry disabled, read-only checkout and inputs, only the three bundled model files selected by [the reader](../../packages/knowflake-convert/src/knowflake_convert/visual.py). No model substitution. Explicit thread settings changed only intra-op threads; all three sessions reported the requested setting, sequential execution, inter-op automatic. Default reported 0 (automatic), not a proven thread count.

For the repeated comparison, sample 64 of 1,128 call indices without replacement with Python `Random(111)`, sort into document order, use a fresh process per setting and repeat the same sample with settings in table order, reverse order, then table order again. Wall seconds per round; CPU is median seconds, peak is the highest process RSS in MiB across retained rounds. Paired change is the median of the three within-round wall percentages against current, **not** a ratio of medians. Negative is faster.

| Setting | Round 1 | Round 2 | Round 3 | CPU | Peak | Paired change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current | 85.0 | 108.7 | 99.2 | 287 | 586 | — |
| ONNX 1 | 167.1 | 172.5 | 190.4 | 169 | 568 | +92% |
| ONNX 2 | 92.2 | 116.4 | 90.2 | 180 | 585 | +7% |
| ONNX 4 | 79.5 | 123.3 | 81.2 | 267 | 592 | −6% |
| Max 960 | 54.6 | 67.9 | 55.6 | 185 | 328 | −37% |
| Max 1216 | 78.1 | 60.4 | 58.4 | 195 | 399 | −27% |
| Max 1600 | 85.6 | 60.0 | 60.0 | 197 | 460 | −28% |
| No orientation | 158.8 | 277.4 | 78.0 | 348 | 575 | +87% |
| Scale 3 | 198.9 | 125.0 | 82.3 | 314 | 584 | +15% |
| Uniform test | 228.0 | 161.1 | 81.1 | 333 | 592 | +48% |
| Bounded reuse | 233.2 | 213.4 | 80.3 | 399 | 584 | +96% |
| ONNX 4 + bounded reuse | 150.0 | 211.7 | 80.6 | 352 | 591 | +77% |

**Not an idle-host benchmark.** Only one study job ran at a time. Sampled process CPU and system load every 10 s and at run boundaries; compared the largest other process's observed CPU seconds with elapsed seconds. Two reverse-round runs (1216, 1600) and their first repeats exceeded half a core; replaced both with a reverse-order pair against a new 83.2 s baseline. All retained subset runs were below 0.44 core for any one observed competitor. Short processes can escape sampling. One-minute load ranged from 1.95 to 19.64; several small jobs together took substantial CPU. The uniform test, which skipped nothing, is a useful control for the size of that noise. The subset had only one bounded hit. Use the costs of actual duplicate calls to estimate the opportunity, not the paired speed of reuse.

## How to interpret the comparison

At [574342f](https://github.com/legout/knowflake/tree/574342feb31eb2a87685cc7a1815380e28b0489b), captured the arrays passed to `Recognizer.read` by `read_visuals`; recorded physical page, shape, SHA-256, call order and results privately. Verified the M03 source against the accepted export and checked every lossless round trip byte for byte. Timed setup plus calls with monotonic wall and process CPU clocks; separated lazy loads from detection/cropping, classification/rotation and recognition. Excluded PDF rendering, PNG handling, input replay, product filtering and publishing from OCR times. Scale 3 was a PDFium re-render, not a resampled scale-4 crop. Changing the shared render would affect saved figures too.

Replayed results through the real area filters (centre in area, shape checks, 0.5 score threshold, matching native text at that position, conflict and side-by-side checks) and [page conversion](../../packages/knowflake-convert/src/knowflake_convert/conversion.py) with images accounted for and asset writes omitted. On all M03 OCR pages, baseline escaped OCR text, boxes, issues, method and status matched the accepted export. Equal reader tuples (including scores, coordinates and unread flag) at the same positions reuse that comparison. For different results the reference is the printed crop, **not** the accepted OCR. This respects the distinction between observation and verification in [Spec 0006 C3–C5](../specs/2026-12-21-0006-cpu-pdf-conversion.md#c3--first-pass-and-escalation) as amended by [R6](../specs/2026-12-26-0006-r6-no-second-opinion.md).

No end-to-end speed claim, new export, full-corpus run, other platform, replacement model, product test suite or deployment. A future change still needs owner approval and must preserve occurrence-specific evidence and truthful engine reporting.
