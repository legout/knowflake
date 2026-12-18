"""Typed relations and read-only graph queries over the Markdown bundle (spec 0006 B3).

Edges are rebuilt from Markdown on every call; nothing is stored in index.db, so the
answers never depend on the search index.
"""

from __future__ import annotations

import os
import re
import sys
import urllib.parse
from collections import deque
from pathlib import Path
from typing import NamedTuple

from .common import (
    EMPTY_FRAGMENT,
    _mask_fenced_code,
    heading_anchor,
    is_personal,
    md_citation_links,
    note_files,
    replaced_captures,
    resolve_link,
    source_sections,
    strip_superseded_footer,
)
from .maintenance import (
    bound_capture,
    citation_target,
    is_capture,
    resolve_citation,
    successor_map,
)

RELATION_TYPES = ("defined_by", "derived_from", "depends_on", "applies_to", "contradicts", "related_to")
DEPENDENCY = {"defined_by", "derived_from", "depends_on", "cites"}  # source -> what it rests on
NAVIGATION = {"applies_to", "related_to", "link"}
RELATION_LINE = re.compile(r"^- (?P<type>[a-z_]+): (?P<link>\[(?:\\.|[^\\\]])+\]\([^)]+\))\s*$")
# Sections the CLI generates; their links carry their own meaning.
GENERATED = {"related": "link", "sources": "cites", "supersedes": None, "original": None, "previous capture": None}


def sections(text: str) -> list[tuple[str, str]]:
    """(lowercased level-2 heading or '', text) outside fenced code; the frontmatter and the
    generated `Superseded by` footer (history, read through successor_map) are skipped."""
    front = re.match(r"^---\s*\n.*?\n---\s*\n?", text, re.S)
    masked, _ = _mask_fenced_code(strip_superseded_footer(text[front.end():] if front else text))
    out: list[tuple[str, list[str]]] = [("", [])]
    for visible in masked:
        heading = re.match(r"^## +(.+?)\s*#*\s*$", visible)
        if heading:
            out.append((heading.group(1).strip().lower(), []))
        else:
            out[-1][1].append(visible)  # Masked line: links inside code never count.
    return [(name, "\n".join(lines)) for name, lines in out]


def relations(text: str) -> tuple[list[tuple[str, str, str, str, str]], list[str]]:
    """((type, label, path, fragment, bound URI or '') entries, malformed lines) of the
    `## Relations` section."""
    entries, malformed = [], []
    for name, body in sections(text):
        if name != "relations":
            continue
        for line in body.splitlines():
            if not line.strip():
                continue
            match = RELATION_LINE.match(line.strip())
            links = md_citation_links(match.group("link")) if match else []
            if not match or match.group("type") not in RELATION_TYPES or len(links) != 1:
                malformed.append(line.strip())
                continue
            entries.append((match.group("type"), *links[0]))
    return entries, malformed


def relation_problems(vault: Path, src: Path, text: str) -> list[str]:
    """Messages for unknown types, malformed lines and targets outside the allowed set."""
    entries, malformed = relations(text)
    problems = [f"`{line}`: use `- <type>: [Title](path.md)` with a type of {', '.join(RELATION_TYPES)}"
                for line in malformed]
    for kind, label, path, fragment, uri in entries:
        if uri:
            continue  # Its identity, not its path, is the target: checked as evidence (D8).
        target = node_target(vault, src, path)  # The same eligibility the graph uses.
        if target is None:
            problems.append(f"{kind}: [{label}]({path}) must point to a note, page or capture in the "
                            "bundle, not an index, the log, the schema or personal/")
            continue
        try:
            if resolve_citation(vault, src, path, fragment) is None and fragment:
                page_anchor(vault, target, fragment)
        except ValueError as exc:
            problems.append(f"{kind}: [{label}]({path}#{fragment.replace(EMPTY_FRAGMENT, '')}): {exc}")
    return problems


def page_anchor(vault: Path, target: str, fragment: str) -> None:
    """A fragment on a note or page must name exactly one of its headings."""
    anchor = "" if fragment == EMPTY_FRAGMENT else urllib.parse.unquote(fragment)  # Like capture anchors.
    text = (vault / target).read_text(encoding="utf-8", errors="replace")
    count = [heading_anchor(h) for h, _ in source_sections(text)].count(anchor) if anchor else 0
    if count != 1:
        what = "is empty" if not anchor else "is missing" if not count else f"occurs {count} times"
        raise ValueError(f"anchor #{anchor} {what} in {target}; name a unique heading")


def rel(vault: Path, path: Path) -> str:
    return path.relative_to(vault).as_posix()


def node_target(vault: Path, src: Path, path: str) -> str | None:
    """Bundle-relative target of a link when it is a graph node: a note, page or capture."""
    return node_name(vault, resolve_link(vault, src, path).resolve())


def node_name(vault: Path, target: Path) -> str | None:
    if (not target.is_relative_to(vault) or not target.is_file() or target.suffix.lower() != ".md"
            or target.name in ("index.md", "log.md", "schema.md") or is_personal(vault, target)):
        return None
    return rel(vault, target)


