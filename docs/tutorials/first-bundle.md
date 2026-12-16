# Create your first bundle

In this tutorial you will install Knowflake, create a local bundle, add a note,
and find it through the search index. Use a new directory that you are allowed
to write to.

## Install

You need Python 3.12+ with SQLite FTS5. Install the CLI with
[uv](https://docs.astral.sh/uv/) or pip:

```sh
uv tool install knowflake
# Alternatively, in an active Python environment: python -m pip install knowflake
knowflake --version
```

With `uv tool install`, ensure the uv tool bin directory is on your PATH.

## Create and search

Run these commands from a new working directory. They create and modify
`knowledge/` inside it:

```sh
knowflake --vault knowledge init --language en
knowflake --vault knowledge add "Meeting notes" --body "Review the schedule on Friday."
knowflake --vault knowledge search "schedule"
```

The search output includes the new note. The `add` command updates the
index; for changes made directly to Markdown files, explicitly run
`knowflake --vault knowledge index` before searching.

You now have a local bundle and can [read and inspect it](../how-to/read-inspect.md).
For source-backed material, use [capture and page](../how-to/write.md) instead of
treating an ordinary note as a source capture.
