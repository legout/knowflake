# Read and inspect a bundle

Open an existing bundle without creating it or rebuilding its index.

## Read an existing bundle

```python
from knowflake import Bundle

bundle = Bundle("knowledge")
for hit in bundle.search("Fristen", passages=True, limit=3).hits:
    page = bundle.read(hit.path)
    for citation in page.citations:
        evidence = bundle.resolve(citation)
        print(evidence.path, evidence.heading, evidence.text)
```

All paths are relative to the selected bundle, never to a later working directory.
Use `personal=True` explicitly for personal material. Search returns an empty
`hits` list on a miss. A missing bundle, file or index raises `FileNotFoundError`;
invalid paths and missing or ambiguous anchors raise `ValueError`. A citation
without a fragment returns the whole document with no anchor. Reads never build
the index. Only run `knowflake --vault knowledge index` with permission.

## Inspect and check

- `bundle.neighbors(path)` returns directed edges. `bundle.path(start, goal)`
  follows links in either direction. `bundle.impact(path)` explains which files
  depend on the target, excluding navigation. `bundle.contradictions()` lists
  declared conflicts and evidence on both sides. None requires a search index.
- `bundle.lint()` separates structural blockers from hints. `bundle.doctor()`
  returns actions and hints without repairing anything. `bundle.orphans()`
  distinguishes uncited captures from other files without inbound links.
  `bundle.dedup(threshold=0.75)` returns candidate pairs and similarity scores.
- `bundle.eval([{"q": "Fristen", "gold": ["references/fristen.md"]}])`
  reports page ranks, hit rates and MRR@10. It does not evaluate passages.
- `from knowflake import check_share`: call `check_share("knowledge")` on
  the staged Git candidate even when its bundle markers are absent from the
  working tree. Each personal blocker reports only `personal/`. A clean report
  does not check Git history, secrets in prose or distribution rights.

## Inspect evidence and preview linked drafts

`knowflake --vault knowledge evidence sources/2026-01-10/regeln.md` returns JSON for
that capture, not its successor. In Python use `doc = bundle.read(path)`.
See `doc.metadata` for identity, version, original hash and capture scope.
Each item in `doc.sections` has the heading, text and a nullable anchor.
Repeated headings stay separate and cannot be cited by anchor. A recorded
`twin` is the same evidence, not independent confirmation.

## Cite one occurrence in supplied text

```python
result = bundle.ingest(text=manual_text, title="Limits manual", source_id="limits")
hit, = bundle.search("Blue", passages=True, source_id="limits").hits
evidence = bundle.resolve(hit.citation)
print(evidence.text, evidence.sections)
```

`hit.citation` is `knowflake://<bundle>/<capture>/<passage>`. It names one
occurrence, so two identical list items under two equal headings keep distinct
citations, and an index rebuild does not change them. `evidence.text` is the
exact supplied text; the section path is context, not part of the quotation.
Supplied text records no original file, digest or address. The same citation
works with `knowflake --vault knowledge evidence CITATION --json`.

## Cite a passage from a maintained page

```python
link = bundle.cite(hit.citation, from_page="references/limits.md")
# [Limits manual](../sources/limits/<capture>/capture.md "knowflake://<bundle>/<capture>/<passage>")
```

`knowflake --vault knowledge cite CITATION --from-page references/limits.md`
prints the same link. Put it in the page body: the relative destination opens
the reading copy in an ordinary Markdown reader, and the quoted title binds the
link to that passage. Reading the page, `impact`, `lint` and resolution follow
the title, not the path, so promoting a later edition does not change what the
page cites. The same holds for a titled link in `## Sources` (a `cites` edge) or
in `## Relations` (its typed edge), for `pages preview`/`apply`, `doctor`, and
the evidence `contradictions` reports, which lists the bare URI.

- If the capture moved inside the bundle, the identity still resolves and
  `lint` reports a `stale citation path` hint.
- If the path names another capture, `lint` reports a `conflicting citation
  path`; the identity still resolves to the cited capture, never the other one.
- An unknown passage, capture or another bundle's URI is an invalid evidence
  anchor; nothing falls back to the file, a heading or the preferred capture.
- A link without that title, or with any other title, is an ordinary link. A
  page revision that drops or replaces a bound URI removes that evidence and is
  refused unless you pass `--drop-evidence`.

## Keep an original with its page mapping

```python
result = bundle.ingest("manual.pdf", reading_copy="manual.md", metadata="mapping.json",
                       title="Manual", source_id="manual")
print(result.status, result.warnings)
evidence = bundle.resolve(hit.citation, verify=True)
print(evidence.locations, evidence.original_status, evidence.verified_now)
```

