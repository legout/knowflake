# Migrate local captures

Migrate legacy local captures only with the owner's approval. Backups and
mappings can contain private paths and source material.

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
   `knowflake --vault knowledge repair --mapping FILE --apply` with the same project
   root. Never overwrite intervening edits. `complete` includes the diagnosis;
   `unchanged` means no work was pending for the confirmed entries.

Keep the original captures, mapping and `.history/` private. Completion is
not clearance to share: check the staged candidate separately.
