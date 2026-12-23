# 0004 · PDF structure and layout — implementation plan

**Plan R1 · Approved by the owner on 2026-12-19.** The owner's “freigabe” to the planning question approved [Spec 0004 R1](../specs/2026-12-19-0004-pdf-structure-and-layout.md) including L1–L5 and [A1–A6](../specs/2026-12-19-0004-pdf-structure-and-layout.md#independent-acceptance-examples). The owner subsequently approved this plan, tracker preparation and sequential Foreman execution with Terra high for testing and verification, Opus 5.5 high for building and Astra xhigh for review. Up to two targeted correction rounds per PR with delta reviews and automatic merges after both gates including documentation deployment are authorised. No PyPI release.

**Owner amendment (2026-12-19):** [Spec 0004 R2](../specs/2026-12-19-0004-pdf-structure-and-layout.md) supersedes R1 for L2/L5 and A2/A6 only. For PR #34 the owner authorised a third targeted correction and delta review. Replace only the superseded inherited-box expectations; keep local validation and remove page import. The owner subsequently authorised one fourth correction and delta review for PR #34 only, limited to [numerical precision](https://github.com/legout/knowflake/pull/34#issuecomment-7871435832).

**Owner amendment (2026-12-20):** [Spec 0004 R3](../specs/2026-12-19-0004-r3-grid-resolution.md) supersedes grid reconstruction. Resume PR #34 with independent red tests and up to two targeted R3 correction rounds with delta reviews. Step 2 documents line hints and counts pages with hints in the summary. All other gates remain binding.

## Delivery boundary

Deliver opt-in `analyze_pdf` and `knowflake-convert analyze` in the existing converter. Preserve [strict inspection](../specs/2026-12-19-0002-pdf-inspection.md), the Core dependency boundary and the current lock. No prototype code, corpus files, OCR, parser selection or new dependencies. The [experiments](../research/2026-12-19-heading-and-layout-probes.md) motivate the counterexamples, not a coverage target.

Planning contract v1 (installed revision unknown). [Existing vocabulary](../../CONTEXT.md) and [ADR 0004](../adr/0004-independent-packages-in-one-uv-workspace.md) apply. Report-local observations require no new domain entity or ADR. Before dispatch make the approved sources available to workers and record the clean remote baseline and required checks per [AGENTS.md](../../AGENTS.md).

## Sequence and validation

One writer at a time: both changes share the snapshot, report, CLI and fixtures. Use independent deep-lane red → green evidence, review and installed-wheel verification. Name each covered SHA. Do not expose a successful but incomplete public operation between steps: step 1 exercises layout through the package's analysis module without a package-level export or CLI command. Each implementation step has one issue branch and PR against main. Step 2 completes the public surfaces. Keep step 1 independently testable without a production test hook. Paths below are relative to `packages/knowflake-convert/`.

### 1. Locate and measure overlapping regions on physical pages

**High risk · No dependency · L2–L3, page-level L5 · A2, A3, page faults in A6.** A synthetic PDF yields deterministic physical page records with measured boxes, fractions, ordered line hints and explicit gaps. Coordinate the analysis module in `src/knowflake_convert/`, the existing snapshot/page handling in `inspection.py` where necessary and `tests/test_layout.py`. Use the intended `analyze_pdf(path)` entry in the module as the test boundary, not assertions about helpers. Exercise unbookmarked inputs first. Defer package export, command registration and the complete bookmark journey to step 2.

**Accept:** independently calculate the L2 tile, duplicate, overlap and disjoint-header results (0.40 image, 0.05 text, 0.05 or 0 overlap). Include a fractional edge that exposes coarse rounding, nonzero crop origin, off-page clipping, nested transforms and rotation. Verify text, image and widget ordering and independent clipped line hints per R3 A3, including disconnected and repeated paths. A text-only borderless fixture has no hints. Contrast known zero and unknown coverage, truncated forms in both sibling orders, failed observations and a failed middle page. Preserve later slots and known regions.

**Evidence:** reuse or extend synthetic fixture builders in `tests/test_inspection.py`. Use controlled PDFium failures only when small fixtures are unreliable. Run the focused layout check below. Recheck affected inspection cases if shared reading changes. Demonstrate the page results from an installed wheel on a separate known layout.

### 2. Explain unresolved bookmarks and expose complete analysis

**High risk · After 1 · L1, L4, report-level L5 · A1, A4–A6.** A caller can compare the unchanged nested inspection with additional candidate evidence via Python and CLI. Coordinate the analysis module, `inspection.py`, `__init__.py`, `cli.py`, converter README and `tests/test_analysis.py`. Reuse the same input snapshot for strict and supplementary observations; no extra layout pass in ordinary inspection. Build on the verified step-1 merge before exposing the operation.

**Accept:** use independently positioned titles and the existing `tests/test_outline.py` fixtures. Check a deeper outline level than the printed numbering, leading zeroes, parent agreement, conflict and unknown parent, two-line titles, explicit numeric disagreement and repeated margin text. Include a later-only match, competing spans, additional body lines, duplicate targets, rotation, remote actions and a table-row bookmark. Verify abstention or exact L4 conflict codes, original support and reason, one-based references and no body text leakage. A page without bookmarks gains no inferred headings.

**Evidence:** run the focused analysis check. Compare the same file via ordinary inspection, analysis JSON, human summary and Python. Exercise unreadable comparison pages, interrupted traversal, a missing versus failed label, snapshot replacement and fatal input. Verify the partial/failed distinction, sorted issues, known observations and exit codes. Recheck only affected layout and strict cases. Confirm unchanged strict behaviour against the pre-change wheel on the same fixtures, not only against the new nested result.

### 3. Verify the integrated offline journey and measure cost

**High risk · After 1 and 2 · Verifier only · A1–A6 integration.** No production edits or PR. Use one identified integrated revision, fresh environment, disposable inputs and the installed converter outside the checkout. Verify import origin and dependency metadata; Core must be absent. Stage dependencies before OS-level network isolation.

**Accept:** independently construct a labelled mixed page containing a header, image, widget, measured rule hints and a printed numbered title whose bookmark omits the number. Verify the strict mismatch alongside the candidate, measured boxes and overlap, references, human counts, exit status, Python/JSON agreement, unchanged input directory and identical report after rename. Confirm a partial result retains useful evidence. Reuse earlier negative-case and geometry evidence at the applicable SHAs.

**Cost:** if permitted and available, compare `inspect` and `analyze` separately on the same local M03 manual in fresh offline processes. Record revision, platform, Python/PDFium versions, wall time including JSON serialization, peak process RSS and output byte count. Check page accounting and nested inspection equality. Report only aggregates and limitations, never private content or paths. No download, universal latency claim or unapproved numeric gate. If unavailable, report the gap.

## Focused commands

From the workspace root, use the relevant test file for each step:

```sh
uv sync --locked --package knowflake-convert --python 3.12
PATH="$PWD/.venv/bin:$PATH" .venv/bin/python -m unittest discover \
  -s packages/knowflake-convert/tests -p 'test_layout.py'
# Step 2: substitute test_analysis.py.
uv lock --check
uv build --wheel --package knowflake-convert --out-dir "$OUT"
```

Set `OUT` to a new temporary directory outside the checkout for each build. Do not run deployment workflows or publish wheels. Return material contract conflicts to the owner. The main residual risks are geometry under transformations, ambiguous native line order and report size on long manuals. Passing these checks does not validate automatic routing or heading accuracy on unseen document families.
