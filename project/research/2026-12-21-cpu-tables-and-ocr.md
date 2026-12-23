# CPU table extraction and local OCR — 2026-12-21

Research only. Does pdfplumber recover the relationships our faster parsers lost? Can local CPU OCR preserve technical details, including signs, without an external service? No product dependencies, routing policy or model distribution approved.

Linux aarch64, four Neoverse-N1 CPUs, Python 3.12.8. Separate temporary Python environment, read-only originals, local scratch, Bubblewrap network isolation during all document processing. Staged packages and model files separately. No embedded files opened or new PDF pages imported. Single runs on a shared machine, not a latency guarantee. No raw documents, images, model weights or parser outputs in Git.

## pdfplumber: exact grids, missing outer columns

Used [pdfplumber](https://github.com/jsvine/pdfplumber#extracting-tables) 0.11.11 with pdfminer.six 20260107. Default `Page.find_tables()` (lines on both axes), `Table.extract()` and row cell rectangles. Reused the [37 real targets and five negatives](2026-12-19-real-table-comparison.md) and their pixel-checked single-page inputs. One evaluator, known cases. Compared cells, not Markdown. Require the exact isolated value, the intact row key and an identifying header in the same table. Allow whitespace, line-wrapping hyphens, equivalent minus glyphs and grouped digits, not reordering chemical subscripts or inventing omitted labels. A spanning label must cover the target geometrically. For example, on L11 p. 254 the Sudan cell spans the 2021 row.

| Method | Positive pages with any table /37 | Correct lookup /37 | Manuals /17 | Reports /19 | Measurement /1 | Negative pages flagged /5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| pdfplumber | 37 | 18 | 11 | 6 | 1 | 2 |
| LiteParse 2.26.0, prior | 37 | 24 | 14 | 10 | 0 | 1 |
| Xberg 1.5.5, prior | 35 | 16 | 13 | 2 | 1 | 1 |

**35/37** had the target value in some cell. That overstates usable evidence by 17 lookups. The 18 passes were L06 pp. 66, 92, 134; L11 pp. 236, 254, 351; M03 pp. 26, 27, 333, 562, 958, 1258; M05 pp. 403, 798, 817, 923; M15 p. 10; Q01 p. 3. On the prior hard subset, pdfplumber passed 5/7 vs Docling's prior 7/7. No full Docling comparison.

- Five successes that LiteParse missed: L06 p. 92, M03 pp. 26–27, M05 p. 403 and Q01 p. 3. Only L06 p. 92 was also missed by Xberg. On M03 the two CPUs retained their 150 kB and 200 kB cells. Q01 retained the signed deviation `-0,15` for position 7.
- No B01 or B03 target passed. For example, B01 p. 79 kept the applications count but lost the state column and year grouping. On pp. 83 and 91 even the requested values were absent from the matrices. M09 and M13 lost row identifiers; M05 p. 670 split `button-7` across cells. L06 pp. 70 and 110 displaced subscripts. Chart and diagram pages L11 p. 75 and M09 p. 271 produced false tables.
- **72/72** [populated synthetic variants](2026-12-19-grid-parser-comparison.md) returned exactly one correct 4×3 matrix including header, `001`, `-5` and `+8`. Variations of one template, not 72 layouts. Four additional ruled controls also passed. The empty grid yielded blank cells. The borderless control yielded no table; switching both axes to `text` on that control recovered the cells with three extra blank rows. No tuning on real targets.
- The 42 excerpts took 12.44 s wall including imports and saving matrices and geometry, 11.20 CPU seconds, 79.7 MiB high-water RSS. After the grid batch, opening the full 1,456-page M03 with `pages=` and enumerating the six requested pages took 1.71 s; extraction and comparison took a further 1.34 s. All six returned the same matrices as the excerpts. Full-process high water 108.5 MiB including the separate source hash check. Do not extrapolate selective cost from small files.

## Raster comparison

Fixed 11 inputs: five image-text targets (Q05 pp. 1, 7, 8 and Q08 pp. 3, 28), a text-free graphic F07 p. 1, screenshot M05 p. 782, product table M03 p. 26, measurement Q01 p. 3, form Q01 p. 1 and two-column report B03 p. 21. Last five test raster recognition, not whether to prefer OCR over digital text. Verified original digests and zero attachments before rendering with pypdfium2 5.15.2. Identical RGB PNGs, 150 dpi except F07 (only 8×8 pixels at that scale; rerendered to 1,024 pixels on the long side). No native text supplied to either engine.

Used the [existing literal anchors](2026-12-20-native-extraction-comparison.md), NFC and whitespace removal only, plus visual checks against the source. Of 18 anchors, 11 are on image-text pages, four on the form and three on the two-column report. A phrase match does not verify its location, associated value or surrounding text. These are probes, not a transcription error rate.

### RapidOCR

RapidOCR 3.10.1, ONNX Runtime 1.32.0 CPU, packaged PP-OCRv6 small detection and recognition with the mobile angle classifier (31,749,509 bytes total), four intra-op threads and one inter-op thread. One engine, default detection and recognition settings, no word-box postprocessing. Examined returned text lines and their boxes. Kept the returned order.

- 11/11 image-text anchors in order on all five pages. All seven additional anchors present. Form order correct; the two-column page emitted the right heading before the marked left body phrase.
- Q05 p. 8 preserved both occurrences of `2000 mm ± 10 mm` and the `2011–2018 mm` interval (hyphen). It also read `SOLL` as `S0LL`. The earlier [Tesseract probe](2026-12-19-conversion-pilot.md) lost a tolerance sign under different conditions, not a matched speed or quality comparison.
- All five screenshot commands, including `torch-pulse 0.5`, survived. The lower drawing labels `D2 H8`, `D1 h11` and `+0,3` appeared on Q08 p. 28. This does not certify the dimension expression or the upper drawings. F07 returned two squares and a spurious `1`.
- The boxes for 150 kB and 200 kB aligned under their respective CPU labels; the `-0,15` box aligned with position 7 and the deviation heading; `030303` was opposite the order-number label. These are position observations, not reconstructed tables.
- Startup through engine construction took 2.40 s. After that the 11 calls including reading PNGs and saving lines, rectangles and scores took 84.86 s wall, 245.77 CPU seconds (2.90 cores on average), median 7.22 s/page, range 1.48–14.58 s. Process high-water RSS 591.3 MiB. Model sessions can initialize on first use; the first page is included. Some concurrent load including a separate model startup. Rendering excluded.

### LightOnOCR: full-page comparison stopped at the first timeout

[LightOnOCR-2-1B](https://huggingface.co/lightonai/LightOnOCR-2-1B), [noctrex community GGUF revision](https://huggingface.co/noctrex/LightOnOCR-2-1B-GGUF/tree/2c5eb6009ccfc10d7b12e99783d09b63a722405e), verified against the repository LFS SHA-256 digests. Q4_K_M (396,701,632 bytes) and Q8_0 (639,443,680 bytes) **both require** the separate F16 vision projector used here (819,313,024 bytes). llama.cpp 1.2.0 build 13368, `7b923e60a`; CPU only, four threads, no warm-up, 4,096 context, greedy decoding, seed 42. The runtime warned about a control token type override for `</s>`; results concern this build and conversion, not the reference Transformers implementation.

- Q4 `llama-server` with one slot and a private Unix socket, no TCP listener, image-only user message, maximum 2,048 generated tokens. A first readiness check missed the socket log line and stopped before sending a page; corrected that harness check. Server ready after 6.11 s (2,204,072 KiB high-water RSS at readiness, **not** peak inference RAM). First request Q05 p. 1 at 1,241×1,754: **no response by 300 s**. Cancelled, no page output scored. Neither a full timing nor evidence that all pages would fail. Did not continue to the ten remaining pages or the Q8 full-page batch. No matched full-page accuracy comparison.
- Diagnostic only: downscaled the same PNG to a 504-pixel long edge and used `llama-mtmd-cli`, media marker only, maximum 180 generated tokens. Finished in 115.42 s including startup. The runtime reported 71.77 s of image encoding alone. It recovered the title but repeatedly emitted `2009-04-07` instead of `2009-04-01`, checked on the original rendered footer. RapidOCR retained both printed dates on the larger input. Resolution, frontend and token cap differed; do not infer a full-resolution recognition failure from the smaller run.

### Matched regions, exploratory follow-up

After the timeout, selected two small regions using RapidOCR locations and checked them visually. These are **not** blind or independently detected regions. Used identical, unresized crops from the full-size PNGs for all three runs. Q05 p. 8 `(156,737,620,767)` is a handwritten-style tolerance line with traces of the preceding line clipped at the top. M05 p. 782 `(498,321,684,530)` contains five screenshot commands. Pixel boxes are left/top inclusive, right/bottom exclusive.

| Engine | Tolerance line, s | Five commands, s | Peak process RSS for the two CLI runs, MiB |
| --- | ---: | ---: | ---: |
| RapidOCR | 1.59 | 0.89 | Not measured separately |
| LightOnOCR Q4_K_M | 34.34 | 27.78 | 2,150 |
| LightOnOCR Q8_0 | 24.07 | 22.59 | 2,612 |

RapidOCR reused an engine after construction. Each LightOnOCR crop ran in a fresh `llama-mtmd-cli` process including startup, maximum 96 generated tokens, with measured encoding alone of 9.10–17.41 s. Q4 ran first. Do not rank quantizations or compute a steady-state speed ratio from these runs.

All three preserved the five commands, `2000 mm ± 10 mm` and `2011–2018 mm`. RapidOCR misread the short field labels as `S0LL` and `tST`. Both generative outputs recovered `SOLL` and `IST` but prefixed **different unsupported headings**, neither present on the source page. The real preceding line is the German/English problem-description label. Fragments at the crop boundary are a potential confounder; the output is still not faithful. No general hallucination rate inferred.

## Implications

- pdfplumber can contribute real complementary evidence on ruled tables. A table hit, an exact number or even perfect synthetic grids do not justify promoting the result without the key and header.
- RapidOCR is the strongest candidate here for a next local CPU OCR trial with retained boxes. Do not treat line order, model confidence or a digit on a graphic as verified evidence.
- This LightOnOCR configuration is a poor fit for a default CPU path on this host. Quantizing the language model does not remove vision encoding cost. No ONNX LightOnOCR, x86, GPU, cloud, other model revisions or alternative prompting tested. No automatic fallback or acceptance rule evaluated.

Local evidence fingerprints: SHA-256 over lines `<file SHA-256><two spaces><basename><LF>`; sorted basenames except the PNGs, which use run order. Real excerpts `6d82b2dca359311d3f128f4aa6d4e9619128f771e89ed403658a2363ae59e634`; 72 grids `b119f3e48ac5f2079132d822a0e2bcd0ebdf83db9510c7c095319cad962f9286`; PNGs (Q05-1, Q05-8, M05-782, F07-large, Q08-28, M03-26, Q01-3, Q05-7, Q08-3, Q01-1, B03-21) `04a3f30fef4ce9fb48e56fd1c41c3bc508d9a2775b6c22c1d5018e5a3d9c4ef5`; local scripts, sandbox and sample list `52342ef7fdefb98169610810b1ef3e5aa3e9a8a5817b3c20c632da589337b747`.
