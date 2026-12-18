"""Read-only planning for mutually linked draft pages in one bundle."""

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from .common import (
    EMPTY_FRAGMENT, EXTERNAL_SCHEME_RE, PAGE_FOLDERS, KnowflakeError, format_markdown_body, resolve_link,
    stored_passage, titled_targets,
)
from .graph import node_name, relations
from .maintenance import ANY_LINK_RE, forbidden_name, is_capture, local_reference, unique_section
from .write import page_aliases, page_target, reject_wikilinks, related_target, stale_after_field


@dataclass(frozen=True)
class PageBlocker:
    entry: int
    field: str
    reason: str


@dataclass
class PagePreview:
    paths: list[str | None]
    blockers: list[PageBlocker] = field(default_factory=list)
    requires: list[str] = field(default_factory=list)
    digest: str | None = None


def page_paths(vault: Path, pages: list[dict]) -> PagePreview:
    """One result per input, numbered from one in diagnostics. Never authorizes creation."""
    if not isinstance(pages, list) or not pages:
        raise ValueError("pages must be a nonempty list")
    result = PagePreview([])
    owners = defaultdict(list)
    for i, item in enumerate(pages, 1):
        result.paths.append(None)
        if not isinstance(item, dict):
            result.blockers.append(PageBlocker(i, "page", "expected an object"))
            continue
        kind, title = item.get("kind"), item.get("title")
        if not isinstance(kind, str) or kind not in PAGE_FOLDERS:
            result.blockers.append(PageBlocker(i, "kind", "unknown page kind"))
            continue
        try:
            path = page_target(vault, kind, title if isinstance(title, str) else "")
        except ValueError as exc:
            result.blockers.append(PageBlocker(i, "title", str(exc)))
            continue
        name = path.relative_to(vault).as_posix()
        result.paths[-1] = name
        owners[name].append(i)
        if path.parent.is_symlink() or (path.parent.exists() and not path.parent.is_dir()):
            result.blockers.append(PageBlocker(i, "kind", "invalid page directory"))
        elif path.is_symlink() or path.exists():
            result.blockers.append(PageBlocker(i, "title", "target is already occupied"))
    for entries in owners.values():
        if len(entries) > 1:
            for i in entries:
                result.blockers.append(PageBlocker(i, "title", f"same target for entries {entries}"))
    return result


def _draft(item: dict, i: int, result: PagePreview) -> str:
    allowed = {"kind", "title", "body", "related", "tags", "aliases", "stale_after", "status"}
    if item.keys() - allowed:
        result.blockers.append(PageBlocker(i, "page", "unsupported field for draft creation"))
    if item.get("status", "draft") != "draft":
        result.blockers.append(PageBlocker(i, "status", "only drafts can be planned"))
    for key in ("tags", "aliases"):
        values = item.get(key, [])
        if not isinstance(values, list) or not all(isinstance(s, str) for s in values):
            result.blockers.append(PageBlocker(i, key, "expected a list of strings"))
        elif key == "aliases":
            try:
                page_aliases(values)
            except ValueError:
                result.blockers.append(PageBlocker(i, key, "aliases must be single-line"))
    stale = item.get("stale_after", "")
    try:
        if not isinstance(stale, str):
            raise ValueError
        stale_after_field(stale)
    except ValueError:
        result.blockers.append(PageBlocker(i, "stale_after", "expected an ISO date or date-time"))
    body, title = item.get("body"), item.get("title")
    try:
        body = format_markdown_body(body if isinstance(body, str) else "",
                                    title.strip() if isinstance(title, str) else "")
    except ValueError as exc:
        result.blockers.append(PageBlocker(i, "body", str(exc)))
        body = body if isinstance(body, str) else ""
    try:
        reject_wikilinks(body)
    except ValueError:
        result.blockers.append(PageBlocker(i, "body", "use standard Markdown links"))
    return body


def _public_path(vault: Path, path: Path) -> None:
    """Reject private components and symlinks before reading any target."""
    parts = path.relative_to(vault).parts
    if not parts or parts[0].casefold() in ("personal", "_raw", "raw") or forbidden_name(path.name.casefold()):
        raise ValueError
    current = vault
    for part in parts:
        current /= part
        if part.startswith(".") or "\\" in part or current.is_symlink():
            raise ValueError


