"""The exact, explicitly selected disclosure of a bundle, computed locally and offline."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import stat
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .common import (
    INTAKE_MARKER,
    SHA256_RE,
    SOURCE_ID_RE,
    UUID_RE,
    KnowflakeError,
    _unique_keys,
    bundle_id,
    capture_info,
    check_preference,
    read_record,
    source_fields,
    visible_source,
)
from .embedding import RECIPE, model_files
from .retrieval import ANALYZERS, FORMAT, _attested
from .write import figure_status

FINGERPRINT_FORMAT = 1  # Raise when the encoding or the meaning of a bound field changes.
BACKEND = "lancedb"
TARGET_RE = re.compile(r"s3://([a-z0-9][a-z0-9.-]{1,61}[a-z0-9])/([^?#]+)(?:\?([^#]*))?")
ENDPOINT_RE = re.compile(r"([Hh][Tt][Tt][Pp][Ss]?)://(?:\[([0-9A-Fa-f:.]+)\]|([A-Za-z0-9.-]+))(?::([0-9]{1,5}))?")
HOST_RE = re.compile(r"(?!-)[a-z0-9-]{1,63}(?<!-)(?:\.(?!-)[a-z0-9-]{1,63}(?<!-))*")


@dataclass(frozen=True)
class Destination:
    """`endpoint` is None for the provider's default; no environment setting is consulted."""
    endpoint: str | None
    bucket: str
    prefix: str


@dataclass(frozen=True)
class IndexRecipe:
    backend: str
    analyzer: str
    modes: tuple[str, ...]
    vectors: dict | None


@dataclass(frozen=True)
class PreviewFile:
    """`kind` is record, reading_copy, companion, table or image."""
    path: str
    sha256: str
    bytes: int
    kind: str


@dataclass(frozen=True)
class PreviewOriginal:
    """`status` is included, withheld, not_retained, missing or damaged."""
    sha256: str | None
    status: str


@dataclass(frozen=True)
class PreviewCapture:
    capture_id: str
    title: str
    edition: str
    captured_at: str
    scope: str
    coverage: dict | None
    warnings: tuple[str, ...]
    extraction: dict | None
    files: tuple[PreviewFile, ...]
    original: PreviewOriginal


@dataclass(frozen=True)
class PreviewSource:
    source_id: str
    title: str
    addresses: tuple[dict, ...]
    preferred_capture_id: str | None
    record: PreviewFile
    captures: tuple[PreviewCapture, ...]


@dataclass(frozen=True)
class IncludedOriginal:
    """An archived original approved by digest, with every selected capture it belongs to."""
    sha256: str
    bytes: int
    captures: tuple[str, ...]


@dataclass(frozen=True)
class PublicationPreview:
    """Everything a publication of this selection would disclose. `fingerprint` binds all other
    fields; it is neither a rights clearance nor a secret scan."""
    fingerprint: str
    destination: Destination
    bundle_id: str
    index: IndexRecipe
    sources: tuple[PreviewSource, ...]
    originals: tuple[IncludedOriginal, ...]


def parse_target(target: str) -> Destination:
    """Bucket and prefix are taken literally, without percent-decoding. Messages never echo the
    value, which may hold credentials."""
    def bad(why: str) -> KnowflakeError:
        return KnowflakeError("invalid_request", f"invalid publication target: {why}")

    match = TARGET_RE.fullmatch(target) if isinstance(target, str) and target.isprintable() else None
    if not match:
        raise bad("expected s3://BUCKET/PREFIX or s3://BUCKET/PREFIX?endpoint=https://HOST[:PORT], "
                  "without credentials or a fragment")
    bucket, prefix, query = match.groups()
    if any(part in ("", ".", "..") for part in prefix.split("/")):
        raise bad("the prefix must not have empty, '.' or '..' segments")
    if query is None:
        return Destination(None, bucket, prefix)
    name, _, value = query.partition("=")
    if name != "endpoint" or "&" in value:
        raise bad("endpoint is the only parameter and may be given once")
    endpoint = _endpoint(value)
    if endpoint is None:
        raise bad("endpoint must be https://HOST[:PORT] without credentials or a path; "
                  "http is only for a loopback address")
    return Destination(endpoint, bucket, prefix)


