# Which conversion outputs survive a real Knowflake search?

**19 December 2026 · Local feasibility study, not a product decision.** [Candidate IDs and upstream references](2026-12-19-conversion-corpus-and-tools.md) · [Intake contract](../specs/2026-12-16-0001-document-ingest.md#d14--accept-converter-output-without-depending-on-a-converter). The main risk was not a crash. A correctly transcribed number became evidence for the wrong controller because the Markdown lost a section boundary.

## A falsifiable example: 100, 150 or 200 kB?

In the [May 2021 S7-1200 manual](https://cache.industry.siemens.com/dl/files/241/109797241/att_1066671/v1/s71200_system_manual_de-DE_de-DE.pdf) (M02, V4.5, 1,498 pages) the CPU 1214C has **100 kB** working memory, table 1-1, physical page 28. In the [November 2022 manual](https://cache.industry.siemens.com/dl/files/829/109814829/att_1120872/v1/s71200_system_manual_de-DE_de-DE.pdf) (M03, V4.6, 1,456 pages), the same cell on page 26 reads **150 kB**. The notice on page 31 confirms it. The dimensions remain 110 × 100 × 75 mm. Page 28 of M03 still contains 100 KB for a different property. These expectations were recorded from the source before comparing engines.

With separate excerpt bundles for Xberg, OpenDocKit and LiteParse, the Python passage query `1214C Arbeitsspeicher` found the new page-31 statement first after promotion. After rebuilding the index, the three old hits per bundle still resolved to their earlier locations and the same sampled text (up to 750 characters). This checks identity, not that every old hit answers the question. On the old excerpt LiteParse ranked the other table first. Docling also ranked the page-31 statement first on M03 alone.

On **all 1,456 pages** from LiteParse, the same query ranked a 200 kB row from page 1270 first. The original, visually checked, puts that row under **CPU 1215C**, not 1214C. Even the FTS query `"1214C" AND "Arbeitsspeicher"` returned only this wrong match. The exact phrase `"1214C hat jetzt"` returned page 31 with 150 kB. The correct text was present.

The full output represented sections A.6 and A.7 as table rows and running heads as italics. In the search index, the page-1270 row inherited the earlier heading A.6.5 for the 1214C. In a separate control bundle, restoring just the A.6/A.6.1 and A.7/A.7.1 heading pairs on pages 1257 and 1269, without changing any numbers, removed the wrong row from the strict query. The correct page-1257 table then ranked second; a different memory-related row on page 1259 still ranked first. **Section repair helps but does not solve ranking.** This does not establish a general repair rule or justify adding vector search.

## Inputs and boundaries

- Local snapshot: 93 primary files, 93 distinct SHA-256 digests, 320,896,207 bytes excluding companion files. L01 is one 800-pixel page image (facsimile 45, printed 9) plus a TEI reference, not the whole scan. L02 and L03 use DjVu files, not their HTML listings. L09 is the HTML entry. Dynamic links such as B11 can change. No redistribution clearance is implied. Local `snapshot.json` is authoritative, not the initial fetch log.
- Pilot: M02 pages 1/28/30/35; M03 1/26/28/31; M07 7/12; Q01 3; Q05 8; B01 1/2; P03 1/2. PDFium imported those physical pages into separate PDFs without rasterizing them. B07 HTML, B08 slides, B11 spreadsheet, O01 EML and L01 JPEG complete the 12 inputs. Checkpoints came from source renders, source text, native XML/MIME and the TEI, not from converter output. This is a spot check, not a reviewed transcription.
- Isolated Python 3.12 environments, Linux AArch64, four visible CPUs. Processing ran in separate Bubblewrap namespaces without network, with read-only public inputs and separate output directories. No remote vision or document uploads. Native runs used no OCR; separate German Tesseract 5.5.0 checks used the source JPEG and a 3× PDF render. These probes exercised individual engines, not the complete `document-to-markdown` workflow, Tabella, or a released `knowflake-convert`.
- Knowflake 0.2.2 wheel built from `7304a1bf8b6dae6152feeea83f61f349fb9dc618`, SHA-256 `fb7843f910d1606c61eb48cf0bb26e86d8be09e10e3500f2a68e5f0ebf4eb13d`. Used `Bundle.ingest`, `promote`, `search`, `resolve` and `index` with disposable bundles, no original archiving. For mapped PDFs the probe joined per-page output and computed UTF-8 byte ranges against that final text. Physical page numbers came from the selection list or full page sequence. Scope was excerpt or unknown, never certified complete. No image, chart or attachment authorisation was inferred.

## What the smaller probes established

| Method | Observation | Implication |
| --- | --- | --- |
| OpenDocKit 0.4.4 | Preserved the two S7 memory rows with HTML spans. Joined the first two measurements of Q01 into one row. Warned that B11 exceeded 100 columns and 500,000 characters, and that both O01 attachments were unread. | Useful structure and warnings, but HTML is not automatically a set of citable rows. |
| Xberg 1.5.5 | Kept the first two Q01 measurements separate. Knowflake resolved row 1 on page 3 with actual 12,28, nominal 12,20, lower and upper tolerance and deviation 0,08. Listed both text attachments. Corrupted the euro symbol after 119,94 in P03. | Keep cell-level and encoding checks even for apparently successful files. |
| LiteParse 2.26.0 | Fast page output; combined working and load memory cells in the excerpt. P03 retained the euro sign and the negative payment instruction. M07 recovered the zsync section on physical page 12 but formatted some prose as a table. | Candidate for first-pass PDF extraction, not automatic publication. |
| firecrawl-anydoc 0.2.5 | Split S7 headers from values. Returned a useful slide bullet. Requested OCR for B01 and P03; rejected the large worksheet at its XML node limit. | Explicit refusal is preferable to treating partial data as complete. |
| Docling 2.159.1 | M03 only, four pages. Preserved the working-memory row. Logged one dropped cell during table matching despite a successful final status. | Assess selectively on difficult pages; capture diagnostics, not only exit status. |
| Tesseract | Recovered the selected L01 phrase against TEI. On Q05, the scanned report contained the 2011–2018 mm interval, but OCR turned the ± in the 2000 mm tolerance into `=` in one line. The Knowflake query `2011` returned no hit in this output. | A text layer with only a running header does not establish page coverage. Verify signs and ranges visually. |

B11 illustrates why source-side counts matter. Its worksheet XML declared dimension A1 but contained a cell at APV1347. OpenDocKit stopped at June 2022; the Xberg Markdown stopped at 1948 Q3. The first three series codes were present in both. Neither output should be ingested as a complete workbook. The mixed bundle did retrieve the sampled patent count, board minutes, mail attachment text, historical phrase and the tax instruction. A match for `incidents` in the presentation was not by itself evidence for slide 2.

## Cost and scope of measurements

One observation per configuration, not a throughput ranking. Elapsed time includes Python imports inside the probe; peak resident memory is for that Python process, not all descendants. The host was shared and under memory pressure. M03 four-page excerpt, OCR off:

| Method | Seconds | Peak MiB | Markdown bytes |
| --- | ---: | ---: | ---: |
| anydoc | 0.106 | 35.9 | 4,444 |
| LiteParse | 0.149 | 52.6 | 4,676 |
| OpenDocKit | 2.685 | 156.8 | 6,777 |
| Xberg | 2.776 | 90.1 | 5,405 |
| Docling | 73.649 | 1,935.0 | 23,725 |

The first Docling attempt hit a 55-second deadline. The completed run had a longer deadline and the environment moved off memory-backed temporary storage. Do not extrapolate these timings linearly.

M03 SHA-256 `8a9cfb1a8ea26da7a371006793585e67c9fb73ec5b6918f8b05d464188a440d5`: without an explicit page limit LiteParse returned **1,000 of 1,456** pages and no page errors. At `max_pages=1600` it returned 1,456 nonempty units in 15.385 s, 471.3 MiB peak, 3,131,086 Markdown bytes. Ingest plus promotion took 18.002 s; the first passage query took 10.203 s before explicit resolution. The generated index held 25,662 passages and occupied 50,089,984 bytes. This is an observed latency, not a general estimate or a diagnosis of the bottleneck.

## Breadth check after the pilot

Two local runs screened the snapshot without OCR. The objective was to expose missing units and failure modes, **not** to certify the documents. The runs shared the machine; the per-file deadline was 40 seconds with a 3,800 MiB address-space cap for the screening processes. Matching pilot runs on unchanged originals were reused. The two DjVu inputs were explicitly selected after the probe initially picked up both the index and its scan. No password was attempted for the locked control.

| Method | Inputs | Nonempty Markdown | Empty | Error | Deadline |
| --- | ---: | ---: | ---: | ---: | ---: |
| LiteParse, PDFs only | 55 | 53 | 1 | 1 | 0 |
| Xberg, all formats | 93 | 84 | 3 | 3 | 3 |

- PDFium counted **11,584 pages across 54 readable PDFs**. F03 was encrypted. Both engines returned an empty text result on F07, an image control. Xberg also returned no text for the L01 JPEG and O06 header-picture fixture, rejected both DjVu files and exceeded the deadline on all three Siemens originals. It did finish the 1,387-page LinuxCNC manual. A deadline says nothing about whether more time would suffice.
- The LiteParse counts matched all 54 readable PDFs **after adjusting the cap**. M01 returned 1,600 of 1,644 pages at the first explicit limit, again without page errors. Setting the limit to the independently observed count produced 1,644 units. There were 77 empty text units across 14 PDFs. These need visual triage; they are not necessarily missing content. Xberg matched page counts on 51 PDFs, including 79 empty units in 14 PDFs. Neither count detects the missing body behind the Q05 header.
- Local `catalogue.csv` and `snapshot.json` identify the input files; `gold.json` records expectations. The two `*-summary.json` files supersede raw run logs for the screening totals. The local `results` directory contains **unreviewed candidates**, not authoritative reading copies. Keep originals, extracts and bundles outside version control.

## Comparison with `document-to-markdown` and a parsing follow-up

The installed skill and the skills checkout (last change to this skill: `418edb4`) agree on the PDF workflow. The checkout additionally routes EML, MSG attachments and interactive PDF fields to optional Xberg. It explicitly requires authorisation before opening mail attachments. The installed version does not contain `references/xberg.md`. Neither version makes OpenDocKit the Office default.

- **Reuse the decision process:** inspect native text and layout first, reuse usable regions, choose an engine per need, retain raw candidates, check the original and escalate only failed regions. Forcing all PDFs through LiteParse before structural parsing would be a regression. The skill already allows direct LiteParse for page-level outputs and Docling with native text for complex digital tables. Our measurements of individual Python packages are not a benchmark of the skill or of its pinned helpers.
- **Preserve the division of labour:** the skill produces a source-checked reading view and can use specifically authorised human or vision review. Its local receipts bind artifacts and original page selections. Knowflake needs consumable mapping against the *final* text and stable lookup after indexing. A receipt, an OCR score or a matched page marker alone cannot establish section ownership. Do not copy raw reports or turn an unattended candidate into a reviewed transcription.
- **Change the earlier proposal:** compare Office alternatives by failure case, not as a blanket replacement for anydoc. Do not assume useful PDF OCR means correct formulas, signs or checkbox states. Treat fields as data separately from a faithful reading copy. Under [ADR 0004](../adr/0004-independent-packages-in-one-uv-workspace.md), the optional converter must work without the skill or an agent host and must not write bundles.

### Does the original PDF contain enough evidence to recover section boundaries?

Used the installed skill's unmodified `render_pdf.py --inspect` on M03 physical pages 1257, 1269 and 1270, M07 page 12, Q01 page 3 and Q05 page 8. Q05 had 250 native characters and six image objects; the skill flagged visual content and reading order. Its `assemble_markdown.py` and `check_markdown.py --native` compared the three M03 pages before and after the following experiment. Both drafts had all three markers, no structural errors or warnings and 167 reported text differences each. This check is useful for review, not a way to choose the right hierarchy. No full skill acceptance, approved handoff or visual verification of every page is claimed.

A disposable offline probe inspected the embedded outlines of the 54 readable PDFs. **23 had usable outline destinations.** It reused the existing LiteParse output and tested one narrow pattern: a whole two-row pseudo-table must match an unambiguous numbered parent and child on the same physical page. Both titles, depths, order and native text at the two PDF bookmark coordinates must agree. On rotated pages or conflicting evidence it made no change. The prototype's crop window and pattern are experimental, not a general heading detector. It did not use product names, known page numbers or target values as rules.

The probe restored 12 heading pairs per Siemens edition (M01–M03), 36 pairs in total. Outside these exact replacements the page strings were unchanged. It made no other changes, including to M07's mixture of heading and ordinary prose in one table. This is not a recall or precision estimate: only the key transitions were checked against the original. Lack of a match must not be interpreted as a clean page.

A new Knowflake bundle from all 1,456 revised M03 pages indexed the 200 kB row under A.7 CPU 1215C instead of A.6.5 CPU 1214C. Page 1270 disappeared from the ordinary top ten and the strict query. **The ordinary top ten still did not contain the expected 150 kB working-memory answer.** For the strict query the correct 150 KB table on page 1257 ranked second behind a different property on page 1259. This reproduces the hand-edited control without hard-coded headings. The conversion fix prevents this particular false association; ranking and answer selection remain separate work.

## Recommendation for the next design discussion

1. **Start with a local PDF path and an explicit coverage check.** Compare expected and returned page IDs, not only exit status or count. Report blank, visual, omitted, failed and uncertain pages. LiteParse is a promising first pass on this host. Do not select one engine for all formats from these results.
2. **Test section boundaries before trusting search.** The next acceptance example should bind facts to the correct controller, heading, table and edition. Use A.6/A.7 as a negative control. Do not globally turn italic lines into headings or infer row ownership from proximity. Evaluate ranking and search cost separately from conversion fidelity.
3. **Escalate only where warranted.** Compare alternate table extraction on ambiguous rows and local OCR on visually dense regions with little text. Keep the original image, warnings and exact source location when a sign or cell association is uncertain. Investigate Xberg and OpenDocKit for Office/mail, with explicit truncation and attachment policy, before committing to a second path.
4. **Do not ship the probe.** No approval of a new runtime dependency, public format, automatic routing policy, core change or release follows from this study. A larger independent question set, actual shift handovers, multi-revision drawings and annotated complaint chains could change the selection. No overall accuracy, GPU comparison, production throughput or complete privacy audit is claimed.
