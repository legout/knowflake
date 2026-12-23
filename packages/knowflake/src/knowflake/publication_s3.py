"""Upload of one confirmed publication to S3, and the only code that writes to a destination. The
connection rules and `Store` also serve publication_reader.py, which only reads.

Remote layout, schema version 1 (docs/reference/cli.md, "Published objects"): `current.json` is the
only object that is ever replaced; everything else is created once below `publications/<id>/`.
An upload counts only once the catalog that `current.json` names lists it."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .common import SHA256_RE, UUID_RE, KnowflakeError, read_record
from .embedding import LocalE5
from .publication import (
    BACKEND,
    Destination,
    Inventory,
    PublicationPreview,
    _endpoint,
    parse_target,
    publication_identity,
    take_inventory,
)
from .retrieval import read_targets
from .retrieval_lancedb import build_table, require_lancedb

SCHEMA_VERSION = 1
CURRENT, TABLE = "current.json", "passages"
MAX_BYTES = 256 * 1024 * 1024  # One object is one request and is held in memory while it is sent.
KEY_BYTES = 1024  # The longest key S3 accepts.
CONNECT, STALL, TOTAL = 10, 60, 1200  # Seconds for one request.
SMALL = 4 * 1024 * 1024
LEFTOVERS = 100_000  # Objects a prefix without a current publication may hold; 1000 per list request.
REGION_RE = re.compile(r"[A-Za-z0-9-]{1,63}")  # It becomes part of the provider's host name.
RETRY = "repeat the call with the same operation ID"
# Every setting that obstore 0.12.1 or LanceDB 0.42.1 (object_store 0.14.2, lance-io 15.0.0) reads from the
# environment, with or without `aws_`, and that no option given to both clients replaces: one of them would
# apply it to the requests. Compare this with their sources when a pin changes.
UNAPPROVED = frozenset((
    "server_side_encryption", "sse_kms_key_id", "sse_bucket_key_enabled", "sse_customer_key_base64",
    "request_payer", "checksum_algorithm", "default_content_type", "user_agent", "proxy_url", "proxy_ca_certificate",
    "proxy_excludes", "disable_system_certificates", "http1_only", "http2_only", "http2_keep_alive_interval",
    "http2_keep_alive_timeout", "http2_keep_alive_while_idle", "http2_max_frame_size", "pool_idle_timeout",
    "pool_max_idle_per_host", "randomize_addresses",
    "ec2_metadata_service_endpoint"))  # Read with AWS_PROFILE: where to ask for a region.


@dataclass(frozen=True)
class PublicationResult:
    """`status` is created when this call committed the publication, reused when the operation was
    already committed; `publication_id` is then the earlier one."""
    status: str
    publication_id: str
    bundle_id: str
    operation_id: str
    fingerprint: str


def _incomplete(why: str) -> KnowflakeError:
    return KnowflakeError("publication_incomplete", f"{why}; {RETRY}")


def publish(vault: Path, target: str, selection: Callable[[], object], model: str | Path | None, expect: str,
            operation_id: str) -> PublicationResult:
    """`selection` is called only once the operation is known to be uncommitted. Errors leave here without
    their cause: those of both clients hold paths, settings or responses."""
    try:
        return _publish(vault, target, selection, model, expect, operation_id)
    except KnowflakeError as exc:
        code, message = exc.code, str(exc)
    except OSError as exc:  # Local files are used only before the switch.
        code, message = "publication_incomplete", (f"a local file operation failed ({type(exc).__name__}) and "
                                                   f"nothing was published; {RETRY}")
    raise KnowflakeError(code, message)


def _publish(vault: Path, target: str, selection: Callable[[], object], model: str | Path | None, expect: str,
             operation_id: str) -> PublicationResult:
    destination = parse_target(target)
    if not isinstance(expect, str) or not SHA256_RE.fullmatch(expect):
        raise KnowflakeError("invalid_request", "expect must be the fingerprint of the approved preview")
    if not isinstance(operation_id, str) or not UUID_RE.fullmatch(operation_id):
        raise KnowflakeError("invalid_request", "the operation ID must be a lowercase UUID")
    identity = publication_identity(vault)
    store = _Publisher(destination)

    def result(status: str, publication_id: str) -> PublicationResult:
        return PublicationResult(status, publication_id, identity, operation_id, expect)

    catalog, etag = _committed(store, identity)
    if done := _receipt(catalog, operation_id, expect):
        return result("reused", done)
    if etag is None:
        _check_unused(store, identity)
    chosen = selection()
    if Path(tempfile.gettempdir()).resolve().is_relative_to(vault):
        raise KnowflakeError("invalid_environment", "the temporary directory is inside the bundle; set TMPDIR elsewhere")
    with tempfile.TemporaryDirectory(prefix="knowflake-publish-", ignore_cleanup_errors=True) as private:
        publication_id = str(uuid.uuid4())
        root = f"publications/{publication_id}"
        work = Path(private).resolve()  # As a bundle path is, for the containment checks of the preview.
        preview, objects, record, citations = _prepare(vault, work, target, chosen, model, expect)
        manifest = _json({"schema_version": SCHEMA_VERSION, "publication_id": publication_id,
                          "operation_id": operation_id, **asdict(preview),
                          "table": {"path": f"index/{TABLE}.lance", "targets": len(citations), "build": record},
                          "objects": [{"path": path, "sha256": digest, "bytes": size}
                                      for path, (_, digest, size) in sorted(objects.items())]})
        updated = _json({"schema_version": SCHEMA_VERSION, "bundle_id": identity, "publications": [
            *catalog, {"publication_id": publication_id, "operation_id": operation_id, "fingerprint": expect,
                       "manifest_sha256": hashlib.sha256(manifest).hexdigest()}]})
        for name, data in (("manifest.json", manifest), ("catalog.json", updated)):
            (work / name).write_bytes(data)
            objects[name] = _described(work / name)
        for path, (_, _, size) in objects.items():
            _check_size(path, size)
            store.check_key(f"{root}/{path}")
        # The manifest goes first, so that every interrupted upload names its bundle; the catalog stays last.
        objects = {"manifest.json": objects["manifest.json"], **objects}
        for path, (file, _, _) in objects.items():
            _uploaded(store.create(f"{root}/{path}", file.read_bytes()), path)
        for path, (_, digest, size) in objects.items():
            if store.described(f"{root}/{path}") != (digest, size):
                raise _incomplete(f"{path} could not be read back as it was uploaded")
        if store.citations(f"{root}/index") != sorted(citations):
            raise _incomplete("the uploaded search index could not be reopened with the approved passages; this also "
                              "needs permission to list below the prefix")

    problem = store.switch(_json({"schema_version": SCHEMA_VERSION, "bundle_id": identity,
                                  "publication_id": publication_id,
                                  "catalog_sha256": hashlib.sha256(updated).hexdigest()}), etag)
    if not problem:
        return result("created", publication_id)
    # The store may have switched all the same. Only its committed catalog can tell.
    try:
        done = _receipt(_committed(store, identity)[0], operation_id, expect)
    except KnowflakeError as exc:
        if exc.code in ("operation_conflict", "destination_conflict"):
            raise
        raise _incomplete("it could not be determined whether the publication became current") from None
    if done:
        return result("created" if done == publication_id else "reused", done)
    if problem == "denied":
        raise _denied()
    raise _incomplete("another publication became current meanwhile and this one did not" if problem == "conflict"
                      else "the publication did not become current")


def _json(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def _described(file: Path) -> tuple[Path, str, int]:
    with file.open("rb") as stream:
        return file, hashlib.file_digest(stream, "sha256").hexdigest(), file.stat().st_size


def _check_size(path: str, size: int) -> None:
    if size > MAX_BYTES:
        raise KnowflakeError("file_too_large", f"{path} has {size} bytes; one published file may have at most {MAX_BYTES}")


def _prepare(vault: Path, work: Path, target: str, selection: object, model: str | Path | None, expect: str,
             ) -> tuple[PublicationPreview, dict[str, tuple[Path, str, int]], dict, list[str]]:
    """The approved files and their own index, both from one private copy whose preview is the confirmed
    one: (preview, objects by path, build record of the index, its citations)."""
    changed = KnowflakeError("preview_changed", "the selection, its files, the destination or the index recipe no "
                             "longer match the approved fingerprint; nothing was sent. Review a new preview")
    found = take_inventory(vault, target, selection, model)
    if found.preview.fingerprint != expect:
        raise changed
    for path, size in _approved(found):
        _check_size(path, size)
    copy, index = work / "files", work / "index"
    try:
        for path in ("bundle.json", *(path for path, _ in _approved(found))):
            (copy / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(vault / path, copy / path)
    except FileNotFoundError:
        raise changed from None
    copied = take_inventory(copy, target, selection, model, found.archives)
    if copied.preview.fingerprint != expect:
        raise changed
    objects = {f"files/{path}": _described(copy / path) for path, _ in _approved(copied)}

    encoder = None if model is None else LocalE5(model)
    record, paths, entries = read_targets(copy, BACKEND, encoder is not None)
    index.mkdir()
    try:
        build_table(index, TABLE, paths, entries, encoder)
    except KnowflakeError:
        raise
    except Exception as exc:
        raise _incomplete(f"the search index could not be built ({type(exc).__name__}); nothing was sent") from None
    objects |= {file.relative_to(work).as_posix(): _described(file) for file in sorted(index.rglob("*")) if file.is_file()}
    return copied.preview, objects, json.loads(record), [target[0] for _, target in entries]


def _approved(found: Inventory) -> Iterator[tuple[str, int]]:
    """(bundle path, size) of every file the preview offers."""
    for source in found.preview.sources:
        for file in (source.record, *(file for capture in source.captures for file in capture.files)):
            yield file.path, file.bytes
    sizes = {original.sha256: original.bytes for original in found.preview.originals}
    for path, digest in found.originals.items():
        yield path, sizes[digest]


def _denied() -> KnowflakeError:
    return KnowflakeError("access_denied", "the store refused access and nothing was published; check the "
                          "credentials and their permission to read, list and write below the prefix")


def _unreachable() -> KnowflakeError:
    return KnowflakeError("publication_unavailable", "the store could not be reached or did not answer as "
                          "expected; check the endpoint, the region and the network")


def _no_bucket() -> KnowflakeError:
    return KnowflakeError("publication_unavailable", "the bucket does not exist; nothing was published")


def _uploaded(problem: str, path: str) -> None:
    if problem == "denied":
        raise _denied()
    if problem == "missing":
        raise _no_bucket()
    if problem:
        raise _incomplete(f"the upload of {path} failed and nothing was published")


def _foreign_objects() -> KnowflakeError:
    return KnowflakeError("destination_conflict", "the prefix has no current publication but holds objects that are not "
                          "known as interrupted uploads of this bundle; nothing was changed. The first publication needs "
                          "an empty prefix: choose another one, or inspect and empty this one")


def _check_unused(store: _Publisher, identity: str) -> None:
    """Without a current record, refuse a prefix with anything but interrupted uploads of this bundle.
    This decides only about refusal: nothing found here counts as published."""
    own: set[str] = set()
    for count, (path, size) in enumerate(store.listed(), 1):
        if count > LEFTOVERS:
            raise _foreign_objects()
        if not path and not size:  # The "folder" object that some tools create for the prefix itself.
            continue
        top, _, rest = path.partition("/")
        publication_id, _, name = rest.partition("/")
        if top != "publications" or not UUID_RE.fullmatch(publication_id) or not name:
            raise _foreign_objects()
        if publication_id in own:
            continue
        data, _ = store.read(f"publications/{publication_id}/manifest.json") or (b"", None)
        try:
            manifest = read_record(data, "publication")
        except (KnowflakeError, RecursionError):
            raise _foreign_objects() from None
        if (manifest.get("bundle_id"), manifest.get("publication_id")) != (identity, publication_id):
            raise _foreign_objects()
        own.add(publication_id)


def _committed(store: _Publisher, identity: str) -> tuple[list[dict], str | None]:
    """Every committed publication, oldest first, and the ETag of the record that names them. Neither a
    listing nor an uploaded folder is ever consulted."""
    foreign = KnowflakeError("destination_conflict", "the destination holds a record that is damaged or not from "
                             "this version of Knowflake; nothing was changed. Choose another prefix or inspect it")
    found = store.read(CURRENT)
    if found is None:
        return [], None
    data, etag = found
    try:
        current = read_record(data, "publication")
        owner, latest, digest = (current.get(key) for key in ("bundle_id", "publication_id", "catalog_sha256"))
        if not (isinstance(owner, str) and UUID_RE.fullmatch(owner) and isinstance(latest, str)
                and UUID_RE.fullmatch(latest)):
            raise foreign
        if owner != identity:
            raise KnowflakeError("destination_conflict", "the destination belongs to another bundle; nothing was "
                                 "changed. Choose another prefix")
        data, _ = store.read(f"publications/{latest}/catalog.json") or (b"", None)
        if hashlib.sha256(data).hexdigest() != digest:
            raise foreign
        catalog = read_record(data, "publication")
    except KnowflakeError as exc:
        if exc.code in ("unreadable_publication", "unsupported_publication"):
            raise foreign from None
        raise
    except RecursionError:
        raise foreign from None
    entries = catalog_entries(catalog, identity, latest)
    if entries is None:
        raise foreign
    return entries, etag


def catalog_entries(catalog: dict, identity: str, latest: str) -> list[dict] | None:
    """The publications of the catalog that `latest` committed, oldest first; None if it is inconsistent."""
    entries = catalog.get("publications")
    if (catalog.get("bundle_id") != identity or not isinstance(entries, list) or not entries
            or not all(map(_valid_entry, entries)) or entries[-1]["publication_id"] != latest
            or any(len({entry[key] for entry in entries}) != len(entries) for key in ("operation_id", "publication_id"))):
        return None
    return entries


def _valid_entry(entry: object) -> bool:
    return isinstance(entry, dict) and all(
        isinstance(entry.get(key), str) and pattern.fullmatch(entry[key])
        for key, pattern in (("publication_id", UUID_RE), ("operation_id", UUID_RE), ("fingerprint", SHA256_RE),
                             ("manifest_sha256", SHA256_RE)))


def _receipt(catalog: list[dict], operation_id: str, expect: str) -> str | None:
    """The publication this operation already committed."""
    for entry in catalog:
        if entry["operation_id"] == operation_id:
            if entry["fingerprint"] != expect:
                raise KnowflakeError("operation_conflict", "this operation ID already published another "
                                     "fingerprint; use a new operation ID")
            return entry["publication_id"]
    return None


def _connection(destination: Destination, environ: Mapping[str, str]) -> dict[str, Any]:
    """The one resolved connection for both clients. Both also read the environment on their own; what
    their explicit options do not override is refused here, before any client or request."""
    key, secret = environ.get("AWS_ACCESS_KEY_ID"), environ.get("AWS_SECRET_ACCESS_KEY")
    if not key or not secret:
        raise KnowflakeError("credentials_unavailable", "a publication needs AWS_ACCESS_KEY_ID and "
                             "AWS_SECRET_ACCESS_KEY in the environment; profiles and instance roles are not used")
    token = environ.get("AWS_SESSION_TOKEN")
    region_name = "AWS_REGION" if environ.get("AWS_REGION") else "AWS_DEFAULT_REGION"
    region = environ.get(region_name) or "us-east-1"

    def refuse(name: str, why: str) -> KnowflakeError:
        return KnowflakeError("invalid_environment", f"the environment variable {name} {why}")

    if not REGION_RE.fullmatch(region):
        raise refuse(region_name, "is not a region name; correct it")
    # With this name set, even to nothing, LanceDB loads the profile itself. Without a region in the
    # environment or the profile, that loader asks a metadata service, which the profile may name.
    if "AWS_PROFILE" in environ and not environ.get(region_name):
        raise refuse("AWS_PROFILE", "without a region could cause a request to another service; set AWS_REGION")
    endpoint = destination.endpoint or f"https://s3.{region}.amazonaws.com"
    http = endpoint.startswith("http://")
    # Both clients honor only a listed host, not `*`; the uppercase name hides the lowercase one.
    direct = {name.strip().strip("[]") for name in
              (environ.get("NO_PROXY") or environ.get("no_proxy") or "").split(",")}
    host = endpoint.split("://")[1].rsplit(":", 1)[0].strip("[]")
    for name, value in environ.items():
        known = name.lower()
        if (known in ("aws_endpoint", "aws_endpoint_url", "aws_endpoint_url_s3") and value
                and (destination.endpoint is None or _endpoint(value.rstrip("/")) != endpoint)):
            raise refuse(name, "names another endpoint than the approved target; unset it")
        # LanceDB reads these names with and without the prefix; an empty token would be sent as well.
        if not token and known.removeprefix("aws_") in ("session_token", "token"):
            raise refuse(name, "would be sent as the session token, although AWS_SESSION_TOKEN "
                         "holds none; unset it")
        if known.removeprefix("aws_") in UNAPPROVED:
            raise refuse(name, "would change the requests to the approved destination; unset it" + (
                ", or use HTTPS_PROXY" if known.endswith("proxy_url") else ""))
        # These replace even explicit options of LanceDB, or tune its requests and the files of the index.
        if name.startswith(("LANCE_", "OBJECT_STORE_CLIENT_")):
            raise refuse(name, "would change how LanceDB builds or reads the published index; unset it")
        if http and known in ("http_proxy", "all_proxy") and value and host not in direct:
            raise refuse(name, f"would send unencrypted requests to a proxy; unset it, or list {host} in NO_PROXY")
        # LanceDB prefers all three to the explicit option.
        if (known in ("aws_allow_http", "azure_storage_allow_http", "azure_storage_use_http")
                and value.lower() not in (("1", "true") if http else ("0", "false"))):
            raise refuse(name, "contradicts the http endpoint of the approved target; unset it" if http else
                         "would allow unencrypted requests; unset it")
    return {"key": key, "secret": secret, "token": token, "region": region, "endpoint": endpoint, "http": http}


class Unlisted(Exception):
    """A listing failed: denied, missing (no such bucket), foreign (an impossible key) or failed."""

    def __init__(self, problem: str):
        super().__init__(problem)
        self.problem = problem


class Store:
    """The S3 client of one destination, enough to read it. It never retries: a repeated write could follow
    one that took effect. Methods report a problem as a word, never as the client's exception."""
    NEEDS = "reading a publication needs the optional package of knowflake[s3]"

    def __init__(self, destination: Destination, stall: int = STALL):
        self.stall = stall
        self.link = _connection(destination, os.environ)
        self.bucket, self.prefix = destination.bucket, destination.prefix
        try:
            import obstore
        except ImportError:
            raise KnowflakeError("publication_unavailable", self.NEEDS) from None
        self.obstore = obstore
        self.quick = self._client(stall)

    def _client(self, stall: int) -> Any:
        from obstore.store import S3Store
        link = self.link
        token = {"session_token": link["token"]} if link["token"] else {}
        config: Any = {"bucket": self.bucket, "access_key_id": link["key"], "secret_access_key": link["secret"], **token,
                       "region": link["region"], "endpoint": link["endpoint"], "aws_endpoint_url_s3": link["endpoint"],
                       "virtual_hosted_style_request": False, "s3_express": False, "skip_signature": False,
                       "unsigned_payload": False, "conditional_put": "etag", "copy_if_not_exists": "multipart",
                       "disable_tagging": False, "disable_bulk_delete": False}
        return S3Store(
            config=config,
            client_options={"allow_http": link["http"], "allow_invalid_certificates": False,
                            "connect_timeout": f"{CONNECT}s", "read_timeout": f"{stall}s", "timeout": f"{TOTAL}s"},
            retry_config={"max_retries": 0, "retry_timeout": timedelta(seconds=1)})

    def _key(self, name: str) -> str:
        return f"{self.prefix}/{name}"

    def _attempt(self, action: Callable[[], Any]) -> tuple[Any, str]:
        """(result, "") or (None, missing, denied, conflict or failed)."""
        from obstore import exceptions as known
        try:
            return action(), ""
        except (FileNotFoundError, known.NotFoundError):
            return None, "missing"
        except (known.PermissionDeniedError, known.UnauthenticatedError):
            return None, "denied"
        except (known.AlreadyExistsError, known.PreconditionError):
            return None, "conflict"
        except Exception:
            return None, "failed"

    def usable_key(self, name: str) -> bool:
        """Whether S3 and this client accept the key of `name`."""
        key = self._key(name)
        try:
            return len(key.encode()) <= KEY_BYTES and not re.search(r"[\x00-\x1f\x7f-\x9f]", key)
        except UnicodeEncodeError:
            return False

    def fetched(self, name: str, limit: int) -> tuple[tuple[bytes, str | None], str]:
        """((bytes, ETag), problem) of an object; one of more than `limit` bytes is `oversized` and not read."""
        def get() -> tuple[tuple[bytes, str | None], str]:
            found = self.obstore.get(self.quick, self._key(name))
            if found.meta["size"] > limit:
                return (b"", found.meta["e_tag"]), "oversized"
            return (bytes(found.bytes()), found.meta["e_tag"]), ""

        result, problem = self._attempt(get)
        return ((b"", None), problem) if problem else result

    def absent(self, name: str) -> str:
        """The problem with an object that is not read: "" if the store has it."""
        return self._attempt(lambda: self.obstore.head(self.quick, self._key(name)))[1]

    def entries(self, name: str = "") -> Iterator[tuple[str, int]]:
        """(path below `name`, size) of all objects there, one request per 1000. Raises `Unlisted`."""
        from obstore import exceptions as known
        folder = self._key(name) if name else self.prefix
        try:
            for page in self.obstore.list(self.quick, folder, chunk_size=1000):
                for item in page:
                    yield item["path"].removeprefix(folder).removeprefix("/"), item["size"]
        except known.InvalidPathError:  # A key that this client cannot name, so never one of ours.
            raise Unlisted("foreign") from None
        except Exception as exc:
            # For a listing, unlike all other requests, the client tells the status only in its message.
            status = re.search(r"status code: (\d{3})", str(exc))
            raise Unlisted({"401": "denied", "403": "denied", "404": "missing"}.get(
                status[1] if status else "", "failed")) from None

    def lance_uri(self, name: str) -> str:
        return f"s3://{self.bucket}/{quote(self._key(name))}"

    def lance_options(self) -> dict[str, str]:
        link = self.link
        secure = {"aws_session_token": link["token"]} if link["token"] else {}
        return {"aws_bucket": self.bucket, "aws_access_key_id": link["key"], "aws_secret_access_key": link["secret"], **secure,
                "aws_region": link["region"], "aws_endpoint": link["endpoint"], "aws_endpoint_url_s3": link["endpoint"],
                "aws_virtual_hosted_style_request": "false", "aws_s3_express": "false", "aws_skip_signature": "false",
                "aws_unsigned_payload": "false", "aws_conditional_put": "etag",
                "aws_copy_if_not_exists": "multipart", "aws_disable_tagging": "false", "aws_disable_bulk_delete": "false",
                "allow_http": str(link["http"]).lower(), "allow_invalid_certificates": "false",
                "connect_timeout": f"{CONNECT}s", "read_timeout": f"{self.stall}s", "timeout": f"{TOTAL}s",
                "client_max_retries": "0", "client_retry_timeout": "1"}


