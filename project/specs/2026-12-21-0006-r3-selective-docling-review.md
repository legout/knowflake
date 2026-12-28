# 0006 · R3 — Request only usable Docling opinions

> **Replaced 2026-12-26:** [R6](./2026-12-26-0006-r6-no-second-opinion.md) removes the second opinion. This revision is history.

> **Status 2026-12-23:** Implemented in [#59](https://github.com/legout/knowflake/issues/59) and merged in [#69](https://github.com/legout/knowflake/pull/69). “No execution grant” below is history; final acceptance [#51](https://github.com/legout/knowflake/issues/51) is paused.

**R3 · Owner-approved for planning · 2026-12-22.** Following [#58 Phase 1](https://github.com/legout/knowflake/issues/58#issuecomment-7961801454), the owner selected “R3 zur Planung freigeben”, including the page-wide exclusion and the version-1 report semantics below. This amends [R1](./2026-12-21-0006-cpu-pdf-conversion.md) C3, the affected C4–C5 outcomes and acceptance examples 2 and 4. [R2](./2026-12-21-0006-r2-page-only-conversion.md) and all other guarantees remain binding. No execution grant.

## Why

The converter can validate a proposed order of positioned native text. It cannot use that opinion to establish a disputed cell/header association or choose between conflicting OCR and native values. Today either conflict rules out using the **whole page's** opinion, even when the page also has an ordering problem.

In the table-heavy sample, 30 such pages consumed 450.86 of 583.18 seconds of M03 review. None lost an otherwise valid answer to this rule. Across both inputs only one of 45 opinions validated. These are sample observations, not a document-wide saving or a reason to drop review of other pages.

## C3a · Decide once per physical page

Keep the existing first pass, its checks, thresholds and reason attribution. Apply the following to the reasons that pass would report, **before** consulting Docling. A reason describes a first-pass finding, not proof that a model ran. Use the first matching row.

| First-pass reasons | Docling for this page | `second_pass` in a published report |
| --- | --- | --- |
| Contains `table_structure_unresolved` or `ocr_value_conflict`, alone, together or with any other reason | No call; the page-wide opinion cannot be used | `not_needed` with nonempty reasons; always `partial` |
| Otherwise contains `page_unaccounted` or `reading_order_conflict` | Exactly one targeted call with the existing local layout and Accurate table models | `resolved` only for a validated opinion, otherwise `unresolved` for a returned but inconclusive opinion |
| No reasons | No call | `not_needed` with empty reasons; existing coverage rules decide status |

A table dispute includes a block crossing a verified table boundary. An OCR conflict means disagreement at the same location, not the mere presence of OCR. A verified table, an image, a drawing or a column count alone is not a reason to bypass required review. Do not predict rejection from page type, past success rates or the expected cost. In particular, keep reviewing a missing first-pass page or an unaccounted body block when neither exclusion applies.

The exclusion wins even over an independent order conflict: the current product cannot splice a text-only opinion into part of a disputed page. Keep all reasons already reported, sorted and unique. Do not manufacture a second body reason for a table dispute that already accounts for the failed body check. Do not skip other pages or suppress an otherwise required review because of an earlier exclusion.

## C3b · Model access and failure

An excluded page must not initialize Docling, inspect its weights or request a prediction, even when another page already loaded the models. With the CPU extra installed, a document with only excluded and ordinary pages needs no Docling weights. Missing or unusable weights are **not** a way to select this path.

For a required opinion keep lazy loading, reuse and the existing failure rules: unavailable required weights → `docling_unavailable`; no result from a required call → `docling_failed`. Neither is a published `partial` result. Keep C2 package requirements, required OCR failures, no network attempts, and C6 atomic publication and retry. A later fatal error still prevents publication of every earlier page.

## C4–C5 · Retain the gap, not a claim of review

On an excluded page produce the same reading copy, mapping, assets and coverage as the existing unresolved fallback after a returned opinion. Keep available native text in native order, distinguish OCR evidence, preserve both conflicting readings and retain the visible uncertainty notices. Record `structure_unresolved` and, as applicable, `table_unresolved` and/or `ocr_native_conflict`. Make no table, CSV or row claim on that page. Other pages can still contribute independently verified tables. Preserve final UTF-8 ranges, page identity and authorized figure references. Core sees a `partial` page even without `report.json`; the capture does not silently become preferred.

Keep `pdf_conversion` schema version 1 and its three outcome values. The new combination is `second_pass: "not_needed"` **with reasons**. It means “not requested because the opinion cannot settle this page”, not “no gap”. Empty reasons still distinguish an ordinary non-review. Record `docling` in a page's `engines` only for an actual returned review, and in the document engine list only if used on at least one page. Count reviews from `resolved` and `unresolved`, not from nonempty reasons. Older reports remain historical observations; never reinterpret an old `unresolved` as skipped. Document this distinction for consumers that counted reasons as calls. No Core schema, Python signature, CLI flag or error-code change.

## Independent acceptance

1. **R3-A · Table (replaces the disputed part of R1 example 2).** Withhold Docling weights. Convert an independently authored clear grid followed by a missing-parent grid. The first retains the exact cells and CSV locations. The second reports `table_structure_unresolved`, `not_needed`, no Docling engine and a visible gap, with no row claims. Observe zero model accesses/calls. With usable source content the folder is published, Python, CLI JSON and the persisted report agree on `partial` (CLI exit 1), and moved-folder Core intake retains the gap. A drawing alone still makes no table.
2. **R3-B · OCR and mixed reasons.** Compare coincident matching and disagreeing readings of an authored value. Matching text is not duplicated. For disagreement keep both readings labeled, `ocr_value_conflict` and the gap without a review. Repeat with an additional body-order conflict and with both exclusion reasons: preserve the reported reasons and notices, still zero calls on each affected page. A scan still requires OCR; withholding required OCR models remains fatal.
3. **R3-C · Positive control and reuse.** In one document place a reviewable order conflict, an excluded page and a reviewable missing first-pass result. Observe one call on each outer page and none on the middle page, even with warm models. A supported order retains exact native ranges; a returned inconclusive opinion reports `unresolved` and a gap. Only the two reviewed pages list Docling. Check the readings and order against the authored reference, not merely agreement between engines.
4. **R3-D · Late failure (replaces the model trigger in R1 example 4).** Put an excluded table before a late, independently established reading-order conflict with neither exclusion. With weights absent the late page, not the table, causes `docling_unavailable`; no destination or network attempt. Restore weights, retry the same path and observe a real targeted call on the late page only. The table still makes the result `partial`. A required call returning no result instead yields `docling_failed` with no destination. Keep the interrupted-write and existing-destination checks.

## Decision and handoff

**Alternatives considered.** Keeping R1 preserves the mandatory model check but pays for unusable opinions. Reviewing parts of mixed pages would need a separate contract for combining and validating evidence. A new outcome value would be more explicit but would expand the existing enum for readers.

This revision does not change model choice, batch size, parallelism, OCR, line handling, table eligibility or the M03 gate. It makes no throughput promise. Before execution, reconcile [Plan 0006](../plans/2026-12-21-0006-cpu-pdf-conversion.md) steps 3–7 and #44/#51 with the approved revision. The old late-table failure proves R1 only, not R3-D. Keep R1 example 6 and the pending full-document decision separate.

Planning contract v1, installed revision unknown. Existing [vocabulary](../../CONTEXT.md) and [ADR 0004](../adr/0004-independent-packages-in-one-uv-workspace.md) suffice: this is converter routing and reporting, not a new evidence identity or package boundary. Approval of this revision does not authorize implementation, integration, a full M03 run or release.
