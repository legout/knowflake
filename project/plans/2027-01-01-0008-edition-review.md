# 0008 · Review after a change of preferred capture — implementation plan

**Plan R1 · approved by the owner on 2027-01-01.** The owner approved [Spec 0008 R1](../specs/2027-01-01-0008-edition-review.md) and this plan for inclusion in the repository (“1. ja”). No tracker changes, implementation, publication or merge authorized. Before execution, obtain separate approval to start and make both documents available on the agreed base.

## First usable result

An editor asks an agent to compare the R4 page citing A with preferred B. The editor sees 12 → 8 minutes, the two page 2 citations and the unchanged local note. The page itself still says 12. The deliverable is a reproducible documented workflow for an agent using installed Knowflake 0.3.0, not a new command, model integration or UI.

## One documentation change, two checks

1. **Show the complete comparison (B1–B5).** A writer adds a short task prompt and worked report to `docs/how-to/read-inspect.md`. Start from a disposable local bundle with the two synthetic R4 editions and a page still citing A. Prepare it separately from review: the earlier exercise ended with a revised page, so its final state is not a valid starting fixture. Use `source` to confirm identities and preference, `impact` on A, `read` on the in-scope pages, `resolve` on A, `search(passages=True, capture_id=...)` on B and `resolve` on candidates. Re-read preference and page digest before reporting. Show the first result early. Check against authored values, not search rank: the five-minute pause is not the cycle. Compare the bundle file inventory and contents before and after the read-only run. No conversion rerun is needed if the original synthetic reading copies and mappings are available.
2. **Check the boundaries on the same workflow.** Use the written examples in B1–B5. In particular, try the wrong preference, a changed page number, R4 Plus instead of R4, conflicting or missing evidence, a historical statement and an imprecise dependency. For the conflict check have the fixture owner change the page or preference between reads. Require a withdrawn recommendation and no additional write. Compare a repeat against the new state. Record any unmet case and the exact missing public capability; stop before proposing code or broadening access.

## Decision after the trial

Accept the guide if a reader can reproduce an evidence-backed comparison and tell unresolved cases from no impact. Otherwise bring the smallest demonstrated gap to the owner. No real manuals, remote services, corpus benchmarks, product changes or release are needed for this decision. The earlier synthetic exercise established the individual reads, not acceptance of this report workflow.
