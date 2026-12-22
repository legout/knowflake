"""Bundle initialization and knowledge write operations."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import urllib.parse
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from dataclasses import field as default
from pathlib import Path

from .common import (
    ACTOR,
    ATX_HEADING_RE,
    FRONTMATTER_FIELD,
    INTAKE_MARKER,
    LANGUAGE_RE,
    PAGE_FOLDERS,
    RESERVED,
    SQLITE_SEARCH_DB,
    SHA256_RE,
    SOURCE_ID_RE,
    TEXT_ORIGINALS,
    UUID_RE,
    VALID_STATUS,
    WIKILINK_RE,
    CaptureInfo,
    KnowflakeError,
    StructuredCapture,
    _capture_fields,
    _valid_range,
    assign_bundle_id,
    atomic_write_bytes,
    atomic_write_text,
    capture_warnings,
    coverage_gaps,
    create_bundle,
    csv_records,
    dated_path,
    db_path,
    deprecate,
    file_sha256,
    format_markdown_body,
    is_bundle,
    markdown_link,
    mapping_warnings,
    markdown_outside_code,
    md_links,
    note_files,
    now_utc,
    parse_instant,
    parse_note,
    portable_address,
    portable_source,
    preserved_original,
    project_origins,
    read_record,
    require_complete,
    resolve_link,
    safe_dir,
    slugify,
    source_info,
    source_link,
    source_records,
    stored_table,
    strip_flow_comment,
    structured_capture,
    vault_lock,
    visible_source,
    write_lock,
    write_log,
    write_new_record,
)
from .index import IndexReport, cmd_index, rebuild_index, refresh_source_overview
from .maintenance import (
    citation_problems,
    citation_set,
    uncited_captures,
)

PREVIOUS_TAIL_RE = re.compile(r"\n## Previous capture\n\n- \[(?:\\.|[^\]\\])*\]\(([^)]+)\)\n*\Z")


@dataclass(frozen=True)
class WriteResult:
    """Bundle-relative output. Reusing an identical capture skips indexing."""
    path: str
    index: IndexReport | None
    archive: str | None = None


def mutable_note(vault: Path, rel: str, *, allow_source: bool = False) -> Path:
    target = (vault / rel).resolve()
    if (not target.is_relative_to(vault) or not target.is_file()
            or target.name in RESERVED or target.suffix.lower() != ".md"):
        raise ValueError(f"not a regular Markdown concept in the bundle: {rel}")
    folder = top_folder(vault, target)
    if (folder in ("personal", "_raw", "raw", ".history")
            or not allow_source and (folder == "sources" or _capture_fields(target).get("type") == "source")):
        raise ValueError(f"cannot modify protected original: {rel}")
    return target

def top_folder(vault: Path, target: Path) -> str:
    # Case-insensitive file systems (APFS, NTFS) accept CONCEPTS/x.md for concepts/x.md.
    return target.relative_to(vault).parts[0].casefold()

def check_citations(vault: Path, src: Path, body: str) -> None:
    """Raise ValueError for a missing or ambiguous evidence anchor or an invalid `## Relations` entry."""
    # graph imports maintenance; import late, once needed.
    from .graph import relation_problems

    problems = citation_problems(vault, src, body)
    if problems:
        raise ValueError("invalid evidence anchor: " + "; ".join(problems))
    problems = relation_problems(vault, src, body)
    if problems:
        raise ValueError("invalid relation: " + "; ".join(problems))

def reject_wikilinks(body: str) -> None:
    found = WIKILINK_RE.findall(markdown_outside_code(body))
    if found:
        raise ValueError(f"use standard Markdown links [text](path.md), not wikilinks: [[{found[0]}]]")

def related_target(vault: Path, raw: str, *, exclude: Path | None = None) -> Path:
    """Resolve one --related path to a different Markdown note inside the bundle."""
    target = (vault / raw).resolve()
    if (not target.is_relative_to(vault) or not target.is_file() or target == exclude
            or target.name in RESERVED or target.suffix.lower() != ".md"):
        raise ValueError(f"--related must point to a different Markdown note inside the bundle: {raw}")
    return target

def create_exclusive(vault: Path, folder: str, title: str, text: str) -> Path:
    """Write a new dated file without ever replacing one a parallel writer created."""
    while True:
        path = dated_path(vault, folder, title, dt.date.today().isoformat())
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8", newline="") as stream:
                stream.write(text)
            return path
        except FileExistsError:
            continue

def source_resource_lines(lines: list[str]) -> list[int]:
    """Indexes of the `- { resource: ... }` items directly in the top-level `sources:` list.

    Lines inside another field (an owner's literal block, say) only look like resources."""
    found, inside = [], False
    for i, line in enumerate(lines):
        if re.match(r"^\s*#", line):
            continue  # A comment line, even unindented, neither starts nor ends a field.
        if re.match(r"^\S", line):
            inside = re.match(r"^sources:[ \t]*(?:#.*)?$", line) is not None
        elif inside and re.match(r"^\s+- \{ resource: \"(?:[^\"\\]|\\.)*\"", line):
            found.append(i)
    return found

def evidence_set(text: str) -> tuple[set[str], set[str]]:
    """Read the related paths and source URIs a CLI-written page records.

    The CLI appends `## Related` and `## Sources` last, so only the final Related
    list counts; source URIs come from the frontmatter, never from the body.
    """
    header = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    lists = re.findall(r"^## Related\n\n((?:- .*\n?)+)", text, re.M)
    lines = (header.group(1) if header else "").split("\n")
    sources = {m.group(1) for i in source_resource_lines(lines)
               if (m := re.match(r"^\s+- \{ resource: (\"(?:[^\"\\]|\\.)*\")", lines[i]))}
    paths = set(re.findall(r"\]\(([^)]+)\)", lists[-1])) if lists else set()
    uris = set()
    for uri in sources:
        try:
            uris.add(json.loads(uri))
        except json.JSONDecodeError:
            uris.add(uri.strip('"'))  # Owner-edited escape; compare the raw text.
    return paths, uris

def stale_after_field(value: str) -> str:
    value = value.strip()
    if value and parse_instant(value) is None:
        raise ValueError(f"--stale-after must be an ISO date or date-time: {value}")
    return f"stale_after: {value}\n" if value else ""

def _add(vault: Path, title: str, raw_body: str, *, note_type: str, status: str, tags: Sequence[str],
         source_urls: Sequence[str], related_paths: Sequence[str], supersedes: str | None,
         stale_after: str, origin_projects: Sequence[str], source_path: Callable[[str], Path]) -> WriteResult:
    stale_after = stale_after_field(stale_after)
    title = title.strip()
    note_type = note_type.strip()
    if not title or any(c in title for c in "\r\n"):
        raise ValueError("Title must be nonempty and single-line")
    if not note_type or any(c in note_type for c in "\r\n"):
        raise ValueError("--type must be nonempty and single-line")
    if note_type in PAGE_FOLDERS:
        raise ValueError(f"`add -t {note_type}` would write a dated note; "
                 f"use `page {note_type}` for a maintained {note_type} page")
    if status not in VALID_STATUS:
        raise ValueError(f"--status must be one of {VALID_STATUS}")
    # Placeholder location: links are rendered relative to the day folder the note lands in.
    note = vault / "notes" / dt.date.today().isoformat() / f"{slugify(title)}.md"
    tags = [t.strip() for t in tags if t.strip()]
    origins = project_origins(origin_projects)
    sources = [url.strip() for url in source_urls if url.strip()]
    try:
        body = format_markdown_body(raw_body, title)
    except ValueError as exc:
        raise ValueError(f"invalid Markdown body: {exc}")
    reject_wikilinks(body)
    check_citations(vault, note, body)
    if status != "draft":
        for label, target in md_links(body):
            resolved = resolve_link(vault, note, target).resolve()
            if not resolved.is_relative_to(vault) or not resolved.exists():
                raise ValueError(f"invalid Markdown body: link target not found in bundle: [{label}]({target})")

    related: list[tuple[Path, str]] = []
    seen_related: set[Path] = set()
    for raw_path in related_paths:
        target = related_target(vault, raw_path)
        if target not in seen_related:
            related.append((target, parse_note(target, vault)["title"]))
            seen_related.add(target)

    predecessor = None
    if supersedes:
        target = mutable_note(vault, supersedes)
        if top_folder(vault, target) in PAGE_FOLDERS.values():
            raise ValueError(f"--supersedes takes an atomic note; revise the maintained page with "
                     f"`page` and --expect-sha256 instead: {supersedes}")
        if not re.match(r"^---\s*\n.*?\n---\s*\n?", target.read_text(encoding="utf-8"), re.S):
            raise ValueError(f"--supersedes: concept has no frontmatter: {supersedes}")
        predecessor = target
    fm = f"type: {json.dumps(note_type, ensure_ascii=False)}\n"
    if status != "stable":
        fm += f"status: {status}\n"
    fm += f"generated: {{ by: {ACTOR}, at: {now_utc()} }}\n" + stale_after
    if tags:
        fm += f"tags: {json.dumps(tags, ensure_ascii=False)}\n"
    if origins:
        fm += f"origin_projects: {json.dumps(origins)}\n"
    if sources:
        src = "\n".join(
            f"  - {{ resource: {json.dumps(url, ensure_ascii=False)} }}"
            for url in sources
        )
        fm += f"sources:\n{src}\n"
    sections = [f"# {title}", body]
    if predecessor is not None:
        sections.extend((
            "## Supersedes",
            f"- {markdown_link(note, predecessor, parse_note(predecessor, vault)['title'])}",
        ))
    if related:
        sections.extend((
            "## Related",
            "\n".join(f"- {markdown_link(note, target, label)}" for target, label in related),
        ))
    source_links = [source_link(vault, note, source, i, source_path(source))
                    for i, source in enumerate(sources, 1)]
    if source_links:
        sections.extend(("## Sources", "\n".join(f"- {link}" for link in source_links)))
    rendered_sections = "\n\n".join(sections)
    note = create_exclusive(vault, "notes", title, f"---\n{fm}---\n\n{rendered_sections}\n")
    write_log(vault, "Note", f"`{note.relative_to(vault).as_posix()}` created")
    if predecessor is not None:
        # Write successfully before deprecation; never leave a predecessor without a successor.
        successor_rel = urllib.parse.quote(
            os.path.relpath(note, predecessor.parent).replace(os.sep, "/"), safe="/-._~",
        )
        deprecate(vault, predecessor, successor_rel, title)
    return WriteResult(note.relative_to(vault).as_posix(), rebuild_index(vault))


def page_target(vault: Path, kind: str, title: str) -> Path:
    if kind not in PAGE_FOLDERS:
        raise ValueError(f"Unknown page kind: {kind}")
    title = title.strip()
    if not title or any(c in title for c in "\r\n"):
        raise ValueError("page title must be a single nonempty line")
    page = vault / PAGE_FOLDERS[kind] / f"{slugify(title)}.md"
    if page.name in RESERVED:
        raise ValueError("page title resolves to a reserved navigation filename; choose another title")
    return page


def page_aliases(aliases: Sequence[str]) -> list[str]:
    cleaned = list(dict.fromkeys(a.strip() for a in aliases if a.strip()))
    if any(any(c in a for c in "\r\n") for a in cleaned):
        raise ValueError("--alias must be single-line")
    return cleaned


def page_header(kind: str, status: str, stale_after: str, tags: Sequence[str] | None,
                aliases: Sequence[str] | None) -> str:
    fm = f"type: {json.dumps(kind)}\nstatus: {status}\n"
    fm += f"generated: {{ by: {ACTOR}, at: {now_utc()} }}\n" + stale_after
    if tags is not None:
        clean_tags = [t.strip() for t in tags if t.strip()]
        if clean_tags:
            fm += f"tags: {json.dumps(clean_tags, ensure_ascii=False)}\n"
    if aliases is not None:
        aliases = page_aliases(aliases)
        if aliases:
            fm += f"aliases: {json.dumps(aliases, ensure_ascii=False)}\n"
    return fm


def page_markdown(fm: str, title: str, body: str, related: list[str], sources: list[str]) -> str:
    sections = [f"# {title}", body]
    if related:
        sections.extend(("## Related", "\n".join(f"- {link}" for link in related)))
    if sources:
        sections.extend(("## Sources", "\n".join(f"- {link}" for link in sources)))
    return f"---\n{fm}---\n\n" + "\n\n".join(sections) + "\n"


def _page(vault: Path, kind: str, title: str, body: str, *, related_paths: Sequence[str],
          source_urls: Sequence[str], status: str | None, tags: Sequence[str] | None,
          aliases: Sequence[str] | None, stale_after: str, origin_projects: Sequence[str],
          expect_sha256: str, reason: str, drop_evidence: bool, source_path: Callable[[str], Path]) -> WriteResult:
    """Create or explicitly revise one stable-path wiki page; synthesis is the agent's job."""
    page = page_target(vault, kind, title)
    title = title.strip()
    stale_after = stale_after_field(stale_after)
    folder = page.parent
    if not page.exists() and expect_sha256:
        # A page whose title changed by hand stays addressable by its current hash.
        page = next((p for p in sorted(folder.glob("*.md")) if p.name not in RESERVED
                     and hashlib.sha256(p.read_bytes()).hexdigest() == expect_sha256), page)
    if page.exists():
        mutable_note(vault, str(page.relative_to(vault)))
    old = page.read_bytes() if page.exists() else None
    digest = hashlib.sha256(old).hexdigest() if old is not None else ""
    if old is None and (expect_sha256 or reason):
        raise ValueError(f"no {kind} page matches this title or --expect-sha256; "
                 "a new page takes neither --expect-sha256 nor --reason")
    if old is not None and (expect_sha256 != digest or not reason.strip()):
        raise ValueError(f"page exists; revision requires --expect-sha256 {digest} and a nonblank --reason")
    origins = project_origins(origin_projects, _capture_fields(page).get("origin_projects", "") if old is not None else "")
    if old is None and not source_urls and not related_paths:
        raise ValueError("page requires at least one --source or --related evidence path")
    try:
        body = format_markdown_body(body, title)
    except ValueError as exc:
        raise ValueError(f"page body: {exc}")
    previous = parse_note(page, vault) if old is not None else None
    status = status or (previous["status"] if previous is not None else "draft")
    if status not in ("draft", "stable"):
        raise ValueError(f"page is `{status}`; pass --status draft or --status stable to revise it")
    reject_wikilinks(body)
    for label, target in md_links(body):
        resolved = resolve_link(vault, page, target).resolve()
        if not resolved.is_relative_to(vault) or not resolved.is_file():
            raise ValueError(f"page link target not found: [{label}]({target})")
    check_citations(vault, page, body)
    related: list[str] = []
    for rel in dict.fromkeys(related_paths):
        target = related_target(vault, rel, exclude=page)
        related.append(markdown_link(page, target, parse_note(target, vault)["title"]))
    sources = [source_link(vault, page, source, i, source_path(source))
               for i, source in enumerate(source_urls, 1)]
    if old is not None and not drop_evidence:
        old_related, old_sources = evidence_set(old.decode("utf-8", errors="replace"))
        new_related = {link.split("](", 1)[1].rstrip(")") for link in related}
        # An evidence anchor (capture#heading) in the old body counts as evidence too.
        lost_citations = (citation_set(vault, page, old.decode("utf-8", errors="replace"))
                          - citation_set(vault, page, body))
        removed = sorted(
            {urllib.parse.unquote(os.path.normpath(os.path.join(page.parent.relative_to(vault), p)))
             for p in old_related - new_related} | (old_sources - set(source_urls)) | lost_citations)
        if removed:
            raise ValueError("revision would remove evidence: " + ", ".join(removed)
                     + "; pass it again, or add --drop-evidence to withdraw it")
    if not source_urls and not related_paths:
        raise ValueError("page requires at least one --source or --related evidence path")
    fm = page_header(kind, status, stale_after, tags, aliases)
    if origins:
        fm += f"origin_projects: {json.dumps(origins)}\n"
    if source_urls:
        fm += "sources:\n" + "".join(
            f"  - {{ resource: {json.dumps(source, ensure_ascii=False)} }}\n" for source in source_urls
        )
    if old is not None:
        header = re.match(r"^---\s*\n(.*?)\n---\s*\n?", old.decode("utf-8"), re.S)
        if header:
            # Preserve owner YAML verbatim rather than reserializing a partial parse.
            metadata = header.group(1) + "\n"
            replaced = {"type", "status", "generated", "verified", "sources", "origin_projects"}
            if tags is not None:
                replaced.add("tags")
            if aliases is not None:
                replaced.add("aliases")
            if stale_after:
                replaced.add("stale_after")
            fields = list(FRONTMATTER_FIELD.finditer(metadata))
            fm += metadata[:fields[0].start()] if fields else metadata
            for i, field in enumerate(fields):
                if field.group(1).strip("'\"") not in replaced:
                    end = fields[i + 1].start() if i + 1 < len(fields) else len(metadata)
                    fm += metadata[field.start():end]
    if previous is not None and previous["title"] != title:
        target = folder / f"{slugify(title)}.md"
        if target != page:
            raise ValueError(f"retitling would change the page path from {page.name} to {target.name}; "
                     "links would break. Keep a title with the same slug, or rename by hand and update links.")
    rendered = page_markdown(fm, title, body, related, sources)
    # Compare without the generation stamp, so the outcome never depends on the clock second.
    def unstamped(text: str) -> str:
        return re.sub(r"^generated:.*$", "", text, count=1, flags=re.M)
    if old is not None and unstamped(rendered) == unstamped(old.decode("utf-8", errors="replace")):
        raise ValueError("revision changes nothing; the page is unchanged")
    archive: Path | None = None
    if old is not None:
        stem = vault / ".history" / page.parent.name / page.stem / f"{now_utc().replace(':', '')}-{digest[:12]}"
        stem.parent.mkdir(parents=True, exist_ok=True)
        archive = stem.with_name(stem.name + ".txt")
        suffix = 2
        while True:  # Never replace an archive another revision wrote in the same second.
            try:
                with archive.open("xb") as stream:
                    stream.write(old)
                break
            except FileExistsError:
                archive = stem.with_name(f"{stem.name}-{suffix}.txt")
                suffix += 1
    atomic_write_text(page, rendered)
    if archive is not None:
        write_log(vault, "Wiki revision", f"`{page.relative_to(vault)}`: {reason} — prior `{archive.relative_to(vault)}` (SHA-256 {digest})")
    else:
        write_log(vault, "Wiki page", f"`{page.relative_to(vault)}` created")
    return WriteResult(page.relative_to(vault).as_posix(), rebuild_index(vault),
                       archive.relative_to(vault).as_posix() if archive else None)


def pending_capture_note(vault: Path) -> str:
    """Capture is not integration: say how many captures nothing cites yet."""
    pending = len(uncited_captures(vault))
    if not pending:
        return ""
    return (f"\n[knowflake] {pending} capture(s) in this bundle are not cited by any note or page; "
            "compile supported findings or defer explicitly")

def capture_frontmatter(at: str, scope: str, address: str, body_hash: str, original_hash: str,
                        source_id: str = "", version: str = "", origins: list[str] | tuple = ()) -> str:
    """Frontmatter lines of a capture; shared by `capture` and the twins `repair` writes."""
    frontmatter = (f'type: "source"\n'
                   f'generated: {{ by: {ACTOR}, at: {at} }}\n'
                   f'capture_scope: {json.dumps(scope)}\n'
                   f'source_uri: {json.dumps(address, ensure_ascii=False)}\n'
                   f'content_sha256: {body_hash}\n'
                   f'original_sha256: {original_hash}\n'
                   f'sources:\n  - {{ resource: {json.dumps(address, ensure_ascii=False)} }}\n')
    if source_id:
        frontmatter += (f"source_id: {json.dumps(source_id)}\n"
                        f"source_address: {json.dumps(address, ensure_ascii=False)}\n")
        if version:
            frontmatter += f"source_version: {json.dumps(version)}\n"
    if origins:
        frontmatter += f"origin_projects: {json.dumps(list(origins))}\n"
    return frontmatter

def portable_original_link(snapshot: Path, address: str, version: str, repo_target: Path | None) -> str:
    """A repo: file as a relative link; any other portable address as inert text."""
    if repo_target is not None:
        return markdown_link(snapshot, repo_target, address[5:])
    # Backticks are refused, so the address stays inert text.
    return f"Source address: `{address}`" + (f", version `{version}`" if version else "")

def capture_document(frontmatter: str, title: str, body: str, original_links: list[str],
                     previous_link: str | None) -> str:
    sections = [f"# {title}", body, "## Original", "\n".join(original_links)]
    if previous_link is not None:
        sections.extend(("## Previous capture", f"- {previous_link}"))
    return f"---\n{frontmatter}---\n\n" + "\n\n".join(sections) + "\n"

def _capture(vault: Path, title: str, body: str, *, source: str, source_id: str | None,
             source_version: str | None, project_root: Path, scope: str, original: Path | None,
             archive_original: bool, origin_projects: Sequence[str], source_path: Callable[[str], Path]) -> WriteResult:
    """Validate before the lock, then check the source again under it."""
    if scope not in ("full", "excerpt"):
        raise ValueError("capture: scope must be full or excerpt")
    if source_id is None and source_version is not None:
        raise ValueError("capture: --source-version needs --source-id (portable capture)")
    version = source_version or ""
    if source_id is not None:
        portable_source(source_id, source, version, project_root)
    title = title.strip()
    if not title or any(c in title for c in "\r\n"):
        raise ValueError("capture title must be a single nonempty line")
    if not body.strip():
        raise ValueError("capture: source text must not be empty")
    origins = project_origins(origin_projects)
    if archive_original and original is None:
        raise ValueError("capture: --archive-original requires --original")
    if original is None and source_id is None and source.startswith("file://"):
        original = (vault / source_path(source)).resolve()
    if original is not None and not original.is_file():
        raise ValueError(f"capture: original file not found: {original}")

    with write_lock(vault):
        repo_link_target = None
        if source_id is not None:
            repo_file = portable_source(source_id, source, version, project_root)
            if repo_file is not None:
                # Keep the declared repo path, not its resolved symlink target.
                repo_link_target = project_root / source[5:]
                original = original or repo_file
        original_hash = file_sha256(original) if original is not None else ""
        body_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
        previous = None
        previous_at: tuple = ()
        replaced: set[str] = set()  # Chain members another member names as its previous capture.
        chain_latest: list[tuple[tuple, Path]] = []
        archived_copy = (original if archive_original and original is not None
                         and any(original.is_relative_to(vault / folder) for folder in ("_raw", "raw")) else None)
        for path in (vault / "sources").rglob("*.md"):
            if path.name in RESERVED:
                continue
            meta = _capture_fields(path)
            if archive_original and archived_copy is None and meta.get("original_sha256") == original_hash:
                archived_copy = preserved_original(vault, path, meta, original_hash)
            # One chain per source ID; captures without an ID chain by URI. The two never mix.
            in_chain = (meta.get("source_id") == source_id if source_id
                        else not meta.get("source_id") and meta.get("source_uri") == source)
            if (not in_chain or meta.get("capture_id") or meta.get("capture_scope") not in ("full", "excerpt")
                    or not re.fullmatch(r"[0-9a-f]{64}", meta.get("content_sha256", ""))):
                continue  # Ignore unrelated and unmarked or malformed captures.
            # Capture time is immutable; mtime changes when a capture is verified.
            # Ties within one second fall back to the collision suffix: doc.md < doc-2.md < doc-10.md.
            stamp = (re.search(r"\bat: *([^ ,}]+)", meta.get("generated", "")) or ["", ""])[1]
            number = 1
            suffix = re.fullmatch(r"(.+)-(\d+)", path.stem)
            if suffix is not None and (path.parent / f"{suffix.group(1)}.md").exists():
                number = int(suffix.group(2))  # A collision suffix only when the base file exists.
            captured_at = (stamp, path.parent.as_posix(), number)
            # Only the trailing section the CLI generates counts, never a quoted example in the text.
            link = PREVIOUS_TAIL_RE.search(path.read_text(encoding="utf-8", errors="replace"))
            if link:
                replaced.add(os.path.realpath(resolve_link(vault, path, link.group(1))))
            if previous is None or captured_at > previous_at:
                previous, previous_at = path, captured_at
            chain_latest.append((captured_at, path))
            if (meta["content_sha256"] == body_hash and meta["capture_scope"] == scope
                    and (not source_id or meta.get("source_uri") == source
                         and meta.get("source_version", "") == version)
                    and meta.get("original_sha256", "") == original_hash
                    and set(meta.get("origin_projects", "").split(", ") if meta.get("origin_projects") else []) == set(origins)
                    and (not archive_original or preserved_original(vault, path, meta, original_hash) is not None)):
                return WriteResult(path.relative_to(vault).as_posix(), None)
        if previous is not None:
            # Captures from the same second may differ in title, so the collision suffix cannot
            # order them; within that second prefer the one no other chain member replaced.
            tied = [p for at, p in chain_latest if at[0] == previous_at[0]]
            heads = [p for p in tied if os.path.realpath(p) not in replaced]
            if len(tied) > 1 and len(heads) == 1:
                previous = heads[0]
        snapshot = dated_path(vault, "sources", title, dt.date.today().isoformat())
        if source_id:
            link = portable_original_link(snapshot, source, version, repo_link_target)
        else:
            link = source_link(vault, snapshot, source, 1, source_path(source))
        frontmatter = capture_frontmatter(now_utc(), scope, source, body_hash, original_hash,
                                          source_id or "", version, origins)
        original_links = [f"- {link}"]
        if original is not None:
            if not source_id:  # A portable capture never records a local path.
                frontmatter += f'original_uri: {json.dumps(original.as_uri(), ensure_ascii=False)}\n'
            if archive_original:
                if archived_copy is None:
                    archived_copy = vault / "_raw" / f"{snapshot.parent.name}-{snapshot.stem}" / original.name
                    archived_copy.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        with original.open("rb") as source_file, archived_copy.open("xb") as target_file:
                            shutil.copyfileobj(source_file, target_file)
                    except OSError as exc:
                        raise ValueError(f"capture: cannot preserve original without overwriting: {exc}")
                frontmatter += f'preserved_original: {json.dumps(archived_copy.relative_to(vault).as_posix(), ensure_ascii=False)}\n'
                original_links.append(f"- {markdown_link(snapshot, archived_copy, 'Preserved original')}")
            elif not source_id and original.as_uri() != source:
                original_links.append(f"- {source_link(vault, snapshot, original.as_uri(), 2, original)}")
        previous_link = (markdown_link(snapshot, previous, parse_note(previous, vault)["title"])
                         if previous is not None else None)
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        try:
            # newline="" keeps the supplied line endings that content_sha256 covers.
            with snapshot.open("x", encoding="utf-8", newline="") as output:
                output.write(capture_document(frontmatter, title, body, original_links, previous_link))
        except OSError as exc:
            raise ValueError(f"capture: cannot create snapshot: {exc}")
        shown = f"`{source}`" if source_id else source  # A portable address stays inert text.
        write_log(vault, "Source capture", f"`{snapshot.relative_to(vault)}` from {shown}")
        return WriteResult(snapshot.relative_to(vault).as_posix(), rebuild_index(vault))

PROSE_LIMIT = 4000  # Unicode code points (spec 0001 D2).
LIST_ITEM_RE = re.compile(r"^ {0,3}(?:\d{1,9}[.)]|[-*+])(?:[ \t]|$)")
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
SENTENCE_END_RE = re.compile(r"[.!?][\"')\]]*\s+")
TABLE_DELIMITER_RE = re.compile(r"^ {0,3}\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


def prose_cuts(text: str) -> list[int]:
    """Code point offsets splitting prose into pieces of at most PROSE_LIMIT code points: the last
    sentence boundary within the limit, else the last word boundary, else the limit itself."""
    cuts, start = [], 0
    while len(text) - start > PROSE_LIMIT:
        window = text[start:start + PROSE_LIMIT]
        ends = [m.end() for m in SENTENCE_END_RE.finditer(window)]
        words = [m.end() for m in re.finditer(r"\s+", window) if m.start() > 0]
        start += ends[-1] if ends else words[-1] if words else PROSE_LIMIT
        cuts.append(start)
    return cuts


def segment(text: str) -> tuple[list[dict], list[dict]]:
    """(sections, passages) with UTF-8 byte ranges into text (spec 0001 D2, B19, B21).

    Each ATX heading outside fenced code is a section; blank lines separate blocks; a list block
    yields one passage per item with its continuation lines; long plain prose is split.
    Fenced code, tables and other blocks stay whole."""
    lines = []  # (code point start, byte start, line without its ending)
    cp = byte = 0
    for raw in re.findall(r"[^\n]*\n|[^\n]+$", text):
        lines.append((cp, byte, raw.rstrip("\r\n")))
        cp += len(raw)
        byte += len(raw.encode("utf-8"))
    sections: list[dict] = []
    passages: list[dict] = []
    stack: list[tuple[int, int]] = []  # (level, section id)

    def span(first: int, last: int) -> tuple[int, int, int, int]:
        start_cp, start_byte, _ = lines[first]
        end_cp, end_byte, content = lines[last]
        return start_cp, start_byte, end_cp + len(content), end_byte + len(content.encode("utf-8"))

    def add(first: int, last: int, prose: bool) -> None:
        start_cp, start_byte, end_cp, end_byte = span(first, last)
        bounds = [start_byte]
        if prose:
            block = text[start_cp:end_cp]
            bounds += [start_byte + len(block[:cut].encode("utf-8")) for cut in prose_cuts(block)]
        for begin, end in zip(bounds, bounds[1:] + [end_byte], strict=True):
            passage = {"passage_id": f"p{len(passages) + 1:06d}", "kind": "text", "byte_range": [begin, end]}
            if stack:
                passage["section_id"] = stack[-1][1]
            passages.append(passage)

    def flush(block: list[int]) -> None:
        if not block:
            return
        first = lines[block[0]][2]
        if LIST_ITEM_RE.match(first):
            starts = [i for i in block if LIST_ITEM_RE.match(lines[i][2])]
            for begin, end in zip(starts, starts[1:] + [block[-1] + 1], strict=True):
                add(begin, end - 1, prose=False)
        else:
            texts = [lines[i][2] for i in block]
            fenced = FENCE_RE.match(first)  # A fenced example is coherent code, never table rows (D2, D9).
            delimiter = None if fenced else next((k for k in range(1, len(texts)) if "|" in texts[k - 1]
                                                  and "|" in texts[k] and TABLE_DELIMITER_RE.match(texts[k])), None)
            prose = not (fenced or first.lstrip().startswith("|") or delimiter is not None
                         or first.startswith(("    ", "\t")))
            add(block[0], block[-1], prose)
            if delimiter is not None:  # Each line after the delimiter is one data row (D9, B19).
                table = passages[-1]
                table["kind"] = "table"
                rows = [{"passage_id": "", "row": number, "byte_range": list(span(i, i)[1::2])}
                        for number, i in enumerate(block[delimiter + 1:], 1)]
                if rows:
                    table["rows"] = rows

    block: list[int] = []
    fence: tuple[str, int] | None = None
    for i, (_, _, content) in enumerate(lines):
        if fence is not None:
            block.append(i)
            closing = re.match(r"^ {0,3}(`+|~+)\s*$", content)
            if closing and closing.group(1)[0] == fence[0] and len(closing.group(1)) >= fence[1]:
                fence = None
                if FENCE_RE.match(lines[block[0]][2]):  # A whole code block is its own passage.
                    flush(block)
                    block = []
            continue
        opening = FENCE_RE.match(content)
        heading = ATX_HEADING_RE.match(content)
        if opening:
            if block and not LIST_ITEM_RE.match(lines[block[0]][2]):  # A list item keeps its code.
                flush(block)
                block = []
            fence = (opening.group(1)[0], len(opening.group(1)))
            block.append(i)
        elif heading:
            flush(block)
            block = []
            level = len(heading.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            _, start_byte, _, end_byte = span(i, i)
            section = {"id": len(sections) + 1, "byte_range": [start_byte, end_byte]}
            if stack:
                section["parent"] = stack[-1][1]
            sections.append(section)
            stack.append((level, section["id"]))
        elif not content.strip():
            flush(block)
            block = []
        else:
            block.append(i)
    flush(block)
    renumber(passages)
    return sections, passages


def renumber(passages: list[dict]) -> None:
    """Consecutive capture-local IDs in reading order; a table's rows follow the table (B19)."""
    number = 0
    for passage in passages:
        for target in (passage, *passage.get("rows", ())):
            number += 1
            target["passage_id"] = f"p{number:06d}"


@dataclass(frozen=True)
class IngestResult:
    """Spec 0001 D13. `path` is bundle-relative; no preference is claimed before one exists."""
    status: str
    source_id: str
    capture_id: str
    path: str
    preferred: bool = False
    coverage: dict = default(default_factory=dict)
    warnings: list[str] = default(default_factory=list)
    candidates: list[dict] = default(default_factory=list)  # needs_selection: source_id and title only.


INGEST_SCOPES = ("full", "excerpt", "unknown")
PAGE_STATUSES = ("text", "partial", "visual_only", "blank", "failed", "unknown")
PAGE_METHODS = ("native", "ocr", "manual", "vision", "mixed", "unknown")
RETRY_HINT = "intake did not finish; repeat it with the same source ID to complete it"


EMBED_OPEN = re.compile(r"!\[[^\]\n]*\]\(\s*")
EMBED_ANGLE = re.compile(r"<[^>\n]*>")
EMBED_TAIL = re.compile(r"(?:\s+\"[^\"\n]*\")?\s*\)")


def _bare_end(text: str, i: int) -> int | None:
    """End of a bare destination at i: no whitespace, parentheses balanced at any depth (CommonMark)."""
    depth, k = 0, i
    while k < len(text) and not text[k].isspace():
        if text[k] == "(":
            depth += 1
        elif text[k] == ")":
            if not depth:
                break
            depth -= 1
        k += 1
    return k if k > i and not depth else None


def embeds(text: str):
    """(start, end, destination) of each image embed in text, in order and non-overlapping."""
    pos = 0
    while (m := EMBED_OPEN.search(text, pos)):
        i, found = m.end(), None
        angle = EMBED_ANGLE.match(text, i)
        for k in ([angle.end()] if angle else []) + [_bare_end(text, i)]:
            tail = EMBED_TAIL.match(text, k) if k is not None else None
            if tail:
                found = (m.start(), tail.end(), text[i:k])
                break
        if found:
            yield found
        pos = found[1] if found else m.start() + 1


def asset_name(value: object) -> str:
    """A supplied resource path as a normalized path relative to the reading copy (spec 0001 D15).
    URLs, absolute paths, traversal and hidden parts are refused without touching the filesystem."""
    text = urllib.parse.unquote(value) if isinstance(value, str) else ""
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if (not parts or text.startswith("/") or "\\" in text or re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", text)
            or any(p.startswith(".") or "\0" in p for p in parts)):
        raise KnowflakeError("unauthorized_asset", "assets must be local paths relative to the reading copy, "
                                                    "without traversal, hidden parts or URLs")
    return "/".join(parts)


def authorized_assets(base: Path, assets: Sequence[str]) -> dict[str, Path]:
    """Explicitly supplied assets by normalized name. No file is opened; a symlink anywhere below
    the reading copy's directory is refused, so nothing outside the authorized set can be read."""
    found: dict[str, Path] = {}
    for value in assets:
        name = asset_name(value)
        current = base
        for part in name.split("/"):
            current = current / part
            if current.is_symlink():
                raise KnowflakeError("unauthorized_asset", "an asset path must not pass through a symlink")
        if not current.is_file():
            raise KnowflakeError("asset_not_found", f"asset {name} is not a readable file")
        found[name] = current
    return found


def embed_target(text: str) -> str | None:
    """The normalized local destination of a block that is exactly one image embed, else None."""
    text = text.strip()
    match = next(embeds(text), None)
    if not match or match[:2] != (0, len(text)):
        return None
    try:
        return asset_name(match[2].strip("<>"))
    except KnowflakeError:
        return None


def copy_asset(source: Path, target: Path, digest: str) -> None:
    """Publish an asset whole; changed bytes since hashing fail instead of binding other content."""
    temp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        copied = hashlib.sha256()
        with source.open("rb") as stream, temp.open("xb") as output:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                copied.update(chunk)
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        if copied.hexdigest() != digest:
            raise KnowflakeError("asset_changed", "an asset changed during intake")
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def read_mapping(data: bytes, body: bytes) -> dict:
    """Validate an optional intake mapping (Gate B, B19) against the exact reading body."""
    record = read_record(data, "mapping")

    def bad(why: str) -> KnowflakeError:
        return KnowflakeError("invalid_mapping", f"mapping {why}")

    unknown = set(record) - {"schema_version", "capture_scope", "coverage", "items", "original_sha256", "extraction"}
    if unknown:
        raise bad("has unsupported fields: " + ", ".join(sorted(unknown)))
    if record.get("capture_scope", "unknown") not in INGEST_SCOPES:
        raise bad("capture_scope must be full, excerpt or unknown")
    digest = record.get("original_sha256")
    if digest is not None and not (isinstance(digest, str) and SHA256_RE.fullmatch(digest)):
        raise bad("original_sha256 must be 64 lowercase hexadecimal characters")
    extraction = record.get("extraction", {})
    if (not isinstance(extraction, dict) or set(extraction) - {"tool", "version", "review"}
            or not all(isinstance(v, str) for v in extraction.values())):
        raise bad("extraction may only name tool, version and review as text")
    coverage = record.get("coverage", {})
    if not isinstance(coverage, dict) or set(coverage) - {"page_count", "pages"}:
        raise bad("coverage may only hold page_count and pages")
    count = coverage.get("page_count")
    if count is not None and not (type(count) is int and count >= 1):
        raise bad("page_count must be a positive integer")

    def page_number(value: object) -> bool:
        return type(value) is int and value >= 1 and (count is None or value <= count)

    pages = coverage.get("pages", [])
    if not isinstance(pages, list):
        raise bad("pages must be a list")
    seen = set()
    for page in pages:
        if (not isinstance(page, dict) or set(page) - {"pdf_page", "status", "method", "issues"}
                or not page_number(page.get("pdf_page")) or page["pdf_page"] in seen
                or page.get("status") not in PAGE_STATUSES or page.get("method", "unknown") not in PAGE_METHODS
                or not isinstance(page.get("issues", []), list)
                or not all(isinstance(issue, str) for issue in page.get("issues", []))):
            raise bad("has an invalid or repeated page entry")
        seen.add(page["pdf_page"])
    items = record.get("items", [])
    if not isinstance(items, list):
        raise bad("items must be a list")

    def located(locations: object) -> bool:
        return (isinstance(locations, list) and bool(locations)
                and all(isinstance(loc, dict) and loc and not set(loc) - {"pdf_page", "printed_label"}
                        and ("pdf_page" not in loc or page_number(loc["pdf_page"]))
                        and ("printed_label" not in loc or isinstance(loc["printed_label"], str)
                             and loc["printed_label"]) for loc in locations))

    tables: set[str] = set()
    for item in items:
        if not isinstance(item, dict) or item.get("kind") not in ("text", "figure", "table"):
            raise KnowflakeError("unsupported_item", "only text, figure and table items are supported")
        if item["kind"] == "table":  # A supplied CSV, located as a whole and by its reliably mapped rows (D9, B19).
            item["path"] = asset_name(item.get("path"))
            rows = item.get("rows", [])
            valid_rows = isinstance(rows, list) and all(
                isinstance(r, dict) and not set(r) - {"row", "locations"} and type(r.get("row")) is int
                and r["row"] >= 1 and ("locations" not in r or located(r["locations"])) for r in rows)
            if (set(item) - {"kind", "path", "label", "locations", "rows"} or item["path"] in tables
                    or "label" in item and not (isinstance(item["label"], str) and item["label"])
                    or not located(item.get("locations")) or not valid_rows
                    or len({r["row"] for r in rows}) != len(rows)):
                raise bad("has an invalid or repeated table, row or location")
            tables.add(item["path"])
            continue
        allowed = {"kind", "byte_range", "locations"}
        if item["kind"] == "figure":
            allowed |= {"path", "label", "caption_range", "crop"}
            item["path"] = asset_name(item.get("path"))
            if ("label" in item and not (isinstance(item["label"], str) and item["label"])
                    or "caption_range" in item and not _valid_range({"byte_range": item["caption_range"]}, body)
                    or "crop" in item and not isinstance(item["crop"], dict)):
                raise bad("has an invalid figure label, caption_range or crop")
        if set(item) - allowed or not _valid_range(item, body) or not located(item.get("locations")):
            raise bad("has an invalid item, range or location")
    return record


def csv_table(item: dict, file: Path, digest: str) -> tuple[dict, list[str]]:
    """The table passage for a mapped CSV whose bytes match `digest`, with only its supplied rows
    as row targets (B19); return any row-mapping limitation. No cell values go into the companion."""
    data = file.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise KnowflakeError("asset_changed", "an asset changed during intake")
    try:
        records = csv_records(data.decode("utf-8"))
    except UnicodeDecodeError:
        records = None
    if not records:
        raise KnowflakeError("invalid_table", "a mapped table must be UTF-8 CSV with a header and balanced quotes")
    count = len(records) - 1
    rows = sorted(item.get("rows", []), key=lambda r: r["row"])
    if any(r["row"] > count for r in rows):
        raise KnowflakeError("invalid_mapping", "a mapped row is not a data record of its table")
    passage = {"passage_id": "", "kind": "table", "path": item["path"], "sha256": digest,
               **({"label": item["label"]} if "label" in item else {}), "locations": item["locations"]}
    if rows:
        passage["rows"] = [{"passage_id": "", **r} for r in rows]
    unmapped = count - len(rows)
    return passage, [f"table {item['path']}: {unmapped} of {count} row(s) not reliably mapped; "
                     "table-level evidence only"] if unmapped else []


def figures(passages: list[dict], mapping: dict, body: bytes, assets: dict[str, Path]) -> list[str]:
    """Mark each embed of an authorized asset as a figure passage, with any supplied label, caption
    range and crop; return warnings. A block that is exactly one embed becomes the figure; an embed
    inside other text gets its own figure passage over just the embed, nested in the unchanged text
    passage. A mapped figure must name an authorized asset and range exactly one embed of it; every
    asset must be embedded so its digest is bound. A mapped figure whose image was not supplied keeps
    its occurrence and locations without a path; its file is never opened (D15)."""
    supplied = {tuple(i["byte_range"]): i for i in mapping.get("items", []) if i["kind"] == "figure"}
    text = body.decode("utf-8")
    used, skipped, unsupplied, nested = set(), 0, 0, []
    for first, last, destination in embeds(text):
        start = len(text[:first].encode("utf-8"))
        end = start + len(text[first:last].encode("utf-8"))
        target = asset_name_or_none(destination.strip("<>"))
        owner = next((p for p in passages if p["byte_range"][0] <= start < p["byte_range"][1]), None)
        whole = owner is not None and embed_target(body[slice(*owner["byte_range"])].decode("utf-8")) == target
        item = supplied.pop((start, end), None)
        if whole and item is None and owner is not None:
            item = supplied.pop(tuple(owner["byte_range"]), None)  # A standalone block may be mapped whole.
        if item is not None and item["path"] != target:
            raise KnowflakeError("invalid_mapping", "mapping figure range is not an embed of its path")
        if target not in assets and item is None:
            skipped += 1
            continue
        passage: dict
        if whole and owner is not None:
            passage = owner
        else:
            passage = {"passage_id": "", "kind": "figure", "byte_range": [start, end]}
            if owner is not None and "section_id" in owner:
                passage["section_id"] = owner["section_id"]
            nested.append(passage)
        passage["kind"] = "figure"
        if target in assets:
            passage["path"] = target
            used.add(target)
        else:
            unsupplied += 1
        passage.update({k: item[k] for k in ("label", "caption_range", "crop") if item and k in item})
    if supplied:
        raise KnowflakeError("invalid_mapping", "a mapping figure range is not an image embed")
    if set(assets) - used:
        raise KnowflakeError("unbound_asset", "each asset must be embedded in the reading copy")
    if nested:  # Keep reading order: a nested figure follows the passage holding it; IDs stay sequential.
        passages[:] = sorted(passages + nested, key=lambda p: (p["byte_range"][0], -p["byte_range"][1]))
        renumber(passages)
    warnings = [f"{skipped} image reference(s) not supplied as assets; not retained"] if skipped else []
    if unsupplied:
        warnings.append(f"{unsupplied} mapped figure(s) without a supplied image; location kept, image not retained")
    return warnings


def figure_status(folder: Path, passage: dict, *, verify: bool) -> str:
    """available, missing or (only when hashed now) damaged for a stored figure's image;
    not_supplied for a mapped figure whose image was never supplied."""
    if "path" not in passage and "sha256" not in passage:
        return "not_supplied"
    image = folder / passage.get("path", "")
    if (not isinstance(passage.get("path"), str) or asset_name_or_none(passage["path"]) != passage["path"]
            or any(p.is_symlink() for p in (image, *image.parents) if p.is_relative_to(folder))
            or not image.is_file()):
        return "missing"
    if verify and file_sha256(image) != passage.get("sha256"):
        return "damaged"
    return "available"


def asset_name_or_none(value: str) -> str | None:
    try:
        return asset_name(value)
    except KnowflakeError:
        return None


def locate(passages: list[dict], mapping: dict) -> list[str]:
    """Give each passage the supplied locations of the items it overlaps; return coverage warnings.
    Nothing is guessed: an unmapped passage keeps no location, a missing page stays a gap."""
    items = [i for i in mapping.get("items", []) if "byte_range" in i]  # A CSV table has its own locations.
    for passage in [t for p in passages for t in (p, *p.get("rows", ()))]:
        start, end = passage["byte_range"]
        found: list[dict] = []
        for item in items:
            first, last = item["byte_range"]
            for location in item["locations"] if first < end and start < last else ():
                if location not in found:
                    found.append(dict(location))
        if found:
            passage["locations"] = found
    return coverage_gaps(mapping.get("coverage")) + mapping_warnings(passages, mapping.get("coverage"))


def archive_bytes(vault: Path, original: Path, digest: str) -> Path:
    """Publish the original once at _raw/sha256/<digest>/ (B7); reuse matching bytes, never overwrite others."""
    folder = vault / "_raw" / "sha256" / digest
    # A verified copy in an older layout stays in place, also after an interrupted copy left an empty folder (D5).
    if not folder.is_symlink() and (not folder.exists()
                                    or folder.is_dir() and not any(folder.glob("original*"))):
        for capture in (vault / "sources").rglob("*.md"):
            fields = {} if capture.name in RESERVED else _capture_fields(capture)
            found = (preserved_original(vault, capture, fields, digest)
                     if fields.get("original_sha256") == digest else None)
            if found is not None:
                return found
    safe_dir(vault, folder)
    for existing in sorted(folder.glob("original*")):
        if existing.is_file() and not existing.is_symlink() and file_sha256(existing) == digest:
            return existing
        raise KnowflakeError("archive_conflict", "the archive for this digest holds other bytes; not overwritten")
    suffix = original.suffix.lower()
    target = folder / ("original" + (suffix if re.fullmatch(r"\.[a-z0-9]{1,10}", suffix) else ""))
    temp = folder / f".{target.name}.{uuid.uuid4().hex}.tmp"
    try:
        copied = hashlib.sha256()
        with original.open("rb") as source, temp.open("xb") as output:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                copied.update(chunk)
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        if copied.hexdigest() != digest:
            raise KnowflakeError("original_changed", "the original changed during intake")
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    return target


def record_addresses(data: dict) -> list[dict]:
    """B17 address objects; other entries are not addresses."""
    return [a for a in data.get("addresses") or [] if isinstance(a, dict) and isinstance(a.get("address"), str)]


def source_candidates(vault: Path, address: str, body_hash: str, digest: str) -> dict[str, str]:
    """Spec 0001 D6 step 3: visible sources sharing the original or reading hash or a known address
    (current or former). Returns source_id -> display title."""
    found: dict[str, str] = {}
    sources = vault / "sources"
    for record in source_records(vault):
        data = read_record(record.read_bytes(), "source")  # An unsupported record is reported, not skipped.
        fields = [_capture_fields(c) for c in sorted(record.parent.glob("*/capture.md"))
                  if visible_source(vault, c)]
        if (address and address in (a["address"] for a in record_addresses(data))
                or any(f.get("content_sha256") == body_hash or digest and f.get("original_sha256") == digest
                       or address and f.get("source_address") == address for f in fields)):
            found[str(data.get("source_id"))] = str(data.get("title", ""))
    for capture in note_files(sources, personal=False):  # Legacy portable captures carry a source_id.
        if capture.name in RESERVED or capture.name == "capture.md" or not visible_source(vault, capture):
            continue
        f = _capture_fields(capture)
        sid = f.get("source_id", "")
        if (SOURCE_ID_RE.fullmatch(sid) and sid not in found and not f.get("capture_id")
                and (f.get("content_sha256") == body_hash or digest and f.get("original_sha256") == digest
                     or address and address in (f.get("source_address"), f.get("source_uri")))):
            found[sid] = parse_note(capture, vault)["title"]
    return dict(sorted(found.items()))


def write_record(record: Path, data: dict) -> None:
    atomic_write_bytes(record, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode())


def finish_intake(vault: Path, record: Path, folder: Path, stored: StructuredCapture) -> bool:
    """Mark a searchable capture's intake finished. Without a preference, the first capture that is
    full and accounted for becomes preferred (D4); an existing preference is never displaced.
    Returns whether the capture is preferred. The intake marker goes last, so a stop while writing
    the record or overview leaves the capture unfinished: not promotable, not current (D4, D5)."""
    data = read_record(record.read_bytes(), "source")
    if "preferred_capture_id" not in data and not capture_warnings(stored):
        data["preferred_capture_id"] = stored.capture_id
        write_record(record, data)
    refresh_source_overview(vault, record.parent)
    (folder / INTAKE_MARKER).unlink(missing_ok=True)
    return data.get("preferred_capture_id") == stored.capture_id


def _promote(vault: Path, capture_id: str) -> CaptureInfo:
    """Persist an explicit preference for one finished capture of its own source (D4, B17)."""
    if not isinstance(capture_id, str) or not UUID_RE.fullmatch(capture_id):
        raise KnowflakeError("invalid_capture_id", "expected a capture UUID")
    found = [c for c in (vault / "sources").glob(f"*/{capture_id}/capture.md")
             if not c.parent.is_symlink() and visible_source(vault, c)]
    if len(found) != 1:
        raise KnowflakeError("unknown_capture", "the capture is not in this bundle")
    capture = found[0]
    if (capture.parent / INTAKE_MARKER).exists():
        raise KnowflakeError("incomplete_capture",
                             "intake of this capture did not finish; repeat the intake before promoting it")
    stored = structured_capture(capture, capture.read_bytes())
    record = capture.parent.parent / "source.json"
    if stored is None or record not in source_records(vault):
        raise KnowflakeError("unknown_capture", "only a structured capture of a source can be promoted")
    data = read_record(record.read_bytes(), "source")
    if stored.source_id != data.get("source_id") or stored.capture_id != capture_id:
        raise KnowflakeError("source_path_conflict", "the capture belongs to another source")
    if data.get("preferred_capture_id") != capture_id:
        data["preferred_capture_id"] = capture_id
        write_record(record, data)
        write_log(vault, "Preference", f"source `{stored.source_id}` prefers capture `{capture_id}`")
    rebuild_index(vault)
    return next(c for c in source_info(vault, record).captures if c.capture_id == capture_id)


def new_source_id(vault: Path, title: str) -> str:
    while True:
        candidate = f"{slugify(title)[:60].strip('-')}-{uuid.uuid4().hex[:12]}"
        if not (vault / "sources" / candidate).exists():
            return candidate


def _ingest(vault: Path, path: Path | None = None, *, text: str | None = None, reading_copy: Path | None = None,
            metadata: Path | None = None, title: str, source_id: str | None = None, address: str | None = None,
            new_source: bool = False, scope: str | None = None, archive_original: bool = True,
            assets: Sequence[str] = (), edition: str | None = None, project_root: Path | None = None) -> IngestResult:
    """Store supplied reading text, optionally bound to an original and a page mapping, as a
    structured capture and make it searchable at once. A retry under the same source ID finishes
    what an interrupted attempt left (spec 0001 D5). Without a source ID, a single exact repeat is
    reused, candidates return `needs_selection` without writing, and no match creates a new source (D6)."""
    if source_id is not None and new_source:
        raise KnowflakeError("invalid_request", "new_source requests a generated ID; do not combine it with source_id")
    if source_id is not None and (not isinstance(source_id, str) or not SOURCE_ID_RE.fullmatch(source_id)):
        raise KnowflakeError("invalid_source_id", "source_id must match [a-z0-9][a-z0-9._-]*, at most 80 characters")
    if address is not None:
        try:
            portable_address(address, project_root or vault.parent)
        except ValueError as exc:  # The message names the rule, never the address.
            raise KnowflakeError("invalid_address", str(exc)) from None
    if scope is not None and scope not in INGEST_SCOPES:
        raise KnowflakeError("invalid_scope", "scope must be full, excerpt or unknown")
    title = title.strip() if isinstance(title, str) else ""
    if not title or any(c in title for c in "\r\n"):
        raise KnowflakeError("invalid_title", "title must be a single nonempty line")
    original = digest = None
    mapping: dict = {}
    default_scope = "unknown"
    if edition is not None and (not isinstance(edition, str) or not edition.strip()
                                or any(c in edition for c in "\r\n")):
        raise KnowflakeError("invalid_edition", "edition must be a single nonempty line")
    if isinstance(assets, str):
        raise KnowflakeError("invalid_request", "assets must be a list of paths")
    if path is None:
        if reading_copy is not None or metadata is not None or assets:
            raise KnowflakeError("invalid_request", "a reading copy, mapping or asset needs an original file")
    else:
        if text is not None:
            raise KnowflakeError("invalid_request", "supply either text or an original file, not both")
        original = Path(path)
        if not original.is_file():
            raise KnowflakeError("original_not_found", "the original is not a readable file")
        if reading_copy is None:
            if original.suffix.lower() not in TEXT_ORIGINALS:
                raise KnowflakeError("reading_copy_required",
                                     "this original needs a reading copy; archival alone is not searchable intake")
            default_scope = "full"  # A fully read text original (spec 0001 D3).
        try:
            text = Path(reading_copy or original).read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            raise KnowflakeError("unreadable_input", "the reading copy is not readable UTF-8") from None
        digest = file_sha256(original)
    if not isinstance(text, str) or not text.strip():
        raise KnowflakeError("empty_text", "supplied text must not be empty")
    body = text.encode("utf-8")
    body_hash = hashlib.sha256(body).hexdigest()
    if metadata is not None:
        try:
            data = Path(metadata).read_bytes()
        except OSError:
            raise KnowflakeError("unreadable_mapping", "the mapping is not readable") from None
        mapping = read_mapping(data, body)
        if mapping.get("original_sha256", digest) != digest:
            raise KnowflakeError("original_mismatch", "the mapping's original_sha256 does not match the original")
        if scope is not None and mapping.get("capture_scope", scope) != scope:
            raise KnowflakeError("scope_conflict", "scope contradicts the mapping's capture_scope")
    scope = scope or mapping.get("capture_scope") or default_scope
    # Only explicitly supplied assets are authorized; nothing is opened yet (spec 0001 D15).
    supplied = authorized_assets(Path(reading_copy or str(original)).parent, assets) if assets else {}
    if {"capture.md", "capture.json"} & set(supplied):
        raise KnowflakeError("unauthorized_asset", "an asset must not be named like the capture files")
    sections, passages = segment(text)
    tables = [i for i in mapping.get("items", []) if i["kind"] == "table"]
    if any(t["path"] not in supplied for t in tables):
        raise KnowflakeError("unauthorized_asset", "a mapped table must be supplied as an asset")
    images = {k: v for k, v in supplied.items() if k not in {t["path"] for t in tables}}
    warnings = figures(passages, mapping, body, images)
    if mapping:
        warnings = locate(passages, mapping) + warnings
    elif reading_copy is not None:
        warnings = ["no page mapping supplied; original locations are unknown", *warnings]
    # A supplied mapping always stores coverage, so its location warnings are retained (D3, D4).
    coverage = mapping.get("coverage", {}) if mapping else None
    extraction = mapping.get("extraction")

    def companion_for(capture_id: str) -> dict:
        companion = {"schema_version": 1, "capture_id": capture_id, "content_sha256": body_hash}
        if coverage is not None:
            companion["coverage"] = coverage
        if extraction:
            companion["extraction"] = extraction
        return {**companion, "sections": sections, "passages": passages}

    archive = archive_original and original is not None
    reported = {"scope": scope, **(coverage or {})}
    published = ("", "")

    def exact_repeat(source_dir: Path, moved: bool = False) -> tuple[Path, StructuredCapture] | None:
        """D5: the same evidence and attribution, ignoring generated IDs and storage paths.
        `moved`: the source was selected, so a changed address alone is a location change (D5/D6)."""
        expected = {**companion_for(""), "capture_id": None}
        for capture in sorted(source_dir.glob("*/capture.md")):
            if not visible_source(vault, capture):
                continue
            try:
                stored = structured_capture(capture, capture.read_bytes())
            except KnowflakeError:
                continue  # A damaged capture is never reused.
            if (stored is None or stored.title != title
                    or stored.fields.get("content_sha256") != body_hash
                    or stored.fields.get("capture_scope") != scope
                    or stored.fields.get("source_version", "") != (edition or "")
                    or stored.fields.get("original_sha256", "") != (digest or "")
                    or not moved and stored.fields.get("source_address", "") != (address or "")
                    or bool(stored.fields.get("preserved_original")) != archive):
                continue
            kept = json.loads(capture.with_name("capture.json").read_bytes())
            intact = all(figure_status(capture.parent, p, verify=True) in ("available", "not_supplied")
                         for p in kept["passages"] if p.get("kind") == "figure") and all(
                stored_table(capture.parent, p)[1] == "available"
                for p in kept["passages"] if p.get("kind") == "table" and "path" in p)
            kept = {**kept, "capture_id": None}
            # A located capture from before D3/D4 omitted an absent coverage; text without metadata has no locations.
            if ("coverage" not in kept and expected.get("coverage") == {}
                    and any("locations" in p for p in kept["passages"])):
                kept["coverage"] = {}
            if intact and kept == expected:
                return capture, stored
        return None

    def record_move(record: Path, existing: dict) -> None:
        """B17: a confirmed address becomes current; earlier ones stay as former addresses (D6)."""
        known = record_addresses(existing)
        if not address or any(a["address"] == address and a.get("current") is True for a in known):
            return
        existing["addresses"] = [*({**a, "current": False} for a in known if a["address"] != address),
                                 {"address": address, "current": True}]
        write_record(record, existing)

    with write_lock(vault):
        try:
            # Reading an asset is part of the write: a failure leaves an incomplete, retryable intake.
            # Digest before any repeat comparison, since stored figure passages carry their sha256 (D5).
            digests = {name: file_sha256(file) for name, file in supplied.items()}
            for passage in passages:
                if passage["kind"] == "figure" and "path" in passage:
                    passage["sha256"] = digests[passage["path"]]
            for item in tables:  # Mapped CSV tables follow the reading body's passages.
                passage, limits = csv_table(item, supplied[item["path"]], digests[item["path"]])
                passages.append(passage)
                warnings += limits
            if tables:  # Recheck locations with the CSV tables and rows, as the retained check does (D3).
                body_only = mapping_warnings(passages[:-len(tables)], coverage)
                warnings = [w for w in warnings if w not in body_only] + mapping_warnings(passages, coverage)
            renumber(passages)
            confirmed = source_id is not None  # Only an explicit selection confirms a move (D6/B17).
            if source_id is None and not new_source:
                repeats = sorted(r.parent.name for r in source_records(vault) if exact_repeat(r.parent) is not None)
                if len(repeats) == 1:
                    source_id = repeats[0]
                else:
                    found = source_candidates(vault, address or "", body_hash, digest or "")
                    if repeats:  # Several sources hold this exact evidence: never pick one.
                        found = {sid: title for sid, title in found.items() if sid in repeats}
                    if found:  # D13: no capture, preference, bundle ID or index change.
                        return IngestResult("needs_selection", "", "", "", candidates=[
                            {"source_id": sid, "title": shown} for sid, shown in found.items()])
            if source_id is None:
                source_id = new_source_id(vault, title)
            source_dir = vault / "sources" / source_id
            record = source_dir / "source.json"
            existing: dict = {}
            if source_dir.exists() or source_dir.is_symlink():
                if source_dir.is_symlink() or not record.is_file() or record.is_symlink():
                    raise KnowflakeError("source_path_conflict", "the source directory is used by other material")
                existing = read_record(record.read_bytes(), "source")
                if existing.get("source_id") != source_id:
                    raise KnowflakeError("source_path_conflict", "the source directory belongs to another source")
                repeat = exact_repeat(source_dir, moved=True)
                if repeat is not None:
                    capture, stored = repeat
                    if confirmed:  # A location change alone keeps the capture (D5).
                        record_move(record, existing)
                    rel = capture.relative_to(vault).as_posix()
                    published = (stored.capture_id, rel)
                    if archive and original is not None:  # Restores a lost copy; never a second one.
                        archive_bytes(vault, original, str(digest))
                    rebuild_index(vault)  # An interrupted attempt may have left search incomplete.
                    preferred = finish_intake(vault, record, capture.parent, stored)
                    return IngestResult("reused", source_id, stored.capture_id, rel, preferred,
                                        coverage=reported, warnings=warnings)
            assign_bundle_id(vault)  # A legacy bundle gets its ID on this first intake.
            # Archive first: an interruption then leaves at most a reusable original, no capture folder.
            kept_original = (archive_bytes(vault, original, str(digest)).relative_to(vault).as_posix()
                             if archive and original is not None else "")
            capture_id = str(uuid.uuid4())
            folder = source_dir / capture_id
            safe_dir(vault, folder)
            (folder / INTAKE_MARKER).touch(exist_ok=False)  # Removed only when intake finishes (D4, D5).
            # Own the source before any fallible asset copy, so a retry recognizes an interrupted attempt (D5).
            if not record.exists():
                write_new_record(record, {"schema_version": 1, "source_id": source_id, "title": title,
                                          "addresses": [{"address": address, "current": True}] if address else []})
            else:
                record_move(record, existing)  # Captures keep their own address at intake.
            for name, file in supplied.items():  # Same relative layout, so the unchanged embeds still resolve.
                target = folder / name
                safe_dir(vault, target.parent)
                copy_asset(file, target, digests[name])
            frontmatter = (f'type: "source"\n'
                           f"generated: {{ by: {ACTOR}, at: {now_utc()} }}\n"
                           f"source_id: {json.dumps(source_id)}\n"
                           f"capture_id: {json.dumps(capture_id)}\n"
                           f"capture_scope: {json.dumps(scope)}\n")
            if edition is not None:
                frontmatter += f"source_version: {json.dumps(edition, ensure_ascii=False)}\n"
            if address:
                frontmatter += f"source_address: {json.dumps(address, ensure_ascii=False)}\n"
            if original is not None:
                frontmatter += (f"original_name: {json.dumps(original.name, ensure_ascii=False)}\n"
                                f"original_sha256: {digest}\n")
                if kept_original:
                    frontmatter += f"preserved_original: {json.dumps(kept_original, ensure_ascii=False)}\n"
            companion_bytes = (json.dumps(companion_for(capture_id), indent=2, ensure_ascii=False) + "\n").encode()
            with (folder / "capture.json").open("xb") as stream:
                stream.write(companion_bytes)
            frontmatter += (f"content_bytes: {len(body)}\n"
                            f"content_sha256: {body_hash}\n"
                            f"companion_sha256: {hashlib.sha256(companion_bytes).hexdigest()}\n")
            capture = folder / "capture.md"
            temp = folder / ".capture.md.tmp"
            try:  # Publish whole: a reader never sees a partly written capture.
                with temp.open("xb") as stream:
                    stream.write(f"---\n{frontmatter}---\n\n# {title}\n\n".encode() + body + b"\n")
                os.replace(temp, capture)
            finally:
                temp.unlink(missing_ok=True)
            rel = capture.relative_to(vault).as_posix()
            published = (capture_id, rel)
            write_log(vault, "Source capture", f"`{rel}` for source `{source_id}`")
            rebuild_index(vault)
            stored = structured_capture(capture, capture.read_bytes())
            if stored is None:
                raise KnowflakeError("damaged_capture", "the published capture cannot be read back")
            preferred = finish_intake(vault, record, folder, stored)
            return IngestResult("created", source_id, capture_id, rel, preferred,
                                coverage=reported, warnings=warnings)
        except OSError:
            return IngestResult("incomplete", source_id or "", *published, coverage=reported, warnings=[RETRY_HINT])


def _verify(vault: Path, rel: str, by: str) -> WriteResult:
    """OKF §5.2/§5.3: append a verification entry; the actor kind sets the trust tier."""
    by = by.strip()
    if not re.fullmatch(r"[a-z]+:[\w@./+-]+", by):
        raise ValueError("--by must be <kind>:<id>, e.g. human:alice after a real human review or agent:claude")
    target = mutable_note(vault, rel, allow_source=True)
    # newline="" keeps a capture's CRLF body byte-identical to its content_sha256.
    with target.open(encoding="utf-8", newline="") as stream:
        text = stream.read()
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?", text, re.S)
    if not m:
        raise ValueError(f"verify: missing frontmatter: {rel}")
    meta = m.group(1)
    new_entry = f"{{ by: {json.dumps(by, ensure_ascii=False)}, at: {now_utc()} }}"
    vm = re.search(r"^verified:[^\n]*(?:\n[ \t]+[^\n]*)*", meta, re.M)
    if vm:
        block = vm.group(0)
        value = strip_flow_comment(block)
        inline = re.fullmatch(r"verified:\s*(\{[^}]*\})\s*", value)
        flow = re.fullmatch(r"verified:\s*\[(.*)\]\s*", value, re.S)
        if inline:
            new_block = f"verified:\n  - {inline.group(1)}\n  - {new_entry}"
        elif flow:
            entries = [e.strip() for e in re.findall(r"\{[^}]*\}", flow.group(1))]
            new_block = "verified:\n" + "".join(f"  - {e}\n" for e in [*entries, new_entry]).rstrip("\n")
        else:
            new_block = block.rstrip() + f"\n  - {new_entry}"
        meta = meta.replace(block, new_block, 1)
    else:
        meta = meta.rstrip("\n") + f"\nverified: {new_entry}\n"
    with target.open("w", encoding="utf-8", newline="") as stream:
        stream.write(f"---\n{meta}\n---\n" + text[m.end():])
    write_log(vault, "Update", f"verified `{target.relative_to(vault)}` by {by} — {now_utc()}")
    return WriteResult(target.relative_to(vault).as_posix(), rebuild_index(vault))


RETRACTED = b"[RETRACTED]"

def read_retract_value() -> str:
    """The value to remove: stdin, or a hidden prompt in a terminal; never an argument."""
    if sys.stdin.isatty():
        import getpass
        value = getpass.getpass("Value to retract (not echoed): ")
    else:
        try:
            value = sys.stdin.buffer.read().decode("utf-8")
        except UnicodeDecodeError:
            sys.exit("[knowflake] retract: input is not valid UTF-8")
    # A pipe or echo appends one line ending; it is not part of the value.
    for ending in (chr(13) + chr(10), chr(10)):
        if value.endswith(ending):
            value = value[: -len(ending)]
            break
    if not value.strip() or value != value.strip():
        sys.exit("[knowflake] retract: value must be nonempty and without surrounding whitespace")
    return value

def retract_scan(vault: Path, value: str) -> tuple[dict, dict, list, list]:
    """(text file -> count, text file -> rewritten bytes, untouched files, path names) holding the value.

    Untouched files are binaries and symlinks leaving the bundle. Matched forms: the exact text,
    its JSON string escape (frontmatter) and its percent-encoding (links).
    shortcut: base64 and hex forms are not matched; upgrade when a real case needs them.
    """
    needles = list(dict.fromkeys([
        value, json.dumps(value, ensure_ascii=False)[1:-1], urllib.parse.quote(value, safe=""),
    ]))
    encoded = [needle.encode("utf-8") for needle in needles]
    texts: dict[Path, int] = {}
    rewritten: dict[Path, bytes] = {}
    untouched: list[Path] = []
    named: list[Path] = []
    for path in sorted(candidate for candidate in vault.rglob("*") if candidate.is_file()):
        if path.name == ".sb.lock" or path == db_path(vault):
            continue  # The lock is not content; the index is rebuilt instead of scanned.
        if value in path.relative_to(vault).as_posix():
            named.append(path)
        try:
            data = path.read_bytes()
        except OSError as exc:
            sys.exit(f"[knowflake] retract: cannot read {path.relative_to(vault)}: {exc}")
        count = sum(data.count(needle) for needle in encoded)
        if not count:
            continue
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            untouched.append(path)
            continue
        if not path.resolve().is_relative_to(vault):
            untouched.append(path)  # A symlink out of the bundle is read, never rewritten.
            continue
        for needle in encoded:
            data = data.replace(needle, RETRACTED)
        texts[path] = count
        rewritten[path] = data
    return texts, rewritten, untouched, named

def retract_path(vault: Path, path: Path, value: str) -> str:
    """A printable relative path; any segment holding the value is withheld."""
    rel = path.relative_to(vault).as_posix()
    if value not in rel:
        return rel
    parent = path.parent.relative_to(vault).as_posix()
    if parent != "." and value not in parent:
        return f"{parent}/<name withheld: contains the value>"
    return "<path withheld: contains the value>"

def cmd_retract(vault: Path, value: str, apply: bool) -> int:
    """Remove a value from every text file under the bundle: the one sanctioned rewrite of
    captures, .history/, _raw/ text and personal/. Dry run by default; the value is never printed."""
    vault = vault.resolve()
    texts, rewritten, untouched, named = retract_scan(vault, value)
    if not apply:
        print(f"[knowflake] retract dry-run: {len(texts)} text file(s), {len(untouched)} binary file(s), "
              f"{len(named)} path name(s) contain the value; nothing changed")
        for path, count in texts.items():
            print(f"    {count}  {retract_path(vault, path, value)}")
        for path in untouched:
            print(f"    binary or outside the bundle, not modified: {retract_path(vault, path, value)}")
        for path in named:
            print(f"    path name, rename by hand: {retract_path(vault, path, value)}")
        if texts:
            print(f"    index.db will be rebuilt and {SQLITE_SEARCH_DB} removed on --apply")
        return 0
    for path, data in rewritten.items():
        atomic_write_bytes(path, data)
    if rewritten:
        shown = ", ".join(retract_path(vault, path, value) for path in rewritten)
        write_log(vault, "Retraction",
                  f"{len(rewritten)} file(s) rewritten ({shown}); {len(untouched)} binary and "
                  f"{len(named)} path name(s) reported, not modified — {now_utc()}")
        cmd_index(vault)
        (vault / SQLITE_SEARCH_DB).unlink(missing_ok=True)  # It still holds the old text.
    texts, _, untouched, named = retract_scan(vault, value)
    for path in list(texts) + untouched + named:
        print(f"    remains: {retract_path(vault, path, value)}")
    remaining = len(texts) + len(untouched) + len(named)
    print(f"[knowflake] retract --apply: {len(rewritten)} text file(s) rewritten, {remaining} location(s) remain")
    return 0 if not remaining else 1

def init_languages(language: str | None, search_languages: Sequence[str] | None) -> tuple[str, tuple[str, ...]]:
    """Validate init's language options; a given option must hold a real code, never blanks."""
    codes = [] if search_languages is None else [code.strip() for code in search_languages]
    given = ([] if language is None else [language.strip()]) + codes
    if any(not LANGUAGE_RE.fullmatch(code) for code in given):
        raise ValueError("--language and --search-languages take language codes such as de, en or pt-BR")
    return (language or "").strip(), tuple(dict.fromkeys(codes))

def initialize(vault: Path, language: str | None, search_languages: Sequence[str] | None) -> IndexReport | None:
    """Only init creates a bundle. Never retrofit language choices to an existing one."""
    require_complete(vault)
    language, searched = init_languages(language, search_languages)
    if (language or searched) and is_bundle(vault):
        return None
    vault.mkdir(parents=True, exist_ok=True)
    with vault_lock(vault):
        if (language or searched) and is_bundle(vault):
            return None
        create_bundle(vault, language, searched)
        return rebuild_index(vault)