The original's exact bytes are archived once under `_raw/sha256/<digest>/`, so
the inputs may be removed afterwards. The optional mapping (`schema_version`
1) supplies `coverage` (`page_count`, per-page `status`) and text `items` with
byte ranges and `pdf_page`/`printed_label` locations; only those supplied
pairs are reported. Pages not accounted for and passages without a location
appear in `warnings`; the capture is still searchable. Pass
`archive_original=False` (`--no-archive-original`) when copying is not
permitted. `original_status` is `not_archived`, `available`, `missing` or,
after `verify=True` (`evidence CITATION --verify`), `damaged`. If an ingest
returns `incomplete`, repeat it with the same source ID: earlier evidence
stays resolvable and the retry completes one capture and one archived copy.

## Choose the current edition

```python
a = bundle.ingest("manual-a.txt", title="Manual", source_id="manual", edition="A")
b = bundle.ingest("manual-b.txt", title="Manual", source_id="manual", edition="B")
print(bundle.source("manual").preferred_capture_id == a.capture_id)  # True: arrival changes nothing
bundle.promote(b.capture_id)  # knowflake --vault knowledge promote CAPTURE_ID
current = bundle.search("Blue", passages=True, source_id="manual").hits
older = bundle.search("Blue", passages=True, source_id="manual", history=True).hits
```

The first full, accounted-for capture becomes preferred; later editions and
corrected reading copies are kept as history until you promote one.
Ordinary passage search then uses the preferred capture; `history=True`
(`--history`) adds older captures and `capture_id=` (`--capture-id`) targets
one. Citations saved earlier still resolve to their own capture. A promoted
excerpt or capture with page gaps keeps its warnings in `source`, search hits
and `resolve`, as does a capture whose mapping places text on a page reported
blank or failed or leaves passages without an original location; such a capture is never preferred automatically. An intake
stopped before it finished, including while recording the preference, cannot
be promoted or become current until you repeat it. If the preferred capture is
missing or unusable, current search, `source` and `sources` report `broken_preference` rather than an
empty result or another edition; `history=True`, `capture_id=` and saved
citations still work, and `promote` fixes the preference. `knowflake --vault knowledge source manual` shows the captures,
editions, coverage, archive state and preference, and the generated
`sources/manual/index.md` links every capture.

## Keep figures and read context

```python
result = bundle.ingest("manual.pdf", reading_copy="manual.md", metadata="mapping.json",
                       assets=["images/a.png"], title="Manual", source_id="manual")
evidence = bundle.resolve(figure_citation, verify=True)
print(evidence.text, evidence.locations, evidence.figure_status)
print(bundle.context(hit.citation, scope="parent").context)
```

Only images named in `assets` (`--asset images/a.png`) are read: each is a
path relative to the reading copy, embedded as its own Markdown block or inline
within a paragraph (the paragraph text stays unchanged), and is
copied beside the capture in the same relative layout, so the embed still
works offline after the inputs are removed and the bundle is moved. Other
image references are left as text and reported in `warnings`; nothing is
fetched. A mapping `figure` item may add `label`, `caption_range` and page
locations; the label and caption make the figure searchable, and the figure's
quotation is the embed itself, never a value read from the drawing.
A mapped figure whose image was not supplied keeps its occurrence, label,
caption and locations with `figure_status` `not_supplied` and a warning; its
file is never opened.
`evidence CITATION --verify` reports `figure_status` `damaged` when the stored
image changed and `missing` when it is gone. Supplying a changed image creates
a new capture; the earlier one is never rewritten. `context` (`knowflake
context CITATION --scope ... --json`) returns section, parent or neighboring
text separately from the unchanged quotation.

## Cite table rows

A Markdown table in the reading copy is one `table` passage; each data line
after its delimiter row is its own row target, so two rows holding `0012` in
different tables resolve separately with `row`, `table_passage_id`, section,
capture and the exact row line. A table inside a fenced code block stays one
code passage without rows. A large table can be supplied as CSV: name it
in the mapping and authorize it with `assets` (`--asset limits.csv`), relative
to the reading copy.

```json
{"schema_version": 1, "items": [
  {"kind": "table", "path": "limits.csv", "label": "Limits", "locations": [{"pdf_page": 38}],
   "rows": [{"row": 1, "locations": [{"pdf_page": 38, "printed_label": "A-12"}]}]}]}
```

`row` counts logical CSV records from 1 after the header, so a quoted field
spanning lines stays one record; the quotation is the record without its line
break, and literal values such as `0012` are kept. Only listed rows become row
targets. Unlisted rows remain searchable through the table, whose search hits
and evidence carry its location and a limitation in `warnings` instead of a
guessed row. A row location on a page reported blank or failed is flagged like
any contradictory mapping and keeps the capture from becoming preferred
automatically.
`table_status` is `available`, `missing` or `damaged` for the CSV table and its
rows; changed bytes are never quoted.

To plan linked drafts, continue with [Create linked drafts](linked-drafts.md).
