"""Read-only evidence and search of one committed publication, without a local bundle.

Every call follows one chain of digests: `current.json`, the catalog it names, the manifest of the selected
publication, then only the files that the citation or the hits need. These are evaluated by the code for a
working bundle, on a private temporary copy of exactly those files. Evidence never needs the search index;
a search reads that table in place, and only as an aid for finding passages."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from .common import (
    BUNDLE_FILE,
    CITATION_RE,
    SHA256_RE,
    SOURCE_ID_RE,
    UUID_RE,
    KnowflakeError,
    is_bundle,
    read_record,
    stored_passage,
    write_new_record,
)
from .embedding import LocalE5
from .index import _SearchCaptures
from .publication import BACKEND, Destination, parse_target
from .publication_s3 import (
    CURRENT,
    MAX_BYTES,
    TABLE,
    TOTAL,
    Store,
    Unlisted,
    catalog_entries,
)
from .reader import PassageEvidence, passage_evidence
from .retrieval import (
    ANALYZERS,
    PassageSearchResult,
    check_mode,
    check_vectors,
    miss_warnings,
    search_hits,
    select_rows,
    stored_binding,
)
from .retrieval_lancedb import LanceDBIndex, require_lancedb

CURRENT_BYTES = 64 * 1024  # The current record has four short fields.
UNKNOWN = 1000  # Unknown objects read past in a publication's folder before only the needed ones are asked for.
# Allow for LanceDB retries and a diagnostic read within 90 seconds of a stall.
READ_STALL = 14
# What LanceDB lists itself, below the index folder, to open the table (0.42.1, seen on the wire).
NATIVE_LISTINGS = ("__manifest/_versions", f"{TABLE}.lance/_versions")
MALFORMED = (LookupError, TypeError, ValueError, AttributeError, RecursionError)  # From unexpected JSON shapes.


@dataclass(frozen=True)
class PublishedEvidence(PassageEvidence):
    """Passage evidence as one publication shows it: `preferred` and `warnings` are those of that publication.
    `original_status` is also withheld, for an archived original that was not published. `verified_now` says
    that this call checked all published material of the evidence, never a withheld original."""
    bundle_id: str = ""
    publication_id: str = ""


@dataclass
class PublishedSearchResult(PassageSearchResult):
    """A passage search of one publication, named even without a hit. Give `publication_id` as `version` to
    repeat it or to resolve its hits as they were."""
    bundle_id: str = ""
    publication_id: str = ""


class Publication:
    """The publications of one trusted S3 destination. Without `version` every call reads the current one
    afresh; with it, every call reads that committed publication. Creating this sends no request."""

    def __init__(self, target: str, version: str | None = None):
        self._destination = parse_target(target)
        if version is not None and (not isinstance(version, str) or not UUID_RE.fullmatch(version)):
            raise KnowflakeError("invalid_request", "the publication ID must be a lowercase UUID")
        self._version = version

    def resolve(self, citation: str, verify: bool = False) -> PublishedEvidence:
        """The evidence of a `knowflake://` citation from one publication, never from another version, place or
        bundle. `verify=True` also hashes a published original and figure image now. Needs `knowflake[s3]`."""
        # Errors leave here without their cause, which holds temporary paths or data of the store.
        try:
            match = CITATION_RE.fullmatch(citation) if isinstance(citation, str) else None
            if not match:
                raise KnowflakeError("invalid_citation", "expected knowflake://<bundle>/<capture>/<passage>")
            return _resolve(_Reader(self._destination), self._version, citation, match[1], match[2], verify)
        except KnowflakeError as exc:
            code, message = exc.code, str(exc)
        except OSError as exc:
            code, message = "invalid_environment", (f"the evidence could not be checked in the temporary directory "
                                                    f"({type(exc).__name__}); check its space and permissions, or set TMPDIR")
        raise KnowflakeError(code, message)

    def search(self, query: str, *, limit: int = 5, show_all: bool = False, source_id: str | None = None,
               capture_id: str | None = None, history: bool = False, mode: str = "text",
               model: str | Path | None = None) -> PublishedSearchResult:
        """Passages of one publication, by the rules and with the options of a local search with
        `backend="lancedb"`. Mode "hybrid" encodes the query with the local `model` directory. Needs
        `knowflake[s3,lancedb]`, or `knowflake[s3,lancedb-hybrid]` with a model, and permission to read and list."""
        try:
            check_mode(mode, model)
            if type(limit) is not int or limit < 1:
                raise KnowflakeError("invalid_request", "the limit must be at least 1")
            try:
                query.encode("utf-8")
            except (AttributeError, UnicodeEncodeError):
                raise KnowflakeError("invalid_request", "the query must be Unicode text") from None
            return _search(_Searcher(self._destination), self._version, query, limit, show_all, source_id,
                           capture_id, history, model)
        except KnowflakeError as exc:
            code, message = exc.code, str(exc)
        except OSError as exc:
            code, message = "invalid_environment", (f"the hits could not be checked in the temporary directory "
                                                    f"({type(exc).__name__}); check its space and permissions, or set TMPDIR")
        raise KnowflakeError(code, message)


def _damaged(why: str) -> KnowflakeError:
    return KnowflakeError("damaged_publication", f"the publication cannot be attested: {why}")


def _unsupported() -> KnowflakeError:
    return KnowflakeError("unsupported_publication", "the publication has a format that this version of Knowflake "
                          "does not support")


@dataclass(frozen=True)
class _File:
    """One listed object of the publication; `path` is relative to the publication folder."""
    path: str
    sha256: str
    bytes: int


class _Reader(Store):
    """Exact reads of one call. A denied or failed request is an error, never a missing object."""

    def __init__(self, destination: Destination):
        super().__init__(destination, READ_STALL)
        self.until = time.monotonic() + TOTAL

    def _refuse(self, problem: str) -> None:
        if problem == "denied":
            raise KnowflakeError("access_denied", "the store refused to read an object of the publication; check the "
                                 "credentials and their GetObject permission. Without permission to list, a store "
                                 "also refuses objects that do not exist")
        if problem not in ("", "missing", "oversized"):
            raise KnowflakeError("publication_unavailable", "the store could not be reached or did not answer as "
                                 "expected; check the endpoint, the region and the network")

    def _in_time(self) -> None:
        if time.monotonic() > self.until:
            raise KnowflakeError("publication_unavailable", "the store answered too slowly")

    def record(self, name: str, limit: int, digest: str | None = None) -> tuple[dict, str]:
        """(record, problem); the problem is only `missing`. With `digest`, only exactly those bytes are parsed."""
        self._in_time()
        (data, _), problem = self.fetched(name, limit)
        self._refuse(problem)
        if problem == "missing":
            return {}, problem
        if problem or digest is not None and hashlib.sha256(data).hexdigest() != digest:
            raise _damaged("a record does not match its digest or is too large")
        try:
            return read_record(data, "publication"), ""
        except KnowflakeError as exc:
            if exc.code == "unsupported_publication":
                raise _unsupported() from None
        except RecursionError:
            pass
        raise _damaged("a record is not readable")

    def file(self, root: str, file: _File) -> tuple[bytes, str]:
        """(bytes, status) of a listed file: available, missing or damaged. Only available bytes are returned."""
        self._in_time()
        (data, _), problem = self.fetched(f"{root}/{file.path}", file.bytes)
        self._refuse(problem)
        if problem == "missing":
            return b"", "missing"
        if problem or len(data) != file.bytes or hashlib.sha256(data).hexdigest() != file.sha256:
            return b"", "damaged"
        return data, "available"

    def status(self, root: str, file: _File, verify: bool) -> str:
        """As `file`, but without `verify` only whether the object exists."""
        if verify:
            return self.file(root, file)[1]
        self._in_time()
        problem = self.absent(f"{root}/{file.path}")
        self._refuse(problem)
        return problem or "available"


def _resolve(store: _Reader, version: str | None, citation: str, bundle: str, capture_id: str,
             verify: bool) -> PublishedEvidence:
    identity, publication_id, root, manifest = _opened(store, version, bundle)
    try:
        objects = _objects(store, root, manifest)
        source_id, bound, original = _cited(manifest, objects, capture_id)
    except KnowflakeError:
        raise
    except MALFORMED:
        raise _damaged("its manifest is malformed") from None

    texts = {}
    folder = f"sources/{source_id}/{capture_id}"
    for path in (f"sources/{source_id}/source.json", f"{folder}/capture.md", f"{folder}/capture.json"):
        texts[path], status = store.file(root, bound[path])
        if status != "available":
            raise _damaged(f"a required file is {status}")

    with tempfile.TemporaryDirectory(prefix="knowflake-evidence-", dir=_temporary()) as private:
        vault = Path(private).resolve()
        write_new_record(vault / BUNDLE_FILE, {"schema_version": 1, "bundle_id": identity})
        for path, data in texts.items():
            _put(vault / path, data)
        try:
            if read_record(texts[f"sources/{source_id}/source.json"], "source").get("source_id") != source_id:
                raise _damaged("a source record names another source")
            found = stored_passage(vault, citation)
            _, stored, passage = found
            if stored.source_id != source_id:
                raise _damaged("the capture names another source")
            target = stored.table_of(passage) or passage
            asset = ""
            if target.get("kind") == "table" and "byte_range" not in target or (
                    target.get("kind") == "figure" and ("path" in target or "sha256" in target)):
                file = bound.get(f"{folder}/{target.get('path')}")
                if file is None or file.sha256 != target.get("sha256"):
                    raise _damaged("a table or image of the capture is not listed as it is bound")
                data = b""
                if verify or target["kind"] == "table":  # As locally, a table is always hashed.
                    data, asset = store.file(root, file)
                else:
                    asset = store.status(root, file, verify)
                if asset == "damaged":  # Any other bytes; the altered ones are never used.
                    data = b"" if file.bytes else b"\0"
                if asset != "missing":
                    _put(vault / folder / target["path"], data)
            evidence = passage_evidence(vault, citation, found, verify)
        except KnowflakeError as exc:
            if exc.code.startswith("unsupported_"):
                raise _unsupported() from None
            if exc.code.startswith("unreadable_"):
                raise _damaged("a source record or companion is not readable") from None
            raise
        except MALFORMED:
            raise _damaged("a source record or companion is malformed") from None

    status = original if isinstance(original, str) else store.status(root, original, verify)
    unread = asset == "missing" or isinstance(original, _File) and status == "missing"
    return PublishedEvidence(**{**vars(evidence), "original_status": status, "verified_now": verify and not unread},
                             bundle_id=identity, publication_id=publication_id)


def _opened(store: _Reader, version: str | None, bundle: str | None = None) -> tuple[str, str, str, dict]:
    """(bundle ID, publication ID, its folder, its manifest) of the current publication, or of the pinned one."""
    identity, entry = _selected(store, version, bundle)
    publication_id = entry["publication_id"]
    root = f"publications/{publication_id}"
    manifest, problem = store.record(f"{root}/manifest.json", MAX_BYTES, entry["manifest_sha256"])
    if problem or manifest.get("bundle_id") != identity or any(
            manifest.get(key) != entry[key] for key in ("publication_id", "operation_id", "fingerprint")):
        raise _damaged("its manifest is missing or names something else")
    return identity, publication_id, root, manifest


def _selected(store: _Reader, version: str | None, bundle: str | None) -> tuple[str, dict]:
    """The bundle ID and the catalog entry; `bundle` is the one that a citation names."""
    current, problem = store.record(CURRENT, CURRENT_BYTES)
    if problem:
        raise KnowflakeError("publication_unavailable", "the destination holds no publication")
    identity, latest, digest = (current.get(key) for key in ("bundle_id", "publication_id", "catalog_sha256"))
    if not (isinstance(identity, str) and UUID_RE.fullmatch(identity) and isinstance(latest, str)
            and UUID_RE.fullmatch(latest) and isinstance(digest, str) and SHA256_RE.fullmatch(digest)):
        raise _damaged("its current record is malformed")
    catalog, problem = store.record(f"publications/{latest}/catalog.json", MAX_BYTES, digest)
    entries = None if problem else catalog_entries(catalog, identity, latest)
    if entries is None:
        raise _damaged("its catalog is missing or inconsistent")
    if bundle not in (None, identity):
        raise KnowflakeError("unknown_bundle", "the citation names another bundle than this destination")
    entry = next((e for e in entries if e["publication_id"] == (version or latest)), None)
    if entry is None:
        raise KnowflakeError("unknown_publication", "the destination has no committed publication with this ID")
    return identity, entry


def _objects(store: Store, root: str, manifest: dict) -> dict[str, _File]:
    """Every listed object by its path. A path is checked before any key is built from it."""
    objects: dict[str, _File] = {}
    for item in manifest["objects"]:
        path, digest, size = item["path"], item["sha256"], item["bytes"]
        if (not isinstance(path, str) or "\\" in path or any(part in ("", ".", "..") for part in path.split("/"))
                or not store.usable_key(f"{root}/{path}")):
            raise _damaged("its manifest lists an invalid path")
        if (path in objects or not SHA256_RE.fullmatch(digest) or type(size) is not int
                or not 0 <= size <= MAX_BYTES):
            raise _damaged("its manifest has a repeated or invalid entry")
        objects[path] = _File(path, digest, size)
    return objects


def _cited(manifest: dict, objects: dict[str, _File], capture_id: str) -> tuple[str, dict[str, _File], _File | str]:
    """The source of the cited capture, its files by bundle path, and its original: the published file or,
    without one, its status."""
    found = [(source, capture) for source in manifest["sources"] for capture in source["captures"]
             if capture["capture_id"] == capture_id]
    if not found:
        raise KnowflakeError("unknown_capture", "the cited capture is not in this publication")
    source, capture = found[0]
    source_id, folder = source["source_id"], f"sources/{source['source_id']}/{capture_id}"
    if len(found) > 1 or not SOURCE_ID_RE.fullmatch(source_id):
        raise _damaged("its manifest repeats a capture or has an invalid source ID")
    bound: dict[str, _File] = {}
    for item in (source["record"], *capture["files"]):
        file = objects.get(f"files/{item['path']}")
        if file is None or item["path"] in bound or (item["sha256"], item["bytes"]) != (file.sha256, file.bytes):
            raise _damaged("its manifest lists a file inconsistently")
        bound[item["path"]] = file
    if not {f"sources/{source_id}/source.json", f"{folder}/capture.md", f"{folder}/capture.json"} <= set(bound):
        raise _damaged("its manifest omits a required file")
    status, digest = capture["original"]["status"], capture["original"]["sha256"]
    if status != "included":
        return source_id, bound, {"not_retained": "not_archived", "withheld": "withheld", "missing": "missing",
                                  "damaged": "damaged"}[status]
    # Captures can share one approved original, which is then published once.
    original = next((file for path, file in objects.items() if file.sha256 == digest
                     and PurePosixPath(path).parts[:2] in (("files", "_raw"), ("files", "raw"))), None)
    if original is None:
        raise _damaged("its manifest omits an included original")
    return source_id, bound, original


def _put(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _temporary() -> str:
    """The temporary directory, but neither inside a bundle nor the working directory that Python falls back to."""
    base = Path(tempfile.gettempdir()).resolve()
    usual = (os.environ.get("TMPDIR"), os.environ.get("TEMP"), os.environ.get("TMP"), "/tmp", "/var/tmp")
    if (any(is_bundle(folder) for folder in (base, *base.parents))
            or base == Path.cwd() and base not in {Path(name).resolve() for name in usual if name}):
        raise KnowflakeError("invalid_environment", "no temporary directory outside a bundle and the working "
                             "directory is usable; set TMPDIR")
    return str(base)


def _broken(source_id: str) -> KnowflakeError:
    return KnowflakeError("broken_preference", f"the published preferred capture of source {source_id!r} is missing or "
                          "altered; the author can publish again. A search with history or of one capture may still work")


def _unusable(why: str) -> KnowflakeError:
    return KnowflakeError("index_unavailable", f"the search index of the publication cannot be used: {why}. Known "
                          "citations still resolve; the author can publish again")


class _Searcher(_Reader):
    """Adds the published LanceDB table, opened afresh and only read."""
    NEEDS = ("searching a publication needs the optional packages of knowflake[s3,lancedb], or "
             "knowflake[s3,lancedb-hybrid] with a model")

    def __init__(self, destination: Destination):
        super().__init__(destination)
        try:
            self.lancedb = require_lancedb()
        except KnowflakeError:
            raise KnowflakeError("publication_unavailable", self.NEEDS) from None

    def listed(self, root: str, folder: str, limit: int) -> list[tuple[str, int]] | None:
        """(path below `root`, size) of all objects in `folder`, or None if a key there is impossible or
        there are more than `limit`."""
        self._in_time()
        found = []
        try:
            for path, size in self.entries(root + folder):
                if len(found) == limit:
                    return None
                found.append((f"{folder}/{path}".lstrip("/"), size))
        except Unlisted as exc:
            if exc.problem == "denied":
                raise KnowflakeError("access_denied", "the store refused to list the publication; a search needs "
                                     "ListBucket for the prefix as well as GetObject") from None
            if exc.problem == "foreign":
                return None
            self._refuse("failed")
        return found

    def check_preferences(self, root: str, objects: dict[str, _File],
                          preferred: dict[str, list[_File]]) -> list[tuple[str, int]] | None:
        """Every file of these preferred captures must be there with its listed size; `preferred` is by source
        ID. Returns the listing of the index folder, which the same request answers."""
        found = self.listed(root, "", len(objects) + UNKNOWN) if preferred else None
        present = set(found or ())
        for source_id, files in preferred.items():
            # Unknown objects outside the index may prevent the listing, but never a search.
            if any(self.file(root, file)[1] != "available" if found is None else (file.path, file.bytes) not in present
                   for file in files):
                raise _broken(source_id)
        if found is None:
            return self.listed(root, "/index", len(objects))
        # The client drops the slash of the folder object `index/`.
        return [(path, size) for path, size in found if path == "index" or path.startswith("index/")]

    def check_index(self, listed: list[tuple[str, int]] | None, files: dict[str, _File]) -> None:
        """The index folder holds exactly the listed objects, each with its listed size. One with other bytes
        of the same size is not noticed here."""
        missing = {file.path: file.bytes for file in files.values()}
        if listed is None or any(missing.pop(path, None) != size for path, size in listed):
            raise _unusable("it holds an altered or unknown object")
        if missing:
            raise _unusable("an object is missing")

    def open_index(self, root: str, files: dict[str, _File]) -> LanceDBIndex:
        @contextmanager
        def engine(_: str) -> Iterator[None]:
            self._in_time()
            try:
                yield
            except (KnowflakeError, UnicodeEncodeError):
                raise
            except Exception:  # LanceDB tells the cause only in prose. Repeating its requests tells it reliably.
                for folder in NATIVE_LISTINGS:
                    self.listed(root, f"/index/{folder}", len(files))
                for file in files.values():
                    if (status := self.file(root, file)[1]) != "available":
                        raise _unusable(f"an object is {status}") from None
                raise KnowflakeError("publication_unavailable", "reading the search index failed, although its objects "
                                     "are intact; check the network and repeat the call") from None

        with engine(""):
            database = self.lancedb.connect(self.lance_uri(f"{root}/index"), storage_options=self.lance_options())
            return LanceDBIndex(database.open_table(TABLE), engine)


def _search(store: _Searcher, version: str | None, query: str, limit: int, show_all: bool, source_id: str | None,
            capture_id: str | None, history: bool, model: str | Path | None) -> PublishedSearchResult:
    encoder = None if model is None else LocalE5(model)  # Before the first request.
    identity, publication_id, root, manifest = _opened(store, version)
    try:
        objects = _objects(store, root, manifest)
        captures = {f"sources/{source['source_id']}/{capture['capture_id']}/capture.md":
                    (source["source_id"], capture["capture_id"])
                    for source in manifest["sources"] for capture in source["captures"]}
        preferences = {source["source_id"]: source["preferred_capture_id"] for source in manifest["sources"]
                       if source["preferred_capture_id"] is not None}
        if not set(preferences.items()) <= set(captures.values()):
            raise _damaged("a preferred capture is not part of it")
        # As locally, a preference matters only to a search that follows it.
        current = {} if history or capture_id is not None else preferences
        preferred = {source["source_id"]: [objects[f"files/{item['path']}"] for item in (source["record"], *capture["files"])]
                     for source in manifest["sources"] for capture in source["captures"]
                     if current.get(source["source_id"]) == capture["capture_id"]}
    except KnowflakeError:
        raise
    except MALFORMED:
        raise _damaged("its manifest is malformed") from None

    listed = store.check_preferences(root, objects, preferred)  # Before the index, as locally.
    table = manifest.get("table")
    if not isinstance(table, dict) or table.get("path") != f"index/{TABLE}.lance":
        raise _unusable("its description is malformed")
    remedy = "the author must publish again with this version of Knowflake"
    binding = stored_binding(json.dumps(table.get("build")), BACKEND, identity, remedy)
    if encoder:
        check_vectors(binding, BACKEND, f"{remedy} and the local model")
    inputs = binding["inputs"]
    if {path: (item["source_id"], item["capture_id"]) for path, item in inputs.items()} != captures:
        raise _unusable("it was built from other captures")
    files = {path: file for path, file in objects.items() if path.startswith("index/")}
    store.check_index(listed, files)
    index = store.open_index(root, files)
    with index.engine(""):
        count = index.table.count_rows()
    if count != table.get("targets"):
        raise _unusable("its number of passages is not the published one")
    eligible, rows = select_rows(index, inputs, preferences, query, limit, show_all, source_id, capture_id, history,
                                 encoder and encoder.query)

    with tempfile.TemporaryDirectory(prefix="knowflake-search-", dir=_temporary()) as private:
        vault, checked = Path(private).resolve(), _SearchCaptures()
        scoped = source_id is not None or capture_id is not None
        concerned: dict[str, set[str]] = {path: set() for path in eligible} if scoped and not rows else {}
        for citation, path, _, _ in rows:
            match = CITATION_RE.fullmatch(citation)
            if not match or path not in eligible or (match[1], match[2]) != (identity, inputs[path]["capture_id"]):
                raise _unusable("it names a passage outside the searched captures")
            concerned.setdefault(path, set()).add(match[3])
        for path, passages in concerned.items():
            try:
                _fetch(store, root, manifest, objects, vault, path, passages, checked.validate)
            except KnowflakeError as exc:
                source = inputs[path]["source_id"]
                if exc.code == "damaged_publication" and current.get(source) == inputs[path]["capture_id"]:
                    raise _broken(source) from None
                raise
        hits = search_hits(vault, rows, inputs, preferences, checked)
        warnings = miss_warnings(vault, list(concerned), checked) if not hits else ()
    return PublishedSearchResult(hits, warnings=warnings, backend=BACKEND, mode="hybrid" if encoder else "text",
                                 analyzer=ANALYZERS[BACKEND], bundle_id=identity, publication_id=publication_id)


def _fetch(store: _Reader, root: str, manifest: dict, objects: dict[str, _File], vault: Path, path: str,
           passages: set[str], validate: Callable[[Path, bytes], object]) -> None:
    """Put one capture with the CSV tables of these passages and rows into `vault`, all checked by digest."""
    folder = PurePosixPath(path).parent
    try:
        source_id, bound, _ = _cited(manifest, objects, folder.name)

        def put(name: str, digest: str | None = None) -> bytes:
            file = bound.get(f"{folder}/{name}")
            if file is None or digest not in (None, file.sha256):
                raise _damaged("a table of a capture is not listed as it is bound")
            data, status = store.file(root, file)
            if status != "available":
                raise _damaged(f"a required file is {status}")
            _put(vault / folder / name, data)
            return data

        put("capture.json")
        stored: Any = validate(vault / path, put("capture.md"))
        if stored is None or (stored.source_id, stored.capture_id) != (source_id, folder.name):
            raise _damaged("a capture names something else")
        targets = {target["passage_id"]: table or target for target, table in stored.targets()}
        if not passages <= targets.keys():
            raise _unusable("it names a passage that its capture does not have")
        for table in {id(targets[passage]): targets[passage] for passage in sorted(passages)}.values():
            if table.get("kind") == "table" and "byte_range" not in table:
                put(table["path"], table.get("sha256") or "")
    except KnowflakeError as exc:
        if exc.code == "damaged_capture" or exc.code.startswith("unreadable_"):
            raise _damaged("a capture does not match its own binding") from None
        if exc.code.startswith("unsupported_"):
            raise _unsupported() from None
        raise
    except MALFORMED:
        raise _damaged("its manifest or a companion is malformed") from None
