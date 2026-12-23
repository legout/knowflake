# 0002 · Inspect a PDF offline — implementation plan

> **Status 2026-12-23:** Integrated; [Epic #18](https://github.com/legout/knowflake/issues/18) is closed. The dispatch hold below is history.

**Plan R1 · Approved by the owner on 2026-12-19.** The owner approved [Spec 0002 R1](../specs/2026-12-19-0002-pdf-inspection.md) in the 2026-12-19 reply “freigabe” to the R1 review request. That approval includes `pypdfium2` for the converter only. The owner subsequently approved this plan, tracker preparation and sequential execution with GPT-6.3 Astra as reviewer, one focused correction round per PR and automatic merges after both gates, including the resulting docs deployment. Hold dispatch for the retrieval evaluation first. No PyPI release.

## Delivery boundary

Deliver `knowflake-convert inspect` and `knowflake_convert.inspect_pdf` for one local PDF. The [specification](../specs/2026-12-19-0002-pdf-inspection.md#public-contract) owns both interfaces, report semantics, failures and [acceptance examples](../specs/2026-12-19-0002-pdf-inspection.md#acceptance-examples). An inspection report is not an ingestion mapping. No Markdown generation, OCR, engine selection, downloads at runtime, skill changes, search work, core migration or release workflow changes.

Planning contract v1 (installed revision unknown): [existing vocabulary](../../CONTEXT.md) and [ADR 0004](../adr/0004-independent-packages-in-one-uv-workspace.md) apply. No new glossary entry or ADR is needed. The [pilot](../research/2026-12-19-conversion-pilot.md) explains the risks; it is not the test oracle. Do not copy its prototype or private corpus into the package. Before dispatch, make the approved sources available at the workers' base revision and record the default-branch baseline under the [project rules](../../AGENTS.md).

## Order and evidence

Two sequential implementation issues share the report, PDF reader and public surfaces. One writer at a time. Both are high risk: the first introduces a native dependency at an untrusted input boundary; the second could attach unrelated text to a section. Use the deep lane's independent red → green evidence, review and verification. The final issue is read-only. Reuse earlier checks where the inputs and code still apply.

### 1. Account for every physical page, including failures

**High risk · No task dependency · I1–I3, I5 · A1–A4, A7.** A user can inspect an unbookmarked PDF through the installed command and Python API, distinguish observations from unknowns and identify omissions or a failed operation. This is the first working package, not an empty scaffold. Full outline acceptance follows in step 2; never claim an uninspected outline was successfully empty.

**Touches:** `packages/knowflake-convert/` (package metadata, README, `src/knowflake_convert/`, `tests/test_inspection.py`), shared `uv.lock` and the workspace development section in `README.md`. The root already includes `packages/*`. Keep import and dependency graphs separate. Check the chosen `pypdfium2` distribution's licence notices, installability on the supported targets and shared lock resolution before adoption. Stop on a conflict rather than adding an engine, narrowing platform support or changing Core.

**Accept:** exercise a synthetic 1,001-page input whose last page has distinctive content. Check all physical numbers, not only the count. Contrast the real final page with a simulated short read. Use the header-over-scan, image-only, empty and labelled pages from A3–A4. Check vector paths, rotation and a form widget without treating field contents as verified. Fail one observation and one whole middle page separately: unknown must not become zero and later page numbers must not move. Drive the I5 failure cases, including a detected source inconsistency and an unexpected backend failure, through the public operation. Use controlled test doubles only for faults that cannot be reproduced reliably with a small file; no production test hooks.

**Validation:** use a known fixture description and a separately computed digest. Compare the parsed CLI JSON, Python result or stable error code, exit status, human summary and unchanged input directory. Cover a non-file path and invalid CLI usage. Confirm that neither a path nor body text leaks into the report. Use the focused command below with `test_inspection.py`, and verify the new console entry point from outside the checkout.

### 2. Check section starts against the original destination

**High risk · After 1 · I4, I1/I5 integration · A5–A6.** A caller can distinguish supported boundaries from unresolved bookmarks without guessing which controller owns a table.

**Touches:** the converter's PDF inspection and report code, CLI summary, `tests/test_outline.py`, shared fixture material and converter README. Reuse the page observations and source binding from step 1. Do not add a second PDF dependency or a Knowflake-specific heading repair.

**Accept:** construct two mid-page parent/child transitions with a repeated running header, a table continuing onto another page and known destination coordinates. Check traversal order, depths, physical pages, original titles and support reasons against the fixture, not the parser's own outline export. Move just the destination, repeat a title elsewhere, add a conflicting line, duplicate a target, rotate the page and provide an external destination. Confirm the I4 abstentions and reason precedence. A missing outline is distinct from an interrupted traversal. Neither an uncorroborated readable bookmark nor an external action should cause a network request. Preserve successful page observations when outline traversal fails.

**Validation:** use `test_outline.py` and drive the same mixed case through both interfaces. Compare the human counts and JSON statuses for absent, unresolved and incomplete outlines. Recheck affected step-1 cases only if the shared behaviour changed.

### 3. Verify both installed packages on the integrated revision

**High risk · After 1 and 2 · Verifier only · A1 and integrated I1–I5.** No implementation PR. This is the first point at which the final report and the unchanged reader can be checked as independently installed products from the same locked workspace revision.

**Touches:** clean checkout at the identified integrated SHA, temporary build outputs, two fresh environments and disposable synthetic files only.

**Accept:** build both wheels separately. Stage the approved dependencies before disconnecting. Install the converter without `knowflake` and Core without `knowflake-convert` or `pypdfium2`. Check import origins, package metadata and console entry points outside the checkout. In an offline environment run both converter surfaces on one independently constructed PDF with a labelled page, a header over an image and a mid-page bookmarked section. Compare observations, title support and digest to the source description. Rename the file and verify identical report data. Confirm no new files in the input directory. In the other environment use the real Core CLI to ingest and find a distinctive text passage without the converter. Reuse step-1 and step-2 negative-case evidence. Report unverified platforms explicitly; do not infer universal support from one host.

## Focused commands and limits

From the workspace root after the new member and lock exist:

```sh
uv sync --locked --package knowflake-convert --python 3.12
PATH="$PWD/.venv/bin:$PATH" .venv/bin/python -m unittest discover \
  -s packages/knowflake-convert/tests -p 'test_inspection.py'
# Step 2: substitute test_outline.py for test_inspection.py.
```

For step 3 set `OUT` to a new absolute temporary directory outside the checkout:

```sh
uv lock --check
uv build --wheel --package knowflake-convert --out-dir "$OUT/converter"
uv build --wheel --package knowflake --out-dir "$OUT/core"
```

Use synthetic or explicitly redistributable fixtures. Prepare the deep-lane tester's red case without relying on a production package already existing; distinguish an absent public entry point from a broken environment. Do not run deployment workflows, publish wheels or use the local research archive as a required gate. A different public contract, an additional dependency or a failed prerequisite goes back to the owner.
