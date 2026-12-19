# knowflake-convert

Inspect a local PDF offline before choosing how to convert it for
[Knowflake](https://github.com/legout/knowflake). The report accounts for
every physical page and states what could be observed on it. It does not
write Markdown, render pages, run OCR or certify that a page is blank or
fully transcribed. This package does not depend on Knowflake Core.

Requires Python 3.12+. The only runtime dependency is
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

Only a local regular file is read. Neither interface creates files, follows
links or uses the network. The report contains no path and no page text, but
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
