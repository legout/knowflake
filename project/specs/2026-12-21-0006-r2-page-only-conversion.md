# 0006 · R2 — Convert PDF pages, not attachments

> **Status 2026-12-23:** Integrated, as are the later steps ([#53](https://github.com/legout/knowflake/pull/53)–[#57](https://github.com/legout/knowflake/pull/57)). The merge and step limits below are history.

**R2 · Owner-approved · 2026-12-21.** The owner approved option B and continuation of #46 (“ja. freigabe”) through corrections, review and independent verification. R2 replaces only [R1](./2026-12-21-0006-cpu-pdf-conversion.md)'s C1 attachment rule and the corresponding acceptance expectations. No new dependencies, merge or subsequent step is authorized.

## C1 · What the converter checks

**Amended 2026-12-30:** [R8](./2026-12-30-0006-r8-attachments.md) replaces the refusal of reported attachments below: such a PDF is converted and is `partial`. The checks, and the refusal when one cannot complete, remain.

After opening the single local snapshot with PDFium, check its document attachment count and enumerate annotation subtypes on every physical page. Complete these checks before passing the snapshot to any other parser, including LiteParse. Stop early on either of the following:

- PDFium reports an attachment or a `FileAttachment` annotation, even on the last page.
- The check cannot complete: for example, an invalid count, an inaccessible page or annotation, an unknown subtype, or a failed query.

In either case raise `InspectionError` with `unsupported_input`. Do not invoke another parser or write conversion output. Preserve R1's existing errors for failures reading or opening the source. Never infer attachments from strings or byte patterns such as `/ObjStm`, `/AF` or `/EF`.

If the count is zero and all page checks complete without a file annotation, proceed with page conversion. This means **no attachment reported by these checks**, not **attachment-free**. A file associated only through `/AF` can pass. The converter must not request attachment payloads, follow file references, execute actions, export attachments or use them as a source of text or assets. Visible page text mentioning an attachment remains page content. `--images` does not expand this permission.

## Limits and unchanged guarantees

Downstream parsers may receive the entire original snapshot, including unreported embedded bytes. Libraries may read those bytes internally. This is not a sanitizer, an isolation boundary or a guarantee that such bytes are never accessed. Document this limit in the converter README before exposing conversion. Do not use this mode where policy requires prior proof of attachment absence or forbids internal reads. A successful report describes page coverage only; it does not certify the input.

No new reader, dependency, option, output field or Core change. R1's offline, privacy, single-snapshot, bounded-retention and publication rules still apply. In particular, bookmark corroboration must release decoded character details per page or bounded batch. Only compact evidence such as target matches, conflict flags and margin counts may persist across batches.

## Independent acceptance for #46

**Amended 2026-12-30:** in example 1, [R8](./2026-12-30-0006-r8-attachments.md) replaces the expected refusal for a reported attachment. The expectation for a check that fails remains.

1. With an embedded-files name-tree entry or only a `FileAttachment` annotation on a later page, observe `unsupported_input`, no downstream parser call, no attachment-content API call and no staged files. Expect the same on an observable failure of either check, including an unknown annotation subtype.
2. A clean digital page saying `PDF /ObjStm marker` converts and retains the literal wording. A harmless non-file annotation does not cause rejection.
3. For a synthetic catalog-only `/AF` fixture, independently verify zero PDFium attachments and no file annotations. Expect the page parser to be reached, not a refusal based on raw syntax. Use an inert sentinel absent from the page; verify no converter request for attachment content and no sentinel in the reading copy, mapping, report or assets. Do not interpret that observation as proof of zero library reads.
4. Keep the existing snapshot, Unicode, decimal, heading, clipping and page-identity expectations. Across more than one batch with an unresolved bookmark, verify bounded retention and preserve the distinction between ambiguous margins and supported headings.

## Decision and handoff

The [delta review](https://github.com/legout/knowflake/pull/53#issuecomment-7913512182) showed both false negatives and false positives from a byte scan. Neither [pdfminer.six](https://github.com/legout/knowflake/issues/46#issuecomment-7915628058) nor [pikepdf/QPDF](https://github.com/legout/knowflake/issues/46#issuecomment-7916091652) established R1's stronger guarantee. Option B explicitly gives up that guarantee rather than claiming the preflight proves more than it observes.

Apply this revision to [Plan 0006 step 2](../plans/2026-12-21-0006-cpu-pdf-conversion.md), [#44](https://github.com/legout/knowflake/issues/44) and [#46](https://github.com/legout/knowflake/issues/46) before dispatch. Only the superseded attachment expectation changes; the retention finding remains open. Planning contract v1, installed revision unknown. Existing vocabulary and ADR 0004 still apply; no new stored identity or package boundary. Stop for owner approval before merging #53.