def preview_pages(vault: Path, pages: list[dict]) -> PagePreview:
    return inspect_pages(vault, pages)[0]


def inspect_pages(vault: Path, pages: list[dict]) -> tuple[PagePreview, dict[str, str]]:
    result = page_paths(vault, pages)
    drafts: dict[Path, str] = {}
    bodies = {}
    for i, (name, item) in enumerate(zip(result.paths, pages), 1):
        if not isinstance(item, dict):
            continue
        bodies[i] = _draft(item, i, result)
        if name:
            drafts[vault / name] = f"# {item['title'].strip()}\n\n{bodies[i]}\n\n## Related\n"

    files: dict[Path, bytes] = {}

    def target(path: Path) -> bool:
        _public_path(vault, path)
        if path in drafts:
            return False
        if path not in files:
            if not path.is_file():
                raise ValueError
            files[path] = path.read_bytes()
        return path.suffix.lower() == ".md" and is_capture(vault, path)

    for i, (name, item) in enumerate(zip(result.paths, pages), 1):
        if not isinstance(item, dict):
            continue
        src = vault / name if name else None
        related = item.get("related")
        evidence = False
        if isinstance(related, list):
            for n, raw in enumerate(related, 1):
                try:
                    if not isinstance(raw, str) or Path(raw).is_absolute():
                        raise ValueError
                    path = vault / raw
                    if path == src:
                        raise ValueError
                    capture = target(path)
                    if path not in drafts:
                        related_target(vault, raw, exclude=src)
                    evidence |= capture
                except (OSError, ValueError, RuntimeError):
                    result.blockers.append(PageBlocker(i, "related", f"invalid or unavailable target {n}"))
        if not evidence:
            result.blockers.append(PageBlocker(i, "related", "an existing capture is required"))

        body = bodies[i]
        entries, malformed = relations(body)
        for n in range(len(malformed)):
            result.blockers.append(PageBlocker(i, "relations", f"invalid relation {n + 1}"))
        if src is None:
            continue
        declared = {(path, fragment, uri) for _, _, path, fragment, uri in entries}
        for n, (_, raw, fragment, title) in enumerate(titled_targets(body, ANY_LINK_RE), 1):
            if local_reference(raw):
                result.blockers.append(PageBlocker(i, "body", f"link {n}: local file reference"))
                continue
            if EXTERNAL_SCHEME_RE.match(raw):
                continue
            uri = title if title.startswith("knowflake://") else ""
            relation = (raw, fragment, uri) in declared
            key = "relations" if relation else "body"
            try:
                path = resolve_link(vault, src, raw)
                capture = target(path)
                if relation and path not in drafts and node_name(vault, path) is None:
                    raise ValueError
            except (OSError, ValueError, RuntimeError):
                result.blockers.append(PageBlocker(i, key, f"link {n}: invalid or unavailable target"))
                continue
            if uri:
                # Validated and bound like a single-page write: by identity, never by the path (D8).
                try:
                    bound = stored_passage(vault, uri)[0].resolve()
                    target(bound)
                except (KnowflakeError, OSError, ValueError):
                    result.blockers.append(PageBlocker(i, key, f"link {n}: unresolvable citation identity"))
                    continue
                if path.resolve() != bound and capture:
                    result.blockers.append(PageBlocker(i, key, f"link {n}: path names another capture"))
                continue
            if fragment:
                anchor = "" if fragment == EMPTY_FRAGMENT else unquote(fragment)
                text = drafts[path] if path in drafts else files[path].decode("utf-8", errors="replace")
                try:
                    unique_section(text, anchor, "", capture=capture)
                except ValueError:
                    result.blockers.append(PageBlocker(i, key, f"link {n}: missing or ambiguous anchor"))

    hashes = {}
    if not result.blockers:
        hashes = {p.relative_to(vault).as_posix(): hashlib.sha256(data).hexdigest() for p, data in files.items()}
        result.requires = sorted(hashes)
        # All listed destinations are vacant. Any occupied target invalidates the preview.
        binding = json.dumps([pages, result.paths, hashes], sort_keys=True, separators=(",", ":"))
        result.digest = hashlib.sha256(binding.encode()).hexdigest()
    return result, hashes
