# Knowflake

Read and maintain source-grounded Markdown knowledge bundles locally.
Markdown is the source of truth; a rebuildable SQLite FTS5 index supports
search. The CLI and Python API use the same bundle.

Requires Python 3.12+ and SQLite with FTS5. The package uses the Python
standard library; Git is required for sharing checks.

```sh
# Install the CLI
uv tool install knowflake

# Or install the CLI and Python API into an active environment
python -m pip install knowflake
```

```sh
knowflake --vault knowledge init --language en
knowflake --vault knowledge add "Meeting notes" --body "Review the schedule on Friday."
knowflake --vault knowledge search "schedule"
```

```python
from knowflake import Bundle

bundle = Bundle("knowledge")
for hit in bundle.search("schedule", limit=3).hits:
    print(bundle.read(hit.path).title)
```

See the [documentation](https://legout.github.io/knowflake/) and
[repository](https://github.com/legout/knowflake) for tutorials, API details
and development instructions.