class _Publisher(Store):
    """Adds the writes, and reopens the uploaded index with LanceDB."""
    NEEDS = "publishing needs the optional packages of knowflake[s3,lancedb], or knowflake[s3,lancedb-hybrid] with a model"

    def __init__(self, destination: Destination):
        super().__init__(destination)
        try:
            require_lancedb()
        except KnowflakeError:
            raise KnowflakeError("publication_unavailable", self.NEEDS) from None
        # The read timeout also runs while a body is sent, so a large upload needs the longer one.
        self.patient = self._client(TOTAL)

    def check_key(self, name: str) -> None:
        """Refuse before the first upload what the client or S3 would refuse in the middle of it."""
        if not self.usable_key(name):
            raise KnowflakeError("invalid_request", f"{name!r} cannot be an S3 key below this prefix: it is longer "
                                 f"than {KEY_BYTES} bytes or has a control character")

    def _put(self, name: str, data: bytes, mode: Any) -> str:
        client = self.quick if len(data) <= SMALL else self.patient
        return self._attempt(lambda: self.obstore.put(client, self._key(name), data, mode=mode, use_multipart=False))[1]

    def create(self, name: str, data: bytes) -> str:
        return self._put(name, data, "create")

    def switch(self, data: bytes, etag: str | None) -> str:
        """Replace exactly the record that was read, or create it if there was none."""
        return self._put(CURRENT, data, "create" if etag is None else {"e_tag": etag})

    def read(self, name: str) -> tuple[bytes, str] | None:
        """The bytes and ETag of a record; None only if the store says that it is absent."""
        (data, etag), problem = self.fetched(name, MAX_BYTES)
        if problem == "missing":
            return None
        if problem == "denied":
            raise _denied()
        if problem and problem != "oversized":  # Such an object is none of ours; its bytes stay empty.
            raise _unreachable()
        if not etag:
            raise KnowflakeError("publication_unavailable", "the store returns no ETag, so a publication could not "
                                 "be made current safely")
        return data, etag

    def listed(self) -> Iterator[tuple[str, int]]:
        """(path below the prefix, size) of its objects; a folder object loses its slash."""
        try:
            yield from self.entries()
        except Unlisted as exc:
            raise {"denied": _denied, "missing": _no_bucket, "foreign": _foreign_objects}.get(
                exc.problem, _unreachable)() from None

    def described(self, name: str) -> tuple[str, int] | None:
        """(SHA-256, size) of an object as the store returns it."""
        def get() -> tuple[str, int]:
            digest, size = hashlib.sha256(), 0
            for chunk in self.obstore.get(self.quick, self._key(name)):
                digest.update(chunk)
                size += len(chunk)
            return digest.hexdigest(), size

        return self._attempt(get)[0]

    def citations(self, name: str) -> list[str] | None:
        """The sorted citations of the table, opened from the store as a reader would."""
        import asyncio

        import lancedb

        async def read() -> list[str]:
            database = await lancedb.connect_async(self.lance_uri(name),
                                                   storage_options=self.lance_options())
            table = await database.open_table(TABLE)
            return sorted((await table.query().select(["citation"]).to_arrow())["citation"].to_pylist())

        # Its own thread, as the caller may already run an event loop.
        with ThreadPoolExecutor(1) as pool:
            return self._attempt(pool.submit(lambda: asyncio.run(asyncio.wait_for(read(), TOTAL))).result)[0]
