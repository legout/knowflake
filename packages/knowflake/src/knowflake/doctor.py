"""Read-only technical diagnosis. Never fetch originals or infer source identity."""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from .common import (
    OPEN_PAGES,
    _capture_fields,
    _frontmatter_fields,
    damaged_repairs,
    db_path,
    markdown_outside_code,
    md_citation_links,
    md_link_targets,
    note_files,
    note_kind,
    previous_capture_link,
    repair_jobs,
    replaced_captures,
    resolve_link,
)
from .index import index_catalog, index_rows
from .maintenance import (
    ANY_LINK_RE,
    bound_capture,
    fts_drift,
    index_drift,
    local_reference,
)
from .page_jobs import page_action
from .write import evidence_set


def local_address(value: str) -> bool:
    return local_reference(value) or value.startswith("/")


def local_sources(text: str) -> set[str]:
    """Generated frontmatter, direct links and autolinks, not quoted code."""
    _, resources = evidence_set(text)
    header = re.match(r"^---\s*\n(.*?)\n---\s*\n?", text, re.DOTALL)
    if header:
        fields = _frontmatter_fields(header.group(1).splitlines())
        resources.update(fields.get(k, "") for k in ("source", "source_uri", "original_uri", "source_address"))
        text = text[header.end():]
    body = markdown_outside_code(text)
    # source_link escapes spaces and '>' only in the rendered link, not in the chain key.
    rendered = {v.replace(" ", "%20").replace(">", "%3E") for v in resources}
    links = {m.group("destination").strip("<>") for m in ANY_LINK_RE.finditer(body)
             if local_reference(m.group("destination"))}
    links.update(re.findall(r"<(file:/[^>]+)>", body, re.IGNORECASE))
    links.update(re.findall(r"(?:^|\s)(file:/[^\s>]+)", body, re.IGNORECASE | re.MULTILINE))
    return {v for v in resources if local_address(v)} | (links - rendered)


def chain_order(vault: Path, paths: list[Path]) -> list[Path] | None:
    """All versions oldest first along one path, or None for a fork, gap or cycle."""
    previous = {}
    for path in paths:
        link = previous_capture_link(path.read_text(encoding="utf-8", errors="replace"))
        if link:
            previous[path] = resolve_link(vault, path, link)
    heads = set(paths) - set(previous.values())
    if len(heads) != 1:
        return None
    order, current = [], heads.pop()
    while current not in order:
        order.append(current)
        if current not in previous:
            return order[::-1] if set(order) == set(paths) else None
        current = previous[current]
    return None


def legacy_chains(vault: Path, rows: list[dict]) -> dict[str, list[Path]]:
    """Local address -> captures without a source ID that share it (spec 0008 Altkette)."""
    chains = defaultdict(list)
    for row in rows:
        path = vault / row["path"]
        if (note_kind(row) == "capture" and not _capture_fields(path).get("source_id")
                and local_address(row["source_uri"])):
            chains[row["source_uri"]].append(path)
    return chains


class Diagnostic(NamedTuple):
    kind: str
    path: str | None
    message: str

    @property
    def job_id(self) -> str | None:
        return Path(self.path).stem if self.kind == "pages" and self.path else None

    def __str__(self) -> str:
        return f"{self.path}: {self.message}" if self.path else self.message


class Diagnosis(NamedTuple):
    actions: list[Diagnostic]
    hints: list[Diagnostic]


