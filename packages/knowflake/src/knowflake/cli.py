#!/usr/bin/env python3
"""knowflake — knowflake CLI: OKF v0.2 Markdown bundle plus a rebuildable SQLite FTS5 index.

Stdlib only. Markdown is the source of truth; directory index.md blocks and
index.db are generated views that `index` rebuilds. Run `knowflake <command> --help`
for flags.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from typing import Any

from .common import (
    HOOK_BLOCK,
    PAGE_FOLDERS,
    VALID_STATUS,
    VALID_TYPES,
    CaptureInfo,
    KnowflakeError,
    bundle_path,
    is_bundle,
    page_list,
    vault_lock,
    vault_root,
)
from .doctor import cmd_doctor
from .graph import cmd_graph
from .index import (
    cmd_eval,
    cmd_search,
    engine_label,
    print_index,
    print_passage,
    print_passage_miss,
)
from .maintenance import (
    cmd_dedup,
    cmd_lint,
    cmd_orphans,
    cmd_share,
)
from .publication import PublicationPreview, read_selection
from .publication_reader import Publication
from .publication_s3 import publish
from .reader import Bundle
from .repair import cmd_repair
from .write import (
    WriteResult,
    cmd_retract,
    initialize,
    pending_capture_note,
    read_retract_value,
)


def read_body(body_file: str) -> str:
    """Read --body-file ('-' = stdin) as UTF-8 text with its line endings intact."""
    try:
        data = sys.stdin.buffer.read() if body_file == "-" else Path(body_file).expanduser().read_bytes()
        return data.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise KnowflakeError("unreadable_input", f"cannot read --body-file {body_file}: {exc}") from None


def cmd_init(vault: Path, language: str | None = None, search_languages: str | None = None) -> int:
    vault = vault.resolve()
    codes = search_languages.split(",") if search_languages is not None else None
    report = initialize(vault, language, codes)
    if report is None:
        print(f"[knowflake] {vault} is already a bundle; nothing written. State the wiki and search "
              "languages under 'Owner conventions' in its schema.md")
        return 0
    print(f"[knowflake] OKF v0.2 bundle ready: {vault}")
    try:
        hook_vault = vault.relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        # A bundle outside the project (e.g. the global one) needs no project hook;
        # an absolute path would not survive another checkout or machine.
        print("[knowflake] Bundle is outside the current directory; no project AGENTS.md hook printed.")
    else:
        print("[knowflake] Add this block to the project's AGENTS.md:\n")
        print(HOOK_BLOCK.format(vault=hook_vault))
    return print_index(vault, report)


def show_write(vault: Path, result: WriteResult, label: str, suffix: str = "") -> int:
    vault = vault.resolve()
    print(f"[knowflake] {label}: {vault / result.path}{suffix}")
    return print_index(vault, result.index) if result.index else 0


class _CliBundle(Bundle):
    @staticmethod
    def _source_path(source: str) -> Path:
        # Keep the URI verbatim for capture identity, expand only for local lookup.
        return Bundle._source_path(source).expanduser()


def related_paths(vault: Path, args: argparse.Namespace) -> list[str]:
    vault = vault.resolve()
    return [str(bundle_path(vault, path)) for path in getattr(args, "related", [])]


def cmd_add(vault: Path, args: argparse.Namespace) -> int:
    target = str(bundle_path(vault.resolve(), args.supersedes)) if args.supersedes else None
    result = _CliBundle(vault).add(
        args.title, args.body, note_type=args.type, status=args.status, tags=args.tags.split(","),
        sources=args.source, related=related_paths(vault, args), supersedes=target,
        stale_after=getattr(args, "stale_after", ""), origin_projects=getattr(args, "origin_project", ()),
    )
    return show_write(vault, result, "created dated note (not a maintained page)")


def cmd_idea(vault: Path, text: str, args: argparse.Namespace) -> int:
    result = Bundle(vault).idea(text, tags=args.tags.split(","), origin_projects=args.origin_project)
    return show_write(vault, result, "created dated note (not a maintained page)")


def cmd_page(vault: Path, args: argparse.Namespace) -> int:
    result = _CliBundle(vault).page(
        args.kind, args.title, args.body, related=related_paths(vault, args), sources=args.source,
        status=args.status, tags=args.tags.split(",") if args.tags is not None else None,
        aliases=args.alias, stale_after=args.stale_after, origin_projects=args.origin_project,
        expect_sha256=args.expect_sha256, reason=args.reason, drop_evidence=args.drop_evidence,
    )
    return show_write(vault, result, "wiki page")


def cmd_capture(vault: Path, args: argparse.Namespace) -> int:
    if args.project_root is not None and args.source_id is None:
        raise ValueError("--project-root needs --source-id (portable capture)")
    root = Path(args.project_root).expanduser() if args.project_root else None
    original = Path(args.original).expanduser().resolve() if args.original else None
    result = _CliBundle(vault, project_root=root).capture(
        args.title, args.body, source=args.source, source_id=args.source_id,
        source_version=args.source_version, scope=args.scope, original=original,
        archive_original=args.archive_original, origin_projects=args.origin_project,
    )
    label = "captured" if result.index else "existing capture"
    return show_write(vault, result, label, pending_capture_note(vault.resolve()))


def cmd_verify(vault: Path, rel: str, by: str) -> int:
    result = Bundle(vault).verify(str(bundle_path(vault.resolve(), rel)), by=by)
    print(f"[knowflake] verified: {rel} (by {by.strip()})")
    return print_index(vault.resolve(), result.index) if result.index else 0


def emit(data: dict) -> None:
    print(json.dumps(data, ensure_ascii=False))


def emit_error(code: str, message: str) -> int:
    emit({"status": "error", "code": code, "message": message})
    return 1


def cmd_ingest(vault: Path, args: argparse.Namespace) -> int:
    supplied = {"text": args.body} if args.input == "-" else {
        "path": Path(args.input).expanduser(), "metadata": args.metadata,
        "reading_copy": Path(args.reading_copy).expanduser() if args.reading_copy else None}
    if supplied.get("metadata"):
        supplied["metadata"] = Path(supplied["metadata"]).expanduser()
    result = Bundle(vault).ingest(**supplied, title=args.title, source_id=args.source_id, address=args.address,
                                  new_source=args.new_source, scope=args.scope,
                                  archive_original=not args.no_archive_original, assets=args.asset,
                                  edition=args.edition)
    if args.json:
        emit(asdict(result))
    elif result.status == "needs_selection":
        print("[knowflake] needs_selection: nothing written; repeat with --source-id ID or --new-source")
        for candidate in result.candidates:
            print(f"  {candidate['source_id']}\t{candidate['title']}")
    else:
        print(f"[knowflake] {result.status}: {result.path} (source {result.source_id}, capture {result.capture_id})")
        for warning in result.warnings:
            print(f"[knowflake] warning: {warning}", file=sys.stderr)
    return {"incomplete": 1, "needs_selection": 3}.get(result.status, 0)


def cmd_search_json(vault: Path, args: argparse.Namespace) -> int:
    result = Bundle(vault).search(args.query, limit=args.limit, show_all=args.all, raw=args.fts,
                                  personal=args.personal, passages=args.passages, source_id=args.source_id,
                                  capture_id=args.capture_id, history=args.history,
                                  backend=args.backend, mode=args.mode, model=model_path(args))
    # An optional backend adds its name, mode and analyzer; the default result keeps its fields.
    emit({"status": "ok", **asdict(result)})
    return 0


def model_path(args: argparse.Namespace) -> Path | None:
    return Path(args.model).expanduser() if args.model else None


def cmd_index(vault: Path, args: argparse.Namespace) -> int:
    if not args.backend:
        return print_index(vault.resolve(), Bundle(vault).index())
    build = Bundle(vault).refresh_search(backend=args.backend, model=model_path(args))
    if args.json:
        emit({"status": "ok", **asdict(build)})
    else:
        print(f"[knowflake] {build.backend} search: {build.targets} passage(s) of {build.captures} capture(s), "
              f"{'full text and vectors' if 'hybrid' in build.modes else 'full text'} ({build.analyzer}), build {build.build_id}")
    return 0


def print_capture(capture: CaptureInfo) -> None:
    label = ", ".join(filter(None, (capture.edition and f"edition {capture.edition}", capture.scope,
                                    f"original {capture.original_status}",
                                    "preferred" if capture.preferred else "not preferred")))
    print(f"  {capture.capture_id}  {capture.path}\n    {capture.title}  [{label}]  {capture.captured_at}")
    for warning in capture.warnings:
        print(f"    warning: {warning}")


def cmd_sources(vault: Path, args: argparse.Namespace) -> int:
    sources = Bundle(vault).sources()
    if args.json:
        emit({"status": "ok", "sources": [asdict(source) for source in sources]})
        return 0
    for source in sources:
        current = source.preferred_capture_id or "none"
        print(f"{source.source_id}\t{source.title}\t{len(source.captures)} capture(s)\tpreferred: {current}")
    if not sources:
        print("[knowflake] No sources yet.")
    return 0


def cmd_source(vault: Path, args: argparse.Namespace) -> int:
    source = Bundle(vault).source(args.source_id)
    if args.json:
        emit({"status": "ok", **asdict(source)})
        return 0
    print(f"{source.source_id}  {source.title}  ({source.path})")
    for address in source.addresses:
        print(f"  address: {address.get('address')}{'' if address.get('current') else ' (former)'}")
    print(f"  preferred capture: {source.preferred_capture_id or 'none; every capture is searchable'}")
    for capture in source.captures:
        print_capture(capture)
    return 0


def cmd_promote(vault: Path, args: argparse.Namespace) -> int:
    capture = Bundle(vault).promote(args.capture_id)
    if args.json:
        emit({"status": "ok", **asdict(capture)})
        return 0
    print(f"[knowflake] promoted: source {capture.source_id} now prefers")
    print_capture(capture)
    return 0


def print_publication(preview: PublicationPreview) -> None:
    to, index = preview.destination, preview.index
    print("[knowflake] publication preview; nothing was written or sent")
    print(f"destination: s3://{to.bucket}/{to.prefix}\n  endpoint: {to.endpoint or 'provider default'}")
    print(f"bundle: {preview.bundle_id}")

    def show(file, indent: str) -> None:
        print(f"{indent}{file.kind}  {file.path}  {file.bytes} bytes  sha256 {file.sha256}")

    for source in preview.sources:
        print(f"source: {source.source_id}  {source.title}")
        for address in source.addresses:
            print(f"  address: {address.get('address')}{'' if address.get('current') else ' (former)'}")
        print(f"  preferred capture: {source.preferred_capture_id or 'none'}")
        show(source.record, "  ")
        for capture in source.captures:
            print(f"  capture: {capture.capture_id}  {capture.title}\n"
                  f"    edition: {capture.edition or 'not stated'}  scope: {capture.scope}  "
                  f"captured: {capture.captured_at}")
            coverage = capture.coverage or {}
            print(f"    coverage: {coverage.get('page_count', 'unknown')} page(s)" if coverage else
                  "    coverage: not supplied")
            pages: dict[tuple, list[int]] = {}
            for page in coverage.get("pages", []):
                facts = page["status"], page.get("method"), tuple(page.get("issues", []))
                pages.setdefault(facts, []).append(page["pdf_page"])
            for (status, method, issues), found in sorted(pages.items(), key=lambda item: min(item[1])):
                print(f"      {page_list(sorted(found))}: {status}{f', method {method}' if method else ''}"
                      + (f"; issues: {'; '.join(issues)}" if issues else ""))
            if capture.extraction:
                print("    extraction: " + ", ".join(f"{k} {v}" for k, v in capture.extraction.items()))
            for warning in capture.warnings:
                print(f"    warning: {warning}")
            for file in capture.files:
                show(file, "    ")
            digest = f"  sha256 {capture.original.sha256}" if capture.original.sha256 else ""
            print(f"    original: {capture.original.status}{digest}")
    print(f"archived originals to transfer: {len(preview.originals) or 'none'}")
    for original in preview.originals:
        print(f"  sha256 {original.sha256}  {original.bytes} bytes  captures: {', '.join(original.captures)}")
    print(f"search index: {index.backend}, {'full text and vectors' if index.vectors else 'full text'} "
          f"({index.analyzer})")
    for key, value in (index.vectors or {}).items():
        print(f"  {key}: {value}")
    print(f"fingerprint: {preview.fingerprint}\n"
          "note: a reading copy may contain the full text of its original, even when the original is withheld.\n"
          "note: this preview is neither a rights clearance nor a secret scan.")


def cmd_publish(vault: Path, args: argparse.Namespace) -> int:
    confirmed = [args.expect is not None, args.operation_id is not None]
    if args.preview and any(confirmed):
        raise KnowflakeError("invalid_request", "--preview cannot be combined with --expect or --operation-id")
    if not args.preview and not all(confirmed):
        raise KnowflakeError("invalid_request", "publish needs --expect FINGERPRINT and --operation-id UUID, "
                             "or --preview")

    def selection() -> Any:
        try:
            data = Path(args.selection).expanduser().read_bytes()
        except OSError as exc:
            raise KnowflakeError("unreadable_input",
                                 f"cannot read the --selection file ({type(exc).__name__})") from None
        return read_selection(data)

    if not args.preview:  # A committed operation is recognized without reading the file.
        result = publish(Bundle(vault)._root, args.to, selection, model_path(args), args.expect, args.operation_id)
        if args.json:
            emit(asdict(result))
        else:
            print(f"[knowflake] {result.status}: publication {result.publication_id} (operation {result.operation_id})")
        return 0
    preview = Bundle(vault).preview_publication(args.to, selection(), model_path(args))
    if args.json:
        emit({"status": "ok", **asdict(preview)})
    else:
        print_publication(preview)
    return 0


def check_remote(args: argparse.Namespace) -> None:
    """A publication replaces the local bundle; none is searched for, opened or needed."""
    if args.remote is None:
        raise KnowflakeError("invalid_request", "--publication needs --remote TARGET")
    if args.vault:
        raise KnowflakeError("invalid_request", "--remote cannot be combined with --vault")


def cmd_remote_search(args: argparse.Namespace) -> int:
    check_remote(args)
    if not args.passages:
        raise KnowflakeError("invalid_request", "--remote needs --passages; a publication has no pages")
    if args.fts or args.personal or args.backend == "sqlite":
        raise KnowflakeError("invalid_request", "--remote cannot be combined with --fts, --personal or --backend sqlite")
    result = Publication(args.remote, version=args.publication).search(
        args.query, limit=args.limit, show_all=args.all, source_id=args.source_id, capture_id=args.capture_id,
        history=args.history, mode=args.mode or "text", model=model_path(args))
    if args.json:
        emit({"status": "ok", **asdict(result)})
        return 0
    print(f"[knowflake] publication {result.publication_id}, {engine_label(result.backend, result.mode, result.analyzer)}")
    for item in result.hits:
        print_passage(item, item.path)  # Relative to the bundle: there is no local file.
    if not result.hits:
        print_passage_miss(result, args.query)
    return 0 if result.hits else 1


def cmd_remote_evidence(args: argparse.Namespace) -> int:
    check_remote(args)
    if not args.path.startswith("knowflake://"):
        raise KnowflakeError("invalid_request", "--remote needs a knowflake:// passage citation")
    evidence = Publication(args.remote, version=args.publication).resolve(args.path, verify=args.verify)
    emit({"status": "ok", **asdict(evidence)})
    return 0


def cmd_evidence(vault: Path, path: str, verify: bool = False) -> int:
    if path.startswith("knowflake://"):
        evidence = Bundle(vault).resolve(path, verify=verify)
        emit({"status": "ok", **asdict(evidence)})
        return 0
    if verify:
        raise ValueError("--verify needs a knowflake:// passage citation")
    try:
        doc = Bundle(vault).read(path)
    except (OSError, RuntimeError, ValueError):
        raise ValueError("expected a readable bundle-relative capture path") from None
    if doc.kind != "capture":
        raise ValueError("expected a capture")
    fields = {k: doc.metadata.get(k) for k in ("source_id", "source_version", "original_sha256",
                                               "content_sha256", "capture_scope")}
    print(json.dumps({**fields, "path": doc.path, "twin": doc.twin,
                      "sections": [asdict(section) for section in doc.sections]}, ensure_ascii=False))
    return 0


def cmd_cite(vault: Path, args: argparse.Namespace) -> int:
    link = Bundle(vault).cite(args.citation, from_page=args.from_page)
    if args.json:
        emit({"status": "ok", "citation": args.citation, "from_page": args.from_page, "markdown": link})
    else:
        print(link)
    return 0


def cmd_context(vault: Path, args: argparse.Namespace) -> int:
    emit({"status": "ok", **asdict(Bundle(vault).context(args.citation, scope=args.scope))})
    return 0


def cmd_pages(vault: Path, action: str, file: str, expected: str | None) -> int:
    bundle = Bundle(vault)
    if action == "apply" and not expected:
        raise ValueError("apply requires --expect-preview DIGEST")
    if action != "apply" and expected is not None:
        raise ValueError("--expect-preview requires apply")
    if action == "resume":
        print(json.dumps(asdict(bundle.resume_pages(file))))
        return 0
    try:
        data = sys.stdin.buffer.read() if file == "-" else Path(file).expanduser().read_bytes()
        request = json.loads(data.decode("utf-8"))
    except (OSError, ValueError):
        raise ValueError("expected a readable UTF-8 JSON request") from None
    if not isinstance(request, dict) or set(request) != {"pages"}:
        raise ValueError("expected an object containing only pages")
    if expected:
        print(json.dumps(asdict(bundle.apply_pages(request["pages"], expect_preview=expected))))
        return 0
    check = bundle.page_paths if action == "paths" else bundle.preview_pages
    result = check(request["pages"])
    print(json.dumps(asdict(result), ensure_ascii=False))
    return int(bool(result.blockers))


def main() -> int:
    vault_help = "Bundle path (default: $KNOWFLAKE_DIR or ~/knowflake)"
    ap = argparse.ArgumentParser(prog="knowflake", description="knowflake CLI (OKF v0.2 + sqlite FTS5)")
    ap.add_argument("--version", action="version", version=f"knowflake {version('knowflake')}")
    ap.add_argument("--vault", help=vault_help)
    # Accept --vault after the subcommand too; SUPPRESS keeps a top-level value.
    vault_flag = argparse.ArgumentParser(add_help=False)
    vault_flag.add_argument("--vault", default=argparse.SUPPRESS, help=vault_help)
    sub = ap.add_subparsers(dest="cmd", required=True)
    add_parser = sub.add_parser
    sub.add_parser = lambda *a, **kw: add_parser(*a, parents=[vault_flag], **kw)
    ap_init = sub.add_parser("init", help="create an OKF bundle and print the AGENTS.md hook")
    ap_init.add_argument("--language",
                         help="wiki language for a new schema.md, e.g. de; never rewrites an existing one")
    ap_init.add_argument("--search-languages",
                         help="comma-separated languages readers search in, e.g. de,en (alias upkeep)")
    ap_index = sub.add_parser("index", help="rebuild Markdown directory indexes and the FTS5 index")
    ap_index.add_argument("--backend", choices=("sqlite", "lancedb"),
                          help="refresh only the optional local passage index that `search --backend` reads")
    ap_index.add_argument("--model", metavar="DIR",
                          help="with --backend: also store vectors of this local E5-small directory for "
                               "`search --mode hybrid`; never downloaded")
    ap_index.add_argument("--json", action="store_true",
                          help="with --backend: one JSON result or error on stdout")
    sp = sub.add_parser("search", help="full-text search; plain terms match any word, best first")
    sp.add_argument("query")
    sp.add_argument("-n", "--limit", type=int, default=5)
    sp.add_argument("--all", action="store_true", help="include deprecated entries")
    sp.add_argument("--fts", action="store_true", help="treat the query as raw FTS5 MATCH syntax")
    sp.add_argument("--passages", action="store_true",
                    help="show matching heading sections with path#anchor instead of whole files; plain words "
                         "without an exact match are also looked up as parts of longer words")
    sp.add_argument("--personal", action="store_true",
                    help="include personal/ notes; only when the owner asked for them")
    sp.add_argument("--source-id", help="with --passages: only passages of this source")
    sp.add_argument("--capture-id", help="with --passages: only this capture, whether preferred or not")
    sp.add_argument("--history", action="store_true",
                    help="with --passages: include captures other than each source's preferred one")
    sp.add_argument("--backend", choices=("sqlite", "lancedb"),
                    help="with --passages: search the optional index of `index --backend` (structured captures "
                         "only, plain terms, no partial words); a stale one is an error, never a fallback")
    sp.add_argument("--mode", choices=("text", "hybrid"),
                    help="with --backend or --remote: full text (default), or full text and vectors combined")
    sp.add_argument("--model", metavar="DIR", help="with --mode hybrid: the local E5-small directory")
    sp.add_argument("--remote", metavar="TARGET",
                    help="with --passages: search the current publication at s3://BUCKET/PREFIX"
                         "[?endpoint=https://HOST[:PORT]] with its LanceDB index, read-only and without a local bundle")
    sp.add_argument("--publication", metavar="ID",
                    help="with --remote: this committed publication instead of the current one")
    sp.add_argument("--json", action="store_true",
                    help="one JSON result or error on stdout; exit 0 even for an empty hit list")
    ap_ingest = sub.add_parser("ingest", help="store an original or supplied text under a source ID; "
                                              "searchable at once")
    ap_ingest.add_argument("input", help="original file (a text original is its own reading copy), "
                                         "or '-' to read supplied text from stdin")
    ap_ingest.add_argument("--reading-copy", help="UTF-8 Markdown reading copy; required for a PDF or other binary")
    ap_ingest.add_argument("--metadata", help="optional JSON intake mapping: coverage and page locations")
    ap_ingest.add_argument("--edition", help="publisher's edition or version label of this capture")
    ap_ingest.add_argument("--asset", action="append", default=[],
                           help="authorize one local image, relative to the reading copy and embedded as its "
                                "own block (repeatable); nothing else is read or fetched")
    ap_ingest.add_argument("--no-archive-original", action="store_true",
                           help="copying is prohibited: keep the original's digest, not its bytes")
    ap_ingest.add_argument("--title", required=True, help="display title of the capture")
    ingest_source = ap_ingest.add_mutually_exclusive_group()
    ingest_source.add_argument("--source-id",
                               help="select or establish this source; repeat it on retry to reuse an identical "
                                    "capture (default: reuse an exact repeat, else list candidates, exit 3)")
    ingest_source.add_argument("--new-source", action="store_true",
                               help="create an independent source with a generated ID, without matching")
    ap_ingest.add_argument("--address", help="source address (repo:, https://, s3://, msgraph:); with an "
                                             "existing --source-id a new address confirms a move")
    ap_ingest.add_argument("--scope", choices=("full", "excerpt", "unknown"),
                           help="declared extent (default: the mapping's capture_scope, full for a text "
                                "original, else unknown)")
    ap_ingest.add_argument("--json", action="store_true", help="one JSON result or error on stdout")
    ap_sources = sub.add_parser("sources", help="list sources with their capture count and preference")
    ap_sources.add_argument("--json", action="store_true", help="one JSON result or error on stdout")
    ap_source = sub.add_parser("source", help="inspect one source: captures, editions, coverage, archive "
                                               "state, preference and retained warnings")
    ap_source.add_argument("source_id")
    ap_source.add_argument("--json", action="store_true", help="one JSON result or error on stdout")
    ap_promote = sub.add_parser("promote", help="make a finished capture the preferred one of its source; "
                                                "saved citations are unchanged")
    ap_promote.add_argument("capture_id")
    ap_promote.add_argument("--json", action="store_true", help="one JSON result or error on stdout")
    ap_publish = sub.add_parser("publish", help="with --preview: list exactly what a publication would disclose, "
                                                 "offline and read-only; with --expect and --operation-id: "
                                                 "upload it and make it current")
    ap_publish.add_argument("--to", metavar="TARGET", required=True,
                            help="s3://BUCKET/PREFIX, or s3://BUCKET/PREFIX?endpoint=https://HOST[:PORT] for an "
                                 "S3-compatible service; never credentials")
    ap_publish.add_argument("--selection", metavar="FILE", required=True,
                            help='JSON: {"sources": {"SOURCE_ID": ["CAPTURE_UUID"]}, "originals": ["SHA256"]}; '
                                 "originals are withheld unless listed")
    ap_publish.add_argument("--model", metavar="DIR",
                            help="local E5-small directory: publish an index with vectors; never uploaded")
    ap_publish.add_argument("--preview", action="store_true", help="show the listing and its fingerprint only")
    ap_publish.add_argument("--expect", metavar="FINGERPRINT", help="fingerprint of the approved preview")
    ap_publish.add_argument("--operation-id", metavar="UUID",
                            help="lowercase UUID you choose for this publication; repeat it on every retry")
    ap_publish.add_argument("--json", action="store_true", help="one JSON result or error on stdout")
    ap_eval = sub.add_parser("eval", help="read-only hit@k and MRR@10 for the current search ranking")
    ap_eval.add_argument("cases", help="JSONL with q and gold vault-relative Markdown paths")
    ap_add = sub.add_parser("add", help="create a dated OKF note with sources and links")
    ap_add.add_argument("title")
    ap_add.add_argument("-t", "--type", default="observation",
                        help=f"free-form OKF type (OKF §4.1); common: {', '.join(VALID_TYPES)}; "
                             "page kinds are rejected (use `page`)")
    ap_add.add_argument("-g", "--tags", default="")
    body_input = ap_add.add_mutually_exclusive_group()
    body_input.add_argument("-b", "--body", default="")
    body_input.add_argument("--body-file", help="Markdown fragment file, or '-' to read stdin")
    ap_add.add_argument("--related", action="append", default=[],
                        help="related Markdown path relative to the bundle (repeatable)")
    ap_add.add_argument("--status", default="stable", choices=VALID_STATUS)
    ap_add.add_argument("--supersedes", default="", help="bundle-relative path of the concept being replaced")
    ap_add.add_argument("--source", action="append", default=[], help="OKF source URL (repeatable)")
    evidence = sub.add_parser("evidence", help="read one capture's metadata and source sections as JSON")
    evidence.add_argument("path", help="bundle-relative capture path, or a knowflake:// passage citation")
    evidence.add_argument("--json", action="store_true",
                          help="JSON errors on stdout (results are always JSON)")
    evidence.add_argument("--verify", action="store_true",
                          help="with a citation: also hash the archived original now (original_status, verified_now)")
    evidence.add_argument("--remote", metavar="TARGET",
                          help="with a citation: resolve it in the current publication at s3://BUCKET/PREFIX"
                               "[?endpoint=https://HOST[:PORT]], read-only and without a local bundle")
    evidence.add_argument("--publication", metavar="ID",
                          help="with --remote: this committed publication instead of the current one")
    ap_context = sub.add_parser("context", help="section, parent or neighboring text of a passage citation, "
                                                "separate from its exact quotation (JSON)")
    ap_context.add_argument("citation", help="knowflake:// passage citation")
    ap_context.add_argument("--scope", choices=("section", "parent", "neighbors"), default="section")
    ap_context.add_argument("--json", action="store_true", help="JSON errors on stdout (results are always JSON)")
    ap_cite = sub.add_parser("cite", help="Markdown link to a passage citation relative to a page; the link "
                                          "title keeps the knowflake:// identity")
    ap_cite.add_argument("citation", help="knowflake:// passage citation")
    ap_cite.add_argument("--from-page", required=True, help="bundle-relative page that will contain the link")
    ap_cite.add_argument("--json", action="store_true", help="one JSON result or error on stdout")
    pages = sub.add_parser("pages", help="plan, create or explicitly resume linked drafts")
    pages.add_argument("action", choices=("paths", "preview", "apply", "resume"))
    pages.add_argument("file", help="JSON file, '-' for stdin, or the job ID for resume")
    pages.add_argument("--expect-preview", help="digest from a valid preview; required for apply")
    ap_page = sub.add_parser("page", help="create or explicitly revise a canonical wiki page")
    ap_page.add_argument("kind", choices=tuple(PAGE_FOLDERS))
    ap_page.add_argument("title")
    ap_page.add_argument("--body-file", required=True, help="complete Markdown body; '-' reads stdin")
    ap_page.add_argument("--source", action="append", default=[], help="source URL or file:// path (repeatable)")
    ap_page.add_argument("--related", action="append", default=[], help="bundle-relative evidence/related note (repeatable)")
    ap_page.add_argument("--tags", help="replace tags; omit to retain existing tags, or pass '' to clear")
    ap_page.add_argument("--status", choices=("draft", "stable"),
                         help="default: draft for a new page; a revision keeps the current status")
    ap_page.add_argument("--expect-sha256", default="",
                         help="current page hash; required to revise, and finds a page whose title changed")
    ap_page.add_argument("--reason", default="", help="required change reason for revisions")
    ap_page.add_argument("--drop-evidence", action="store_true",
                         help="allow a revision to remove previous --related/--source evidence")
    ap_page.add_argument("--alias", action="append",
                         help="search alias (repeatable); replaces the list, omit to keep it, '' clears it")
    ap_capture = sub.add_parser("capture", help="repeat-safe source snapshot; never overwrite older captures")
    ap_capture.add_argument("title")
    ap_capture.add_argument("--source", required=True,
                            help="original URL or existing file:// path; with --source-id a portable address "
                                 "(repo:<path>, s3://, msgraph:drives/<d>/items/<i>, https:// without query)")
    ap_capture.add_argument("--source-id",
                            help="chosen, location-independent source ID reused for every version "
                                 "(portable capture; never derived from a file name or hash)")
    ap_capture.add_argument("--source-version",
                            help="external version, e.g. an S3 VersionId (needs --source-id)")
    ap_capture.add_argument("--project-root",
                            help="root for repo: addresses (default: the bundle's parent); never stored")
    ap_capture.add_argument("--body-file", required=True, help="captured source text, '-' reads stdin")
    ap_capture.add_argument("--original", help="original file for hashing/linking; left in place by default")
    ap_capture.add_argument("--archive-original", action="store_true",
                            help="preserve an attached/downloaded original in _raw/; requires --original")
    ap_capture.add_argument("--scope", choices=("full", "excerpt"), default="excerpt",
                            help="attested completeness of supplied text (default: excerpt)")
    ap_idea = sub.add_parser("idea", help="capture an idea as a dated draft insight")
    ap_idea.add_argument("text")
    ap_idea.add_argument("-g", "--tags", default="")
    ap_v = sub.add_parser("verify", help="record verification (OKF §5.2/§5.3 trust tier)")
    ap_v.add_argument("path", help="bundle-relative concept path")
    ap_v.add_argument("--by", required=True,
                      help="reviewer actor: human:<id> only after a real human review, else agent:<id>")
    sub.add_parser("doctor", help="read-only diagnosis of index drift, local sources and integration gaps")
    ap_repair = sub.add_parser("repair", help="plan the confirmed migration of legacy chains to portable twins; "
                                              "writes only with --mapping and --apply")
    ap_repair.add_argument("--mapping", help="owner-confirmed private JSON Lines mapping (outside the bundle)")
    ap_repair.add_argument("--write-mapping", help="create a new private mapping template outside the bundle")
    ap_repair.add_argument("--apply", action="store_true",
                           help="with --mapping: back up, write twins, switch links and log under the lock")
    ap_repair.add_argument("--project-root", help="root for repo: addresses (default: the bundle's parent)")
    ap_lint = sub.add_parser("lint", help="broken links and OKF/health report; exits 1 on structural defects")
    ap_lint.add_argument("--fix", action="store_true", help="rebuild generated indexes and FTS only")
    ap_lint.add_argument("--share", action="store_true",
                         help="read-only check of the Git index before sharing: blocks tracked databases, "
                              "personal/ files, local paths and links leaving the bundle; never prints values")
    ap_lint.add_argument("--project-root",
                         help="with --share: root for repo: originals (default: the bundle's parent)")
    sub.add_parser("orphans", help="files without inbound links; uncited captures listed first")
    ap_graph = sub.add_parser("graph", help="read-only relations: neighbors, path, impact, contradictions")
    ap_graph.add_argument("action", choices=("neighbors", "path", "impact", "contradictions"),
                          help="impact: what to recheck when a file changes (evidence, definitions, "
                               "derivations, dependencies, older versions; not navigation)")
    ap_graph.add_argument("paths", nargs="*", help="bundle-relative or printed paths (path takes two)")
    ap_dd = sub.add_parser("dedup", help="find near-duplicate pairs")
    ap_dd.add_argument("-t", "--threshold", type=float, default=0.75)
    sub.add_parser("selftest", help="round-trip checks in a temporary bundle")
    ap_retract = sub.add_parser("retract", help="remove a value from every bundle text file; the value comes "
                                                "from stdin or a hidden prompt, never an argument")
    ap_retract.add_argument("--apply", action="store_true",
                            help="rewrite the files with [RETRACTED], log it, rebuild the index and recheck; "
                                 "without it only report")
    for writer in (ap_add, ap_page, ap_capture, ap_idea):
        writer.add_argument("--origin-project", action="append", default=[],
                            help="origin project ID, not applicability or vault scope (repeatable)")
    for writer in (ap_add, ap_page):
        writer.add_argument("--stale-after", default="",
                            help="ISO date/time after which the claim needs rechecking")
    args = ap.parse_args()
    if args.cmd == "index" and (args.json or args.model is not None) and not args.backend:
        ap.error("index: --json and --model need --backend")

    remote = args.cmd in ("evidence", "search") and (args.remote is not None or args.publication is not None)
    try:
        vault = Path() if remote else Path(args.vault).expanduser() if args.vault else vault_root()
        if args.cmd == "doctor":
            if not is_bundle(vault):
                sys.exit("[knowflake] doctor: no bundle here; check --vault")
            return cmd_doctor(vault)
    except (OSError, RuntimeError, ValueError):
        if args.cmd == "doctor":
            sys.exit("[knowflake] doctor: cannot open bundle; check --vault and permissions")
        raise
    if args.cmd == "selftest":
        if args.vault:
            sys.exit("[knowflake] selftest uses temporary bundles; drop --vault")
        from .selftest import cmd_selftest
        return cmd_selftest()
    # lint --share judges the Git index, so the working tree's bundle markers do not decide.
    if args.cmd != "init" and not remote and not (args.cmd == "lint" and args.share) and not is_bundle(vault):
        if getattr(args, "json", False):
            return emit_error("not_a_bundle", "no knowflake bundle at the selected path; check --vault")
        sys.exit(f"[knowflake] no knowflake bundle at {vault}; check --vault and the working directory, "
                 f"or create it once with: knowflake --vault {vault} init")
    handler = {
        "init": lambda: cmd_init(vault, args.language, args.search_languages),
        "index": lambda: cmd_index(vault, args),
        "search": lambda: (cmd_remote_search(args) if remote else cmd_search_json(vault, args) if args.json else
                           cmd_search(vault, args.query, args.limit, args.all, args.fts, args.personal,
                                      args.passages, args.source_id, args.capture_id, args.history,
                                      args.backend, args.mode, model_path(args))),
        "sources": lambda: cmd_sources(vault, args),
        "source": lambda: cmd_source(vault, args),
        "promote": lambda: cmd_promote(vault, args),
        "publish": lambda: cmd_publish(vault, args),
        "ingest": lambda: cmd_ingest(vault, args),
        "eval": lambda: cmd_eval(vault, Path(args.cases).expanduser()),
        "add": lambda: cmd_add(vault, args),
        "page": lambda: cmd_page(vault, args),
        "pages": lambda: cmd_pages(vault, args.action, args.file, args.expect_preview),
        "evidence": lambda: (cmd_remote_evidence(args) if remote else
                             cmd_evidence(vault, args.path, args.verify)),
        "context": lambda: cmd_context(vault, args),
        "cite": lambda: cmd_cite(vault, args),
        "capture": lambda: cmd_capture(vault, args),
        "idea": lambda: cmd_idea(vault, args.text, args),
        "verify": lambda: cmd_verify(vault, args.path, args.by),
        "lint": lambda: (cmd_share(vault, args.project_root) if args.share else cmd_lint(vault, args.fix)),
        "orphans": lambda: cmd_orphans(vault),
        "graph": lambda: cmd_graph(vault, args.action, args.paths),
        "dedup": lambda: cmd_dedup(vault, args.threshold),
        "retract": lambda: cmd_retract(vault, args.retract_value, args.apply),
        "repair": lambda: cmd_repair(vault, args.mapping, args.write_mapping, args.apply, args.project_root),
    }[args.cmd]
    if args.cmd == "ingest":
        if args.input == "-":
            if args.reading_copy or args.metadata or args.no_archive_original or args.asset:
                ap.error("ingest -: --reading-copy, --metadata, --asset and --no-archive-original need an original file")
            args.body_file = "-"
        else:
            args.body = None
    if getattr(args, "body_file", None) is not None:
        # Read input before taking the lock so a slow stdin cannot block other sessions.
        try:
            args.body = read_body(args.body_file)
        except KnowflakeError as exc:
            if getattr(args, "json", False):
                return emit_error(exc.code, "supplied text is not readable UTF-8")
            sys.exit(f"[knowflake] {exc}")
    if args.cmd == "retract":
        args.retract_value = read_retract_value()  # Same reason: read stdin before the lock.
    if args.cmd == "lint" and (args.share and args.fix or args.project_root and not args.share):
        sys.exit("[knowflake] lint: --share is read-only (no --fix); --project-root needs --share")
    if args.cmd == "repair" and (args.apply and not args.mapping or args.apply and args.write_mapping):
        sys.exit("[knowflake] repair: --apply needs --mapping and cannot be combined with --write-mapping")
    try:
        if args.cmd == "retract":
            with vault_lock(vault):
                return handler()
        return handler()
    except (ValueError, OSError, RuntimeError) as exc:
        if getattr(args, "json", False):
            # Codes are stable; messages name the rule, not local paths.
            code = exc.code if isinstance(exc, KnowflakeError) else "invalid_request" if isinstance(
                exc, ValueError) else "unavailable"
            message = str(exc) if isinstance(exc, (KnowflakeError, ValueError)) else type(exc).__name__
            return emit_error(code, message)
        sys.exit(f"[knowflake] {args.cmd}: {exc}")
    except sqlite3.Error as exc:
        if not getattr(args, "json", False):
            raise  # Plain search reports its own SQLite errors.
        return emit_error("invalid_query" if getattr(args, "fts", False) else "unavailable", str(exc))


if __name__ == "__main__":
    sys.exit(main())
