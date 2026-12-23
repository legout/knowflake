# 0001 · Source ingest and verifiable citations — implementation plan

> **Status 2026-12-23:** Integrated; [Epic #1](https://github.com/legout/knowflake/issues/1) is closed. “Execution not authorized” below is history.

**Plan R1 · Approved by the owner on 2026-12-17 · Execution not authorized.** The owner accepted [Spec 0001 R4](../specs/2026-12-16-0001-document-ingest.md) for planning on 2026-12-16. The owner's approval covers the eight-step plan and its prerequisites, not their execution. The owner separately approved Foreman configuration and tracker preparation for [Epic #1](https://github.com/legout/knowflake/issues/1). This does not authorize dispatch, implementation, Gate A probes, new dependencies, merges or publication.

## Target and limits

A reader can ingest a supplied manual and reading copy, find a particular occurrence, cite it from a maintained page and recover the same evidence offline after promoting another edition. The CLI and Python API must agree. R4 owns D1–D15, the worked manual and the additional acceptance cases. This plan sequences delivery; it does not define another file format or change those outcomes.

Use the [vocabulary](../../CONTEXT.md), [decision map, ADRs and compatibility review](../handoff.md) and [current API](../../docs/reference/python.md). Start from the existing package and preserve its ordinary captures, heading citations and visibility rules. The unit of delivery is one usable behavior, not a new storage or parser layer.

Stop at supplied inputs. Automatic conversion, a converter-specific adapter, large-manual measurements, cross-bundle discovery, consumer snapshots and optional search engines need separate work. Passing this plan alone does not establish the thousand-page milestone.

## Two prerequisites, not implementation tasks

The owner completed [Gate B (B1–B21)](../specs/2026-12-16-0001-document-ingest.md#gate-b-portable-fields-v1) on 2026-12-17 by reviewing the input, relocated companion and field rules. Gate A has not run. Obtain permission for any execution first. A failed or unavailable check leaves its dependent work blocked; do not silently change the contract.

| Gate | Required evidence | Blocks |
| --- | --- | --- |
| A · Markdown portability (D8) | Use the R4 relative link with its URI title in a synthetic bundle. In each intended reader check file navigation; in an editor also save an unrelated edit and inspect the persisted title. Record the reader and version. Check a stripped-title copy separately against D8. No private vault or public upload is required by this plan. | Step 6 and final acceptance. If a target drops the title, return the encoding decision to the owner rather than choosing an alternative in code. |
| B · Portable fields (D11, D14, D15) | Review one small input and its corresponding stored companion with the owner, using R4's mapping and relocation example. Distinguish supplied fields from generated IDs, final byte ranges and digests. Include the figure, CSV row and known page mapping. Record approved field names and version handling in the owning contract before persisting the new format. | Step 1 and all dependent steps. A native converter report is not an approved schema. |

If either check changes observable behavior, return to specification review and reconcile the affected plan steps before execution.

## Delivery and evidence

**Coordination note · 2026-12-17:** the owner selected a separate [workspace migration](../adr/0004-independent-packages-in-one-uv-workspace.md) before step 1, outside the eight approved steps. File references below are relative to `packages/knowflake/`. Run commands from the workspace root.

Use one sequential owner per step. Integrate in order **1 → 2 → 3 → 4 → 5 → 6 → 7 → 8**. The steps share public entry points, capture files, indexes and tests; no parallel writers are proposed. A step depends on the accepted preceding result as well as any named gate. Do not expose unsupported inputs as successful imports at an intermediate step.

For steps 1–7, include the corresponding CLI and Python behavior, JSON results and failures (D12–D13) with the feature. Keep the rules behind `Bundle`; use `src/knowflake/reader.py` and `cli.py` as shared entry points. Update the matching guides and reference with shipped behavior, not prospective commands. The touch lists below identify additional coordination points, not required new modules.

Before adding checks, inspect existing tests and `src/knowflake/selftest.py`. Use the smallest relevant public check and extend existing coverage for a named gap. For a selected test file the project command is `PATH="$PWD/.venv/bin:$PATH" .venv/bin/python -m unittest discover -s packages/knowflake/tests -p '<test_file.py>'`. Use the actual CLI under that environment for CLI claims. Reuse still-applicable evidence. Do not run deployment workflows for validation.

### 1. Find and resolve one occurrence in supplied text

**High risk · Gate B · D1, D2, D7, D10–D13.** Start with supplied text, an explicit source ID and no original. Read and search the newly stored capture immediately, then resolve a hit by identity. Include portable initialization and read-only legacy behavior. Coordinate `common.py`, `write.py`, `index.py`, `tests/test_reading.py` and `tests/test_writing.py`.

**Accept:** establish the old heading behavior first. Use two “Limits” sections restarting at item 1. The Blue and Green hits resolve to different occurrences with exact supplied text, no invented original and no inherited words in the quote. Repeat with identical list text and distinguish the two IDs. Reopen and rebuild: identities survive. Check the long-prose fallback, a multibyte boundary and unsupported format handling. Legacy ambiguous anchors still fail, and reads never add an ID.

### 2. Archive an original and recover interrupted intake

**High risk · After 1 · D1, D3, D5, D7, D10, D11, D14.** Bind supplied Markdown and page mappings to exact original bytes. Reuse the existing write lock, archive checks and index replacement where applicable. Coordinate `write.py`, `common.py`, `index.py`, `doctor.py` and writing tests.

**Accept:** ingest a mapped PDF with known page pairs, remove the inputs and verify the archived bytes and locations against the source. Contrast copying prohibited, no reading text, an unmapped excerpt, a missing page and a damaged archive. Stop separately after archive copy, capture publication and during index replacement in disposable bundles. Previously good evidence must resolve. Retry under the same source ID: one usable result, no second archive and immediate search. Distinguish extraction warnings from an unfinished write.

### 3. Preserve figures and precise context across relocation

**High risk · After 2 · D2, D3, D5, D7, D11, D14, D15.** Deliver edition A of the worked manual with its local image. Keep section, parent and neighbor context separate from quotations. Coordinate intake, range mapping, search, integrity checks and reading tests.

**Accept:** use the figure and text portions of R4's relocation case, including a quotation after the embed. Check a passage spanning two pages. Remove the input directory, move the bundle and compare the offline image and caption before introducing a second edition. Changing image bytes alone must invalidate verification; supplying the changed figure as new evidence must preserve the earlier capture. Check an interrupted asset copy and an out-of-scope reference: no false success, unrelated file read or automatic fetch. A visual-only value stays unquoted.

### 4. Choose a source without merging independent evidence

**High risk · After 3 · D1, D5, D6, D10–D13.** Add candidate selection and independent creation around the explicit-ID route. Coordinate `write.py`, source records, CLI input handling and the existing equal-bytes and legacy-bundle cases in reading and writing tests.

**Accept:** use the same address for a changed document, cancel and compare persisted state. In JSON mode expect candidates, exit 3 and no prompt or write. Exercise a unique exact repeat, ambiguous matches, a confirmed address move and the R4 retry-versus-new-identity case. Verify distinct source identities can share one archived object. No unauthorized candidate, local secret or private path appears. A legacy ID is assigned only on the authorized intake.

### 5. Select the current edition without altering history

**High risk · After 4 · D2–D4, D6, D7, D10–D13.** Deliver source inspection, generated overviews, promotion and source, capture and history filters. Coordinate `common.py`, `index.py`, `write.py`, `maintenance.py`, reading and bundle checks.

**Accept:** follow R4's A/B selection and correction sequence: current Blue changes from 12 to 15 only on promotion; a corrected A does not replace either saved A or preferred B. Explicitly promote an incomplete capture and confirm the gap remains visible, even after a later complete intake. An interrupted write cannot be promoted. Check that the generated overview links to both editions in an ordinary reader. Rebuild overviews and search without changing preference, creating extra evidence or exposing private hits. Compare plain and JSON search misses.

### 6. Cite a passage from a maintained page

**High risk · After 5 and Gate A · D4, D7, D8, D10–D13.** Carry one identity through link generation, page reads, revision protection, validation, graph impact and diagnostics. Coordinate `common.py`, `maintenance.py`, `graph.py`, `write.py`, `pages.py`, `doctor.py` and their existing page, writing and graph checks. Check legacy repair callers if shared parsing changes.

**Accept:** generate a link from an actual page, read it back, promote B and locate the page through impact on A. Preserve the wording and resolve A. Exercise a stale path, a path now pointing at B, an unknown URI target and a stripped title. Managed revision must detect lost evidence; a plain link cannot recreate the ID. Keep ordinary titles, legacy headings, direct file navigation and access restrictions intact.

### 7. Retrieve and cite a row without flattening its meaning

**High risk · After 6 · D2, D3, D5, D7, D9, D11–D14.** Extend the same intake, asset, passage and search boundaries to inline tables and supplied CSV. Coordinate `index.py`, integrity checks and reading tests. No analytics engine or automatic table extraction.

**Accept:** complete the row part of Gate B's example. Find literal `0012` in two tables, distinguish table, row, location and capture, then alter one CSV and check the failure against that binding. Preserve a table-level locator when row associations are unreliable. No guessed cells or duplicate evidence from generated views.

### 8. Verify the integrated offline citation journey

**High risk · After 7 · Read-only verification of the integrated package, using disposable data.** This is the first point at which a citation stored by one public surface can traverse all the new file types, preference changes, a bundle move and a fresh index through the other surface. Reuse focused results above; do not replay every negative case.

**Accept:** on the identified package, use the actual CLI to ingest the synthetic eight-page manual and the separate mapped-row example from step 7. Use Python to cite both “Limits” occurrences on a maintained page and ingest B under A's source ID. Promote B through the CLI. Remove external inputs, move the bundle, discard only generated views and explicitly rebuild. Reopen in a fresh process. Compare current Blue (15) and saved A (12, PDF 3, printed 1), Green (20, PDF 7, printed 5), the offline figure and mapped row against independently supplied expectations. Verify the old page citation and report the damaged-A result without substituting B. Record any unverified surface as such.

## Handoff boundary

Use only synthetic or redistributable materials. Neither plan approval nor the presence of a factory profile grants permission to create issues or run work. Before any later handoff, confirm the applicable gates, approved source and revision, write scope and validation for the requested steps. Stop on a material contract conflict. No migration of applications, release or publication is part of this plan.
