"""Markdown catalog and FTS5 indexing, search, and evaluation."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shlex
import sqlite3
import sys
import tempfile
from collections.abc import Callable
from contextlib import closing, suppress
from dataclasses import dataclass, field
from pathlib import Path

from .common import (
    FTS_COLUMNS,
    INDEX_END,
    INDEX_START,
    PAGE_FOLDERS,
    PASSAGE_COLUMNS,
    TARGETS_DDL,
    TRIGRAM_DDL,
    KnowflakeError,
    StructuredCapture,
    _mask_fenced_code,
    actor_kinds,
    atomic_write_text,
    bundle_id,
    capture_warnings,
    connect,
    db_path,
    file_sha256,
    fts_layout,
    has_trigram,
    is_personal,
    markdown_link,
    note_files,
    note_kind,
    parse_instant,
    parse_note,
    passage_entries,
    passage_layout,
    replaced_captures,
    require_complete,
    source_info,
    source_preferences,
    source_records,
    structured_capture,
    table_limits,
)

PASSAGE_INSERT = ("INSERT INTO passages(rowid, path, anchor, kind, status, heading, body, aliases) "
                  "VALUES(?, ?, ?, ?, ?, ?, ?, ?)")
TRIGRAM_INSERT = "INSERT INTO passages_trigram(rowid, heading, body, aliases) VALUES(?, ?, ?, ?)"
# Bound parameters only; the statements below are complete literals.
PASSAGE_SEARCH = (
    "SELECT p.rowid, p.path, p.anchor, p.kind, p.heading, snippet(passages, 5, '>>', '<<', '…', 16)"
    " FROM passages p WHERE passages MATCH ? AND (? OR p.status NOT IN ('deprecated', 'replaced'))"
    " AND (? OR p.path NOT LIKE 'personal/%') ORDER BY rank")
PASSAGE_EXISTS = (
    "SELECT 1 FROM passages p WHERE passages MATCH ? AND (? OR p.status NOT IN ('deprecated', 'replaced'))"
    " AND (? OR p.path NOT LIKE 'personal/%') LIMIT 1")
TRIGRAM_SEARCH = (
    "SELECT p.rowid, p.path, p.anchor, p.kind, p.heading, snippet(passages_trigram, 1, '>>', '<<', '…', 16)"
    " FROM passages_trigram JOIN passages p ON p.rowid = passages_trigram.rowid"
    " WHERE passages_trigram MATCH ? AND (? OR p.status NOT IN ('deprecated', 'replaced'))"
    " AND (? OR p.path NOT LIKE 'personal/%') ORDER BY passages_trigram.rank")

def index_catalog(vault: Path, files: list[Path] | None = None) -> dict[Path, list[dict]]:
    """Group knowledge notes by the directory whose generated index lists them.

    personal/ is owner territory: its notes are searchable on request but get no
    generated navigation, so the CLI never writes there.
    """
    catalog = {vault: [], **{vault / name: [] for name in ("notes", "sources", *PAGE_FOLDERS.values())}}
    # A legacy capture a repair replaced leaves navigation, and so may its whole day folder.
    replaced = replaced_captures(vault)
    for note in files if files is not None else note_files(vault):
        if is_personal(vault, note) or note.relative_to(vault).as_posix() in replaced:
            continue
        catalog.setdefault(note.parent, []).append(parse_note(note, vault))
        directory = note.parent
        while directory != vault:
            directory = directory.parent
            catalog.setdefault(directory, [])
    return dict(sorted(catalog.items(), key=lambda item:
                       (len(item[0].relative_to(vault).parts), item[0].as_posix())))

def replaced_only_indexes(vault: Path, catalog: dict[Path, list[dict]]) -> list[Path]:
    """Folders that left navigation because a repair replaced all their captures but still have a
    generated index. A rebuild empties its generated block and keeps its human text; no parent
    links it, and a team checkout without the private record has none of them."""
    folders = {(vault / rel).parent for rel in replaced_captures(vault)}
    return sorted(d for d in folders if d not in catalog and (d / "index.md").is_file()
                  and not (d / "index.md").is_symlink())

def index_rows(vault: Path, files: list[Path] | None = None) -> list[dict]:
    """Every searchable note, personal ones included; search filters them by default.

    A legacy capture a repair replaced stays searchable with status `replaced`, so default
    searches hide it like a deprecated note and `--all` shows it."""
    replaced = replaced_captures(vault)
    rows = [parse_note(note, vault) for note in (note_files(vault) if files is None else files)]
    for row in rows:
        if row["path"] in replaced:
            row["status"] = "replaced"
    return rows

def fts_query(query: str, raw: bool) -> str:
    """Plain terms become quoted phrases joined by OR, so punctuation never breaks a search."""
    if raw:
        return query
    terms = [term for term in query.split() if re.search(r"\w", term)]
    return " OR ".join('"' + term.replace('"', '""') + '"' for term in terms) or '""'

def source_overview(vault: Path, index: Path) -> list[str]:
    """B8: navigation to every capture of a source in its directory index; not a search hit or citation."""
    record = index.parent / "source.json"
    if record not in source_records(vault):
        return []
    try:
        info = source_info(vault, record)
    except KnowflakeError as exc:
        return ["## Source", "", f"_The source record cannot be read ({exc.code})._", ""]
    preferred = next((c for c in info.captures if c.preferred), None)
    lines = ["## Source", "", f"- Title: {info.title}", f"- Source ID: `{info.source_id}`"]
    lines += [f"- Address: <{a['address']}>{'' if a.get('current') else ' (former)'}"
              for a in info.addresses if isinstance(a.get("address"), str)]
    lines.append(f"- Preferred capture: `{info.preferred_capture_id}`" + ("" if preferred else " (not found)")
                 if info.preferred_capture_id else "- Preferred capture: none; every capture is searchable")
    lines += ["", "## Captures", ""]
    for c in info.captures:
        label = " · ".join(filter(None, (c.edition and f"edition {c.edition}", c.captured_at, c.scope,
                                         "preferred" if c.preferred else "not preferred")))
        lines.append(f"- {markdown_link(index, vault / c.path, c.title or c.capture_id)} — {label}")
        lines += [f"  - Warning: {w}" for w in c.warnings]
    if not info.captures:
        lines.append("_No captures yet._")
    return [*lines, ""]


def refresh_source_overview(vault: Path, source_dir: Path) -> None:
    """Rewrite one source's generated overview after its record changed, without a full rebuild."""
    index = source_dir / "index.md"
    text = render_index(vault, source_dir, index_catalog(vault))
    if not index.exists() or index.read_text(encoding="utf-8", errors="replace") != text:
        atomic_write_text(index, text)


