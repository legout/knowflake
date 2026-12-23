"""Bundle paths, Markdown parsing, and shared file operations."""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import stat
import tempfile
import unicodedata
import urllib.parse
import uuid
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

DB_NAME = "index.db"
# Optional passage indexes; written only by an explicit refresh.
SQLITE_SEARCH_DB = "search-sqlite.db"
LANCEDB_SEARCH_DIR = "search-lancedb"

# One FTS layout for create, insert, select and drift checks.
FTS_COLUMNS = ("path", "title", "type", "tags", "status", "stale_after", "verified", "body", "aliases")

def fts_layout(con: sqlite3.Connection) -> tuple[str, ...]:
    return tuple(row[1] for row in con.execute("PRAGMA table_info(notes)"))

# One row per heading section (spec 0006 B2); aliases fill only a file's first passage.
PASSAGE_COLUMNS = ("path", "anchor", "kind", "status", "heading", "body", "aliases")
# Partial-word fallback; same rowid as passages. shortcut: duplicates passage text, upgrade to
# an external-content table if index size matters.
TRIGRAM_COLUMNS = ("heading", "body", "aliases")
# Literal DDL; keep the column lists in step with the tuples above.
PASSAGES_DDL = ("CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(path UNINDEXED, anchor UNINDEXED, "
                "kind UNINDEXED, status UNINDEXED, heading, body, aliases, tokenize='porter unicode61')")
TRIGRAM_DDL = ("CREATE VIRTUAL TABLE IF NOT EXISTS passages_trigram USING fts5(heading, body, aliases, "
               "tokenize='trigram')")
# Durable identity per passage row, same rowid. A separate table keeps older index layouts readable.
TARGETS_DDL = ("CREATE TABLE IF NOT EXISTS passage_targets(rowid INTEGER PRIMARY KEY, citation TEXT, "
               "source_id TEXT NOT NULL, capture_id TEXT)")

def passage_layout(con: sqlite3.Connection) -> tuple[str, ...]:
    return tuple(row[1] for row in con.execute("PRAGMA table_info(passages)"))

def has_trigram(con: sqlite3.Connection) -> bool:
    """Whether this SQLite build has the FTS5 trigram tokenizer (SQLite 3.34+)."""
    try:
        con.execute("CREATE VIRTUAL TABLE temp.sb_trigram_probe USING fts5(x, tokenize='trigram')")
        con.execute("DROP TABLE temp.sb_trigram_probe")
        return True
    except sqlite3.OperationalError:
        return False

RESERVED = {"index.md", "log.md", "schema.md"}

PAGE_FOLDERS = {
    "concept": "concepts", "entity": "entities", "reference": "references",
    "topic": "topics", "playbook": "playbooks",
}

VALID_STATUS = ("draft", "stable", "deprecated")

VALID_TYPES = ("observation", "decision", "insight", "failure", "reference")

ACTOR = "knowflake/1.0"

LINK_RE = re.compile(
    r"(?<!!)\[(?P<label>(?:\\.|[^\\\]])+)\]\(\s*"
    r"(?P<destination><[^>]+>|[^\s)]+)(?:\s+(?P<title>\"[^\"]*\"|'[^']*'))?\s*\)"
)

WIKILINK_RE = re.compile(r"\[\[([^\]]+)\]\]")

EXTERNAL_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")

def is_bundle(vault: Path) -> bool:
    """An initialized bundle has a root index or schema; nothing else creates one."""
    return (vault / "index.md").is_file() or (vault / "schema.md").is_file()

PAGE_JOBS = Path(".history") / "sb-pages"
OPEN_PAGES = PAGE_JOBS / "open"


class IncompleteBundleError(RuntimeError):
    """An unfinished page batch blocks normal search and mutations."""


def require_complete(vault: Path) -> None:
    pending = vault / OPEN_PAGES
    if pending.exists() or pending.is_symlink():
        raise IncompleteBundleError("Bestand unvollständig: unfinished page job; run doctor")


@contextlib.contextmanager
def vault_lock(vault: Path, *, resuming_pages: bool = False):
    """Serialize CLI and Python mutations on the same bundle."""
    try:
        fd = os.open(vault / ".sb.lock", os.O_RDWR | os.O_CREAT, 0o644)
    except OSError as exc:
        raise OSError(f"cannot lock bundle {vault}: {exc}") from exc
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX)
        if not resuming_pages:
            require_complete(vault)
        yield
    finally:
        os.close(fd)  # Closing releases the lock.

@contextlib.contextmanager
def write_lock(vault: Path):
    """Do not recreate a removed bundle through an old handle."""
    with vault_lock(vault):
        if not is_bundle(vault):
            raise FileNotFoundError(f"Not a Knowflake bundle: {vault}")
        yield


def vault_root() -> Path:
    env = os.environ.get("KNOWFLAKE_DIR", "").strip()
    return Path(env).expanduser() if env else Path.home() / "knowflake"

def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def parse_instant(s: str) -> dt.datetime | None:
    try:
        instant = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return instant.replace(tzinfo=dt.timezone.utc) if instant.tzinfo is None else instant
    except ValueError:
        return None

def db_path(vault: Path) -> Path:
    return vault / DB_NAME

