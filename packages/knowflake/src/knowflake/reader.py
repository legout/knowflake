"""Public operations, bound to one explicit Markdown bundle."""

import hashlib
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from . import graph, write
from .common import (
    CaptureInfo,
    KnowflakeError,
    SourceInfo,
    StructuredCapture,
    anchored_sections,
    body_sections,
    bundle_id,
    capture_warnings,
    check_preference,
    frontmatter_values,
    heading_anchor,
    is_bundle,
    is_personal,
    markdown_link,
    note_kind,
    original_status,
    replaced_captures,
    resolve_link,
    source_info,
    source_preferences,
    source_records,
    split_note,
    stored_passage,
    stored_table,
    strip_capture_tail,
    strip_superseded_footer,
    structured_capture,
    table_limits,
    target_text,
    verified_text,
    write_lock,
)
from .doctor import Diagnosis, doctor_findings
from .index import (
    Evaluation,
    IndexReport,
    SearchResult,
    evaluate,
    rebuild_index,
    search_bundle,
)
from .maintenance import (
    Duplicate,
    LintReport,
    Orphans,
    duplicate_pairs,
    fix_indexes,
    lint_findings,
    orphan_findings,
    unique_section,
)
from .page_jobs import PageResult, apply_pages, resume_pages
from .pages import PagePreview, page_paths, preview_pages
from .publication import PublicationPreview, preview_publication
from .publication_s3 import PublicationResult, publish
from .repair import RepairReport, repair_bundle, write_mapping
from .retrieval import SearchBuild, check_backend, refresh_passages
from .write import IngestResult, WriteResult, _ingest, _promote, evidence_set


@dataclass
class Document:
    path: str
    kind: str
    title: str
    body: str
    sha256: str
    metadata: dict[str, str | list[str]]
    aliases: list[str]
    related: list[str]
    sources: list[str]
    citations: list[str]
    relations: list[tuple[str, str]]
    anchors: list[str]
    sections: list["Evidence"] = field(default_factory=list)
    twin: str | None = None


@dataclass(frozen=True)
class Evidence:
    path: str
    anchor: str | None
    heading: str | None
    text: str


@dataclass(frozen=True)
class PassageEvidence(Evidence):
    """`text` is the exact quotation; `sections` is context (outermost first), never part of it.
    `locations` holds only supplied pdf_page/printed_label pairs. `original_status` is
    not_archived, available, missing or damaged; `verified_now` says the bound material,
    including a retained original, was hashed by this call. `preferred` is false for a historical
    capture; `warnings` are the capture's retained scope and coverage limits, plus a table's
    row-mapping limitation. A row names its enclosing `table_passage_id` and its 1-based logical
    data `row` after the header; a table names itself and has no row. `table_status` is available,
    missing or damaged for a supplied CSV table and its rows; an unavailable CSV quotes nothing."""
    citation: str = ""
    source_id: str = ""
    capture_id: str = ""
    passage_id: str = ""
    byte_range: tuple[int, int] = (0, 0)
    sections: tuple[str, ...] = ()
    capture_scope: str = ""
    locations: tuple[dict, ...] = ()
    original_status: str = "not_archived"
    verified_now: bool = False
    figure_status: str = ""
    preferred: bool = False
    warnings: tuple[str, ...] = ()
    table_passage_id: str | None = None
    row: int | None = None
    table_status: str = ""


@dataclass(frozen=True)
class PassageContext:
    """`text` is the unchanged quotation; `context` is the enclosing section or parent section text,
    or {"before", "after"} for the neighboring passages, None where absent. Same capture only."""
    citation: str
    text: str
    scope: str
    context: str | dict | None


