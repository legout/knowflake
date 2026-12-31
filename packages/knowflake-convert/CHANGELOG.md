# Changelog

Notable changes to the `knowflake-convert` package. A version is released
only when its matching `convert-v<version>` Git tag exists.

## 0.2.1 - 2026-12-31

**Some fonts do not say which text their characters stand for, so a printed
label can be wrong in the reading copy. 0.2.0 has no notice for this. 0.2.1
has one for the cases that PDFium reports and marks such a page `partial`, so
a document that was `ok` (exit 0) can now be `partial` (exit 1). The characters
are not corrected: where a label is wrong for this reason, a search for the
printed word still misses it.**

Existing output is not changed. To get the notice for a document, convert it
again. That is worth it where you need to know which pages to check against the
PDF, for example when labels in a reading copy show up as unrelated letters or
signs. Take the new reading copy into Knowflake only if you want the notice
there too.

### What stays a limit

- No notice does not prove that the text is right: a font can name a wrong
  character without PDFium reporting an error.
- A flagged character need not be wrong.
- Text recognized by OCR is not counted.
- A `failed` page gets no such notice.
- An error before publication leaves no new output folder. If only printing the
  result fails afterwards (`output_failed`), the folder is complete: use its
  `report.json`.

### Changed

- A page with characters that PDFium cannot map to Unicode gets the issue
  `unmapped_characters` and a notice and is `partial`. The notice gives their
  number in the page's native text; where no exact number can be given, it says
  "some characters". No character is replaced.

## 0.2.0 - 2026-12-30

**An attachment that PDFium reports, as in many electronic invoices, no longer
stops a conversion by itself. If output is written, it is `partial` (exit 1).
The attachment is not opened, and its content is missing from the reading
copy.**

0.1.1 refuses such files with `unsupported_input`. A script that used that code
to set them aside must now also look for the issue `attachment_omitted` on the
pages in `report.json`. Keep handling errors separately: errors before
publication, such as `unsupported_input` or `no_usable_content`, leave no new
report.

Documents converted with 0.1.1 need no new conversion. Documents converted with
0.1.0 that print raised digits still do; see 0.1.1.

### What stays a limit

- The attachment is never opened and is never a source of the reading copy.
- The other parsers receive the whole file and may read embedded bytes
  internally.
- Do not use `convert` where policy requires prior proof that a file has no
  attachment.
- The check sees what PDFium reports. A file referenced only through `/AF`
  passes without a notice.

### Changed

- `convert` no longer refuses a PDF with a reported attachment. It converts the
  pages.
- Each affected page gets the issue `attachment_omitted` and a notice and is
  `partial`; a failed page stays `failed`. A published conversion with a
  reported attachment is therefore always `partial`.
- A PDF without any usable page still ends with `no_usable_content` and no
  output.
- `unsupported_input` now means only that the check could not complete.
- The icon of a file annotation is kept out of OCR and images.
- While pdfplumber reads, the log records of pdfplumber and pdfminer are
  dropped, because they quote attachment names.
- The converter's own DEBUG record for a `conversion_failed` now holds only
  exception types and code locations, no messages.
- The notice on a page whose reading order is unverified now reads "the reading
  order could not be verified; text outside verified tables follows the order
  stored in the PDF, which can differ from the printed order". Only new
  conversions carry this text; existing output is not changed. The affected
  pages, the issue `structure_unresolved` and the status `partial` are the same.

## 0.1.1 - 2026-12-30

**If you converted documents with 0.1.0, check them for raised digits. 0.1.0
could write wrong numbers.**

### What was wrong in 0.1.0

A digit that the PDF prints raised, such as a note digit or a power, was written
directly after the word or number before it. 400 with note 1 came out as `4001`,
words and codes with a note came out as `CV1`, and m² as `m2`. 0.1.0 gives no
notice for this.

### Which documents to convert again

Every document that prints raised note digits or powers. Look for them in the
PDF: the text of a 0.1.0 reading copy or CSV file does not show which digit was
raised. The `mapping.json` of a conversion names the version that made it.

Convert those documents again and take the new reading copy into Knowflake.
Existing captures and citations are not changed.

### How to upgrade

```sh
python -m pip install --upgrade "knowflake-convert[cpu]"
# or
uv pip install --upgrade "knowflake-convert[cpu]"
```

### Fixed

- Digits that the PDF prints raised are now shown as raised in the reading copy
  and the CSV files, for example `400[↑1]`. A search for `m2` no longer finds
  the marked places. A page with a raised run that could not be placed gets the
  issue `raised_digits_unmarked` and is `partial`. Not every raised digit is
  marked; see
  [Raised digits](https://github.com/legout/knowflake/blob/main/packages/knowflake-convert/README.md#conversion)
  in the README for the limits.

## 0.1.0 - 2026-12-29

First release. It does not depend on Knowflake Core.

### What it does

- `inspect` reports every physical page of one local PDF and checks its
  bookmarks. `extract` streams the native page text with positions. Both need
  only the base install.
- `convert`, with the `cpu` extra, turns one PDF into a new folder with a
  Markdown reading copy with page markers, a page mapping for Knowflake Core's
  intake, a per-page report, CSV files of verified tables and, with `--images`,
  pictures of the visible image regions. It runs on the CPU without network
  access. A notice marks every known gap.

Install with `python -m pip install "knowflake-convert[cpu]"` on Python 3.12+.
The [README](https://github.com/legout/knowflake/blob/main/packages/knowflake-convert/README.md)
has the quick start and the full contract.

### Known limits

- Most pages of the one long manual measured were `partial`. A page is
  `partial` when, for example, its reading order or a table on it cannot be
  verified. Check those pages against the original. No status certifies the
  transcription.
- Tables with merged or empty cells stay text, as do tables whose header is not
  evidenced.
- Headings come only from the PDF's bookmarks.
- OCR text is marked as OCR, can be wrong and never becomes a CSV or table
  row. A plain shape stored with JPEG compression can be read as a false
  character without an uncertainty notice. Vector drawings on a page with
  native text are not detected as visual content.
- ONNX Runtime has telemetry on by default. `convert` switches it off with
  `ORT_DISABLE_TELEMETRY=1` if the variable is not set. That is too late if
  the process imported `onnxruntime` earlier; see Telemetry in the README.
- Only Linux aarch64 with Python 3.12 is tested. Publishing the output folder
  is tested on Linux only.

### Measured

One full conversion of one manual, with real OCR and `--images`, on Linux
aarch64 with CPython 3.12.8 and the versions of the repository's lock:

| Measure | Result |
| --- | --- |
| Physical pages | 1,456 |
| Wall time | 46 min on four cores shared with other work |
| Peak memory | 1,470,192 KiB (1.51 GB) |
| Headings | 782 |
| Tables | 288 |
| `partial` pages | 1,376 |

This is one observation, not a throughput promise or an accuracy rate.
