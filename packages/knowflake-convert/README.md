# knowflake-convert

Inspect and analyse a local PDF offline before choosing how to convert it for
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