def connect(vault: Path, target: Path | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(target or db_path(vault))
    try:
        con.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS notes USING fts5("
            + ", ".join(FTS_COLUMNS) + ", tokenize='porter unicode61')"
        )
        con.execute(PASSAGES_DDL)
    except sqlite3.OperationalError as exc:
        con.close()
        raise RuntimeError(f"FTS5 unavailable ({exc}). Grep fallback: rg -i <term> {vault}") from exc
    return con

FRONTMATTER_FIELD = re.compile(r"""^(\w[\w .-]*?|"[^"\n]+"|'[^'\n]+'):(?:[ \t]+(.*)|)$""", re.M)

def _scalar(raw: str) -> object:
    """Parse a top-level YAML value as JSON where possible; drop trailing comments."""
    if raw[:1] in ('"', "["):
        with contextlib.suppress(json.JSONDecodeError):
            return json.JSONDecoder().raw_decode(raw)[0]
    if raw[:1] in ("{", "["):
        raw = strip_flow_comment(raw)
    else:
        raw = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
    return raw.strip("'\"[]")

def strip_flow_comment(raw: str) -> str:
    """Drop a trailing `# comment` after a flow map or list."""
    return re.sub(r"([}\]])\s+#[^\n]*$", r"\1", raw.rstrip())

def actor_kinds(verified: str) -> list[str]:
    """Kinds (human, agent, process, ...) of each `by:` actor in a verified field."""
    actors = re.findall(r"(?<![\w:])by:\s*[\"']?([^\"',}\s#]+)", verified)
    return [actor.split(":", 1)[0] for actor in actors if ":" in actor]

def frontmatter_values(lines: list[str]) -> dict[str, str | list[str]]:
    fields: dict[str, str | list[str]] = {}
    for index, line in enumerate(lines):
        km = FRONTMATTER_FIELD.match(line)
        if km:
            key = km.group(1).strip("'\"")
            raw = (km.group(2) or "").strip()
            if key in ("origin_projects", "aliases", "tags") and not raw:
                items = []
                for entry in lines[index + 1:]:
                    item = re.fullmatch(r"\s*-\s+(.+)", entry.rstrip("\r\n"))
                    if not item:
                        break
                    items.append(item.group(1).strip().strip("'\""))
                raw = json.dumps(items)
            parsed = _scalar(raw)
            fields[key] = [str(value) for value in parsed] if isinstance(parsed, list) else str(parsed)
    return fields


def _frontmatter_fields(lines: list[str]) -> dict[str, str]:
    return {key: ", ".join(value) if isinstance(value, list) else value
            for key, value in frontmatter_values(lines).items()}


def _capture_fields(path: Path) -> dict[str, str]:
    with path.open(encoding="utf-8", errors="replace") as stream:
        if stream.readline().strip() != "---":
            return {}
        header = []
        for line in stream:
            if line.strip() == "---":
                return _frontmatter_fields(header)
            header.append(line)
    return {}

def split_note(text: str, fallback: str) -> tuple[str, str, str]:
    """Return the raw header, title and Markdown including the title."""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    meta, body = (m.group(1), m.group(2)) if m else ("", text)
    title_m = re.search(r"^#\s+(.+)$", body, re.M)
    return meta, title_m.group(1).strip() if title_m else fallback, body


def parse_note(path: Path, vault: Path) -> dict:
    meta, title, body = split_note(path.read_text(encoding="utf-8", errors="replace"), path.stem)
    fields = _frontmatter_fields(meta.splitlines())
    ntype = fields.get("type", "")
    status = "" if ntype == "source" else fields.get("status") or "stable"
    return {
        # POSIX form on every OS, so `personal/%` filters and printed paths match on Windows too.
        "path": path.relative_to(vault).as_posix(),
        "title": title,
        "type": ntype,
        "tags": fields.get("tags", ""),
        "aliases": fields.get("aliases", ""),
        "status": status,
        "stale_after": fields.get("stale_after", ""),
        "verified": _verified_field(fields, meta),
        "capture_scope": fields.get("capture_scope", "unknown"),
        "source_uri": fields.get("source_uri", ""),
        "content_sha256": fields.get("content_sha256", ""),
        "original_sha256": fields.get("original_sha256", ""),
        "body": body.strip(),
    }

def _verified_field(fields: dict[str, str], meta: str) -> str:
    """Read verified as raw text, including flow maps and multiline lists."""
    verified = fields.get("verified", "")
    if "verified" in fields and not verified:
        vm = re.search(r"^verified:\s*\n((?:[ \t]+- .*\n?)+)", meta, re.M)
        if vm:
            verified = vm.group(1)
    return verified

def is_personal(vault: Path, path: Path) -> bool:
    return path.relative_to(vault).parts[:1] == ("personal",)

def note_files(vault: Path, *, personal: bool = True) -> list[Path]:
    # Archives, history and editor/config dot-directories stay outside knowledge indexes.
    files = []
    for directory, dirs, names in os.walk(vault):
        here = Path(directory)
        dirs[:] = [name for name in dirs if not name.startswith(".")
                   and not (here == vault and name in ("_raw", "raw"))]
        if not personal and here == vault and "personal" in dirs:
            dirs.remove("personal")
        # Owner files in personal/ may be called log.md; only index.md is navigation there.
        reserved = ({"index.md"} if is_personal(vault, here)
                    else {"index.md", "log.md"} | ({"schema.md"} if here == vault else set()))
        files.extend(here / name for name in names if name.endswith(".md") and name not in reserved)
    return sorted(files)

def bundle_path(vault: Path, raw: str) -> Path:
    """Resolve a bundle-relative path, or a cwd-relative or absolute one inside the bundle."""
    given = Path(raw).expanduser()
    for candidate in (given,) if given.is_absolute() else (vault / given, Path.cwd() / given):
        resolved = candidate.resolve()
        if resolved.is_relative_to(vault) and resolved.exists():
            return resolved
    return (vault / given).resolve()

def markdown_targets(text: str, pattern: re.Pattern[str]):
    """Destinations outside code, including URLs so callers can reject local file URIs."""
    for label, path, fragment, _ in titled_targets(text, pattern):
        yield label, path, fragment


def titled_targets(text: str, pattern: re.Pattern[str]):
    for line in markdown_outside_code(text).splitlines():
        for match in pattern.finditer(line):
            target = match.group("destination").strip("<>")
            path, hashed, fragment = target.partition("#")
            if path:
                # An explicit but empty `#` stays visible, so it is not read as a page-level link.
                yield (match.group("label"), path, fragment if fragment or not hashed else EMPTY_FRAGMENT,
                       (match.group("title") or "")[1:-1])


def md_citation_links(text: str) -> list[tuple[str, str, str, str]]:
    """(label, file path, fragment, bound URI) like md_link_targets. Spec 0001 D8: a link title starting
    with knowflake:// binds the link to that identity; any other title is ordinary and gives ''."""
    return [(label, path, fragment, title if title.startswith("knowflake://") else "")
            for label, path, fragment, title in titled_targets(text, LINK_RE)
            if not EXTERNAL_SCHEME_RE.match(path)]


def md_link_targets(text: str) -> list[tuple[str, str, str]]:
    """(label, file path, fragment) of Markdown file links outside code; URLs and in-page anchors are filtered."""
    return [link for link in markdown_targets(text, LINK_RE) if not EXTERNAL_SCHEME_RE.match(link[1])]

# Marks `file.md#` with nothing after the hash; never a valid heading anchor.
EMPTY_FRAGMENT = "\0"

def md_links(text: str) -> list[tuple[str, str]]:
    """Markdown file links outside code; external URLs and anchors are filtered."""
    return [(label, path) for label, path, _ in md_link_targets(text)]

ATX_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
def strip_capture_tail(body: str) -> str:
    """Body without the generated `## Original` (and optional `## Previous capture`) tail.

    Line by line from the end, so a quoted section in the captured text never counts and
    no input can make the check slow: blank lines, the optional previous-capture block
    (heading, blank, one bullet), then `## Original`, a blank line and one or more bullets.
    """
    lines = body.rstrip().split("\n")
    end = len(lines)
    if end >= 3 and lines[end - 3] == "## Previous capture" and lines[end - 2] == "" \
            and lines[end - 1].startswith("- "):
        end -= 3
        while end and lines[end - 1] == "":
            end -= 1
    bullets = end
    while bullets and lines[bullets - 1].startswith("- "):
        bullets -= 1
    if bullets < end and bullets >= 2 and lines[bullets - 1] == "" and lines[bullets - 2] == "## Original":
        return "\n".join(lines[:bullets - 2])
    return body

def previous_capture_link(text: str) -> str | None:
    """Link target of the generated trailing `## Previous capture` section, never a quoted one."""
    lines = text.rstrip().split("\n")
    if len(lines) >= 3 and lines[-3] == "## Previous capture" and lines[-2] == "":
        links = md_link_targets(lines[-1])
        if lines[-1].startswith("- ") and len(links) == 1:
            return links[0][1]
    return None

# `deprecate` writes the successor title verbatim, so it may hold brackets: anchor on the
# end instead, where the target is a quoted relative path without `)` and a timestamp follows.
SUPERSEDED_LINE_RE = re.compile(r"^Superseded by \[.*\]\(([^()\s]+)\) \(\d{4}-\d{2}-\d{2}T[\d:]+Z\)\.$")

def superseded_by_link(text: str) -> str | None:
    """Link target of the trailing `Superseded by [...](...) (time).` line `deprecate` appends."""
    last = text.rstrip().split("\n")[-1]
    match = SUPERSEDED_LINE_RE.match(last)
    return match.group(1) if match else None

def strip_superseded_footer(text: str) -> str:
    """Text without the generated trailing `Superseded by` line; it is history, not a claim."""
    return text.rstrip()[: text.rstrip().rfind("\n")] if superseded_by_link(text) else text

def heading_anchor(heading: str) -> str:
    """Knowflake anchor rule (spec 0006 B1): trim, lowercase, keep letters, digits,
    spaces, '-' and '_', then turn every space into '-'."""
    kept = "".join(c for c in heading.strip().lower() if c.isalnum() or c in " -_")
    return kept.replace(" ", "-")

def source_sections(text: str, capture: bool = False) -> list[tuple[str, str]]:
    """(heading, text) for each ATX heading section outside fenced code; text before
    the first heading has an empty heading.

    For a capture only the captured source counts: no frontmatter, no generated title
    (its section gets an empty heading) and no generated `## Original`/`## Previous capture`.
    """
    front = re.match(r"^---\s*\n.*?\n---\s*\n?", text, re.S)
    body = text[front.end():] if front else text
    if capture:
        body = strip_capture_tail(body)
    raw = body.lstrip("\r\n").splitlines()
    masked, _ = _mask_fenced_code("\n".join(raw))
    sections: list[tuple[str, str]] = []
    heading, start = "", 0
    for i, line in enumerate(masked):
        match = ATX_HEADING_RE.match(line)
        if match:
            sections.append((heading, "\n".join(raw[start:i]).strip()))
            title = capture and i == 0 and match.group(1) == "#"  # The title `capture` writes.
            heading, start = ("" if title else (match.group(2) or "").strip()), i + 1
    sections.append((heading, "\n".join(raw[start:]).strip()))
    return [(h, b) for h, b in sections if h or b]

def body_sections(body: str) -> list[tuple[str, str]]:
    """source_sections of a structured reading body, which has no wrapper to strip; the leading
    newline keeps supplied text that starts with `---` from being read as frontmatter."""
    return source_sections("\n" + body)

def capture_anchors(text: str) -> dict[str, int]:
    """How often each heading anchor occurs in a capture's source text (see source_sections)."""
    counts: dict[str, int] = {}
    for heading, _ in source_sections(text, capture=True):
        anchor = heading_anchor(heading)
        if anchor:
            counts[anchor] = counts.get(anchor, 0) + 1
    return counts

def note_kind(meta: dict) -> str:
    """capture, page or note for a parse_note result."""
    top = Path(meta["path"]).parts[0]
    if top == "sources" or meta["type"] == "source":
        return "capture"
    return "page" if top.casefold() in {f.casefold() for f in PAGE_FOLDERS.values()} else "note"

def anchored_sections(text: str, *, capture: bool) -> list[tuple[str, str, str]]:
    """Only nonempty, unique anchors identify a citable section."""
    sections = source_sections(text, capture=capture)
    anchors = [heading_anchor(h) for h, _ in sections]
    counts = Counter(anchors)
    return [(heading, body, anchor if counts[anchor] == 1 else "")
            for (heading, body), anchor in zip(sections, anchors)]


def passage_rows(vault: Path, metas: list[dict]) -> list[tuple[str, ...]]:
    """PASSAGE_COLUMNS rows for the given notes. An empty or repeated heading anchor is
    stored as '': the passage stays searchable but is not citable as an evidence anchor."""
    return [row for row, _ in passage_entries(vault, metas)]


def passage_entries(vault: Path, metas: list[dict],
                    unusable: list[str] | None = None) -> list[tuple[tuple[str, ...], tuple]]:
    """(PASSAGE_COLUMNS row, (citation, source_id, capture_id)) per passage.

    A structured capture contributes its stored passages; a damaged or unsupported one contributes
    none rather than boundaries guessed by the legacy section parser, and its path goes to `unusable`."""
    entries = []
    identity: list[str | None] = []
    for meta in metas:
        kind = note_kind(meta)
        path = vault / meta["path"]
        source_id = ""
        if kind == "capture":
            data = path.read_bytes()
            try:
                stored = structured_capture(path, data)
            except KnowflakeError as exc:
                if unusable is not None:
                    unusable.append(f"{meta['path']}: {exc.code}")
                continue
            if stored is not None:
                if not identity:
                    identity.append(bundle_id(vault))
                for passage, table in stored.targets():
                    pid = passage["passage_id"]
                    citation = f"knowflake://{identity[0]}/{stored.capture_id}/{pid}" if identity[0] else None
                    # A figure is found by its supplied label and caption, never by generated text (D3).
                    caption = (stored.text({"byte_range": passage["caption_range"]})
                               if "caption_range" in passage else "")
                    row = (meta["path"], "", kind, meta["status"],
                           " > ".join(stored.section_path(table or passage)),
                           target_text(path.parent, stored, passage, table, searchable=True),
                           " ".join(filter(None, (passage.get("label", ""), caption))))
                    entries.append((row, (citation, stored.source_id, stored.capture_id)))
                continue
            source_id = _capture_fields(path).get("source_id", "")
        text = path.read_text(encoding="utf-8", errors="replace")
        sections = anchored_sections(text, capture=kind == "capture")
        for i, (heading, body, unique) in enumerate(sections):
            entries.append(((meta["path"], unique, kind, meta["status"], heading, body,
                             meta["aliases"] if i == 0 else ""), (None, source_id, None)))
    return entries


class KnowflakeError(ValueError):
    """A rejected request or unusable stored record, with a stable machine-readable code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


BUNDLE_FILE = "bundle.json"
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
CITATION_RE = re.compile(rf"knowflake://({UUID_RE.pattern})/({UUID_RE.pattern})/(p\d{{6,}})")


def _unique_keys(pairs: list[tuple[str, object]]) -> dict:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate key")
    return data


def read_record(data: bytes, what: str) -> dict:
    """A version-1 JSON record. Anything else is reported, never treated as absent."""
    try:
        record = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_keys)
    except ValueError:
        raise KnowflakeError(f"unreadable_{what}", f"{what} record is not readable JSON") from None
    version = record.get("schema_version") if isinstance(record, dict) else None
    if type(version) is not int or version != 1:
        raise KnowflakeError(f"unsupported_{what}", f"{what} record has an unsupported schema_version")
    return record


def bundle_id(vault: Path) -> str | None:
    """The bundle UUID, or None for a legacy bundle without bundle.json."""
    path = vault / BUNDLE_FILE
    if not path.exists() and not path.is_symlink():
        return None
    try:
        data = path.read_bytes()
    except OSError:
        raise KnowflakeError("unreadable_bundle", "bundle record is not readable") from None
    identity = read_record(data, "bundle").get("bundle_id")
    if not isinstance(identity, str) or not UUID_RE.fullmatch(identity):
        raise KnowflakeError("unsupported_bundle", "bundle record has no valid bundle_id")
    return identity


def stored_passage(vault: Path, citation: str) -> tuple[Path, StructuredCapture, dict]:
    """The capture file, capture and passage a knowflake:// citation names, found by identity alone:
    never by a link path, a heading or the preferred capture (D7, D8)."""
    match = CITATION_RE.fullmatch(citation)
    if not match:
        raise KnowflakeError("invalid_citation", "expected knowflake://<bundle>/<capture>/<passage>")
    bundle, capture_id, passage_id = match.groups()
    if bundle != bundle_id(vault):
        raise KnowflakeError("unknown_bundle", "the citation names another or an unidentified bundle")
    # Anywhere under sources/: a capture moved inside the bundle keeps its identity (D8).
    found = [p for p in (vault / "sources").glob(f"**/{capture_id}/capture.md")
             if not p.is_symlink() and visible_source(vault, p)]
    if len(found) != 1:
        raise KnowflakeError("unknown_capture", "the cited capture is not in this bundle")
    stored = structured_capture(found[0], found[0].read_bytes())
    if stored is None or stored.capture_id != capture_id:
        raise KnowflakeError("damaged_capture", "the cited capture is not a structured capture")
    passage = next((p for p, _ in stored.targets() if p["passage_id"] == passage_id), None)
    if passage is None:
        raise KnowflakeError("unknown_passage", "the cited passage is not in this capture")
    return found[0], stored, passage


def write_new_record(path: Path, record: dict) -> None:
    """Create a JSON record; never replace one a parallel or earlier writer left."""
    with path.open("x", encoding="utf-8", newline="") as stream:
        stream.write(json.dumps(record, indent=2, ensure_ascii=False) + "\n")


def assign_bundle_id(vault: Path) -> str:
    """Under the write lock: the existing bundle ID, or a new one for a legacy bundle."""
    identity = bundle_id(vault)
    if identity is None:
        identity = str(uuid.uuid4())
        write_new_record(vault / BUNDLE_FILE, {"schema_version": 1, "bundle_id": identity})
    return identity


@dataclass(frozen=True)
class StructuredCapture:
    """A capture whose reading body, companion and passage map still match their bindings."""
    capture_id: str
    source_id: str
    title: str
    fields: dict[str, str]
    body: bytes
    sections: dict[int, dict]
    passages: list[dict]
    coverage: dict | None = None

    def text(self, item: dict) -> str:
        start, end = item["byte_range"]
        return self.body[start:end].decode("utf-8")

    def heading(self, section: dict) -> str:
        match = ATX_HEADING_RE.match(self.text(section))
        return (match.group(2) or "").strip() if match else self.text(section)

    def section_text(self, section_id: int) -> str:
        """A section's heading and content up to the next heading outside it (B21)."""
        start = self.sections[section_id]["byte_range"][0]
        end = len(self.body)
        for other in self.sections.values():
            current, inside = other.get("parent"), False
            while current is not None and not inside:
                inside, current = current == section_id, self.sections[current].get("parent")
            if other["byte_range"][0] > start and not inside:
                end = min(end, other["byte_range"][0])
        return self.body[start:end].decode("utf-8").rstrip()

    def targets(self) -> list[tuple[dict, dict | None]]:
        """Every citable target in ID order with its enclosing table: passages and their rows."""
        return [(t, p if t is not p else None) for p in self.passages for t in (p, *p.get("rows", ()))]

    def table_of(self, target: dict) -> dict | None:
        return next((table for t, table in self.targets() if t is target), None)

    def section_path(self, passage: dict) -> list[str]:
        names, current = [], passage.get("section_id")
        while current is not None:
            section = self.sections[current]
            names.append(self.heading(section))
            current = section.get("parent")
        return names[::-1]


# `verify` may drop the blank line after the frontmatter; the reading body is unaffected.
STRUCTURED_HEAD_RE = re.compile(rb"---\n(.*?\n)---\n\n?# ([^\r\n]+)\n\n", re.S)


def _valid_range(item: dict, body: bytes) -> bool:
    value = item.get("byte_range")
    if (not isinstance(value, list) or len(value) != 2 or any(type(v) is not int for v in value)
            or not 0 <= value[0] <= value[1] <= len(body)):
        return False
    # A UTF-8 continuation byte at either end would split a character.
    return all(i == len(body) or body[i] & 0xC0 != 0x80 for i in value)


def structured_capture(path: Path, data: bytes) -> StructuredCapture | None:
    """None for a legacy capture (no capture_id). A structured capture whose body, companion or
    passage map no longer matches raises KnowflakeError instead of falling back to guessing."""
    front = re.match(rb"---\n(.*?\n)---\n", data, re.S)
    if not front:
        return None
    fields = _frontmatter_fields(front.group(1).decode("utf-8", errors="replace").splitlines())
    if "capture_id" not in fields:
        return None

    def damaged(why: str) -> KnowflakeError:
        return KnowflakeError("damaged_capture", f"structured capture cannot be attested: {why}")

    capture_id, size = fields["capture_id"], fields.get("content_bytes", "")
    if not UUID_RE.fullmatch(capture_id) or not size.isdigit():
        raise damaged("invalid capture fields")
    head = STRUCTURED_HEAD_RE.match(data)
    if not head:
        raise damaged("reading body not found")
    start = head.end()
    body = data[start:start + int(size)]
    if len(body) != int(size) or hashlib.sha256(body).hexdigest() != fields.get("content_sha256"):
        raise damaged("reading body does not match content_sha256")
    try:
        body.decode("utf-8")
        companion = path.with_name("capture.json").read_bytes()
    except (OSError, UnicodeDecodeError):
        raise damaged("companion or body unreadable") from None
    if hashlib.sha256(companion).hexdigest() != fields.get("companion_sha256"):
        raise damaged("companion does not match companion_sha256")
    record = read_record(companion, "companion")
    if record.get("capture_id") != capture_id or record.get("content_sha256") != fields["content_sha256"]:
        raise damaged("companion is bound to another capture")
    sections, passages = record.get("sections", []), record.get("passages")
    if not isinstance(sections, list) or not isinstance(passages, list):
        raise damaged("invalid passage map")
    by_id = {}
    for section in sections:
        if not isinstance(section, dict) or type(section.get("id")) is not int or section["id"] in by_id \
                or not _valid_range(section, body):
            raise damaged("invalid section")
        by_id[section["id"]] = section
    for section in sections:
        seen, current = set(), section.get("parent")
        while current is not None:
            if current not in by_id or current in seen:
                raise damaged("invalid section parent")
            seen.add(current)
            current = by_id[current].get("parent")
    ids = set()
    for passage in passages:
        rows = passage.get("rows", []) if isinstance(passage, dict) else None
        # A supplied CSV table and its rows live outside the reading body (D11, B19).
        csv = isinstance(passage, dict) and passage.get("kind") == "table" and "byte_range" not in passage
        if (not isinstance(rows, list) or rows and passage.get("kind") != "table"
                or csv and not isinstance(passage.get("path"), str)):
            raise damaged("invalid passage")
        for target in (passage, *rows):
            pid = target.get("passage_id") if isinstance(target, dict) else None
            if (not isinstance(pid, str) or not re.fullmatch(r"p\d{6,}", pid) or pid in ids
                    or not (csv or _valid_range(target, body))
                    or target is not passage and (type(target.get("row")) is not int or target["row"] < 1)
                    or target.get("section_id", None) is not None and target["section_id"] not in by_id):
                raise damaged("invalid passage")
            ids.add(pid)
    title = head.group(2).decode("utf-8", errors="replace")
    coverage = record.get("coverage")
    return StructuredCapture(capture_id, fields.get("source_id", ""), title, fields, body, by_id, passages,
                             coverage if isinstance(coverage, dict) else None)


def csv_records(text: str) -> list[str] | None:
    """Each CSV record's exact text without its line ending; a quoted field may span lines.
    None for unbalanced quotes. Rows count logical records, not physical lines (B19)."""
    records, start, quoted = [], 0, False
    for i, char in enumerate(text):
        if char == '"':
            quoted = not quoted
        elif char == "\n" and not quoted:
            records.append(text[start:i].removesuffix("\r"))
            start = i + 1
    if quoted:
        return None
    if start < len(text):
        records.append(text[start:])
    return records


def stored_table(folder: Path, table: dict) -> tuple[list[str] | None, str]:
    """(records, table_status) of a stored CSV table: available, missing or damaged. The bytes are
    always hashed, since row quotations come from them: changed bytes are never quoted (D7, D11)."""
    path = table.get("path")
    parts = path.split("/") if isinstance(path, str) else []
    file = folder.joinpath(*parts)
    if (not parts or any(p in ("", ".", "..") or p.startswith(".") or "\\" in p for p in parts)
            or any(p.is_symlink() for p in (file, *file.parents) if p.is_relative_to(folder))
            or not file.is_file()):
        return None, "missing"
    data = file.read_bytes()
    try:
        records = csv_records(data.decode("utf-8"))
    except UnicodeDecodeError:
        records = None
    if hashlib.sha256(data).hexdigest() != table.get("sha256") or not records:
        return None, "damaged"
    return records, "available"


def target_text(folder: Path, stored: StructuredCapture, target: dict, table: dict | None,
                *, searchable: bool = False) -> str:
    """The exact text of a passage, table or row. A CSV row is its record; a table's searchable
    text omits its row targets, which are indexed on their own (no duplicate evidence, D9).
    Text of an unavailable CSV is empty, never a substitute."""
    csv = (table or target).get("kind") == "table" and "byte_range" not in (table or target)
    if not csv:
        rows = target.get("rows")
        if searchable and rows:
            return stored.body[target["byte_range"][0]:rows[0]["byte_range"][0]].decode("utf-8").rstrip()
        return stored.text(target)
    records, _ = stored_table(folder, table or target)
    if records is None:
        return ""
    if table is not None:
        return records[target["row"]] if target["row"] < len(records) else ""
    mapped = {r["row"] for r in target.get("rows", ())}
    return "\n".join(r for i, r in enumerate(records) if not (searchable and i in mapped))


def table_limits(folder: Path, table: dict) -> list[str]:
    """The limitation of a CSV table whose rows are not all reliably mapped (D9)."""
    records, _ = stored_table(folder, table)
    if records is None or "byte_range" in table:
        return []
    count, mapped = len(records) - 1, len(table.get("rows", ()))
    return [f"table {table.get('path')}: {count - mapped} of {count} row(s) not reliably mapped; "
            "table-level evidence only, no row or cell associations"] if count > mapped else []


ACCOUNTED = ("text", "visual_only", "blank")  # Spec 0001 D4: partial, failed and unknown are gaps.
TEXT_ORIGINALS = (".md", ".markdown", ".txt")  # Usable as their own reading copy; not paginated.


def page_list(pages: Sequence[int]) -> str:
    """1, 2, 4, 5, 6 -> '1-2, 4-6'."""
    runs: list[list[int]] = []
    for page in pages:
        if runs and page == runs[-1][1] + 1:
            runs[-1][1] = page
        else:
            runs.append([page, page])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def coverage_gaps(coverage: dict | None) -> list[str]:
    """Known page gaps of a stored or supplied coverage report (D3)."""
    coverage = coverage or {}
    status = {p["pdf_page"]: p["status"] for p in coverage.get("pages", [])}
    count = coverage.get("page_count")
    if count is not None:
        gaps = [p for p in range(1, count + 1) if status.get(p) not in ACCOUNTED]
        return [f"page(s) {page_list(gaps)} of {count} not accounted for "
                "(missing, partial, failed or unknown)"] if gaps else []
    return ["page count unknown; coverage cannot be confirmed complete"] if status else []


def mapping_warnings(passages: Sequence[dict], coverage: dict | None) -> list[str]:
    """Inconsistent or incomplete passage locations of a supplied mapping (D3)."""
    warnings = []
    unlocated = sum("locations" not in p for p in passages)
    if unlocated:
        warnings.append(f"{unlocated} of {len(passages)} passage(s) have no supplied original location")
    status = {p["pdf_page"]: p["status"] for p in (coverage or {}).get("pages", [])}
    targets = [t for p in passages for t in (p, *p.get("rows", ()))]  # Row locations count too (D9).
    empty = sorted({loc.get("pdf_page") for p in targets for loc in p.get("locations", ())
                    if status.get(loc.get("pdf_page")) in ("blank", "failed")})
    if empty:
        warnings.append(f"text mapped to page(s) {page_list(empty)} reported blank or failed")
    return warnings


def capture_warnings(stored: StructuredCapture) -> list[str]:
    """Scope and coverage limits a capture keeps in every current result, preferred or not (D4).
    No warning means the capture is accounted for and may become preferred automatically."""
    scope = stored.fields.get("capture_scope", "unknown")
    warnings = {"excerpt": ["excerpt: coverage of the source is partial"],
                "full": []}.get(scope, [f"scope {scope}: coverage cannot be confirmed complete"])
    warnings += coverage_gaps(stored.coverage)
    if stored.coverage is not None or any("locations" in p for p in stored.passages):  # A mapping was supplied.
        warnings += mapping_warnings(stored.passages, stored.coverage)
    paginated = Path(stored.fields.get("original_name", "x.txt")).suffix.lower() not in TEXT_ORIGINALS
    if scope == "full" and paginated and not (stored.coverage or {}).get("page_count"):
        warnings.append("no page coverage supplied for a paginated original; coverage cannot be confirmed complete")
    return warnings


def original_status(vault: Path, fields: dict[str, str], verify: bool = False) -> str:
    kept = fields.get("preserved_original")
    if not kept:
        return "not_archived"
    path = vault / kept
    if (Path(kept).is_absolute() or ".." in Path(kept).parts or path.is_symlink()
            or not path.is_file()):
        return "missing"
    if verify and file_sha256(path) != fields.get("original_sha256"):
        return "damaged"
    return "available"


def visible_source(vault: Path, path: Path) -> bool:
    """D10: the ordinary reading boundary (`Bundle._path`): the resolved path stays in `sources/`,
    outside dot-directories, so hidden history and aliases into personal material are never read."""
    try:
        parts = path.resolve().relative_to(vault.resolve()).parts
    except ValueError:
        return False
    return parts[:1] == ("sources",) and not any(part.startswith(".") for part in parts)


def source_records(vault: Path) -> list[Path]:
    return [r for r in sorted((vault / "sources").glob("*/source.json"))
            if not r.parent.is_symlink() and visible_source(vault, r)]


@dataclass(frozen=True)
class CaptureInfo:
    """One stored capture of a source. Captures sharing `original_sha256` are transcriptions of the
    same original revision; `edition` is the supplied label. `warnings` are the scope and coverage
    limits it keeps whether or not it is preferred; `original_status` is the archive state."""
    capture_id: str
    source_id: str
    path: str
    title: str = ""
    edition: str = ""
    captured_at: str = ""
    scope: str = ""
    coverage: dict | None = None
    original_sha256: str = ""
    original_status: str = "not_archived"
    preferred: bool = False
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class SourceInfo:
    """A logical source from its record, with its captures oldest first. `preferred_capture_id` is
    None when no capture is preferred; then every capture is searchable and none is current."""
    source_id: str
    title: str
    path: str
    addresses: tuple[dict, ...] = ()
    preferred_capture_id: str | None = None
    captures: tuple[CaptureInfo, ...] = ()


CAPTURED_AT_RE = re.compile(r"\bat:\s*([^,}\s]+)")


def source_fields(data: dict) -> tuple[str, str, tuple[dict, ...]]:
    """(source_id, title, addresses) of a source record."""
    return (str(data.get("source_id")), str(data.get("title", "")),
            tuple(a for a in data.get("addresses") or [] if isinstance(a, dict)))


def capture_info(vault: Path, rel: str, stored: StructuredCapture, preferred: str | None = None) -> CaptureInfo:
    f = stored.fields
    at = CAPTURED_AT_RE.search(f.get("generated", ""))
    return CaptureInfo(
        stored.capture_id, stored.source_id, rel, stored.title, f.get("source_version", ""),
        at.group(1) if at else "", f.get("capture_scope", ""), stored.coverage,
        f.get("original_sha256", ""), original_status(vault, f), stored.capture_id == preferred,
        tuple(capture_warnings(stored)))


def source_info(vault: Path, record: Path) -> SourceInfo:
    """Read one visible source record and its visible captures."""
    data = read_record(record.read_bytes(), "source")
    source_id, title, addresses = source_fields(data)
    preferred = data.get("preferred_capture_id") if isinstance(data.get("preferred_capture_id"), str) else None
    captures = []
    for capture in sorted(record.parent.glob("*/capture.md")):
        if capture.parent.is_symlink() or not visible_source(vault, capture):
            continue
        rel = capture.relative_to(vault).as_posix()
        try:
            stored = structured_capture(capture, capture.read_bytes())
        except (KnowflakeError, OSError) as exc:
            captures.append(CaptureInfo(capture.parent.name, source_id, rel, warnings=(f"unusable capture: {exc}",)))
            continue
        if stored is None or stored.source_id != source_id:
            continue
        captures.append(capture_info(vault, rel, stored, preferred))
    captures.sort(key=lambda c: (c.captured_at, c.capture_id))
    return SourceInfo(source_id, title, record.relative_to(vault).as_posix(), addresses, preferred,
                      tuple(captures))


INTAKE_MARKER = ".intake-incomplete"  # In a capture folder until its intake finished (D4, D5).


def check_preference(vault: Path, record: Path, source_id: str, preferred: str, *,
                     validate: Callable[[Path, bytes], StructuredCapture | None] | None = None) -> None:
    """A preference whose capture is missing, unusable, another source's or unfinished is an error,
    never a fallback to another capture (B17)."""
    capture = record.parent / preferred / "capture.md"
    try:
        stored = ((validate or structured_capture)(capture, capture.read_bytes())
                  if UUID_RE.fullmatch(preferred) and not capture.parent.is_symlink()
                  and visible_source(vault, capture) and capture.is_file() else None)
    except (KnowflakeError, OSError):
        stored = None
    if (stored is None or stored.capture_id != preferred or stored.source_id != source_id
            or (capture.parent / INTAKE_MARKER).exists()):
        raise KnowflakeError("broken_preference", f"the preferred capture of source {source_id!r} is "
                             "missing, unusable or unfinished; promote an available capture")


def source_preferences(vault: Path, current: bool = False, *,
                       validate: Callable[[Path, bytes], StructuredCapture | None] | None = None) -> dict[str, str]:
    """source_id -> preferred capture UUID of every visible source. An unsupported record is reported.
    `current`: the preferences are used for current lookup, so a broken one is an error (B17)."""
    found = {}
    for record in source_records(vault):
        data = read_record(record.read_bytes(), "source")
        preferred = data.get("preferred_capture_id")
        if not isinstance(preferred, str):
            continue
        sid = str(data.get("source_id"))
        if current:
            check_preference(vault, record, sid, preferred, validate=validate)
        found[sid] = preferred
    return found

def _mask_fenced_code(text: str) -> tuple[list[str], bool]:
    fence: tuple[str, int] | None = None
    out = []
    for line in text.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence is None and marker:
            fence = (marker.group(1)[0], len(marker.group(1)))
            out.append("")
            continue
        if fence is not None:
            closing = re.match(r"^ {0,3}(`+|~+)\s*$", line)
            if closing and closing.group(1)[0] == fence[0] and len(closing.group(1)) >= fence[1]:
                fence = None
            out.append("")
            continue
        out.append(line)
    return out, fence is not None

def markdown_outside_code(text: str) -> str:
    lines, _ = _mask_fenced_code(text)
    # Keep a placeholder so [`label`](target) stays a link while code never becomes one.
    return "\n".join(re.sub(r"`+[^`]*`+", "code", line) for line in lines)

def resolve_link(vault: Path, src: Path, target: str) -> Path:
    """OKF §6.1: '/x.md' is bundle-relative; other paths are relative to the linking file."""
    target = urllib.parse.unquote(target.split("?", 1)[0])
    if target.startswith("/"):
        return vault / target.lstrip("/")
    return Path(os.path.normpath(src.parent / target))

def format_markdown_body(text: str, title: str) -> str:
    """Validate an authored Markdown body and store it as written."""
    # Trim only blank lines and trailing space: leading indentation is Markdown (code blocks).
    def trim(value: str) -> str:
        return re.sub(r"\A(?:[ \t]*\n)+", "", value).rstrip()
    text = trim(text.replace("\r\n", "\n").replace("\r", "\n"))
    if _mask_fenced_code(text)[1]:
        raise ValueError("unclosed fenced code block")
    first, _, rest = text.partition("\n")
    if re.match(r"^#\s+", first):
        if re.sub(r"^#\s+", "", first).strip().casefold() != title.casefold():
            raise ValueError("body must not start with a different H1; pass the title as the first argument")
        text = trim(rest)
    if not text.strip():
        raise ValueError("body must not be empty")
    return text

INDEX_START = "<!-- sb:index:start -->"

INDEX_END = "<!-- sb:index:end -->"

def safe_dir(vault: Path, directory: Path) -> None:
    """Create a directory below the bundle; an existing symlink on the way must not redirect writes."""
    current = vault
    for part in directory.relative_to(vault).parts:
        current = current / part
        if current.is_symlink() or (current.exists() and not current.is_dir()):
            raise ValueError(f"{current.relative_to(vault).as_posix()}: symlink or file on a write path; "
                             "ask the owner")
    directory.mkdir(parents=True, exist_ok=True)


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.",
            suffix=".tmp", delete=False,
        ) as stream:
            temp_path = Path(stream.name)
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Replace a file's bytes atomically with its permissions and line endings kept."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=path.parent, prefix=f".{path.name}.",
                                         suffix=".tmp", delete=False) as stream:
            temp_path = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if path.exists():
            os.chmod(temp_path, stat.S_IMODE(path.stat().st_mode))
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)

