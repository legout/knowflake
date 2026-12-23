"""LanceDB storage of the optional passage search. `retrieval` imports it only for that backend.

`search-lancedb/` holds one `<name>.lance` table and `<name>.json` build record per build, and
`current.json`, which names the build that searches read and every build a refresh ever started
and has not yet deleted. Replacing that file is the only step a reader can see."""

from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from pathlib import Path
from typing import Any

from .common import LANCEDB_SEARCH_DIR, KnowflakeError
from .embedding import DIMENSIONS, LocalE5
from .index import exact_terms
from .retrieval import literal_snippet, refresh_hint

RECORD, TEMP = "current.json", ".current.json.tmp"
NAME_RE = re.compile(r"[0-9a-f]{32}")
BATCH = 256  # Passages encoded or read at a time.


def require_lancedb() -> Any:
    try:
        import lancedb
    except ImportError:
        raise KnowflakeError("index_unavailable", "the lancedb backend needs the optional packages of "
                             "knowflake[lancedb], or knowflake[lancedb-hybrid] for hybrid search") from None
    return lancedb


@contextmanager
def _engine(problem: str) -> Iterator[None]:
    """LanceDB raises plain built-in exceptions whose text holds local paths; only the type is named."""
    try:
        yield
    except (KnowflakeError, UnicodeEncodeError):  # The latter is an unusable query, not an index.
        raise
    except Exception as exc:
        raise KnowflakeError("index_unavailable", f"the lancedb search index {problem} ({type(exc).__name__}); "
                             f"{refresh_hint('lancedb')}") from None


def _builds(directory: Path) -> tuple[str, list[str]]:
    """(current build or "", every recorded build). Anything without a valid record is not ours."""
    foreign = KnowflakeError("index_unavailable", f"{directory.name} is not a Knowflake search index, or its "
                             f"{RECORD} is damaged; it was left alone. Move or delete it yourself, then refresh")
    if directory.is_symlink():
        raise foreign
    try:
        record = json.loads((directory / RECORD).read_bytes())
        current, builds = record["current"], record["builds"]
        if (isinstance(builds, list) and all(isinstance(n, str) and NAME_RE.fullmatch(n) for n in builds)
                and (current == "" or current in builds)):
            return current, builds
    except FileNotFoundError:
        # Absent, empty, or killed before the first record.
        if not directory.exists() or not set(os.listdir(directory)) - {TEMP}:
            return "", []
    except (OSError, ValueError, RecursionError, KeyError, TypeError):
        pass
    raise foreign


def _record(directory: Path, current: str, builds: list[str]) -> None:
    temp = directory / TEMP
    temp.unlink(missing_ok=True)
    with temp.open("x", encoding="utf-8") as stream:
        json.dump({"current": current, "builds": builds}, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, directory / RECORD)


def _sweep(directory: Path) -> None:
    """Delete recorded builds other than the current one. What cannot be deleted stays recorded."""
    current, builds = _builds(directory)
    kept = []
    for name in builds:
        table, binding = directory / f"{name}.lance", directory / f"{name}.json"
        if name != current:
            shutil.rmtree(table, ignore_errors=True)
            with suppress(OSError):
                binding.unlink(missing_ok=True)
        if name == current or table.exists() or binding.exists():
            kept.append(name)
    if kept != builds:
        _record(directory, current, kept)


def build_table(directory: Path, name: str, paths: list[str], entries: list[tuple[tuple[str, ...], tuple]],
                encoder: LocalE5 | None) -> None:
    """Write one complete, indexed table into `directory`; LanceDB's own exceptions pass through."""
    lancedb = require_lancedb()
    from lancedb.index import FTS
    from lancedb.pydantic import LanceModel, Vector

    class Passage(LanceModel):
        id: int
        capture: int  # Position of the capture's path in the sorted inputs of the build record.
        citation: str
        heading: str
        body: str
        aliases: str
        text: str  # The searched representation.

    class EncodedPassage(Passage):
        vector: Vector(DIMENSIONS)  # type: ignore[valid-type]

    captures = {path: number for number, path in enumerate(paths)}
    failed: list[KnowflakeError] = []

    def batches() -> Iterator[list[dict]]:
        for start in range(0, len(entries), BATCH):
            batch = []
            for number, (row, target) in enumerate(entries[start:start + BATCH], start + 1):
                heading, body, aliases = row[-3:]
                item: dict[str, Any] = {"id": number, "capture": captures[row[0]], "citation": target[0],
                                        "heading": heading, "body": body, "aliases": aliases,
                                        "text": "\n".join(filter(None, (heading, body, aliases)))}
                if encoder:
                    try:
                        item["vector"] = _floats(encoder.passage(heading, body))
                    except KnowflakeError as exc:
                        failed.append(exc)  # LanceDB would replace it by its own exception.
                        raise
                batch.append(item)
            yield batch

    try:
        table = lancedb.connect(directory).create_table(
            name, data=batches(), schema=EncodedPassage if encoder else Passage)
    except Exception:
        if failed:
            raise failed[0] from None
        raise
    # Phrases need positions; long identifiers must not be dropped. Keep in step with ANALYZERS.
    table.create_index("text", config=FTS(
        with_position=True, base_tokenizer="simple", language="English", stem=True,
        remove_stop_words=False, ascii_folding=True, max_token_length=None))


