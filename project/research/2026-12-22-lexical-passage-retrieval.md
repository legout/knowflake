# Research B: lexical retrieval on a German technical manual

22 December 2026 · Research only. The question is whether changing the lexical engine finds better supporting passages than the [current search](../../packages/knowflake/src/knowflake/index.py). This uses the same M03 pilot as [Research A](2026-12-22-passage-storage-benchmark.md), **not** the integrated PDF converter under verification in #51. It is not a migration proposal.

## What changed the answer?

For `1214C Arbeitsspeicher` the public Core API ranked the 200 kB row on physical p. 1270 first. It belongs to **1215C**. The pilot incorrectly attached a 1214C heading to this row. None of the ten returned bodies contained 150. The correct statement on p. 31 ranked first for the full German question asking how much working memory the 1214C now has. Both statements were independently identified in the [original pilot](2026-12-19-conversion-pilot.md).

On p. 31 the list parent names the property and its children give each CPU and capacity. As a **post hoc** experiment, the search representation of each indented child gained its nearest preceding, less-indented list item in the same contiguous list, on the same page and heading path. A non-list block resets the stack. No model-specific strings, numbers, page numbers or labels were used in the rule. This affected 310 children of 117 parents on 76 pages. Stored text, identifiers, byte ranges, citations and gold labels stayed unchanged.

With Porter and equal weights, the expected child moved from rank 15 to 1 in the controlled short-query comparison. The incorrect 200 kB row **remained second**. This repairs retrieval for one known example, not the underlying association. The second affected fact was on p. 429: ranks 2 → 1 and 6 → 2. No other first-relevant rank within the top ten changed. Validate this idea on new lists before adopting it. A better rank does not prove that the rendered evidence establishes the relationship without its context.

## Reference set

- 46 source locations on 46 physical pages, each with a short query and a natural-language formulation. Expectations were written from the original German V4.6 PDF, checked against its digest and PDFium bounded text, before running search. These are known-item questions, not a random sample. One researcher, no blind second annotation.
- Map each reference to an actual quoted passage using physical page plus preselected anchors. Ignore case, spacing, punctuation and HTML markup in anchor matching, except require the exact identifier for REAL_TO_SINT to exclude LREAL_TO_SINT. Prefer a specific matching row or text over its enclosing table. Freeze the resulting labels before retrieval. Of 44 addressable facts, 41 have one target and three have two.
- Two facts have no single supporting passage in this reading copy. Conversion separated the instruction name from the conversion result on p. 282 and the code 0x8091 from its meaning on p. 466. Keep these four queries out of ranking denominators. A page match alone can still look successful: Core found the right page first for three of those four queries.
- Four additional absent-identifier probes include a real part number with punctuation changed, a wrong suffix, an invented identifier and an absent hexadecimal-style code. Four separate Core edition-scope checks on the two-edition excerpt bundle bring the initial study to 100 cases (92 + 4 + 4). They are not 100 independent facts.
- Freeze checksums: query/anchor file `ad870add5f05d568de79065851314a87b2684d6ffd6a15abd608939474a77426`, mapped cases `4b3001f4db0134d8e4a1f5df2bb0cd9e9629ee3b2fa02517e717c9b750d3baa6`. Only aggregate evidence and public manual examples belong here. The local case set is retained for follow-up.

## Results with identifier handling

One row per configuration. **1, 5, 10** count queries with any labelled passage in the first k results, out of 88; **MRR** is mean reciprocal rank truncated at ten. **R5/R10** are mean percentages of all labelled targets retrieved per query, so they differ from hit rates. **Short/long** count top-ten hits out of 44 each. **Gain/loss** counts changed top-ten outcomes against Core, not net changes. The final three rows change the input representation and are exploratory.

| Configuration | 1 | 5 | 10 | MRR | R5 % | R10 % | Short | Long | Gain/loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Core API | 39 | 61 | 66 | 0.5515 | 68.2 | 73.9 | 37 | 29 | +0 / −0 |
| SQLite Porter | 39 | 61 | 66 | 0.5515 | 68.2 | 73.9 | 37 | 29 | +0 / −0 |
| SQLite Unicode | 38 | 61 | 65 | 0.5448 | 68.2 | 72.7 | 37 | 28 | +0 / −1 |
| SQLite Unicode, body ×3 | 39 | 60 | 68 | 0.5518 | 68.2 | 77.3 | 40 | 28 | +4 / −2 |
| SQLite Unicode, heading ×3 | 36 | 56 | 62 | 0.5147 | 63.1 | 69.9 | 35 | 27 | +0 / −4 |
| LanceDB default | 36 | 60 | 64 | 0.5321 | 68.2 | 71.6 | 37 | 27 | +0 / −2 |
| LanceDB plain | 35 | 58 | 64 | 0.5220 | 65.3 | 71.6 | 37 | 27 | +0 / −2 |
| LanceDB DE | 36 | 62 | 68 | 0.5388 | 69.9 | 76.1 | 38 | 30 | +3 / −1 |
| LanceDB DE + stops | 42 | 60 | 64 | 0.5668 | 67.0 | 71.6 | 40 | 24 | +4 / −6 |
| DuckDB default | 33 | 52 | 55 | 0.4664 | 58.5 | 62.5 | 33 | 22 | +1 / −12 |
| DuckDB plain | 38 | 60 | 65 | 0.5472 | 67.0 | 72.7 | 37 | 28 | +0 / −1 |
| DuckDB DE | 38 | 63 | 69 | 0.5537 | 70.5 | 77.3 | 38 | 31 | +3 / −0 |
| SQLite Porter + list context | 41 | 63 | 67 | 0.5724 | 70.5 | 75.0 | 38 | 29 | +1 / −0 |
| SQLite Unicode + list context | 40 | 62 | 66 | 0.5652 | 69.3 | 73.9 | 38 | 28 | +1 / −1 |
| SQLite Unicode, body ×3 + list context | 41 | 62 | 69 | 0.5706 | 70.5 | 78.4 | 40 | 29 | +4 / −1 |

