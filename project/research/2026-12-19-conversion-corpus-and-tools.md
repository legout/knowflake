# Document conversion: candidate corpus and tools

**19 December 2026 · Research, not a specification.** The question is whether a local converter can preserve the evidence a reader needs, not which tool produces the most attractive Markdown. Production manuals, management documents and minutes are the priority. Transactional and private-document cases also exercise conversion for workflows outside Knowflake.

**Follow-up:** see the [local pilot](2026-12-19-conversion-pilot.md) for measured results. This catalogue records the earlier discovery pass, not the subsequent download or test status.

## What to try first

Start with the same files and independently marked facts, not a feature leaderboard. A small first comparison can draw **12 inputs** from the catalogue below:

- **M07 → M02 + M03:** start with a short German PDF, then compare two releases of the same controller manual. Check the title pages before assigning editions. Pick both a changed value and an unchanged passage manually. The LinuxCNC full manuals M04–M06 are a second scale check: range reads of the root PDF page trees gave 958, 1,347 and 1,387 pages respectively. M04/M05 share a language; M05/M06 do not represent an edition change.
- **Q01, Q05:** keep signs, decimal separators and tolerance columns together; separate a worked complaint from the surrounding guidance.
- **B01, B07, B08, B11:** report, minutes, slides and spreadsheet. Check which notes belong to which figure, decision, slide or sheet. The production series is a moving target; identify the snapshot before scoring.
- **O01, L01, P03:** mail with attachments, historical scan with a separate transcription, and a German administrative example. Inspect test mail for privacy and safety first. For L01, start with selected pages and explicitly record partial scope.

This is a proposed sample, not a benchmark run. Public examples still do not represent an internal production review deck, a German shift handover with owners and deadlines, or a full complaint thread linking a photo, drawing revision, inspection report and corrective action. A fictional or locally redacted workflow would be more informative than ten more invoices. A phone photo of a skewed, annotated form would complement the clean examples. No actual medical records are needed.

## Converter shortlist