def write_lancedb(vault: Path, binding: str, paths: list[str], entries: list[tuple[tuple[str, ...], tuple]],
                  encoder: LocalE5 | None) -> None:
    """Build a complete new table next to the current one, then switch to it."""
    directory = vault / LANCEDB_SEARCH_DIR
    _builds(directory)  # Refuses a foreign file or directory before anything is written.
    directory.mkdir(exist_ok=True)
    _sweep(directory)  # What a killed refresh left.
    current, builds = _builds(directory)
    name = uuid.uuid4().hex
    # Recorded before it exists, so the next refresh can delete it if this one is killed.
    _record(directory, current, [*builds, name])
    try:
        ignore = directory / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
        with _engine("could not be built"):
            build_table(directory, name, paths, entries, encoder)
        (directory / f"{name}.json").write_text(binding, encoding="utf-8")
        _record(directory, name, [*builds, name])
    finally:
        with suppress(OSError):  # The outcome stands; the next refresh deletes the rest.
            _sweep(directory)


def _floats(vector: bytes) -> list[Any]:
    return memoryview(vector).cast("f").tolist()


class LanceDBIndex:
    """The queries `retrieval` needs, over one immutable table. Only numbers enter a filter, and user
    text only query objects, so neither is ever parsed as LanceDB syntax. `engine` turns LanceDB's
    exceptions into those of the caller."""

    def __init__(self, table: Any, engine: Callable[[str], AbstractContextManager[None]] = _engine):
        self.table, self.engine = table, engine
        self.ids: dict[str, int] = {}  # Of the citations returned so far.

    def select(self, inputs: dict[str, dict], eligible: list[str]) -> None:
        self.paths = sorted(inputs)
        chosen = set(eligible)
        numbers = [str(number) for number, path in enumerate(self.paths) if path in chosen]
        self.scope = f"capture IN ({', '.join(numbers)})" if numbers else ""

    def _best(self, search: Callable[[], Any], score: str, sign: int, scope: str, limit: int | None) -> list[str]:
        """Citations by score, ties by citation. LanceDB cuts a tie arbitrarily, so its answer counts
        only if it reaches past the last score that is kept."""
        with self.engine("is unreadable"):
            total = self.table.count_rows()
            kept = total if limit is None else min(limit, total)
            size = kept + 1
            while True:
                rows = (search().where(scope, prefilter=True).select(["id", "citation", score])
                        .limit(size).to_list())
                rows.sort(key=lambda row: (sign * row[score], row["citation"]))
                if len(rows) < size or rows[-1][score] != rows[kept - 1][score]:
                    break
                size *= 4
        self.ids |= {row["citation"]: row["id"] for row in rows[:kept]}
        return [row["citation"] for row in rows[:kept]]

    def _lexical(self, query: str, scope: str, limit: int | None) -> list[str]:
        """As in FTS5, any term may match; an identifier matches as the phrase of its parts."""
        from lancedb.query import BooleanQuery, MatchQuery, Occur, PhraseQuery
        parts: list[Any] = [PhraseQuery(code, "text") for code in exact_terms(query)]  # type: ignore[call-arg]
        if words := " ".join(_words(query)):
            parts.append(MatchQuery(words, "text"))  # type: ignore[call-arg]
        if not parts or not scope:
            return []
        terms = BooleanQuery([(Occur.SHOULD, part) for part in parts])
        return self._best(lambda: self.table.search(terms, query_type="fts"), "_score", -1, scope, limit)

    def matches(self, query: str, limit: int | None) -> Iterable[tuple]:
        found, words = self._lexical(query, self.scope, limit), _words(query)
        for start in range(0, len(found), BATCH):
            for *row, snippet in self.passages(found[start:start + BATCH]):
                yield (*row, literal_snippet(row[3], words) if words else snippet)

    def nearest(self, vector: bytes, budget: int) -> list[str]:
        if not self.scope:
            return []
        query = _floats(vector)
        return self._best(lambda: self.table.search(query, vector_column_name="vector", query_type="vector")
                          .distance_type("cosine").bypass_vector_index(), "_distance", 1, self.scope, budget)

    def passages(self, citations: list[str]) -> Iterable[tuple]:
        if not citations:
            return []
        with self.engine("is unreadable"):
            rows = {row["citation"]: row for row in self.table.search().where(self._only(citations)).select(
                ["capture", "citation", "heading", "body", "aliases"]).limit(len(citations)).to_list()}
            return [(c, self.paths[rows[c]["capture"]], *(rows[c][key] for key in ("heading", "body", "aliases")),
                     rows[c]["body"][:140]) for c in citations]

    def worded(self, words: str, citations: list[str]) -> dict[str, str]:
        found = self._lexical(words, self._only(citations), None) if citations else []
        return {row[0]: literal_snippet(row[3], _words(words)) for row in self.passages(found)}

    def _only(self, citations: list[str]) -> str:
        return f"id IN ({', '.join(str(self.ids[citation]) for citation in citations)})"


def _words(query: str) -> list[str]:
    """The plain words of a query, without its identifiers."""
    return [word for term in query.split() if re.search(r"\w", term) and not exact_terms(term)
            for word in [term.strip(".,;:!?()[]\"'")]]


def read_lancedb(vault: Path, answer: Callable[[object, Any], tuple]) -> tuple:
    """`answer(build record, index)` on the current build, without a lock. If a refresh switched
    builds meanwhile, the one that was read may be half deleted, so its answer or error does not count."""
    lancedb = require_lancedb()
    directory = vault / LANCEDB_SEARCH_DIR
    name = _builds(directory)[0]
    while True:
        if not name:
            raise KnowflakeError("index_unavailable", f"no lancedb search index yet; {refresh_hint('lancedb')}")
        result, failure = (), None
        try:
            try:
                record = (directory / f"{name}.json").read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                record = None
            with _engine("is unreadable"):
                table = lancedb.connect(directory).open_table(name)
            result = answer(record, LanceDBIndex(table))
        except KnowflakeError as exc:
            failure = exc
        latest = _builds(directory)[0]
        if latest == name:
            if failure:
                raise failure
            return result
        name = latest