def slugify(title: str) -> str:
    s = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    # All-non-Latin titles must not all compete for the same canonical "note.md".
    return (s or "note-" + hashlib.sha256(title.encode("utf-8")).hexdigest()[:10])[:80]

def dated_path(vault: Path, folder: str, title: str, day: str) -> Path:
    directory = vault / folder / day
    stem = slugify(title)
    path = directory / f"{stem}.md"
    suffix = 2
    while path.exists() or path.name in RESERVED:
        path = directory / f"{stem}-{suffix}.md"
        suffix += 1
    return path

def write_log(vault: Path, label: str, message: str) -> None:
    """OKF §9: date-grouped entries, newest group first, without frontmatter."""
    log = vault / "log.md"
    if not log.exists():
        log.write_text("# Update Log\n", encoding="utf-8")
    text = log.read_text(encoding="utf-8")
    log.write_text(log_with_entry(text, label, message, dt.date.today().isoformat()), encoding="utf-8")

def log_with_entry(text: str, label: str, message: str, today: str) -> str:
    """The log text with one entry added under today's group."""
    # Owner frontmatter and preamble stay as they are; entries go below the first H1.
    front = re.match(r"^---\s*\n.*?\n---\s*\n", text, re.S)
    head_end = front.end() if front else 0
    heading = re.compile(r"^# .*\n", re.M).search(text, head_end)
    if heading is None:
        text = text[:head_end] + "# Update Log\n\n" + text[head_end:].lstrip()
        insert_at = head_end + len("# Update Log\n")
    else:
        insert_at = heading.end()
    line = f"* **{label}**: {message}"
    head, body = text[:insert_at], text[insert_at:]
    if re.search(rf"^## {today}\n", body, re.M):
        # A callback keeps the message literal; a replacement string would expand \n and \1.
        body = re.sub(rf"^## {today}\n", lambda _: f"## {today}\n{line}\n", body, count=1, flags=re.M)
    else:
        body = f"\n## {today}\n{line}\n" + body
    return head + body