def page_edges(vault: Path, path: Path, text: str) -> set[tuple[str, str, str, str]]:
    """Outgoing links of one page, without reading unrelated pages."""
    src = rel(vault, path)
    found: set[tuple[str, str, str, str]] = set()
    for kind, _, link, fragment, uri in relations(text)[0]:
        if uri:
            # Bound to the capture its identity names; an unresolvable one is no edge (D8).
            bound = bound_capture(vault, uri)
            target = node_name(vault, bound) if bound is not None else None
            if target:
                found.add((src, kind, target, uri))
            continue
        target = node_target(vault, path, link)
        if target:  # An anchor never adds a second, `cites` edge.
            found.add((src, kind, target, fragment.replace(EMPTY_FRAGMENT, "")))
    for name, body in sections(text):
        if name == "relations":
            continue
        generated = GENERATED.get(name, "body")
        if generated is None:
            continue
        for _, link, fragment, uri in md_citation_links(body):
            if uri:
                # A bound link rests on the capture its identity names, wherever its path points (D8);
                # an unresolvable identity is no edge at all, never the file behind the path.
                bound = bound_capture(vault, uri)
                bound_node = node_name(vault, bound) if bound is not None else None
                kind = "cites" if generated == "body" else generated
                if bound_node:
                    found.add((src, kind, bound_node, uri if kind == "cites" else ""))
                continue
            target = node_target(vault, path, link)
            if not target:
                continue
            if generated == "body":
                kind = "cites" if citation_target(vault, path, link, fragment) else "link"
            else:
                kind = generated
            found.add((src, kind, target, fragment.replace(EMPTY_FRAGMENT, "") if kind == "cites" else ""))
    return found


def bound_uris(text: str) -> list[str]:
    """knowflake:// identities bound by evidence links (body or `## Sources`) in a page's own text,
    as written (D8). Typed relations keep theirs in `Document.relations`."""
    return sorted({uri for name, body in sections(text)
                   if name != "relations" and GENERATED.get(name, "body") in ("body", "cites")
                   for *_, uri in md_citation_links(body) if uri})


def edges(vault: Path) -> list[tuple[str, str, str, str]]:
    """(source, kind, target, anchor) for every edge in the bundle, sorted.

    kind is a relation type, `cites` (an evidence anchor in the text or an internal
    `## Sources` link), `link` (any other link, `## Related`) or `supersedes` (newer -> older).
    Captures quote their source, so only their version chain counts.
    """
    vault = vault.resolve()
    found: set[tuple[str, str, str, str]] = set()
    for path in note_files(vault):
        if is_personal(vault, path) or is_capture(vault, path):
            continue
        found.update(page_edges(vault, path, path.read_text(encoding="utf-8", errors="replace")))
    for old, new in successor_map(vault).items():
        old_path, new_path = Path(old), Path(new)
        if (old_path.is_relative_to(vault) and new_path.is_relative_to(vault)
                and not is_personal(vault, old_path) and not is_personal(vault, new_path)):
            found.add((rel(vault, new_path), "supersedes", rel(vault, old_path), ""))
    # Local only: a repair's twin replaces its legacy capture, never the other way round.
    found.update((twin, "supersedes", legacy, "") for legacy, twin in replaced_captures(vault).items())
    return sorted(found)


def impact(vault: Path, start: str) -> dict[str, list[tuple[str, str, str]]]:
    """Files to recheck when `start` changes, each with its shortest reasoning path.

    From every reached file the walk follows, backwards, the files that rest on it
    (DEPENDENCY edges) and, forwards, the older versions it supersedes. Older versions are
    stations, not results; navigation and conflict edges are never followed.
    Path steps: (from, kind, to) with `to` resting on `from`, or `from` superseding `to`.
    """
    users: dict[str, list[tuple[str, str]]] = {}
    older: dict[str, list[str]] = {}
    for src, kind, dst, _ in edges(vault):
        if kind in DEPENDENCY:
            users.setdefault(dst, []).append((kind, src))
        elif kind == "supersedes":
            older.setdefault(src, []).append(dst)
    targets: dict[str, list[tuple[str, str, str]]] = {}
    visited = {start}
    queue: deque[tuple[str, list[tuple[str, str, str]]]] = deque([(start, [])])
    while queue:
        node, path = queue.popleft()
        for kind, user in sorted(set(users.get(node, []))):
            step = path + [(node, kind, user)]
            if user != start and user not in targets:
                targets[user] = step
            if user not in visited:
                visited.add(user)
                queue.append((user, step))
        for previous in sorted(set(older.get(node, []))):
            if previous not in visited:
                visited.add(previous)
                queue.append((previous, path + [(node, "supersedes", previous)]))
    return targets


