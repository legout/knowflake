# PDF analysis on the inspection corpus — 2026-12-20

**Question:** What does the shipped-to-main analysis add before native extraction? This is a local evaluation, not a release, a new parser policy or approval to implement extraction.

## Method

Used the [integrated verification](https://github.com/legout/knowflake/issues/33#issuecomment-7884090070) wheel at `4504d48fae3624da0647c23a07c0ca577b1758ff` (wheel SHA-256 `3190a5f0cd98df032a4bdb3c1c3653d6ccbe428136e304f5e9734c9d83b61da4`). Installed converter sources matched the checkout. Linux aarch64, Python 3.12.8, pypdfium2 5.15.2. Reused the complete M03 result and measurement from that gate. For the other 54 files, ran installed `knowflake-convert analyze FILE --json` serially in fresh processes under Bubblewrap with a separate network namespace and read-only input. All 55 digests matched the [corpus](2026-12-19-conversion-corpus-and-tools.md) snapshot and prior [inspection](2026-12-19-pdf-inspection-evaluation.md) records. No downloads, OCR or external inference. Reports, source material and renders stay local.

54 `ok`, F03 `password_required` (exit 1). All 11,584 physical pages in order, all analyzed. For every readable file the full nested inspection object equalled the previous standalone result at `69f3509`. Checked candidate ordering, distinct references, unresolved reasons and destination pages, page bounds of candidate and region boxes, line hint order/bounds, and coverage inequalities. These consistency checks do not prove semantic correctness. No rotated pages in this sample.

## What the heading evidence adds

| Group | PDFs | Pages | Bookmarks | Strict | Additional candidates | Of which no conflict |
|---|---:|---:|---:|---:|---:|---:|
| Siemens M01–03 | 3 | 4,598 | 2,579 | 1,330 | 1,164 | 80 |
| LinuxCNC M04–08 | 5 | 3,814 | 5,872 | 1 | 5,756 | 5,746 |
| Mitsubishi M09–16 | 8 | 1,584 | 1,805 | 1,404 | 43 | 2 |
| B | 7 | 582 | 629 | 45 | 5 | 0 |
| L | 3 | 834 | 159 | 98 | 0 | 0 |
| Q | 10 | 132 | 20 | 0 | 0 | 0 |
| F, P, T (readable) | 18 | 40 | 0 | 0 | 0 | 0 |
| **Total** | **54** | **11,584** | **11,064** | **2,878** | **6,968** | **5,828** |

The strict rate remains 26.0%. Counting candidates as observations alongside strict matches covers 9,846/11,064 (89.0%); 1,218 have neither. This is **not accuracy**. Candidates span 3,681 pages in 15 documents. Four documents gained evidence where strict matching had none (M04, M05, M07, M08). M11, M12 and Q03 still have no supported or candidate entry across 72 bookmarks. Another 31 files (943 pages) had no reported bookmarks at all.

All 5,756 printed-prefix candidates came from LinuxCNC; the other 1,212 were exact text matches. 86 involved two lines (three printed-prefix, 83 exact). 5,743 retained strict `text_mismatch` and 1,225 `ambiguous`. By document and outline index, 6,965 overlap the [exploratory probe](2026-12-19-heading-and-layout-probes.md), 235 probe candidates were not returned (including all 45 wider-window cases), and three are new, all M16. The probe was not ground truth.

- 1,140 candidates had conflicts: 1,114 additional lines only, 25 additional lines and parent conflict, one parent conflict only. No repeated-margin or unchecked-margin flags observed. Parent checks: 6,272 agree, 670 unknown, 26 conflict. 5,343 had both agreement and no conflict, 5,273 of those in LinuxCNC. Neither filter establishes section ownership.
- All 26 parent conflicts were in M16 with whitespace between parts of a decimal number. At page 14, outline 23, the visible heading starts `5. 3. 2`; the exact title matches, but the recorded number is `5`. Similarly page 4, outline 6, `1. 1` yields `1`. A real heading can therefore have a misleading hierarchy signal. Do not silently normalize arbitrary digits or treat the conflict as proof of a wrong destination.
- M03 alone: 426 strict and 381 candidates out of 836, all candidates previously ambiguous; 352 have additional lines. On page 406 the next paragraph starts close to a real heading. A blanket rejection of extra lines would discard useful evidence.

Visual checks used local PDFium renders, not an independent engine. Inspected 26 distinct candidate crops: one seeded draw per available conflict/no-conflict stratum in M01–08 (Python seed 44, sorted files and outline order), all three two-line printed-prefix cases, B01/B04/B12/M09/M15 candidates and M16 entries 6, 23 and 25. Each box landed on a visible heading-like label, including the three M16 numbering counterexamples. B12 pages 11 and 35 illustrate adjacent columns: locating the label does not assign nearby text to it. Targeted sample, related editions, no estimate of precision or recall.

## Regions and limits

1,061,417 regions: 1,002,427 text (11,507 pages), 58,854 image (3,788 pages), 136 widgets (four pages, counts agree with inspection). 3,733 pages had both text and images; 500 had positive rectangle overlap. 291,048 line hints on 10,770 pages (93.0%): presence alone is not selective enough to identify tables.

Compared overlays on B01 pp. 4/100, B03 pp. 21/71, L11 pp. 70/311, Q05 p. 8, Q08 p. 3, Q06 p. 1, M03 p. 1258, F07 p. 1 and M12 p. 1. Text boxes followed visible placement but frequently split tables into small fragments. Q05 combines a large raster form with native text; Q08 presents one scan as 33 image strips; Q06 has 66 field boxes. A page object is not a paragraph, figure or logical field group.

Seven pages had fewer image regions than inspected objects; five had no image region despite an object. In the three checked cases B01 p. 4 and B03 pp. 21/71 the missing object lay left of the effective page. B01 p. 100 and L11 p. 70 had nonzero native character counts but no text region; both rendered without visible text and bounded text was empty after stripping. Do not infer dropped visible content from counts alone. The remaining four image differences were not individually diagnosed.

## Cost and implications

Readable PDFs only, including JSON serialization. Aggregate wall time **357.37 s** (median 0.994 s per file; slowest M01 43.86 s), versus 92.13 s for earlier inspection. Peak observed CLI RSS 1,124,416 KiB on M01 (~1.07 GiB); measured via `wait4`, except M03 via in-namespace `time`. Small-process RSS can include inherited high-water marks. JSON totaled 189,787,970 bytes versus 3,335,806 bytes for inspection (~57×). Largest report: L11, 22,806,588 bytes for 356 pages without bookmarks. M03: 42.77 s, 1,059,344 KiB, 19,858,921 bytes. Different runs, single observations, not a controlled benchmark or universal latency bound.

For native extraction, preserve separate evidence for visible text, reading order and section membership. Include documents without usable outlines, spaced numbering, adjacent columns, split scans and mixed forms in the reference set. Keep analysis opt-in; avoid requiring a full serialized report per extraction. Test resource use on concurrent workloads before assuming parallelism is affordable. These are design inputs, not implementation decisions.