def _endpoint(value: str) -> str | None:
    """One spelling per endpoint: lowercase, compressed IPv6, no default port. None if unsupported."""
    match = ENDPOINT_RE.fullmatch(value)
    if not match:
        return None
    scheme, ipv6, host, port = match[1].lower(), match[2], (match[3] or "").lower(), int(match[4] or 0)
    try:
        if ipv6:
            address = ipaddress.IPv6Address(ipv6)
            host, loopback = f"[{address}]", address == ipaddress.IPv6Address("::1")
        elif host.rsplit(".", 1)[-1].isdigit():  # Never a name: 127.1 or 010.0.0.1 depend on the resolver.
            loopback = ipaddress.IPv4Address(host).is_loopback
        else:
            loopback = host == "localhost"
    except ValueError:
        return None
    if (not ipv6 and not HOST_RE.fullmatch(host) or scheme == "http" and not loopback
            or match[4] and not 1 <= port <= 65535):
        return None
    return f"{scheme}://{host}" + (f":{port}" if port and port != {"https": 443, "http": 80}[scheme] else "")


def read_selection(data: bytes) -> object:
    try:
        return json.loads(data, object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError):
        raise _invalid("it is not readable JSON or repeats a key") from None


def _invalid(why: str) -> KnowflakeError:
    return KnowflakeError("selection_invalid", f"invalid selection: {why}")


def _selected(selection: object) -> tuple[dict[str, list[str]], list[str]]:
    """The sorted choices of a well-formed selection; membership is checked against the bundle later."""
    if not isinstance(selection, Mapping) or not {"sources"} <= set(selection) <= {"sources", "originals"}:
        raise _invalid("expected an object with sources and optionally originals")
    sources, originals = selection["sources"], selection.get("originals", [])
    if not isinstance(sources, Mapping) or not sources:
        raise _invalid("sources must map at least one source ID to its capture IDs")

    def unique(values: object, pattern: re.Pattern[str], what: str) -> list[str]:
        if not isinstance(values, (list, tuple)) or not all(
                isinstance(v, str) and pattern.fullmatch(v) for v in values):
            raise _invalid(f"{what} must be a list of {'SHA-256 digests' if what == 'originals' else 'capture UUIDs'}")
        if len(set(values)) != len(values):
            raise _invalid(f"{what} holds a duplicate")
        return sorted(values)

    chosen = {}
    for source_id, captures in sources.items():
        if not isinstance(source_id, str) or not SOURCE_ID_RE.fullmatch(source_id):
            raise _invalid("a source ID is malformed")
        chosen[source_id] = unique(captures, UUID_RE, f"source {source_id!r}")
        if not chosen[source_id]:
            raise _invalid(f"source {source_id!r} names no capture")
    return dict(sorted(chosen.items())), unique(originals, SHA256_RE, "originals")


@contextmanager
def _reading(vault: Path, code: str, path: Path) -> Iterator[None]:
    """A failed read becomes a stable error that names the file inside the bundle, by default `path`."""
    try:
        yield
    except OSError as exc:
        if isinstance(exc.filename, str) and Path(exc.filename).is_relative_to(vault):
            path = Path(exc.filename)
        raise KnowflakeError(code, f"{path.relative_to(vault).as_posix()}: cannot be read "
                             f"({type(exc).__name__}); check the access to this file and its folders") from None


def _regular(path: Path) -> bool:
    """Unlike `Path.is_file` on newer Python versions, denied access is an error, not an absent file."""
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


def _check_access(*paths: Path) -> None:
    """Core reports an unreadable file as a damaged capture without naming it. This opens the files,
    so it comes after every refusal that needs only names and links."""
    for path in paths:
        if _regular(path):
            path.open("rb").close()


def _refusal(vault: Path, source_id: str, capture_id: str) -> KnowflakeError | None:
    """Why no file of this capture may be opened, from names and links alone. Denied access is no
    refusal here (`os.path` never raises); the access check that follows reports it."""
    folder = vault / "sources" / source_id / capture_id
    if os.path.islink(folder) or not os.path.isdir(folder) or not visible_source(vault, folder):
        return _invalid(f"capture {capture_id} is not a capture of source {source_id!r}")
    if os.path.exists(folder / INTAKE_MARKER):
        return KnowflakeError("incomplete_capture", f"intake of capture {capture_id} did not finish; repeat it first")
    if os.path.islink(folder / "capture.md") or os.path.islink(folder / "capture.json"):
        return KnowflakeError("damaged_capture", f"{folder.relative_to(vault).as_posix()}/capture.md: "
                              "the capture must not use symlinks")
    return None


