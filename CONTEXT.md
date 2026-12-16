# Knowflake vocabulary

A **bundle** is an independently readable Markdown knowledge collection. Its search index is disposable; the original documents, captures and authored pages are not.

## Documents and evidence

**Source**: The logical document across editions and locations. A source ID identifies it within a bundle. Neither a filename nor a content hash alone defines that identity.

**Original revision**: The exact bytes of one version of a source. The publisher's edition and the hash of the bytes answer different questions. A hash can identify a file but cannot recover it.

**Reading copy**: A representation used for search and quotation, such as a Markdown transcription of a PDF. Correcting a transcription does not change the original revision.

**Capture**: A snapshot of supplied source text, its scope (full or excerpt) and its provenance. Several captures may refer to the same original revision.

**Passage**: An addressable part of a particular capture. The heading is a human label, not necessarily a unique address.

**Evidence**: The specific passage and original location supporting a claim. A link that resolves is not proof that the passage supports the claim.

**Maintained page**: An editable synthesis that cites evidence. It is not a second source for the claims it summarizes.