def doctor_findings(vault: Path) -> Diagnosis:
    """Return required actions and advisory host checks, never source values."""
    vault = vault.resolve()
    action = page_action(vault)
    if action is not None:
        job_id, message = action
        path = (OPEN_PAGES / f"{job_id}.json").as_posix() if job_id else None
        return Diagnosis([Diagnostic("pages", path, f"Bestand unvollständig: {message}")], [])
    files = note_files(vault, personal=False)
    log = vault / "log.md"
    if any(p.is_symlink() for p in [*files, log, db_path(vault)]):
        raise ValueError("review symlinks before diagnosis")
    catalog = index_catalog(vault, files)
    if any(d.is_symlink() or (d / "index.md").is_symlink() for d in catalog):
        raise ValueError("review index symlinks before diagnosis")
    # Navigation leaves out legacy captures a completed repair replaced; search still indexes them.
    rows = [row for group in catalog.values() for row in group]
    actions, hints = [], []
    if index_drift(vault, catalog) or fts_drift(vault, index_rows(vault, files)):
        actions.append(Diagnostic("index", None,
            "index: missing, outdated or unreadable index; request an authorized rebuild from Markdown"))
    damaged = {job["id"] for job in damaged_repairs(vault)}
    for job in repair_jobs(vault):
        if job["id"] in damaged:
            actions.append(Diagnostic("pair_changed", job['record'].relative_to(vault).as_posix(),
                "a recorded pair no longer matches its captures; "
                           "legacy captures stay visible until the owner restores them"))
        elif job["state"] == "damaged":
            actions.append(Diagnostic("damaged", job['record'].relative_to(vault).as_posix(),
                "unreadable repair record; ask the owner, never guess"))
        elif job["state"] != "complete":
            actions.append(Diagnostic("interrupted", job['record'].relative_to(vault).as_posix(),
                "interrupted repair; rerun `repair --mapping` "
                           "with the same mapping and --apply"))

    replaced = replaced_captures(vault)  # Completed pairs are no new finding.
    chains = {address: paths for address, paths in legacy_chains(vault, rows).items()
              if any(p.relative_to(vault).as_posix() not in replaced for p in paths)}
    portable = defaultdict(list)
    sources = {}
    usages = {}
    pages = []
    for row in rows:
        path = vault / row["path"]
        kind = note_kind(row)
        if kind == "capture":
            fields = _capture_fields(path)
            address, identity = row["source_uri"], fields.get("source_id")
            sources[path] = ("id", identity) if identity else ("uri", address or path)
            if not identity and local_address(address):
                pass  # A legacy chain member, see legacy_chains.
            elif local_address(fields.get("original_uri", "")) or local_address(address):
                actions.append(Diagnostic("local_original", row['path'],
                    "local original outside a legacy chain; ask owner for manual review"))
            if identity:
                for key in ("original_sha256", "content_sha256"):
                    if row[key]:
                        portable[key, row[key]].append(row["path"])
        else:
            usages[path] = local_sources(path.read_text(encoding="utf-8", errors="replace"))
            if kind == "page":
                pages.append((path, row["body"]))

    for paths in chains.values():
        if chain_order(vault, paths) is None:
            actions.append(Diagnostic("order", paths[0].relative_to(vault).as_posix(),
                "unclear version order; ask owner to resolve the chain"))
        for path in paths:
            fields = _capture_fields(path)
            candidates = {p for key in ("original_sha256", "content_sha256")
                          for p in portable.get((key, fields.get(key)), [])}
            actions.append(Diagnostic("legacy", path.relative_to(vault).as_posix(),
                "legacy capture; plan a repair dry run"))
            for candidate in sorted(candidates):
                hints.append(Diagnostic("candidate", candidate,
                    f"portable candidate only for {path.relative_to(vault)}; confirm identity"))

    if log.is_file():
        text = log.read_text(encoding="utf-8", errors="replace")
        entry = re.compile(r"^\* \*\*Source capture\*\*: .*? from (.+)$", re.MULTILINE)
        usages[log] = {v for v in entry.findall(text) if local_address(v)}
        usages[log].update(local_sources(entry.sub("", text)))
    linked = set()
    for page, body in pages:
        # A bound knowflake:// title is passage evidence for the capture it names (D8).
        # An unresolvable identity contributes nothing: no substituted file, no anchor (D7).
        targets = [(bound_capture(vault, uri), uri) if uri else (resolve_link(vault, page, target), fragment)
                   for _, target, fragment, uri in md_citation_links(body)]
        links = [(p, anchor) for p, anchor in targets if p in sources]
        linked.update(sources[p] for p, _ in links)
        if links and not any(anchor for _, anchor in links):
            hints.append(Diagnostic("page_only", page.relative_to(vault).as_posix(),
                "page-level capture links only; host should review evidence anchors"))
    for path, values in usages.items():
        if values & chains.keys():
            actions.append(Diagnostic("local", path.relative_to(vault).as_posix(),
                "local source; plan a repair dry run"))
        if values - chains.keys():
            actions.append(Diagnostic("unmatched", path.relative_to(vault).as_posix(),
                "unmatched local source; ask owner for manual revision"))
        ambiguous = [chains[v] for v in values & chains.keys() if len(chains[v]) > 1]
        if path != log and ambiguous:
            text = path.read_text(encoding="utf-8", errors="replace")
            targets = {resolve_link(vault, path, t) for _, t, _ in md_link_targets(text)}
            if any(len(targets.intersection(versions)) != 1 for versions in ambiguous):
                actions.append(Diagnostic("ambiguous", path.relative_to(vault).as_posix(),
                    "multiple versions; confirm the cited version with the owner"))
    missing = len(set(sources.values()) - linked)
    if missing:
        hints.append(Diagnostic("integration", None,
            f"{missing} source(s) without maintained page links; host should check integration "
                     "and propose a separate rebuild for systematic gaps"))
    return Diagnosis(actions, hints)


def cmd_doctor(vault: Path) -> int:
    try:
        actions, hints = doctor_findings(vault)
    except (OSError, ValueError, RuntimeError):
        sys.exit("[knowflake] doctor: cannot inspect bundle safely; check permissions, symlinks and file formats")
    print(f"[knowflake] doctor: {len(actions)} action(s), {len(hints)} hint(s)")
    for action in actions:
        print(f"    action: {action}")
    for hint in hints:
        print(f"    hint: {hint}")
    return int(bool(actions))