def index_block(vault: Path, directory: Path, catalog: dict[Path, list[dict]]) -> str:
    index = directory / "index.md"
    notes = catalog[directory]
    children = [path for path in catalog if path.parent == directory]
    lines = [INDEX_START, *source_overview(vault, index), "## Documents", ""]
    special = [f"- {markdown_link(index, vault / 'schema.md', 'Wiki schema')}"] if directory == vault else []
    if notes or special:
        lines.extend(special)
        for meta in notes:
            kind = f" — `{meta['type']}`" if meta["type"] else ""
            lines.append(f"- {markdown_link(index, vault / meta['path'], meta['title'])}{kind}")
    else:
        lines.append("_No documents yet._")
    lines.extend(("", "## Folders", ""))
    if children:
        for child in children:
            lines.append(f"- {markdown_link(index, child / 'index.md', child.name + '/')}")
    else:
        lines.append("_No subfolders._")
    lines.append(INDEX_END)
    return "\n".join(lines)

def render_index(vault: Path, directory: Path, catalog: dict[Path, list[dict]]) -> str:
    path = directory / "index.md"
    title = f"{vault.name} — Knowledge Index" if directory == vault else f"{directory.name} — Index"
    existing = path.read_text(encoding="utf-8", errors="replace") if path.exists() else f"# {title}\n"
    existing = existing.replace("\r\n", "\n").replace("\r", "\n")
    block = index_block(vault, directory, catalog)
    lines = existing.splitlines(keepends=True)
    visible, _ = _mask_fenced_code(existing)
    ranges = []
    start = None
    for i, line in enumerate(visible):
        marker = line.strip()
        if marker == INDEX_START and start is None:
            start = i
        elif marker == INDEX_END and start is not None:
            ranges.append((start, i))
            start = None
    if len(ranges) == 1:
        start, end = ranges[0]
        return "".join(lines[:start]) + block + "\n" + "".join(lines[end + 1:])
    remove = {i for first, last in ranges for i in range(first, last + 1)}
    remove.update(i for i, line in enumerate(visible) if line.strip() in {INDEX_START, INDEX_END})
    existing = "".join(line for i, line in enumerate(lines) if i not in remove)
    return existing.rstrip() + "\n\n" + block + "\n"

