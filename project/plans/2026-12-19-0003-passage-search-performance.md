# 0003 · Passage search performance — implementation plan

**Plan R1 · Approved on 2026-12-19.** On 2026-12-19 the owner answered “ja” to approval of [Spec 0003 R1](../specs/2026-12-19-0003-passage-search-performance.md) including its [performance gate](../specs/2026-12-19-0003-passage-search-performance.md#performance-gate). This precedes converter dispatch. The owner separately approved tracker preparation and Foreman execution, one focused correction round per PR and automatic merges after both gates including documentation deployment. No PyPI release.

## Delivery and controls

Before dispatch record the clean pre-change main SHA, required checks and Python/SQLite environment. Make the approved documents available to workers. Preserve that SHA for the final baseline, not the intermediate result. Use [AGENTS.md](../../AGENTS.md), one writer at a time and the deep lane with independent red evidence, builder, GPT-6.3 Astra review and installed-wheel verification. The two changes share search code but have distinct failure modes. No converter edits.

Paths below are relative to `packages/knowflake/`. From the workspace root use:

```sh
uv sync --locked --package knowflake --python 3.12
PATH="$PWD/.venv/bin:$PATH" .venv/bin/python -m unittest discover \
  -s packages/knowflake/tests -p 'test_reading.py'
```

Prefer sharpening existing cases. Existing correctness behaviour should already pass: use the measured excess work as red evidence, not an intentionally broken expectation or a timing assertion in unit tests.

### 1. Speed up source-filtered matching without changing ranking

**High risk · No dependency · Contract 1 and 4.** Coordinate `src/knowflake/index.py` and `tests/test_reading.py`. Exercise the real filtered search on two sources, including stronger excluded matches, an absent source, mixed identifiers and words, and a partial word exact only outside the filter. Independently identify expected passages and order. Compare all fields against the baseline. Verify existing visibility, missing-file and historical filters still apply. Use the [profile](../research/2026-12-19-retrieval-profile.md) as the reproduction: record filtered matching time and query plan before and after on the same input. Require reduced matching work, not a particular SQLite plan string. The full speed gate belongs to step 3.

### 2. Validate each unchanged capture once per search

**High risk · After 1 · Contract 2–4.** Coordinate `src/knowflake/common.py`, `src/knowflake/index.py` and reading tests. Trace preference checking and ten hits on a single preferred capture separately from timing. Show repeated validation before and one successful validation after, then fresh validation on the next call. No retained cross-call state. Check promotion and damaged preferences between calls on one open bundle, including misses. Verify per-table warnings do not spread to other tables or text and scoped misses retain coverage warnings. Compare current, history and explicit-capture results. Reuse step 1 evidence outside the affected paths.

### 3. Verify the integrated wheels against the original baseline

**High risk · After 1 and 2 · Verifier only, no product edits.** Build each recorded revision with `uv build --wheel --package knowflake --out-dir "$OUT"` using distinct temporary output directories. Install in separate clean environments and confirm import origins outside the checkout. Use one unchanged baseline-built index; no migration or rebuild. Check complete Python results and representative CLI JSON and exit codes against the independent cases in [R1](../specs/2026-12-19-0003-passage-search-performance.md#independent-acceptance). Reuse applicable worker evidence.

Run the R1 performance gate without instrumentation. For each of the two sources separately report first calls, five alternating warm pairs, raw times, medians and baseline/candidate median ratio. Both ratios must reach 5. Report the absent-source and regression controls, and local M03 API and CLI timings if authorised and available. Record skipped evidence. Investigate repeatable regressions; report correctness and speed separately. Do not waive a failure or dispatch the converter on an unresolved gate.

Planning contract v1 (installed revision unknown). [Existing vocabulary](../../CONTEXT.md) applies; no new term or ADR. The main residual risk is SQLite plan variation across environments. This gate establishes results for the measured host, not a universal latency guarantee.
