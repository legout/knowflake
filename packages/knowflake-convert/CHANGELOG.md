# Changelog

Notable changes to the `knowflake-convert` package. A version is released
only when its matching `convert-v<version>` Git tag exists.

## Unreleased

### Changed

- `convert` no longer refuses a PDF with a reported attachment, for example an
  electronic invoice with embedded XML. It converts the pages and never opens
  the attachment. The affected page gets the issue `attachment_omitted` and a
  notice and is `partial` (a failed page stays `failed`), so a published
  conversion with a reported attachment is always `partial` (exit 1). A PDF
  without any usable page still ends with `no_usable_content` and no output.
  The icon of a file annotation is kept out of OCR and images, and the log
  records of pdfplumber and pdfminer, which quote attachment names, are dropped
  while pdfplumber reads. The converter's own DEBUG record for a
  `conversion_failed` now holds only exception types and code locations, no
  messages.
  `unsupported_input` now means only that the check could not complete. The
  other parsers receive the whole file and may read embedded bytes internally.
  Do not use `convert` where policy requires prior proof that a file has no
  attachment.

### Fixed

- Digits that the PDF prints raised are now shown as raised in the reading copy
  and the CSV files, for example `400[↑1]`. **0.1.0 wrote wrong numbers**: 400
  with note 1 came out as `4001`, and words and codes came out as `CV1`.
  Documents with raised note digits or powers need a new conversion and intake;
  existing captures and citations are not changed. A search for `m2` no longer
  finds the marked places. A page with a raised run that could not be placed
  gets the issue `raised_digits_unmarked` and is `partial`.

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
