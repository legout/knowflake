# Research D: mixed-document retrieval and the LanceDB S3 path

22 December 2026 · Research, not a backend contract. **Keep both SQLite and LanceDB in the design.** On new documents the comparable German hybrids each hit 71/114 labelled queries at ten. The strongest observed variant was LanceDB EN + E5 with reranking (76/114). The larger difference came from reranking and source identification, not from changing databases. A separate local S3 protocol probe succeeded.

## What generalized?

- **Hybrid search helped, imperfectly.** With German analysis, SQLite gained 18 top-ten hits over Core but lost seven; LanceDB gained 17 and lost six. They exchanged one success each. The two hybrids found all three wordings for 13 of 38 facts, versus six with Core. Thirty queries missed across all 18 configurations. The INT8 SQLite hybrid had the same top-ten success set as float32.
- **German stemming did not dominate.** On this mixed corpus SQLite Porter + E5 hit 72, German + E5 71. A single German tokenizer across every source is not justified by [the earlier single-manual result](2026-12-22-german-fts5-retrieval.md). DE and EN mean one fixed analyzer over the entire collection, not language detection.
- **Cross-language retrieval remained the hardest task.** Core hit 7/38 translated questions, the German hybrids 14/38, the best reranked run 15/38. For that run, English questions against German material hit 11/16; German questions against English material hit 4/22. Language direction is confounded with document type, terminology and identifier density. This is not a language leaderboard.
- **Reranking mattered more here than in [C](2026-12-22-semantic-passage-retrieval.md).** LanceDB EN went from 35 to 57 hits at one and from 70 to 76 at ten. Against Core that last run gained 21 top-ten hits and lost five. SQLite German went from 34 to 55 at one and 71 to 73 at ten. For example, both reranked DE hybrids found the DPMA synthetic-fuels passage first for the English question that Core missed. This does not make the additional model cheap; no interactive latency measurement here.

## Results

All queries below search **one mixed collection**, without specifying a source. Columns 1/5/10 count queries with any labelled hit out of 114. MRR is truncated at ten. Short/native/cross count top-ten hits out of 38 each. Other@1 counts top results from a different document than the reference, not necessarily incorrect answers. CE = cross-encoder. Title = additionally prefix the source title in the lexical branch only, not the vector or literal test.

| Configuration | 1 | 5 | 10 | MRR | Short | Native | Cross | Other@1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Public Core | 33 | 48 | 60 | 0.3519 | 27 | 26 | 7 | 27 |
| SQLite Porter | 33 | 49 | 57 | 0.3546 | 27 | 26 | 4 | 29 |
| SQLite German | 30 | 48 | 56 | 0.3394 | 28 | 24 | 4 | 27 |
| LanceDB DE | 30 | 49 | 57 | 0.3427 | 27 | 26 | 4 | 28 |
| LanceDB EN | 32 | 49 | 56 | 0.3504 | 26 | 26 | 4 | 27 |
| E5 only | 41 | 57 | 67 | 0.4274 | 28 | 26 | 13 | 19 |
| SQLite Porter + E5 | 34 | 60 | 72 | 0.3998 | 29 | 29 | 14 | 28 |
| SQLite German + E5 | 34 | 58 | 71 | 0.3983 | 29 | 28 | 14 | 25 |
| SQLite German + E5 INT8 | 34 | 58 | 71 | 0.3983 | 29 | 28 | 14 | 25 |
| LanceDB DE + E5 | 35 | 57 | 71 | 0.4013 | 29 | 28 | 14 | 24 |
| LanceDB EN + E5 | 35 | 59 | 70 | 0.4000 | 28 | 28 | 14 | 26 |
| SQLite German + E5 + title | 39 | 61 | 73 | 0.4317 | 30 | 29 | 14 | 26 |
| LanceDB DE + E5 + title | 39 | 60 | 72 | 0.4260 | 30 | 28 | 14 | 25 |
| SQLite Porter → CE | 45 | 59 | 63 | 0.4502 | 30 | 29 | 4 | 27 |
| SQLite German → CE | 44 | 58 | 62 | 0.4392 | 29 | 29 | 4 | 22 |
| SQLite German + E5 → CE | 55 | 69 | 73 | 0.5342 | 30 | 28 | 15 | 11 |
| LanceDB DE + E5 → CE | 56 | 71 | 75 | 0.5473 | 30 | 30 | 15 | 11 |
| LanceDB EN + E5 → CE | 57 | 72 | 76 | 0.5561 | 30 | 31 | 15 | 12 |

