# Knowflake vocabulary

Knowflake preserves what a source said at a particular time and distinguishes it from what someone concluded later.

## Sources and versions

**Bundle**: An independently readable knowledge collection with a stable identity across moves. A bundle is the scope of its source identities.

**Bundle publication**: A fixed, explicitly shared version of a bundle for read-only use. It records which evidence and source preferences readers can see, independently of later changes to the working bundle.

**Source**: The logical origin of material across editions and locations. A manual, web page, conversation, observation or supplied statement can be a source even without a known address.

**Source record**: The current description of one logical source, including its identity, known addresses and preferred capture, if any. Changes to this record do not change what an earlier capture attests.

**Source address**: A location where someone obtained or can find a source. The address can change without the source changing, and different content can appear at the same address.

**Original revision**: The exact bytes of one version of a source, when known. Two sources can share the same bytes without becoming one source.

**Edition**: A version label assigned by the publisher or author. The label alone does not establish which bytes a reader saw.

**Reading copy**: The representation used for reading, search and quotation. A correction to a transcription changes the reading copy, not the original revision.

**Document asset**: A resource belonging to a reading copy, such as a figure, screenshot, equation image or extracted table. A supplied figure is distinct from its caption and from a later interpretation of what it shows.

**Capture**: A fixed snapshot of supplied content, its assets, scope, provenance and passage structure. Multiple captures can refer to one original revision, or the original can be unknown.

**Capture scope**: Whether the material was supplied as the full source, a known excerpt or material of unknown extent.

**Coverage**: An account of which source units, such as pages, are present, missing, only partly readable or available only visually. A full-source submission is not proof of complete extraction.

**Preferred capture**: The capture selected for ordinary current lookups. Preference does not imply completeness, recency or verification.

**Promotion**: An explicit choice of preferred capture, including one with known coverage gaps. It changes neither the capture nor existing citations.

## Document extraction

**Native page text**: Text obtained from a document’s existing text layer within the page bounds, including any text previously supplied by OCR. It may include hidden text and omit visible material.

**Text span**: A contiguous part of native page text with shared evidence about its origin and appearance. It need not be a word, a paragraph or a passage.

## Passages and evidence

**Section**: A named part of a source within its chapter or heading hierarchy. Section names can repeat.

**Passage**: One addressable occurrence within a capture, such as a paragraph or numbered item. Equal words in two places are two passages.

**Locator**: A description of a place in the source, such as a chapter, PDF page, printed page label, table, row or figure. A passage can span more than one location.

**Citation**: A reference to a particular target. A passage citation names a fixed occurrence, not whichever capture is preferred today.

**Evidence**: The passage or visual material offered in support of a claim, with its provenance, known location and limitations. Resolving a citation does not establish that the evidence supports the claim.

**Context**: Surrounding material that helps a reader interpret a passage, such as its parent section or a nearby exception. It is not part of the quoted passage.

## Editorial knowledge

**Maintained page** (knowledge page or curated wiki page): An editable synthesis written by a person or drafted with an LLM. It cites evidence, distinguishes source statements from interpretation and recommendations, and is not independent confirmation of its sources.

**Curation**: Turning evidence into linked, maintained pages and revisiting their claims as sources change. Creating a draft is not a review. A generated list of editions is navigation, not curation.

**Page kind**: The editorial purpose of a maintained page, such as a decision, analysis or reading map. A tag describes a subject or special use across kinds. A bundle can extend the [standard kinds](project/specs/2026-12-16-0001-document-ingest.md#curated-page-kinds) locally.

**Page revision**: A particular wording of a maintained page. Its recommendation can change even if none of its sources do.

**Evidence snapshot**: A read-only selection of a page revision and its exact supporting evidence retained by a consumer. It is not a second editable knowledge base.