@dataclass(frozen=True)
class IndexReport:
    files: int
    directories: int
    untyped: list[str]
    unusable: list[str] = field(default_factory=list)  # "path: code" of unattestable structured captures


def rebuild_index(vault: Path, *, before_navigation_write: Callable[[Path, str], None] | None = None) -> IndexReport:
    """Rebuild within the caller's existing write lock."""
    catalog = index_catalog(vault)
    rows = sorted(index_rows(vault), key=lambda row: Path(row["path"]))
    untyped = [r["path"] for r in rows if not r["type"] and not r["path"].startswith("personal/")]
    indexes = [(directory / "index.md", render_index(vault, directory, catalog))
               for directory in catalog]
    # Rendered with an empty entry of its own, so the parents' folder lists stay without it.
    indexes += [(directory / "index.md", render_index(vault, directory, {**catalog, directory: []}))
                for directory in replaced_only_indexes(vault, catalog)]
    for path, text in indexes:
        if not path.exists() or path.read_text(encoding="utf-8", errors="replace") != text:
            if before_navigation_write:
                before_navigation_write(path, text)
            atomic_write_text(path, text)

    unusable: list[str] = []
    fd, temp_name = tempfile.mkstemp(prefix=".index.db.", suffix=".tmp", dir=vault)
    os.close(fd)
    temp_db = Path(temp_name)
    try:
        con = connect(vault, temp_db)
        try:
            trigram = has_trigram(con)
            with con:
                for row in rows:
                    con.execute(
                        f"INSERT INTO notes({', '.join(FTS_COLUMNS)}) VALUES({', '.join('?' * len(FTS_COLUMNS))})",
                        tuple(row[key] for key in FTS_COLUMNS),
                    )
                if trigram:
                    con.execute(TRIGRAM_DDL)
                con.execute(TARGETS_DDL)
                for rowid, (passage, target) in enumerate(passage_entries(vault, rows, unusable), 1):
                    con.execute(PASSAGE_INSERT, (rowid, *passage))
                    con.execute("INSERT INTO passage_targets VALUES(?, ?, ?, ?)", (rowid, *target))
                    if trigram:  # Same rowid, so a fallback hit maps back to its passage.
                        con.execute(TRIGRAM_INSERT, (rowid, *passage[-3:]))  # heading, body, aliases
        finally:
            con.close()
        os.replace(temp_db, db_path(vault))
    finally:
        temp_db.unlink(missing_ok=True)
    return IndexReport(len(rows), len(indexes), untyped, unusable)


def print_index(vault: Path, report: IndexReport) -> int:
    untyped = report.untyped
    print(f"[knowflake] indexed {report.files} Markdown files in {report.directories} directory indexes + FTS")
    print(f"[knowflake] FTS: {db_path(vault)}")
    if untyped:
        print(f"[knowflake] OKF WARNING: {len(untyped)} file(s) without 'type' (required by OKF):")
        for p in untyped[:10]:
            print(f"    {p}")
    if report.unusable:
        print(f"[knowflake] {len(report.unusable)} structured capture(s) not searchable; their binding "
              "or format cannot be attested:")
        for p in report.unusable[:10]:
            print(f"    {p}")
    return 0

def cmd_index(vault: Path) -> int:
    """Console operations already holding the lock (repair and retract)."""
    vault = vault.resolve()
    return print_index(vault, rebuild_index(vault))


def ranked_rows(con: sqlite3.Connection, query: str, limit: int, show_all: bool,
                personal: bool = False) -> list[tuple]:
    # One ranking/filter path for interactive search and evaluation; all values are bound.
    return con.execute(
        "SELECT path, title, type, tags, status, stale_after, verified,"
        " snippet(notes, 7, '>>', '<<', '…', 12)"
        " FROM notes WHERE notes MATCH ? AND (? OR status NOT IN ('deprecated', 'replaced'))"
        " AND (? OR path NOT LIKE 'personal/%') ORDER BY rank LIMIT ?",
        (query, show_all, personal, limit),
    ).fetchall()

