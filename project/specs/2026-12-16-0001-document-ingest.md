# 0001 · From a document to a verifiable citation

**Draft R1 · 2026-12-16 · Not approved for implementation.** First slice of the [Knowflake direction](../handoff.md). Terms: [vocabulary](../../CONTEXT.md).

A reader with only Knowflake can find a passage in a manual and open the exact original that supports it. A caller using the public Python API and a person using the CLI must get the same evidence. Start with plain text or a PDF and a supplied Markdown reading copy. No generated article, embedding model or external application is required.

## Proposed acceptance criteria

1. **D1 · Preserve the original.** Given permission to copy, document intake keeps the original bytes by default, relates the reading copy to them and records source identity, edition when known, separate original and text hashes, and coverage. Move the input away: the archived original still opens and matches its hash. A link alone must not count as an archive. Ordinary excerpt capture remains available.
2. **D2 · Find the right occurrence.** Before any synthesis, search and cite each occurrence of a repeated heading or numbered item independently. A citation identifies the bundle, source, original revision, capture and passage. Show the chapter, PDF page, printed page and figure or table when available. Do not invent a printed number. Rebuilding the index must not redirect citations.
3. **D3 · Distinguish evidence from extraction.** Quote text from the identified reading copy and expose the original location. Mark omitted pages, broken text and image-only values explicitly. A figure reference is not a verified text quote. A missing or changed archive cannot be reported as verified. Resolving a citation does not certify the factual claim.
4. **D4 · Keep history.** A new edition or corrected reading copy can be found without retargeting old citations. Show which maintained pages depend on the older evidence; do not silently rewrite them. A revision of a maintained recommendation alone must also be distinguishable from its previous wording.
5. **D5 · Retry safely.** Repeating an identical intake does not duplicate the capture or archived bytes. After interruption, previously usable evidence remains intact; an incomplete import is not presented as complete. Retrying converges to one usable result.

## Worked example for review

Use a synthetic manual A with two sections titled “Limits”, both starting with item 1. PDF page 3 (printed 1) says “Blue: 12 minutes”; PDF page 7 (printed 5) says “Green: 20 minutes”. Page 8 is a drawing with no extractable text. Edition B changes only Blue to 15 minutes.

- Ask for each color in A. Expect two distinct passages, the correct times and the respective page pairs. A search result for the correct file alone fails this check.
- Import B, remove the input files and rebuild the index. A current Blue lookup identifies B; the saved A citation still opens page 3 of A and quotes 12 minutes. If A's archived bytes are damaged, report the gap rather than substitute B.
- Ask about the drawing. Return its location and the extraction limitation, never a fabricated text quote.

**Before implementation:** agree how passage identity survives repeated headings, how reading-copy coverage is supplied, and what happens when copying is not permitted. CLI spelling, automatic PDF conversion, bulk import, cross-bundle search and vector ranking are outside this first contract.