# Private record of `repair` jobs (spec 0008 D3.1): backups, expected results and the
# legacy -> twin pairs. Never shared; readers only trust verified pairs of switched jobs.
REPAIR_DIR = Path(".history") / "sb-repair"
REPAIR_STATES = ("started", "switched", "complete")
PAIR_ROW_RE = re.compile(r"^\| `([^`|]+)` \| `([^`|]+)` \| ([a-z0-9._-]+) \| ([0-9a-f]{64}) \| ([0-9a-f]{64}) \| (new|reused) \|$")
# `absent`: the file did not exist before the job (only a missing log.md, which repair creates).
FILE_ROW_RE = re.compile(r"^\| `([^`|]+)` \| ([0-9a-f]{64}|absent) \| ([0-9a-f]{64}) \|$")

def repair_jobs(vault: Path) -> list[dict]:
    """Recorded repair jobs, oldest first. A folder without job.md never started changing content.

    A record with an unknown state or a table row that does not parse is `damaged`: readers never
    guess around it."""
    base = vault / REPAIR_DIR
    if not base.is_dir() or base.is_symlink():
        return []
    jobs = []
    for folder in sorted(base.iterdir()):
        record = folder / "job.md"
        if folder.is_symlink() or not record.is_file() or record.is_symlink():
            continue
        lines = record.read_text(encoding="utf-8", errors="replace").splitlines()
        field = {m.group(1): m.group(2) for m in (re.fullmatch(r"- (\w+): (\S+)", line) for line in lines) if m}
        state = field.get("state")
        rows = [line for line in lines if line.startswith("| `")]
        pairs = [m.groups() for m in map(PAIR_ROW_RE.fullmatch, rows) if m]
        files = [m.groups() for m in map(FILE_ROW_RE.fullmatch, rows) if m]
        jobs.append({
            "id": folder.name, "dir": folder, "record": record,
            "state": state if state in REPAIR_STATES and len(pairs) + len(files) == len(rows) else "damaged",
            "at": field.get("at", ""), "mapping": field.get("mapping", ""), "day": field.get("day", ""),
            "pairs": pairs, "files": files,
        })
    return jobs