def _listed(vault: Path, path: Path, data: bytes, kind: str) -> PreviewFile:
    return PreviewFile(path.relative_to(vault).as_posix(), hashlib.sha256(data).hexdigest(), len(data), kind)


def _bound(vault: Path, path: Path, digest: object, kind: str) -> tuple[PreviewFile, bytes]:
    """Only bytes that still match their recorded digest are listed, whatever was checked earlier."""
    data = path.read_bytes()
    file = _listed(vault, path, data, kind)
    if file.sha256 != digest:
        raise KnowflakeError("damaged_capture", f"{file.path}: the {kind} does not match its binding")
    return file, data


def _archive(vault: Path, fields: dict[str, str]) -> tuple[str, int]:
    """(available, not_retained, missing or damaged, size) of the archive one capture promises."""
    kept = Path(fields.get("preserved_original", ""))
    if not kept.parts:
        return "not_retained", 0
    # Archives live nowhere else; other material is never opened as one.
    if kept.parts[0] not in ("_raw", "raw") or ".." in kept.parts:
        return "missing", 0
    path = Path(os.path.realpath(vault / kept))
    if not any(path.is_relative_to(vault / folder) for folder in ("_raw", "raw")):
        return "missing", 0
    digest, size = hashlib.sha256(), 0
    with _reading(vault, "original_unavailable", vault / kept):
        if not _regular(vault / kept):
            return "missing", 0
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
    return ("available" if digest.hexdigest() == fields.get("original_sha256") else "damaged"), size


def _capture(vault: Path, source_id: str, capture_id: str) -> tuple[PreviewCapture, dict[str, str]]:
    """One selected, finished capture with exactly the files its binding names, and its fields.
    The archive decision is still open."""
    folder = vault / "sources" / source_id / capture_id
    path, companion = folder / "capture.md", folder / "capture.json"
    name = path.relative_to(vault).as_posix()
    with _reading(vault, "damaged_capture", path):
        if refusal := _refusal(vault, source_id, capture_id):
            raise refusal
        _check_access(path, companion)
        data = path.read_bytes()
        stored = _attested(name, path, data)
        if stored is None or stored.source_id != source_id:
            raise _invalid(f"capture {capture_id} is not a structured capture of source {source_id!r}")
        listed, record = _bound(vault, companion, stored.fields.get("companion_sha256"), "companion")
        files = {name: _listed(vault, path, data, "reading_copy"), listed.path: listed}
        for passage in stored.passages:
            kind = passage.get("kind")
            if kind == "figure":
                status = figure_status(folder, passage, verify=False)
                if status == "not_supplied":
                    continue
                if status != "available":
                    raise KnowflakeError("damaged_capture", f"{name}: a required image is {status}")
            elif kind != "table" or "byte_range" in passage:  # `_attested` checked the path of a CSV table.
                continue
            file, _ = _bound(vault, folder / passage["path"], passage.get("sha256"),
                             "image" if kind == "figure" else "table")
            files[file.path] = file
    # The archive is examined once, in `_archive`.
    info = capture_info(vault, name, replace(stored, fields={**stored.fields, "preserved_original": ""}))
    extraction = read_record(record, "companion").get("extraction")
    return PreviewCapture(
        capture_id, info.title, info.edition, info.captured_at, info.scope, info.coverage, info.warnings,
        extraction if isinstance(extraction, dict) else None, tuple(files[p] for p in sorted(files)),
        PreviewOriginal(stored.fields.get("original_sha256") or None, "")), stored.fields


def _source(vault: Path, source_id: str, chosen: list[str]) -> tuple[PreviewSource, list[dict[str, str]]]:
    """The source with its selected captures, and the fields of each."""
    record = vault / "sources" / source_id / "source.json"
    with _reading(vault, "unreadable_source", record):
        if record.parent.is_symlink() or not _regular(record) or not visible_source(vault, record):
            raise _invalid(f"source {source_id!r} is not in this bundle")
        data = record.read_bytes()
    fields = read_record(data, "source")
    owner, title, addresses = source_fields(fields)
    if owner != source_id:
        raise KnowflakeError("source_path_conflict", "the source directory belongs to another source")
    preferred = fields.get("preferred_capture_id")
    if preferred is not None:
        # A preference that is no capture ID at all is as broken as one that names no usable capture.
        usable = (isinstance(preferred, str) and UUID_RE.fullmatch(preferred)
                  and _refusal(vault, source_id, preferred) is None)
        if usable and preferred not in chosen:  # Not approved, so its files stay closed.
            raise _invalid(f"source {source_id!r} has a preferred capture that is not selected")
        kept = record.parent / (preferred if usable else "")
        with _reading(vault, "broken_preference", kept / "capture.md"):
            if usable:
                _check_access(kept / "capture.md", kept / "capture.json")
            check_preference(vault, record, source_id, preferred if usable else "")  # "" is never opened.
    captures = [_capture(vault, source_id, capture_id) for capture_id in chosen]
    return PreviewSource(source_id, title, addresses, preferred, _listed(vault, record, data, "record"),
                         tuple(capture for capture, _ in captures)), [stored for _, stored in captures]


