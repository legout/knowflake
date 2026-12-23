# Research C3: German FTS5 retrieval and common-term costs

22 December 2026 · Research only. **German stemming closed the two-query hybrid gap to LanceDB on this manual.** SQLite FTS5 with a German Snowball tokenizer and the original vec0 float32 candidates found the same 75 of 88 labelled queries at ten as LanceDB DE + E5 in [C2](2026-12-22-sqlite-vec-retrieval.md). It found 48 at rank one, versus 49 for LanceDB. That is parity of top-ten outcomes on one known source, not interchangeable search results, latency or a new default.

## What changed the answer?

- Compared with the list-context Porter baseline, German stemming improved lexical top-ten hits from **67 to 69**, recovering the short diagnostic-buffer question and the certificate-limit question. Hybrid hits rose from **73 to 75**, adding the short diagnostic-buffer question and the question about reviewing logged OPC UA messages. No baseline top-ten hit was lost in either comparison. German hybrid retrieved 40/44 short and 35/44 natural-language cases, 31/34 code-oriented, 35/42 terminology and 9/12 table cases. The public Core result in [B](2026-12-22-lexical-passage-retrieval.md) was 66/88 without the list projection or dense branch.
- **Stemming, not simply umlaut handling:** changing only accent removal produced identical first-relevant ranks within each pair of Unicode controls and within each pair of German controls. Without stemming the hybrid still found 73. The E5 input and hits did not change.
- **Compounds:** adding parts only to documents kept lexical hits at 69 but exchanged three wins for three losses relative to German alone. Hybrid first-place hits fell from 48 to 47; top-five hits rose from 71 to 72. Adding parts to queries too lost three hybrid top-ten hits, including the `16#8382` priority error. The right passage was no longer in the merged candidates. Literal promotion cannot restore a discarded ID.
- **Common terms:** removing frequent words from German queries at the 10% cutoff left the same hybrid top-ten hits but cut first-place hits from 48 to 44. Lexical-only top-ten hits fell from 69 to 64. Keeping only the three rarest known plain terms left 55 lexical hits and 74 hybrid hits. Do not silently prune terms for all users.
- The two working-memory formulations still ranked the labelled 150 kB child first with German stemming, but the wrong 200 kB row remained second for the short hybrid query. Tokenization cannot fix the source's heading association.

## Paired results

Counts are out of 88, first by lexical rank (L) and then after fusion with the fixed dense branch (H). MRR is truncated at ten. The same 44 facts appear twice, once per wording. The 25 combinations below are exploratory comparisons, not independent samples or an estimate of out-of-sample gain.

| Tokenization | Query | L1 | L5 | L10 | L MRR | H1 | H5 | H10 | H MRR |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Porter | All | 41 | 63 | 67 | 0.5724 | 44 | 69 | 73 | 0.6326 |
| Porter | Stop list | 42 | 60 | 65 | 0.5692 | 41 | 69 | 73 | 0.6047 |
| Porter | DF10 | 38 | 58 | 64 | 0.5397 | 43 | 69 | 73 | 0.6221 |
| Porter | DF5 | 38 | 55 | 61 | 0.5230 | 43 | 68 | 72 | 0.6205 |
| Porter | Rare 3 | 35 | 54 | 55 | 0.4842 | 37 | 65 | 73 | 0.5682 |
| Unicode | All | 39 | 61 | 65 | 0.5539 | 44 | 69 | 73 | 0.6247 |
| Unicode | Stop list | 42 | 58 | 65 | 0.5665 | 43 | 68 | 73 | 0.6111 |
| Unicode | DF10 | 38 | 57 | 65 | 0.5406 | 46 | 69 | 73 | 0.6352 |
| Unicode | DF5 | 39 | 53 | 61 | 0.5282 | 46 | 69 | 72 | 0.6338 |
| Unicode | Rare 3 | 35 | 52 | 56 | 0.4791 | 38 | 67 | 72 | 0.5785 |
| German | All | 41 | 64 | 69 | 0.5774 | 48 | 71 | 75 | 0.6689 |
| German | Stop list | 42 | 62 | 66 | 0.5770 | 45 | 69 | 75 | 0.6343 |
| German | DF10 | 40 | 58 | 64 | 0.5507 | 44 | 71 | 75 | 0.6353 |
| German | DF5 | 40 | 57 | 61 | 0.5418 | 44 | 70 | 75 | 0.6359 |
| German | Rare 3 | 36 | 54 | 55 | 0.4971 | 38 | 68 | 74 | 0.5834 |
| German + document parts | All | 41 | 62 | 69 | 0.5721 | 47 | 72 | 75 | 0.6546 |
| German + document parts | Stop list | 42 | 63 | 69 | 0.5748 | 46 | 70 | 75 | 0.6417 |
| German + document parts | DF10 | 40 | 58 | 64 | 0.5442 | 45 | 70 | 75 | 0.6284 |
| German + document parts | DF5 | 39 | 56 | 61 | 0.5289 | 44 | 69 | 75 | 0.6243 |
| German + document parts | Rare 3 | 34 | 52 | 55 | 0.4788 | 37 | 68 | 73 | 0.5726 |
| German + parts on both sides | All | 34 | 60 | 66 | 0.5177 | 42 | 71 | 72 | 0.6210 |
| German + parts on both sides | Stop list | 37 | 61 | 67 | 0.5363 | 41 | 70 | 73 | 0.6080 |
| German + parts on both sides | DF10 | 35 | 56 | 62 | 0.5017 | 42 | 71 | 73 | 0.6151 |
| German + parts on both sides | DF5 | 33 | 50 | 55 | 0.4588 | 39 | 68 | 71 | 0.5799 |
| German + parts on both sides | Rare 3 | 30 | 49 | 53 | 0.4379 | 34 | 70 | 74 | 0.5540 |

