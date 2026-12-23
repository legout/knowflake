# Research C: local semantic and hybrid passage retrieval

22 December 2026 · Research only. **Keep SQLite as the dependency-free default.** For an optional semantic mode, test one LanceDB table with German BM25 and E5-small vectors on unseen sources next. The important choice here was when to cut the merged list, not just which engine to use. No product, dependency, ADR or migration decision.

## Can one database serve both searches?

Yes for this experiment. In one local LanceDB table we stored the row key, capture ID, search text and embedding. We ran both LanceDB's built-in hybrid search and two explicit searches on that same table. Both requested 25 candidates per branch. The second approach retained the **whole union** until after fusion and identifier handling. This needed neither a separate SQLite index at query time nor a separate vector store. A second table with the list representation was used only as an alternative experimental condition.

Compared with the public Core baseline, the full union with list context found the labelled passage in the top ten for **75/88 instead of 66/88** queries (85.2% vs 75.0%). It gained nine without losing a Core top-ten hit. At rank one it gained 15 but lost five. Both formulations succeeded in the top ten for 32/44 facts instead of 24/44. Six of the nine new hits were natural-language questions: 29 → 35 of 44 (65.9% → 79.5%). Code, terminology and table top-ten counts changed from 28/34, 31/42 and 7/12 to 31/34, 35/42 and 9/12.

**Reading both tables:** 1/5/10 count queries with a labelled hit out of 88; MRR is truncated at ten. R5/R10 are mean recall percentages across all labelled targets per query. Short/long are top-ten hits out of 44 each. Gain/loss is paired at ten versus Core. All rows include identifier handling. “Single” encodes one query at a time; “batch” encodes queries together by length. Documents always use batched encoding.

| Configuration | 1 | 5 | 10 | MRR | R5 | R10 | Short | Long | Gain/loss |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Native hybrid, batch | 49 | 70 | 74 | 0.6647 | 79.0 | 83.5 | 40 | 34 | 9/1 |
| Native hybrid, single | 48 | 69 | 74 | 0.6573 | 77.8 | 83.5 | 40 | 34 | 9/1 |
| Native hybrid, single + list | 50 | 70 | 74 | 0.6725 | 79.0 | 83.5 | 40 | 34 | 9/1 |
| Full union, single | 46 | 69 | 75 | 0.6498 | 77.8 | 84.7 | 40 | 35 | 9/0 |
| Full union, single + list | 49 | 70 | 75 | 0.6706 | 79.0 | 84.7 | 40 | 35 | 9/0 |

- **Why the union matters:** for the question about status `16#8382`, the priority parameter error on p. 958 ranked 23rd in the German lexical branch and was absent from the dense top 25. The controlled union ranked it 44th before literal promotion, first afterwards. The built-in hybrid top 25 did not contain it; applying the rule afterwards could not recover it. The first result instead referenced `16#80B1`. Native and controlled tie ordering can also differ.
- **Why lexical promotion is not a cure:** for `1214C Merker Byte` the p. 1258 row says 8192 Byte but inherited a 1212C heading. With list context the full union ranked it fifth before promotion and 21st afterwards. Fixing associations in the reading copy matters more than rewarding that erroneous heading. All four absent-code probes produced candidates before the rule and none after it. These four are not a general abstention test.
- **Known working-memory trap:** in the single-query full union for `1214C Arbeitsspeicher`, the p. 31 child (150 kB) moved from sixth to first with list context. The 200 kB row on p. 1270 belongs to 1215C and moved from first to **second**, not out of the results. The natural-language formulation already ranked the right child first. Finding an ID does not repair or validate the displayed evidence.
- **Remaining misses:** of the 88 questions, the two 25-result branches with list context found labels in both lists for 65, only in BM25 for six, only in E5 for seven, and neither for ten. Of 13 top-ten misses, only three were still available to rerank (14th, 15th, 21st). Four of the 15 misses shared by all eleven fixed lexical controls in B were recovered: diagnostic-buffer capacity, the DECO bit pattern, mail completion outputs and the PtP REQ edge.
- **Engine checks:** on the plain representation, the LanceDB exhaustive cosine top-50 sets matched all 4,800 reference positions by membership across 96 batched queries, not necessarily order. Scores agreed within 0.0001. All 96 lexical top-50 sets matched B. In a separate 181-row excerpt table, prefiltering by preferred, old or explicit new capture returned ten of ten from the requested edition. History returned two old and eight new. This verifies candidate scope on those inputs, not preference resolution, permissions or integration with Core.

## Controlled comparison

The following uses B's recorded lexical candidates and a separate exhaustive vector reference. Queries were batched. CE denotes pairwise cross-encoder reranking of up to 20 candidates, with the identifier rule reapplied. The CE rows do **not** rerank the single-query table above.