@dataclass(frozen=True)
class Inventory:
    """A preview with what only the uploader needs: the (state, size) of each capture's archive, and
    the digest of every approved archive by its bundle path."""
    preview: PublicationPreview
    archives: dict[str, tuple[str, int]]
    originals: dict[str, str]


def preview_publication(vault: Path, target: str, selection: object,
                        model: str | Path | None = None) -> PublicationPreview:
    return take_inventory(vault, target, selection, model).preview


def publication_identity(vault: Path) -> str:
    with _reading(vault, "unreadable_bundle", vault / "bundle.json"):
        identity = bundle_id(vault)
    if identity is None:
        raise KnowflakeError("unreadable_bundle", "bundle.json is missing; the bundle has no identity to publish")
    return identity


def take_inventory(vault: Path, target: str, selection: object, model: str | Path | None = None,
                   archives: Mapping[str, tuple[str, int]] | None = None) -> Inventory:
    """Read only what the selection names and what that is bound to; write nothing, contact nothing.
    A copy of the approved files lacks the archives that were not approved; `archives` is what the
    inventory of the bundle found there."""
    destination = parse_target(target)
    chosen, approved = _selected(selection)
    if model is not None:
        model_files(model)
    identity = publication_identity(vault)

    read = [_source(vault, source_id, captures) for source_id, captures in chosen.items()]
    hashed: dict[tuple, tuple[str, int]] = {}  # Captures share an archive; hash it once.
    states: dict[str, tuple[str, int]] = {}
    kept: dict[str, str] = {}
    holders: dict[str, dict[str, tuple[str, int]]] = {}
    for source, stored in read:
        for capture, fields in zip(source.captures, stored, strict=True):
            digest, key = capture.original.sha256, (fields.get("preserved_original"), capture.original.sha256)
            if archives is not None and digest not in approved:
                state = archives[capture.capture_id]
            else:
                state = hashed[key] = hashed.get(key) or _archive(vault, fields)
            states[capture.capture_id] = state
            holders.setdefault(digest or "", {})[capture.capture_id] = state
            if digest in approved and state[0] == "available":
                kept[Path(fields["preserved_original"]).as_posix()] = digest
    originals = []
    for digest in approved:
        found = dict(holders.get(digest, {}).values())
        if set(found) <= {"not_retained"}:
            raise _invalid("originals names a digest that no selected capture has archived")
        if "available" not in found:
            raise KnowflakeError("original_unavailable", f"the archived original {digest} is "
                                 f"{' or '.join(sorted(found.keys() - {'not_retained'}))}")
        originals.append(IncludedOriginal(digest, found["available"], tuple(sorted(holders[digest]))))

    def decided(capture: PreviewCapture) -> PreviewCapture:
        status = states[capture.capture_id][0]
        status = ("included" if capture.original.sha256 in approved else
                  "withheld" if status == "available" else status)
        return replace(capture, original=replace(capture.original, status=status))

    preview = PublicationPreview(
        "", destination, identity,
        IndexRecipe(BACKEND, ANALYZERS[BACKEND], ("text",) if model is None else ("text", "hybrid"),
                    None if model is None else dict(RECIPE)),
        tuple(replace(source, captures=tuple(map(decided, source.captures))) for source, _ in read),
        tuple(originals))
    return Inventory(replace(preview, fingerprint=_fingerprint(preview)), states, kept)


def _fingerprint(preview: PublicationPreview) -> str:
    """SHA-256 of one canonical JSON text: sorted keys, no spaces, ASCII escapes. All bound values are
    named, so no two inventories share an encoding. Neither local path of the call is part of it."""
    bound = {**asdict(preview), "format": FINGERPRINT_FORMAT, "search_format": FORMAT}
    del bound["fingerprint"]
    return hashlib.sha256(json.dumps(bound, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
