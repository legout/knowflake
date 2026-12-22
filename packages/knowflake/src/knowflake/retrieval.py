"""Optional local passage search, separate from the Core index and refreshed only on request."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

from .common import (
    INTAKE_MARKER,
    SHA256_RE,
    SQLITE_SEARCH_DB,
    STRUCTURED_HEAD_RE,
    UUID_RE,
    KnowflakeError,
    StructuredCapture,
    bundle_id,
    file_sha256,
    parse_note,
    passage_entries,
    require_complete,
    source_preferences,
    stored_table,
    structured_capture,
    twin_digest,
    visible_source,
)
from .embedding import DIMENSIONS, RECIPE, LocalE5
from .index import (
    SearchHit,
    SearchResult,
    _SearchCaptures,
    exact_terms,
    fts_query,
    literal_match,
    literal_pattern,
    review_state,
)

FORMAT = 1  # Raise when stored targets or their search representation change.
ANALYZER = "porter unicode61"
REFRESH = 'run `index --backend sqlite` or Bundle.refresh_search(backend="sqlite")'
# Bundle-local table names as `stored_table` accepts them, and openable: no NUL or lone surrogate.
TABLE_PATH_RE = re.compile(r"(?!\.)[^/\\\0\ud800-\udfff]+(?:/(?!\.)[^/\\\0\ud800-\udfff]+)*")
# The FTS index drives the join; eligibility applies before the limit, ties follow the citation.
SEARCH = (
    "SELECT t.citation, t.path, p.heading, p.body, p.aliases, snippet(passages, 1, '>>', '<<', '…', 16)"
    " FROM passages p CROSS JOIN targets t ON t.id = p.rowid"
    " WHERE passages MATCH ? AND t.path IN (SELECT value FROM json_each(?))"
    " ORDER BY p.rank, t.citation LIMIT ?")
BRANCH = 25  # Fewest candidates each hybrid branch may contribute.
KNN_LIMIT = 4096  # The largest k that vec0 accepts.
NEAREST = (
    "SELECT t.citation, v.distance FROM (SELECT rowid AS id, distance FROM vectors"
    " WHERE embedding MATCH ? AND k = ? AND rowid IN"
    " (SELECT id FROM targets WHERE path IN (SELECT value FROM json_each(?)))) v JOIN targets t ON t.id = v.id"
    " ORDER BY v.distance, t.citation")
NEAREST_SCAN = (
    "SELECT t.citation FROM targets t CROSS JOIN vectors v ON v.rowid = t.id"
    " WHERE t.path IN (SELECT value FROM json_each(?)) ORDER BY vec_distance_cosine(v.embedding, ?), t.citation LIMIT ?")


@dataclass(frozen=True)
class SearchBuild:
    """A completed optional index. `build_id` is the digest of everything the index is bound to."""
    build_id: str
    backend: str
    modes: tuple[str, ...]
    analyzer: str
    captures: int
    targets: int


@dataclass
class PassageSearchResult(SearchResult):
    """A result of an explicitly selected backend, naming what actually answered."""
    backend: str = ""
    mode: str = ""
    analyzer: str = ""


def check_backend(backend: str) -> None:
    if backend != "sqlite":
        raise KnowflakeError("invalid_request", "backend must be sqlite")


def check_mode(mode: str, model: str | Path | None) -> None:
    if mode not in ("text", "hybrid"):
        raise KnowflakeError("invalid_request", "mode must be text or hybrid")
    if mode == "text" and model is not None:
        raise KnowflakeError("invalid_request", "a model needs mode hybrid")
    if mode == "hybrid" and model is None:
        raise KnowflakeError("model_unavailable", "hybrid search needs the directory of the local model")


def _load_vec0(con: sqlite3.Connection) -> None:
    """Load only the packaged extension, on this connection; loading is off again either way."""
    try:
        import sqlite_vec
    except ImportError:
        raise KnowflakeError("index_unavailable", "vectors need the optional packages of "
                             "knowflake[sqlite-hybrid]") from None
    try:
        con.enable_load_extension(True)
        try:
            sqlite_vec.load(con)
        finally:
            con.enable_load_extension(False)
    except (AttributeError, sqlite3.Error) as exc:  # Python may be built without extension loading.
        raise KnowflakeError("index_unavailable",
                             f"the packaged sqlite-vec extension cannot be loaded ({type(exc).__name__})") from None


def _capture_paths(vault: Path) -> dict[str, Path]:
    """Visible capture files whose intake finished; the same boundary as citation resolution."""
    return {p.relative_to(vault).as_posix(): p for p in sorted((vault / "sources").glob("**/capture.md"))
            if not p.is_symlink() and not (p.parent / INTAKE_MARKER).exists() and visible_source(vault, p)}


def _attested(name: str, path: Path, data: bytes) -> StructuredCapture | None:
    """None for a legacy capture. A broken binding is an error, never a target left out."""
    stored = structured_capture(path, data)
    if stored is None:
        if path.with_name("capture.json").exists():
            raise KnowflakeError("damaged_capture", f"{name}: capture metadata is missing")
        return None
    if path.parent.name != stored.capture_id:
        raise KnowflakeError("damaged_capture", f"{name}: the directory belongs to another capture")
    # Intake ends the file after the reading body; later text is not bound to the capture.
    head = STRUCTURED_HEAD_RE.match(data)
    if head and data[head.end() + len(stored.body):].strip():
        raise KnowflakeError("damaged_capture", f"{name}: unbound text after the reading body")
    for table in stored.passages:
        if table.get("kind") == "table" and "byte_range" not in table:
            status = stored_table(path.parent, table)[1]
            if status != "available":
                raise KnowflakeError("damaged_capture", f"{name}: table {table['path']} is {status}")
    return stored


def _digests(path: Path, data: bytes, tables: list[str]) -> dict:
    """The exact search inputs of one capture; a later `verify` entry is review state, not content."""
    return {"capture": twin_digest(data), "companion": file_sha256(path.with_name("capture.json")),
            "tables": {table: file_sha256(path.parent / table) for table in tables}}


def refresh_sqlite(vault: Path, model: str | Path | None = None) -> SearchBuild:
    """Build from the portable captures and replace the index whole, within the caller's write lock.
    With a `model` the same file also holds one vector per passage."""
    encoder = None if model is None else LocalE5(model)
    identity = bundle_id(vault)
    inputs: dict[str, dict] = {}
    seen: set[str] = set()
    metas = []
    for name, path in _capture_paths(vault).items():
        data = path.read_bytes()
        stored = _attested(name, path, data)
        if stored is None:
            continue
        if identity is None:
            raise KnowflakeError("unreadable_bundle", "bundle.json is missing; passages have no identity")
        if stored.capture_id in seen:
            raise KnowflakeError("damaged_capture", f"{name}: the capture exists more than once")
        seen.add(stored.capture_id)
        meta = parse_note(path, vault)
        metas.append(meta)
        tables = [p["path"] for p in stored.passages if p.get("kind") == "table" and "byte_range" not in p]
        inputs[name] = {"capture_id": stored.capture_id, "source_id": stored.source_id,
                        "status": meta["status"], **_digests(path, data, tables)}
    binding = json.dumps({"format": FORMAT, "backend": "sqlite", "analyzer": ANALYZER,
                          "bundle_id": identity, "inputs": inputs,
                          **({"vectors": RECIPE} if encoder else {})}, sort_keys=True)
    entries = passage_entries(vault, metas)
    # One fixed name: a killed refresh leaves at most this file, which the next one replaces.
    temp = vault / ".index.db.sqlite.tmp"
    temp.unlink(missing_ok=True)
    try:
        temp.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(temp)) as con:
            con.execute("PRAGMA journal_mode = OFF")  # Never repaired, only rebuilt.
            if encoder:
                _load_vec0(con)
            with con:
                con.execute(f"CREATE VIRTUAL TABLE passages USING fts5(heading, body, aliases, tokenize='{ANALYZER}')")
                con.execute("CREATE TABLE targets(id INTEGER PRIMARY KEY, citation TEXT NOT NULL UNIQUE, "
                            "path TEXT NOT NULL)")
                con.execute("CREATE TABLE build(binding TEXT NOT NULL)")
                if encoder:
                    con.execute("CREATE VIRTUAL TABLE vectors USING "
                                f"vec0(embedding float[{DIMENSIONS}] distance_metric=cosine)")
                for number, (row, target) in enumerate(entries, 1):
                    con.execute("INSERT INTO targets VALUES(?, ?, ?)", (number, target[0], row[0]))
                    con.execute("INSERT INTO passages(rowid, heading, body, aliases) VALUES(?, ?, ?, ?)",
                                (number, *row[-3:]))
                    if encoder:
                        con.execute("INSERT INTO vectors(rowid, embedding) VALUES(?, ?)",
                                    (number, encoder.passage(*row[-3:-1])))
                con.execute("INSERT INTO build VALUES(?)", (binding,))
        os.replace(temp, vault / SQLITE_SEARCH_DB)
    except sqlite3.Error as exc:
        raise KnowflakeError("index_unavailable", f"the sqlite search index could not be built: {exc}") from None
    finally:
        temp.unlink(missing_ok=True)
    return SearchBuild(hashlib.sha256(binding.encode()).hexdigest(), "sqlite",
                       ("text", "hybrid") if encoder else ("text",), ANALYZER, len(inputs), len(entries))


def _valid_input(name: str, item: object) -> bool:
    """The fields `refresh_sqlite` records per capture; freshness and eligibility rely on them."""
    if not isinstance(item, dict) or not isinstance(item.get("tables"), dict):
        return False
    digests = (item.get("capture"), item.get("companion"), *item["tables"].values())
    return (all(isinstance(item.get(key), str) for key in ("capture_id", "source_id", "status"))
            and item["capture_id"] == Path(name).parent.name
            and all(isinstance(digest, str) and SHA256_RE.fullmatch(digest) for digest in digests)
            and all(TABLE_PATH_RE.fullmatch(table) for table in item["tables"]))


def _stored_binding(con: sqlite3.Connection, identity: str | None) -> dict:
    """What the index is bound to, with checked inputs. A damaged record is unavailable; an intact one of another
    format, backend, analyzer or bundle is stale."""
    damaged = KnowflakeError("index_unavailable", f"the sqlite search index has damaged build metadata; {REFRESH}")
    stale = KnowflakeError("stale_index", f"the sqlite search index is incompatible; {REFRESH}")
    records = con.execute("SELECT binding FROM build LIMIT 2").fetchall()
    if len(records) != 1 or not isinstance(records[0][0], str):
        raise damaged
    try:
        binding = json.loads(records[0][0])
    except (ValueError, RecursionError):
        raise damaged from None
    if not isinstance(binding, dict) or type(binding.get("format")) is not int:
        raise damaged
    if binding["format"] != FORMAT:
        raise stale  # Another format may record the rest differently.
    bundle, inputs = binding.get("bundle_id", ""), binding.get("inputs")
    if (not isinstance(binding.get("backend"), str) or not isinstance(binding.get("analyzer"), str)
            or not (bundle is None or isinstance(bundle, str) and UUID_RE.fullmatch(bundle))
            or not isinstance(inputs, dict) or not all(_valid_input(*entry) for entry in inputs.items())):
        raise damaged
    if (binding["backend"], binding["analyzer"], bundle) != ("sqlite", ANALYZER, identity):
        raise stale
    return binding


def _check_vectors(binding: dict) -> None:
    """Only a hybrid search depends on the vectors; full text ignores them."""
    if "vectors" not in binding:
        raise KnowflakeError("index_unavailable", "the sqlite search index holds full text only; "
                             "refresh it with the local model")
    if binding["vectors"] != RECIPE:
        raise KnowflakeError("stale_index", "the vectors were made with another model or preprocessing; "
                             "refresh the sqlite search index with the local model")


def _check_current(vault: Path, inputs: dict[str, dict]) -> None:
    """Compare content, not timestamps. A damaged capture is reported as such, not as stale."""
    paths = _capture_paths(vault)
    stale = bool(inputs.keys() - paths.keys())
    for name, path in paths.items():
        data = path.read_bytes()
        known = inputs.get(name)
        try:
            if known is not None and {**known, **_digests(path, data, list(known["tables"]))} == known:
                continue
        except OSError:
            pass  # A missing companion or table is named by the full check.
        stale |= _attested(name, path, data) is not None or known is not None
    if stale:
        raise KnowflakeError("stale_index", f"captures changed since the last sqlite refresh; {REFRESH}")


def _literal_snippet(body: str, codes: list[str]) -> str:
    """Mark only whole identifiers; FTS5 would also highlight `102_IN_38` for `102-IN-38`."""
    pattern = re.compile("|".join(map(literal_pattern, codes)), re.I)
    first = pattern.search(body)
    begin = max(0, first.start() - 60) if first else 0
    end = (first.end() if first else 0) + 80
    marked = pattern.sub(r">>\g<0><<", body)
    return ("…" if begin else "") + marked[begin:end] + ("…" if end < len(marked) else "")


def _ranked(con: sqlite3.Connection, query: str, eligible: list[str], limit: int) -> list[tuple]:
    """(citation, path, heading, snippet). Literal identifiers come first, then plain-word matches."""
    scope = json.dumps(eligible)
    codes = exact_terms(query)
    if not codes:
        return [(c, path, heading, snippet) for c, path, heading, _, _, snippet
                in con.execute(SEARCH, (fts_query(query, False), scope, limit))]
    # Not limited in SQL: a literal match may rank behind any number of other spellings.
    rows = list(islice(((c, path, heading, _literal_snippet(body, codes)) for c, path, heading, body, aliases, _
                        in con.execute(SEARCH, (fts_query(query, False), scope, -1))
                        if any(literal_match(f"{heading}\n{body}\n{aliases}", code) for code in codes)), limit))
    words = " ".join(term for term in query.split() if not exact_terms(term))
    if words and len(rows) < limit:
        taken = {row[0] for row in rows}
        rows += [(c, path, heading, snippet) for c, path, heading, _, _, snippet
                 in con.execute(SEARCH, (fts_query(words, False), scope, limit + len(taken))) if c not in taken]
    return rows[:limit]


def _nearest(con: sqlite3.Connection, vector: bytes, scope: str, budget: int) -> list[str]:
    """Citations by exact cosine distance over the eligible rows, ties by citation. vec0 cuts a tie
    arbitrarily, so its answer counts only if it reaches past the last distance that is kept."""
    for k in (min(budget + 1, KNN_LIMIT), KNN_LIMIT):
        rows = con.execute(NEAREST, (vector, k, scope)).fetchall()
        if len(rows) < k or len(rows) > budget and rows[-1][1] > rows[budget - 1][1]:
            return [citation for citation, _ in rows[:budget]]
    # A tie or limit beyond KNN_LIMIT: compare every eligible row, slower but still inside SQLite.
    return [citation for citation, in con.execute(NEAREST_SCAN, (scope, vector, budget))]


def fuse(lexical: list[str], vector: list[str]) -> list[str]:
    """Reciprocal rank fusion of the whole union; ties by lexical rank, then citation."""
    ranks = [{citation: rank for rank, citation in enumerate(branch, 1)} for branch in (lexical, vector)]
    return sorted(ranks[0].keys() | ranks[1].keys(), key=lambda citation: (
        -sum(1 / (60 + branch[citation]) for branch in ranks if citation in branch),
        ranks[0].get(citation, float("inf")), citation))


def _hybrid(con: sqlite3.Connection, query: str, vector: bytes, eligible: list[str], limit: int) -> list[tuple]:
    """Rows as in `_ranked`. Literal identifiers are put first after fusion, before the limit."""
    scope, budget = json.dumps(eligible), max(BRANCH, limit)
    found = {row[0]: row[1:] for row in con.execute(SEARCH, (fts_query(query, False), scope, budget))}
    lexical, nearest = list(found), _nearest(con, vector, scope, budget)
    for citation in nearest:
        if citation not in found:  # Nothing matched, so the snippet is the start of the passage.
            found[citation] = con.execute(
                "SELECT t.path, p.heading, p.body, p.aliases, substr(p.body, 1, 140) FROM targets t"
                " JOIN passages p ON p.rowid = t.id WHERE t.citation = ?", (citation,)).fetchone()
    order = fuse(lexical, nearest)
    snippets = {citation: row[-1] for citation, row in found.items()}
    if codes := exact_terms(query):
        literal = [c for c in order if any(literal_match("\n".join(found[c][1:4]), code) for code in codes)]
        words = " ".join(term for term in query.split() if re.search(r"\w", term) and not exact_terms(term))
        # Another spelling of an identifier is neither a match nor marked as one.
        worded = dict(con.execute(
            "SELECT t.citation, snippet(passages, 1, '>>', '<<', '…', 16) FROM passages p"
            " CROSS JOIN targets t ON t.id = p.rowid WHERE passages MATCH ?"
            " AND t.citation IN (SELECT value FROM json_each(?))", (fts_query(words, False), json.dumps(order))))
        snippets = {c: found[c][2][:140] for c in order} | worded
        snippets |= {c: _literal_snippet(found[c][2], codes) for c in literal}
        others = worded.keys() | set(nearest) if words else set()
        order = literal + [c for c in order if c in others and c not in literal]
    return [(c, *found[c][:2], snippets[c]) for c in order[:limit]]


def search_sqlite(vault: Path, query: str, limit: int, show_all: bool, source_id: str | None,
                  capture_id: str | None, history: bool, mode: str = "text",
                  model: str | Path | None = None) -> PassageSearchResult:
    """Read-only search over the refreshed index, scoped by the live source records. Only `hybrid`
    loads the model and the vector extension."""
    check_mode(mode, model)
    require_complete(vault)
    identity = bundle_id(vault)
    if limit < 1:
        raise ValueError("--limit must be at least 1")
    captures = _SearchCaptures()
    # Before the index: a broken preference is not repaired by a refresh.
    preferences = source_preferences(vault, current=capture_id is None and not history,
                                     validate=captures.validate)
    db = vault / SQLITE_SEARCH_DB
    if not db.is_file():
        raise KnowflakeError("index_unavailable", f"no sqlite search index yet; {REFRESH}")
    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
            binding = _stored_binding(con, identity)
            inputs = binding["inputs"]
            _check_current(vault, inputs)
            eligible = [
                path for path, item in inputs.items()
                if (show_all or item["status"] not in ("deprecated", "replaced"))
                and source_id in (None, item["source_id"])
                and (item["capture_id"] == capture_id if capture_id is not None else
                     history or preferences.get(item["source_id"], item["capture_id"]) == item["capture_id"])]
            if model is None:
                rows = _ranked(con, query, eligible, limit)
            else:
                _check_vectors(binding)
                vector = LocalE5(model).query(query)
                _load_vec0(con)
                rows = _hybrid(con, query, vector, eligible, limit)
    except sqlite3.Error as exc:
        raise KnowflakeError("index_unavailable", f"the sqlite search index is unreadable ({exc}); {REFRESH}") from None
    now = dt.datetime.now(dt.timezone.utc)
    hits = []
    for citation, path, heading, snippet in rows:
        item, note = inputs[path], parse_note(vault / path, vault)
        trust, stale = review_state(note["stale_after"], note["verified"], now)
        hits.append(SearchHit(
            path, "capture", snippet, note["status"], trust, stale, False, heading=heading, citation=citation,
            source_id=item["source_id"], capture_id=item["capture_id"],
            preferred=preferences.get(item["source_id"]) == item["capture_id"],
            warnings=captures.limits(vault / path, citation.rsplit("/", 1)[-1])))
    warnings: tuple[str, ...] = ()
    if not hits and (source_id is not None or capture_id is not None):
        warnings = tuple(dict.fromkeys(w for path in eligible for w in captures.limits(vault / path)))
    return PassageSearchResult(hits, warnings=warnings, backend="sqlite", mode=mode, analyzer=ANALYZER)
