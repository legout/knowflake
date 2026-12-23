# How much precision can a PDF grid decision claim?

2026-12-19 · Offline prototype only. [PR #34 review](https://github.com/legout/knowflake/pull/34#issuecomment-7873461210), head `2448be5`, [Spec 0004 R2](../specs/2026-12-19-0004-pdf-structure-and-layout.md). Synthetic PDFs only. No product edits or new dependencies.

## Reproduction

On a 200-unit page, four hairlines at y = 10, 20, 30, 40 run from x = 0 to 100 before scaling by 0.7. With translation −50, the measured end was 19.999998807907104. The right rule at 20 did not connect. With translation −54 the clipped length was 15.999998807907104 and missed the inclusive 16-unit cutoff. With translation +10 a transformed vertical at source x = 100 and a direct one at 80 generated a spurious 4×2 candidate. Moving the direct vertical to 80.1 removed the candidate. These are actual module outputs, not deductions from the diff.

## Controlled sweep

Generate a fresh one-page `layout_pdf` per combination. Cross eight decimal scales (0.3, 0.7, 0.8, 1.1, 1.3, 1.7, 2.3, 4.1), three integer source endpoints X (100, 1000, 10000), and six decimal offsets D (0, 0.1, 0.001, 0.0001, 0.00001, 0.000001). Compute translations with decimal arithmetic before writing PDF syntax. All verticals span y = 10..40. Each family varies one decision:

- Contact: translate by 20 − scale × X. Horizontals start at source zero, end at X. Verticals at 1 and 20 + D. Expect a grid only at D = 0.
- Length: translate by 16 − scale × X − D, verticals at 1 and 15. Expect a grid only at D = 0.
- Distinct positions: four direct horizontals span 0..120. Place one vertical at X with translation 80 − scale × X, one directly at 80 + D. Expect a grid only at D > 0. Both always intersect the rows, even when distinct.

Use the exact authoring decimals as the oracle. Compare actual `analyze_pdf` decisions with isolated predicate simulations on the same PDFium points and matrices. The simulations do not exercise a replacement grouping implementation. Errors out of 72 cases at each offset:

| Decision rule | 0 | 0.1 | 0.001 | 0.0001 | 0.00001 | 0.000001 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current PR | 48 | 0 | 0 | 8 | 16 | 24 |
| Exact comparisons after transformation | 48 | 0 | 0 | 8 | 16 | 22 |
| Page width × 2⁻²³ | 26 | 0 | 0 | 10 | 46 | 46 |
| Fixed 0.00001 | 32 | 0 | 0 | 8 | 31 | 39 |
| Input precision estimate | 0 | 0 | 11 | 36 | 62 | 72 |

For this single-axis experiment the estimate is X times half the binary32 spacing of the scale, plus half the spacing of the translation and of the directly supplied comparison position (none for the exact length threshold). Treat a difference within it as contact, sufficient length or coincidence. This is a sensitivity estimate for these inputs, not an error bound for arbitrary nested forms. Large translations amplify the uncertainty even on a small page. The sweep deliberately stresses cancellation; these are not prevalence estimates.

**Information loss:** all 24 position pairs at D = 0.000001 had the same observed coordinates as D = 0. The same happened for 23 of 24 length pairs at that offset, and one length pair even at D = 0.001. No rule on these measurements can reconstruct both authored decisions reliably.

A second simulation abstained when the difference was within the estimate and the estimate exceeded 0.00001. It yielded 190 correct, 15 wrong and 227 abstentions out of 432. All 15 errors were at D ≤ 0.00001. Abstention alone is not a solution, and a silent global tolerance is not justified.

## Recommendation for owner review

Define what a *candidate* means at the measurement resolution. Preserve raw boxes and coverage. Apply one explicit rule-only policy for contact, inclusive lengths and distinct positions; do not deduplicate by raw float equality after tolerant joins. For example, use the input precision estimate within a documented resolution budget, and expose ambiguous decisions above it rather than silently accepting or rejecting them. Avoid chaining approximate equality across positions. Do not promote the experimental budget to a default without approval. The three reported examples fit the 0.00001 budget; this does not prove a general bound. Test a genuine gap and an interior pair of distinct verticals separately. Nested matrices, multiple close positions, rotated or skewed paths and real-world prevalence remain unverified. No claim about image placement follows from this rule-only probe.
