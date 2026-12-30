# 0006 · R6 — No second opinion

**R6 · Owner-approved 2026-12-26** (option A on [#44](https://github.com/legout/knowflake/issues/44), text in [#97](https://github.com/legout/knowflake/issues/97)). Amends C2, C3, C5 and C6 of [Spec 0006 R1](./2026-12-21-0006-cpu-pdf-conversion.md) and replaces [R3](./2026-12-21-0006-r3-selective-docling-review.md). R2, R4 and R5 and all other guarantees stay binding, except where they describe a page settled by a review: there is none anymore.

## Why

On M03 the review cost 57 of 100 minutes and settled 11 of 470 pages, footer and running-header order only. Docling's reading order is a rule-based post-processor, so under the exact-text validator it can offer only what the fallback already computes ([research note](../research/2026-12-26-long-pdf-pipelines-on-cpu.md)). The converter is unreleased.

## What changes

- **C3** becomes: "No second opinion. A page whose first-pass structure cannot be verified keeps its native text in native order with the visible unresolved-structure notice. No layout or table model is loaded, no artifacts are staged, and no engine-specific error code exists." C3's mandatory-model, trigger, exclusion and outcome rules and the R3 decision table leave the contract; the files stay as history.
- **C5:** `report.json` drops `second_pass`, `second_pass_reasons` and the per-page review fields; a page's `engines` lists only engines that ran. `schema_version` stays 1 while the package is unreleased.
- **C6:** `docling_unavailable` and `docling_failed` leave the error codes and remedies.
- **C2:** the `cpu` extra is `liteparse`, `pdfplumber`, `rapidocr`, `onnxruntime`; `DOCLING_ARTIFACTS_PATH` disappears.

A page that a review used to settle returns to native order with the notice. Its document text, mapping and later byte offsets change; its native text stays complete and its tables unchanged.

## Note, 2026-12-28

[Foreman's points](https://github.com/legout/knowflake/issues/97#issuecomment-8160948754) for the implementation:

1. **Interface.** `convert_pdf` keeps its signature. `stage_pdf` loses `artifacts_path`. A `DOCLING_ARTIFACTS_PATH` that is still set in someone's environment is ignored without a message.
2. **What a page still says.** With `second_pass_reasons` the difference between `reading_order_conflict` and `page_unaccounted` leaves the report. The issue codes stay as they are: `structure_unresolved`, `table_unresolved`, `ocr_native_conflict` and the others, with their notices. No replacement field. The spike [#98](https://github.com/legout/knowflake/issues/98) can take the reasons from the accepted [#51](https://github.com/legout/knowflake/issues/51) output.

## Note, 2026-12-30

The owner approved a clearer wording for the unresolved-structure notice ([#129](https://github.com/legout/knowflake/issues/129)):

> the reading order could not be verified; text outside verified tables follows the order stored in the PDF, which can differ from the printed order

Only the text changes. Which pages get the notice, the issue code, the status and the other notices stay. Only new conversions carry it.

## Acceptance

The checkable criteria are in [#97](https://github.com/legout/knowflake/issues/97). The full M03 run without layout or table models, with real OCR, is among them.