## Failure cases that change the design

1. **Wrong model.** For `EcoWebServer storage temperature`, Core put the expected −25 to +75 °C row first (M15 p. 32). Both German hybrids ranked the Y-360 row, −10 to +50 °C (M16 p. 5), above it. Both rerankers then picked the right manual but a temperature-input module instead of the storage range; the right passage fell to fifth. Adding a product name to lexical text alone did not solve this.
2. **Identifier promotion can bury the answer.** For “What storage temperature range applies to the Y-360?”, the right line in M16 lacks the product name. In SQLite German it moved from 7 to 27 after the literal guard, in LanceDB DE from 9 to 34. A top-20 reranker could no longer see it. An exploratory **post hoc** check also counted exact occurrences in source titles for mixed queries only, leaving code-only filtering alone. Those ranks became 6 and 8. This raised SQLite German hybrid hits from 71 to 76 and LanceDB DE from 71 to 75, but displaced a valid grant amount in LanceDB. A year is not a product identifier. Do not equate title matches with quoted evidence.
3. **Right source, wrong measure.** Asked in German about 2021 patent filings, both German hybrids put 10,577 utility-model applications first (B02 p. 19) instead of 58,568 patent applications (p. 8, rank 3). CE moved the right passage to fifth. Adding one additional verified prose reference for each of the 2015 and 2021 totals did not change the single-fact top-ten counts. Other valid alternatives may remain unlabelled.
4. **Known source and comparison questions.** On a 30-query diagnostic subset from ten facts, supplying the correct source before both searches raised hits from 11 to 15 for both German hybrids. No out-of-scope ID was returned. For the three answerable two-document questions, both hybrids and their CE variants found both required references at ten only for PF31 (function and setting), not for the two temperature ranges or the two annual patent totals. A post hoc split into the two already written native questions with five slots each, even with correct source filters, still completed only PF31. This is a tiny diagnostic, not an automated decomposition test.
5. **No answer.** All configurations returned empty lists for eight absent technical identifiers after their normal guard, but all returned candidates for all four deliberately unsupported prose questions, such as a patent office's lunar landings. Retrieval alone does not establish support. No answers were generated or graded.

## LanceDB on object storage

The owner wants LanceDB kept as a supported direction in its own right, especially for S3, not only as a fallback past a local row-count threshold. This is a design input, **not** a claim that Knowflake already supports remote bundles. Standard SQLite in this comparison opens a local file; that does not rule out specialized replication or virtual file systems.