- Core hit 66/88 (75.0%) in the top ten. Counting any target on the right page instead would give 70/88. Of its 22 misses, 15 were natural-language questions. Counting the four unaddressable cases as misses gives 66/92 (71.7%) end to end on these labels.
- Core hit 28/34 code-oriented queries, 31/42 terminology queries and 7/12 table queries. LanceDB DE hit 27/34, 34/42 and 7/12 respectively. DuckDB DE hit 28/34, 34/42 and 7/12. The groups are small and exclusive, not every code-oriented example is prose.
- DuckDB DE gained three top-ten hits without losing one on these labels. LanceDB DE gained the same three but lost one. The gains were the event count in the diagnostic buffer, the OPC UA diagnostic client and the certificate limit. LanceDB DE with stop-word removal got the most first-place hits but **fewer** top-ten hits than Core. Do not select a default from a one-to-three-query margin.
- Fifteen queries missed across all eleven fixed lexical configurations with literal handling. A separate generic German question-word stripping control on the current API changed 46 query strings and lowered top-ten hits from 66 to 61. This is not a case for stripping all function words.
- On the excerpt bundle, preferred-only, explicit old, explicit new and history returned 6, 3, 6 and 9 hits respectively, with exactly the expected capture sets. This checks **scope**, not factual support or competitor parity. No engine was allowed to pool editions for the main relevance test.

## Engines without literal handling

These are the same fixed configurations **before** the common identifier rule. The last column counts absent-code queries that returned at least one candidate, out of four. It does not measure false claims or verification.

| Configuration | Hit@1 | Hit@10 | MRR@10 | Absent codes returning candidates |
| --- | ---: | ---: | ---: | ---: |
| SQLite Porter | 36 | 64 | 0.518 | 1 |
| SQLite Unicode | 35 | 62 | 0.509 | 1 |
| SQLite Unicode, body ×3 | 35 | 67 | 0.515 | 1 |
| SQLite Unicode, heading ×3 | 33 | 60 | 0.476 | 1 |
| LanceDB default | 32 | 63 | 0.496 | 4 |
| LanceDB plain | 32 | 62 | 0.493 | 4 |
| LanceDB DE | 33 | 67 | 0.505 | 4 |
| LanceDB DE + stops | 40 | 63 | 0.551 | 4 |
| DuckDB default | 25 | 53 | 0.398 | 4 |
| DuckDB plain | 34 | 62 | 0.502 | 2 |
| DuckDB DE | 34 | 66 | 0.508 | 2 |

All four absent identifiers produced empty lists in Core and after the common rule. Without it, every engine family produced matches for at least one absent code. For example, punctuation folding can conflate hyphens and underscores. Keep an explicit identifier policy even when an engine supports stemming or hybrid search.

## Experimental boundary

- Linux aarch64, Python 3.12.8, SQLite 3.47.1, LanceDB Embedded 0.42.1, PyArrow 27.0.0, DuckDB 2.0.1 with the official core FTS extension (623ee80e0b), PDFium via pypdfium2 5.15.2. Isolated dependencies and scratch, read-only sources, network disabled for document processing and search. No changes to the earlier bundle or application. Core checkout 617b395, unchanged in packages/knowflake through 04b59a1.
- The Core baseline is `Bundle.search(..., passages=True, source_id="manual", limit=10)` with its real filters, identifier handling, fallback and validation. Controlled indexes received the same 25,662 target IDs, headings and indexed bodies; aliases were empty. They did not execute the Core validation, authorization or fallback pipeline. No cross-engine latency comparison follows from this work.
- SQLite FTS5 used Core's quoted OR query with heading/body weights 1:1, 1:3 or 3:1. Unicode means unicode61 without Porter. LanceDB and DuckDB received heading, newline and body as one field. LanceDB used its default, no stemmer or stop removal, German stemming only, and German stemming with stop removal. DuckDB used its default and two alternatives retaining ASCII letters, German umlauts, ß, digits and underscore, without accent stripping or stop removal, with either no stemming or German stemming. These are practical configurations, not identical token streams.
- Each controlled engine supplied up to 50 candidates. Preserve the engine order within groups, placing candidates with a literal occurrence of any query identifier in the **original** heading/body first. If the entire query consists of identifiers, discard nonliteral candidates. Use Core's identifier and boundary functions. This bounded rerank is not an implementation of Core's unlimited candidate path. The Porter control reproduced Core's first-relevant ranks censored at ten on this set, not necessarily every result or snippet.
- Each label specifies a supporting location, not every equivalent statement in 1,456 pages. Alternate valid evidence may count as a miss, same-page matches can be wrong, and a matching rank is not a verified answer. The two wordings of each fact are correlated; there is no independent test corpus. The context probe was motivated by a known miss. No claim about the integrated converter, English, embeddings, hybrid retrieval, permissions in other engines or general performance.

**Follow-up:** [Research C](2026-12-22-semantic-passage-retrieval.md) uses these frozen cases to compare local embeddings, single-table hybrid search and reranking. Add unseen facts from another source before adopting any ranking change.