def grep_hint(vault: Path, query: str) -> str:
    # Literal match (-F); rg matches globs against root-prefixed paths, hence the leading **/.
    return f"rg -i -F --glob '!**/personal/**' -- {shlex.quote(query)} {shlex.quote(str(vault))}"

def search_error(exc: sqlite3.OperationalError, vault: Path, raw: bool) -> str:
    if "no such table" in str(exc) or "no such column" in str(exc) and not raw:
        return f"[knowflake] index.db has an outdated layout ({exc}); an authorized `index` run rebuilds it"
    if raw:
        return f"[knowflake] FTS5 query error ({exc}); drop --fts to search plain terms"
    return f"[knowflake] search error ({exc})"

def index_layout_current(con: sqlite3.Connection) -> bool:
    """Both FTS tables have the layout this CLI writes; anything else needs an `index` run."""
    return fts_layout(con) == FTS_COLUMNS and passage_layout(con) == PASSAGE_COLUMNS

def exact_terms(query: str) -> list[str]:
    """Codes and identifiers in a plain query: words with a digit, `_` or inner punctuation.
    FTS5 splits `102_IN_38` and `102-IN-38` alike, so these must also occur literally."""
    return [term.strip(".,;:!?()[]\"'") for term in query.split()
            if not term.isalpha() and re.search(r"\w", term) and re.search(r"[\d_]|\w[^\w\s]+\w", term)]

def literal_pattern(term: str) -> str:
    return rf"(?<![\w./-]){re.escape(term)}(?![\w/-]|\.\w)"

def literal_match(text: str, term: str) -> bool:
    """The identifier occurs in the text as a whole token, ignoring case: no word character,
    `-`, `.` or `/` directly around it, so `E0257` matches neither `E0257.1` nor `X/E0257`.
    A sentence-ending period after the identifier is still a boundary."""
    return bool(re.search(literal_pattern(term), text, re.I))

def fallback_terms(query: str) -> list[str]:
    """Plain words eligible for the partial-word fallback: letters only, at least four.
    Codes and identifiers (any digit, underscore or punctuation) always stay exact."""
    return list(dict.fromkeys(term for term in query.split() if term.isalpha() and len(term) >= 4))

PERSONAL_FILTER = " AND (? OR p.path NOT LIKE 'personal/%')"
SOURCE_FILTER = " AND EXISTS (SELECT 1 FROM passage_targets t WHERE t.rowid = p.rowid AND t.source_id = ?)"
CAPTURE_FILTER = " AND p.rowid IN (SELECT rowid FROM passage_targets WHERE capture_id = ?)"
# Captures of a source with a preference other than that preference; a JSON array of capture IDs.
HISTORY_FILTER = (" AND p.rowid NOT IN (SELECT rowid FROM passage_targets"
                  " WHERE capture_id IN (SELECT value FROM json_each(?)))")


