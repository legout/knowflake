# PDF inspection on 55 local inputs

19 December 2026 · Research only. The installed inspector accounts for physical pages and confirms the previously identified Siemens transitions. It is not a general section detector. In particular, a visual-content flag is too common to select pages for OCR.

## Method and coverage

Built `knowflake-convert` 0.1.0 at `69f3509` (wheel SHA-256 `60b6fa5547ec41594483691572bab9d823937a622734e25b42878520f04cc855`), installed with pypdfium2 5.15.2 and no Core on Linux aarch64, Python 3.12.8. Ran `knowflake-convert inspect FILE --json` once per [corpus PDF](2026-12-19-conversion-corpus-and-tools.md), serially, in fresh processes under Bubblewrap with a separate network namespace and read-only corpus. No OCR, downloads, password attempts or model calls. Reports, probe scripts and renders remain local; no redistribution rights assumed.

All 55 input digests matched the snapshot. F03 returned `password_required` and exit 1. The other 54 returned `ok` and exit 0. Report digests matched; every sequence of physical page numbers matched 1 through the [prior LiteParse count](2026-12-19-conversion-pilot.md) after its cap adjustment: **11,584 slots, no gaps**. This checks accounting, not transcription or completeness of the PDF page tree itself.

Wall time includes process startup and JSON output but excludes build, installation and the separate digest check. Sum 92.30 s, median 0.402 s per input. Linux `wait4` child peak RSS is a high-water mark, not incremental memory. Small peaks may include parent memory at fork. No repeat-run or cross-platform latency claim.

| Input | Pages | Seconds | Peak MiB | Supported / bookmarks |
| --- | ---: | ---: | ---: | ---: |
| M01 | 1,644 | 9.70 | 297 | 467 / 880 |
| M02 | 1,498 | 9.58 | 325 | 437 / 863 |
| M03 | 1,456 | 9.24 | 325 | 426 / 836 |
| M06 (slowest, highest RSS) | 1,387 | 10.96 | 355 | 1 / 2,049 |

## What the outline can prove

Of 54 readable documents, 31 (943 pages) had no reported bookmarks, 7 had bookmarks but none corroborated, and 16 had at least one corroborated entry. Of 11,064 entries, **2,878 (26.0%)** were corroborated. The other 8,186 were `text_mismatch` (6,203), `ambiguous` (1,973) or `no_usable_position` (10). This is support among bookmarks, not precision or recall among true headings.

- All 36 parent/child pairs in the earlier M01–M03 prototype matched on physical page, depth, title and support for both entries. This is a regression comparison, not independent ground truth. Rendered M03 pages 1257 and 1269 show the expected A.6 CPU 1214C and A.7 CPU 1215C transitions. Inspection does not assign the continuing table on page 1270.
- M04–M07 contribute 5,667 bookmarks but just one corroborated entry. For each of their 5,648 `text_mismatch` cases, a separate diagnostic used PDFium bounded text in the same vertical band. In **5,556** cases at least one line matched the whitespace-normalized bookmark title after removing a leading dotted decimal section number and following space from the line only (M04: 1,455; M05: 2,038; M06: 2,007; M07: 56). Example: M05 page 618 shows `9.10.1 Interface` for `Interface`. This diagnostic shares a backend and allows other lines in the band; it is not a proposed automatic match or an estimate of additional safe matches.
- Visually checked 17 destination crops across ten documents: the middle occurrence in selected support/reason groups plus the two M03 transitions. All nine supported examples displayed the expected heading. Among eight unresolved examples, M03 page 533 separates the chapter number to the right of the title; page 594 puts body text close to a valid heading. M05 page 776 wraps a heading, B04 page 44 has adjacent columns, and Q03 page 11 targets the slide margin. Do not equate abstention with an incorrect bookmark. This small, nonrandom check cannot measure false positives across the corpus.

## Visual signals and routing

11,478 pages (99.1%) carried `visual_content`. Of those, 7,683 had paths but neither images nor widgets. Across all pages, 3,793 contained images, 11,056 paths, and four contained 136 widgets in total. These counts overlap. Of 75 pages with `no_native_text`, 55 had images, four had only paths and 16 had none of the visual signals. None of these combinations proves blankness or a need for OCR.

Six additional rendered page checks illustrate the limits:

- Q05 page 8 has 250 native characters and six images. The header is readable but the worked 8D report is embedded visually. Q08 page 3 shows dense text with zero native characters and 33 images. F07 page 1 also has zero native characters and an image, but shows a graphic, not a text scan.
- Q06 and F05 page 1 visibly contain forms and report 66 and 20 widgets. This does not verify field values or imply that forms without interactive widgets can be detected this way.
- M03 page 1258 has 2,076 native characters, 126 paths and no images. The visible table rules explain why a text-rich page can require layout handling rather than OCR.

## Next experiment, not an implementation decision

1. Compare numbered and unnumbered titles as separate candidates on a held-out sample. Require local position, unique alignment and hierarchy agreement. Include duplicate names, running headers, conflicting numbers and multiline headings. Preserve the printed number and original bookmark separately.
2. Measure page-area coverage and overlap of text and images, including tiled scans, headers, logos and table rules. Test region selection against independently marked body regions before choosing OCR or a table parser. Keep visual evidence even when routing abstains.
3. For documents without usable outlines, evaluate native layout candidates separately. Report verified matches, wrong assignments, misses and abstentions by document family; do not score unlabelled pages as correct. Avoid a second full inspection during extraction without measuring its cost.
