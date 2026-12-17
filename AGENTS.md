# Agent software factory

One **foreman** agent session runs this project. It triages GitHub issues, routes each one to a lane, starts **worker** agent sessions on its host (Herdr, Paseo, BB, or Orca), checks their results, and merges the work. The foreman follows the `foreman` skill. Workers follow the shared rules below and the section for their role.

## Project

- Repository: `legout/knowflake`. Default branch: `main`.
- Workspace: uv. Core package: `packages/knowflake/`. Run commands from the repository root.
- Setup: `uv sync --locked --package knowflake --python 3.12`
- Focused test: `PATH="$PWD/.venv/bin:$PATH" .venv/bin/python -m unittest discover -s packages/knowflake/tests -p '<test_file.py>'`
- Full gate (CI): No PR-triggered test workflow currently exists. The `Publish to PyPI` workflow builds and tests the wheel on version tags or manual dispatch; it publishes to PyPI and is not a PR gate. The documentation workflow deploys Pages from `main` or manual dispatch and is not a PR gate. Workers do not run either deployment workflow.
- Sources of truth: `project/specs/` for behavioral contracts, `project/plans/` for implementation plans, `project/adr/` for architectural decisions, `project/handoff.md` for direction, `CONTEXT.md` for vocabulary, and `README.md` and `docs/` for current behavior. A proposal or approved plan is not permission to implement. If they conflict with each other or with an issue, stop and ask the foreman.

## Authority (owner grant)

The foreman may do the following without asking:

- create, label, comment on, and close issues;
- create worktrees and branches, push `issue/*` branches, and open PRs;
- start, steer, and stop the worker sessions it started.

These always need the owner:

- merging a PR into `main`, even after its lane gate passes;
- a release, publish, deploy, or tag (including documentation deployment triggered by a merge);
- a force-push to `main`, or any rewrite of its history;
- a change to repository settings, secrets, or CI permissions;
- a new runtime dependency;
- deleting data or unmerged work;
- anything that no spec or ADR covers.

## GitHub is the state

| Label | Meaning |
|---|---|
| `lane:quick` · `lane:standard` · `lane:deep` · `lane:spike` | Route. The owner or the foreman sets it. |
| `status:ready` · `status:active` · `status:review` | Dispatchable · owned by a worker · PR waiting on its gate |
| `needs:owner` | Waits on a human decision. The question is in the last comment. |
| `ui` · `docs` | Picks the visual builder or the docs builder. |

Each issue body holds these fields:

- **Goal**
- **Acceptance criteria** (checkable)
- **Touches** (expected files or modules)
- **Source** (approved owner request, spec, ADR, or parent issue)
- **Validation** (agreed check and expected result, or applicable existing evidence)
- **Depends on #n**

One implementation issue produces one branch (`issue/<n>-<slug>`) and one PR, whose body says `Closes #n`. Only the foreman changes labels, merges, and closes issues.

## Shared rules (every session)

- Load the `agent-guardrails` skill before you implement, test, review, or claim completion.
- Use the simplest complete solution for the approved operating model. Preserve existing guarantees. Don't build abstractions, synchronization, recovery or configuration for hypothetical needs. Put extra ideas in one line of your report, not in code.
- If about 10–15 minutes pass without a checkable result, tell the foreman what's in the way and what you'll try next. No routine updates or automatic timeout.
- **Standard:** use the agreed evidence against an independent expectation. A real bug with a cheap, stable reproduction gets a failing regression test first; extend an existing test if possible. New behavior does not automatically require a new test.
- **Deep:** keep the independent tester's red → builder's green proof for behavior changes. Explicit project test and CI requirements apply in every lane.
- Reuse suitable fixtures, synthetic data, browser flows and tools. Run only the checks your brief assigns. Do not rerun a check that is already green unless something relevant changed.
- Run slow commands (full suites, builds, `gh run watch`) in the background where your host allows it, and never sleep-poll.
- **Talking to the foreman** happens on GitHub: post the comment your role asks for. If the brief assigns an attempt, include `Foreman-Attempt: <uuid>` and `Foreman-SHA: <full SHA>` on separate lines (the actual commit covered by the report; explain if a blocked preflight has none). Run the wake-up step if specified, then end your turn.
- Workers are child sessions. Do not run `memo` or write shared memory, wiki, or knowledge notes; global "parent session" rules do not apply to you.
- Workers never start other factory workers, merge, push to `main`, edit labels, or close issues.

## Writing workers (builder, tester, writer)

1. **Preflight before any write.** Check that your cwd, branch, and base match the brief. If anything differs, post `BLOCKED: <mismatch>` on the issue and end your turn.
2. Do your role's part:
   - `tester`: write tests only, and commit them red with a run that shows them failing for the right reason.
   - `builder`: implement the goal and show the agreed result. In the deep lane, the tester's tests are the oracle: never weaken them. If you think a test is wrong, post `BLOCKED: <why>` and end your turn.
3. Choose implementation details within the brief. If an unresolved choice changes scope, a promised interface, or acceptance, post `BLOCKED: <question>` on the issue and end your turn. Never guess an owner decision.
4. Commit in small steps with messages like `<type>: <what> (#<n>)`, then push the branch.
   - Builders and writers open the PR with `gh pr create --fill --body "Closes #<n>"`.
   - Testers push only.
5. Post a report as a PR comment, or as an issue comment if no PR exists. Include:
   - what you ran or observed, compared with what you expected (red/green when required);
   - each acceptance criterion marked ✅ with evidence, or ❌ with the reason;
   - any checks you skipped;
   - one line of extra ideas.
6. End your turn. A fresh worker handles any next pass.

## Read-only workers (reviewer, verifier)

- **Reviewer**: apply the dispatch contract pasted in your brief. Bundle all proven findings in one PR comment that ends with the verdict `pass` or `fix-first`. Then end your turn. Never edit files or start a recheck.
- **Verifier**: build the artifact and drive the issue's user journey through the real CLI or browser. Post what you observed against each acceptance criterion. Then end your turn. Report a failure; do not fix it.