def passage_hits(con: sqlite3.Connection, query: str, show_all: bool, personal: bool,
                 raw: bool, source_id: str | None = None,
                 more: tuple[tuple[str, object], ...] = ()) -> tuple[list[tuple], bool]:
    """(rows, fallback_unavailable), unlimited. Rows: (rowid, path, anchor, kind, heading, snippet, partial).

    Terms match independently, as in page search. Regular matches come first, ranked as FTS5
    ranks them; an identifier counts for a passage only where it occurs literally in its
    heading, text or aliases, and those passages precede ones matched only by a plain word. Every plain word without a regular match under the same filters
    is then looked up as a partial word in the trigram table; those passages follow.
    Duplicates are removed by rowid. `source_id` and the `more` (SQL, value) filters scope every one
    of these steps.
    """
    if source_id is not None:
        more = ((SOURCE_FILTER, source_id), *more)
    filters: tuple = (show_all, personal, *(value for _, value in more))
    extra = "".join(sql for sql, _ in more)

    def scoped(sql: str) -> str:
        return sql.replace(PERSONAL_FILTER, PERSONAL_FILTER + extra)

    rows = [(*row, False) for row in con.execute(scoped(PASSAGE_SEARCH), (fts_query(query, raw), *filters))]
    codes = [] if raw else exact_terms(query)
    if codes:
        words = [term for term in query.split() if term.strip(".,;:!?()[]\"'") not in codes]
        texts = dict(con.execute("SELECT rowid, heading || char(10) || body || char(10) || aliases "
                                 "FROM passages").fetchall())
        by_word = {row[0]: (*row, False) for row in con.execute(
            scoped(PASSAGE_SEARCH), (fts_query(" ".join(words), False), *filters))} if words else {}
        # FTS5 reads `102-IN-38` and `102_IN_38` as one token, so its rank and snippet may favour the
        # wrong spelling. Passages where an identifier occurs literally come first, in FTS order; then
        # passages matched only by a plain word, ranked and highlighted by the plain words alone.
        literal = [row for row in rows if any(literal_match(texts.get(row[0], ""), code) for code in codes)]
        taken = {row[0] for row in literal}
        rows = literal + [row for rowid, row in by_word.items() if rowid not in taken]
    seen = {row[0] for row in rows}
    missing = [] if raw else [term for term in fallback_terms(query) if not con.execute(
        scoped(PASSAGE_EXISTS), (fts_query(term, False), *filters)).fetchone()]
    has_table = bool(con.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'passages_trigram'").fetchone())
    usable = has_table
    if missing and has_table:
        try:
            for term in missing:
                for row in con.execute(scoped(TRIGRAM_SEARCH), ('"' + term.replace('"', '""') + '"', *filters)):
                    if row[0] not in seen:
                        rows.append((*row, True))
                        seen.add(row[0])
        except sqlite3.OperationalError:
            usable = False  # A trigram index read by an SQLite without that tokenizer: stay exact.
    return rows, bool(missing) and not usable

@dataclass(frozen=True)
class SearchHit:
    path: str
    kind: str
    snippet: str
    status: str
    verification: str
    stale: bool
    newer_than_index: bool
    title: str = ""
    note_type: str = ""
    tags: str = ""
    anchor: str | None = None
    heading: str = ""
    partial: bool = False
    citation: str | None = None
    source_id: str = ""
    capture_id: str | None = None
    preferred: bool = False
    warnings: tuple[str, ...] = ()


@dataclass
class SearchResult:
    """`warnings`: on a passage miss scoped to a source or capture, the known coverage limits of
    the searched captures; a miss is not evidence that the source lacks the information (D3)."""
    hits: list[SearchHit]
    fallback_unavailable: bool = False
    missing: tuple[str, ...] = ()
    hidden: int = 0
    warnings: tuple[str, ...] = ()


class OutdatedIndexError(ValueError):
    """The index needs an explicitly authorized rebuild."""


@dataclass
class _CaptureCheck:
    data: bytes
    stored: StructuredCapture
    warnings: tuple[str, ...] | None = None
    tables: dict[str, dict] = field(default_factory=dict)


class _SearchCaptures:
    """Reuse successful structural checks within one search, not across revisions."""

    def __init__(self) -> None:
        self.checked: dict[Path, _CaptureCheck] = {}

    def validate(self, path: Path, data: bytes) -> StructuredCapture | None:
        previous = self.checked.get(path)
        if previous is not None and data == previous.data:
            # Compare content, not timestamps; a failed check goes through normal validation.
            with suppress(OSError):
                if file_sha256(path.with_name("capture.json")) == previous.stored.fields["companion_sha256"]:
                    return previous.stored
        stored = structured_capture(path, data)
        if stored is not None:
            self.checked[path] = _CaptureCheck(data, stored)
        return stored

    def limits(self, path: Path, passage_id: str | None = None) -> tuple[str, ...]:
        """Capture warnings, plus the row-association limitation of a CSV table hit (D9, D12)."""
        try:
            stored = self.validate(path, path.read_bytes())
        except (KnowflakeError, OSError) as exc:
            return (f"unusable capture: {exc}",)
        if stored is None:
            return ()
        check = self.checked[path]
        if check.warnings is None:
            check.warnings = tuple(capture_warnings(stored))
            check.tables = {p["passage_id"]: p for p in stored.passages if p.get("kind") == "table"}
        table = check.tables.get(passage_id) if passage_id is not None else None
        return check.warnings + tuple(table_limits(path.parent, table)) if table is not None else check.warnings


def review_state(stale_after: str, verified: str, now: dt.datetime) -> tuple[str, bool]:
    """(verification, stale) of a hit from its note's review fields."""
    instant = parse_instant(stale_after) if stale_after else None
    trust = "human-verified" if "human" in actor_kinds(verified) else "machine-verified" if verified else ""
    return trust, instant is not None and now >= instant


def search_bundle(vault: Path, query: str, limit: int, show_all: bool,
                  raw: bool, personal: bool, passages: bool, source_id: str | None = None,
                  capture_id: str | None = None, history: bool = False,
                  backend: str | None = None, mode: str | None = None,
                  model: str | Path | None = None) -> SearchResult:
    """Passage search uses each source's preferred capture only, unless `history` includes all
    captures or `capture_id` targets one regardless of preference (D4, D12). An explicit `backend`
    answers from its own refreshed index, never from this one."""
    if backend is not None:
        from .retrieval import check_backend, search_passages
        check_backend(backend)
        if not passages or raw:
            raise KnowflakeError("invalid_request", "a backend needs passage search with plain terms, not raw FTS5")
        return search_passages(vault, backend, query, limit, show_all, source_id, capture_id, history,
                               mode or "text", model)
    if mode is not None or model is not None:
        raise KnowflakeError("invalid_request", "mode and model need a backend")
    require_complete(vault)
    bundle_id(vault)  # An unsupported bundle record is reported, never searched around.
    if limit < 1:
        raise ValueError("--limit must be at least 1")
    if source_id is not None and not passages:
        raise ValueError("--source-id needs --passages")
    if (capture_id is not None or history) and not passages:
        raise ValueError("--capture-id and --history need --passages")
    db = db_path(vault)
    indexed = db.stat().st_mtime_ns
    now = dt.datetime.now(dt.timezone.utc)

    def hit(path, kind, snippet, status, stale_after, verified, **fields):
        trust, stale = review_state(stale_after, verified, now)
        file = vault / path
        return SearchHit(path, kind, snippet, status, trust, stale,
                         file.is_file() and file.stat().st_mtime_ns > indexed, **fields)

    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        if not index_layout_current(con):
            raise OutdatedIndexError("index.db has an older layout")
        if passages:
            has_targets = bool(con.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'passage_targets'").fetchone())
            captures = _SearchCaptures()
            preferences = source_preferences(vault, current=capture_id is None and not history,
                                             validate=captures.validate)
            if (source_id is not None or capture_id is not None or preferences) and not has_targets:
                raise OutdatedIndexError("index.db has an older layout without source identities")
            targets = {row[0]: row[1:] for row in con.execute(
                "SELECT rowid, citation, source_id, capture_id FROM passage_targets")} if has_targets else {}
            more: tuple[tuple[str, object], ...] = ()
            if capture_id is not None:
                more = ((CAPTURE_FILTER, capture_id),)
            elif not history:
                older = sorted({cid for _, sid, cid in targets.values()
                                if cid is not None and sid in preferences and cid != preferences[sid]})
                more = ((HISTORY_FILTER, json.dumps(older)),) if older else ()
            rows, unavailable = passage_hits(con, query, show_all, personal, raw, source_id, more)
            states = {p: (status, stale, verified) for p, status, stale, verified in con.execute(
                "SELECT path, status, stale_after, verified FROM notes")}
            gone = {path for _, path, *_ in rows if not (vault / path).is_file()}
            visible = [row for row in rows if row[1] not in gone][:limit]

            def identity(rowid: int, path: str) -> dict:
                citation, sid, cid = targets.get(rowid, (None, "", None))
                if cid is None:
                    return {"citation": citation, "source_id": sid, "capture_id": cid}
                passage_id = (citation or "").rsplit("/", 1)[-1]
                return {"citation": citation, "source_id": sid, "capture_id": cid,
                        "preferred": preferences.get(sid) == cid,
                        "warnings": captures.limits(vault / path, passage_id)}

            hits = [hit(path, kind, snippet, *states.get(path, ("", "", "")),
                        heading=heading, anchor=anchor or None, partial=partial, **identity(rowid, path))
                    for rowid, path, anchor, kind, heading, snippet, partial in visible]
            warnings: tuple[str, ...] = ()
            if not hits and (source_id is not None or capture_id is not None):
                current = preferences.get(source_id or "")
                searched = {(cid, sid) for _, sid, cid in targets.values() if cid is not None
                            and (capture_id is None and sid == source_id
                                 and (history or current is None or cid == current) or cid == capture_id)}
                paths = sorted({row[0] for row in con.execute(
                    "SELECT DISTINCT p.path FROM passage_targets t JOIN passages p ON p.rowid = t.rowid"
                    " WHERE t.capture_id IN (SELECT value FROM json_each(?))",
                    (json.dumps(sorted(cid for cid, _ in searched)),))})
                warnings = tuple(dict.fromkeys(w for path in paths for w in captures.limits(vault / path)))
            return SearchResult(hits, unavailable, tuple(sorted(gone)), warnings=warnings)

        match = fts_query(query, raw)
        hits = [hit(path, note_kind({"path": path, "type": ntype}), snippet, status, stale, verified,
                    title=title, note_type=ntype, tags=tags)
                for path, title, ntype, tags, status, stale, verified, snippet
                in ranked_rows(con, match, limit, show_all, personal)]
        hidden = 0
        if not hits and not show_all:
            hidden = con.execute(
                "SELECT count(*) FROM notes WHERE notes MATCH ? AND status IN ('deprecated', 'replaced')"
                " AND (? OR path NOT LIKE 'personal/%')", (match, personal),
            ).fetchone()[0]
        return SearchResult(hits, hidden=hidden)


def engine_label(backend: str, mode: str | None, analyzer: str) -> str:
    return f"backend {backend}, {'hybrid' if mode == 'hybrid' else 'full text'} ({analyzer})"


def print_passage(item: SearchHit, file: Path | str) -> None:
    status = item.status if item.status != "stable" else ""
    marks = [item.kind, item.verification, status, "STALE" if item.stale else "",
             "newer than index" if item.newer_than_index else "", "partial word" if item.partial else "",
             "not preferred" if item.capture_id and not item.preferred else ""]
    where = (f"{file}  {item.citation}" if item.citation
             else f"{file}#{item.anchor}" if item.anchor
             else f"{file}  (no unique anchor; not citable)")
    print(f"{where}\n    {item.heading or '(text before the first heading)'}  "
          f"[{' '.join(m for m in marks if m)}]\n    …{item.snippet}…")
    for warning in item.warnings:
        print(f"    warning: {warning}")


def print_passage_miss(result: SearchResult, query: str) -> None:
    print(f"[knowflake] No passages match {query!r}.")
    for warning in result.warnings:
        print(f"[knowflake] searched capture limit: {warning}")


def cmd_search(vault: Path, query: str, limit: int, show_all: bool,
               raw: bool = False, personal: bool = False, passages: bool = False,
               source_id: str | None = None, capture_id: str | None = None, history: bool = False,
               backend: str | None = None, mode: str | None = None, model: str | Path | None = None) -> int:
    try:
        result = search_bundle(vault, query, limit, show_all, raw, personal, passages, source_id,
                               capture_id, history, backend, mode, model)
    except FileNotFoundError:
        print(f"[knowflake] No search index yet; an authorized `index` run creates it. Meanwhile: {grep_hint(vault, query)}")
        return 1
    except OutdatedIndexError as exc:
        sys.exit(f"[knowflake] {exc}; an authorized `index` run rebuilds it. Meanwhile: {grep_hint(vault, query)}")
    except ValueError as exc:
        sys.exit(f"[knowflake] {exc}")
    except sqlite3.OperationalError as exc:
        sys.exit(search_error(exc, vault, raw))

    if backend:
        print(f"[knowflake] {engine_label(backend, mode, vars(result)['analyzer'])}")
    if result.fallback_unavailable:
        print("[knowflake] partial-word fallback unavailable: this SQLite or index has no FTS5 trigram; "
              "showing exact word matches only")
    if gone := result.missing:
        print(f"[knowflake] {len(gone)} indexed file(s) no longer exist and are not shown "
              f"({', '.join(gone[:3])}{', …' if len(gone) > 3 else ''}); an authorized `index` run refreshes the index")
    for item in result.hits:
        if passages:
            print_passage(item, vault / item.path)
        else:
            status = item.status if item.status != "stable" else ""
            meta = " ".join(x for x in (item.note_type, item.verification, status, item.tags) if x)
            stale = " [STALE]" if item.stale else ""
            print(f"{vault / item.path}\n    {item.title}  [{meta}]{stale}\n    …{item.snippet}…")
    if result.hits:
        return 0
    if passages:
        print_passage_miss(result, query)
    else:
        extra = f" ({result.hidden} deprecated entries hidden; use --all to show them)" if result.hidden else ""
        print(f"[knowflake] No matches for {query!r}.{extra}")
        indexed = db_path(vault).stat().st_mtime_ns
        newer = [p for p in note_files(vault) if p.stat().st_mtime_ns > indexed]
        if newer:
            print(f"[knowflake] index.db is older than {len(newer)} Markdown file(s); an authorized "
                  "`index` run refreshes it.")
    print(f"[knowflake] Exact-text fallback: {grep_hint(vault, query)}")
    return 1

@dataclass(frozen=True)
class Evaluation:
    ranks: list[int | None]
    hit_at: dict[int, float]
    mrr_at_10: float


def evaluate(vault: Path, cases: list[tuple[int, dict]]) -> Evaluation:
    """Page ranking for numbered cases. CLI line numbers survive blank JSONL lines."""
    require_complete(vault)
    if not cases:
        raise ValueError("eval: no cases")
    for line_no, case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("q"), str) or not case["q"].strip():
            raise ValueError(f"eval line {line_no}: expected nonempty q string")
        gold = case.get("gold")
        if (not isinstance(gold, list) or not gold or any(
                not isinstance(p, str) or not p.endswith(".md") or Path(p).is_absolute()
                or ".." in Path(p).parts or Path(p).as_posix() != p for p in gold)):
            raise ValueError(f"eval line {line_no}: gold must be nonempty vault-relative Markdown paths")
    db = db_path(vault)
    if not db.is_file():
        raise FileNotFoundError(db)
    ranks = []
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as con:
        if not index_layout_current(con):
            raise OutdatedIndexError("index.db has an older layout")
        for line_no, case in cases:
            try:
                rows = ranked_rows(con, fts_query(case["q"], False), 10, False)
            except sqlite3.OperationalError as exc:
                raise ValueError(f"eval line {line_no}: search error: {exc}") from exc
            gold = set(case["gold"])
            ranks.append(next((i for i, row in enumerate(rows, 1) if row[0] in gold), None))
    scores = {k: sum(rank is not None and rank <= k for rank in ranks) / len(ranks) for k in (1, 3, 5, 10)}
    return Evaluation(ranks, scores, sum(1 / rank for rank in ranks if rank) / len(ranks))


def cmd_eval(vault: Path, cases_file: Path) -> int:
    cases = []
    try:
        lines = cases_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        sys.exit(f"[knowflake] eval: cannot read cases: {exc}")
    for line_no, line in enumerate(lines, 1):
        if line.strip():
            try:
                cases.append((line_no, json.loads(line)))
            except json.JSONDecodeError as exc:
                sys.exit(f"[knowflake] eval line {line_no}: invalid JSON: {exc}")
    try:
        result = evaluate(vault.resolve(), cases)
    except FileNotFoundError:
        sys.exit("[knowflake] eval: no search index yet; an authorized `index` run creates it")
    except OutdatedIndexError as exc:
        sys.exit(f"[knowflake] eval: {exc}; an authorized `index` run rebuilds it")
    except ValueError as exc:
        sys.exit(f"[knowflake] {exc}")
    except sqlite3.Error as exc:
        sys.exit(f"[knowflake] eval: cannot read index: {exc}")
    for (line_no, case), rank in zip(cases, result.ranks):
        print(f"[knowflake] eval line {line_no}: {'rank=' + str(rank) if rank else 'MISS'} "
              f"q={json.dumps(case['q'], ensure_ascii=False)}")
    score = " ".join(f"hit@{k}={value:.1%}" for k, value in result.hit_at.items())
    print(f"[knowflake] eval: {len(result.ranks)} cases, {score} MRR@10={result.mrr_at_10:.3f}")
    return 0