# `verify` rewrites the frontmatter without the blank line after it; the captured text is unchanged.
CAPTURE_TEXT_RE = re.compile(r"---\n(.*?\n)---\n\n?# ([^\r\n]+)\n\n", re.S)

def verified_text(data: bytes) -> tuple[str, str] | None:
    """(title, captured text) when a capture's stored bytes still hash to their content_sha256.

    Read exactly as `capture` wrote it, line endings and final newline included."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    match = CAPTURE_TEXT_RE.match(text)
    tail = text.rfind("\n\n## Original\n\n")
    if not match or tail < match.end():
        return None
    body = text[match.end():tail]
    if hashlib.sha256(body.encode("utf-8")).hexdigest() != _frontmatter_fields(
            match.group(1).splitlines()).get("content_sha256"):
        return None
    return match.group(2), body

def twin_digest(data: bytes) -> str:
    """SHA-256 of a twin as `repair` wrote it: a later `verify` entry (and the blank line it may
    leave in the frontmatter) is review state, not a change of the capture."""
    match = re.match(rb"---\n(.*?)\n---\n", data, re.S)
    if match:
        kept, skipping = [], False
        for line in match.group(1).split(b"\n"):
            if line.startswith(b"verified:"):
                skipping = True
                continue
            if skipping and line[:1] in (b" ", b"\t"):
                continue
            skipping = False
            if line.strip():
                kept.append(line)
        # verify moves the blank line after the frontmatter into it; compare without it.
        data = b"---\n" + b"\n".join(kept) + b"\n---\n" + data[match.end():].lstrip(b"\n")
    return hashlib.sha256(data).hexdigest()

def repair_pair_valid(vault: Path, legacy: str, twin: str, source_id: str, content: str, twin_sha: str) -> bool:
    """Both captures are regular files in the bundle whose actual text still has the recorded hash,
    and the twin still has the bytes repair recorded (apart from verification)."""
    data = {}
    for rel in (legacy, twin):
        path = vault / rel
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(vault):
            return False
        data[rel] = path.read_bytes()
    old, new = verified_text(data[legacy]), verified_text(data[twin])
    if old is None or new is None or old[1] != new[1] or hashlib.sha256(old[1].encode("utf-8")).hexdigest() != content:
        return False
    return (not _capture_fields(vault / legacy).get("source_id")
            and _capture_fields(vault / twin).get("source_id") == source_id and twin_digest(data[twin]) == twin_sha)

def damaged_repairs(vault: Path) -> list[dict]:
    """Switched or complete jobs with a pair that no longer matches its record."""
    vault = vault.resolve()
    return [job for job in repair_jobs(vault) if job["state"] in ("switched", "complete")
            and not all(repair_pair_valid(vault, a, b, c, d, e) for a, b, c, d, e, _ in job["pairs"])]

def replaced_captures(vault: Path) -> dict[str, str]:
    """Legacy capture -> portable twin (bundle-relative) of switched jobs whose every pair still verifies.

    A damaged job hides nothing and supersedes nothing; doctor reports it to the owner."""
    vault = vault.resolve()
    damaged = {job["id"] for job in damaged_repairs(vault)}
    return {legacy: twin for job in repair_jobs(vault) if job["state"] in ("switched", "complete")
            and job["id"] not in damaged for legacy, twin, *_ in job["pairs"]}

DEFAULT_SCHEMA = """# Wiki schema

