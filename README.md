# Second Brain

Local Markdown knowledge bundles with a rebuildable SQLite FTS5 index. Python 3.12+,
standard library only. Git is required for sharing checks.

The CLI and its self-tests originate from [legout/skills at c9a8ebb](https://github.com/legout/skills/tree/c9a8ebb1d985f885edbec126649f26cadd321fcb/skills/tools-and-research/second-brain/scripts)
(`sb.py` and `sb_lib/`, MIT; see LICENSE). The distribution provides `sb` and
the `second_brain` import. Run `sb --version` or `sb --help` after installing.

## Install

Install from this repository (not yet on PyPI); neither command initializes
a bundle. Python 3.12+ with SQLite FTS5.

```sh
# CLI for the skill; put the tool bin directory on PATH
uv tool install git+https://github.com/legout/second-brain
sb --version
# Library in an application's own environment, independent of the tool
uv pip install --python .venv/bin/python git+https://github.com/legout/second-brain
```

With pip: `pip install git+https://github.com/legout/second-brain`. A wheel built
locally (see below) installs with `uv tool install dist/<wheel>`.

## Skill

The agent skill is not part of this repository. It lives in the
[legout/skills](https://github.com/legout/skills) catalog and requires the installed
CLI (`second-brain >=0.1.0,<0.2.0`); it never installs it:

```sh
npx skills add legout/skills --skill second-brain --global --agent pi --yes --copy
```

The catalog also offers **Portable**, a skill ZIP with the same package contents
and no installation. Keep an unpacked skill separate from your Markdown data.

## Read an existing bundle

```python
from second_brain import Bundle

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
the index. Only run `sb --vault knowledge index` with permission.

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
- `from second_brain import check_share`: call `check_share("knowledge")` on
  the staged Git candidate even when its bundle markers are absent from the
  working tree. Each personal blocker reports only `personal/`. A clean report
  does not check Git history, secrets in prose or distribution rights.

## Inspect evidence and preview linked drafts

`sb --vault knowledge evidence sources/2026-01-10/regeln.md` returns JSON for
that capture, not its successor. In Python use `doc = bundle.read(path)`.
See `doc.metadata` for identity, version, original hash and capture scope.
Each item in `doc.sections` has the heading, text and a nullable anchor.
Repeated headings stay separate and cannot be cited by anchor. A recorded
`twin` is the same evidence, not independent confirmation.

Plan from a JSON object with a nonempty `pages` array. Use a file or `-` for stdin:

```sh
sb --vault knowledge pages paths drafts.json
sb --vault knowledge pages preview drafts.json
```

Pass the array itself to `bundle.page_paths(pages)` or `bundle.preview_pages(pages)`.
Start with just `kind` and `title` for the final bundle-relative paths. For
preview, add a complete Markdown `body` and a list of `related` paths to each
entry. Each list must include an existing capture. Drafts may link to one
another, including in `## Relations`; those links do not replace evidence.
Optional fields: `tags`, `aliases`, `stale_after`, and `status` (draft only).

Both commands are read-only. Blockers use one-based entry numbers and
produce exit 1. Only a valid full preview returns a digest binding the
input, vacant destinations and bytes of required files. It grants no
permission to create pages.

## Create linked drafts with permission

After reviewing the preview and obtaining write approval, use the same input:

```sh
sb --vault knowledge pages apply drafts.json --expect-preview DIGEST
sb --vault knowledge doctor
# Only if doctor identifies an interrupted job and no conflict remains:
sb --vault knowledge pages resume JOB_ID
```

In Python, `bundle.apply_pages(pages, expect_preview=digest)` and
`bundle.resume_pages(job_id)` return a `PageResult` with `job_id` and `paths`.
The lock protects the final check. Changed input, occupied paths or changed
evidence require a new preview. Each page appears complete, but readers of
Markdown may see the first page before its links work.

An open job blocks search and other writes (`IncompleteBundleError`).
Use `bundle.doctor().actions` to find the `pages` diagnostic and its
`job_id`. If files conflict, save foreign work separately and restore the
expected state manually before resuming. No automatic rollback. Resuming
a completed job returns the receipt without rewriting pages, log or index.

Keep `.history/sb-pages/` private. It holds pending drafts and progress;
only receipts remain after completion. Publication needs both a local
`doctor` check for unfinished jobs and a separate `lint --share` check
of the staged files. Neither authorizes sharing. A finished checkout can
rebuild its index from Markdown without the job directory.

## Write with permission

`Bundle.init("knowledge", language="de", project_root=".")` creates a bundle.
For existing data use `Bundle("knowledge", project_root=".")`. The project
root is fixed when opening the bundle and defaults to its parent. It anchors
`repo:` addresses and relative `original` paths. Local sources are relative to
the bundle unless absolute. Only the CLI expands `~`; in Python pass an explicit
path such as `Path.home().joinpath("rules.md").as_uri()`.

```python
capture = bundle.capture("Rules", "## Limit\n12 minutes", source_id="rules",
                         source="https://example.org/rules", source_version="v1")
page = bundle.page("reference", "Limits", f"See [rule](../{capture.path}#limit).",
                   related=[capture.path])
current = bundle.read(page.path)
bundle.page("reference", current.title, "Review daily. " + current.body,
            related=current.related, sources=current.sources,
            expect_sha256=current.sha256, reason="Clarify review frequency")
```

`add`, `idea`, `capture`, `page` and `verify(path, by="agent:reviewer")` return
a bundle-relative path, an index report (none for a reused capture), and the
archive path on revision. Pass lists for tags, aliases, related paths and
sources. Read the current page before revising: declarations and citations
must be preserved unless explicitly withdrawn. Only record real reviews.
The CLI and library share a write lock. `index()` rebuilds derived views;
`lint(fix=True)` rebuilds only on drift and returns the rechecked report.
Retraction is console-only.

## Migrate local captures only with owner approval

1. `bundle.preview_repair()` is read-only. Inspect chains, affected files,
   manual steps and blockers. A preview never authorizes a write.
2. `bundle.write_mapping(target)` creates a new private JSON Lines file and
   returns its chain count. Use an absolute path outside the bundle and Git:
   the template contains local addresses. Relative mapping paths in Python
   use the bound project root.
3. Have the owner check the source identity, address and versions, resolve
   ambiguous citations and confirm only the intended entries. Inspect
   `bundle.preview_repair(target)` before approving the actual migration.
4. Only then call `bundle.apply_repair(target)`. It rereads the mapping and
   rechecks the bundle under the write lock. Inspect the returned
   `RepairReport.state`: `blocked` or `stopped` needs review; `switched` means
   the links changed but structural checks failed. Resolve the reported
   problems before resuming with the same mapping in Python or via
   `sb --vault knowledge repair --mapping FILE --apply` with the same project
   root. Never overwrite intervening edits. `complete` includes the diagnosis;
   `unchanged` means no work was pending for the confirmed entries.

Keep the original captures, mapping and `.history/` private. Completion is
not clearance to share: check the staged candidate separately.

Build with `uv build --wheel`. From outside the checkout with the wheel installed
in a fresh environment, run `sb selftest` and
`python -m unittest discover -s /path/to/second-brain/tests`.
