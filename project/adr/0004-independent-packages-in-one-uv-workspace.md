# Independent packages in one uv workspace

**Decision confirmed by the owner · 2026-12-17 · E62–E69.** Develop `knowflake` and `knowflake-convert` as peers under `packages/` in one uv workspace. The repository root owns the workspace configuration, shared lockfile, documentation and planning. Each package owns its project metadata, source, tests, version and release.

A shared repository lets a change to the portable intake format be reviewed against producer and consumer together. Putting conversion in the core would make an offline reader depend on conversion tooling. Separate repositories would make coordination harder. A workspace shares development constraints, not runtime requirements: the two distributions must install independently, and engine choices must be compatible with the shared resolution.

The converter produces a reading copy, authorized resources and an optional [intake mapping](../specs/2026-12-16-0001-document-ingest.md#d14--accept-converter-output-without-depending-on-a-converter). It neither assigns Knowflake identities nor writes a bundle. Core ingestion and retrieval must work without the converter, a model or network access.

Migrate the existing core separately before implementing Plan 0001. Preserve the published name, Python imports and CLI. The layout decision neither authorizes execution nor requires publishing an empty converter package.
