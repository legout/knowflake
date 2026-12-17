"""Confirmed migration of legacy chains to portable twins (spec 0008 D2-D4).

`repair` shows a plan; only `repair --mapping FILE --apply` writes. The private job record
under .history/sb-repair/ holds backups, expected results and the legacy -> twin pairs.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import urllib.parse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

from .common import (
    ACTOR,
    EXTERNAL_SCHEME_RE,
    INDEX_END,
    INDEX_START,
    LINK_RE,
    REPAIR_DIR,
    SOURCE_ID_RE,
    _capture_fields,
    _mask_fenced_code,
    atomic_write_bytes,
    atomic_write_text,
    capture_anchors,
    file_sha256,
    log_with_entry,
    markdown_link,
    md_link_targets,
    note_files,
    note_kind,
    now_utc,
    parse_note,
    portable_source,
    previous_capture_link,
    repair_jobs,
    repair_pair_valid,
    require_complete,
    resolve_link,
    safe_dir,
    slugify,
    twin_digest,
    verified_text,
    write_lock,
)
from .doctor import Diagnosis, chain_order, doctor_findings, legacy_chains, local_sources
from .index import index_catalog, rebuild_index
from .maintenance import lint_counts, lint_findings, print_lint_summary
from .write import capture_document, capture_frontmatter, portable_original_link, source_resource_lines

FRONT_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.S)
LOG_CAPTURE_RE = re.compile(r"^(\* \*\*Source capture\*\*: `([^`\r\n]+)` from )([^\r\n]+)$", re.M)


class RepairTwin(NamedTuple):
    kind: str
    path: str
    legacy: str


@dataclass
class RepairChain:
    key: str
    count: int
    state: str
    twins: list[RepairTwin]
    users: list[str]
    candidate: str | None = None


@dataclass
class RepairReport:
    """Safe projection of the plan and outcome, never the private mapping or note bytes."""
    state: str
    chains: list[RepairChain]
    switches: list[str]
    log_entries: int
    manual: list[str]
    blockers: list[str]
    interrupted_job: str | None
    problems: list[str] = field(default_factory=list)
    lint_counts: Counter[str] | None = None
    diagnosis: Diagnosis | None = None


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def origins(fields: dict[str, str]) -> set[str]:
    return {p.strip() for p in fields.get("origin_projects", "").split(",") if p.strip()}


def rel_link(src: Path, target: Path) -> str:
    return urllib.parse.quote(os.path.relpath(target, src.parent).replace(os.sep, "/"), safe="/-._~")


def rendered(address: str) -> str:
    """How source_link writes a local address into a link destination."""
    return address.replace(" ", "%20").replace(">", "%3E")


def repo_candidate(root: Path, vault: Path, address: str) -> str | None:
    """The one project file whose path ends like the local address, as `repo:<path>`."""
    local = urllib.parse.unquote(address[7:]) if address.startswith("file://") else address
    parts = Path(local).parts
    if not parts:
        return None
    found = []
    # shortcut: walks the whole project root; upgrade to an index if real projects get slow.
    for directory, dirs, names in os.walk(root):
        here = Path(directory)
        dirs[:] = [d for d in dirs if not d.startswith(".") and (here / d).resolve() != vault]
        if parts[-1] in names:
            rel = (here / parts[-1]).relative_to(root).parts
            if tuple(parts[-len(rel):]) == rel:
                found.append("/".join(rel))
    return f"repo:{found[0]}" if len(found) == 1 else None


def address_evidence(root: Path, address: str, latest_original: str) -> str:
    if not address.startswith("repo:"):
        return "not-checkable"
    try:
        current = file_sha256(root / address[5:])
    except OSError:
        return "missing"
    return "latest-original-matches" if current == latest_original else "latest-original-differs"


def parse_mapping(data: bytes) -> list[dict | None]:
    entries: list[dict | None] = []
    for line in data.decode("utf-8").splitlines():
        if line.strip():
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                value = None
            entries.append(value if isinstance(value, dict) else None)
    return entries


def masked_code(line: str) -> str:
    """The line with inline code spans blanked to the same length, so positions stay valid."""
    return re.sub(r"`+[^`]*`+", lambda m: " " * len(m.group(0)), line)


def rewrite_lines(text: str, fix_line) -> str:
    """Apply fix_line to every line outside fenced code, keeping line endings."""
    raw = text.splitlines(keepends=True)
    masked, _ = _mask_fenced_code(text)  # Same line split, so masked[i] belongs to raw[i].
    return "".join(fix_line(line) if masked[i] else line for i, line in enumerate(raw))


def reset_review(header: str, at: str) -> str:
    """A revised file loses its whole verification and gets a new stamp, as with `page`.

    Line based: a `verified:` key with its indented continuation lines goes; every other
    owner line (status, owner fields, comments) stays as it is."""
    kept, skipping = [], False
    for line in header.split("\n"):
        if re.match(r"verified:", line):
            skipping = True
            continue
        if skipping and line[:1] in (" ", "\t"):
            continue
        skipping = False
        kept.append(line)
    header = "\n".join(kept)
    return re.sub(r"^generated:.*$", f"generated: {{ by: {ACTOR}, at: {at} }}", header, count=1, flags=re.M)


SOURCE_KEY_RE = re.compile(r"^(source|source_uri|original_uri|source_address):([ \t]+)(\"(?:[^\"\\]|\\.)*\")([ \t]*)$")
RESOURCE_RE = re.compile(r"^(\s+- \{ resource: )(\"(?:[^\"\\]|\\.)*\")( \})$")


def rewrite_header(header: str, replace) -> str:
    """Replace only real source values: the `sources` resources and the source keys `capture` and
    `page` write. Owner fields such as a note quoting a path stay byte for byte."""
    lines = header.split("\n")
    resources = set(source_resource_lines(lines))
    for i, line in enumerate(lines):
        for pattern, value_group in ((RESOURCE_RE, 2), (SOURCE_KEY_RE, 3)):
            if pattern is RESOURCE_RE and i not in resources:
                continue  # Only items of the real `sources:` list, never look-alikes in owner text.
            match = pattern.match(line)
            if not match:
                continue
            try:
                value = json.loads(match.group(value_group))
            except json.JSONDecodeError:
                continue
            new = replace(value)
            if new is not None:
                lines[i] = line[:match.start(value_group)] + json.dumps(new, ensure_ascii=False) + line[match.end(value_group):]
    return "\n".join(lines)


def rewrite_note(vault: Path, path: Path, text: str, sources: set[str], confirmed: dict,
                 assigned: dict, at: str) -> tuple[str, list[str]]:
    """Switch one page or note to the twins: exact version links, local sources, fragments kept."""
    rel = path.relative_to(vault).as_posix()
    problems: list[str] = []
    twin_of = {v["legacy"]: v for versions in confirmed.values() for v in versions}
    header = FRONT_RE.match(text)
    head_end = header.end() if header else 0
    cited = {resolve_link(vault, path, t) for _, t, _ in md_link_targets(text[head_end:])}
    chosen = {}
    for address in sorted(sources & confirmed.keys()):
        versions = confirmed[address]
        pick = assigned.get((rel, address))
        linked = [v for v in versions if v["legacy"] in cited]
        if pick:
            match = [v for v in versions if v["legacy_rel"] == pick]
            if not match:
                problems.append(f"{rel}: the assigned version is not part of this chain")
            elif linked and match[0] not in linked:
                problems.append(f"{rel}: the assigned version contradicts the version this file links; "
                                "correct the mapping (citations)")
            else:
                chosen[address] = match[0]
        elif len(versions) == 1 or len(linked) == 1:
            chosen[address] = versions[0] if len(versions) == 1 else linked[0]
        else:
            problems.append(f"{rel}: local source of a chain with several versions; assign the version "
                            "for this file in the mapping (citations)")

    def new_destination(dest: str) -> str | None:
        raw = dest.strip("<>")
        for address, version in chosen.items():
            if raw in (address, rendered(address)):
                return rel_link(path, version["twin"])
        if raw.startswith("#") or EXTERNAL_SCHEME_RE.match(raw):
            return None
        target, hashed, fragment = raw.partition("#")
        version = twin_of.get(resolve_link(vault, path, target)) if target else None
        if version is None:
            return None
        if hashed and version["anchors"].get(urllib.parse.unquote(fragment)) != 1:
            problems.append(f"{rel}: evidence anchor is not a unique heading of {version['legacy_rel']}")
        return rel_link(path, version["twin"]) + hashed + fragment

    autolinks = {}
    for address, version in chosen.items():
        for form in {address, rendered(address)}:
            autolinks[f"<{form}>"] = f"[{version['title']}]({rel_link(path, version['twin'])})"

    def fix_line(line: str) -> str:
        # Matches come from the masked line, so code spans are never read or changed.
        visible = masked_code(line)
        changes = []
        for match in LINK_RE.finditer(visible):
            new = new_destination(line[match.start("destination"):match.end("destination")])
            if new is not None:
                changes.append((match.start("destination"), match.end("destination"), new))
        taken = [(a, b) for a, b, _ in changes]
        for form, link in autolinks.items():
            for match in re.finditer(re.escape(form), visible):
                if not any(a <= match.start() < b for a, b in taken):
                    changes.append((match.start(), match.end(), link))
        for start, stop, new in sorted(changes, reverse=True):
            line = line[:start] + new + line[stop:]
        return line

    body = rewrite_lines(text[head_end:], fix_line)
    if not header:
        new = body
    else:
        legacy_rels = {v["legacy_rel"]: v["twin_rel"] for v in twin_of.values()}

        def replace(value: str) -> str | None:
            for address, version in chosen.items():
                if value == address:
                    return version["twin_rel"]
            return legacy_rels.get(value)  # A bundle source naming one legacy version moves to its own twin.

        meta = rewrite_header(header.group(1), replace)
        if meta != header.group(1) or body != text[head_end:]:
            meta = reset_review(meta, at)
        new = text[:header.start(1)] + meta + text[header.end(1):head_end] + body
    if (sources if new == text else local_sources(new)) & confirmed.keys():
        problems.append(f"{rel}: a local source in a form repair cannot replace; revise it by hand first")
    return new, problems


def build_plan(vault: Path, entries: list[dict | None] | None, root: Path, at: str, day: str,
               job: dict | None) -> dict:
    """The complete plan for preview and apply; raises ValueError for unsafe bundles."""
    files = note_files(vault, personal=False)
    log = vault / "log.md"
    if any(p.is_symlink() for p in [*files, log]) or (vault / ".history").is_symlink():
        raise ValueError("review symlinks before repair")
    blockers: list[str] = []
    manual: list[str] = []
    jobs = repair_jobs(vault)
    if any(j["state"] == "damaged" for j in jobs):
        blockers.append("an unreadable repair record exists; ask the owner, never guess")
    backup: dict[str, bytes] = {}
    job_pairs = {p[0]: p for p in job["pairs"]} if job else {}
    if job:
        for rel, before, _ in job["files"]:
            if before == "absent":
                continue  # Nothing to back up; resume sees the file as missing or as created.
            stored = job["dir"] / "backup" / rel
            data = stored.read_bytes() if stored.is_file() and not stored.is_symlink() else b""
            if sha(data) != before:
                blockers.append(f"{rel}: backup of the interrupted repair is missing or damaged; ask the owner")
            backup[rel] = data

    def read(path: Path) -> bytes:
        rel = path.relative_to(vault).as_posix()
        return backup[rel] if rel in backup else path.read_bytes()

    job_new = {p[1] for p in job_pairs.values() if p[5] == "new"}
    recorded = {p[0]: p for j in jobs if j["state"] == "complete" for p in j["pairs"]
                if repair_pair_valid(vault, *p[:5])}
    rows = [parse_note(p, vault) for p in files]
    by_id = defaultdict(list)
    for row in rows:
        sid = _capture_fields(vault / row["path"]).get("source_id") if note_kind(row) == "capture" else ""
        if sid and row["path"] not in job_new:
            by_id[sid].append(row["path"])
    chains = {}
    for address, paths in legacy_chains(vault, rows).items():
        order = chain_order(vault, paths)
        chains[address] = (order, (order or sorted(paths))[0].relative_to(vault).as_posix())

    mapped: dict[str, tuple[int, dict | None]] = {}
    for n, entry in enumerate(entries or [], 1):
        address = entry.get("legacy_address") if entry else None
        confirmed = bool(entry) and entry.get("confirmed") is True
        if not isinstance(address, str) or address not in chains:
            (blockers if confirmed else manual).append(
                f"mapping line {n}: no legacy chain with this address (stale or invalid mapping)")
        elif address in mapped:
            blockers.append(f"mapping line {n}: chain is listed twice")
        else:
            mapped[address] = (n, entry)

    plan: dict = {"chains": [], "pairs": [], "edits": {}, "log_entries": 0, "blockers": blockers,
                  "manual": manual, "template": [], "job": job, "twin_data": {}}
    confirmed_chains: dict[str, list[dict]] = {}
    assigned: dict[tuple[str, str], str] = {}
    used_ids: dict[str, str] = {}
    planned: set[str] = set()
    for address, (order, key) in sorted(chains.items(), key=lambda item: item[1][1]):
        order = order or []
        versions = [p.relative_to(vault).as_posix() for p in order]
        n, entry = mapped.get(address, (0, {}))
        entry = entry or {}
        latest = _capture_fields(order[-1]).get("original_sha256", "") if order else ""
        info: dict = {"key": key, "count": len(order), "state": "open", "twins": []}
        if order and all(v in recorded for v in versions):
            info["state"] = "migrated"
        if entry.get("confirmed") is not True:
            candidate = repo_candidate(root, vault, address) if order and info["state"] == "open" else None
            info["candidate"] = address_evidence(root, candidate, latest) if candidate else "no-candidate"
            if not order:
                manual.append(f"{key}: unclear version order; ask the owner to resolve the chain")
            elif info["state"] == "open":
                plan["template"].append({
                    "legacy_address": address,
                    "versions": [{"path": v, "sha256": file_sha256(vault / v), "source_version": "", "target": ""}
                                 for v in versions],
                    "source_id": "", "address": candidate or "", "address_evidence": info["candidate"],
                    "accept_address_mismatch": False, "confirmed": False, "citations": []})
            plan["chains"].append(info)
            continue
        info["state"] = "confirmed" if info["state"] == "open" else info["state"]
        plan["chains"].append(info)
        where = f"mapping line {n}"
        problems = []
        sid, target_address, listed = entry.get("source_id"), entry.get("address"), entry.get("versions")
        if not isinstance(sid, str) or not SOURCE_ID_RE.fullmatch(sid):
            problems.append(f"{where}: source_id must match [a-z0-9][a-z0-9._-]*, at most 80 characters")
            sid = ""
        elif sid in used_ids:
            problems.append(f"{where}: two legacy chains map to the same source ID")
        used_ids[sid] = key
        if not order:
            problems.append(f"{where}: unclear version order in {key}; ask the owner")
        if (not isinstance(listed, list) or not all(isinstance(v, dict) for v in listed)
                or [v.get("path") for v in listed] != versions
                or any(v.get("sha256") != file_sha256(vault / v["path"]) for v in listed)):
            problems.append(f"{where}: versions do not match the current chain {key}; write a new mapping")
            listed = []
        if not isinstance(target_address, str):
            problems.append(f"{where}: address must be a portable address")
            target_address = ""
        version_ids = []
        for v in listed:
            value = v.get("source_version", "")
            try:
                portable_source(sid or "x", target_address, value if isinstance(value, str) else "\n", root)
            except ValueError as exc:
                problems.append(f"{where}: {exc}")
                break
            version_ids.append(value)
        evidence = address_evidence(root, target_address, latest) if target_address else "missing"
        if evidence != "latest-original-matches" and entry.get("accept_address_mismatch") is not True:
            problems.append(f"{where}: the address does not prove the latest original ({evidence}); "
                            "clarify with the owner and set accept_address_mismatch")
        for citation in entry.get("citations") or []:
            if (not isinstance(citation, dict) or not isinstance(citation.get("file"), str)
                    or not isinstance(citation.get("version"), str)):
                problems.append(f"{where}: citations need file and version strings")
            elif citation["version"]:
                key_ = (citation["file"], address)
                if assigned.get(key_, citation["version"]) != citation["version"]:
                    problems.append(f"{where}: contradictory version assignments for one file (citations)")
                assigned[key_] = citation["version"]
        if problems:
            blockers.extend(problems)
            continue
        twins = []
        for i, legacy in enumerate(order):
            rel, v = versions[i], listed[i]
            fields = _capture_fields(legacy)
            text = verified_text(read(legacy))
            if text is None or fields.get("capture_scope") not in ("full", "excerpt"):
                problems.append(f"{rel}: stored text does not match its content hash; no twin without proof")
                continue
            title, body = text
            twin = {"legacy": legacy, "legacy_rel": rel, "title": title, "text": body, "fields": fields,
                    "address": target_address,
                    "version": version_ids[i], "anchors": capture_anchors(read(legacy).decode("utf-8"))}
            target = v.get("target") or ""
            if target or rel in recorded or (rel in job_pairs and job_pairs[rel][5] == "reused"):
                target = target or (recorded.get(rel) or job_pairs[rel])[1]
                path = vault / target if isinstance(target, str) else vault
                if not (isinstance(target, str) and target in by_id.get(sid, [])
                        and twin_matches(path, fields, body, sid, target_address, version_ids[i])):
                    problems.append(f"{rel}: the mapped twin is not an exact portable copy with this source ID "
                                    "(text, original, scope, origin and address must match)")
                    continue
                twin.update(kind="reused", twin=path, twin_rel=target, data=path.read_bytes())
            else:
                twin.update(kind="new", twin_rel=job_pairs[rel][1] if rel in job_pairs else "")
            twins.append(twin)
        kinds = {t["kind"] for t in twins}
        if problems or len(kinds) > 1:
            blockers.extend(problems or [f"{key}: some versions have twins and others not; map every version "
                                         "or none to existing captures"])
            continue
        if kinds == {"new"} and by_id.get(sid):
            blockers.append(f"{key}: this source ID already has captures; map each version to its exact twin "
                            "(target) instead of appending to that chain")
            continue
        names: set[str] = set()
        for i, twin in enumerate(twins):
            if twin["kind"] == "reused":
                previous = previous_capture_link(twin["data"].decode("utf-8", errors="replace"))
                before = resolve_link(vault, twin["twin"], previous) if previous else None
                if before != (twins[i - 1]["twin"] if i else None):
                    blockers.append(f"{key}: the mapped twins are not in the same version order")
                    break
                continue
            if not twin["twin_rel"]:
                stem, number = slugify(twin["title"]), 1
                while True:
                    candidate = f"sources/{day}/{stem}{'' if number == 1 else f'-{number}'}.md"
                    if not (vault / candidate).exists() and candidate not in planned | names:
                        break
                    number += 1
                twin["twin_rel"] = candidate
            names.add(twin["twin_rel"])
            twin["twin"] = vault / twin["twin_rel"]
            twin["data"] = twin_bytes(root, twin, twins[i - 1] if i else None, sid, target_address)
            plan["twin_data"][twin["twin_rel"]] = twin["data"]
        for twin in twins:
            if twin["twin_rel"] in planned or any(c in twin["twin_rel"] + twin["legacy_rel"] for c in "`|"):
                blockers.append(f"{twin['twin_rel']}: twin path collides or cannot be recorded")
            planned.add(twin["twin_rel"])
            plan["pairs"].append((twin["legacy_rel"], twin["twin_rel"], sid, sha(twin["text"].encode("utf-8")),
                                  twin_digest(twin["data"]), twin["kind"]))
        info["twins"] = [RepairTwin(t["kind"], t["twin_rel"], t["legacy_rel"]) for t in twins]
        confirmed_chains[address] = twins

    # Index citations once per note, using the original bytes (backups on resume).
    unconfirmed = chains.keys() - confirmed_chains.keys()
    templates = {line["legacy_address"]: line for line in plan["template"] if len(line["versions"]) > 1}
    versions = {address: set(chains[address][0] or []) for address in unconfirmed}
    address_of = {path: address for address, paths in versions.items() for path in paths}
    users = defaultdict(list)
    blocked = bool(blockers)  # A blocked mapping still needs a preview, but no edits.
    for row in rows:
        if note_kind(row) == "capture":
            continue
        rel = row["path"]
        path = vault / rel
        data = read(path)
        try:
            text = data.decode("utf-8")
            writable = not blocked
        except UnicodeDecodeError:
            if not blocked:
                blockers.append(f"{path.relative_to(vault)}: not UTF-8; revise by hand")
            text = data.decode("utf-8", errors="replace")
            writable = False
        sources = local_sources(text)
        if unconfirmed:
            targets = {resolve_link(vault, path, t) for _, t, _ in md_link_targets(text)}
            linked = {address_of[t] for t in targets if t in address_of}
            for address in (sources & unconfirmed) | linked:
                _, key = chains[address]
                users[key].append(rel)
            for address in sources & templates.keys():
                if len(targets & versions[address]) != 1:
                    templates[address]["citations"].append({"file": rel, "version": ""})
        if writable and confirmed_chains:
            new, problems = rewrite_note(vault, path, text, sources, confirmed_chains, assigned, at)
            blockers.extend(problems)
            if new != text:
                plan["edits"][rel] = (data, new.encode("utf-8"))
    for info in plan["chains"]:
        info["users"] = sorted(users[info["key"]])
    if blocked:
        return plan

    by_rel = {t["legacy_rel"]: (address, t) for address, twins in confirmed_chains.items() for t in twins}
    # The job entry is required: a missing log is created like write_log does, also on resume.
    created = bool(job) and any(rel == "log.md" and before == "absent" for rel, before, _ in job["files"])
    data = None if created or not (log.is_file() or "log.md" in backup) else read(log)
    text = data.decode("utf-8", errors="replace") if data is not None else "# Update Log\n"

    def portable_entry(match: re.Match) -> str:
        address, twin = by_rel.get(match.group(2), ("", None))
        if twin is None or match.group(3) != address:
            return match.group(0)
        plan["log_entries"] += 1
        return f"{match.group(1)}`{twin['address']}` (local address replaced by repair; twin `{twin['twin_rel']}`)"

    new = LOG_CAPTURE_RE.sub(portable_entry, text)
    if local_sources(LOG_CAPTURE_RE.sub("", new)) & confirmed_chains.keys():
        manual.append("log.md: a local source outside capture entries; revise by hand")
    plan["log"] = (data, new)
    for directory in index_catalog(vault, files):
        index = directory / "index.md"
        if index.is_file():
            text = index.read_text(encoding="utf-8", errors="replace")
            human = re.sub(re.escape(INDEX_START) + ".*?" + re.escape(INDEX_END), "", text, flags=re.S)
            legacy = {t["legacy"] for twins in confirmed_chains.values() for t in twins}
            if (local_sources(human) & confirmed_chains.keys()
                    or {resolve_link(vault, index, t) for _, t, _ in md_link_targets(human)} & legacy):
                manual.append(f"{index.relative_to(vault)}: private reference in human-written text; revise by hand")
    return plan


def twin_matches(path: Path, legacy: dict, text: str, sid: str, address: str, version: str) -> bool:
    """An existing capture is the exact portable twin of a legacy version (spec 0008 D2)."""
    if path.is_symlink() or not path.is_file():
        return False
    fields = _capture_fields(path)
    stored = verified_text(path.read_bytes())
    return (stored is not None and stored[1] == text and fields.get("source_id") == sid
            and fields.get("source_address") == address and fields.get("source_version", "") == version
            and fields.get("original_sha256") == legacy.get("original_sha256")
            and fields.get("capture_scope") == legacy.get("capture_scope") and origins(fields) == origins(legacy))


def twin_bytes(root: Path, twin: dict, previous: dict | None, sid: str, address: str) -> bytes:
    """The portable copy `capture --source-id` would have written for this legacy version."""
    fields, path = twin["fields"], twin["twin"]
    at = (re.search(r"\bat: *([^ ,}]+)", fields.get("generated", "")) or ["", now_utc()])[1]
    repo_target = root.resolve() / address[5:] if address.startswith("repo:") else None
    link = portable_original_link(path, address, twin["version"], repo_target)
    front = capture_frontmatter(at, fields["capture_scope"], address, fields["content_sha256"],
                                fields.get("original_sha256", ""), sid, twin["version"],
                                [p.strip() for p in fields.get("origin_projects", "").split(",") if p.strip()])
    previous_link = markdown_link(path, previous["twin"], previous["title"]) if previous else None
    return capture_document(front, twin["title"], twin["text"], [f"- {link}"], previous_link).encode("utf-8")


def job_record(job_id: str, state: str, at: str, day: str, mapping: str, pairs: list, files: list) -> str:
    lines = [f"# Repair job {job_id}", "",
             "Private record of `knowflake repair`: backups, expected results and the legacy -> twin pairs. "
             "Keep it with the local history; never share it or edit it by hand.", "",
             f"- state: {state}", f"- at: {at}", f"- day: {day}", f"- mapping: {mapping}", "",
             "## Pairs", "", "| Legacy capture | Portable twin | Source ID | Text SHA-256 | Twin SHA-256 | Twin |",
             "|---|---|---|---|---|---|"]
    lines += [f"| `{a}` | `{b}` | {c} | {d} | {e} | {f} |" for a, b, c, d, e, f in pairs]
    lines += ["", "## Files", "", "| File | Before SHA-256 | After SHA-256 |", "|---|---|---|"]
    lines += [f"| `{a}` | {b} | {c} |" for a, b, c in files]
    return "\n".join(lines) + "\n"


def changed_files(plan: dict, day: str, job_id: str) -> dict[str, tuple[bytes | None, bytes]]:
    """Every pending job adds one log entry, even if it only provides twins."""
    edits = dict(plan["edits"])
    before, text = plan["log"]
    reused = sum(p[5] == "reused" for p in plan["pairs"])
    chains = len({p[2] for p in plan["pairs"]})
    message = (f"job `{job_id}`: {chains} legacy chain(s), {len(plan['pairs']) - reused} new and {reused} "
               f"reused twin(s) ({', '.join(f'`{p[1]}`' for p in plan['pairs'])}); "
               f"{len(edits)} file(s) switched ({', '.join(f'`{f}`' for f in sorted(edits)) or 'none'})")
    edits["log.md"] = (before, log_with_entry(text, "Repair", message, day).encode("utf-8"))
    return edits


def plan_lines(report: RepairReport, applying: bool) -> list[str]:
    """The plan as report lines: bundle-relative paths, counts and categories, never source values."""
    chains = report.chains
    counts = {s: sum(c.state == s for c in chains) for s in ("open", "confirmed", "migrated")}
    lines = [f"[knowflake] repair {'plan' if applying else 'dry run'}: {len(chains)} legacy chain(s): {counts['open']} open, "
             f"{counts['confirmed']} confirmed, {counts['migrated']} migrated" + ("" if applying else "; nothing changed")]
    if report.interrupted_job:
        lines.append(f"    interrupted job {report.interrupted_job}: --apply with the same mapping resumes it")
    for info in chains:
        lines.append(f"    chain {info.key} ({info.count} version(s)): {info.state}")
        if info.state == "open":
            lines.append(f"        repo: candidate: {info.candidate}; fill source_id, check "
                         "address and set confirmed in a mapping (--write-mapping)")
        for kind, twin, legacy in info.twins:
            lines.append(f"        {'recorded' if info.state == 'migrated' else kind} twin {twin} <- {legacy}")
        lines += [f"        cited by {user}" for user in info.users]
    lines += [f"    switch: {rel}" for rel in report.switches]
    if report.log_entries:
        lines.append(f"    log: {report.log_entries} capture entr(ies) get the portable address, plus one repair entry")
    lines += [f"    manual: {item}" for item in report.manual]
    lines += [f"    blocker: {item}" for item in report.blockers]
    return lines


def publish_new(vault: Path, path: Path, data: bytes) -> None:
    """Make fully written bytes appear at a new path at once, never replacing an existing file.

    An interruption leaves at most a hidden temporary file, which no reader picks up."""
    safe_dir(vault, path.parent)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temp.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp, path)  # Fails if the path exists, unlike a rename.
    finally:
        temp.unlink(missing_ok=True)


def write_template(vault: Path, target: Path, lines: list[dict]) -> None:
    """Create the private mapping template exclusively, outside the bundle."""
    if target.parent.resolve().joinpath(target.name).is_relative_to(vault):
        raise ValueError("the mapping holds local addresses; write it outside the bundle")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(target, flags, 0o600)
    except FileExistsError:
        raise ValueError("the mapping file already exists; choose a new path") from None
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.writelines(json.dumps(line, ensure_ascii=False) + "\n" for line in lines)


def apply_plan(vault: Path, plan: dict, at: str, day: str, mapping_sha: str) -> tuple[str, list[str]]:
    """Back up, provide the twins, switch the files and record the job. Returns (state, problems);
    the caller rebuilds the index and completes the job only after a clean structural check."""
    job = plan["job"]
    job_id = job["id"] if job else f"{at.replace(':', '').replace('-', '')}-{mapping_sha[:12]}"
    edits = changed_files(plan, day, job_id)
    files = sorted((rel, sha(before) if before is not None else "absent", sha(after))
                   for rel, (before, after) in edits.items())
    pairs = plan["pairs"]
    if job:
        if sorted(job["files"]) != files or sorted(job["pairs"]) != sorted(pairs):
            return "stopped", ["the plan changed since the interrupted run; ask the owner before resuming"]
        folder = job["dir"]
        safe_dir(vault, folder)
    else:
        folder = vault / REPAIR_DIR / job_id
        safe_dir(vault, folder.parent)
        folder.mkdir()
        catalog = index_catalog(vault)
        for rel, data in [*((r, b) for r, (b, _) in edits.items() if b is not None),
                          *(((d / "index.md").relative_to(vault).as_posix(), (d / "index.md").read_bytes())
                            for d in catalog if (d / "index.md").is_file())]:
            stored = folder / "backup" / rel
            safe_dir(vault, stored.parent)
            with stored.open("xb") as stream:
                stream.write(data)
        atomic_write_text(folder / "job.md", job_record(job_id, "started", at, day, mapping_sha, pairs, files))
    finish = (folder / "job.md", job_record(job_id, "complete", at, day, mapping_sha, pairs, files))
    if job and job["state"] == "switched":
        # Everything was switched; only completion is left, and only while every switched file
        # still has the recorded result. A restored or edited file is a foreign change.
        if not all(repair_pair_valid(vault, *pair[:5]) for pair in pairs):
            return "stopped", ["a recorded twin no longer matches; ask the owner"]
        changed = [rel for rel, _, after in files if digest(vault / rel) != after]
        if changed:
            return "stopped", [f"{rel}: changed by someone else since the switch; stop and ask the owner"
                               for rel in changed]
        plan["finish"] = finish
        return "switched", []
    expected = {t[1]: t for t in pairs}
    twins = plan["twin_data"]
    problems = []
    for rel, (before, after) in edits.items():
        allowed = {sha(after), sha(before) if before is not None else "absent"}
        if (digest(vault / rel) or "absent") not in allowed:
            problems.append(f"{rel}: changed by someone else since the backup; stop and ask the owner")
    for rel in twins:
        path = vault / rel
        if path.is_symlink() or path.exists() and twin_digest(path.read_bytes()) != expected[rel][4]:
            problems.append(f"{rel}: another file occupies the twin path; stop and ask the owner")
    if problems:
        return "stopped", problems
    for rel, data in twins.items():
        if not (vault / rel).exists():
            publish_new(vault, vault / rel, data)
    for pair in pairs:
        if not repair_pair_valid(vault, *pair[:5]):
            return "stopped", [f"{pair[1]}: twin check failed; nothing was switched"]
    for rel, (before, after) in sorted(edits.items()):
        if before is None and digest(vault / rel) is None:
            publish_new(vault, vault / rel, after)  # The missing log, created once and never over a file.
        elif before is not None and digest(vault / rel) == sha(before):
            atomic_write_bytes(vault / rel, after)
    atomic_write_text(folder / "job.md", job_record(job_id, "switched", at, day, mapping_sha, pairs, files))
    plan["finish"] = finish
    return "switched", []


def digest(path: Path) -> str | None:
    """SHA-256 of a regular file, or None when it is absent."""
    return sha(path.read_bytes()) if path.is_file() and not path.is_symlink() else None


def pending(plan: dict, vault: Path) -> bool:
    recorded = {p[:4] for j in repair_jobs(vault) if j["state"] == "complete" for p in j["pairs"]}
    return bool(plan["edits"] or plan["log_entries"] or any(p[:4] not in recorded for p in plan["pairs"]))


def _prepare(vault: Path, root: Path, mapping: Path | None, *, apply: bool) -> tuple[dict, str, str, str]:
    try:
        mapping_bytes = mapping.read_bytes() if mapping else b""
        entries = parse_mapping(mapping_bytes) if mapping else None
        mapping_sha = sha(mapping_bytes)
        jobs = repair_jobs(vault)
        unfinished = [j for j in jobs if j["state"] in ("started", "switched")]
        job = unfinished[0] if unfinished and unfinished[0]["mapping"] == mapping_sha else None
        at = job["at"] if job else now_utc()
        day = job["day"] if job else dt.date.today().isoformat()
        plan = build_plan(vault, entries, root, at, day, job)
        if apply and unfinished and not job:
            plan["blockers"].append("an interrupted repair with another mapping exists; rerun it with its mapping")
        if len(unfinished) > 1:
            plan["blockers"].append("several interrupted repair jobs exist; ask the owner")
        return plan, at, day, mapping_sha
    except (OSError, UnicodeDecodeError):
        raise ValueError("cannot read the bundle or mapping safely; check paths and permissions") from None


def write_mapping(vault: Path, root: Path, target: Path, mapping: Path | None = None) -> int:
    require_complete(vault)
    plan, _, _, _ = _prepare(vault, root, mapping, apply=False)
    try:
        write_template(vault, target, plan["template"])
    except OSError:
        raise ValueError("cannot write the private mapping safely; check paths and permissions") from None
    return len(plan["template"])


def repair_bundle(vault: Path, root: Path, mapping: Path | None, *, apply: bool) -> RepairReport:
    """Always re-read both the mapping and the bundle under the lock on apply."""
    if apply and mapping is None:
        raise ValueError("a mapping is required to apply a repair")
    with write_lock(vault) if apply else contextlib.nullcontext():
        plan, at, day, mapping_sha = _prepare(vault, root, mapping, apply=apply)
        report = RepairReport(
            state="blocked" if plan["blockers"] else "preview",
            chains=[RepairChain(**info) for info in plan["chains"]],
            switches=sorted(plan["edits"]), log_entries=plan["log_entries"],
            manual=plan["manual"], blockers=plan["blockers"],
            interrupted_job=plan["job"]["id"] if plan["job"] else None,
        )
        if report.blockers or not apply:
            return report
        if not pending(plan, vault):
            report.state = "unchanged"
            return report
        try:
            report.state, report.problems = apply_plan(vault, plan, at, day, mapping_sha)
            if report.state == "switched":
                rebuild_index(vault)
                lint = lint_findings(vault)
                report.lint_counts = lint_counts(lint)
                if lint.blockers:
                    report.problems = ["structural defects remain; run `lint`, fix them, then rerun the same command to complete"]
                else:
                    atomic_write_text(*plan["finish"])
                    report.state = "complete"
        except OSError:
            raise OSError("interrupted by a file error; fix it and rerun the same command to resume") from None
        if report.state == "complete":
            report.diagnosis = doctor_findings(vault)
        return report


def cmd_repair(vault: Path, mapping: str | None, write_to: str | None, apply: bool,
               project_root: str | None) -> int:
    vault = vault.resolve()
    root = Path(project_root).expanduser().resolve() if project_root else vault.parent
    path = Path(mapping).expanduser() if mapping else None
    if write_to:
        count = write_mapping(vault, root, Path(write_to).expanduser(), path)
        print(f"[knowflake] repair: wrote a private mapping template with {count} chain(s); it holds "
              "local addresses, keep it outside Git. Fill source_id, check address, set confirmed")
        return 0
    report = repair_bundle(vault, root, path, apply=apply)
    print("\n".join(plan_lines(report, apply)))
    if report.blockers:
        print("[knowflake] repair: blocked; nothing was written" if apply else "[knowflake] repair: blocked; resolve before --apply")
        return 1
    if not apply:
        return 0
    if report.state == "unchanged":
        print("[knowflake] repair: nothing to do; no backup, log entry or index written")
        return 0
    if report.lint_counts is not None:
        print_lint_summary(report.lint_counts)
    for problem in report.problems:
        print(f"    problem: {problem}")
    if report.diagnosis is None:
        print(f"[knowflake] repair: {report.state}; the job is recorded as interrupted, rerun the same command after the fix")
        return 1
    pairs = sum(len(chain.twins) for chain in report.chains)
    print(f"[knowflake] repair: complete; {pairs} pair(s) recorded privately under {REPAIR_DIR.as_posix()}/")
    actions, hints = report.diagnosis
    print(f"[knowflake] repair: doctor now reports {len(actions)} action(s), {len(hints)} hint(s)")
    for action in actions:
        print(f"    action: {action}")
    return 0
