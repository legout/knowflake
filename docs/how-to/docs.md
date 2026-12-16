# Build the documentation

From a checkout, use Python 3.12+ and [uv](https://docs.astral.sh/uv/).
Zensical is a documentation-only dependency; it is not required by Knowflake.

Preview locally:

```sh
uv run --no-project --with zensical zensical serve
```

Build the site into `site/`:

```sh
uv run --no-project --with zensical zensical build --strict
```

The generated site is not committed. These commands do not publish it.
Changes to the documentation and Zensical configuration on `main` are built
and published to [GitHub Pages](https://legout.github.io/knowflake/) by the
`Deploy documentation` workflow.
