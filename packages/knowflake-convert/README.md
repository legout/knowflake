# knowflake-convert

Convert a local PDF offline, on the CPU, into a Markdown reading copy with page
markers, table CSV files and a report on every physical page, ready to take into
[Knowflake](https://github.com/legout/knowflake). The package can also
[inspect a PDF and extract its native text](#inspection) without the conversion
engines. It does not depend on Knowflake Core.

## Quick start

### Install

Requires Python 3.12+. Tested on Linux aarch64 with CPython 3.12; other
platforms are not tested. In a virtual environment:

```sh
python -m pip install "knowflake-convert[cpu]"
# or
uv pip install "knowflake-convert[cpu]"
```

`[cpu]` adds the engines that conversion needs. Their models come inside the
installed packages; nothing is downloaded when you convert.

### Convert one PDF

```sh
knowflake-convert convert manual.pdf --output reading --images
```

`reading` must not exist yet. `--images` keeps pictures of the visible image
regions; leave it out to keep text and tables only.

The command exits 0 with status `ok` and 1 with status `partial`. `partial`
still writes the complete folder. In the one long manual that was measured, most
pages were `partial`.

Exit 1 alone does not mean there is a folder to use: a fatal error also exits 1,
writes nothing and leaves an older `reading` folder as it was. A script must
continue only on a reported `ok` or `partial`. `--json` prints that status. In a
script, run this instead of the command above:

```sh
report=$(knowflake-convert convert manual.pdf --output reading --images --json) || true
printf '%s' "$report" |
  python -c 'import json, sys; sys.exit(json.load(sys.stdin)["status"] not in ("ok", "partial"))' || exit 1
```

The `|| exit 1` stops the script on anything but a reported `ok` or `partial`,
also without `set -e`. The exit ends the script, so use this block in a script
file. Do not paste it into an interactive shell: there it would close the
shell.

### Read the result

- `reading/document.md` is the reading copy. A notice marks each known gap and
  says what it is; check those pages against the PDF.
- Digits printed raised are written as `[↑1]`: `400[↑1]` is 400 with a raised 1,
  not 4001, and `m[↑2]` is m². See [Raised digits](#conversion).
- `reading/tables/` holds the verified tables as CSV and `reading/images/` the
  pictures. Each folder exists only if it has something in it.
- `reading/report.json` lists status and issues for every page.
  `reading/mapping.json` tells Core where each page and table row is.

No status certifies the transcription. The notices in `document.md` explain
the gaps on each page; [Conversion](#conversion) covers selected issues.

### Take it into Knowflake

Conversion never writes to a knowledge base. Install Core, create a bundle and
ingest the original PDF together with the reading copy and the mapping:

```sh
python -m pip install knowflake
# or
uv pip install knowflake

knowflake --vault knowledge init --language en
knowflake --vault knowledge ingest manual.pdf --title "Manual" \
  --reading-copy reading/document.md --metadata reading/mapping.json \
  --asset tables/0001.csv --asset images/0001.png
knowflake --vault knowledge search --passages "pressure limit"
```

Core reads only the assets you name, with paths relative to the reading copy.
The two names above are examples: give one `--asset` for each file your folder
holds and you authorize. Ingest refuses a name that does not exist. Every CSV file is required: the mapping refers
to it, and ingest refuses without it. An image you leave out is not retained and
ingest warns about it. Core needs neither this package nor `report.json`.

## What to expect

- In the one long manual measured, most pages were `partial`.
- A published conversion of a PDF with a reported attachment, such as many
  electronic invoices, is always `partial`: the attachment is
  [not opened](#conversion).
- A table with merged or empty cells stays text.
- Headings come only from the PDF's bookmarks.
- OCR text is marked as such, can be wrong and never becomes a table row.

One full conversion of one manual was measured for 0.1.0, with `--images`:
1,456 pages took 46 minutes on four aarch64 cores shared with other work, with a peak of
1,470,192 KiB (1.51 GB) memory. It gave 782 headings and 288 tables, and 1,376
pages were `partial`. This is one observation, not a throughput promise. The
[changelog](https://github.com/legout/knowflake/blob/main/packages/knowflake-convert/CHANGELOG.md)
lists the known limits.

## Inspection

The inspection report accounts for every physical page and states what could be
observed on it. It does not write Markdown, render pages, run OCR or certify
that a page is blank or fully transcribed. [`convert`](#conversion) is a
separate operation that needs the [`[cpu]` extra](#cpu-extra-cpu).

The only runtime dependency of the base install is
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

Only a local regular file is read, once: the digest and all observations come
from that one snapshot. Inspection creates no files, follows no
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

## Extraction (Python)

`extract_pdf` is a separate, opt-in operation that streams the native text
layer of selected pages with compact provenance. It reads one snapshot of the
file under the input, privacy and error rules above and does not run
inspection.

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

**Boxes.** `page_box` and every other `box` are
`[left, bottom, right, top]` in unrotated PDF units (x right, y up), whatever
the page's `rotation`. `page_box` is the effective crop and media box, and the
boxes of spans and characters are clipped to it (`null` when unknown).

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

**Ctrl-C.** `extract` and `convert` stop at the next page or before the next
output; a long page or OCR step is finished first. A second Ctrl-C interrupts at
once and may show up as an ordinary error. The library installs no signal
handler: in Python, a `KeyboardInterrupt` raised inside a PDFium call can come
out as a failed page or an `InspectionError`, or be dropped, so discard the
result of an `extract_pdf` or `convert_pdf` call during which you pressed Ctrl-C.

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
knowflake-convert convert manual.pdf --output reading            # human summary
knowflake-convert convert manual.pdf --output reading-2 --json   # the report as JSON
knowflake-convert convert manual.pdf --output reading-3 --images # keep image regions
```

```python
from knowflake_convert import convert_pdf

report = convert_pdf("manual.pdf", output="reading", images=False)
```

**Unclear pages.** Where the reading order or the text of a page cannot be
verified, the page keeps its native text in the order stored in the PDF, under a
notice that says so. In columns that order can run across them. The notice reads
"the reading order could not be verified; text outside verified tables follows
the order stored in the PDF, which can differ from the printed order". Only new
conversions carry this text; earlier reading copies keep their former notice.
Such a page is
`partial` with `structure_unresolved`; `table_unresolved` or
`ocr_native_conflict` name a table or a differing recognized value as the cause.
Nothing is guessed and repeating the conversion does not settle the page: check
it against the original.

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
handled error or Ctrl-C before that step the private folder is removed and the
same path can be used again. A killed process can leave the private folder behind; delete it.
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
| `unsupported_input` | the check for attachments and file annotations could not complete |
| `cpu_unavailable` | the `[cpu]` extra is missing or incomplete |
| `ocr_unavailable` | RapidOCR's local models are missing or unusable |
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
replaces exactly that stretch.

`table_unresolved` and its notice mean that at least one table on the page did
not pass; its text is kept as ordinary text without rows. Other tables on the
page can still be complete, and the page is `partial` either way.

**Font characters.** Some documents print symbols with characters that only
their own font defines (Unicode private use, U+E000 to U+F8FF): elsewhere they
show as a blank, a box or an unrelated sign. They stay as they are in the text,
headings, tables and CSV files; nothing is guessed. `private_use_characters`
and its notice give the number of them in the page's native text, once per
occurrence, and make the page `partial`: look those places up in the original.
Text recognized by OCR is not counted.

**Unmapped characters.** Some fonts do not say which text their characters
stand for, so a printed label can arrive as other letters or signs. Where
PDFium reports such a Unicode mapping error, the characters stay as they are in
the text, headings, tables and CSV files; nothing is replaced.
`unmapped_characters` and its notice give their number in the page's native
text, once per occurrence, and make the page `partial`: compare them with the
original. They need not all be wrong, and no notice does not prove that the
text is right: a font can name a wrong character without PDFium reporting an
error. Text recognized by OCR is not counted. Where no exact number can be
given, the notice says "some characters".

**Raised digits.** A raised note digit has no separator in the PDF's text, so
400 with note 1 would read `4001`. Digits, a list such as `1, 2`, or digits
with a sign that the page prints smaller and raised, touching a letter or digit
before them or a digit after them, are written `[↑…]` in text, headings, tables
and CSV files: `400[↑1]`, `CV[↑1]`, `DIR[↑1, 2]`, `100/[↑1]80 kHz`, `m[↑2]`,
`10[↑-4]`. `document.md` escapes the brackets, so the rendered page shows them.
The converter does not say what the digits mean: notes and powers look alike.
Only horizontal, upright text is judged: in rotated or sloped text a raised
digit stays as it is, without an issue.
If it cannot tell where a raised run stands in the written text, it marks
nothing there; the page gets `raised_digits_unmarked` and a notice and is
`partial`. Limits: stars, letters such as `th`, digits after a space or
punctuation, OCR text and characters without a known position are not marked;
neither is a digit that the PDF does not set clearly smaller and higher, or
draws raised only inside its font. `extract` gives the text as it is. A search
for `m2` or `CV1` does not find a marked place; `m` or `CV` does. A source that
itself prints `[↑1]` cannot be told apart.

**Sensitivity.** The folder holds the document's text and, on request, its
images. Give it, including the report, the same access restrictions as the
original; it is created with your normal file permissions. `--images`
authorizes only pictures of what the pages show, no other files. The CLI's own
messages contain no paths or page text. In Python, the engines' log records can
contain both: they are not printed by default, but reach any logging handlers
your application configures. When a `conversion_failed` reports a caught
exception, the `knowflake_convert` logger writes one record at DEBUG, so it
appears only if you set up logging for that level. It names the exception types and the code
locations (file name, line, function), not the exception messages, so it quotes
no document text and no paths of your files.

**Intake into Knowflake.** Conversion never writes to a knowledge base.
Install Core separately and pass it the original PDF, `document.md`,
`mapping.json` and an explicit list of the assets you authorize. Core needs
neither this package nor `report.json`.

## CPU extra (`[cpu]`)

The optional `cpu` extra installs the engines for local CPU conversion:
LiteParse, pdfplumber, RapidOCR and ONNX Runtime (CPU). The base install above
does not change. Only [conversion](#conversion) uses these engines.

```sh
python -m pip install "knowflake-convert[cpu]"
```

Contributors: in a checkout of this repository, run this from its root to
install the package with the extra from the lock into the workspace
environment:

```sh
uv sync --locked --package knowflake-convert --python 3.12 --extra cpu
```

**Attachments.** Before any other parser sees the snapshot, the conversion asks
PDFium for the document's attachment count and every page's annotation subtypes.
A PDF with a reported attachment, of the document or as a `FileAttachment`
annotation, is converted page by page. The converter never requests, opens,
exports or follows an attachment and never uses it as a source, also with
`--images`. The result says that one exists: a notice and the issue
`attachment_omitted` on page 1 for attachments of the document, and on the page
that carries a file annotation. That page is `partial` (a failed page stays
`failed`), so a published conversion with a reported attachment is always
`partial`. A PDF without any usable page still ends with `no_usable_content`
and writes nothing: the notice is not content. No name, type or size of the
attached file is given. The icon of a file annotation is neither read by OCR nor
shown in page or region images; other annotations render as before. While
pdfplumber reads any PDF, the log records of it and of pdfminer are dropped,
because they quote what they parse, attachment names among it. If a check cannot
complete (including an unknown annotation subtype, or PDFium refusing to hide a
file icon), conversion stops with `unsupported_input` and writes nothing.

Limits:

- The other parsers receive the whole original file, including files with a
  reported attachment, and may read embedded bytes internally. The converter is
  no sanitizer and no isolation boundary. Where a policy forbids that, do not
  convert such files.
- Do not use this mode where policy requires prior proof that a file has no
  attachment.
- The checks see what PDFium reports. A file referenced only through `/AF`
  passes without a notice.
- For an electronic invoice the attached XML can be the legally relevant part.
  The reading copy holds only what the pages show.

A report describes page coverage only and does not certify the input.

**Visible image content.** RapidOCR reads the rendered
image regions of a page, or the whole page when it has no native text. It
uses only the models in its wheel; a missing or unusable model stops the
conversion with `ocr_unavailable` instead of downloading. Recognized text is
marked as OCR and never becomes a CSV or table row. Text that repeats the
native text at the same place is dropped; a differing value is kept beside it
and the page stays `partial`; compare both readings with the original. A letter
or digit read into a plain solid shape that cannot be one (a filled box or ellipse) is not given as text; a slim bar,
which may be an `I` or a dash, is kept and reported as uncertain, and so is a
reading where the pixels differ only faintly. Known limitation: a shape stored
with JPEG compression (seen at quality 75 and 95) is not recognized as plain, so
a false character such as `1` can appear as OCR text without an uncertainty
notice; shaded shapes may behave the same way. Without requested images the page stays
`partial`, because recognized text alone cannot account for a picture. With
them, each visible region is written as a PNG of what the page shows. Vector
drawings on a page with native text are not detected as visual content.

Tested on CPython 3.12, Linux aarch64: liteparse 2.26.0, pdfplumber
0.11.11, rapidocr 3.10.1 and onnxruntime 1.32.0 (`CPUExecutionProvider`), with
pypdfium2 5.15.2 and numpy 2.5.5 from the repository's lock and with pypdfium2
5.16.1 and numpy 2.6.0 as a package index resolved them for 0.1.0. Other
platforms are not tested.

**Telemetry.** The official ONNX Runtime wheels turn Microsoft telemetry on by
default: once `onnxruntime` is imported without `ORT_DISABLE_TELEMETRY` set, the
process tries to resolve the telemetry host, even when offline. Conversion sets
`ORT_DISABLE_TELEMETRY=1` itself, if the variable is not set, just before it
first loads RapidOCR. In the tested setup a conversion that ran OCR, through the
CLI or `convert_pdf`, made no name lookup and no network connection attempt.

This does not cover a process in which something imported `onnxruntime` before
the conversion, and it keeps a value you set yourself (`0` leaves telemetry on).
In those cases set the variable before Python starts:

```sh
export ORT_DISABLE_TELEMETRY=1
```

Setting it in `os.environ` also works, as long as that happens before
anything imports `onnxruntime`. `onnxruntime.disable_telemetry_events()` alone
was not enough: lookups continued after it was called.

**Models.** RapidOCR ships its PP-OCRv6 small detection/recognition and
angle-classifier ONNX models inside its wheel (Apache-2.0, see
`MODEL_LICENSES.md` in its dist-info). No other model is used or downloaded.

The installed software carries its own licence files in each package's
dist-info. Note that `opencv-python-headless`, a transitive dependency,
bundles FFmpeg under the LGPL, and `liteparse` bundles its own PDFium.
