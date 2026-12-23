# Do LiteParse or Xberg handle the grid cases better?

2026-12-19 · Offline probe, not a dependency decision. Compared PR #34 at `2448be5` with LiteParse 2.26.0 and Xberg 1.5.5. Generated 510 one-page PDFs locally using the synthetic layout fixture. Both extractors ran in separate network-isolated Bubblewrap environments with read-only inputs, Markdown output, OCR disabled and no optional model supplied. Checked LiteParse complexity (ruled table count), blocks and Markdown; Xberg result tables, cells and Markdown. Knowflake only reports candidate regions, not cells. No production edits.

## What was measured

- Recreated all 432 unlabelled grids in the [precision sweep](2026-12-19-grid-precision.md). Neither extractor emitted a table on any of them. LiteParse reported zero ruled tables as well. Neither detected an additional empty 4-row, 3-column grid. These are geometry stress tests, not evidence that the tools failed to extract meaningful data. Neither output answers whether two particular strokes touch.
- Six controls: direct, mixed, cancellation and small outer gap with text, plus the empty and borderless versions. All three tools flagged the four populated ruled cases. The borderless control retained the words in both extractors but produced no table in either; Knowflake reported no grid.
- Added 72 populated variants. Use the same eight scales and three endpoints X as the precision sweep. Five horizontal hairlines at y = 40, 70, 100, 130, 160 start at X − 1000 and end at X before scaling and translation to a right edge of 100 or 120. Direct verticals at 10, 40 and 70, plus (a) a touching vertical at 100, (b) a vertical at 100.1, or (c) a transformed and direct duplicate at 120. Unlike the minimal grids, the inner verticals suffice for a candidate. Helvetica 8, x = 12, 42, 72; baselines 140, 110, 80, 50. One template, not 72 independent document designs.

Expected cells, including signs and leading zeroes:

| Item | Min | Max |
| --- | --- | --- |
| Blue | 001 | 12 |
| Green | -5 | 20 |
| Red | 0 | +8 |

All three reported a table or candidate in all 72 variants. This does **not** verify the outer edge, distinct rule counts or bounding box. Xberg returned exactly the expected four rows of three strings in all 72. LiteParse Markdown retained all three data rows but placed `Item Min Max` above a table with a blank first row in all 72. The structured API likewise separated the paragraph from a table with no header field and blank first-row cells. The four populated controls showed the same Markdown difference.

## Real-document cross-check and limits

Reused the [pilot](2026-12-19-conversion-pilot.md) outputs for the same four-page M03 extract, not the full manual. In table 1-1, LiteParse combined dimensions with CPU headings and put 150 kB and 4 MB together for CPU 1214C; Xberg kept the CPU heading and the work-memory and load-memory rows separate. In table 1-2, LiteParse combined code and data block values; Xberg separated those rows but still split the size label and detached group labels. This is a comparison of output structure, not an independent full-page accuracy score.

**Verdict:** Xberg is the stronger cell-extraction candidate on these examples. No evidence that it is a better raw-geometry oracle. Evaluate it on independent multi-level headers, merged cells, spans across pages, units and negative controls before selecting a backend. Do not make a ruled grid a prerequisite for table extraction; do not treat a grid as verified cells. No runtime dependency proposed here.
