# 0007 · Passage retrieval and publication — implementation plan

> **Status 2026-12-23:** Complete on `main` at `5a50dd85`; [Epic #60](https://github.com/legout/knowflake/issues/60) is closed. Not released. The authorization limit below is history.

**Plan R2 · Approved by the owner · 2026-12-22.** The owner approved the eight-step plan with one change to R1: start SQLite hybrid retrieval with `sqlite-vec`, not a resident NumPy matrix (“gleich mit sqlite-vec starten. ansonsten freigabe”). This changes step 2's implementation, not the retrieval contract. The owner approved [Spec 0007 R1](../specs/2026-12-22-0007-passage-retrieval-and-publication.md), [ADR 0005](../adr/0005-passage-retrieval-backends.md) and [ADR 0006](../adr/0006-read-only-bundle-publications.md) for planning (“freigabe”). No issue creation, dependency adoption, implementation, merge, release or real publication is authorized by this document.

## First usable version

After step 1 a local author can explicitly refresh and query a structured SQLite passage index without installing anything else. Use a disposable bundle with two synthetic manual captures A and B. Index both once, search for the memory limit, promote B, then repeat on the same handle. Expect B's 150 kB instead of A's 100 kB. Resolve the saved A citation: still 100 kB on page 28, now historical. Add C: ordinary Core can find it immediately by capture; the optional search must request refresh. Show this path through Python and the CLI before adding models or network code. No converter, S3, semantic ranking or migration in this slice.

## Delivery boundaries

Use [AGENTS.md](../../AGENTS.md) and the approved [acceptance examples A–G](../specs/2026-12-22-0007-passage-retrieval-and-publication.md#independent-acceptance-examples). One sequential writer: the steps share public entry points, selection logic or the workspace lock. Steps 1–7 each deliver Python, CLI, their focused checks and the corresponding reference changes in `docs/reference/{python,cli}.md`. Follow R8 for results, errors and exit status; its example spellings are illustrative. Step 8 is read-only. No work on converter acceptance or changes to its dependency set.

Before dispatch, make the approved artifacts available on the actual worker base, record the clean baseline SHA and preserve its installed Core wheel and a synthetic old index for A. Do not copy the author's working tree into a worker. High-risk steps use the deep lane: independent failing evidence for the named new behavior, implementation, review and installed-artifact verification. Keep passing compatibility cases green. Reuse applicable evidence.

**Dependency gate before steps 2, 3 and 5.** First check a disposable resolution against the actual shared workspace and supported Python 3.12 target, including Linux aarch64. Report exact direct/transitive requirements, wheels, licences, model provenance and notices to the owner. Obtain explicit approval **before** adopting any new runtime dependency in `packages/knowflake/pyproject.toml` or updating `uv.lock`. Keep extras independently installable, imports lazy and the base wheel dependency-free. For SQLite hybrid, check `sqlite-vec` wheels and permission to load the packaged extension on the target Python/SQLite build. The engine choice does not waive this gate. Other candidates: local ONNX Runtime, Tokenizers and NumPy for E5; LanceDB for its table and text search; reuse available S3 operations if sufficient, otherwise propose the required client separately. Test services stay out of runtime requirements. No downloading models on use or committing weights. Stop on compatibility or authority gaps.

## 1. Refresh and search local SQLite passages

**High risk · First · R1–R4, R8 · A, B and lexical C/D.** Wrong scope or stale search can return the wrong edition. Coordinate `reader.py`, `cli.py`, `index.py`, `common.py` and the optional retrieval code under `packages/knowflake/src/knowflake/`. Reuse structured target enumeration, source preference checks, identifier boundaries and warning handling. Do not take unstructured entries or silently skip broken bindings. Leave Core writes and default ranking alone. Build a separate replaceable SQLite file, recording indexed inputs separately from live preference so promotion alone does not invalidate it.

Extend the existing scope, occurrence, table and miss cases in `test_reading.py` where applicable. Use `test_retrieval.py` for the optional path. Exercise the first usable version plus removed and changed material, failed refresh and retry, broken preference on a miss, omitted personal content, unknown source, identifier punctuation and a stronger excluded source. Confirm no writes on read and no partial build after reopening.

## 2. Add exact local E5 hybrid search with sqlite-vec

**High risk · After 1 and dependency approval · R2–R4, R8 · B–D.** Keep FTS5 and a `sqlite-vec` `vec0` table in the same optional SQLite database. Use 384-component float32 vectors and exact cosine over eligible rows. Do not materialize a corpus-wide NumPy matrix or silently fall back to one. NumPy may still serve local E5 inference. [Research C2](../research/2026-12-22-sqlite-vec-retrieval.md) measured the memory and warm-query trade-off. Load only the packaged extension on connections needing vector access; disable extension loading immediately afterward, including on failure. Coordinate the optional search module, model loading, `reader.py`, `cli.py` and `test_retrieval.py`. Isolate model preparation from the branch merge so the second backend can use the same recipe.

Verify real local E5 against independently encoded synthetic passages and exhaustive cosine ordering. Use a hand-ranked candidate panel for the rank-23 literal, overlap, equal scores at the cut, repeated text and limits above 25. Check scoped vector eligibility before truncation, absent identifiers and mixed queries. Include a tie spanning the `vec0` cutoff: sorting only the returned subset cannot guarantee R4's citation order. Reopen with extension loading unavailable, then separately remove or substitute the model: hybrid fails explicitly and text still works. Verify no network attempts.

## 3. Search a local LanceDB table with and without vectors

**High risk · After 2 and dependency approval · R1–R4, R8 · A–D.** Coordinate the LanceDB adapter and the step 2 entry points. Build one table from the same authorized target projection, not from a copy of Core's database. Reopen after refresh and exercise both branches on that table. Reject incompatible builds. Do not translate raw FTS5 or rely on a native hybrid cutoff.

Run the shared optional-path cases with the LanceDB backend. Compare against eligibility, citation and cosine expectations, not SQLite BM25 order. Include more tied or excluded rows than the branch budget and a source with no preference. Confirm the full-text installation works without the E5 runtime and neither branch consults the Core index. This table builder is the input to publication.

## 4. Preview the exact disclosure without a network

**High risk · After 3 · R5, R8 · E, local half.** Coordinate `reader.py`, `cli.py`, selection and inventory code, and `test_publication.py`. Derive the inventory only from explicitly selected source records, completed captures and bound files. Include all affected captures for a shared archived digest. Produce the destination-bound preview consumed by step 5. No uploading yet.

With network denied, compare the listing to an independently enumerated fixture including addresses, a shared original, omitted history, an unselected source, private notes and required assets. Reject duplicate or foreign IDs, historical-only selection against a preference, conflicting input, escapes and damaged assets. Confirm that selection, preference, file, recipe and destination changes affect the receipt and no local material changes.

## 5. Publish only a confirmed, complete version

**High risk · After 4 and dependency approval · R5–R6, R8 · E and writer side of F.** Coordinate publication code, S3 access, the step 3 table builder, Python and CLI confirmation and `test_publication.py`. Use a private, fixed snapshot for both the final fingerprint check and all transferred data. Reopen the uploaded index before switching. For one writer, an atomically replaced current record can reference an immutable catalog of committed version IDs and operation receipts. Staging objects alone never establish commitment. Check committed retries before requiring still-current local bytes.

Use the isolated service described below. Independently enumerate uploaded objects and table rows. Confirm changed previews send no payload, unrelated content and credentials are absent, and a different bundle cannot take over the target. Interrupt before the first and a subsequent switch. Lose the response after commit, advance once more, change local bytes and retry the earlier operation: same ID, no upload or rollback. Reject conflicting operation reuse. Verify the writer boundary before adding a reader.

## 6. Resolve published evidence without a local bundle or index

**High risk · After 5 · R6–R8 · E–G.** Coordinate `__init__.py`, `reader.py`, `common.py`, `cli.py`, publication reads and `test_publication.py`. Route explicit remote reads before the CLI requires a local vault. Bind one request to a committed inventory and reuse the existing evidence checks on precisely its material. Do not require a LanceDB query to resolve a citation.

Use a separate read-only identity. Compare pinned and current preferences, text, page, CSV row and figure integrity. Distinguish withheld, never retained, verified, missing and changed originals. Reject staged IDs, unsupported versions, foreign identities and paths outside the version. Remove the index: a known citation still resolves. Alter a companion: no attested quotation. Inspect requests for forbidden fallbacks and diagnostics for disclosure.

## 7. Search the published version and follow its citations

**High risk · After 6 · R2–R4, R6–R8 · C, D, F, G.** Connect the step 3 table reader to the step 6 publication selection and expose remote search via Python and CLI. Exercise actual full-text and local E5 modes, including a text-only publication. Do not reuse stale table state across current-version lookups.

Switch publications between two calls on the same handle and during a query. Check returned versions on hits and misses, no mixed results, new current preference, pinned history and exact follow-through. Test permission denial, missing index, an incompatible reader model and excluded stronger candidates. No writes by a reader or calls to an inference endpoint.

## 8. Verify the installed author-to-reader journey

**High risk · After 1–7 · Verifier only · R1–R8, A–G.** No branch or product edits. Record integrated SHA, wheel hash, installed origins, model digests and service configuration without credentials. Verify the combined installation boundary: a plain offline Core can still use the baseline bundle and index after optional work; a separately installed publisher can share a selection; an isolated read-only machine with no author files can search, pin, verify and survive a version switch. Use A and F's independent values. Rebuild a fresh publication from authorized portable inputs with all search indexes absent and compare identities, preference and evidence. Reuse earlier failure evidence unless the relevant surface changed. Report gaps, not a live-provider claim.

## Focused checks and handoff

From the repository root, use `uv sync --locked --package knowflake --python 3.12` for the base; add only approved extras for the assigned surface. Run each assigned file with:

```sh
PATH="$PWD/.venv/bin:$PATH" .venv/bin/python -m unittest discover \
  -s packages/knowflake/tests -p "$TEST_FILE"
```

Step 1: `test_reading.py` and optional-path checks. Steps 2–3: `test_retrieval.py`. Steps 4–7: `test_publication.py`. Reuse existing fixtures before adding files. For installation evidence use `uv build --wheel --package knowflake --out-dir "$OUT"` and clean non-editable environments outside the checkout. Stage authorized artifacts before network isolation. Use synthetic data, loopback-only S3, fake credentials, observable requests and enforced read-only permissions. Demonstrate that a reader write is denied on a disposable test key; a permissive emulator alone cannot prove this. No real bucket or production inputs.

Planning contract v1 (installed revision unknown). [Bundle publication](../../CONTEXT.md#sources-and-versions) and ADRs 0005–0006 capture the approved scope. Remaining risks: optional wheel compatibility, exact candidate ordering at engine cutoffs, and whether the simulator enforces the required permissions and commit semantics. Present the Foreman issue mapping for approval before filing. No automatic dispatch or merge.