def passage_evidence(vault: Path, citation: str, found: tuple[Path, StructuredCapture, dict],
                     verify: bool) -> PassageEvidence:
    """The evidence of a citation that `stored_passage` found in `vault`."""
    path, stored, passage = found
    capture_id, passage_id = stored.capture_id, passage["passage_id"]
    figure = (write.figure_status(path.parent, passage, verify=verify)
              if passage.get("kind") == "figure" else "")
    table = stored.table_of(passage)
    enclosing = table or (passage if passage.get("kind") == "table" else None)
    csv = enclosing is not None and "byte_range" not in enclosing
    names = tuple(stored.section_path(enclosing or passage))
    start, end = passage.get("byte_range", (0, 0))
    # A CSV row without its own supplied location keeps its table's location; none is guessed.
    locations = passage.get("locations") or (table or {}).get("locations", ()) if csv else \
        passage.get("locations", ())
    limits = table_limits(path.parent, enclosing) if enclosing is not None and table is None else []
    return PassageEvidence(path.relative_to(vault).as_posix(), None, names[-1] if names else None,
                           target_text(path.parent, stored, passage, table), citation, stored.source_id,
                           capture_id, passage_id, (start, end), names,
                           stored.fields.get("capture_scope", ""), tuple(locations),
                           original_status(vault, stored.fields, verify), verify, figure,
                           source_preferences(vault).get(stored.source_id) == capture_id,
                           tuple(capture_warnings(stored) + limits),
                           enclosing["passage_id"] if enclosing is not None else None,
                           passage.get("row"),
                           stored_table(path.parent, enclosing)[1] if csv and enclosing else "")


CONTEXT_SCOPES = ("section", "parent", "neighbors")


def _document(root: Path, path: Path) -> Document:
    data = path.read_bytes()
    text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    header, title, body = split_note(text, path.stem)
    fields = frontmatter_values(header.splitlines())
    relative = path.relative_to(root).as_posix()
    kind = note_kind({"path": relative, "type": fields.get("type")})
    aliases = fields.get("aliases", [])
    if isinstance(aliases, str):
        aliases = [aliases] if aliases else []
    body = re.sub(r"\A\n*# [^\n]*\n*", "", body)
    anchors = []
    sections = []
    twin = None
    related = []
    citations = []
    relations = []
    links, sources = evidence_set(text)
    if kind == "capture":
        # A structured capture is read from its own bounds; a broken or unsupported one is reported.
        stored = structured_capture(path, data)
        if stored:
            body = stored.body.decode("utf-8")
            found = body_sections(body)
            counts = Counter(heading_anchor(h) for h, _ in found)
            triples = [(h, b, a if counts[a] == 1 else "") for h, b in found for a in [heading_anchor(h)]]
        else:
            original = verified_text(data)
            body = original[1] if original else strip_capture_tail(body).rstrip()
            triples = anchored_sections(text, capture=True)
        sections = [Evidence(relative, anchor or None, heading or None, content)
                    for heading, content, anchor in triples]
        anchors = [s.anchor for s in sections if s.anchor]
        pairs = replaced_captures(root)
        twin = pairs.get(relative) or next((old for old, new in pairs.items() if new == relative), None)
    else:
        body = strip_superseded_footer(body)
        for section in ("Sources", "Related"):
            body = re.sub(rf"(?m)^## {section}\n\n(?:- [^\n]+(?:\n|$))+\Z", "", body).rstrip()
        related = sorted(resolve_link(root, path, link).resolve().relative_to(root).as_posix()
                         for link in links)
        for _, edge, target, fragment in sorted(graph.page_edges(root, path, text)):
            reference = fragment if fragment.startswith("knowflake://") else target + ("#" + fragment if fragment else "")
            if edge == "cites" and not fragment.startswith("knowflake://"):
                citations.append(reference)
            elif edge in graph.RELATION_TYPES:
                relations.append((edge, reference))
        # A bound identity is listed as written, resolvable or not; it never becomes its file path (D8).
        citations.extend(graph.bound_uris(text))
    return Document(relative, kind, title, body, hashlib.sha256(data).hexdigest(),
                    fields, aliases, related, sorted(sources), citations, relations, anchors, sections, twin)


