# Knowflake

Maintain source-grounded Markdown bundles with the CLI or Python API.
Ingest reading copies, search passages and cite the exact edition, figure or
table row. Preview a selection offline before publishing it to S3. Readers
can search published versions and resolve citations without a local bundle.

Everyone who can read the bucket can see the full text in reading copies and
the index even if you withhold the originals; [preview](https://github.com/legout/knowflake/blob/main/docs/reference/cli.md#publication-preview)
neither scans for secrets nor redacts them.

Requires Python 3.12+ and SQLite with FTS5. The base package uses only the Python
standard library; Git is required for sharing checks.

```sh
# Install the CLI
uv tool install knowflake

# Or install the CLI and Python API into an active environment
python -m pip install knowflake
```

For optional features, install the combination you need in the environment
where you run Knowflake:

```sh
python -m pip install "knowflake[sqlite-hybrid]"     # SQLite text + vectors
python -m pip install "knowflake[lancedb]"           # LanceDB text
python -m pip install "knowflake[lancedb-hybrid]"    # LanceDB text + vectors
python -m pip install "knowflake[s3]"                # remote evidence
python -m pip install "knowflake[s3,lancedb]"        # publish and search
python -m pip install "knowflake[s3,lancedb-hybrid]" # with vectors
```

SQLite text search and publication preview need no extras. For hybrid
search, supply the [local multilingual E5-small files](https://github.com/legout/knowflake/blob/main/docs/reference/cli.md#hybrid-search).
Knowflake does not download them.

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

See the [CLI reference](https://github.com/legout/knowflake/blob/main/docs/reference/cli.md),
[Python reference](https://github.com/legout/knowflake/blob/main/docs/reference/python.md),
[documentation](https://legout.github.io/knowflake/) and
[repository](https://github.com/legout/knowflake) for tutorials, API details
and development instructions.