def shortest_path(vault: Path, start: str, goal: str) -> list[tuple[str, str, str, bool]] | None:
    """Steps (from, kind, to, forward) over all edges in either direction, or None."""
    adjacent: dict[str, list[tuple[str, str, bool]]] = {}
    for src, kind, dst, _ in edges(vault):
        adjacent.setdefault(src, []).append((kind, dst, True))
        adjacent.setdefault(dst, []).append((kind, src, False))
    previous: dict[str, tuple[str, str, bool]] = {}
    seen, queue = {start}, deque([start])
    while queue:
        node = queue.popleft()
        if node == goal:
            steps = []
            while node != start:
                before, kind, forward = previous[node]
                steps.append((before, kind, node, forward))
                node = before
            return steps[::-1]
        for kind, other, forward in sorted(set(adjacent.get(node, []))):
            if other not in seen:
                seen.add(other)
                previous[other] = (node, kind, forward)
                queue.append(other)
    return None


def graph_node(vault: Path, raw: str) -> str:
    """A bundle-relative graph node from a path as `search` prints it, or relative to the bundle."""
    given = Path(raw).expanduser()
    for candidate in (given,) if given.is_absolute() else (vault / given, Path.cwd() / given):
        node = node_target(vault, vault / "x.md", os.path.relpath(candidate.resolve(), vault))
        if node:
            return node
    raise ValueError(f"not a note, page or capture in the bundle: {raw}")


class Edge(NamedTuple):
    source: str
    kind: str
    target: str
    anchor: str


class Contradiction(NamedTuple):
    source: str
    target: str
    anchor: str
    evidence: dict[str, list[str]]


def neighbors(vault: Path, node: str) -> list[Edge]:
    return [Edge(src, kind, dst, anchor) for src, kind, dst, anchor in edges(vault)
            if node in (src, dst)]


def contradictions(vault: Path, node: str | None = None) -> list[Contradiction]:
    all_edges = edges(vault)
    evidence: dict[str, set[str]] = {}
    for src, kind, dst, anchor in all_edges:
        if kind in DEPENDENCY and anchor:
            # A bound identity is reported bare so it resolves; a legacy anchor as path#heading.
            evidence.setdefault(src, set()).add(anchor if anchor.startswith("knowflake://") else f"{dst}#{anchor}")
    return [
        Contradiction(src, dst, anchor, {side: sorted(evidence.get(side, set())) for side in (src, dst)})
        for src, kind, dst, anchor in all_edges
        if kind == "contradicts" and (node is None or node in (src, dst))
    ]


def render(path: list[tuple[str, str, str]]) -> str:
    """`a <-cites- b` for a file resting on another, `a -supersedes-> b` for a version step."""
    text = path[0][0] if path else ""
    for _, kind, to in path:
        text += f" -{kind}-> {to}" if kind == "supersedes" else f" <-{kind}- {to}"
    return text


def cmd_graph(vault: Path, action: str, paths: list[str]) -> int:
    vault = vault.resolve()
    wanted = {"neighbors": (1, 1), "path": (2, 2), "impact": (1, 1), "contradictions": (0, 1)}[action]
    if not wanted[0] <= len(paths) <= wanted[1]:
        sys.exit(f"[knowflake] graph {action} takes {wanted[0] if wanted[0] == wanted[1] else '0 or 1'} path(s)")
    try:
        nodes = [graph_node(vault, raw) for raw in paths]
    except ValueError as exc:
        sys.exit(f"[knowflake] graph: {exc}")
    if action == "impact":
        targets = impact(vault, nodes[0])
        print(f"[knowflake] impact of {nodes[0]}: {len(targets)} file(s) to recheck "
              "(evidence, definitions, derivations, dependencies and older versions; not navigation)")
        for target, path in targets.items():
            print(f"{target}\n    {render(path)}")
        return 0
    if action == "path":
        steps = shortest_path(vault, nodes[0], nodes[1])
        if steps is None:
            print(f"[knowflake] no path from {nodes[0]} to {nodes[1]}")
            return 1
        text = nodes[0]
        for _, kind, to, forward in steps:
            text += f" -{kind}-> {to}" if forward else f" <-{kind}- {to}"
        print(text)
        return 0
    if action == "neighbors":
        node = nodes[0]
        adjacent = neighbors(vault, node)
        groups = (("rests on", lambda k: k in DEPENDENCY, True), ("used by", lambda k: k in DEPENDENCY, False),
                  ("navigation", lambda k: k in NAVIGATION, None), ("conflicts", lambda k: k == "contradicts", None),
                  ("supersedes", lambda k: k == "supersedes", True),
                  ("superseded by", lambda k: k == "supersedes", False))
        print(f"[knowflake] neighbors of {node}")
        for title, matches, outgoing in groups:
            lines = sorted({f"{dst if src == node else src}  ({kind}{' #' + anchor if anchor else ''})"
                            for src, kind, dst, anchor in adjacent if matches(kind)
                            and (outgoing is None or (src == node) == outgoing)})
            if lines:
                print(f"  {title}:")
                print("\n".join(f"    {line}" for line in lines))
        return 0
    conflicts = contradictions(vault, nodes[0] if nodes else None)
    print(f"[knowflake] {len(conflicts)} declared contradiction(s)")
    for src, dst, anchor, evidence in conflicts:
        print(f"{src} contradicts {dst}{'#' + anchor if anchor else ''}")
        for side in (src, dst):
            print(f"    {side} rests on: {', '.join(evidence[side]) or 'no evidence anchor'}")
    return 0
