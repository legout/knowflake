# knowflake-convert

Inspect, analyse, extract and convert a local PDF offline for
[Knowflake](https://github.com/legout/knowflake). The inspection report
accounts for every physical page and states what could be observed on it. It
does not write Markdown, render pages, run OCR or certify that a page is blank
or fully transcribed. [`convert`](#conversion) is a separate operation that
needs the [`[cpu]` extra](#cpu-extra-cpu) and writes a Markdown reading copy.
This package does not depend on Knowflake Core.

Requires Python 3.12+. The only runtime dependency of the base install is
[`pypdfium2`](https://github.com/pypdfium2-team/pypdfium2) (BSD-3-Clause and
Apache-2.0; its wheels bundle PDFium and ship their dependency licence notices).

```sh
knowflake-convert inspect manual.pdf          # human summary
knowflake-convert inspect manual.pdf --json   # one JSON object on stdout
```

```python
from knowflake_convert import InspectionError, inspect_pdf

report = inspect_pdf("manual.pdf")
```

Only a local regular file is read. Inspection creates no files, follows no
links and does not use the network. The report contains no path and no page text, but
bookmark titles may be sensitive: keep reports with the input's audience.

## Report

`schema_version: 1`, `kind: "pdf_inspection"`, `status`, `source_sha256`
(over the inspected bytes), `page_count`, `pages`, `outline` and `issues`.
There is exactly one page entry per physical page, numbered from 1.

Each page has `pdf_page`, `status` (`inspected`, `partial` or `failed`),
`native_chars`, `images`, `paths`, `widgets`, `rotation`, `page_label` and a
sorted `review` list (`no_native_text`, `visual_content`, `form_fields`,
`unknown_observation`, `page_failed`). An unknown measurement is `null`, never
zero. `page_label` is the explicit PDF page label only.

`outline` lists bookmarks in document order, each with `title` (original),
`depth` (top level 1), `pdf_page` (local destination or `null`), `support`
and `reason`. A PDF without bookmarks reports `outline: []`. A bookmark is
`corroborated` only when its local destination has a vertical position on a
successfully read, unrotated page and the band from 33 points below to
8 points above it (clipped to the page) holds exactly one text line equal to
the whole title after collapsing whitespace. Otherwise it is `unresolved` with
the first applicable reason: `no_local_page`, `page_unavailable`,
`no_usable_position`, `ambiguous` (duplicate target or more than one line in
the band) or `text_mismatch`. Corroboration marks a candidate section start
only; it assigns no text, table or page to a section. External destinations
and link actions are never followed. If bookmark traversal fails part way,
the entries read so far are kept and the report is `partial` with
`outline_incomplete`; page observations are unaffected.

## Results

| Outcome | CLI exit | Python |
| --- | ---: | --- |
| `ok` | 0 | report |
| `partial` (a page or the outline is incomplete) | 1 | report with `issues` |
| no trustworthy report | 1 | `InspectionError` with `code` |
| invalid CLI usage | 2 | — |

Error codes: `input_unavailable`, `password_required`, `invalid_pdf`,
`source_changed` (the file changed while it was read) and `inspection_failed`.
In JSON mode an error prints
`{"schema_version": 1, "kind": "pdf_inspection", "status": "error", "code": "…"}`;
in human mode the code and remedy go to stderr.

## Analysis

`analyze` is a separate, opt-in operation. It embeds the unchanged inspection
and adds measured page regions and supplementary heading evidence. `inspect`
never runs this extra work. Both read one snapshot of the file and share the
input rules, privacy rules, error codes and exit codes above.

```sh
knowflake-convert analyze manual.pdf          # human summary
knowflake-convert analyze manual.pdf --json   # one JSON object on stdout
```

```python
from knowflake_convert import analyze_pdf

report = analyze_pdf("manual.pdf")
```

The report has `schema_version: 1`, `kind: "pdf_analysis"`, `status`,
`inspection` (the complete `pdf_inspection` result for the same bytes),
`pages`, `heading_candidates` and `issues`. References such as page numbers,
`outline_index` and region positions are local to the report.

Each page has `pdf_page`, `status` (`analyzed`, `partial` or `failed`),
`page_box`, `regions`, `rule_hints`, `coverage` and a sorted `issues` list.
Coordinates are PDF units in the unrotated page frame (x right, y up);
`page_box` is the effective crop/media box and every `box` is
`[left, bottom, right, top]`, clipped to it. Regions have `kind` (`text`,
`image` or `widget`), `box` and `evidence`; kinds may overlap and their order
is not reading order. `coverage` gives `image`, `text` and `overlap` as
fractions of the page area, measured as unions of rectangles, not ink.

`rule_hints` lists thin drawn paths as line segments:
`{"axis": "horizontal", "position": y, "start": x0, "end": x1}` or the
vertical equivalent with x as position. A hint is a path at most 2 units thick
and at least 8% of the page width (horizontal) or 3% of its height (vertical)
long. Each placement yields one hint, so repeats are not distinct lines. Hints
are no table detection: no intersections, grids, cells or reading order are
inferred, a borderless table has none and an empty list does not mean there is
no table.

`heading_candidates` add evidence for unresolved bookmarks only (`text_mismatch`
or `ambiguous` with one local, positioned, unrotated destination). In the same
band as corroboration, the first native line, or the first two lines joined,
must match the title exactly or with one printed decimal section number before
it (`match`: `exact` or `printed_prefix`). Another or a later match in the band
means abstention. Each candidate has `outline_index`, `pdf_page`, `box`,
`line_count`, `match`, `section_number` (string or `null`, leading zeroes
kept), `parent_check` (`agrees`, `conflicts` or `unknown` against the immediate
outline parent's number) and sorted `conflicts`: `additional_lines`,
`parent_conflict`, `repeated_margin` (the line recurs in the same top or bottom
10% on another page) and `margin_unchecked`. An empty list means no listed
conflict was observed, not a confirmed heading. The strict `support` and
`reason` never change, no title is rewritten, and pages without bookmarks get
no headings. No page text is copied into the report.

Unknown measurements are `null`, never zero. Page issues are
`geometry_unavailable`, `text_incomplete`, `image_incomplete`,
`rules_incomplete`, `widgets_incomplete` and `page_failed`. Top-level `issues`
add `layout_incomplete` and `heading_analysis_incomplete` to the inspection's
issues; any issue makes the status `partial` (exit 1). Errors print
`{"schema_version": 1, "kind": "pdf_analysis", "status": "error", "code": "…"}`
in JSON mode. The human summary shows the status, physical and incomplete
pages, the number of pages with each region kind and with rule hints (counts
overlap), candidates with and without conflicts, and issues.

## Extraction (Python)

`extract_pdf` is a separate, opt-in operation that streams the native text
layer of selected pages with compact provenance. It reads one snapshot of the
file under the input, privacy and error rules above and does not run
inspection or analysis.

```python
from knowflake_convert import extract_pdf

with extract_pdf("manual.pdf", pages=[28, 26, 27, 26], characters=True) as document:
    print(document.source_sha256, document.page_count, document.selected_pages)
    for page in document:
        print(page.pdf_page, page.status, page.text)
    print(document.summary)
```

**Selection.** `pages` is omitted (every page) or a nonempty finite iterable of
integers (not booleans); `characters` must be a boolean. The whole selection
is checked against `1..page_count` before any page is produced: an empty,
non-integer or out-of-range request raises `ValueError` and is never clipped.
Duplicates are removed and pages come in ascending **physical** order; page
labels and bookmark targets never renumber them.

**Header.** The context exposes `schema_version` (`1`), `kind`
(`"pdf_extraction"`), `source_sha256` (over the whole file, even for one
page), `page_count`, `selected_pages`, `characters` (the request flag) and
`extractor` (`name`, `version`, `backend: "pypdfium2"`, `backend_version`,
`pdfium_version`, all installed values). `outline` lists every bookmark of the
document in traversal order, including targets outside the selection, with
`title`, `depth` and `pdf_page` (`null` for a nonlocal or unusable target).
Metadata, outline and every page come from the same bytes: replacing the file
after the call does not change later pages; a new call sees the replacement.

**Pages.** Each page has `pdf_page`, `page_label` (explicit label or `null`),
`page_box`, `rotation`, `status` (`extracted`, `partial` or `failed`),
`text` (PDFium's bounded text, verbatim, `null` if it could not be read),
`spans` (`byte_range` into the UTF-8 page text, `box`, `font`), sorted
`issues` and, only with `characters=True`, `characters` (one `byte_range` and
`box` per code point). A failed page does not stop iteration. Page issues are
`no_native_text` (informational), `position_incomplete`,
`metadata_incomplete`, `page_failed`, `geometry_unavailable` and
`text_unavailable`.

**Completion.** The document is a single forward iterator; each page is read
when requested and is not kept by the context. `summary` stays `None` until
iteration is exhausted, then holds `status`, `selected_count`,
`extracted_count`, `partial_count`, `failed_count`, `no_native_text_count`
and `issues` (`page_incomplete`, `outline_incomplete`); any issue makes it
`partial`. Only selected pages count. Leaving the context, also after an early
`break` or an exception, releases the document without reading the remaining
pages or producing a summary. A summary and pages already received stay
usable after the context closes. An unreadable, encrypted or changed input
raises `InspectionError` with its `code`; a fatal error mid-stream raises
`InspectionError("inspection_failed")` and never produces a summary.

**Limits and sensitivity.** Bounded text is what the PDF's text layer holds
within the page box, including any earlier OCR. It may contain hidden or
covered text, omit visible content and is not in a guaranteed reading order;
`no_native_text` does not mean the page is blank. Text, spans, bookmark titles
and the full outline (even for a page subset) can be sensitive: handle results
with the source's access restrictions.

## Extraction (CLI)

`extract` streams the same results as `extract_pdf`, consuming its iterator
once per run.

```sh
knowflake-convert extract manual.pdf                          # human summary only
knowflake-convert extract manual.pdf --json                   # one JSON object
knowflake-convert extract manual.pdf --jsonl                  # one record per line
knowflake-convert extract manual.pdf --pages 26-28,1258 --json
knowflake-convert extract manual.pdf --pages 26 --characters --jsonl
```

`--pages` takes a comma-separated list of positive ASCII decimal numbers or
inclusive ascending ranges (`3`, `3-5`, `3-3`; leading zeroes are still
decimal). Signs, whitespace, empty items, open ends, descending ranges and
numbers beyond the physical page count are rejected before any output, even
for a huge range end. `--characters` adds position detail to the selected
pages, not more pages. `--json` and `--jsonl` are mutually exclusive. Invalid
usage prints usage on stderr and exits 2.

**JSON** is the header fields at the top level plus `pages` and `summary`.
**JSONL** emits `{"record": "header", "data": …}`, then one `"page"` record per
selected page in order (failed pages included), then exactly one `"summary"`
record last; assembling them gives the same data as `--json`. Both modes write
the header and each page as soon as it is extracted and keep no page payloads
around, so a consumer can start before the last page is read. Nothing but the
result goes to stdout.

**Completion.** A result is complete only with a header, every selected page
and the final summary. A complete result with `status: "partial"` (exit 1) is
not an interrupted one: every selected record is present and the counts say
what is incomplete. If the input cannot be read before output starts, exit 1
with the error object
`{"schema_version": 1, "kind": "pdf_extraction", "status": "error", "code": "…"}`
in JSON mode, as one `{"record": "error", "data": …}` line in JSONL mode, or
the code and remedy on stderr in human mode. If a fatal error interrupts a
started stream, the run stops with exit 1 and a short diagnostic on stderr:
no summary is written and no second document is appended, so the records
already written are not a completed extraction; retry with a fresh run. A
consumer that stops reading early (for example `| head`) ends the run without
a summary as well.

**Human summary.** Without a machine mode `extract` prints only the status,
physical and selected page counts, extracted, partial and failed counts, the
no-native-text count and summary issues; no text, bookmark titles or paths
appear in it or in diagnostics. Exit codes follow the table above: 0 for
`ok`, 1 for `partial` or an error, 2 for invalid usage.

**Sensitivity.** Machine output holds page text (possibly hidden or covered
text) and the document's full outline even for a page subset; handle it with
the source's access restrictions. A page with `no_native_text` has empty or
whitespace-only bounded text; that does not prove the page has no text layer
or no visible content (it may show scanned images, for example), and a
completed stream does not certify that all visible content was captured.

## Conversion

`convert` turns one whole PDF into a new folder with a Markdown reading copy,
on the local CPU and without network access. Install the
[`[cpu]` extra](#cpu-extra-cpu) first; without it conversion stops with
`cpu_unavailable`.

```sh
export ORT_DISABLE_TELEMETRY=1                       # see Telemetry below
export DOCLING_ARTIFACTS_PATH=/path/to/docling-models  # only reviewed pages need it
knowflake-convert convert manual.pdf --output reading            # human summary
knowflake-convert convert manual.pdf --output reading-2 --json   # the report as JSON
knowflake-convert convert manual.pdf --output reading-3 --images # keep image regions
```

```python
import os

os.environ["ORT_DISABLE_TELEMETRY"] = "1"  # before anything imports onnxruntime
os.environ["DOCLING_ARTIFACTS_PATH"] = "/path/to/docling-models"

from knowflake_convert import convert_pdf

report = convert_pdf("manual.pdf", output="reading", images=False)
```

**Models.** Most pages need no Docling model. A page whose reading order is in
dispute, or whose text the first pass could not account for, needs one second
opinion from the layout and table models you [staged yourself](#cpu-extra-cpu).
`DOCLING_ARTIFACTS_PATH`, Docling's own setting, names their directory
(`$MODELS` below) and is read on each conversion. If it is unset, empty or
names unusable models, such a page stops the whole conversion with
`docling_unavailable`. The converter never searches a model cache or downloads
anything. Stage the models, set the variable and run the same command again.

A page with an unverified table structure, or with recognized text that differs
from the native text at the same place, is never sent to Docling, even if its
reading order is also in dispute: the converter can check an opinion on text
order, but not on cells or on which value is right. Such a page needs no
models. It keeps its text and a visible notice, claims no rows for the unclear
table and is `partial`. Staging models and retrying does not resolve it; check it against
the original.

**Output.** `output` must not exist yet, not even as an empty folder or a
dangling link, and its parent must be an existing writable directory. The
folder holds:

| File | Content |
| --- | --- |
| `document.md` | reading copy with page markers; notices mark every known gap |
| `mapping.json` | page coverage and locations in Knowflake Core's intake format |
| `report.json` | status, engines, per-page issues, provenance and asset hashes |
| `tables/NNNN.csv` | tables whose every cell could be verified |
| `images/NNNN.png` | visible image regions, only with `--images` / `images=True` |

Work happens in a private `.knowflake-convert-*` folder beside `output`. The
finished folder is checked and moved into place in one step that never
replaces an existing target, so `output` is either absent or complete. After a
handled error or Ctrl-C the private folder is removed and the same path can be
used again. A killed process can leave the private folder behind; delete it.
The filesystem must support exclusive renames; one that does not (some network
mounts) gives `output_unavailable`. Publication is tested on Linux only.

**Results.** `ok` (exit 0) means every page is accounted for. `partial`
(exit 1) still publishes the complete folder, but some content is unresolved
or omitted: check the listed pages against the original. Neither status
certifies the transcription. A fatal error (exit 1, `InspectionError` in
Python) publishes nothing. Invalid CLI usage exits 2 and invalid Python
arguments raise `ValueError`. Besides the input codes in [Results](#results),
the error codes are:

| Code | Meaning |
| --- | --- |
| `unsupported_input` | an attachment was reported, or that check could not complete |
| `cpu_unavailable` | the `[cpu]` extra is missing or incomplete |
| `ocr_unavailable` | RapidOCR's local models are missing or unusable |
| `docling_unavailable` | a page needs Docling models that are not available |
| `docling_failed` | a required second opinion returned no result |
| `no_usable_content` | no page has usable text or requested image content |
| `output_unavailable` | the target exists or cannot be created there |
| `conversion_failed` | anything else, including a failed write |

With `--json` stdout holds one object: the report, or
`{"schema_version": 1, "kind": "pdf_conversion", "status": "error", "code": "…"}`.
Otherwise it shows the status, page counts and the pages with each issue;
errors go to stderr. If the result cannot be printed after publication, the
command exits 1 and the folder stays valid; read `report.json` instead.

**Headings.** They come only from the PDF's bookmarks; a document without
bookmarks gets none. A bookmark becomes a Markdown heading, at its own depth
(at most six), when exactly one place near its target position consists of one
or two complete lines of the page's native text equal to its title. The line
may print a section number that the bookmark lacks (`9.10.1 Interface`); the
heading keeps the printed line. It stays ordinary text if the number contradicts the
parent's, if the line is a running header or footer, if two bookmarks claim it,
if it was recognized by OCR, or if a section number stands before it on its
printed line but is stored elsewhere in the page. This does not depend on the
page's status, so a heading can stand above an unresolved table. On every page
a heading is written only if everything printed above it comes before it in the
reading copy and everything printed below it after it, if nothing stands beside
it, if no text below it stands wholly left of it, and if no text stands wholly
right of it both above and below (a neighboring column). It is no such column if
all that text, above and below, stands in cells of drawn tables that reach over
or under the title, so a title between two drawn tables is a heading; between
tables without lines, or with other text to its upper right, it stays text.
Titles on pages with real columns mostly stay text. Ignored in this comparison
are only lines that stand wholly in the top or bottom margin: repeated lines,
bare page numbers and lines that repeat except for a number at one end that
advances with the page (`20 1 SUMMARY`, `22 1 SUMMARY`), the last only if the
margins of every page could be read.

`heading_unresolved` means that the page shows a bookmark's title that was not
written as a heading. The text is kept, the page is `partial` and carries a
notice. Until the next heading, its text then counts towards the previous
section.

**Tables.** Each table counts on its own. It is written as a Markdown table with
its CSV and row locations only if it is a rectangular grid without merged or
empty cells, all its text lies inside exactly one cell each, the parsers agree
on every cell, and its first row is evidenced as a header. The first header cell
must contain a letter, and no bare number may occur twice in the header, so a
data row such as `9 | 7 | 5` is not taken for one. Two printed tables that the
parsers read as one are not written as a table if drawn lines show the blank
strip between them (more than 0.8 points); a double line with a wider blank has
the same effect. Without such lines this cannot be seen. Where the layout of the rest
of the page is unresolved, a table is still kept if it also overlaps no other
proposed table and its text is one unbroken stretch of the native page text; it
replaces exactly that stretch. A page whose order came from a second opinion
holds no tables.

`table_unresolved` and its notice mean that at least one table on the page did
not pass; its text is kept as ordinary text without rows. Other tables on the
page can still be complete, and the page is `partial` either way.

**Second opinions in the report.** Each page has `second_pass_reasons`, what
the first pass could not settle, and `second_pass`, what came of it:

| `second_pass` | Reasons | Meaning |
| --- | --- | --- |
| `not_needed` | empty | nothing needed a review; the page can still have other gaps |
| `not_needed` | present | not requested, because an opinion cannot settle this page; always a gap |
| `resolved` | present | Docling ran and its opinion checked out against the native text |
| `unresolved` | present | Docling ran, but its opinion did not settle the page; a gap |

To count reviews, count `resolved` and `unresolved`, not pages with reasons.
`docling` appears in a page's `engines` only if that page was reviewed, and in
the document's list only if at least one page was. In reports from earlier
versions, `unresolved` always means that Docling ran.

**Sensitivity.** The folder holds the document's text and, on request, its
images. Give it, including the report, the same access restrictions as the
original; it is created with your normal file permissions. `--images`
authorizes only pictures of what the pages show, no other files. The CLI's own
messages contain no paths or page text. In Python, the engines' log records can
contain both: they are not printed by default, but reach any logging handlers
your application configures.

**Intake into Knowflake.** Conversion never writes to a knowledge base.
Install Core separately and pass it the original PDF, `document.md`,
`mapping.json` and an explicit list of the assets you authorize. Core needs
neither this package, the models nor `report.json`.

## CPU extra (`[cpu]`)

The optional `cpu` extra installs the engines for local CPU conversion:
LiteParse, pdfplumber, RapidOCR, ONNX Runtime (CPU) and Docling, plus, on
Linux only, the CPU builds `torch==2.16.0+cpu` and `torchvision==0.29.2+cpu`
so that no NVIDIA/CUDA wheels are pulled in. The base install above does not
change. Only [conversion](#conversion) uses these engines.

**Attachments.** Before any other parser sees the
snapshot, the conversion asks PDFium for the document's
attachment count and every page's annotation subtypes. It refuses with
`unsupported_input`, writing nothing, when PDFium reports an attachment or a
`FileAttachment` annotation, or when either check cannot complete (including
an unknown subtype). Passing means only that these checks reported no
attachment, not that the file is attachment-free: a file referenced only
through `/AF`, for example, passes. The converter never requests, follows,
exports or reads text from attachments, but the parsers receive the whole
original file and may read unreported embedded bytes internally. This is not
a sanitizer or isolation boundary; do not use it where policy requires proof
of attachment absence or forbids such internal reads. A report describes page
coverage only and does not certify the input.

**Visible image content.** RapidOCR reads the rendered
image regions of a page, or the whole page when it has no native text. It
uses only the models in its wheel; a missing or unusable model stops the
conversion with `ocr_unavailable` instead of downloading. Recognized text is
marked as OCR and never becomes a CSV or table row. Text that repeats the
native text at the same place is dropped; a differing value is kept beside it
and the page stays `partial`. Docling does not review such a page, so compare
both readings with the original. A letter or digit read into a plain solid shape
that cannot be one (a filled box or ellipse) is not given as text; a slim bar,
which may be an `I` or a dash, is kept and reported as uncertain, and so is a
reading where the pixels differ only faintly. Known limitation: a shape stored
with JPEG compression (seen at quality 75 and 95) is not recognized as plain, so
a false character such as `1` can appear as OCR text without an uncertainty
notice; shaded shapes may behave the same way. Without requested images the page stays
`partial`, because recognized text alone cannot account for a picture. With
them, each visible region is written as a PNG of what the page shows. Vector
drawings on a page with native text are not detected as visual content.

Tested on CPython 3.12, Linux aarch64: liteparse 2.26.0, pdfplumber
0.11.11, rapidocr 3.10.1, onnxruntime 1.32.0 (`CPUExecutionProvider`),
docling 2.159.1, docling-ibm-models 4.0.6, torch 2.16.0+cpu and
torchvision 0.29.2+cpu. Linux x86_64 resolves to the same CPU builds;
other platforms are not tested.

The `+cpu` builds come from the PyTorch CPU index. A published wheel cannot
carry that index, so add it when installing on Linux:

```sh
uv pip install "knowflake-convert[cpu]" --torch-backend cpu
# or
pip install "knowflake-convert[cpu]" --extra-index-url https://download.pytorch.org/whl/cpu
```

In this workspace, `uv sync --package knowflake-convert --extra cpu` uses
the lock, which takes torch and torchvision from the CPU index on Linux and
from PyPI elsewhere.

**Telemetry.** The official ONNX Runtime wheels turn Microsoft telemetry on
by default. Once `onnxruntime` is imported (RapidOCR imports it), the
process tries to resolve the telemetry host, even when offline. Set
`ORT_DISABLE_TELEMETRY=1` in the environment before Python starts:

```sh
export ORT_DISABLE_TELEMETRY=1
```

Setting it in `os.environ` also works, as long as that happens before
anything imports `onnxruntime`. In the tested setup this removed every DNS
lookup and network connection attempt without changing any results.
`onnxruntime.disable_telemetry_events()` alone was not enough: lookups
continued after it was called.

**Models.** RapidOCR ships its PP-OCRv6 small detection/recognition and
angle-classifier ONNX models inside its wheel (Apache-2.0, see
`MODEL_LICENSES.md` in its dist-info). Docling's layout and table models are
not installed with the package and are never bundled here: stage them
explicitly, at pinned revisions, before working offline:

```sh
MODELS=/path/to/docling-models
hf download docling-project/docling-layout-heron \
  --revision 8f39ad3c0b4c58e9c2d2c84a38465abf757272d8 \
  --local-dir "$MODELS/docling-project--docling-layout-heron"
hf download docling-project/docling-models \
  --revision fc0f2d45e2218ea24bce5045f58a389aed16dc23 \
  --include 'model_artifacts/tableformer/accurate/*' \
  --local-dir "$MODELS/docling-project--docling-models"
```

`hf` is installed by the extra (huggingface-hub). For conversion, set
`DOCLING_ARTIFACTS_PATH` to that directory:

```sh
export DOCLING_ARTIFACTS_PATH="$MODELS"
```

To check the staged models with Docling directly, use this tested
configuration (Docling 2.159.1):

```python
from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption

options = PdfPipelineOptions(
    artifacts_path="/path/to/docling-models",  # $MODELS above
    do_ocr=False,
    do_table_structure=True,  # TableFormer, default accurate mode
    accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU),
    enable_remote_services=False,
)
converter = DocumentConverter(
    format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
)
```

`do_ocr=False` is required: Docling enables OCR by default, and its default
OCR engine looks for OCR models under `artifacts_path`, which the staging
above does not provide, so pipeline setup fails. RapidOCR is used separately,
with the models in its wheel, not through Docling. In the tested
configuration Docling only read the staged models; with an empty
`artifacts_path` it stopped with a "Download the model" error instead of
downloading. Other Docling options are not covered by this test. Model licences:
docling-layout-heron Apache-2.0, docling-models (TableFormer)
CDLA-Permissive-2.0, as stated on their model cards. Keep the model files
out of Git and do not redistribute them without their licence terms.

The installed software carries its own licence files in each package's
dist-info. Note that `opencv-python-headless`, a transitive dependency,
bundles FFmpeg under the LGPL, and `liteparse` bundles its own PDFium.