These are upstream claims and research leads. Versions link to the package records observed on the research date; repository documentation may have moved beyond a release. No converter was installed, run or selected during this initial survey. Compare against the existing `document-to-markdown` workflow, not only against each other. [The existing boundary](../handoff.md#converter-boundary) and [D14](../specs/2026-12-16-0001-document-ingest.md#d14--accept-converter-output-without-depending-on-a-converter) let a reader use supplied content without any of these engines.

| Candidate | Why it belongs in the comparison | Question or constraint |
|---|---|---|
| `document-to-markdown` | The [previous static review](../handoff.md#converter-boundary) found page files, relative images, Markdown and optional Docling JSON. | Record the actual backend. A workflow running Docling is not an independent second parser. Never import raw machine reports. |
| [Docling](https://github.com/docling-project/docling) · [2.159.1](https://pypi.org/project/docling/2.159.1/) | First PDF candidate: a structured document before Markdown, layout, tables, OCR and [provenance](https://github.com/docling-project/docling-core). | Do page coordinates, captions and table associations survive export? Measure CPU and memory on long manuals. MIT code; check model licences separately and stage models before an offline run. |
| [OpenDocKit](https://github.com/hyeonsang010716/OpenDocKit) · [0.4.4](https://pypi.org/project/opendockit/0.4.4/) | First multi-format candidate. Python returns Markdown, sections by page/slide/sheet, warnings and separate images. Includes Office, ODF, EPUB, HTML, EML and mbox. | MIT package. Test whether placeholders can be bound to the correct images. Do not equate EML with MSG. Keep optional remote vision services off. A scan placeholder is not OCR. |
| [Tabella](https://github.com/dyiapanis/tabella#readme) · [tabella-docs 2.0.8](https://pypi.org/project/tabella-docs/2.0.8/) | Study routing, not a dedicated table extractor: [anydoc](https://github.com/firecrawl/anydoc) for Office and text PDFs, [LiteParse](https://github.com/run-llama/liteparse) for scans, [Pandoc](https://pandoc.org/MANUAL.html) for format conversion. | MIT wrapper, not a licence for its stack. The read extra includes PyMuPDF. Check whether direct use of the engines exposes better page geometry and image bytes than Markdown or plain OCR text. No MCP dependency needed. |
| [MarkItDown](https://github.com/microsoft/markitdown) · [0.1.10](https://pypi.org/project/markitdown/0.1.10/) | Simple multi-format Markdown baseline. | MIT code. Compare retained locations and pictures, not just text. Use narrow local input paths and isolate untrusted files. |
| [Xberg / Kreuzberg](https://github.com/xberg-io/xberg) | Alternative for mixed formats, metadata and OCR, particularly if mail support is weak. | Confirm binding, version, native dependencies and offline behaviour before including it. |
| [PyMuPDF4LLM](https://pypi.org/project/pymupdf4llm/2.3/) | Alternative text-PDF baseline with page-oriented output. | Review [PyMuPDF licensing](https://github.com/pymupdf/PyMuPDF) before distribution; not a default dependency. |
| [Marker](https://github.com/datalab-to/marker) · [2.2.1](https://pypi.org/project/marker-pdf/2.2.1/), [MinerU](https://github.com/opendatalab/MinerU) · [4.4.6](https://pypi.org/project/mineru/4.4.6/) | Reserve for difficult layouts or scans where the smaller comparison shows a gap. | Marker separates Apache code from restricted model weights. [MinerU terms](https://github.com/opendatalab/MinerU/blob/master/LICENSE.md) add conditions to Apache terms. Check hardware, downloads and deployment rights separately. |

## How to compare the outputs

1. Record the exact input digest, source, permission, format, edition, expected units and independently checked examples. Use physical pages for PDFs, slides for presentations and sheet/cell coordinates for spreadsheets. Do not invent stable page numbers for reflowable formats.
2. Start offline with local text extraction. Account for each expected page: usable text, visual-only, blank, skipped or failed. Try OCR only where needed and avoid duplicating an existing text layer. A successful process exit does not prove complete coverage.
3. Keep the final reading copy, original figures, structure and warnings separate. Preserve image identity and check captions visually. Use Markdown tables only where they preserve meaning; retain structure separately for spans, nested headers or footnotes. CSV alone cannot encode cell spans. If row correspondence is uncertain, expose the table and limitation, not guessed rows. Bind offsets only after the final text is fixed.
4. Check critical facts directly: sign, unit, identifier including leading zeros, column header, edition, locator, and whether a quote can be resolved offline. A plausible value on the wrong page is a failure. Separately measure extraction, lexical retrieval and citation resolution using the [project evaluation criteria](../handoff.md#evaluation-for-the-first-milestone). Track elapsed time, peak memory and output size. Report unsupported formats separately from wrong outputs.
5. Borrow reading-order and table structure comparisons from [OmniDocBench](https://github.com/opendatalab/OmniDocBench) and targeted assertion ideas from [olmOCR-Bench](https://github.com/allenai/olmocr/tree/main/olmocr/bench). Neither replaces independent German industrial examples. For mail and Office, avoid executing macros, following remote links or opening attachments automatically. Limit recursion, decompressed size, time and memory in an isolated reader.

## Candidate catalogue

These 93 links identify documents or test cases, not 93 downloaded or cleared files. Some are related variants, forms or controls. Access reflects the research pass, not an assurance of future availability or of content quality:

- **bytes:** the response included a file signature or PDF objects. An Office ZIP signature alone does not establish a valid presentation or spreadsheet.
- **headers:** file endpoint and metadata checked, not the document contents.
- **source:** the publication, item page or HTML itself was reached.
- **listed:** a directory or repository tree contained the path; its contents still need review.

**Rights:** link only by default. Treat redistribution as **uncleared for every row** until the specific work, edition, images and attachments have been checked. A repository licence or accessible URL alone does not clear a fixture. Review even public test files for personal data before use. Do not copy private documents, machine paths or raw converter logs into the repository. The last column is a test idea, not a finding.

### Production manuals and automation

| ID | Source | Format | Access | What to check |
|---|---|---|---|---|
| M01 | [Siemens S7-1200 · 2019](https://cache.industry.siemens.com/dl/files/940/109772940/att_1002388/v1/s71200_system_manual_de-DE_de-DE.pdf) | DE PDF | bytes | Same title, separate file IDs and creation years; 1,644 pages per linearization header |
| M02 | [Siemens S7-1200 · 2021](https://cache.industry.siemens.com/dl/files/241/109797241/att_1066671/v1/s71200_system_manual_de-DE_de-DE.pdf) | DE PDF | bytes | Same title, separate file IDs and creation years; track a changed parameter |
| M03 | [Siemens S7-1200 · 2022](https://cache.industry.siemens.com/dl/files/829/109814829/att_1120872/v1/s71200_system_manual_de-DE_de-DE.pdf) | DE PDF | bytes | Same title, separate file IDs and creation years; test alarm references across editions |
| M04 | [LinuxCNC 2.8 Documentation](https://linuxcnc.org/docs/2.8/pdf/LinuxCNC_Documentation.pdf) | EN PDF | bytes | 958 pages; compare against 2.9 EN |
| M05 | [LinuxCNC 2.9 Documentation](https://linuxcnc.org/docs/2.9/pdf/LinuxCNC_Documentation.pdf) | EN PDF | bytes | 1,347 pages; section drift and code blocks |
| M06 | [LinuxCNC 2.9 Documentation](https://linuxcnc.org/docs/2.9/pdf/LinuxCNC_Documentation_de.pdf) | DE PDF | bytes | 1,387 pages; multilingual terminology and index |
| M07 | [LinuxCNC 2.9 Getting Started](https://linuxcnc.org/docs/2.9/pdf/LinuxCNC_Getting_Started_de.pdf) | DE PDF | headers | Short control before the full run |
| M08 | [LinuxCNC 2.9 Developer](https://linuxcnc.org/docs/2.9/pdf/LinuxCNC_Developer_de.pdf) | DE PDF | headers | Code versus prose |
| M09 | [Mitsubishi MR-JET-G communication](https://www.mitsubishielectric.com/dl/fa/document/manual/servo/ib0300458eng/ib0300458engm.pdf) | EN PDF | headers | Fieldbus parameters |
| M10 | [Mitsubishi MR-J5 troubleshooting](https://www.mitsubishielectric.com/dl/fa/document/manual/servo/sh030304eng/sh030304engq.pdf) | EN PDF | headers | Alarm codes and causes |
| M11 | [Mitsubishi FR-E800-SCE safety](https://www.mitsubishielectric.com/dl/fa/document/manual/inv//ib0600921eng/ib0600921engk.pdf) | EN PDF | headers | Terminal notes |
| M12 | [Mitsubishi FR-E860-E safety](https://www.mitsubishielectric.com/dl/fa/document/manual/inv//ib0600862eng/ib0600862engj.pdf) | EN PDF | headers | Distinguish similar model numbers |
| M13 | [Mitsubishi MR-JET troubleshooting](https://www.mitsubishielectric.com/dl/fa/document/manual/servo/ib0300478eng/ib0300478engn.pdf) | EN PDF | listed | Cross-model false hits |
| M14 | [Mitsubishi MR-J5-G parameters](https://www.mitsubishielectric.com/dl/fa/document/manual/servo/sh030300eng/sh030300engq.pdf) | EN PDF | listed | Repeated parameter headings |
| M15 | [Mitsubishi EcoWebServerIII hardware](https://www.mitsubishielectric.com/dl/fa/document/manual/ems/ib63652/ib63652aa.pdf) | EN PDF | listed | Wiring diagrams |
| M16 | [Mitsubishi Y-360 setup](https://www.mitsubishielectric.com/dl/fa/document/manual/lvcb/ib63f62_eng/ib63f62d_ln341a769h05.pdf) | EN PDF | listed | Ordered checks |

### Industrial measurement, quality and drawings

| ID | Source | Format | Access | What to check |
|---|---|---|---|---|
| Q01 | [UNIT sample inspection report](https://www.units.ch/site/wp-content/uploads/2010/10/UNIT_MUSTER_PRUEFBERICHT_APR_14.pdf) | DE PDF | bytes | Nominal, actual, upper and lower limits |
| Q02 | [Walter Rau measurement report](https://www.rau-walter.de/pdf/walter-rau-kunststoffe-messbericht.pdf) | DE PDF | bytes | Connect point IDs with component view |
| Q03 | [Brötje supplier test plans](https://broetje-automation.de/wp-content/uploads/2024/01/BA-Group_QA_IN_Test_plans_supplier_information_BA_eng.pdf) | EN PDF | bytes | Blank form inside guidance, not a result |
| Q04 | [EMA Indutec ZEISS example](https://www.ema-indutec.com/wp-content/uploads/2025/01/Internet-Zeiss.pdf) | DE PDF | bytes | Signed deviations and decimal separators |
| Q05 | [Vorwerk Autotec 8D guidance](https://vorwerk-autotec.de/wp-content/uploads/2022/02/Bearbeitung-8D-Reporte.pdf) | DE PDF | bytes | Separate worked problem from instructions |
| Q06 | [HJS supplier 8D form](https://www.hjs.com/wp-content/uploads/2025/06/S3-FB-02_2024-11-07_Reklamationsbericht_Lieferant_8D-Report_FORMULAR.pdf) | DE PDF | bytes | Blank corrective-action fields |
| Q07 | [OTTO FUCHS 8D form](https://www.otto-fuchs.com/downloads/04-lieferanten/8d-report-de.pdf) | DE PDF | bytes | Action and accountability columns |
| Q08 | [IHK sample project documentation](https://www.ihk.de/blueprint/servlet/resource/blob/6740054/7e64be1ffb153b115170b3e0718df2ed/tpd-beispieldokumentation-data.pdf) | DE PDF | bytes | Drawing references across pages |
| Q09 | [IHK examination material 4022](https://www.ihk.de/blueprint/servlet/resource/blob/6700612/be3f8eb25b48f71b65bcfebd473f6231/w25-4022-b1-data.pdf) | DE PDF | bytes | Isolate figures from instructions |
| Q10 | [TU Dortmund drawing exam](https://lkp.mb.tu-dortmund.de/storages/me-mb/r/dokumente/Klausuren/Beispielklausuren/Klausur_bspl_TZ_WS1011.pdf) | DE PDF | bytes | Dimensions, symbols and geometry |
| Q11 | [TW6000 technical drawing](https://commons.wikimedia.org/wiki/File:Technical_drawing_TW6000.svg) | SVG | source | Labels, dimension lines and scale; check file-specific licence |

### Reports, presentations and minutes

| ID | Source | Format | Access | What to check |
|---|---|---|---|---|
| B01 | [DPMA annual report 2022](https://www.dpma.de/fileadmin/user_upload/Dokumente/Das_DPMA/Ver%C3%B6ffentlichungen/Jahresberichte/dpma_jb2022_dt_barrpdf.pdf) | DE PDF | bytes | Accessible edition: compare reading order with visual layout |
| B02 | [DPMA annual report 2021](https://www.dpma.de/fileadmin/user_upload/Dokumente/Das_DPMA/Ver%C3%B6ffentlichungen/Jahresberichte/dpma_jb2021_nichtbarrierefrei.pdf) | DE PDF | bytes | Non-accessible edition; different content, not ground truth for 2022 |
| B03 | [DPMA annual report 2015](https://www.dpma.de/fileadmin/user_upload/Dokumente/Das_DPMA/Ver%C3%B6ffentlichungen/Jahresberichte/jahresbericht2015_barrierearm.pdf) | DE PDF | bytes | Older statistics tables |
| B04 | [Bundesrat session 1066](https://www.bundesrat.de/SharedDocs/downloads/DE/plenarprotokolle/2026/Plenarprotokoll-1066.pdf?__blob=publicationFile&v=3) | DE PDF | bytes | Speakers, decisions and agenda numbering |
| B05 | [Bundesrat session 1059](https://www.bundesrat.de/SharedDocs/downloads/DE/plenarprotokolle/2025/Plenarprotokoll-1059.pdf?__blob=publicationFile&v=5) | DE PDF | bytes | Running headers versus speakers |
| B06 | [ECB meeting account](https://www.bundesbank.de/resource/blob/1006074/5c7bbc1a41d016da68ec9620436ba5e8/472B63F073F071307366337C94F8C870/2026-11-26-account-data.pdf) | EN PDF | bytes | Distinguish discussion and decisions |
| B07 | [CMA board minutes, Jan 2026](https://www.gov.uk/government/publications/cma-board-meeting-minutes-january-2026/cma-board-meeting-minutes-20-january-2026) | EN HTML | source | Preserve action items, drop navigation |
| B08 | [NCSC board toolkit](https://www.ncsc.gov.uk/files/Introducing-the-cyber-security-toolkit-for-boards.pptx) | EN PPTX | bytes | Slide hierarchy and icons |
| B09 | [DfE IHM Post16](https://assets.publishing.service.gov.uk/media/6ab51deafceb6fb3a6501182/IHM_Post16_Sense-making_Speech_language_and_communication.pptx) | EN PPTX | bytes | Images versus text boxes |
| B10 | [Defra UKPP template](https://planthealthportal.defra.gov.uk/assets/uploads/UKPP-templates-v2.pptx) | EN PPTX | bytes | Do not invent content from placeholders |
| B11 | [ONS Index of Production](https://www.ons.gov.uk/file?uri=/economy/economicoutputandproductivity/output/datasets/indexofproduction/current/diop.xlsx) | EN XLSX | bytes | Time series, sheet units; mutable current URL |
| B12 | [Active Travel England accounts](https://assets.publishing.service.gov.uk/media/65044454fc63f60014957347/ate-annual-report-22-23.pdf) | EN PDF | bytes | Financial totals and notes |

### Transactions and invoice controls

| ID | Source | Format | Access | What to check |
|---|---|---|---|---|
| T01 | [XRechnung Einfach](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/XRECHNUNG_Einfach.ubl.xml) | UBL XML | listed | Leading zeros in identifiers |
| T02 | [XRechnung Elektron](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/XRECHNUNG_Elektron.ubl.xml) | UBL XML | listed | Line descriptions |
| T03 | [XRechnung Betriebskosten](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/XRECHNUNG_Betriebskostenabrechnung.ubl.xml) | UBL XML | listed | Charges and periods |
| T04 | [XRechnung Reisekosten](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/XRECHNUNG_Reisekostenabrechnung.ubl.xml) | UBL XML | listed | Itemised expenses |
| T05 | [EN16931 Einfach](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/EN16931_Einfach.pdf) | PDF | listed | Check visible versus embedded data |
| T06 | [EN16931 Teilrechnung](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/EN16931_1_Teilrechnung.pdf) | PDF | listed | Prior payments versus outstanding balance |
| T07 | [Mustang 2022 example](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/MustangBeispiel20221026.pdf) | PDF | listed | Check for attachments before comparison |
| T08 | [Gnuaccounting 505](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/MustangGnuaccountingBeispielRE-20170509_505.pdf) | PDF | listed | Compare filled and blank variants |
| T09 | [Gnuaccounting 505 blanko](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/MustangGnuaccountingBeispielRE-20170509_505blanko.pdf) | PDF | listed | Blank template control |
| T10 | [Extended foreign currency](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/Extended_fremdwaehrung.xml) | XML | listed | Do not conflate tax and billing currency |
| T11 | [ZF252 minimum](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/ZF252_Beispiele/0.%20MINIMUM/MINIMUM_Rechnung/MINIMUM_Rechnung.xml) | XML | listed | Sparse fields |
| T12 | [ORDER-X full data](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/ORDER-X_EX01_ORDER_FULL_DATA-COMFORTorder-x.xml) | XML | listed | Purchase order, not invoice |
| T13 | [KoSIT invoice 01.01a](https://github.com/itplr-kosit/xrechnung-testsuite/blob/1ce1dafffd035e5ce59a7ab0d3bf44ac14af16c9/src/test/business-cases/standard/01.01a-INVOICE_ubl.xml) | UBL XML | listed | Independent business-case fixture |
| T14 | [EU CII example 1](https://github.com/ConnectingEurope/eInvoicing-EN16931/blob/b17b2695e5e3e021945c38658326b78a76f80f84/cii/examples/CII_example1.xml) | CII XML | listed | Cross-schema field mapping |
| T15 | [EU CII rounding case](https://github.com/ConnectingEurope/eInvoicing-EN16931/blob/b17b2695e5e3e021945c38658326b78a76f80f84/cii/examples/CII-BR-CO-10-RoundingIssue.xml) | CII XML | listed | Preserve decimals, do not recalculate |
| T16 | [ORDER-X visual companion](https://github.com/ZUGFeRD/mustangproject/blob/125f8b7f10d000bef845363378cbaa79d3df15b2/library/src/test/resources/ORDER-X_EX01_ORDER_FULL_DATA-COMFORT.pdf) | PDF | listed | Compare with T12; do not assume equality |

### Office and mail edge cases

| ID | Source | Format | Access | What to check |
|---|---|---|---|---|
| O01 | [testRFC822_multipart_attachments.eml](https://github.com/apache/tika/blob/76c7d9be1a9de4572ffd4217d8ce699a8b43064e/tika-parsers/tika-parsers-standard/tika-parsers-standard-modules/tika-parser-mail-module/src/test/resources/test-documents/testRFC822_multipart_attachments.eml) | EML | listed | Multipart mail and attachments |
| O02 | [testMSG_att_doc.msg](https://github.com/apache/tika/blob/76c7d9be1a9de4572ffd4217d8ce699a8b43064e/tika-parsers/tika-parsers-standard/tika-parsers-standard-modules/tika-parser-microsoft-module/src/test/resources/test-documents/testMSG_att_doc.msg) | MSG | listed | Mail with a document |
| O03 | [testMSG_att_msg.msg](https://github.com/apache/tika/blob/76c7d9be1a9de4572ffd4217d8ce699a8b43064e/tika-parsers/tika-parsers-standard/tika-parsers-standard-modules/tika-parser-microsoft-module/src/test/resources/test-documents/testMSG_att_msg.msg) | MSG | listed | Nested message |
| O04 | [testMSG_forwarded.msg](https://github.com/apache/tika/blob/76c7d9be1a9de4572ffd4217d8ce699a8b43064e/tika-parsers/tika-parsers-standard/tika-parsers-standard-modules/tika-parser-microsoft-module/src/test/resources/test-documents/testMSG_forwarded.msg) | MSG | listed | Quoted thread |
| O05 | [footnotes.docx](https://github.com/apache/tika/blob/76c7d9be1a9de4572ffd4217d8ce699a8b43064e/tika-parsers/tika-parsers-standard/tika-parsers-standard-modules/tika-parser-microsoft-module/src/test/resources/test-documents/footnotes.docx) | DOCX | listed | Inline anchor versus footnote body |
| O06 | [headerPic.docx](https://github.com/apache/tika/blob/76c7d9be1a9de4572ffd4217d8ce699a8b43064e/tika-parsers/tika-parsers-standard/tika-parsers-standard-modules/tika-parser-microsoft-module/src/test/resources/test-documents/headerPic.docx) | DOCX | listed | Repeated header picture |
| O07 | [testComment.docx](https://github.com/apache/tika/blob/76c7d9be1a9de4572ffd4217d8ce699a8b43064e/tika-parsers/tika-parsers-standard/tika-parsers-standard-modules/tika-parser-microsoft-module/src/test/resources/test-documents/testComment.docx) | DOCX | listed | Distinguish annotations from main text |
| O08 | [testWORD_EMFAndAttachments.docx](https://github.com/apache/tika/blob/76c7d9be1a9de4572ffd4217d8ce699a8b43064e/tika-parsers/tika-parsers-standard/tika-parsers-standard-modules/tika-parser-microsoft-module/src/test/resources/test-documents/testWORD_EMFAndAttachments.docx) | DOCX | listed | Vector image and embedded objects |
| O09 | [testFooter.odt](https://github.com/apache/tika/blob/76c7d9be1a9de4572ffd4217d8ce699a8b43064e/tika-parsers/tika-parsers-standard/tika-parsers-standard-modules/tika-parser-miscoffice-module/src/test/resources/test-documents/testFooter.odt) | ODT | listed | Footer repetition |
| O10 | [testFooter.ods](https://github.com/apache/tika/blob/76c7d9be1a9de4572ffd4217d8ce699a8b43064e/tika-parsers/tika-parsers-standard/tika-parsers-standard-modules/tika-parser-miscoffice-module/src/test/resources/test-documents/testFooter.ods) | ODS | listed | Sheet footers |
| O11 | [testMasterFooter.odp](https://github.com/apache/tika/blob/76c7d9be1a9de4572ffd4217d8ce699a8b43064e/tika-parsers/tika-parsers-standard/tika-parsers-standard-modules/tika-parser-miscoffice-module/src/test/resources/test-documents/testMasterFooter.odp) | ODP | listed | Master slide text |

### Household, authorities and clinical examples

| ID | Source | Format | Access | What to check |
|---|---|---|---|---|
| P01 | [Federal finance form system instructions](https://www.formulare-bfinv.de/ffw/images/anleitung_fms_internet.pdf) | DE PDF | bytes | Explanatory text, not an actual decision |
| P02 | [NRW tax notice example](https://www.finanzverwaltung.nrw.de/sites/default/files/asset/document/steuerbescheid.pdf) | DE PDF | bytes | Align tax amounts and explanatory text |
| P03 | [NRW property tax example](https://www.finanzverwaltung.nrw.de/system/files/media/document/file/Beispiel_Grundsteuermessbescheid.pdf) | DE PDF | bytes | Preserve identifiers and assessed values |
| P04 | [Sension sample lab report](https://sension.eu/wp-content/uploads/2022/02/Musterbefund-Corona-Antikoerper-Ratio.pdf) | DE PDF | bytes | Units and reference intervals |
| P05 | [Klinikfinder example letter](https://www.klinikfinder.de/media/pdf/arztbrief_chirurgie.pdf) | DE PDF | bytes | Clinical headings and abbreviations |
| P06 | [DFC annotated example letter](https://www.dfcsystems.de/wp-content/uploads/2021/05/arztbrief-beispiel_mit-erlaeuterungen.pdf) | DE PDF | bytes | Keep commentary separate from example |
| P07 | [Discharge Summary](https://github.com/HL7/C-CDA-Examples/blob/ad5007abd912a45bbd04ce96e871c70954c2b2c2/Documents/Discharge%20Summary/Discharge_Summary.xml) | EN C-CDA XML | listed | Structured example versus narrative; not a paired reference for the PDFs |
| P08 | [Diagnostic Imaging Report](https://github.com/HL7/C-CDA-Examples/blob/ad5007abd912a45bbd04ce96e871c70954c2b2c2/Documents/Diagnostic%20Imaging%20Report/Diagnostic_Imaging_Report.xml) | EN C-CDA XML | listed | Structured example versus narrative; not a paired reference for the PDFs |
| P09 | [Consultation Note](https://github.com/HL7/C-CDA-Examples/blob/ad5007abd912a45bbd04ce96e871c70954c2b2c2/Documents/Consultation%20Note/Consultation_Note.xml) | EN C-CDA XML | listed | Structured example versus narrative; not a paired reference for the PDFs |

### Books, historical press and reference

| ID | Source | Format | Access | What to check |
|---|---|---|---|---|
| L01 | [Graßmann: Ausdehnungslehre](https://www.deutschestextarchiv.de/grassmann_ausdehnungslehre_1844) | DE scan + TEI | source | Formula alignment; DTA lists CC BY-SA 4.0 |
| L02 | [Abraham: Theorie der Elektrizität](https://de.wikisource.org/wiki/Index:AbrahamElektromagnetismus1905.djvu) | DE DjVu + text | source | Per-page proofing and diagrams |
| L03 | [Abend-Zeitung 1806, p. 196](https://de.wikisource.org/wiki/Index:Abend-Zeitung_auf_das_Jahr_1806_Seite_196.djvu) | DE DjVu + text | source | Column order and historical spelling |
| L04 | [Kafka: Die Verwandlung](https://de.wikisource.org/wiki/Die_Verwandlung) | DE HTML | source | Long prose without reliable page anchors |
| L05 | [Goethe: Faust I](https://www.gutenberg.org/ebooks/2229) | DE EPUB / HTML | source | Verse boundaries and speaker labels |
| L06 | [UBA emissions balance 2025](https://www.umweltbundesamt.de/publikationen/emissionsbilanz-erneuerbarer-energietrager-2025) | DE PDF | source | Statistics and charts |
| L07 | [Austen: Pride and Prejudice](https://www.gutenberg.org/ebooks/1342) | EN EPUB / HTML | source | Dialogue and chapter structure |
| L08 | [Byrne: Euclid, 1847](https://archive.org/details/ByrneOFirstSixBooksOfTheElementsOfEuclid1847) | EN scan + OCR | source | Coloured geometry plates; OCR is not ground truth |
| L09 | [Britannica 1911: Egypt](https://en.wikisource.org/wiki/1911_Encyclop%C3%A6dia_Britannica/Egypt) | EN HTML + scan | source | Footnotes and page breaks |
| L10 | [DLMF §10.2](https://dlmf.nist.gov/10.2) | EN HTML | source | MathML and equation references |
| L11 | [WHO World malaria report 2023](https://www.who.int/teams/global-malaria-programme/reports/world-malaria-report-2023) | EN report | source | Charts and statistical tables |

### PDF controls, not user-workflow examples

| ID | Source | Format | Access | What to check |
|---|---|---|---|---|
| F01 | [form.pdf](https://github.com/py-pdf/pypdf/blob/ae69d622c51237f0cc75dd35ae28b7c0552bc5b2/resources/form.pdf) | PDF | listed | Interactive fields |
| F02 | [crazyones.pdf](https://github.com/py-pdf/pypdf/blob/ae69d622c51237f0cc75dd35ae28b7c0552bc5b2/resources/crazyones.pdf) | PDF | listed | Compare with sibling text files; confirm expected spacing independently |
| F03 | [crazyones-encrypted-256.pdf](https://github.com/py-pdf/pypdf/blob/ae69d622c51237f0cc75dd35ae28b7c0552bc5b2/resources/crazyones-encrypted-256.pdf) | PDF | listed | Explicit locked-input handling only |
| F04 | [Seige_of_Vicksburg_Sample_OCR.pdf](https://github.com/py-pdf/pypdf/blob/ae69d622c51237f0cc75dd35ae28b7c0552bc5b2/resources/Seige_of_Vicksburg_Sample_OCR.pdf) | PDF | listed | Scan with existing text layer: avoid duplicate text |
| F05 | [SF424_page2.pdf](https://github.com/py-pdf/pypdf/blob/ae69d622c51237f0cc75dd35ae28b7c0552bc5b2/resources/SF424_page2.pdf) | PDF | listed | US form grid |
| F06 | [Sample_Td-matrix.pdf](https://github.com/py-pdf/pypdf/blob/ae69d622c51237f0cc75dd35ae28b7c0552bc5b2/resources/Sample_Td-matrix.pdf) | PDF | listed | Positioned text |
| F07 | [imagemagick-CCITTFaxDecode.pdf](https://github.com/py-pdf/pypdf/blob/ae69d622c51237f0cc75dd35ae28b7c0552bc5b2/resources/imagemagick-CCITTFaxDecode.pdf) | PDF | listed | Fax image encoding |
