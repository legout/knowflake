"""Read-only evidence from one committed publication, without a local bundle or its search index.

Every call follows one chain of digests: `current.json`, the catalog it names, the manifest of the selected
publication, then only the files that the citation needs. The evidence itself is evaluated by the code for a
working bundle, on a private temporary copy of exactly those files."""

from __future__ import annotations

import hashlib
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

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
from .publication import Destination, parse_target
from .publication_s3 import CURRENT, MAX_BYTES, TOTAL, Store, catalog_entries
from .reader import PassageEvidence, passage_evidence

CURRENT_BYTES = 64 * 1024  # The current record has four short fields.
MALFORMED = (LookupError, TypeError, ValueError, AttributeError, RecursionError)  # From unexpected JSON shapes.


@dataclass(frozen=True)
class PublishedEvidence(PassageEvidence):
    """Passage evidence as one publication shows it: `preferred` and `warnings` are those of that publication.
    `original_status` is also withheld, for an archived original that was not published. `verified_now` says
    that this call checked all published material of the evidence, never a withheld original."""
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
        super().__init__(destination)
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
    identity, entry = _selected(store, version, bundle)
    publication_id = entry["publication_id"]
    root = f"publications/{publication_id}"
    manifest, problem = store.record(f"{root}/manifest.json", MAX_BYTES, entry["manifest_sha256"])
    if problem or manifest.get("bundle_id") != identity or any(
            manifest.get(key) != entry[key] for key in ("publication_id", "operation_id", "fingerprint")):
        raise _damaged("its manifest is missing or names something else")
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


def _selected(store: _Reader, version: str | None, bundle: str) -> tuple[str, dict]:
    """The bundle ID and the catalog entry of the current publication, or of the pinned one."""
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
    if identity != bundle:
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