Owner-editable placement rules for this bundle. `knowflake init` and `knowflake index` never
replace this file; agents read it before writing, and it overrides the
knowflake skill where they differ. How to capture, compile, revise and cite
is defined by that skill, not here.

## Sources and history

- `sources/YYYY-MM-DD/slug.md`: append-only source captures (`knowflake capture`).
- `notes/YYYY-MM-DD/slug.md`: dated observations, decisions, failures and drafts.
- `_raw/`: archived copies of newly received attachments or downloads that have
  no permanent project location. Existing project files, including `data/`,
  stay where they are and are referenced from `sources/`.
- `personal/`: owner-authored notes; agents read them only on request and the
  CLI never writes there.
- Legacy flat notes and captures and a legacy `raw/` stay where they are.

## Maintained wiki

- `entities/`: concrete people, organizations, products, places or projects.
- `concepts/`: abstract ideas, methods, patterns and mental models.
- `references/`: current factual lookups such as API rules, prices or
  specifications; not an individual source.
- `topics/`: evolving cross-source syntheses of a theme.
- `playbooks/`: repeatable procedures, not executable agent skills.

## Owner conventions

{language_rules}- Add placement rules, naming, tags or project IDs this bundle should follow.
- Optionally note merge and split rules for compilation, e.g. one concept page per
  mechanism, or concepts to keep separate.
