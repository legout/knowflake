# Knowflake

Knowflake reads and maintains source-grounded Markdown knowledge bundles. Markdown
is the source of truth; SQLite FTS5 provides a rebuildable search index.

- New to Knowflake? Follow the [first bundle tutorial](tutorials/first-bundle.md).
- Working on a task? See the [reading](how-to/read-inspect.md), [writing](how-to/write.md)
  and [linked drafts](how-to/linked-drafts.md) guides.
- Looking up a command or method? Use the [CLI](reference/cli.md) or
  [Python API](reference/python.md) reference.
- Want to understand the model? Read [Bundles and evidence](explanation/bundles.md).

Knowflake requires Python 3.12+ and SQLite with FTS5. Git is required for
sharing checks. The package itself uses only the Python standard library.
