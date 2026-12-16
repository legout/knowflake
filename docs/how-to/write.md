# Capture and maintain knowledge

Write only when you have permission to change the bundle. This example uses the
Python API; CLI equivalents are described in the [command reference](../reference/cli.md).

## Write with permission

`Bundle.init("knowledge", language="de", project_root=".")` creates a bundle.
For existing data use `Bundle("knowledge", project_root=".")`. The project
root is fixed when opening the bundle and defaults to its parent. It anchors
`repo:` addresses and relative `original` paths. Local sources are relative to
the bundle unless absolute. Only the CLI expands `~`; in Python pass an explicit
path such as `Path.home().joinpath("rules.md").as_uri()`.

Open an existing bundle before running the example:

```python
from knowflake import Bundle

bundle = Bundle("knowledge", project_root=".")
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

For a coordinated batch of pages, see [Create linked drafts](linked-drafts.md).
