# Create linked drafts

Plan from a JSON object with a nonempty `pages` array. Use a file or `-` for stdin:

```sh
knowflake --vault knowledge pages paths drafts.json
knowflake --vault knowledge pages preview drafts.json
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
knowflake --vault knowledge pages apply drafts.json --expect-preview DIGEST
knowflake --vault knowledge doctor
# Only if doctor identifies an interrupted job and no conflict remains:
knowflake --vault knowledge pages resume JOB_ID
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