| Configuration | 1 | 5 | 10 | MRR | R5 | R10 | Short | Long | Gain/loss |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Core API | 39 | 61 | 66 | 0.5515 | 68.2 | 73.9 | 37 | 29 | 0/0 |
| SQLite + list | 41 | 63 | 67 | 0.5724 | 70.5 | 75.0 | 38 | 29 | 1/0 |
| LanceDB DE | 36 | 62 | 68 | 0.5388 | 69.9 | 76.1 | 38 | 30 | 3/1 |
| Blink | 31 | 48 | 56 | 0.4397 | 54.0 | 63.1 | 34 | 22 | 5/15 |
| E5 | 42 | 68 | 70 | 0.6023 | 76.7 | 79.0 | 37 | 33 | 10/6 |
| E5 + list | 43 | 68 | 70 | 0.6098 | 76.7 | 79.0 | 37 | 33 | 10/6 |
| SQLite + Blink | 30 | 63 | 67 | 0.5045 | 69.9 | 75.0 | 39 | 28 | 3/2 |
| SQLite + Blink + list | 33 | 64 | 67 | 0.5271 | 71.0 | 75.0 | 39 | 28 | 3/2 |
| SQLite + E5 | 45 | 69 | 73 | 0.6332 | 77.8 | 82.4 | 39 | 34 | 7/0 |
| SQLite + E5 + list | 48 | 69 | 73 | 0.6550 | 77.8 | 82.4 | 39 | 34 | 7/0 |
| LanceDB DE + E5 | 50 | 71 | 75 | 0.6742 | 80.1 | 84.7 | 40 | 35 | 9/0 |
| SQLite → CE | 50 | 66 | 67 | 0.6473 | 73.9 | 75.0 | 36 | 31 | 3/2 |
| SQLite + list → CE | 53 | 67 | 68 | 0.6700 | 75.0 | 76.1 | 36 | 32 | 4/2 |
| SQLite + Blink + list → CE | 51 | 65 | 67 | 0.6488 | 72.2 | 74.4 | 37 | 30 | 3/2 |
| SQLite + E5 → CE | 49 | 72 | 74 | 0.6619 | 81.3 | 83.5 | 39 | 35 | 10/2 |
| SQLite + E5 + list → CE | 51 | 72 | 74 | 0.6751 | 81.3 | 83.5 | 39 | 35 | 10/2 |
| LanceDB DE + E5 → CE | 49 | 71 | 74 | 0.6615 | 80.1 | 83.5 | 39 | 35 | 10/2 |

Blink was cheap but lost 15 Core top-ten hits on its own. E5 alone gained ten and lost six. The controlled LanceDB DE + E5 combination retained all 66 Core hits and added nine. The SQLite combination added seven. A two-query gap on one manual does not establish a general engine advantage.

The most first-place hits came from **reranking lexical results without any vector index** (53/88 with list context), but only 68 top-ten hits. On controlled LanceDB DE + E5, CE rescued one and displaced two top-ten hits. Omitting the second literal promotion gave 47 first and 73 top-ten hits there, versus 49 and 74 with it. No clear case for always paying for this extra pass.

## What was held constant?