**Separate transport probe:** used the [LanceDB 0.42.1 Python package](https://pypi.org/project/lancedb/0.42.1/) and its `connect("s3://…", storage_options=…)` path against a loopback-only Moto 5.2.7 S3 emulator in an isolated network namespace. A clean process environment, fake test credentials and a synthetic dataset only. No real bucket, real credentials, original text, production vector or external upload.

1. Process A created a table with three synthetic rows, two editions, three-dimensional vectors and an FTS index. The emulator reported nine objects, four under the index path.
2. Process B reopened that URI and found the requested edition through both branches. An excluded edition had the closest vector. Both searches returned the expected eligible ID first.
3. Process C appended a fourth row and immediately found its text and nearest vector. Object count rose to twelve.
4. Process D reopened independently and found the new row through both branches. The prior edition-filtered checks still passed.

This is evidence that the embedded client can use the S3 protocol for these operations, **not** a live AWS test, multi-writer test, cost/latency measurement, or an end-to-end remote citation flow. The installed SDK's `connect` docstring distinguishes fresh opens from existing readers: by default existing readers do not periodically check for external writes. Writer coordination and freshness need separate decisions.

Under [ADR 0002](../adr/0002-portable-storage-and-rebuildable-indexes.md), the index remains disposable. Its object-store copy can contain searchable text and vectors. Uploading it is a separate data-sharing decision; a bucket must not silently become the authority for source preferences, access or citations. A client with the index alone still needs authorized access to the matching evidence.

## Evidence and method

- New to the retrieval benchmark, not necessarily new to earlier conversion screening: 12 PDFs, 1,326 physical pages, content mapped on 1,318 nonempty LiteParse pages, 20,890 passages and nested rows, 21 list-context children. See the [frozen corpus catalogue](2026-12-19-conversion-corpus-and-tools.md). Used LinuxCNC Developer (M08), MR-JET Function (M09), MR-J5 Object Dictionary (M10), MR-JET-G Parameters (M13), EcoWebServerIII (M15), Y-360 (M16), DPMA reports (B02/B03), ECB minutes (B06), Active Travel England accounts (B12), federal form instructions (P01), supplier test plans (Q03). The actual M10 and M13 title pages say **Object Dictionary** and **Parameters**, not the earlier catalogue's troubleshooting labels.
- Verified original SHA-256 digests and physical page counts. Source questions and anchors came from original PDF text via PDFium, not retrieval results. Used the earlier LiteParse screen copies with UTF-8 page offsets, not the integrated converter. Ingested as separate sources with excerpt coverage, no archived originals and no automatic preference. Public Core baseline via `Bundle.search(..., passages=True, limit=10)` without source restriction. In a separate copy explicitly promoted the one capture of each source and resolved all 41 labelled citations to the expected source, physical page and anchor text. This checks citation continuity, not competing-edition selection.
- 40 hand-selected facts with three wordings each: short, natural question in the language of the reference passage, and a translated question. Mixed-language documents were not assigned one language per file. Match preselected anchors in a single body on the intended page and source after case, punctuation and whitespace normalization. Prefer contained matches to enclosing tables. 35 facts have one labelled target, three have two. Two facts had split evidence (M15 battery shelf life and B03 World IP Day): no single matching body. Exclude six formulations and one dependent comparison, not count them as ranking failures. Of 136 total inputs, 114 single-fact queries, three comparisons, eight absent identifiers and four unsupported prose controls are evaluated separately. Same-fact wordings are correlated. Single researcher, no blind second annotation.
- Labels and cases were fixed before scoring. Cases SHA-256: `f83bb74ec2aab134a29208537d260116b6789d8f2ca79d0f5ba873316276d39d`. The ranking variants are exploratory, including title and scope diagnostics. No engine was trained on the answers. Known-location recall can penalize other correct sources, and a hit does not demonstrate that its snippet alone justifies an answer.
- As in [C2](2026-12-22-sqlite-vec-retrieval.md), up to 25 lexical and 25 exact dense candidates; reciprocal rank fusion over their union, constant 60, literal check on the original heading/body. Standalone controlled searches also use up to 25. SQLite used FTS5 with Porter or the [German tokenizer](2026-12-22-german-fts5-retrieval.md) and vec0 cosine. LanceDB ran both searches in the same local table for each variant, with stemming and no stop-word removal. Float32 dense top-25 scores for every query matched exhaustive NumPy within 0.000003. Quantized SQLite used per-vector signed INT8. Optional CE rescored only the first 20 guarded candidates and reapplied the guard; no new IDs. Public Core has different fallback and identifier semantics. These benchmarks are not API-equivalence tests.
- ARM64, Python 3.12.8, SQLite/APSW 3.47.1, sqlite-vec 0.1.9, LanceDB 0.42.1, PyArrow 27.0.0, NumPy 2.5.5, pypdfium2 5.15.2, ONNX Runtime 1.32.0, Tokenizers 0.22.2. Same pinned E5-small and mMARCO INT8 artifacts as C, 192-token budget, document batches, queries encoded individually. Batched 4,016 distinct query/text pairs for CE. Core source checkout `617b395`. No network for corpus handling or inference; scratch only. No documents, vectors or private paths in this report.

**Design implication:** keep a lightweight SQLite Core, allow a local semantic configuration, and treat LanceDB local/S3 as a separate optional backend with one active retrieval backend per search. Before implementation, define where evidence lives, how an eligible snapshot is selected, how requests preserve source/edition/privacy rules, and how to prove a comparison has adequate support from every requested source. No ADR, dependency adoption, access grant or implementation is implied.
