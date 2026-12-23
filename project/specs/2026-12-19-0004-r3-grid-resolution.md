# 0004 · R3 — report line hints, not reconstructed tables

**R3 approved by the owner on 2026-12-20, including interface, acceptance changes and factory continuation.** This replaces the unapproved numerical error propagation draft. [R2](./2026-12-19-0004-pdf-structure-and-layout.md) still governs all unchanged behaviour. No change to existing inspection or stored bundles.

## Why

In the [real-table comparison](../research/2026-12-19-real-table-comparison.md), 24 of 37 positive pages had no connected candidate. At least one fast extractor retained the reference association on 19 of those 24. Extending contacts by up to 0.1 units recovered no additional page. Conversely, [different source coordinates can yield the same measured position](../research/2026-12-19-grid-precision.md). A connected grid is neither necessary nor sufficient for a usable table.

## L1–L3 · Report change

Keep page geometry, text, images, widgets, coverage and nested inspection unchanged. Replace the unreleased `table_candidate` region and its horizontal/vertical position counts with a separate page array `rule_hints`. A line may have zero area, so it is not an L2 region. Example for one horizontal and one vertical hint:

```json
{
  "rule_hints": [
    {"axis": "horizontal", "position": 120, "start": 10, "end": 180},
    {"axis": "vertical", "position": 40, "start": 20, "end": 150}
  ]
}
```

Use the same unrotated coordinates and effective page limits as L2. For horizontal hints, position is y and the interval is x; reverse these roles for vertical hints. Sort horizontal before vertical, then by position, start and end. Use finite numbers and positive interval length. The plain summary counts pages with at least one hint, not tables. No change to the version of the not-yet-released analysis report.

Keep R2’s thin-path heuristic as a filter on **measured** bounds: thickness at most 2 units; minimum clipped length 8% of page width or 3% of page height respectively. Use the longer axis (horizontal on a tie), take the centre of the transverse bounds, skip centres outside the page and clip the interval. Use ordinary comparisons on observed values, without further rounding or a tolerance. For example, 15.9999988 does not meet a measured threshold of 16. This is not a claim about the original decimal in the PDF. Keep the existing unpadded hairline and form-transform handling.

Emit one hint per qualifying path placement. Repeated placements can produce repeated hints; these are not counts of distinct lines. Do not infer intersections, connectivity, coincident positions, grid boundaries, cells or reading order. Never require hints to attempt table extraction. Never infer a table from a drawing, or absence of a table from an empty list. No error propagation model, parser selection or new dependency.

## L4–L5 · Unchanged headings and explicit gaps

L4 stays unchanged. A failed path measurement still means `rules_incomplete` with existing partial propagation. Preserve successfully measured siblings. An empty array with this issue means no usable hints were collected, not that no paths exist. For failed or unavailable geometry return an empty array alongside the existing failure indicators. A near-threshold measurement alone is not a failure. Do not alter unrelated coverage or strict inspection counts.

## Acceptance and handoff

- **Step 1 / A2, A3, A6:** an independent tester first changes only superseded grid expectations. For a known 4-by-2 drawing, verify all six clipped hints, coordinates, order and axes, not a table count. Check disconnected paths, duplicates, fractional transforms, scaled hairlines, collinear cubic encoding, measured lengths on either side of the threshold, and the absence of hints for a text-only borderless fixture. A failed path keeps other measured hints and unrelated observations. Preserve all existing image, coverage, widget, R2 page geometry, failure and tiny-placement assertions. Do not weaken those tests to remove a review finding.
- **Builder:** remove grouping and contact comparisons. Leave strict inspection and other region logic alone. Verify the changed contract on the focused layout suite. Review the delta and verify the installed wheel independently. The [open review](https://github.com/legout/knowflake/pull/34#issuecomment-7873461210) concerns claims removed by this proposal, not defects proven fixed in the current PR.
- **Steps 2 and 3 / A1, A3:** describe the hints and limits in the converter README and summary. Check Python/JSON agreement, summary counts and a mixed page with hints, not reconstructed tables. No changes to heading decisions, offline and privacy guarantees, or cost reporting.
- **Later work:** assess row keys, column hierarchy, units, signs and provenance against originals before trusting cells. LiteParse, Xberg and Docling remain candidates only. Their order, fallback policy and integration are not approved.

Planning contract v1, installed revision unknown. Hints are report-local measurements; no new bundle vocabulary or ADR. The owner authorised up to two targeted correction rounds with delta review for the changed R3 functionality.
