# 0005 · Native PDF text extraction and provenance — implementation plan

**Plan R1 · Owner-approved for execution · 2026-12-20.** The owner approved [Spec 0005 R1](../specs/2026-12-20-0005-native-pdf-text-extraction.md) for planning (“ja. sehr gut.”). N1–N5, [A1–A7 and practical acceptance](../specs/2026-12-20-0005-native-pdf-text-extraction.md#acceptance-examples) are the behavioral source. The owner approved this plan, the epic and four issues, sequential Foreman execution, up to two targeted correction rounds per PR with delta review, automatic merges after both gates, associated documentation deployment and safe cleanup of integrated worktrees. Run-specific reviewer override: GPT-6.3 Astra **high**, not xhigh. Foreman: Astra low; tester and verifier: GPT-6.1 Terra high; builder: Claude Opus 5.5 high. No PyPI release or additional runtime dependency.

## Boundary and sequence

Deliver native page text with evidence in `knowflake-convert`. No Core changes, new dependencies, persistent intermediate format, parser routing or migration. Keep `inspect` and `analyze` independent and unchanged. The [comparison](../research/2026-12-20-native-extraction-comparison.md) identifies failure cases, not a correctness oracle. No prototype code, private inputs or raw output in the repository.

Planning contract v1 (installed revision unknown). [Native page text and text span](../../CONTEXT.md#document-extraction) are distinct from passages. [ADR 0004](../adr/0004-independent-packages-in-one-uv-workspace.md) applies; no new storage or package decision needs an ADR. The [handoff](../handoff.md#native-pdf-extraction-0005--completed-2026-12-20) records the approved scope. Return any material contradiction to the owner rather than choosing a different contract during implementation.

| Step | Outcome | Lane | Depends on | Primary evidence |
| --- | --- | --- | --- | --- |
| 1 | Trace bounded page text to the right occurrence | Deep | None | A2, A3, page outcomes in A4 |
| 2 | Iterate a selected document through the Python API | Deep | 1 | A1, A4, Python parts of A5–A7 |
| 3 | Stream equivalent CLI results and diagnose interruptions | Deep | 2 | CLI parts of A1, A4–A7; A2 transport |
| 4 | Verify the integrated offline wheel, retention and corpus | Deep, verifier only | 1–3 | A6–A7, practical acceptance and cross-surface integration |

One writer at a time. The page evidence, iterator and serializers share one contract; do not develop competing record definitions in parallel. Before execution, make the approved sources available to every worker, confirm the clean remote base and check current gates under [AGENTS.md](../../AGENTS.md). Steps 1–3 each use one branch and PR, independent tester red → builder green → fresh review → independent installed-wheel verification. Record the SHA for each result. Start the next step from the accepted integration of its predecessor. Reuse evidence for unchanged behavior. Step 4 reports on the integrated revision without writing product code or opening a PR.

Paths below are relative to `packages/knowflake-convert/`. File names coordinate writers, not public API commitments beyond the spec.

## 1. Trace bounded page text to the right occurrence

**High risk · N3–N4, page-level N5.** Establish the page result consumed by step 2 in `src/knowflake_convert/extraction.py`. Exercise the real page operation on an open PDF through its module boundary. No package-level export, temporary CLI or test-only production switch. Reuse the effective geometry and clipping rules in `analysis.py` where appropriate without running layout analysis. Coordinate `tests/test_extraction.py` and the existing synthetic builders in `tests/test_layout.py` and `tests/test_inspection.py`.

- **Text and offsets:** independently encode a mixed-font fixture with known Unicode mappings, signs, separators and repeated text at distinct positions. Compare verbatim text with the bounded Unicode API, and separately check the hand-calculated byte slices in N4 and the known occurrences. Verify complete non-whitespace coverage, run splitting and coalescing, null optional font properties, and equivalent compact evidence with character detail on and off.
- **Misalignment:** include a clipped or excluded occurrence before a second identical word. Show that the second box belongs to the right word, not just that its string matches. Force an unavailable measurement between known positions when necessary. Keep independently locatable later text; neither a shifted mapping nor returning every position as unknown passes.
- **Geometry and gaps:** use independent placements for the nonzero crop, transformed form, rotation and existing OCR layer in A3. Check 0.01-unit tolerance and local invalid bounds. Separate known empty, whitespace-only, native header over image, unavailable text and partial positions. Exercise faults at the backend boundary, never by asserting a private helper's output.

**Gate:** focused `test_extraction.py`; recheck affected layout behavior if shared geometry changes. From an installed wheel, verify the page result on a separate positioned fixture. Do not infer correctness from agreement between two serializers.

## 2. Iterate a selected document through the Python API

**High risk · After 1 · N1–N2, N5.** Deliver the complete Python context manager in `src/knowflake_convert/extraction.py` and `__init__.py`. Reuse snapshot, open-error and bookmark handling from `inspection.py` without running whole-document inspection. Coordinate `tests/test_extract_pdf.py`, existing outline and input fixtures, and the Python section of `README.md`.

- Exercise A1 with a one-shot iterable, duplicates, a bookmark outside the selection and physical numbers distinct from labels. Reject invalid Python inputs before yielding. Check the original digest independently and versions against installed metadata and the loaded backend. Preserve bookmark order, nonlocal abstention and partial traversal without adding support decisions.
- Drive the A4 five-page sequence. Check counts of 3 extracted, 1 partial, 1 failed, 1 notice, then select only healthy pages to distinguish selection from document scope. Cover an absent versus failed label, all selected pages failed, and fatal input versus a page-local failure.
- Replace the path after entering the context. Compare the remaining pages with the original and a new request with the replacement. Exercise exhaustion, early break and caller exception: no fabricated completion or work on later pages after close. Retained page values must remain usable, without keeping the original document open.

**Gate:** focused `test_extract_pdf.py`; recheck affected inspection, outline or analysis cases if shared code changes. Verify imports, selection and lifecycle through `from knowflake_convert import extract_pdf` outside the checkout. Compare any affected existing public operations with the pre-change wheel on the same fixtures, not with a new implementation of the same helper.

## 3. Stream equivalent CLI results and diagnose interruptions

**High risk · After 2 · N1–N2, N5 and transport of N3–N4.** Add `extract` in `src/knowflake_convert/cli.py`, focused `tests/test_extract_cli.py` and CLI guidance in `README.md`. Consume the verified iterator once per invocation. Document output sensitivity, full outline on subsets, early termination and the difference between no native text and no visible content.

- Use a real CLI subprocess for range syntax, conflicting modes, invalid arguments, fatal input, human summary, JSON and JSONL. Include an oversized out-of-range endpoint to expose expansion before validation. Check stdout, stderr and exits 0/1/2 separately. A summary or diagnostic must not expose body text, bookmark titles, field contents or private paths.
- Independently reconstruct the JSONL sequence and compare parsed values with JSON and Python, including escaped Unicode, character detail and omitted detail. Check A1 and A4 counts rather than trusting equality alone. Use a disposable consumer, not a new product reader, to distinguish a complete partial result from missing, duplicate or reordered records, inconsistent counts and an absent final summary.
- Observe a header and page before final page work finishes. Use a controlled later backend fault at the CLI entry point if needed to distinguish a recoverable failed page from a fatal interruption. Neither JSON nor JSONL may append false success. Verify no second document appears after output starts.

**Gate:** focused `test_extract_cli.py` and affected existing CLI cases. Exercise the installed executable through a pipe and verify JSON/JSONL equivalence on an independently produced input. Do not duplicate all step-1 geometry fixtures.

## 4. Verify the integrated offline wheel, retention and corpus

**High risk · After 1–3 · Verifier only.** Identify one integrated SHA, build the converter wheel from it, stage locked dependencies, install non-editably in a fresh Python 3.12 environment without Core and confirm import origins. Run outside the checkout with OS-enforced network isolation. Use disposable synthetic inputs and read-only corpus access. Record platform, versions and artifact identity.

1. **Integrated journey (A6):** independently construct a labelled PDF with repeated text, a raster-only page, an out-of-selection bookmark and known placements. Check source binding, rename, optional detail, human privacy, selected CLI records and Python parity. Inspect the input directory and scratch area for unintended writes. Use the existing exact or demonstrably unchanged evidence for fault injection, replacement and compatibility; explicitly identify any gap.
2. **Retention (A7):** compare short and long repeated-page inputs, including more than 1,000 pages, in fresh processes with detail off and on. Discard page data after counting; drain output without collecting it in the parent. Observe first records before completion, count every physical number and check the final summary. Pair peak RSS with evidence of live converter-owned page allocations or released page objects at successive points. Distinguish input snapshot and PDFium costs from retained output. A single RSS reading, a caller retaining a list, or a fast run alone cannot settle A7. Cover both serializers, reusing applicable step-3 evidence.
3. **Practical acceptance:** verify local input digests before comparison. On the available authorized corpus (previously 55 files, 54 readable, 11,584 pages), compare default accounting, bounded text and gaps per physical page against independently read PDFium data. Account separately for the password-protected input. On the 100 reference pages (37 table targets plus 63 other pages), compare compact and detailed output for identical text and spans, valid ranges, known placements and explicit uncertainty. Do not score table ownership or repair reading order. Measure elapsed time through serialization, peak CLI process RSS and output bytes by mode. Report access gaps, deviations and limitations; no downloads or invented numeric gate. Only aggregate observations go to GitHub. Do not publish source text, filenames, screenshots or raw reports.

A verifier reports failures without repairing them. A completed stream does not certify semantic completeness, OCR quality or safe redaction. Resolve unexplained discrepancies before claiming the affected criterion.

## Focused commands

From the workspace root, use the test file assigned to the current step. Use a fresh external `OUT` for each required wheel build. Stage before isolation; never invoke publishing or deployment workflows as validation.

```sh
uv sync --locked --package knowflake-convert --python 3.12
PATH="$PWD/.venv/bin:$PATH" .venv/bin/python -m unittest discover \
  -s packages/knowflake-convert/tests -p 'test_extraction.py'
# Step 2: test_extract_pdf.py. Step 3: test_extract_cli.py.
uv lock --check
uv build --wheel --package knowflake-convert --out-dir "$OUT"
```