The [Research B reference set](2026-12-22-lexical-passage-retrieval.md#reference-set) is unchanged. The regenerated ordered ID, citation, physical page, heading and body input matched its frozen SHA-256, as did the questions and labels. Same historical M03 V4.6 German pilot, not the integrated converter in #51. Same 25,662 eligible rows, no other editions in the main index. Reused the public Core top ten and controlled SQLite Porter, SQLite Porter with list context, and LanceDB German FTS top 50 from B. Reproduced their reference ranks and aggregate metrics before comparison.

- **Targets:** 44 addressable facts × two query forms = 88 ranked queries. There are 47 labelled targets, not exhaustive relevance judgments. Four queries about two split facts remain unscorable as single-target retrieval. Four absent identifiers and four separate edition checks are controls, not hits. Ranking an ID is not answer verification. This is a paired exploratory comparison on a known manual, not a held-out evaluation.
- **Representation:** heading, newline, body; “+ list” inserts the nearest parent list item for the same 310 children as in B, for both retrieval branches and the pair scorer. No parent text in the identifier check. Embeddings were computed once per distinct input string across both conditions (22,180), then expanded back to every original ID. No collapsing of duplicate candidates, rewriting evidence, synthetic summaries, extra retrieval fields or changes to passage boundaries.
- **Dense retrieval:** model-specific tokenization, at most 192 tokens per input, normalized float32 vectors, exhaustive dot product over all rows, stable original row order on ties. No approximate vector index. E5 uses the prescribed `query: ` and `passage: ` prefixes, attention-masked mean pooling, then L2 normalization. Blink uses Model2Vec's static mean embedding, no prefixes. This compares two deployable configurations, not identical vocabularies or training objectives.
- **Budget:** up to 50 lexical or 50 dense candidates for a single branch. Controlled hybrids take up to 25 raw candidates from each branch, sum `1/(60 + one_based_rank)` per ID (RRF), then sort descending with stable lexical-first ties. Overlap reduces the number of unique candidates. No refill. These are offline experiments, **not** a proposal to run two permanent search databases.
- **Identifier policy:** same as B, stable promotion of matches to any query identifier against the original heading or body and rejection of nonliteral candidates for identifier-only queries. Apply after retrieval or fusion. For reranking, score up to the first 20 of those candidates as (question, passage) pairs, sort by descending cross-encoder logit, then repeat the same stable prioritization unless noted. Reranking is not allowed to introduce a new ID. No model-specific threshold, tuned fusion weight or trained relevance layer.
- **Truncation:** 922 of 22,180 unique E5 inputs exceeded 192 tokens, including 9 of 47 original labelled targets. For 20 of the 88 questions at least one labelled pair exceeded the cross-encoder limit. This can hide decisive text; it does not mean every such answer was truncated. These are bounded CPU settings, not the models' best possible scores.

## Cost and sensitivity

- One shared four-core ARM host, low priority, affinity to three CPUs, up to three ONNX intra-op threads. Concurrent work and contention varied. Elapsed document encoding including model and tokenizer load was 636.7 s for E5 (process peak about 1.16 GiB). Blink took 3.8 s to load and 13.8 s to encode. These are one-off observations for both representations together, not a controlled throughput ratio.
- Dense float32 matrices for one representation were 26.28 MB for Blink and 39.42 MB for E5. The plain LanceDB research table with E5, text, keys and FTS occupied 45.60 MB by summed file length. This excludes original evidence, application metadata, model files and a vector ANN index. The exhaustive in-memory dot product plus stable sort took median 3.64 and 4.64 ms of process CPU per query for Blink and E5 respectively.
- Median warm single-query encoding across 96 inputs took 0.035 ms wall for Blink and 12.9 ms for E5. The two explicit same-table searches and fusion took median 111 ms wall without context and 116 ms with it, excluding query encoding, identifier handling and validation. Warm CE scoring of 20 lexical candidates took median 2.27 s wall across 17 sampled queries with full lists. These component timings are **not** end-to-end search latencies or a comparison with Core.
- Batching affected quantized E5 rankings. Keeping document vectors fixed and switching only to single-query encoding changed dense top-ten hits from 70 to 73 and SQLite + E5 first-place hits from 45 to 41 (73 top-ten hits in both). The 17 single-request CE checks reproduced the same first IDs and top-ten hit outcomes as the batched lexical + list CE run. Do not select among close variants without testing the serving pattern.

## Reproduction boundary

Linux ARM64 (Neoverse N1), Python 3.12.8, NumPy 2.5.5, ONNX Runtime CPU 1.32.0, Tokenizers 0.22.2, Model2Vec 0.13.0, LanceDB Embedded 0.42.1, PyArrow 27.0.0. Public weights downloaded at pinned revisions and checked against provider file hashes. No remote inference or remote model code. Corpus, search terms and vectors stayed on the host. Read-only inputs, isolated scratch and packages, network disabled for document processing and search. Private cases, measurements and reproduction scripts stay outside the repository.

| Role | Model and pinned source | Artifact | Weight MB |
|---|---|---|---:|
| Static, 256 dimensions | [Blink multilingual 64M INT8](https://huggingface.co/minishlab/blink-multilingual-64M-int8/tree/6221f95907a4522e78e9e7663ec65bf86edcffa7) | `model.safetensors` | 64.0 |
| Contextual, 384 dimensions | [Multilingual E5-small](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3) | `onnx/model_qint8_avx512_vnni.onnx` | 118.3 |
| Pair ranking | [mMARCO mMiniLMv2](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/tree/1427fd652930e4ba29e8149678df786c240d8825) | `onnx/model_qint8_arm64.onnx` | 118.6 |

The E5 export's filename names an x86 target; the graph ran on the ARM CPU execution provider. No claim of parity with floating-point weights. Tokenizers, runtime, vectors and other files are additional to the weight sizes.

**Next:** freeze new facts on a second manual and a different document type before inspecting results. Compare the public baseline, lexical + list, that same lexical path with CE, and a single-table full union with E5. Judge alternative valid evidence, wrong entities and unsupported questions explicitly. Check real identifier, citation and edition behavior on the integrated reading copy before considering a backend contract. No automatic size threshold, ANN, incremental updates, production validation, general language coverage or adoption follows from this pilot.

[Research C2](2026-12-22-sqlite-vec-retrieval.md) compares sqlite-vec, resident NumPy and LanceDB through one million rows. With the same FTS5 candidates, the float32 vector engines had identical top-ten hit outcomes on M03.
