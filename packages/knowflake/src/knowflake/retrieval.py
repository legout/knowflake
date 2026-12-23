"""Optional local passage search, separate from the Core index and refreshed only on request."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
from collections.abc import Callable, Iterable
from contextlib import closing
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Any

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
SQLITE_TOKENIZER = "porter unicode61"
# The two supported backends and how each splits text; a changed analyzer makes older builds stale.
ANALYZERS = {"sqlite": SQLITE_TOKENIZER, "lancedb": "simple, English stemming, ASCII folding"}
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
    if backend not in ANALYZERS:
        raise KnowflakeError("invalid_request", "backend must be sqlite or lancedb")


def refresh_hint(backend: str) -> str:
    return f'run `index --backend {backend}` or Bundle.refresh_search(backend="{backend}")'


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


def read_targets(vault: Path, backend: str, vectors: bool) -> tuple[str, list[str], list[tuple]]:
    """(build record, capture paths, passages) of every completed structured capture in `vault`."""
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
    binding = json.dumps({"format": FORMAT, "backend": backend, "analyzer": ANALYZERS[backend],
                          "bundle_id": identity, "inputs": inputs,
                          **({"vectors": RECIPE} if vectors else {})}, sort_keys=True)
    return binding, sorted(inputs), passage_entries(vault, metas)


def refresh_passages(vault: Path, backend: str, model: str | Path | None = None) -> SearchBuild:
    """Build from the portable captures and replace the index whole, within the caller's write lock.
    With a `model` the same index also holds one vector per passage."""
    if backend == "lancedb":
        from .retrieval_lancedb import require_lancedb
        require_lancedb()  # Before the captures are read or encoded.
    encoder = None if model is None else LocalE5(model)
    binding, paths, entries = read_targets(vault, backend, encoder is not None)
    if backend == "lancedb":
        from .retrieval_lancedb import write_lancedb
        write_lancedb(vault, binding, paths, entries, encoder)
    else:
        _write_sqlite(vault, binding, entries, encoder)
    return SearchBuild(hashlib.sha256(binding.encode()).hexdigest(), backend,
                       ("text", "hybrid") if encoder else ("text",), ANALYZERS[backend], len(paths), len(entries))


def _write_sqlite(vault: Path, binding: str, entries: list[tuple[tuple[str, ...], tuple]],
                  encoder: LocalE5 | None) -> None:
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
                con.execute("CREATE VIRTUAL TABLE passages USING fts5(heading, body, aliases, "
                            f"tokenize='{SQLITE_TOKENIZER}')")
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


def _valid_input(name: str, item: object) -> bool:
    """The fields `refresh_passages` records per capture; freshness and eligibility rely on them."""
    if not isinstance(item, dict) or not isinstance(item.get("tables"), dict):
        return False
    digests = (item.get("capture"), item.get("companion"), *item["tables"].values())
    return (all(isinstance(item.get(key), str) for key in ("capture_id", "source_id", "status"))
            and item["capture_id"] == Path(name).parent.name
            and all(isinstance(digest, str) and SHA256_RE.fullmatch(digest) for digest in digests)
            and all(TABLE_PATH_RE.fullmatch(table) for table in item["tables"]))


def stored_binding(record: object, backend: str, identity: str | None, remedy: str = "") -> dict:
    """What the index is bound to, with checked inputs. A damaged record is unavailable; an intact one of another
    format, backend, analyzer or bundle is stale. `remedy` replaces the advice for a local index."""
    remedy = remedy or refresh_hint(backend)
    damaged = KnowflakeError("index_unavailable", f"the {backend} search index has damaged build metadata; {remedy}")
    stale = KnowflakeError("stale_index", f"the {backend} search index is incompatible; {remedy}")
    if not isinstance(record, str):
        raise damaged
    try:
        binding = json.loads(record)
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
    if (binding["backend"], binding["analyzer"], bundle) != (backend, ANALYZERS[backend], identity):
        raise stale
    return binding


def check_vectors(binding: dict, backend: str, remedy: str = "") -> None:
    """Only a hybrid search depends on the vectors; full text ignores them."""
    if "vectors" not in binding:
        raise KnowflakeError("index_unavailable", f"the {backend} search index holds full text only; "
                             + (remedy or "refresh it with the local model"))
    if binding["vectors"] != RECIPE:
        raise KnowflakeError("stale_index", "the vectors were made with another model or preprocessing; "
                             + (remedy or f"refresh the {backend} search index with the local model"))


def _check_current(vault: Path, inputs: dict[str, dict], backend: str) -> None:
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
        raise KnowflakeError("stale_index", f"captures changed since the last {backend} refresh; "
                             f"{refresh_hint(backend)}")


def literal_snippet(body: str, codes: list[str]) -> str:
    """Mark only whole identifiers; FTS5 would also highlight `102_IN_38` for `102-IN-38`."""
    pattern = re.compile("|".join(map(literal_pattern, codes)), re.I)
    first = pattern.search(body)
    begin = max(0, first.start() - 60) if first else 0
    end = (first.end() if first else 0) + 80
    marked = pattern.sub(r">>\g<0><<", body)
    return ("…" if begin else "") + marked[begin:end] + ("…" if end < len(marked) else "")


class _SQLiteIndex:
    """The queries of one backend. `LanceDBIndex` answers the same calls; every rule above the
    candidates is shared. Rows are (citation, path, heading, body, aliases, snippet)."""

    def __init__(self, con: sqlite3.Connection):
        self.con = con

    def select(self, inputs: dict[str, dict], eligible: list[str]) -> None:
        self.scope = json.dumps(eligible)

    def matches(self, query: str, limit: int | None) -> Iterable[tuple]:
        return self.con.execute(SEARCH, (fts_query(query, False), self.scope, -1 if limit is None else limit))

    def nearest(self, vector: bytes, budget: int) -> list[str]:
        """Citations by exact cosine distance over the eligible rows, ties by citation. vec0 cuts a tie
        arbitrarily, so its answer counts only if it reaches past the last distance that is kept."""
        _load_vec0(self.con)
        for k in (min(budget + 1, KNN_LIMIT), KNN_LIMIT):
            rows = self.con.execute(NEAREST, (vector, k, self.scope)).fetchall()
            if len(rows) < k or len(rows) > budget and rows[-1][1] > rows[budget - 1][1]:
                return [citation for citation, _ in rows[:budget]]
        # A tie or limit beyond KNN_LIMIT: compare every eligible row, slower but still inside SQLite.
        return [citation for citation, in self.con.execute(NEAREST_SCAN, (self.scope, vector, budget))]

    def passages(self, citations: list[str]) -> Iterable[tuple]:
        """Rows without a match; the snippet is the start of the passage."""
        return self.con.execute(
            "SELECT t.citation, t.path, p.heading, p.body, p.aliases, substr(p.body, 1, 140) FROM targets t"
            " JOIN passages p ON p.rowid = t.id WHERE t.citation IN (SELECT value FROM json_each(?))",
            (json.dumps(citations),))

    def worded(self, words: str, citations: list[str]) -> dict[str, str]:
        """Which of these passages match a word, with that snippet."""
        return dict(self.con.execute(
            "SELECT t.citation, snippet(passages, 1, '>>', '<<', '…', 16) FROM passages p"
            " CROSS JOIN targets t ON t.id = p.rowid WHERE passages MATCH ?"
            " AND t.citation IN (SELECT value FROM json_each(?))", (fts_query(words, False), json.dumps(citations))))


def _ranked(index: Any, query: str, limit: int) -> list[tuple]:
    """(citation, path, heading, snippet). Literal identifiers come first, then plain-word matches."""
    codes = exact_terms(query)
    if not codes:
        return [(c, path, heading, snippet) for c, path, heading, _, _, snippet in index.matches(query, limit)]
    # Not limited by the backend: a literal match may rank behind any number of other spellings.
    rows = list(islice(((c, path, heading, literal_snippet(body, codes))
                        for c, path, heading, body, aliases, _ in index.matches(query, None)
                        if any(literal_match(f"{heading}\n{body}\n{aliases}", code) for code in codes)), limit))
    words = " ".join(term for term in query.split() if not exact_terms(term))
    if words and len(rows) < limit:
        taken = {row[0] for row in rows}
        rows += [(c, path, heading, snippet) for c, path, heading, _, _, snippet
                 in index.matches(words, limit + len(taken)) if c not in taken]
    return rows[:limit]


def fuse(lexical: list[str], vector: list[str]) -> list[str]:
    """Reciprocal rank fusion of the whole union; ties by lexical rank, then citation."""
    ranks = [{citation: rank for rank, citation in enumerate(branch, 1)} for branch in (lexical, vector)]
    return sorted(ranks[0].keys() | ranks[1].keys(), key=lambda citation: (
        -sum(1 / (60 + branch[citation]) for branch in ranks if citation in branch),
        ranks[0].get(citation, float("inf")), citation))


def _hybrid(index: Any, query: str, vector: bytes, limit: int) -> list[tuple]:
    """Rows as in `_ranked`. Literal identifiers are put first after fusion, before the limit."""
    budget = max(BRANCH, limit)
    found = {row[0]: row[1:] for row in index.matches(query, budget)}
    lexical, nearest = list(found), index.nearest(vector, budget)
    found |= {row[0]: row[1:] for row in index.passages([c for c in nearest if c not in found])}
    order = fuse(lexical, nearest)
    snippets = {citation: row[-1] for citation, row in found.items()}
    if codes := exact_terms(query):
        literal = [c for c in order if any(literal_match("\n".join(found[c][1:4]), code) for code in codes)]
        words = " ".join(term for term in query.split() if re.search(r"\w", term) and not exact_terms(term))
        # Another spelling of an identifier is neither a match nor marked as one.
        worded = index.worded(words, order)
        snippets = {c: found[c][2][:140] for c in order} | worded
        snippets |= {c: literal_snippet(found[c][2], codes) for c in literal}
        others = worded.keys() | set(nearest) if words else set()
        order = literal + [c for c in order if c in others and c not in literal]
    return [(c, *found[c][:2], snippets[c]) for c in order[:limit]]


def _read_sqlite(vault: Path, answer: Callable[[object, Any], tuple]) -> tuple:
    """`answer(build record, index)` on a read-only connection."""
    hint = refresh_hint("sqlite")
    db = vault / SQLITE_SEARCH_DB
    if not db.is_file():
        raise KnowflakeError("index_unavailable", f"no sqlite search index yet; {hint}")
    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
            records = con.execute("SELECT binding FROM build LIMIT 2").fetchall()
            return answer(records[0][0] if len(records) == 1 else None, _SQLiteIndex(con))
    except sqlite3.Error as exc:
        raise KnowflakeError("index_unavailable", f"the sqlite search index is unreadable ({exc}); {hint}") from None


def select_rows(index: Any, inputs: dict[str, dict], preferences: dict[str, str], query: str, limit: int,
                show_all: bool, source_id: str | None, capture_id: str | None, history: bool,
                encode: Callable[[str], bytes] | None) -> tuple[list[str], list[tuple]]:
    """(eligible capture paths, ranked rows) of a local or published index. Eligibility applies before every
    candidate limit; with `encode` the search is hybrid."""
    eligible = [
        path for path, item in inputs.items()
        if (show_all or item["status"] not in ("deprecated", "replaced"))
        and source_id in (None, item["source_id"])
        and (item["capture_id"] == capture_id if capture_id is not None else
             history or preferences.get(item["source_id"], item["capture_id"]) == item["capture_id"])]
    index.select(inputs, eligible)
    return eligible, (_ranked(index, query, limit) if encode is None else _hybrid(index, query, encode(query), limit))


def search_hits(vault: Path, rows: list[tuple], inputs: dict[str, dict], preferences: dict[str, str],
                captures: _SearchCaptures) -> list[SearchHit]:
    """The hits of these rows; review state and warnings come from the capture files in `vault`."""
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
    return hits


def miss_warnings(vault: Path, eligible: list[str], captures: _SearchCaptures) -> tuple[str, ...]:
    """The known limits of the captures that a scoped search looked at in vain."""
    return tuple(dict.fromkeys(w for path in eligible for w in captures.limits(vault / path)))


def search_passages(vault: Path, backend: str, query: str, limit: int, show_all: bool, source_id: str | None,
                    capture_id: str | None, history: bool, mode: str = "text",
                    model: str | Path | None = None) -> PassageSearchResult:
    """Read-only search over the refreshed index, scoped by the live source records. Only `hybrid`
    loads the model and the vectors."""
    check_mode(mode, model)
    require_complete(vault)
    identity = bundle_id(vault)
    if limit < 1:
        raise ValueError("--limit must be at least 1")
    captures = _SearchCaptures()
    # Before the index: a broken preference is not repaired by a refresh.
    preferences = source_preferences(vault, current=capture_id is None and not history,
                                     validate=captures.validate)

    encode = None if model is None else lambda text, directory=model: LocalE5(directory).query(text)

    def answer(record: object, index: Any) -> tuple[dict[str, dict], list[str], list[tuple]]:
        binding = stored_binding(record, backend, identity)
        inputs = binding["inputs"]
        _check_current(vault, inputs, backend)
        if encode:
            check_vectors(binding, backend)
        return inputs, *select_rows(index, inputs, preferences, query, limit, show_all, source_id, capture_id,
                                    history, encode)

    if backend == "lancedb":
        from .retrieval_lancedb import read_lancedb
        inputs, eligible, rows = read_lancedb(vault, answer)
    else:
        inputs, eligible, rows = _read_sqlite(vault, answer)
    hits = search_hits(vault, rows, inputs, preferences, captures)
    scoped = source_id is not None or capture_id is not None
    return PassageSearchResult(hits, warnings=miss_warnings(vault, eligible, captures) if scoped and not hits else (),
                               backend=backend, mode=mode, analyzer=ANALYZERS[backend])
