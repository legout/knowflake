# Knowflake

Read and maintain source-grounded Markdown knowledge bundles locally.
Markdown is the source of truth; a rebuildable SQLite FTS5 index supports
search. Knowflake provides a CLI and a Python API.

For proposed changes, see the [design notes on document intake and citation](project/handoff.md). The commands below describe the current package.

## Install

Requires Python 3.12+ and SQLite with FTS5. The package uses the Python
standard library; Git is required for sharing checks.

```sh
# CLI (ensure the uv tool bin directory is on PATH)
uv tool install knowflake

# Or install into an active Python environment
python -m pip install knowflake

knowflake --version
```

Installation does not create a bundle. To create and search one in a directory
you may write to:

```sh
knowflake --vault knowledge init --language en
knowflake --vault knowledge add "Meeting notes" --body "Review the schedule on Friday."
knowflake --vault knowledge search "schedule"
```

Visit the [documentation site](https://legout.github.io/knowflake/) or see the
[first bundle tutorial](docs/tutorials/first-bundle.md),
[how-to guides](docs/index.md), [CLI reference](docs/reference/cli.md),
[Python API reference](docs/reference/python.md), and
[bundle concepts](docs/explanation/bundles.md).
For a local documentation site, see [Build the documentation](docs/how-to/docs.md).

## Develop from a checkout

This repository is a uv workspace. The [core package](packages/knowflake/)
owns its version, source and tests. Run these commands from the repository root:

```sh
uv sync --locked --package knowflake --python 3.12
uv run --package knowflake knowflake --version
uv run --package knowflake python -m unittest discover -s packages/knowflake/tests
uv build --package knowflake --out-dir dist/knowflake
```

The independent [PDF inspection package](packages/knowflake-convert/) has
its own dependency (`pypdfium2`) and does not depend on the core:

```sh
uv sync --locked --package knowflake-convert --python 3.12
uv run --package knowflake-convert python -m unittest discover -s packages/knowflake-convert/tests
uv build --package knowflake-convert --out-dir dist/knowflake-convert
```

For an editable install into an existing environment, use
`python -m pip install -e ./packages/knowflake` instead of `-e .`.

## Python

```python
from knowflake import Bundle

bundle = Bundle("knowledge")
for hit in bundle.search("schedule", limit=3).hits:
    print(bundle.read(hit.path).title)
```

Opening a bundle does not create it or rebuild its index. Writes, migrations
and sharing require the owner's permission. The independent
[second-brain skill](https://github.com/legout/skills) ships its own CLI;
do not mix writers on one bundle.

Knowflake was formerly named `second-brain` and was renamed in 0.2.0. Its
CLI and self-tests originate from [legout/skills at c9a8ebb](https://github.com/legout/skills/tree/c9a8ebb1d985f885edbec126649f26cadd321fcb/skills/tools-and-research/second-brain/scripts)
(`sb.py` and `sb_lib/`, MIT; see [LICENSE](LICENSE)).