"""

LANGUAGE_RE = re.compile(r"[a-z]{2,3}(?:-[A-Za-z0-9]{1,8})*")

def language_rules(language: str = "", search_languages: tuple[str, ...] = ()) -> str:
    """Owner-convention lines for a new schema; without options the earlier rule stays."""
    if not language:
        rules = "- Wiki language: follow the language of existing pages unless stated here.\n"
    else:
        rules = (f"- Wiki language: `{language}`. Write maintained pages in it and answer in the\n"
                 "  language of the question; keep quotations, codes and column names as in the source.\n")
    if search_languages:
        rules += (f"- Search languages: {', '.join(f'`{code}`' for code in search_languages)}. Give maintained\n"
                  "  pages aliases (`page --alias`) for the terms readers search in these languages;\n"
                  "  aliases are search aids, not translations, and hide no results.\n")
    return rules

def create_bundle(vault: Path, language: str = "", search_languages: tuple[str, ...] = ()) -> None:
    """Create missing OKF structure; existing files are never replaced (`init` only).

    Only a new bundle gets an ID here; a legacy one gets it on its first structured intake."""
    new = not is_bundle(vault)
    vault.mkdir(parents=True, exist_ok=True)
    if new and not (vault / BUNDLE_FILE).exists():
        write_new_record(vault / BUNDLE_FILE, {"schema_version": 1, "bundle_id": str(uuid.uuid4())})
    (vault / "notes").mkdir(exist_ok=True)
    (vault / "sources").mkdir(exist_ok=True)
    for folder in PAGE_FOLDERS.values():
        (vault / folder).mkdir(exist_ok=True)
    (vault / "personal").mkdir(exist_ok=True)
    (vault / "_raw").mkdir(exist_ok=True)
    schema = vault / "schema.md"
    if not schema.exists():
        rules = language_rules(language, search_languages)
        schema.write_text(DEFAULT_SCHEMA.replace("{language_rules}", rules), encoding="utf-8")
    index = vault / "index.md"
    created = not index.exists()
    if created:
        index.write_text(
            "---\nokf_version: \"0.2\"\n---\n\n"
            f"# {vault.name} — Knowledge Index\n\n"
            "## Curated\n\n<!-- Keep human-written entry points here. -->\n",
            encoding="utf-8",
        )
    if not (vault / "log.md").exists():
        (vault / "log.md").write_text("# Update Log\n", encoding="utf-8")
    if created:
        write_log(vault, "Initialization", f"Bundle created — {now_utc()} by {ACTOR}")

SOURCE_ID_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,79}")
S3_RE = re.compile(r"s3://[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]/[^?#]+")
MSGRAPH_RE = re.compile(r"msgraph:drives/[A-Za-z0-9!_.-]+/items/[A-Za-z0-9!_.-]+")

def portable_source(source_id: str, address: str, version: str, project_root: Path) -> Path | None:
    """Validate a portable capture (spec 0006 A2) before anything is written.

    Returns the project file of a `repo:` address, else None. Messages name the rule,
    never the value, so a signed URL or a credential cannot leak through an error.
    """
    if not SOURCE_ID_RE.fullmatch(source_id):
        raise ValueError("--source-id must match [a-z0-9][a-z0-9._-]*, at most 80 characters")
    # Opaque provider IDs (an S3 VersionId may hold / and +) are stored as JSON and shown in code spans.
    if version and (len(version) > 1024 or "`" in version
                    or any(c.isspace() or not c.isprintable() for c in version)):
        raise ValueError("--source-version must be printable, without spaces or backticks, at most 1024 characters")
    return portable_address(address, project_root)

def portable_address(address: str, project_root: Path) -> Path | None:
    """Validate a stored source address; messages never echo the value (credentials, signed links)."""
    if "`" in address or any(not c.isprintable() or c.isspace() and c != " " for c in address):
        raise ValueError("a portable --source must not contain backticks, tabs, line breaks or control characters")
    if address.startswith("repo:"):
        rel = address[5:]
        if (not rel or rel.startswith("/") or "\\" in rel or rel != rel.strip()
                or any(part in ("", ".", "..") for part in rel.split("/"))):
            raise ValueError("repo: takes a normalized path relative to the project root, without '..'")
        try:
            root = project_root.resolve()
            target = (root / rel).resolve()
            inside = target.is_relative_to(root)
            is_file = inside and target.is_file()
        except (OSError, RuntimeError):  # Symlink loops and overlong names; the error text holds the path.
            raise ValueError("repo: path cannot be resolved below the project root") from None
        if not inside:
            raise ValueError("repo: path leaves the project root")
        if not is_file:
            raise ValueError("repo: path is not a file below the project root; check --project-root")
        return target
    if " " in address:
        raise ValueError("only repo: paths may contain spaces; encode them in URLs and keys")
    if address.startswith("s3://"):
        if not S3_RE.fullmatch(address):
            raise ValueError("s3: use s3://<bucket>/<key> without query, fragment or credentials")
        return None
    if address.startswith("msgraph:"):
        if not MSGRAPH_RE.fullmatch(address):
            raise ValueError("msgraph: use msgraph:drives/<drive-id>/items/<item-id>")
        return None
    if address.startswith("https://"):
        if "?" in address or "#" in address or ";" in address:
            raise ValueError("https: a portable address must not contain a query, fragment or ';' "
                             "parameters (signed, session or temporary links are not stored)")
        try:
            parts = urllib.parse.urlsplit(address)
            host = parts.hostname
        except ValueError:
            raise ValueError("https: address is not a valid URL") from None
        if "@" in parts.netloc:
            raise ValueError("https: a portable address must not contain user credentials")
        if not host:
            raise ValueError("https: address needs a host")
        return None
    raise ValueError("a portable --source must start with repo:, s3://, msgraph:drives/ or https://")

def deprecate(vault: Path, target: Path, successor_rel: str, successor_title: str) -> None:
    """OKF claim update: retain the previous claim and mark it deprecated."""
    text = target.read_text(encoding="utf-8")
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?", text, re.S)
    if not m:
        raise ValueError(f"deprecate: missing frontmatter: {target.name}")
    meta = m.group(1)
    # Modify only frontmatter, never body lines such as 'status: …'.
    if re.search(r"^status:", meta, re.M):
        meta = re.sub(r"^status:.*$", "status: deprecated", meta, count=1, flags=re.M)
    else:
        meta = "status: deprecated\n" + meta
    # OKF §5.2: deprecation is a material change; update generated.at as well.
    meta = re.sub(r"^generated:.*$", f"generated: {{ by: {ACTOR}, at: {now_utc()} }}",
                  meta, count=1, flags=re.M)
    text = f"---\n{meta}\n---\n" + text[m.end():]
    text = text.rstrip("\n") + (
        f"\n\nSuperseded by [{successor_title}]({successor_rel}) ({now_utc()}).\n"
    )
    target.write_text(text, encoding="utf-8")
    rel = target.relative_to(vault.resolve())
    write_log(vault, "Deprecation", f"`{rel}` -> `{successor_rel}` — {now_utc()} by {ACTOR}")

def markdown_link(source: Path, target: Path, label: str) -> str:
    rel = os.path.relpath(target, source.parent).replace(os.sep, "/")
    rel = urllib.parse.quote(rel, safe="/-._~")
    label = label.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
    return f"[{label}]({rel})"

def source_link(vault: Path, note: Path, source: str, number: int, candidate: Path) -> str:
    if not candidate.is_absolute():
        candidate = vault / candidate
    try:
        target = candidate.resolve()
    except OSError:
        target = None
    if target and target.is_relative_to(vault) and target.is_file():
        return markdown_link(note, target, parse_note(target, vault)["title"])
    if target and target.is_file() and source.startswith("file://"):
        return f"[Source {number}](<{source.replace(' ', '%20').replace('>', '%3E')}>)"
    if EXTERNAL_SCHEME_RE.match(source) and not source.startswith("file://"):
        url = source.replace(" ", "%20").replace(">", "%3E")
        return f"[Source {number}](<{url}>)"
    raise ValueError(f"--source local file must exist inside the bundle: {source}")

def project_origins(requested: Sequence[str], existing: str = "") -> list[str]:
    """Explicit provenance only; never infer scope or project identity from cwd."""
    projects = list(dict.fromkeys(
        [p.strip() for p in existing.split(",") if p.strip()]
        + list(requested)
    ))
    if any(not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", p) for p in projects):
        raise ValueError("--origin-project must be a stable lowercase project ID, not a path or URL")
    return projects

def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def preserved_original(vault: Path, capture: Path, fields: dict[str, str], checksum: str) -> Path | None:
    """Find a verified current or legacy archived original without relocating it."""
    candidates = []
    if fields.get("preserved_original"):
        candidates.append(vault / fields["preserved_original"])
    for folder in ("_raw", "raw"):
        directory = vault / folder / capture.stem
        if directory.is_dir():
            candidates.extend(directory.iterdir())
    for candidate in dict.fromkeys(candidates):
        resolved = candidate.resolve()
        if (any(resolved.is_relative_to(vault / folder) for folder in ("_raw", "raw"))
                and resolved.is_file() and file_sha256(resolved) == checksum):
            return resolved
    return None

HOOK_BLOCK = """## Knowflake (project knowledge)
- Project knowledge lives in `{vault}/`. Before non-trivial work, recall from it:
  `knowflake --vault {vault} search "<terms>" -n 5`, run from the project root.
- Read `{vault}/schema.md` for this project's placement rules. Write to the bundle only with
  the owner's permission.
"""
