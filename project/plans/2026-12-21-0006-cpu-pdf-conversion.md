# 0006 · Local CPU PDF conversion — implementation plan

> **Status 2026-12-31:** [#104](https://github.com/legout/knowflake/issues/104) implements the notice for characters without a reliable Unicode mapping ([Spec 0006 amendment of 2026-12-31](../specs/2026-12-21-0006-cpu-pdf-conversion.md)). It is merged as [PR #136](https://github.com/legout/knowflake/pull/136) (`main` at `d6159450046489e0bd9db1dbf8ad92d305de9b4d`) and closed. `knowflake-convert` 0.2.1 with it is prepared in [#137](https://github.com/legout/knowflake/issues/137), not published. [#44](https://github.com/legout/knowflake/issues/44) is closed. [#58](https://github.com/legout/knowflake/issues/58) is open and not authorized.

> **Status 2026-12-30:** Step 6h ([#117](https://github.com/legout/knowflake/issues/117), [Spec R8](../specs/2026-12-30-0006-r8-attachments.md)) is merged as [PR #127](https://github.com/legout/knowflake/pull/127) (`7be242280d386f5c6566ea05f390f7c6bed0b1a1`), its installed check accepted. The notice wording [#129](https://github.com/legout/knowflake/issues/129) is merged as [PR #130](https://github.com/legout/knowflake/pull/130) (`main` at `85f391c8354a8a90df14a64c0faf49af3dcd86ca`). `knowflake-convert` 0.2.0 with both released 2026-12-30 ([#131](https://github.com/legout/knowflake/issues/131)). The measurement [#128](https://github.com/legout/knowflake/issues/128) is closed without a change ([PR #133](https://github.com/legout/knowflake/pull/133)).

> **Status 2026-12-30:** `main` at `9180b8947a044952f5ef9fd7dfc3e239a3b32eb9`. Step 6g ([#114](https://github.com/legout/knowflake/issues/114)) merged as [PR #121](https://github.com/legout/knowflake/pull/121). [#110](https://github.com/legout/knowflake/issues/110) and [#111](https://github.com/legout/knowflake/issues/111) are closed without a change. [#120](https://github.com/legout/knowflake/issues/120) is closed: no headings without bookmarks ([PR #123](https://github.com/legout/knowflake/pull/123)). [#118](https://github.com/legout/knowflake/issues/118) is closed: the notice stays, its clearer wording is approved as [#129](https://github.com/legout/knowflake/issues/129) ([PR #122](https://github.com/legout/knowflake/pull/122)). `knowflake-convert` 0.1.1 released 2026-12-30 ([#124](https://github.com/legout/knowflake/issues/124)). [#117](https://github.com/legout/knowflake/issues/117) is covered above. The measurement [#119](https://github.com/legout/knowflake/issues/119) is closed: note merged, R5 unchanged.

> **Status 2026-12-28:** [#92](https://github.com/legout/knowflake/issues/92) (font-character notice) is done. [#97](https://github.com/legout/knowflake/issues/97) merged as [PR #102](https://github.com/legout/knowflake/pull/102); its full M03 run passed (46 min, 1.51 GB peak, 782 headings, 288 tables, 1,376 `partial` pages). [#98](https://github.com/legout/knowflake/issues/98) closed with stop. `knowflake-convert` 0.1.0 released 2026-12-29 ([#106](https://github.com/legout/knowflake/issues/106)). Next, measurements only: [#110](https://github.com/legout/knowflake/issues/110), then [#111](https://github.com/legout/knowflake/issues/111).

> **Status 2026-12-28 (before the merge):** [#97](https://github.com/legout/knowflake/issues/97) implements [Spec R6](../specs/2026-12-26-0006-r6-no-second-opinion.md): the Docling second opinion is removed. Step 3, step 6a and every mention of Docling, its weights or a review below are history. The full M03 run on the merged candidate is still open; merge is the owner's.
>
> **Status 2026-12-26:** Step 6e ([#90](https://github.com/legout/knowflake/issues/90), [#91](https://github.com/legout/knowflake/pull/91)) merged; final acceptance [#51](https://github.com/legout/knowflake/issues/51) accepted on `09edb70`. Open: [#44](https://github.com/legout/knowflake/issues/44) (epic; decisions of 2026-12-26 below), [#58](https://github.com/legout/knowflake/issues/58), [#92](https://github.com/legout/knowflake/issues/92). The owner authorized the converter cleanup on 2026-12-26: [#93](https://github.com/legout/knowflake/issues/93) retire `analyze`, [#94](https://github.com/legout/knowflake/issues/94) simplify conversion, [#95](https://github.com/legout/knowflake/issues/95) harden publication and diagnostics. They are separate issues, not plan steps. The owner decided on 2026-12-26: Spec R6 removes the Docling second opinion ([#97](https://github.com/legout/knowflake/issues/97), after #94), a spike probes table and order proposers for a native-text-proven tier ([#98](https://github.com/legout/knowflake/issues/98); R7 only after the owner reads its note), and #92 gets a visible notice. Phase 2 of #58 waits for #97. No release authorized.
>
> **Status 2026-12-25:** Steps 6c ([#86](https://github.com/legout/knowflake/issues/86), [#87](https://github.com/legout/knowflake/pull/87)) and 6d ([#88](https://github.com/legout/knowflake/issues/88), [#89](https://github.com/legout/knowflake/pull/89)) are merged. Step 6e ([#90](https://github.com/legout/knowflake/issues/90)) implements the approved [Spec R5](../specs/2026-12-25-0006-r5-tables-on-their-own.md). Step 7 must be repeated after 6e; [#51](https://github.com/legout/knowflake/issues/51) and [#44](https://github.com/legout/knowflake/issues/44) stay open.
>
> **Status 2026-12-24 (history):** Final acceptance [#51](https://github.com/legout/knowflake/issues/51) rejected the integrated result because M03 had no headings. Step 6b ([#84](https://github.com/legout/knowflake/issues/84)) is merged in [#85](https://github.com/legout/knowflake/pull/85) at `4ab759d`. Step 6c ([#86](https://github.com/legout/knowflake/issues/86)) implements the approved [Spec R4](../specs/2026-12-24-0006-r4-confirmed-headings.md). Step 7 must be repeated after 6c; #51 and [#44](https://github.com/legout/knowflake/issues/44) stay open.
>
> **Status 2026-12-23 (history):** Steps 1–6 and 6a are integrated ([#52](https://github.com/legout/knowflake/pull/52)–[#57](https://github.com/legout/knowflake/pull/57), [#69](https://github.com/legout/knowflake/pull/69)). Final acceptance [#51](https://github.com/legout/knowflake/issues/51) is paused by the owner; [#44](https://github.com/legout/knowflake/issues/44) and [#58](https://github.com/legout/knowflake/issues/58) are open. The status paragraphs below are history.

**Current status · 2026-12-22.** [Spec R3](../specs/2026-12-21-0006-r3-selective-docling-review.md) approved for planning (“R3 zur Planung freigeben”); [Owner approved the plan amendment and step 6a through a reviewed PR](https://github.com/legout/knowflake/issues/58#issuecomment-7964018277) (“ja.freigabe”). Steps 1–6 shipped to main through [#57](https://github.com/legout/knowflake/pull/57) at `04b59a1e7505dbceecc15498f34ecab92127b3ea` under R1/R2. Do not reopen them. Step 6a below implements the delta to steps 3–6 in one PR; step 7 ([#51](https://github.com/legout/knowflake/issues/51)) remains paused. Earlier grants below are historical. Stop before merge; no step 7 execution, full M03 run or release is authorized.

**Step 4 update · 2026-12-21.** Step 3 merged in #54. The [owner authorized continuing with the next issues](https://github.com/legout/knowflake/issues/44#issuecomment-7926528753). Run #48–#51 in dependency order, starting with tables and CSV. R2 remains in effect. Stop for separate owner approval before each merge. No release authorization.

**Step 3 update · 2026-12-21.** Step 2 merged in #53. The [owner authorized #47](https://github.com/legout/knowflake/issues/47#issuecomment-7921202631) through independent tests, implementation, review and offline verification. R2 remains in effect. Stop before merge; steps 4–7 are not authorized.

**Step 2 update · 2026-12-21.** Step 1 merged in #52. The owner approved [Spec R2](../specs/2026-12-21-0006-r2-page-only-conversion.md) and continuation of #46 through corrections, review and independent verification (“ja. freigabe”). Stop before merging #53. Steps 3–7 remain paused.

**Initial Plan R1 authorization · 2026-12-21.** The owner selected “Start bis zur ersten PR”: create the epic and seven issues and run step 1 sequentially on Orca through testing, implementation, review and verification. Stop for owner approval before any merge. No blanket execution or merge grant for subsequent steps. The owner approved [Spec 0006 R1](../specs/2026-12-21-0006-cpu-pdf-conversion.md) for planning (“R1 freigeben”), including C1–C6 and independent acceptance 1–6. The owner selected the converter-only `cpu` extra conditional on compatibility and licence checks, the portable folder and a fatal missing required Docling model. This plan does not authorize publication of weights, a package release or Core changes.

Planning contract v1, installed revision unknown. Existing [vocabulary](../../CONTEXT.md#document-extraction) and [ADR 0004](../adr/0004-independent-packages-in-one-uv-workspace.md) apply; no new evidence identity, migration, stored companion or additional ADR. Carry the approved source into the epic so isolated workers can read it without unrelated working tree changes. Return incompatible constraints, additional direct dependencies or a material interface change to the owner.

| Step | Outcome | Lane | Depends on | Acceptance |
| --- | --- | --- | --- | --- |
| 1 | Install the CPU extra independently and stage models offline | Deep | — | C2, 1 |
| 2 | Produce a portable digital reading copy from one snapshot | Deep | 1 | C1–C6, 1, 3, 5 |
| 3 | Resolve disputed structure with selective Docling review | Deep | 2 | C2–C4, C6, 3–4 |
| 4 | Preserve and locate reliable tables without inventing rows | Deep | 3 | C3–C5, 2, 5 |
| 5 | Recover visual content and preserve explicitly requested images | Deep | 4 | C2–C6, 3–5 |
| 6 | Expose conversion through Python and CLI with safe publication | Deep | 5 | C1, C5–C6, 1, 4–5 |
| 6a | Skip unusable opinions without hiding the gap | Deep | 6 | R3-A–D, C3–C6 |
| 6b | Accept first-pass pages past the parser cap, with line-end hyphens and textless drawings | Deep | 6a | C2–C4 |
| 6c | Keep confirmed headings when the page layout is unresolved | Deep | 6b | R4-A–F, C4 |
| 6d | Use drawn tables on real page sizes and release decoded pages | Deep | 6c | C3–C4 |
| 6e | Keep each table that is clear on its own | Deep | 6d | R5-A–F, C4 |
| 6f | Remove the second opinion ([#97](https://github.com/legout/knowflake/issues/97)) | Deep | 6e | R6 |
| 6g | Show raised digits as raised ([#114](https://github.com/legout/knowflake/issues/114)) | Deep | 6f | R7-A–F |
| 7 | Verify the integrated wheels, Core handoff and long manual | Deep, verifier only | 1–6, 6a–6e | C1–C6, 1–6 as amended by R2/R3/R4/R5 |

One writer at a time. Steps 1–6: independent tester red → builder green → fresh review → installed-wheel verification, one branch and PR each. Start from the accepted integration of the previous step; no public incomplete `convert` mode. Module-level operations in steps 2–5 are real inputs to step 6, not test-only switches or additional public formats. Use existing tests and synthetic fixture builders where they cover the scenario. Recheck only affected behavior; record reviewed and verified SHAs. Paths relative to `packages/knowflake-convert/` unless stated otherwise.

## 1. Install the CPU extra independently and stage models offline

**High risk.** Apply the owner-approved [#45](https://github.com/legout/knowflake/issues/45) C2 addendum: Linux CPU-only `torch` and `torchvision` may be direct requirements of the converter extra, not of the base. Before changing dependencies, check a disposable resolution on Python 3.12 Linux aarch64 against the shared workspace. Identify the exact transitive runtime and model artefacts, licences, required notices, CPU wheels and local staging instructions. Check actual dependencies rather than assuming Docling's ONNX option is CPU-only. No implicit downloads, mutable model aliases as sole provenance, copied weights in Git or PyMuPDF. If unresolved, report and stop before adoption.

Coordinate `pyproject.toml`, repository `uv.lock`, `README.md` and an isolated packaging check. Establish the missing extra on the baseline wheel using a real install/import check, then verify the installed extra can load all five approved additions, RapidOCR with CPU ONNX and Docling with explicitly staged local layout/table weights under OS network isolation. Confirm the separate base install still needs only the approved PDFium runtime, and Core installs without the converter. Inspect wheel metadata and actual import origins, not project-file strings. This step does not implement routing.

## 2. Produce a portable digital reading copy from one snapshot

**High risk.** Coordinate `src/knowflake_convert/conversion.py`, existing `inspection.py`, `analysis.py`, `extraction.py` as needed, and `tests/test_conversion.py`. Convert a simple digital PDF to a reading copy, mapping and report in private working storage through a module boundary. Preserve the native observations, use LiteParse without OCR for structural evidence, and check returned physical identities before associating text. Expose unresolved structure to the next step, never a guess. No public CLI yet.

Use a hand-positioned two-page example with repeated identical values, Unicode, Markdown-like source text, a real heading and misleading margin, plus an independently labelled column transition. Read persisted slices back and compare locations against the source, not engine agreement. Replace the input after the snapshot and exercise missing and duplicate page results and the parser page cap. Apply R2 acceptance 1–4: reject PDFium-reported attachments and failed checks before downstream parsing, permit ordinary literal tokens and unreported catalog-only associations without requesting attachment content, and verify bounded character retention across batches. Document the limitation in the converter README before public exposure. Prove ordinary digital input needs neither model. Reuse 0005 fidelity checks where unchanged. Verify simple intake in a separate environment using the existing Core.

## 3. Resolve disputed structure with selective Docling review

**High risk.** Coordinate conversion and Docling integration under `src/knowflake_convert/` and `tests/test_conversion_review.py`. Connect the C3 triggers and outcomes to the actual page operation, including missing first-pass output and ambiguous reading order. Under R3, first exclude pages whose opinion cannot be used, even when another reason coexists. Preserve supported native evidence. Check provenance and gaps for a returned but inconclusive opinion. No unrequested Docling OCR, enrichment, external services or repeated full-document parsing.

Drive a multi-page fixture with easy pages and a late conflict, using independent expected positions. Observe which pages reach the engine. Withhold the local model and check easy success versus fatal `docling_unavailable`; separately fail a required call and distinguish `docling_failed`. Verify actual offline inference after restoring the model, no model load on easy inputs, and reuse on another disputed page. Use controlled engine responses for specific failure paths, never as the only evidence of successful integration.

## 4. Preserve and locate reliable tables without inventing rows

**High risk.** Coordinate table handling, conversion and mapping under `src/knowflake_convert/` and `tests/test_conversion_tables.py`. Combine positioned native text, LiteParse and selective pdfplumber, applying the R3 exclusion to disputed table structure rather than requesting a text opinion. Verify a known grid and a borderless candidate, literal signed values, leading zeroes, CSV quoting and header scope. Ensure a drawing is not enough. Use a missing parent header, clipped number and fused key to prove that unresolved associations remain visible without CSV or rows. Verify table and 1-based data-row locations through the real Core in a separate disposable environment. No private page excerpts in tests.

## 5. Recover visual content and preserve explicitly requested images

**High risk.** Coordinate OCR, rendering, conversion and mapping under `src/knowflake_convert/` and `tests/test_conversion_visual.py`. Use local RapidOCR with ONNX CPU. Exercise a scanned body below a native running header, a coincident OCR layer, a graphic and repeated images; use an independent known sign and interval. Verify supported content, source boxes and duplication behavior, coincident value conflicts remaining visible without Docling under R3, and missing OCR weights. Check both image modes, visible clipping, working embeds, hashes, byte locations and handling of an entirely unusable input. Verify the real engine separately from controlled conflict cases. Do not copy model downloads into fixtures.

## 6. Expose conversion through Python and CLI with safe publication

**High risk.** Coordinate `src/knowflake_convert/{conversion,__init__,cli}.py`, `tests/test_convert_pdf.py`, `tests/test_convert_cli.py` and `README.md`. Export only the approved interfaces. Document installation, local model provisioning, output sensitivity, partial vs fatal, explicit asset authorization and separate Core intake. Exercise actual CLI processes and the Python API on success, gaps, invalid usage and missing packages. Compare JSON, returned report and persisted bytes with independent expected content. Verify human and error output does not leak paths or text. Use a late reviewable reading-order conflict for missing required Docling weights (R3-D), interrupt output, collide with existing targets and retry. Observe the filesystem before and after each failure; no partial destination or overwritten data. Exercise failed stdout after publication separately.

## 6a. Skip unusable opinions without hiding the gap — approved R3 delta

**First usable version (R3-A).** With the CPU extra installed and Docling weights absent, convert a small authored PDF containing a verified grid followed by a missing-parent grid using `knowflake-convert convert sample.pdf --output reading --json` and a fresh destination. Preview the retained CSV locations on the first page and the second page's visible gap, nonempty reasons, `not_needed` and absent Docling entry. Expect a published `partial` result, exit 1, not a fatal error. Keep source material local.

**High risk, one Deep issue.** Skipping a required check could silently misstate coverage or hide a missing model. Keep the decision, v1 reporting and public documentation together in `src/knowflake_convert/conversion.py` and `README.md`. Preserve the existing first pass and whole-page fallback. No new outcome, model, dependency, option, Core change, parallelization or unrelated performance work.

- **Independent tester → builder.** Adapt only superseded expectations in `tests/test_conversion_tables.py` and `tests/test_conversion_visual.py` (R3-A/B). Demonstrate the old unwanted call on the excluded path, then verify no call, intact values, notices, provenance and no invented rows. Exercise combined reasons and a warm reviewer between two required calls in `tests/test_conversion_review.py` (R3-B/C). Preserve independent positive, inconclusive and failure controls. In `tests/test_convert_pdf.py` and `tests/test_convert_cli.py` keep late failure/retry meaningful with a non-excluded trigger (R3-D). Run the affected behavior files via the focused command below; record red → green for the changed contract.
- **Fresh independent review.** Check precedence, including table disputes found during body validation, actual engine accounting at both levels and fatal vs published partial behavior. Compare against R3-A–D, not the measured frequency of a page type. Stop for owner approval before merge. The installed, cross-package journey belongs to step 7; do not repeat it as a separate pre-merge gate.

## 6b. Accept pages the first pass rejected without cause — merged

[#84](https://github.com/legout/knowflake/issues/84), [#85](https://github.com/legout/knowflake/pull/85), merged at `4ab759d`. LiteParse gets the physical page count as its page limit, PDFium's line-end hyphen (U+0002) is compared and written as a hyphen, and a rule or figure without text no longer rejects its page.

## 6c. Keep confirmed headings when the page layout is unresolved — merged, approved R4 delta

[#86](https://github.com/legout/knowflake/issues/86), [#87](https://github.com/legout/knowflake/pull/87), merged at `6127114`. [Spec R4](../specs/2026-12-24-0006-r4-confirmed-headings.md). Decide each bookmark once from native lines in `src/knowflake_convert/headings.py`; place the result on accepted, resolved, unresolved and excluded pages in `conversion.py`. Independent red tests and builder cases are in `tests/test_convert_pdf.py`. Installed Core intake (R4-E) and the repeated manual run (R4-F) belong to step 7.

## 6d. Use drawn tables on real page sizes and release decoded pages — merged

[#88](https://github.com/legout/knowflake/issues/88), [#89](https://github.com/legout/knowflake/pull/89), merged at `217fe5b`. Drawn-table candidates are used when the two page boxes differ by at most 0.01 points, a page lists `pdfplumber` only where it ran, and each lookup releases the decoded page content.

## 6e. Keep each table that is clear on its own — approved R5 delta

[#90](https://github.com/legout/knowflake/issues/90), [Spec R5](../specs/2026-12-25-0006-r5-tables-on-their-own.md). `src/knowflake_convert/tables.py` verifies every proposed table separately, with the new header rule, and marks those that can stand alone. It also withholds a table that drawn lines show to end between two rows (C4d 5, added after the cell check found one on M10 page 237, owner-confirmed 2026-12-25). `conversion.py` puts them in place of their own text on pages in native order. Independent red tests are in `tests/test_convert_pdf.py`. A cell comparison of at least 100 newly kept tables with the printed pages is a merge condition (R5-F). Installed Core intake (R5-E) belongs to step 7.

## 6f. Remove the second opinion — approved R6 delta

[#97](https://github.com/legout/knowflake/issues/97), [Spec R6](../specs/2026-12-26-0006-r6-no-second-opinion.md). `reads_as` moves to `conversion.py`, `review.py` and its tests go, and the `cpu` extra keeps four engines. A page whose structure cannot be verified is written in native order with its notice, as the fallback already did. The full M03 run without layout or table models, with real OCR, passed on the merged candidate.

## 6g. Show raised digits as raised — approved R7 delta

[#114](https://github.com/legout/knowflake/issues/114), [Spec R7](../specs/2026-12-30-0006-r7-raised-digits.md). `src/knowflake_convert/raised.py` finds the runs from the native character positions; `conversion.py` adds the marks only where a piece is written. Independent red tests are in `tests/test_convert_pdf.py`. The whole-document comparison (R7-C to R7-E) is a merge condition; R7-F is checked on the installed wheels.

## 6h. Convert the pages of a PDF with an attachment — approved R8 delta

[#117](https://github.com/legout/knowflake/issues/117), [Spec R8](../specs/2026-12-30-0006-r8-attachments.md). The preflight in `src/knowflake_convert/conversion.py` counts reported attachments per page instead of refusing; each affected page gets `attachment_omitted`, its notice and `partial` (a failed page stays `failed`); a PDF without any usable page still ends with `no_usable_content`. The preflight also hides each file annotation in the in-memory document, so its icon reaches neither OCR nor images, and `tables.py` drops the engine's log records while pdfplumber reads. Independent red tests are in `tests/test_conversion.py`, `tests/test_convert_pdf.py` and `tests/test_convert_cli.py`. The Core intake of a converted invoice (R8-F) is checked on the installed wheels.

## 7. Verify the integrated wheels, Core handoff and long manual

**High risk, verifier only.** Resume #51 only after 6a is integrated and the owner authorizes verification. The [prior mixed checks](https://github.com/legout/knowflake/issues/51#issuecomment-7952480096) on `04b59a1` establish R1/R2 only; a late disputed table is no longer a valid missing-model control. No branch, edits or PR. Record one integrated SHA, package and model versions and wheel hashes. Stage authorized dependencies before OS-enforced offline execution. Run from outside the checkout with independent non-editable base, CPU and Core installations. Reuse unchanged step evidence; prove the cross-surface behavior that requires the integrated product:

- Drive installed CLI and Python on the authored R3-A control and a mixed document with a scan, non-ASCII text, an excluded table and a later reviewable order conflict (R3-D). Compare returned, CLI and persisted reports. With weights absent distinguish published partial from late fatal refusal without a destination. Restore the weights and retry the **same** mixed input and destination. Observe a real targeted call only where required, no network attempts, and intact gaps. Reuse 6a evidence for controlled mixed reasons and failure injection.
- Move the export; ingest the original, reading copy, mapping and explicitly listed assets with unmodified Core. Resolve the correct physical pages for quoted text, row and figure, including after removing the temporary export from the consumer's reach. Verify a capture with gaps is not silently preferred.
- Only with explicit full-run approval, run acceptance 6 on the digest-checked read-only M03 and selected local scan/table references. Independently compare physical page IDs and native values, including the 150/200 kB counterexample. Record model load/reuse, engine page counts, wall time and peak RSS. Count returned reviews separately from excluded pages with reasons; the [#58 sample](https://github.com/legout/knowflake/issues/58#issuecomment-7961801454) cannot establish full-document coverage. Check retention across page batches, distinguishing snapshots and compact metadata from retained decoded pages. No unapproved corpus expansion, timing threshold or claims of complete semantic accuracy. Only aggregate findings go to GitHub. Report gaps without repairing them.

## Focused commands

Use a disposable workspace environment and fresh external `OUT`; update the lock only in step 1 after the gate. Stage before network isolation. No deployment workflows.

```sh
uv lock --check
uv sync --locked --package knowflake-convert --extra cpu --python 3.12
PATH="$PWD/.venv/bin:$PATH" .venv/bin/python -m unittest discover \
  -s packages/knowflake-convert/tests -p 'test_conversion.py'
uv build --wheel --package knowflake-convert --out-dir "$OUT"
```

Substitute only the named behavior file(s) for the current step. For step 1 use fresh wheel environments instead of the conversion test. Check affected existing operations when shared code changes. A successful build, parser exit code or presence of numbers alone cannot satisfy acceptance.