## Cost of frequent words

The same 11-query panel as C2, including broad natural-language questions. Median process CPU milliseconds to return up to 25 lexical IDs from the standard SQLite binding, **Porter** for all sizes. Last column: median matched rows before limiting at 1M. Each experimental arm ran once for each query, rotating the starting arm. Separate counts outside timings. Index and query preprocessing, model and evidence work excluded.

| Query plan | 25,662 | 100,000 | 1,000,000 | Matches at 1M |
| --- | ---: | ---: | ---: | ---: |
| ORDER BY rank | 35.64 | 141.83 | 1542.76 | 298604 |
| ORDER BY bm25(ft) | 25.12 | 96.58 | 1009.93 | 298604 |
| rank, 64 MiB cache setting | 35.74 | 148.82 | 1664.81 | 298604 |
| rank, DF10 | 6.81 | 27.05 | 295.37 | 57789 |
| rank, Rare 3 | 0.89 | 2.77 | 25.55 | 4678 |

- The 100k and 1M fixtures repeat the same ordered manual rows with new IDs. They exaggerate ties and common-term frequencies. The 1M Porter file was 438.25 MB without vectors. Low priority, one pinned CPU on a busy shared host. For example, 1M rank versus explicit BM25 median elapsed times were 6.26 vs 5.08 seconds, not the CPU figures above. These costs are not a prediction for a million distinct documents.
- For the DECO question the OR expression matched 576,486 rows at 1M, versus 106,884 after DF10 and 1,285 with Rare 3. A narrow `Gen_UsrMsg` query matched 1,715 rows in every arm. Frequency filtering is fast because it changes the candidate set. The vocabulary and expression generation cost is not included; DF10 changed 42 of 96 Porter queries and 43 of 96 German queries on the real sample.
- `ORDER BY bm25(ft)` kept the **same ordered IDs** as `ORDER BY rank` in 96/96 real queries and all 11 queries at each larger size. The query plans differed: explicit BM25 reported a temporary B-tree for ordering while rank used the FTS virtual table's ordering. This result is for the default rank function; do not extend it to custom rank functions. Raising the SQLite cache target from the default 2,000 KiB to 64 MiB did not consistently help.
- Over all 96 real inputs rather than the broad panel, Porter median CPU was 8.32 ms with rank versus 6.27 ms with explicit BM25. In the separate APSW German probe the corresponding numbers were 2.68 and 1.91 ms, with 96 identical ordered lists. Different bindings, builds and cache conditions: **do not attribute that cross-run time difference to stemming**.
- **Actual query shape:** tested the current [PASSAGE_SEARCH](../../packages/knowflake/src/knowflake/index.py#L59) with the source filter, default visibility, original pilot index, projected columns and body snippets, without a result limit. Alternating the two orders across 11 questions yielded identical ordered tuples for all 71,716 returned rows. Median statement CPU including fetch fell from 251.72 to 195.83 ms (22%). This is the regular statement only, not a public API speedup. It does not time the other searches, validation or final hit assembly.

## Method and compatibility

- Reused [B's frozen questions and evidence](2026-12-22-lexical-passage-retrieval.md#reference-set) and [C2's protocol](2026-12-22-sqlite-vec-retrieval.md#measurement-boundary). Verified the capture, ordered inputs and cases against their previous hashes. 25,662 eligible rows, 310 children with search-only parent context. Historical German M03 pilot only, not the integrated converter. Four queries with split evidence excluded from ranking. No new gold labels. No claim about English, mixed-language search or other sources.
- All 96 original Porter top-25 lists reproduced C2 in order. The vector branch was the same saved vec0 float32 top 25 per original query, not fresh encodings of shortened questions. Its file hash was unchanged. Full union, reciprocal rank fusion with constant 60, lexical-first ties, then the common literal policy against original fields. Apply the same guard to the lexical list when scoring it alone. All 25 lexical and 25 hybrid configurations rejected all four absent-code probes after that guard. This is not a general abstention test.
- Linux ARM64, Python 3.12.8, SQLite 3.47.1 in the standard Python binding and APSW 3.47.1.0, libstemmer0d 3.0.1-1 German UTF-8. Isolated scratch, read-only originals, local processing without network. No production code, runtime dependency or index changes.
- Porter is `porter unicode61`; Unicode is `unicode61`. The German variant is an actual [FTS5 tokenizer](https://www.sqlite.org/fts5.html#custom_tokenizers) registered via APSW. Wrap unicode61 with diacritic removal disabled, stem alphabetic tokens through libstemmer, keep original byte spans. Non-alphabetic token strings pass through unchanged. Separately tested non-stemming Unicode with diacritics retained and German with default accent folding. German and Porter manual indexes occupied 12.35 and 12.85 MB respectively; German with document parts occupied 12.76 MB. Excludes tokenizer code, vocabulary helpers, vectors and evidence.
- Compound heuristic: alphabetic tokens of 10–48 characters; two component words of at least four characters each attested in at least three indexed rows. Allow no linking letters or `s/es/n/en`. Choose the largest product of component row frequencies, prefer a shorter link on ties, and add stemmed parts as alternatives at the original position, not as sequential tokens. 3,760 of 13,125 observed alphabetic types of length ≥4 split. The corpus vocabulary included extraction artifacts: even `Kommunikation` split into `kommunika` and `tion`. This is a cheap heuristic, not a linguistic dictionary.
- Plain queries use the Core quoted OR expression. The stop-list control omits the following lowercased words: `der die das den dem des ein eine einer eines einem einen und oder in im an am auf aus zu zum zur mit für bei von ist sind wird werden hat haben wie was welcher welche welches welchen wo wenn kann man`. DF10/DF5 omit terms present in more than 10%/5% of indexed rows. Rare 3 retains the three least frequent known plain terms plus unknowns. Only single-position alphabetic terms after edge punctuation removal are candidates for pruning. For colocated alternatives take the largest component document frequency. Do not remove codes; fall back to all terms if no known plain term or protected phrase remains. Statistics are from the whole single-edition index, not a scoped multi-edition query.
- **Compatibility probe:** the compound tokenizer highlighted the original bytes of `Arbeitsspeicher` for `Speicher`. Raw `"Speicher prüfen"` then matched `Arbeitsspeicher prüfen` too, but `"Arbeit Speicher"` did not match the compound as two positions. A malformed quote still failed. FTS matched both `102-IN-38` and `102_IN_38` for either spelling; the literal guard separated them. It also kept `E0257.` as a sentence-ending match and rejected `E0257.1` and `X/E0257`. An ordinary SQLite connection without the registered tokenizer could not query the German FTS table (`no such tokenizer: german`). It is not a drop-in replacement for the existing portable index.

## Decision boundary

Keep the dependency-free default. Test German stemming as an opt-in search representation on unseen German and mixed-language material before deciding on a tokenizer dependency. Keep compound expansion and frequency pruning out of the default. Consider the explicit BM25 ordering separately as a performance experiment, not as approval to change [Core](../../packages/knowflake/src/knowflake/index.py#L326). Current search filters before limiting, prioritizes literal identifiers, can re-search word-only hits, adds trigram fallback and validates preferred evidence. Neither a top-25 cutoff nor changed raw MATCH semantics satisfies [Spec 0003](../specs/2026-12-19-0003-passage-search-performance.md) by itself. This is not an installed API/CLI acceptance run.

[Research D](2026-12-22-cross-document-retrieval.md) tests these choices on 12 additional documents. The German-only advantage did not generalize to that mixed-language collection.