class Bundle:
    """Open an existing bundle without creating it or rebuilding its index."""

    def __init__(self, path: str | Path, *, project_root: str | Path | None = None):
        self._root = Path(path).resolve()
        self._project_root = Path(project_root).resolve() if project_root is not None else self._root.parent
        if not is_bundle(self._root):
            raise FileNotFoundError(f"Not a Knowflake bundle: {self._root}")
        bundle_id(self._root)  # Report an unsupported bundle record; never read around it.

    @classmethod
    def init(cls, path: str | Path, *, language: str | None = None,
             search_languages: Sequence[str] | None = None,
             project_root: str | Path | None = None) -> "Bundle":
        """Initialize explicitly. Language options never rewrite an existing bundle."""
        root = Path(path).resolve()
        write.initialize(root, language, search_languages)
        return cls(root, project_root=project_root)

    def index(self) -> IndexReport:
        with write_lock(self._root):
            return rebuild_index(self._root)

    def refresh_search(self, *, backend: str, model: str | Path | None = None) -> SearchBuild:
        """Build or replace the optional local passage index from the completed structured captures.
        `backend` is "sqlite" or "lancedb"; each has its own index and optional packages. `model` names the local E5-small directory and adds vectors for hybrid search; without it the
        new index is full text only. Nothing is downloaded.
        A failed refresh keeps the previous one; `search(..., passages=True, backend=...)` reads it."""
        check_backend(backend)
        with write_lock(self._root):
            return refresh_passages(self._root, backend, model)

    @staticmethod
    def _source_path(source: str) -> Path:
        return Path(unquote(source.removeprefix("file://")))

    def add(self, title: str, body: str, *, note_type: str = "observation",
            status: str = "stable", tags: Sequence[str] = (), sources: Sequence[str] = (),
            related: Sequence[str] = (), supersedes: str | None = None,
            stale_after: str = "", origin_projects: Sequence[str] = ()) -> WriteResult:
        with write_lock(self._root):
            return write._add(
                self._root, title, body, note_type=note_type, status=status, tags=tags,
                source_urls=sources, related_paths=related, supersedes=supersedes,
                stale_after=stale_after, origin_projects=origin_projects, source_path=self._source_path,
            )

    def idea(self, text: str, *, tags: Sequence[str] = (),
             origin_projects: Sequence[str] = ()) -> WriteResult:
        return self.add(text.strip().rstrip("."), text, note_type="insight", status="draft",
                        tags=tags, origin_projects=origin_projects)

    def capture(self, title: str, body: str, *, source: str, source_id: str | None = None,
                source_version: str | None = None, scope: str = "excerpt",
                original: str | Path | None = None, archive_original: bool = False,
                origin_projects: Sequence[str] = ()) -> WriteResult:
        """Resolve repo: and relative original paths against the bound project root."""
        file = (self._project_root / original).resolve() if original is not None else None
        return write._capture(
            self._root, title, body, source=source, source_id=source_id, source_version=source_version,
            project_root=self._project_root, scope=scope, original=file, archive_original=archive_original,
            origin_projects=origin_projects, source_path=self._source_path,
        )

    def ingest(self, path: str | Path | None = None, *, text: str | None = None,
               reading_copy: str | Path | None = None, metadata: str | Path | None = None,
               title: str, source_id: str | None = None, address: str | None = None,
               new_source: bool = False, scope: str | None = None,
               archive_original: bool = True, assets: Sequence[str] = (),
               edition: str | None = None) -> IngestResult:
        """Store an original with its reading copy and optional page mapping, or supplied text alone,
        under an explicit source ID; searchable on return. Permitted originals are archived by default;
        `archive_original=False` keeps only their digest. A PDF or other binary needs `reading_copy`.
        Repeat the same call to finish an interrupted (`incomplete`) intake. `assets` explicitly
        authorizes individual local images, relative to the reading copy, embedded as their own block.
        Without `source_id`, a single exact repeat is reused, matching visible sources return
        `needs_selection` with candidates and nothing written, and no match creates a new source;
        resubmit with a candidate's `source_id` or `new_source=True`. `address` records the source
        address; an existing `source_id` with a new address confirms a move and keeps older captures' address."""
        return _ingest(self._root, Path(path) if path is not None else None, text=text,
                       reading_copy=Path(reading_copy) if reading_copy is not None else None,
                       metadata=Path(metadata) if metadata is not None else None,
                       title=title, source_id=source_id, address=address, new_source=new_source, scope=scope,
                       archive_original=archive_original, assets=assets, edition=edition,
                       project_root=self._project_root)

    def page_paths(self, pages: list[dict]) -> PagePreview:
        """Resolve kinds and titles without approving a draft or writing files."""
        return page_paths(self._root, pages)

    def preview_pages(self, pages: list[dict]) -> PagePreview:
        """Check all new drafts against the same prospective bundle."""
        return preview_pages(self._root, pages)

    def apply_pages(self, pages: list[dict], *, expect_preview: str) -> PageResult:
        """Create only the approved draft batch, rechecking it under the bundle lock."""
        return apply_pages(self._root, pages, expect_preview)

    def resume_pages(self, job_id: str) -> PageResult:
        """Continue the named job only if every intermediate file still matches."""
        return resume_pages(self._root, job_id)

    def page(self, kind: str, title: str, body: str, *, related: Sequence[str] = (),
             sources: Sequence[str] = (), status: str | None = None,
             tags: Sequence[str] | None = None, aliases: Sequence[str] | None = None,
             stale_after: str = "", origin_projects: Sequence[str] = (),
             expect_sha256: str = "", reason: str = "", drop_evidence: bool = False) -> WriteResult:
        """Create a page, or revise it with the last observed file hash and a reason."""
        with write_lock(self._root):
            return write._page(
                self._root, kind, title, body, related_paths=related, source_urls=sources,
                status=status, tags=tags, aliases=aliases, stale_after=stale_after,
                origin_projects=origin_projects, expect_sha256=expect_sha256, reason=reason,
                drop_evidence=drop_evidence, source_path=self._source_path,
            )

    def verify(self, path: str, *, by: str) -> WriteResult:
        with write_lock(self._root):
            return write._verify(self._root, path, by)

    def search(self, query: str, *, limit: int = 5, show_all: bool = False,
               raw: bool = False, personal: bool = False, passages: bool = False,
               source_id: str | None = None, capture_id: str | None = None,
               history: bool = False, backend: str | None = None, mode: str | None = None,
               model: str | Path | None = None) -> SearchResult:
        """`source_id` restricts passage hits to one source and requires `passages=True`. Passage
        search covers each source's preferred capture only; `history=True` includes all captures and
        `capture_id` targets one regardless of preference. Neither widens private scope or `show_all`.
        `backend` ("sqlite" or "lancedb") searches that index of `refresh_search` instead, structured captures only, and
        raises `stale_index` once those captures changed; a promotion alone needs no refresh.
        `mode` is "text" by default; "hybrid" also ranks by the vectors and needs the local `model` directory."""
        return search_bundle(self._root, query, limit, show_all, raw, personal, passages, source_id,
                             capture_id, history, backend, mode, model)

    def sources(self) -> list[SourceInfo]:
        """Every visible source with its captures, edition labels, coverage, archive state and preference."""
        return [self._inspect(record, source_info(self._root, record)) for record in source_records(self._root)]

    def _inspect(self, record: Path, info: SourceInfo) -> SourceInfo:
        # Inspection reports a broken preference (B17); rebuild and saved citations do not need it.
        if info.preferred_capture_id is not None:
            check_preference(self._root, record, info.source_id, info.preferred_capture_id)
        return info

    def source(self, source_id: str) -> SourceInfo:
        record = self._root / "sources" / source_id / "source.json"
        if record not in source_records(self._root):
            raise KnowflakeError("unknown_source", "the source is not in this bundle")
        info = source_info(self._root, record)
        if info.source_id != source_id:
            raise KnowflakeError("source_path_conflict", "the source directory belongs to another source")
        return self._inspect(record, info)

    def promote(self, capture_id: str) -> CaptureInfo:
        """Make a finished capture the preferred one of its source. Saved citations keep their
        capture; the returned capture keeps its scope and coverage `warnings`."""
        with write_lock(self._root):
            return _promote(self._root, capture_id)

    def preview_publication(self, target: str, selection: Mapping,
                            model: str | Path | None = None) -> PublicationPreview:
        """What publishing `selection` to `target` would disclose, read-only and offline.
        `selection` is {"sources": {source_id: [capture_id]}, "originals": [sha256]}; archived originals
        are withheld unless their digest is listed. `model` adds vectors to the stated index recipe; its
        files are only verified. The `fingerprint` changes with any bound input."""
        return preview_publication(self._root, target, selection, model)

    def publish(self, target: str, selection: Mapping, model: str | Path | None = None, *, expect: str,
                operation_id: str) -> PublicationResult:
        """Upload exactly what the preview with fingerprint `expect` listed, with its own index, and make it
        the current publication of `target` in one step; the bundle is not changed. Choose a new lowercase
        UUID as `operation_id` and keep it for every retry: a committed operation is returned as `reused`
        without uploading again. Credentials come only from the environment."""
        return publish(self._root, target, lambda: selection, model, expect, operation_id)

    def eval(self, cases: list[dict]) -> Evaluation:
        """Evaluate ordinary page ranking with q/gold cases in input order."""
        return evaluate(self._root, list(enumerate(cases, 1)))

    def _node(self, path: str) -> str:
        # CLI paths may fall back to cwd. Library paths never do.
        node = graph.node_name(self._root, self._path(path, personal=False))
        if not node:
            raise ValueError(f"Not a note, page or capture in the bundle: {path}")
        return node

    def neighbors(self, path: str) -> list[graph.Edge]:
        return graph.neighbors(self._root, self._node(path))

    def path(self, start: str, goal: str) -> list[tuple[str, str, str, bool]] | None:
        """Shortest path of (from, type, to, forward) steps, or None."""
        return graph.shortest_path(self._root, self._node(start), self._node(goal))

    def impact(self, path: str) -> dict[str, list[tuple[str, str, str]]]:
        """Affected files with reasons; navigation alone never implies impact."""
        return graph.impact(self._root, self._node(path))

    def contradictions(self, path: str | None = None) -> list[graph.Contradiction]:
        return graph.contradictions(self._root, self._node(path) if path is not None else None)

    def lint(self, *, fix: bool = False) -> LintReport:
        return fix_indexes(self._root)[2] if fix else lint_findings(self._root)

    def orphans(self) -> Orphans:
        return orphan_findings(self._root)

    def dedup(self, threshold: float = 0.75) -> list[Duplicate]:
        return duplicate_pairs(self._root, threshold)

    def doctor(self) -> Diagnosis:
        return doctor_findings(self._root)

    def preview_repair(self, mapping: str | Path | None = None) -> RepairReport:
        """Read the current plan without acquiring a write lock or authorizing changes."""
        path = self._project_root / mapping if mapping is not None else None
        return repair_bundle(self._root, self._project_root, path, apply=False)

    def write_mapping(self, target: str | Path) -> int:
        """Create a new private template outside the bundle. Return the number of chains."""
        return write_mapping(self._root, self._project_root, self._project_root / target)

    def apply_repair(self, mapping: str | Path) -> RepairReport:
        """Apply or resume only explicitly confirmed entries, rechecking under the lock."""
        return repair_bundle(self._root, self._project_root, self._project_root / mapping, apply=True)

    def _path(self, relative: str, personal: bool) -> Path:
        name = Path(relative)
        if name.is_absolute() or name.drive or ".." in name.parts:
            raise ValueError("Expected a bundle-relative Markdown path")
        path = (self._root / name).resolve()
        parts = path.relative_to(self._root).parts
        if (path.suffix.lower() != ".md" or not parts or parts[0] in ("raw", "_raw")
                or any(part.startswith(".") for part in parts)
                or not personal and is_personal(self._root, path)):
            raise ValueError("Not a readable knowledge path")
        return path

    def read(self, path: str, *, personal: bool = False) -> Document:
        """Read a bundle-relative page, note or capture and its file hash."""
        return _document(self._root, self._path(path, personal))

    def resolve(self, citation: str, *, personal: bool = False, verify: bool = False) -> Evidence:
        """Follow a bundle-relative citation or a knowflake:// passage identity;
        never substitute a newer version or another capture. `verify=True` also hashes a
        passage's archived original now."""
        if citation.startswith("knowflake://"):
            return self._resolve_passage(citation, verify)
        if verify:
            raise KnowflakeError("invalid_request", "verify applies to knowflake:// passage citations")
        path, marker, fragment = citation.partition("#")
        if not marker:
            document = self.read(path, personal=personal)
            return Evidence(document.path, None, None, document.body)
        target = self._path(path, personal)
        text = target.read_text(encoding="utf-8")
        header, _, _ = split_note(text, target.stem)
        capture = path.startswith("sources/") or frontmatter_values(header.splitlines()).get("type") == "source"
        anchor = unquote(fragment)
        stored = structured_capture(target, target.read_bytes()) if capture else None
        if stored:
            heading, body = unique_section("\n" + stored.body.decode("utf-8"), anchor, path, capture=False)
        else:
            heading, body = unique_section(text, anchor, path, capture=capture)
        return Evidence(path, anchor, heading, body)

    def context(self, citation: str, *, scope: str = "section") -> PassageContext:
        """Context around a knowflake:// passage from the same capture, kept apart from the quotation."""
        if scope not in CONTEXT_SCOPES:
            raise KnowflakeError("invalid_scope", "scope must be section, parent or neighbors")
        path, stored, passage = self._stored_passage(citation)
        targets = stored.targets()
        index = [t for t, _ in targets].index(passage)
        quote = target_text(path.parent, stored, *targets[index])
        if scope == "neighbors":
            before = target_text(path.parent, stored, *targets[index - 1]) if index else None
            after = target_text(path.parent, stored, *targets[index + 1]) if index + 1 < len(targets) else None
            return PassageContext(citation, quote, scope, {"before": before, "after": after})
        section = (targets[index][1] or passage).get("section_id")
        if scope == "parent" and section is not None:
            section = stored.sections[section].get("parent")
        return PassageContext(citation, quote, scope,
                              None if section is None else stored.section_text(section))

    def _stored_passage(self, citation: str) -> tuple[Path, StructuredCapture, dict]:
        return stored_passage(self._root, citation)

    def cite(self, citation: str, *, from_page: str) -> str:
        """The Markdown link to a knowflake:// passage relative to `from_page`: its destination opens
        the reading copy; the quoted title keeps the exact identity (spec 0001 D8)."""
        path, stored, passage = self._stored_passage(citation)
        page = self._path(from_page, personal=False)
        label = " ".join(filter(None, (stored.title, stored.fields.get("source_version", ""))))
        location = next(iter(passage.get("locations") or (stored.table_of(passage) or {}).get("locations", ())), {})
        if "printed_label" in location:
            label += f", printed p. {location['printed_label']}"
        elif "pdf_page" in location:
            label += f", p. {location['pdf_page']}"
        return markdown_link(page, path, label)[:-1] + f' "{citation}")'

    def _resolve_passage(self, citation: str, verify: bool = False) -> Evidence:
        return passage_evidence(self._root, citation, self._stored_passage(citation), verify)
