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

To plan linked drafts, continue with [Create linked drafts](linked-drafts.md).
