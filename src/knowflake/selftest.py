"""Temporary-bundle integration checks for the Knowflake CLI."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path
from .common import (
    RESERVED,
    _capture_fields,
    db_path,
    has_trigram,
    file_sha256,
    md_links,
    note_files,
    parse_instant,
    parse_note,
    slugify,
)
from .index import (
    cmd_index,
    cmd_search,
    index_catalog,
)
from .cli import (
    cmd_add,
    cmd_idea,
    cmd_init,
    cmd_verify,
)
from .maintenance import (
    cmd_dedup,
    cmd_lint,
    cmd_orphans,
)

def _ns(**kw):
    return argparse.Namespace(**kw)

CLI = (sys.executable, "-I", "-m", "knowflake.cli")


def index_order_check() -> bool:
    with tempfile.TemporaryDirectory() as td:
        vault = Path(td)
        for rel in ("notes/a-b.md", "notes/a/b.md"):
            path = vault / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("---\ntype: observation\n---\n# Same\n\nlegacytie\n", encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            cmd_index(vault)
            cmd_search(vault, "legacytie", 1, False)
        return str(vault / "notes/a/b.md") in output.getvalue()


def regression_checks() -> dict[str, bool]:
    """Exercise reported failures through the public CLI in a disposable bundle."""
    with tempfile.TemporaryDirectory() as td:
        vault = Path(td) / "vault"

        def run(*args: str, body: str = "") -> subprocess.CompletedProcess:
            return subprocess.run(
                [*CLI, "--vault", str(vault), *args],
                input=body, capture_output=True, text=True,
            )

        assert run("init").returncode == 0
        capture = run("capture", "Evidence", "--source", "https://example.org/evidence",
                      "--body-file", "-", body="uniquesourcetoken")
        source = next((vault / "sources").glob("*/evidence.md"))
        search = run("search", "uniquesourcetoken", "--all")
        fenced = "~~~text\nfirst line  \n\nsecond line\nthird line\n~~~"
        note = run("add", "Fenced example", "--body-file", "-", body=fenced)
        note_path = next((vault / "notes").glob("*/fenced-example.md"))
        reserved = []
        for title in ("Index", "Log", "Schema"):
            target = vault / "concepts" / f"{title.lower()}.md"
            before = target.read_bytes() if target.exists() else None
            result = run("page", "concept", title, "--body-file", "-",
                         "--related", source.relative_to(vault).as_posix(), body="A supported claim.")
            after = target.read_bytes() if target.exists() else None
            reserved.append(result.returncode != 0 and before == after)
        expiring = run("add", "Pricing claim", "--stale-after", "2000-01-01", "-b", "Costs 5 EUR.")
        expiring_path = next((vault / "notes").glob("*/pricing-claim.md"))
        invalid_date = run("add", "Bad date", "--stale-after", "next week", "-b", "x")
        source_rel = source.relative_to(vault).as_posix()
        dated_page = run("page", "concept", "Dated page", "--body-file", "-", "--related", source_rel,
                         "--stale-after", "2000-01-01", body="A dated claim.")
        page_path = vault / "concepts/dated-page.md"
        renewed = run("page", "concept", "Dated page", "--body-file", "-", "--related", source_rel,
                      "--stale-after", "2999-01-01", "--expect-sha256", file_sha256(page_path),
                      "--reason", "Rechecked", body="A dated claim.")
        stale_lint = run("lint")
        indexes = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in vault.rglob("index.md")}
        rebuilt = run("index")
        return {
            "stale_after is settable and lint names expired paths": expiring.returncode == 0
                and dated_page.returncode == renewed.returncode == 0 and invalid_date.returncode != 0
                and page_path.read_text(encoding="utf-8").count("stale_after:") == 1
                and "stale_after: 2999-01-01" in page_path.read_text(encoding="utf-8")
                and f"stale: {expiring_path.relative_to(vault)}" in stale_lint.stdout
                and "dated-page" not in stale_lint.stdout,
            "unchanged navigation is not rewritten": rebuilt.returncode == 0
                and all((p.read_bytes(), p.stat().st_mtime_ns) == old for p, old in indexes.items()),
            "search --all retains source captures": capture.returncode == search.returncode == 0
                and str(source) in search.stdout,
            "fenced bodies preserve whitespace and line boundaries": note.returncode == 0
                and fenced in note_path.read_text(encoding="utf-8"),
            "maintained pages cannot collide with navigation filenames": all(reserved),
        }


def integrity_checks() -> dict[str, bool]:
    """Protect originals, round-trip owner metadata, and retrieve aliases via the CLI."""
    with tempfile.TemporaryDirectory() as td:
        vault = Path(td) / "vault"

        def run(*args: str, body: str = "") -> subprocess.CompletedProcess:
            return subprocess.run(
                [*CLI, "--vault", str(vault), *args],
                input=body, text=True, capture_output=True,
            )

        assert run("init").returncode == 0
        originals = ["personal/owner.md", "_raw/original.md", "raw/legacy.md", ".history/prior.md"]
        sources = ["sources/snapshot.md", "notes/source-outside-sources.md"]
        for rel in originals + sources:
            path = vault / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            kind = "source" if rel in sources else "observation"
            path.write_text(f"---\ntype: {kind}\n---\n# Original\n\nOriginal bytes.\n", encoding="utf-8")
        (vault / "notes/redirect.md").symlink_to(vault / originals[0])
        protected = []
        for rel in originals + sources + ["notes/redirect.md"]:
            before = {p: p.read_bytes() for p in vault.rglob("*") if p.is_file()}
            rejected = run("add", "Must not exist", "--supersedes", rel, "-b", "Replacement.")
            protected.append(rejected.returncode != 0 and before == {
                p: p.read_bytes() for p in vault.rglob("*") if p.is_file()})
            if rel not in sources:
                rejected = run("verify", rel, "--by", "human:test")
                protected.append(rejected.returncode != 0 and before == {
                    p: p.read_bytes() for p in vault.rglob("*") if p.is_file()})
        # Revising a symlinked page must not rewrite a protected source either.
        linked_page = vault / "concepts/original.md"
        linked_page.symlink_to(vault / sources[0])
        original = (vault / sources[0]).read_bytes()
        rejected_page = run("page", "concept", "Original", "--body-file", "-",
                            "--related", originals[0], "--expect-sha256", hashlib.sha256(original).hexdigest(),
                            "--reason", "Attempted revision", body="Replacement.")
        protected.append(rejected_page.returncode != 0 and linked_page.is_symlink()
                         and (vault / sources[0]).read_bytes() == original)
        linked_page.unlink()
        verified_source = run("verify", sources[0], "--by", "human:test")
        protected.append(verified_source.returncode == 0
                         and "human:test" in (vault / sources[0]).read_text())

        page_args = ("page", "concept", "Metadata", "--body-file", "-", "--related", sources[0])
        assert run(*page_args, body="A supported claim.").returncode == 0
        page = vault / "concepts/metadata.md"
        owner_meta = ('aliases:\n  - rarealias\n  - "alternate phrase"\n'
                      'stale_after: 2000-01-01\nsummary: |-\n  Owner summary.\n  Second line.\n'
                      'custom:\n  status: deprecated\n  tags: nested-value\n')
        page.write_text(page.read_text().replace("---\n", "---\n" + owner_meta
                        + 'tags: ["owner-tag"]\nverified: {by: "human:old"}\n', 1))
        old = page.read_bytes()
        revised = run(*page_args, "--expect-sha256", hashlib.sha256(old).hexdigest(),
                      "--reason", "New evidence", body="A revised supported claim.")
        after = page.read_text()
        metadata_ok = (revised.returncode == 0 and owner_meta in after and 'tags: ["owner-tag"]' in after
                       and "verified:" not in after and parse_note(page, vault)["status"] == "draft"
                       and any(p.read_bytes() == old for p in (vault / ".history/concepts/metadata").glob("*.txt")))
        replaced_tags = run(*page_args, "--tags", "new-tag", "--expect-sha256", file_sha256(page),
                            "--reason", "Retag", body="A revised supported claim.")
        metadata_ok &= replaced_tags.returncode == 0 and 'tags: ["new-tag"]' in page.read_text()
        cleared_tags = run(*page_args, "--tags", "", "--expect-sha256", file_sha256(page),
                           "--reason", "Clear tags", body="A revised supported claim.")
        metadata_ok &= (cleared_tags.returncode == 0 and owner_meta in page.read_text()
                        and not _capture_fields(page).get("tags"))

        # Alias coverage is independent of revision behavior, so both bugs can fail separately.
        inline = vault / "concepts/inline.md"
        inline.write_text('---\ntype: concept\naliases: ["inlinealias"]\n---\n# Inline\n\nA fact.\n')
        block = vault / "concepts/block.md"
        block.write_text('---\ntype: concept\naliases:\n  - blockalias\n---\n# Block\n\nA fact.\n')
        con = sqlite3.connect(vault / "index.db")
        con.execute("DROP TABLE notes")
        con.execute("CREATE VIRTUAL TABLE notes USING fts5(path,title,type,tags,relevance,status,"
                    "stale_after,verified,body,aliases)")
        for note in note_files(vault):  # Current content, older layout.
            row = parse_note(note, vault)
            con.execute("INSERT INTO notes VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (row["path"], row["title"], row["type"], row["tags"], "medium", row["status"],
                         row["stale_after"], row["verified"], row["body"], row["aliases"]))
        con.commit()
        con.close()
        legacy_drift = run("lint")
        legacy_search = run("search", "fact")
        rebuilt = run("index")
        alias_ok = (rebuilt.returncode == 0 and "FTS drift" in legacy_drift.stdout
                    and legacy_search.returncode != 0 and "older layout" in legacy_search.stderr)
        for term, expected in (("inlinealias", inline), ("blockalias", block)):
            result = run("search", term)
            alias_ok &= result.returncode == 0 and str(expected) in result.stdout
        cases = Path(td) / "aliases.jsonl"
        cases.write_text(json.dumps({"q": "blockalias", "gold": ["concepts/block.md"]}) + "\n")
        evaluated = run("eval", str(cases))
        alias_ok &= evaluated.returncode == 0 and "MRR@10=1.000" in evaluated.stdout
        alias_ok &= "FTS current" in run("lint").stdout
        checks = {"write commands preserve protected originals": all(protected),
                  "page revisions preserve owner metadata and reset verification": bool(metadata_ok),
                  "rebuilt indexes retrieve inline and block aliases": bool(alias_ok)}
        checks.update(language_checks(Path(td)))
        return checks


def language_checks(root: Path) -> dict[str, bool]:
    """Spec 0006 A1: language rules only on a new schema; --alias round-trips through revisions."""
    vault = root / "de-bundle"

    def run(*args: str, body: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([*CLI, "--vault", str(vault), *args],
                              input=body, text=True, capture_output=True)

    created = run("init", "--language", "de", "--search-languages", "de,en")
    schema = (vault / "schema.md").read_bytes()
    repeated = run("init", "--language", "en")
    bad_code = run("init", "--language", "Deutsch")
    rules_ok = (created.returncode == repeated.returncode == 0 and bad_code.returncode != 0
                and b"Wiki language: `de`" in schema and b"Search languages: `de`, `en`" in schema
                and (vault / "schema.md").read_bytes() == schema and "nothing written" in repeated.stdout
                and b"{language_rules}" not in schema)
    # An existing bundle, even one without schema.md, is never modified by language options.
    index_only = root / "index-only"
    index_only.mkdir()
    (index_only / "index.md").write_text("# Old bundle\n", encoding="utf-8")
    for bundle in (vault, index_only):
        files = {p: p.read_bytes() for p in bundle.rglob("*") if p.is_file()}
        refused = subprocess.run([*CLI, "--vault", str(bundle), "init",
                                  "--language", "fr"], text=True, capture_output=True)
        blank = [subprocess.run([*CLI, "--vault", str(bundle), "init", *option],
                                text=True, capture_output=True)
                 for option in (("--language", " "), ("--search-languages", "de,"))]
        rules_ok &= (refused.returncode == 0 and "nothing written" in refused.stdout
                     and all(r.returncode != 0 for r in blank)
                     and files == {p: p.read_bytes() for p in bundle.rglob("*") if p.is_file()})

    assert run("capture", "Guideline", "--source", "https://example.org/guideline", "--body-file", "-",
               body="A bill of materials lists every part.").returncode == 0
    capture = next((vault / "sources").glob("*/guideline.md")).relative_to(vault).as_posix()
    page = vault / "concepts/stuckliste.md"
    args = ("page", "concept", "Stückliste", "--body-file", "-", "--related", capture)
    made = run(*args, "--alias", "bill of materials", "--alias", "BOM", body="Eine Stückliste nennt alle Teile.")
    kept = run(*args, "--expect-sha256", file_sha256(page), "--reason", "Ergänzung",
               body="Eine Stückliste nennt alle Teile mit Menge.")
    assert run("index").returncode == 0
    found = all(str(page) in run("search", query, "-n", "3").stdout for query in ("Stückliste", "bill of materials"))
    kept_aliases = (page.read_text(encoding="utf-8").count("aliases:") == 1
                    and _capture_fields(page).get("aliases") == "bill of materials, BOM")
    replaced = run(*args, "--alias", "Teileliste", "--expect-sha256", file_sha256(page),
                   "--reason", "Alias", body="Eine Stückliste nennt alle Teile mit Menge.")
    replaced_ok = _capture_fields(page).get("aliases") == "Teileliste"
    cleared = run(*args, "--alias", "", "--expect-sha256", file_sha256(page),
                  "--reason", "Ohne Alias", body="Eine Stückliste nennt alle Teile mit Menge.")
    return {
        "init writes language rules only into a new schema": rules_ok,
        "page aliases survive revisions and find the page in both languages": (
            made.returncode == kept.returncode == 0 and found and kept_aliases),
        "--alias replaces the list and '' clears it": (
            replaced.returncode == cleared.returncode == 0 and replaced_ok
            and "aliases" not in _capture_fields(page)),
    }


def init_hook_check(root: Path) -> bool:
    """The emitted hook names the project-relative bundle, never an absolute path or a bare command."""
    project = root / "hook-project"
    project.mkdir()
    inside = subprocess.run([*CLI, "--vault", "knowledge", "init"],
                            cwd=project, text=True, capture_output=True)
    outside = subprocess.run([*CLI, "--vault", str(root / "elsewhere"), "init"],
                             cwd=project, text=True, capture_output=True)
    hook = inside.stdout.split("AGENTS.md:", 1)[-1].split("[knowflake] ", 1)[0]
    return (inside.returncode == outside.returncode == 0
            and "`knowledge/schema.md`" in hook and "knowflake" in hook
            and "/" + root.name not in hook and "sb.py" not in hook
            and "AGENTS.md:" not in outside.stdout and "no project AGENTS.md hook" in outside.stdout)


def audit_checks() -> dict[str, bool]:
    """Audit 2026-12: agent-reachable defects, each exercised through the public CLI."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        vault = root / "vault"

        def run(*args: str, body: str = "", vault_path: Path | None = vault,
                cwd: Path | None = None) -> subprocess.CompletedProcess:
            prefix = ["--vault", str(vault_path)] if vault_path is not None else []
            return subprocess.run([*CLI, *prefix, *args],
                                  input=body, text=True, capture_output=True, cwd=cwd)

        def frontmatter(path: Path) -> str:
            match = re.match(r"^---\n(.*?)\n---", path.read_text(encoding="utf-8"), re.S)
            return match.group(1) if match else ""

        checks: dict[str, bool] = {}
        # Writes never create a bundle; only init does.
        typo = root / "knowlege"
        missing_add = run("add", "Typo", "-b", "x", vault_path=typo)
        missing_index = run("index", vault_path=typo)
        checks["writes refuse an uninitialized bundle"] = (
            missing_add.returncode != 0 and missing_index.returncode != 0
            and "init" in missing_add.stderr and not typo.exists())
        assert run("init").returncode == 0
        trailing = subprocess.run([*CLI, "add", "Trailing vault", "-b",
                                   "Flag after the subcommand.", "--vault", str(vault)],
                                  text=True, capture_output=True)
        checks["--vault works after the subcommand"] = (
            trailing.returncode == 0 and any(vault.glob("notes/*/trailing-vault.md")))
        evidence = run("add", "Evidence", "-b", "A fact.")
        evidence_rel = next(vault.glob("notes/*/evidence.md")).relative_to(vault).as_posix()
        other = run("add", "Other evidence", "-b", "Another fact.")
        other_rel = next(vault.glob("notes/*/other-evidence.md")).relative_to(vault).as_posix()
        assert evidence.returncode == other.returncode == 0

        # Authored Markdown is stored as written.
        body = ("    print(1)\n\na | b\n--- | ---\n1 | 2\n\nLine one  \nLine two\n\nHeading\n=======\n\n"
                + "word " * 30 + "\n")
        table = run("add", "Table note", "--body-file", "-", body=body)
        page_table = run("page", "reference", "Lookup", "--body-file", "-", "--related", evidence_rel,
                         body="Col A | Col B\n--- | ---\nx | y\n")
        table_text = next(vault.glob("notes/*/table-note.md")).read_text(encoding="utf-8")
        checks["authored Markdown is stored verbatim"] = (
            table.returncode == 0 and page_table.returncode == 0
            and "\n\n" + body.rstrip() + "\n" in table_text
            and "Col A | Col B\n--- | ---\nx | y" in (vault / "references/lookup.md").read_text(encoding="utf-8"))
        empty_add = run("add", "Empty body")
        h1_only = run("page", "concept", "Only title", "--body-file", "-", "--related", evidence_rel,
                      body="# Only title\n")
        checks["empty bodies are rejected"] = (
            empty_add.returncode != 0 and h1_only.returncode != 0
            and not any(vault.glob("notes/*/empty-body.md")) and not (vault / "concepts/only-title.md").exists())

        # Page revisions keep omitted status and report evidence removal.
        stable = run("page", "concept", "Stable page", "--body-file", "-", "--status", "stable",
                     "--related", evidence_rel, "--related", other_rel,
                     "--source", "https://example.org/s", body="A stable claim.")
        page = vault / "concepts/stable-page.md"
        kept = run("page", "concept", "Stable page", "--body-file", "-", "--related", evidence_rel,
                   "--related", other_rel, "--source", "https://example.org/s",
                   "--expect-sha256", file_sha256(page), "--reason", "Recheck", body="A stable, rechecked claim.")
        status_kept = "status: stable" in frontmatter(page)
        before = page.read_bytes()
        dropped = run("page", "concept", "Stable page", "--body-file", "-", "--related", evidence_rel,
                      "--expect-sha256", file_sha256(page), "--reason", "Partial", body="A stable claim.")
        refused = dropped.returncode != 0 and page.read_bytes() == before and other_rel in dropped.stderr
        shadowed = run("page", "concept", "Stable page", "--body-file", "-", "--related", evidence_rel,
                       "--source", "https://example.org/s", "--expect-sha256", file_sha256(page),
                       "--reason", "Shadow", body="A stable claim.\n\n## Related\n\n- Further reading below")
        refused &= shadowed.returncode != 0 and page.read_bytes() == before
        unchanged = run("page", "concept", "Stable page", "--body-file", "-", "--related", evidence_rel,
                        "--related", other_rel, "--source", "https://example.org/s",
                        "--expect-sha256", file_sha256(page), "--reason", "Again", body="A stable, rechecked claim.")
        refused &= unchanged.returncode != 0 and page.read_bytes() == before
        allowed = run("page", "concept", "Stable page", "--body-file", "-", "--related", evidence_rel,
                      "--drop-evidence", "--expect-sha256", file_sha256(page), "--reason", "Withdrawn",
                      body="A stable claim.")
        # Owner YAML comments on or inside the sources list do not hide recorded sources.
        commented = {}
        for name, before_list, inside_list in (("inline", "sources: # Owner comment", ""),
                                                ("between", "sources:", "# Owner comment\n")):
            assert run("page", "concept", f"Commented {name}", "--body-file", "-", "--source", "https://example.org/a",
                       "--source", "https://example.org/b", body="Claim.").returncode == 0
            target = vault / f"concepts/commented-{name}.md"
            target.write_text(target.read_text(encoding="utf-8").replace(
                'sources:\n  - { resource: "https://example.org/a" }\n',
                f'{before_list}\n  - {{ resource: "https://example.org/a" }}\n{inside_list}', 1), encoding="utf-8")
            original = target.read_bytes()
            removal = run("page", "concept", f"Commented {name}", "--body-file", "-", "--source", "https://example.org/a",
                          "--expect-sha256", file_sha256(target), "--reason", "Partial", body="Claim.")
            commented[name] = (removal.returncode != 0 and "https://example.org/b" in removal.stderr
                               and target.read_bytes() == original
                               and (name != "between" or b"# Owner comment\n  - { resource:" in original))
        refused &= all(commented.values())
        checks["page revisions keep status and require explicit evidence removal"] = (
            stable.returncode == kept.returncode == allowed.returncode == 0 and status_kept and refused
            and other_rel not in page.read_text(encoding="utf-8") and "https://example.org/s" not in page.read_text(encoding="utf-8"))

        # A hand-retitled page stays revisable by path; slug changes are refused, not duplicated.
        retitled_page = vault / "concepts/retitled.md"
        assert run("page", "concept", "Retitled", "--body-file", "-", "--related", evidence_rel,
                   body="Claim.").returncode == 0
        same_slug = run("page", "concept", "ReTitled", "--body-file", "-", "--related", evidence_rel,
                        "--expect-sha256", file_sha256(retitled_page), "--reason", "Case", body="Claim.")
        checks["case-only retitles revise the existing page"] = (
            same_slug.returncode == 0 and "# ReTitled" in retitled_page.read_text(encoding="utf-8"))

        # Owner metadata keys of any spelling survive a revision.
        meta_page = vault / "concepts/meta.md"
        assert run("page", "concept", "Meta", "--body-file", "-", "--related", evidence_rel,
                   body="Claim.").returncode == 0
        meta_page.write_text(meta_page.read_text(encoding="utf-8").replace(
            "status: draft\n", "status: draft\nowner.note: keep me\nreview owner: Ada\n", 1), encoding="utf-8")
        meta_rev = run("page", "concept", "Meta", "--body-file", "-", "--related", evidence_rel,
                       "--expect-sha256", file_sha256(meta_page), "--reason", "Owner key", body="Claim.")
        checks["owner keys survive page revisions"] = (
            meta_rev.returncode == 0 and "owner.note: keep me" in meta_page.read_text(encoding="utf-8")
            and "review owner: Ada" in meta_page.read_text(encoding="utf-8"))

        # Supersession is for atomic notes; maintained pages are revised with page.
        guarded = page.read_bytes()
        supersede_page = run("add", "Replacement", "-b", "New.", "--supersedes",
                             page.relative_to(vault).as_posix())
        upper = page.relative_to(vault).as_posix().upper().replace(".MD", ".md")
        case_alias = run("add", "Replacement two", "-b", "New.", "--supersedes", upper)
        checks["supersession rejects maintained pages"] = (
            supersede_page.returncode != 0 and page.read_bytes() == guarded and "page" in supersede_page.stderr
            and case_alias.returncode != 0 and page.read_bytes() == guarded)

        # Verification needs an explicit actor; the trust tier keys off the actor kind.
        missing_by = run("verify", evidence_rel)
        agent_by = run("verify", other_rel, "--by", "agent:nothuman")
        nested = run("verify", other_rel, "--by", "agent:by:human:alice")
        commented = vault / "notes/flow-comment.md"
        commented.write_text("---\ntype: observation\nverified: {by: agent:bot} # by: human:alice\n---\n"
                             "# Flow comment\n\nflowtoken\n", encoding="utf-8")
        assert run("verify", "notes/flow-comment.md", "--by", "agent:second").returncode == 0
        flow_meta = frontmatter(commented)
        agent_search = run("search", "Another")
        checks["verification needs an explicit actor and an exact human prefix"] = (
            missing_by.returncode != 0 and "verified" not in frontmatter(vault / evidence_rel)
            and agent_by.returncode == 0 and nested.returncode != 0
            and "human-verified" not in agent_search.stdout and "machine-verified" in agent_search.stdout
            and "human-verified" not in run("search", "flowtoken").stdout
            and "  - {by: agent:bot}" in flow_meta and "agent:second" in flow_meta)

        # Lifecycle values are parsed, not substring-matched.
        commented = vault / "notes/commented.md"
        commented.write_text("---\ntype: decision\nstatus: deprecated # owner replaced it\n---\n"
                             "# Old API\n\nobsoletetoken\n", encoding="utf-8")
        assert run("index").returncode == 0
        hidden = run("search", "obsoletetoken")
        checks["YAML comments do not change lifecycle values"] = (
            hidden.returncode != 0 and "deprecated entries hidden" in hidden.stdout)

        # Same-title notes from parallel sessions all survive.
        procs = [subprocess.Popen([*CLI, "--vault", str(vault), "add", "Same title",
                                   "-b", f"Parallel body {i}."], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL) for i in range(12)]
        codes = [proc.wait() for proc in procs]
        checks["parallel same-title notes are all kept"] = (
            codes == [0] * 12 and len(list(vault.glob("notes/*/same-title*.md"))) == 12)

        # Capture identity hashes the supplied bytes, line endings included.
        (root / "crlf.md").write_bytes(b"a\r\nb\r\n")
        (root / "lf.md").write_bytes(b"a\nb\n")
        crlf = run("capture", "Endings", "--source", "https://example.org/endings",
                   "--body-file", str(root / "crlf.md"))
        lf = run("capture", "Endings", "--source", "https://example.org/endings",
                 "--body-file", str(root / "lf.md"))
        crlf_path = next(p for p in vault.glob("sources/*/endings*.md") if b"\r\n" in p.read_bytes())
        assert run("verify", crlf_path.relative_to(vault).as_posix(), "--by", "human:test").returncode == 0
        checks["capture identity keeps line endings"] = (
            crlf.returncode == lf.returncode == 0 and "existing capture" not in lf.stdout
            and len(list(vault.glob("sources/*/endings*.md"))) == 2
            and b"\n\na\r\nb\r\n" in crlf_path.read_bytes())

        # The predecessor is the latest capture, even after an older one was verified.
        for text in ("v1", "v2"):
            assert run("capture", "Spec 2026", "--source", "https://example.org/doc", "--body-file", "-",
                       body=text).returncode == 0
        first_doc = next(vault.glob("sources/*/spec-2026.md")).relative_to(vault).as_posix()
        assert run("verify", first_doc, "--by", "human:test").returncode == 0
        assert run("capture", "Spec 2026", "--source", "https://example.org/doc", "--body-file", "-",
                   body="v3").returncode == 0
        third = next(vault.glob("sources/*/spec-2026-3.md")).read_text(encoding="utf-8")
        checks["previous capture follows capture order, not mtime"] = "(spec-2026-2.md)" in third

        # Dated notes are logged like every other write.
        today = dt.date.today().isoformat()
        log_vault = root / "log-vault"
        assert run("init", vault_path=log_vault).returncode == 0
        (log_vault / "log.md").write_text(f"---\ntype: changelog\nnote: |\n  ## {today}\n---\n# Old Log\n\n- old entry\n",
                                          encoding="utf-8")
        assert run("add", "Logged", "-b", "x", vault_path=log_vault).returncode == 0
        logged = (log_vault / "log.md").read_text(encoding="utf-8")
        checks["log entries never land in owner frontmatter"] = logged.startswith(
            f"---\ntype: changelog\nnote: |\n  ## {today}\n---\n# Old Log\n\n## {today}\n* **Note**")
        checks["add and idea are logged"] = "`notes/" in (vault / "log.md").read_text(encoding="utf-8") and all(
            name in (vault / "log.md").read_text(encoding="utf-8") for name in ("evidence.md", "table-note.md"))
        checks.update(portable_capture_checks(root))
        return checks


def portable_capture_checks(root: Path) -> dict[str, bool]:
    """Spec 0006 A2: a source ID keeps one history across checkouts; no local path is persisted."""
    project = root / "portable" / "project"
    vault = project / "knowledge"
    (project / "docs").mkdir(parents=True)
    (project / "docs/rules.txt").write_text("Rule v1.\n", encoding="utf-8")

    def run(*args: str, body: str = "", bundle: Path = vault) -> subprocess.CompletedProcess:
        return subprocess.run([*CLI, "--vault", str(bundle), *args],
                              input=body, text=True, capture_output=True)

    def captures(bundle: Path = vault) -> list[Path]:
        return sorted(p for p in (bundle / "sources").rglob("*.md") if p.name != "index.md")

    def snapshot_files(bundle: Path) -> dict[Path, bytes]:
        return {p: p.read_bytes() for p in bundle.rglob("*") if p.is_file()}

    def previous(path: Path) -> str:
        match = re.search(r"^## Previous capture\n\n- \[[^\]]*\]\(([^)]+)\)", path.read_text(encoding="utf-8"), re.M)
        return Path(match.group(1)).name if match else ""

    checks: dict[str, bool] = {}
    assert run("init").returncode == 0
    first = run("capture", "Rules", "--source-id", "rules", "--source", "repo:docs/rules.txt",
                "--body-file", "-", body="Rule v1.")
    [rules] = captures()
    meta = _capture_fields(rules)
    leaked = [p for p, data in snapshot_files(vault).items()
              if p.name != "index.db" and (str(root).encode() in data or b"file:" in data)]
    checks["portable capture stores ID and repo address, never a local path"] = (
        first.returncode == 0 and meta.get("source_id") == "rules"
        and meta.get("source_uri") == meta.get("source_address") == "repo:docs/rules.txt"
        and meta.get("original_sha256") == hashlib.sha256(b"Rule v1.\n").hexdigest()
        and "original_uri" not in meta and not leaked
        and "(../../../docs/rules.txt)" in rules.read_text(encoding="utf-8"))

    # A second checkout under another root finds the same capture.
    other = root / "portable" / "elsewhere" / "project"
    shutil.copytree(project, other)
    other_vault = other / "knowledge"
    again = run("capture", "Rules", "--source-id", "rules", "--source", "repo:docs/rules.txt",
                "--body-file", "-", body="Rule v1.", bundle=other_vault)
    checks["a second checkout re-imports without a new capture"] = (
        again.returncode == 0 and "existing capture" in again.stdout and len(captures(other_vault)) == 1)

    # Same ID: a moved file and a changed text extend the chain; another ID starts its own.
    (project / "docs/rules.txt").rename(project / "docs/moved.txt")
    moved = run("capture", "Rules", "--source-id", "rules", "--source", "repo:docs/moved.txt",
                "--body-file", "-", body="Rule v1.")
    (project / "docs/moved.txt").write_text("Rule v2.\n", encoding="utf-8")
    changed = run("capture", "Rules", "--source-id", "rules", "--source", "repo:docs/moved.txt",
                  "--body-file", "-", body="Rule v2.")
    twin = run("capture", "Rules", "--source-id", "rules-copy", "--source", "repo:docs/moved.txt",
               "--body-file", "-", body="Rule v2.")
    by_id = {p.name: _capture_fields(p) for p in captures()}
    checks["moves and new versions chain by source ID; equal bytes under another ID stay apart"] = (
        moved.returncode == changed.returncode == twin.returncode == 0 and len(by_id) == 4
        and previous(rules.with_name("rules-2.md")) == "rules.md"
        and previous(rules.with_name("rules-3.md")) == "rules-2.md"
        and by_id["rules-4.md"]["source_id"] == "rules-copy" and previous(rules.with_name("rules-4.md")) == "")

    # External versions: two download paths of one version deduplicate; a new version chains.
    downloads = (("dl-a.pdf", b"%PDF v1", "v1", "One."), ("dl-b.pdf", b"%PDF v1", "v1", "One."),
                 ("dl-c.pdf", b"%PDF v2", "v2", "Two."))
    s3 = []
    for name, data, version, text in downloads:
        (root / "portable" / name).write_bytes(data)
        s3.append(run("capture", "Manual", "--source-id", "manual", "--source", "s3://team-docs/manuals/m.pdf",
                      "--source-version", version, "--original", str(root / "portable" / name),
                      "--body-file", "-", body=text))
    manuals = [p for p in captures() if _capture_fields(p).get("source_id") == "manual"]
    checks["an unchanged external version deduplicates across download paths"] = (
        all(r.returncode == 0 for r in s3) and "existing capture" in s3[1].stdout and len(manuals) == 2
        and previous(rules.with_name("manual-2.md")) == "manual.md"
        and _capture_fields(rules.with_name("manual-2.md")).get("source_version") == "v2"
        and not any("dl-" in p.read_text(encoding="utf-8") for p in manuals)
        and "dl-" not in (vault / "log.md").read_text(encoding="utf-8"))

    # Rejected sources leave nothing behind and never echo the secret part.
    marker = "SIGmarker123"  # Stands in for a signature or credential that must never be echoed.
    outside = root / "portable" / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    (project / "docs/escape.txt").symlink_to(outside)
    (project / "docs/loop.txt").symlink_to(project / "docs/loop.txt")
    (vault / ".sb.lock").unlink(missing_ok=True)  # A refusal must not even create the lock.
    before = snapshot_files(vault)
    rejected = [run("capture", "Bad", "--source-id", "bad", "--source", address, "--body-file", "-", body="x")
                for address in ("repo:../outside.txt", "repo:docs/escape.txt", "repo:docs/missing.txt",
                                f"https://example.org/f.pdf?X-Amz-Signature={marker}",
                                f"https://user:{marker}@example.org/f.pdf",
                                f"s3://team-docs/f.pdf?X-Amz-Signature={marker}",
                                f"https://portal.example/manual.pdf;jsessionid={marker}",
                                f"s3://team-docs/a`](../../../{marker}.md)`.pdf",
                                f"file:///tmp/{marker}.pdf", f"repo:docs/loop.txt/{marker}",
                                f"s3://team-docs/{marker} rules.pdf")]
    rejected += [run("capture", "Bad", "--source-id", "Bad ID", "--source", "https://example.org/f.pdf",
                     "--body-file", "-", body="x"),
                 run("capture", "Bad", "--source-version", "v1", "--source", "https://example.org/f.pdf",
                     "--body-file", "-", body="x"),
                 run("capture", "Bad", "--source-id", "", "--source",
                     f"https://example.org/f.pdf?X-Amz-Signature={marker}", "--body-file", "-", body="x")]
    untouched = snapshot_files(vault) == before
    valid = run("capture", "Bad", "--source-id", "bad", "--source", "https://example.org/f.pdf",
                "--body-file", "-", body="x")  # Control: the clean https address is accepted
    locked = (vault / ".sb.lock").is_file()  # and, like every writer, takes the bundle lock.
    checks["invalid portable sources are refused before writing and never echoed"] = (
        untouched and all(r.returncode != 0 and marker not in r.stdout + r.stderr for r in rejected)
        and valid.returncode == 0 and locked and "bad.md" in {p.name for p in captures()}
        and not any(marker.encode() in d for d in snapshot_files(vault).values()))

    # Log messages stay literal: escapes in an accepted key never become Markdown structure.
    escaped = run("capture", "Escaped", "--source-id", "escaped", "--source",
                  r"s3://team-docs/a\n\n[guide](../guide.md)\1.pdf", "--body-file", "-", body="x")
    log_text = (vault / "log.md").read_text(encoding="utf-8")
    checks["log entries keep portable addresses literal"] = (
        escaped.returncode == 0 and r"`s3://team-docs/a\n\n[guide](../guide.md)\1.pdf`" in log_text
        and "\n[guide]" not in log_text)

    # Ordinary file names and opaque provider versions are portable too.
    (project / "docs/Assembly rules.pdf").write_bytes(b"%PDF rules")
    spaced = run("capture", "Assembly rules", "--source-id", "assembly", "--source",
                 "repo:docs/Assembly rules.pdf", "--body-file", "-", body="Assembly.")
    opaque = run("capture", "Opaque", "--source-id", "opaque", "--source", "s3://team-docs/o.pdf",
                 "--source-version", "3/L4kqtJlcpXroDTDmJ+rmSpXd3dIbrHY", "--body-file", "-", body="Opaque.")
    spaced_text = next(p for p in captures() if p.name == "assembly-rules.md").read_text(encoding="utf-8")
    checks["repo paths with spaces and opaque version IDs are accepted"] = (
        spaced.returncode == opaque.returncode == 0 and "(../../../docs/Assembly%20rules.pdf)" in spaced_text
        and _capture_fields(next(p for p in captures() if p.name == "opaque.md")).get("source_version")
        == "3/L4kqtJlcpXroDTDmJ+rmSpXd3dIbrHY")

    # Same-second captures of one ID under different titles: the unreplaced one is the predecessor.
    tie = root / "portable" / "tie"
    assert run("init", bundle=tie).returncode == 0
    day = tie / "sources/2026-01-01"
    day.mkdir(parents=True)
    head = ("---\ntype: \"source\"\ngenerated: {{ by: t, at: 2026-01-01T00:00:00Z }}\n"
            "capture_scope: \"full\"\nsource_uri: \"https://example.org/{0}\"\ncontent_sha256: {1}\n"
            "original_sha256: \nsource_id: \"tied\"\n---\n\n# {0}\n\n{0}\n")
    (day / "rules.md").write_text(head.format("rules", "a" * 64), encoding="utf-8")
    (day / "rules-2.md").write_text(head.format("rules", "b" * 64)
                                    + "\n## Previous capture\n\n- [rules](rules.md)\n", encoding="utf-8")
    quoted = "\n~~~md\n## Previous capture\n\n- [archive](rules.md)\n~~~\n"  # An example in the text.
    (day / "renamed.md").write_text(head.format("renamed", "c" * 64) + quoted
                                    + "\n## Previous capture\n\n- [rules](rules-2.md)\n", encoding="utf-8")
    tied = run("capture", "Renamed", "--source-id", "tied", "--source", "https://example.org/renamed",
               "--body-file", "-", body="Newest.", bundle=tie)
    newest = next(p for p in captures(tie) if p.parent != day)
    newest_link = re.findall(r"^## Previous capture\n\n- \[[^\]]*\]\(([^)]+)\)", newest.read_text(encoding="utf-8"), re.M)
    # The graph reads the same generated tail: a page citing rules-2.md is reached from the newest.
    assert run("page", "concept", "Nutzer", "--body-file", "-", "--source", "sources/2026-01-01/rules-2.md",
               body="Rule from the second capture.", bundle=tie).returncode == 0  # `## Sources` = evidence
    reached = run("graph", "impact", newest.relative_to(tie).as_posix(), bundle=tie)
    checks["a same-second tie chains to the capture nothing replaced"] = (
        tied.returncode == 0 and [Path(link).name for link in newest_link] == ["renamed.md"]
        and "concepts/nutzer.md" in reached.stdout)

    # One URI with and without an ID: separate first captures in either order.
    mixed = root / "portable" / "mixed"
    results = []
    for order in (("", "mix"), ("mix", "")):
        bundle = mixed / (order[0] or "legacy-first")
        assert run("init", bundle=bundle).returncode == 0
        first_paths = {}
        for source_id in order:
            flag = ("--source-id", source_id) if source_id else ()
            made = run("capture", "Mixed", *flag, "--source", "https://example.org/mixed",
                       "--body-file", "-", body="Same text.", bundle=bundle)
            results.append(made)
            first_paths[source_id] = made.stdout.split("captured: ", 1)[-1].split("\n", 1)[0].strip()
        files = captures(bundle)
        legacy = next(p for p in files if not _capture_fields(p).get("source_id"))
        legacy_bytes = legacy.read_bytes()
        for source_id in order:  # Each repeat returns its own first capture.
            flag = ("--source-id", source_id) if source_id else ()
            again = run("capture", "Mixed", *flag, "--source", "https://example.org/mixed",
                        "--body-file", "-", body="Same text.", bundle=bundle)
            results.append(f"existing capture: {first_paths[source_id]}" in again.stdout)
        results.append(len(files) == 2 and all(previous(p) == "" for p in files)
                       and {bool(_capture_fields(p).get("source_id")) for p in files} == {True, False}
                       and len(set(first_paths.values())) == 2 and legacy.read_bytes() == legacy_bytes)
        for source_id in order:
            flag = ("--source-id", source_id) if source_id else ()
            results.append(run("capture", "Mixed", *flag, "--source", "https://example.org/mixed",
                               "--body-file", "-", body="Changed text.", bundle=bundle))
        changed = [p for p in captures(bundle) if p not in files]
        results.append(len(changed) == 2 and legacy.read_bytes() == legacy_bytes and all(
            previous(p) == next(f.name for f in files if bool(_capture_fields(f).get("source_id"))
                                == bool(_capture_fields(p).get("source_id"))) for p in changed))
    # A legacy capture carrying an owner-added source_version still deduplicates without an ID.
    owned = mixed / "legacy-first" / "sources"
    first_legacy = next(p for p in sorted(owned.rglob("mixed*.md")) if not _capture_fields(p).get("source_id")
                        and previous(p) == "")
    first_legacy.write_text(first_legacy.read_text(encoding="utf-8").replace(
        "---\n\n", 'source_version: "owner"\n---\n\n', 1), encoding="utf-8")
    repeat = run("capture", "Mixed", "--source", "https://example.org/mixed", "--body-file", "-",
                 body="Same text.", bundle=mixed / "legacy-first")
    results.append("existing capture" in repeat.stdout)
    checks["captures with and without an ID never share a chain"] = all(
        r if isinstance(r, bool) else r.returncode == 0 for r in results)

    # A4: a fresh checkout without index.db rebuilds without touching any versioned file.
    fresh = root / "portable" / "fresh"
    shutil.copytree(vault, fresh, ignore=shutil.ignore_patterns("index.db", ".sb.lock"))
    versioned = snapshot_files(fresh)
    rebuilt = run("index", bundle=fresh)
    checks["a checkout without index.db rebuilds without changing versioned files"] = (
        rebuilt.returncode == 0 and (fresh / "index.db").is_file()
        and {p: d for p, d in snapshot_files(fresh).items() if p.name not in ("index.db", ".sb.lock")} == versioned
        and "Rules" in run("search", "Rule", bundle=fresh).stdout)
    return checks


def coverage_checks() -> dict[str, bool]:
    """Uncited captures and superseded evidence are reported; exit codes stay as they were."""
    with tempfile.TemporaryDirectory() as td:
        vault = Path(td) / "vault"

        def run(*args: str, body: str = "") -> subprocess.CompletedProcess:
            return subprocess.run([*CLI, "--vault", str(vault), *args],
                                  input=body, text=True, capture_output=True)

        assert run("init").returncode == 0
        day = dt.date.today().isoformat()
        first = run("capture", "Source", "--source", "https://example.org/doc", "--body-file", "-", body="body one")
        v1 = next((vault / "sources").glob("*/source.md")).relative_to(vault).as_posix()
        orphans = run("orphans")
        lint = run("lint")
        uncited = ("1 capture(s) not cited" in orphans.stdout and f"capture: {v1}" in orphans.stdout
                   and "capture is not integration" in orphans.stdout
                   and lint.returncode == 0 and "1 uncited capture" in lint.stdout
                   and f"uncited capture: {v1}" in lint.stdout
                   and "1 capture(s) in this bundle are not cited by any note or page" in first.stdout)
        note = run("add", "Reading note", "-b", f"See [Source](../../{v1}).")
        n = next((vault / "notes").glob(f"{day}/reading-note.md")).relative_to(vault).as_posix()
        orphans_after = run("orphans")
        cited = "0 capture(s) not cited" in orphans_after.stdout and f"capture: {v1}" not in orphans_after.stdout
        page = run("page", "concept", "Synthesis", "--body-file", "-", "--related", v1,
                   body=f"Built from [Reading note](../{n}) and [Source](../{v1}).")
        clean = run("lint")
        second = run("capture", "Source", "--source", "https://example.org/doc", "--body-file", "-", body="body two")
        v2 = next((vault / "sources").glob("*/source-2.md")).relative_to(vault).as_posix()
        superseded = run("lint")
        revised = run("page", "concept", "Synthesis", "--body-file", "-", "--related", v1, "--related", v2,
                      "--expect-sha256", file_sha256(vault / "concepts/synthesis.md"), "--reason", "cite newest",
                      body=f"Built from [Reading note](../{n}), [Source](../{v1}) and [Source two](../{v2}).")
        current = run("lint")
        assert run("add", "Old claim", "-b", "Old.").returncode == 0
        old_rel = next((vault / "notes").glob(f"{day}/old-claim.md")).relative_to(vault).as_posix()
        new = run("add", "New claim", "-b", "New.", "--supersedes", old_rel)
        new_rel = next((vault / "notes").glob(f"{day}/new-claim.md")).relative_to(vault).as_posix()
        ref = run("page", "reference", "Lookup", "--body-file", "-", "--related", old_rel,
                  body=f"Rule from [Old claim](../{old_rel}).")
        superseded_note = run("lint")
        line = f"superseded evidence: concepts/synthesis.md cites {v1}; current is {v2}"
        return {
            "uncited captures are counted by orphans, lint and capture": uncited,
            "a cited capture leaves the uncited list": cited and note.returncode == 0,
            "a page citing the current snapshot is not reported": (
                page.returncode == 0 and clean.returncode == 0 and "superseded evidence: " not in clean.stdout),
            "a page citing a superseded snapshot is reported until it cites the newest": (
                second.returncode == 0 and line in superseded.stdout
                and "1 page(s) citing superseded evidence" in superseded.stdout
                and revised.returncode == 0 and "superseded evidence: " not in current.stdout),
            "a page citing a superseded note is pointed to its successor": (
                new.returncode == 0 and ref.returncode == 0
                and f"superseded evidence: references/lookup.md cites {old_rel}; current is {new_rel}"
                in superseded_note.stdout),
            **doctor_checks(Path(td)),
            **repair_checks(Path(td)),
            **citation_checks(Path(td)),
            **graph_checks(Path(td)),
            **share_checks(Path(td)),
        }


def doctor_checks(root: Path) -> dict[str, bool]:
    """D1: inspect an old checkout without changing it or exposing local sources."""
    vault = root / "doctor"

    def run(*args: str, body: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([*CLI, "--vault", str(vault), *args],
                              input=body, text=True, capture_output=True)

    def snapshot():
        return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in vault.rglob("*") if p.is_file()}

    assert run("init").returncode == 0
    original = root / "private-value.txt"
    original.write_text("old", encoding="utf-8")
    uri = original.as_uri()
    other = root / "Müller Doc.pdf"
    other.write_text("other", encoding="utf-8")
    addresses = (uri, other.as_uri(), urllib.parse.unquote(other.as_uri()))
    for i, address in enumerate(addresses):
        assert run("capture", f"Rules {i}", "--source", address, "--body-file", "-", body="old").returncode == 0
    assert run("add", "Observation", "--source", uri, "-b", "Note").returncode == 0
    for i, address in enumerate((*addresses, uri)):
        assert run("page", "concept", f"Result {i}", "--source", address, "--body-file", "-", body="Page").returncode == 0
    db_path(vault).unlink()
    (vault / ".sb.lock").unlink()
    before = snapshot()
    old = run("doctor")
    untouched = snapshot() == before
    assert run("capture", "Rules", "--source", uri, "--body-file", "-", body="new").returncode == 0
    assert run("capture", "Copy", "--source", "repo:private-value.txt", "--source-id", "rules",
               "--body-file", "-", body="old").returncode == 0
    mixed = run("doctor")

    vault = root / "portable"
    assert run("init").returncode == 0
    private = vault / "personal/owner.md"
    private.write_text(f"[Private](<{uri}>)", encoding="utf-8")
    assert run("capture", "Rules", "--source", "repo:private-value.txt", "--source-id", "rules",
               "--body-file", "-", body="## Rule\n\nOne.").returncode == 0
    capture = next((vault / "sources").glob("*/rules.md")).relative_to(vault).as_posix()
    only = run("doctor")
    assert run("add", "Mention", "--related", capture, "-b", "Note").returncode == 0
    note = run("doctor")
    assert run("page", "concept", "Result", "--related", capture, "--body-file", "-", body="Page").returncode == 0
    private.unlink()  # A stale personal index entry is not a public diagnosis.
    (vault / ".sb.lock").unlink()
    indexed = snapshot()
    broad = run("doctor")
    unchanged = snapshot() == indexed
    page = vault / "concepts/result.md"
    page.write_text(page.read_text(encoding="utf-8") + f"\n[Rule](../{capture}#rule)\n", encoding="utf-8")
    stale = run("doctor")
    assert run("index").returncode == 0
    clean = run("doctor")
    db = db_path(vault)
    con = sqlite3.connect(db)
    trigram_ok = True
    if has_trigram(con):
        con.execute("DELETE FROM passages_trigram WHERE rowid IN (SELECT rowid FROM passages WHERE path=?)", (capture,))
        con.commit()
        damaged = run("doctor")
        con.execute("DROP TABLE passages_trigram")
        trigram_ok = damaged.returncode == 1 and "index:" in damaged.stdout and run("doctor").returncode == 0
    con.execute("DROP TABLE passages")
    con.close()
    legacy = run("doctor")
    db.write_bytes(b"not a database")
    broken = run("doctor")
    (vault / "notes/local.md").write_text(f'---\ntype: observation\nsource: "{uri}"\n---\n# Local\n', encoding="utf-8")
    assert run("index").returncode == 0
    unmatched = run("doctor")
    return {
        "doctor diagnoses missing index and local sources without writes or disclosure": (
            old.returncode == 1 and "index" in old.stdout and "repair" in old.stdout
            and old.stdout.count("legacy capture") == 3 and old.stdout.count("concepts/result-") == 4
            and "notes/" in old.stdout and "log.md" in old.stdout and "unmatched" not in old.stdout
            and "unclear version order" not in old.stdout and "Müller" not in old.stdout + old.stderr
            and "private-value" not in old.stdout + old.stderr and str(root) not in old.stdout + old.stderr
            and untouched),
        "doctor flags an ambiguous version and treats a matching hash only as a candidate": (
            mixed.returncode == 1 and "multiple versions" in mixed.stdout and "candidate" in mixed.stdout
            and "unclear version order" not in mixed.stdout and "private-value" not in mixed.stdout + mixed.stderr),
        "doctor distinguishes missing integration from page-level evidence without touching personal notes": (
            all(r.returncode == 0 and "check integration" in r.stdout for r in (only, note))
            and broad.returncode == 0 and "evidence anchors" in broad.stdout and "integration" not in broad.stdout
            and unchanged and clean.returncode == 0 and "0 hint(s)" in clean.stdout),
        "doctor checks public trigram rows only when the optional index is available": trigram_ok,
        "doctor asks for an index rebuild for stale, old-layout or corrupt databases": (
            all(r.returncode == 1 and "index:" in r.stdout for r in (stale, legacy, broken))),
        "doctor routes an unmatched note source to the owner, not to repair": (
            unmatched.returncode == 1 and "manual revision" in unmatched.stdout and "repair" not in unmatched.stdout
            and "private-value" not in unmatched.stdout + unmatched.stderr),
    }


def repair_checks(root: Path) -> dict[str, bool]:
    """Spec 0008 D2-D4: confirmed, version-exact migration of legacy chains with private pairs."""
    repo = root / "repair-repo"
    vault = repo / "knowledge"
    day = dt.date.today().isoformat()
    secret = "SIGNEDsecret77"

    def run(*args: str, body: str = "", bundle: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([*CLI, "--vault", str(bundle or vault), *args],
                              input=body, text=True, capture_output=True)

    def snapshot(bundle: Path | None = None) -> dict:
        return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in (bundle or vault).rglob("*") if p.is_file()}

    def mapping(name: str, fill) -> Path:
        lines = [json.loads(line) for line in template.read_text(encoding="utf-8").splitlines()]
        target = root / name
        target.write_text("".join(json.dumps(fill(entry), ensure_ascii=False) + "\n" for entry in lines),
                          encoding="utf-8")
        return target

    def confirm(entry: dict) -> dict:
        return {**entry, "source_id": "doc-" + entry["address"][-5], "confirmed": True}

    def text_part(path: Path) -> bytes:
        data = path.read_bytes()
        return data[data.index(b"\n# "):data.index(b"\n\n## Original")]

    # Acceptance 1: three local chains, four pages with local sources, a note and the log; no index.
    (repo / "docs").mkdir(parents=True)
    assert run("init").returncode == 0
    for name in "abc":
        (repo / "docs" / f"{name}.txt").write_text(f"original {name}", encoding="utf-8")
        extra = ("--origin-project", "proj-x") if name == "a" else ()
        assert run("capture", f"Doc {name}", "--source", (repo / "docs" / f"{name}.txt").as_uri(), *extra,
                   "--body-file", "-", body=f"## Rule {name}\r\n\r\nText {name}.\n").returncode == 0
    # Chain c lives in a day folder that only holds legacy captures (a purely private day).
    private_day = vault / "sources/2001-01-01"
    private_day.mkdir()
    (vault / "sources" / day / "doc-c.md").rename(private_day / "doc-c.md")
    log = vault / "log.md"
    log.write_text(log.read_text(encoding="utf-8").replace(f"sources/{day}/doc-c.md", "sources/2001-01-01/doc-c.md"),
                   encoding="utf-8")
    for name in "abc":
        folder = "2001-01-01" if name == "c" else day
        assert run("page", "concept", f"Page {name}", "--source", (repo / "docs" / f"{name}.txt").as_uri(),
                   "--body-file", "-", body=f"Claim [{name}](../sources/{folder}/doc-{name}.md#rule-{name}).\n\n"
                   f"`[quoted](../sources/{folder}/doc-{name}.md)` stays.").returncode == 0
    assert run("page", "concept", "Page four", "--source", (repo / "docs/a.txt").as_uri(),
               "--body-file", "-", body="Mixed page.").returncode == 0
    assert run("add", "Extra", "--source", (repo / "docs/b.txt").as_uri(), "-b", "Note").returncode == 0
    db_path(vault).unlink()
    legacy = {name: vault / "sources" / ("2001-01-01" if name == "c" else day) / f"doc-{name}.md" for name in "abc"}
    legacy_bytes = {name: path.read_bytes() for name, path in legacy.items()}
    doctor_before = run("doctor")
    before = snapshot()
    dry = run("repair")
    template = root / "repair-map.jsonl"
    written = run("repair", "--write-mapping", str(template))
    unconfirmed = run("repair", "--mapping", str(template))
    preview_unchanged = snapshot() == before
    lines = [json.loads(line) for line in template.read_text(encoding="utf-8").splitlines()]
    (root / "link-target").write_text("", encoding="utf-8")
    os.symlink(root / "missing-target", root / "map-link")
    refused = [run("repair", "--write-mapping", str(path)) for path in
               (template, root / "map-link", vault / "map.jsonl")]
    apply_only = run("repair", "--apply")
    ok_map = mapping("repair-ok.jsonl", confirm)
    confirmed_dry = run("repair", "--mapping", str(ok_map))
    confirmed_unchanged = snapshot() == before
    applied = run("repair", "--mapping", str(ok_map), "--apply")
    twins = {name: vault / "sources" / day / f"doc-{name}-2.md" for name in "ab"}
    twins["c"] = vault / "sources" / day / "doc-c.md"
    twin_fields = {name: _capture_fields(path) for name, path in twins.items() if path.is_file()}
    old_fields = {name: _capture_fields(path) for name, path in legacy.items()}
    page_a = (vault / "concepts/page-a.md").read_text(encoding="utf-8")
    switched = [vault / "concepts" / f"page-{n}.md" for n in ("a", "b", "c", "four")] + [
        next((vault / "notes").glob("*/extra.md")), log]
    job = next((vault / ".history/sb-repair").glob("*/job.md"), None)
    backups = sorted(p.relative_to(job.parent / "backup").as_posix() for p in (job.parent / "backup").rglob("*")
                     if p.is_file() and p.name != "index.md") if job else []
    after = snapshot()
    again = run("repair", "--mapping", str(ok_map), "--apply")
    second_unchanged = snapshot() == after
    doctor_after = run("doctor")
    search = run("search", "Text", "-n", "20")
    search_all = run("search", "Text", "-n", "20", "--all")
    passages = run("search", "Text", "-n", "20", "--passages")
    sources_index = (vault / "sources/index.md").read_text(encoding="utf-8")
    day_index = (vault / "sources" / day / "index.md").read_text(encoding="utf-8")
    private_index = (private_day / "index.md").read_text(encoding="utf-8")
    impact_twin = run("graph", "impact", str(twins["a"].relative_to(vault)))
    impact_legacy = run("graph", "impact", str(legacy["a"].relative_to(vault)))
    lint_clean = run("lint")
    page_four = vault / "concepts/page-four.md"
    original_four = page_four.read_text(encoding="utf-8")
    page_four.write_text(original_four + f"\n[Old](../sources/{day}/doc-a.md#rule-a)\n", encoding="utf-8")
    lint_left = run("lint")
    page_four.write_text(original_four, encoding="utf-8")
    assert run("index").returncode == 0

    # Acceptance 4: share only team files in a disposable repository, then a second checkout.
    def git(*args: str, cwd: Path = repo) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True)

    (repo / ".gitignore").write_text("knowledge/index.db\nknowledge/.sb.lock\nknowledge/.history/\n"
                                     "knowledge/personal/\nknowledge/_raw/\n", encoding="utf-8")
    git("init", "-q")
    git("config", "user.email", "t@example.org")
    git("config", "user.name", "t")
    replaced = {p.resolve() for p in legacy.values()} | {(private_day / "index.md").resolve()}
    team = [p for p in repo.rglob("*") if p.is_file() and ".git" not in p.relative_to(repo).parts
            and p.resolve() not in replaced and not any(part in (".history", "personal", "_raw")
                                                        for part in p.relative_to(repo).parts)
            and p.name not in ("index.db", ".sb.lock")]
    git("add", *[str(p.relative_to(repo)) for p in team])
    git_index = (repo / ".git/index").read_bytes()
    shared = run("lint", "--share")
    share_untouched = (repo / ".git/index").read_bytes() == git_index
    git("add", str(legacy["a"].relative_to(repo)))
    leaked = run("lint", "--share")
    git("rm", "-q", "--cached", str(legacy["a"].relative_to(repo)))
    git("commit", "-qm", "team")
    clone = root / "repair-clone"
    subprocess.run(["git", "clone", "-q", str(repo), str(clone)], check=True, capture_output=True)
    clone_vault = clone / "knowledge"
    clone_index = run("index", bundle=clone_vault)
    clone_lint = run("lint", bundle=clone_vault)
    clone_status = git("status", "--porcelain", cwd=clone).stdout
    clone_search = run("search", "Text", "-n", "20", bundle=clone_vault)

    def hits(result: subprocess.CompletedProcess, bundle: Path) -> list[str]:
        return [line.replace(str(bundle) + "/", "") for line in result.stdout.splitlines()
                if line.startswith(str(bundle))]

    # Acceptance 3: two versions, an owner assignment and interrupted runs.
    multi = root / "repair-multi"
    (multi / "docs").mkdir(parents=True)
    mv = multi / "knowledge"
    assert run("init", bundle=mv).returncode == 0
    doc = multi / "docs/doc.txt"
    for version in ("1", "2"):
        doc.write_text(f"original {version}", encoding="utf-8")
        assert run("capture", "Doc", "--source", doc.as_uri(), "--body-file", "-", bundle=mv,
                   body=f"## Clause {version}\n\nVersion {version}.").returncode == 0
    v1, v2 = (mv / "sources" / day / name for name in ("doc.md", "doc-2.md"))
    assert run("page", "concept", "Uses v1", "--source", doc.as_uri(), "--body-file", "-", bundle=mv,
               body=f"Rule ([v1](../sources/{day}/doc.md#clause-1)).").returncode == 0
    assert run("add", "Loose", "--source", doc.as_uri(), "-b", "Only the address.", bundle=mv).returncode == 0
    template = root / "multi-map.jsonl"
    assert run("repair", "--write-mapping", str(template), bundle=mv).returncode == 0
    multi_template = json.loads(template.read_text(encoding="utf-8"))
    multi_before = snapshot(mv)
    unresolved = run("repair", "--mapping", str(mapping("multi-open.jsonl", lambda e: {
        **e, "source_id": "doc", "confirmed": True, "accept_address_mismatch": True})), "--apply", bundle=mv)
    unresolved_unchanged = snapshot(mv) == multi_before
    loose = next((mv / "notes").glob("*/loose.md")).relative_to(mv).as_posix()
    multi_map = mapping("multi-ok.jsonl", lambda e: {
        **e, "source_id": "doc", "confirmed": True, "accept_address_mismatch": True,
        "citations": [{"file": loose, "version": v2.relative_to(mv).as_posix()}]})
    contradicting = run("repair", "--mapping", str(mapping("multi-contra.jsonl", lambda e: {
        **e, "source_id": "doc", "confirmed": True, "accept_address_mismatch": True,
        "citations": [{"file": loose, "version": v2.relative_to(mv).as_posix()},
                      {"file": "concepts/uses-v1.md", "version": v2.relative_to(mv).as_posix()}]})),
        "--apply", bundle=mv)
    duplicate = run("repair", "--mapping", str(mapping("multi-dup.jsonl", lambda e: {
        **e, "source_id": "doc", "confirmed": True, "accept_address_mismatch": True,
        "citations": [{"file": loose, "version": v2.relative_to(mv).as_posix()},
                      {"file": loose, "version": v1.relative_to(mv).as_posix()}]})), "--apply", bundle=mv)
    contra_unchanged = snapshot(mv) == multi_before
    multi_applied = run("repair", "--mapping", str(multi_map), "--apply", bundle=mv)
    t1, t2 = (mv / "sources" / day / name for name in ("doc-3.md", "doc-4.md"))
    uses = (mv / "concepts/uses-v1.md").read_text(encoding="utf-8")
    loose_text = (mv / loose).read_text(encoding="utf-8")
    multi_job = next((mv / ".history/sb-repair").glob("*/job.md"))
    record = multi_job.read_text(encoding="utf-8")
    backup_dir = multi_job.parent / "backup"
    backup_bytes = {p: p.read_bytes() for p in backup_dir.rglob("*") if p.is_file()}
    finished = snapshot(mv)
    multi_lint = run("lint", bundle=mv)
    multi_impact = run("graph", "impact", str(t2.relative_to(mv)), bundle=mv)

    def interrupt(restore: list[str], damage: str = "") -> None:
        """Recreate the state of a run stopped after the twins and the first `restore` files."""
        for rel in restore:
            (mv / rel).write_bytes((backup_dir / rel).read_bytes() + damage.encode("utf-8"))
        multi_job.write_text(record.replace("- state: complete", "- state: started"), encoding="utf-8")

    edited = sorted(re.findall(r"^\| `([^`]+)` \| [0-9a-f]{64} \| [0-9a-f]{64} \|$", record, re.M))
    interrupt(edited + [p.relative_to(backup_dir).as_posix() for p in backup_dir.rglob("index.md")])
    doctor_interrupted = run("doctor", bundle=mv)
    resumed = run("repair", "--mapping", str(multi_map), "--apply", bundle=mv)
    resumed_same = {p: d for p, (_, d) in snapshot(mv).items() if p.suffix == ".md"} == {
        p: d for p, (_, d) in finished.items() if p.suffix == ".md"}
    interrupt(edited[:1])
    partial = run("repair", "--mapping", str(multi_map), "--apply", bundle=mv)
    partial_same = {p: d for p, (_, d) in snapshot(mv).items() if p.suffix == ".md"} == {
        p: d for p, (_, d) in finished.items() if p.suffix == ".md"}
    interrupt(edited[:1], damage="foreign edit")
    foreign_bytes = (mv / edited[0]).read_bytes()
    foreign = run("repair", "--mapping", str(multi_map), "--apply", bundle=mv)
    backups_kept = {p: p.read_bytes() for p in backup_dir.rglob("*") if p.is_file()} == backup_bytes

    # Acceptance 2: existing portable chains, a one-byte conflict and invalid entries block everything.
    mixed = root / "repair-mixed"
    (mixed / "docs").mkdir(parents=True)
    xv = mixed / "knowledge"
    assert run("init", bundle=xv).returncode == 0
    for name in "abc":
        (mixed / "docs" / f"{name}.txt").write_text(f"original {name}", encoding="utf-8")
        assert run("capture", f"Old {name}", "--source", (mixed / "docs" / f"{name}.txt").as_uri(),
                   "--body-file", "-", body=f"## Part {name}\n\nSame {name}.", bundle=xv).returncode == 0
        assert run("page", "concept", f"Mixed {name}", "--source", (mixed / "docs" / f"{name}.txt").as_uri(),
                   "--body-file", "-", body=f"Uses {name}.", bundle=xv).returncode == 0
    assert run("capture", "Twin a", "--source-id", "doc-a", "--source", "repo:docs/a.txt", "--body-file", "-",
               body="## Part a\n\nSame a.", bundle=xv).returncode == 0
    (mixed / "docs/a.txt").write_text("original a, newer", encoding="utf-8")
    assert run("capture", "Twin a", "--source-id", "doc-a", "--source", "repo:docs/a.txt", "--body-file", "-",
               body="## Part a\n\nNewer a.", bundle=xv).returncode == 0
    assert run("capture", "Near b", "--source-id", "doc-b", "--source", "repo:docs/b.txt", "--body-file", "-",
               body="## Part b\n\nSame b!", bundle=xv).returncode == 0
    template = root / "mixed-map.jsonl"
    assert run("repair", "--write-mapping", str(template), bundle=xv).returncode == 0
    portable_a = f"sources/{day}/twin-a.md"
    near_b = f"sources/{day}/near-b.md"

    def mixed_entry(entry: dict, **changes) -> dict:
        name = entry["address"][-5]
        target = {"a": portable_a, "b": near_b}.get(name, "")
        versions = [{**v, "target": target} for v in entry["versions"]]
        return {**entry, "source_id": f"doc-{name}", "confirmed": True, "accept_address_mismatch": True,
                "versions": versions, **changes.get(name, {})}

    mixed_before = snapshot(xv)
    conflict = run("repair", "--mapping", str(mapping("mixed-conflict.jsonl", lambda e: mixed_entry(
        e, c={"confirmed": False}))), "--apply", bundle=xv)
    invalid = run("repair", "--mapping", str(mapping("mixed-invalid.jsonl", lambda e: mixed_entry(
        e, b={"confirmed": False}, c={"address": f"https://example.org/c?sig={secret}"}))), "--apply", bundle=xv)
    bad_id = run("repair", "--mapping", str(mapping("mixed-id.jsonl", lambda e: mixed_entry(
        e, b={"confirmed": False}, c={"source_id": f"Bad {secret}"}))), "--apply", bundle=xv)
    stale = run("repair", "--mapping", str(mapping("mixed-stale.jsonl", lambda e: mixed_entry(
        e, b={"confirmed": False}, c={"versions": [{**e["versions"][0], "sha256": "0" * 64}]}))),
        "--apply", bundle=xv)
    blocked_unchanged = snapshot(xv) == mixed_before
    captures_before = len(list((xv / "sources").rglob("*.md")))
    reused = run("repair", "--mapping", str(mapping("mixed-ok.jsonl", lambda e: mixed_entry(
        e, b={"confirmed": False}, c={"confirmed": False}))), "--apply", bundle=xv)
    mixed_lint = run("lint", bundle=xv)
    out = applied.stdout + applied.stderr + written.stdout + dry.stdout

    # Review regressions: metadata, code spans, owner fields, atomic twins, private days, damaged
    # records, completion after lint and output without values.
    edge = root / "repair-edge"
    (edge / "docs").mkdir(parents=True)
    ev = edge / "knowledge"
    assert run("init", bundle=ev).returncode == 0
    doc_e = edge / "docs/e.txt"
    doc_e.write_text("original e", encoding="utf-8")
    uri_e = doc_e.as_uri()
    assert run("capture", "E", "--source", uri_e, "--body-file", "-", bundle=ev,
               body="## Part\n\nText e.").returncode == 0
    legacy_e = next((ev / "sources").glob("*/e.md"))
    owner = ev / "concepts/owner.md"
    owner.parent.mkdir(exist_ok=True)
    long_title = "A very long owner title " * 6
    owner.write_text(f'---\ntype: "concept"\nstatus: stable\ntitle_note: "{long_title}"\n'
                     f'owner_note: "{uri_e}"\nsource: "{uri_e}"\n'
                     f'owner_block: |\n  - {{ resource: "{uri_e}" }}\n'
                     f'sources:\n  - {{ resource: "{uri_e}" }}\n'
                     'generated: { by: human:me, at: 2026-01-01T00:00:00Z }\n'
                     'verified:\n  - { by: "human:me", at: 2026-01-02T00:00:00Z }\n  - { by: "agent:x", at: 2026-01-03T00:00:00Z }\n'
                     f"---\n# Owner\n\nReal <{uri_e}> and code `<{uri_e}>` and `[q](<{uri_e}>)`.\n\n"
                     f"```text\n<{uri_e}>\n```\n", encoding="utf-8")
    template = root / "edge-map.jsonl"
    assert run("repair", "--write-mapping", str(template), bundle=ev).returncode == 0
    edge_map = mapping("edge-ok.jsonl", lambda e: {**e, "source_id": "doc-e", "confirmed": True})
    # A symlinked day folder must not redirect a new twin out of the bundle.
    outside = root / "edge-outside"
    outside.mkdir()
    twin_day = ev / "sources" / day
    real_day = ev / "sources" / "real-day"
    twin_day.rename(real_day)
    os.symlink(outside, twin_day)
    redirected = run("repair", "--mapping", str(edge_map), "--apply", bundle=ev)
    no_redirect = not any(outside.iterdir())
    twin_day.unlink()
    real_day.rename(twin_day)
    for job_dir in (ev / ".history/sb-repair").glob("*"):
        shutil.rmtree(job_dir)  # The stopped run left a started record; start fresh for this case.
    # An invalid status makes lint fail after switching: the job must not count as complete.
    note_bad = ev / "notes/bad.md"
    note_bad.parent.mkdir(exist_ok=True)
    note_bad.write_text("---\ntype: observation\nstatus: weird\n---\n# Bad\n", encoding="utf-8")
    lint_blocked = run("repair", "--mapping", str(edge_map), "--apply", bundle=ev)
    record_e = next((ev / ".history/sb-repair").glob("*/job.md"))
    state_after_lint = re.findall(r"^- state: (\w+)$", record_e.read_text(encoding="utf-8"), re.M)
    note_bad.unlink()
    switched_owner = owner.read_bytes()
    backup_owner = record_e.parent / "backup/concepts/owner.md"
    owner.write_bytes(backup_owner.read_bytes())  # Someone restored the page after the interrupted run.
    restored = run("repair", "--mapping", str(edge_map), "--apply", bundle=ev)
    restored_kept = owner.read_bytes() == backup_owner.read_bytes()
    state_restored = re.findall(r"^- state: (\w+)$", record_e.read_text(encoding="utf-8"), re.M)
    owner.write_bytes(switched_owner)
    completed = run("repair", "--mapping", str(edge_map), "--apply", bundle=ev)
    state_completed = re.findall(r"^- state: (\w+)$", record_e.read_text(encoding="utf-8"), re.M)
    owner_text = owner.read_text(encoding="utf-8")
    twin_e = next(p for p in (ev / "sources" / day).glob("e-*.md"))
    edge_out = "".join(r.stdout + r.stderr for r in (redirected, lint_blocked, completed))
    # Interruption while publishing a twin leaves only a hidden temporary file; the run resumes.
    record_text = record_e.read_text(encoding="utf-8")
    twin_bytes_e = twin_e.read_bytes()
    backup_e = record_e.parent / "backup"
    for stored in backup_e.rglob("*"):
        if stored.is_file():
            (ev / stored.relative_to(backup_e)).write_bytes(stored.read_bytes())
    twin_e.unlink()
    (twin_e.parent / f".{twin_e.name}.999.tmp").write_bytes(twin_bytes_e[:20])
    record_e.write_text(record_text.replace("- state: complete", "- state: started"), encoding="utf-8")
    restarted = run("repair", "--mapping", str(edge_map), "--apply", bundle=ev)
    restart_ok = (restarted.returncode == 0 and twin_e.read_bytes() == twin_bytes_e
                  and owner.read_text(encoding="utf-8") == owner_text)
    (twin_e.parent / f".{twin_e.name}.999.tmp").unlink()
    # A damaged twin hides nothing, supersedes nothing and is reported to the owner.
    twin_e.write_bytes(twin_bytes_e.replace(b"Text e.", b"Text E."))
    damaged_search = run("search", "Text", "--all", bundle=ev)
    damaged_doctor = run("doctor", bundle=ev)
    damaged_graph = run("graph", "impact", str(twin_e.relative_to(ev)), bundle=ev)
    assert run("index", bundle=ev).returncode == 0
    damaged_nav = (ev / "sources" / day / "index.md").read_text(encoding="utf-8")
    twin_e.write_bytes(twin_bytes_e)
    assert run("verify", str(twin_e.relative_to(ev)), "--by", "agent:check", bundle=ev).returncode == 0
    nolog = root / "repair-nolog"
    (nolog / "docs").mkdir(parents=True)
    nv = nolog / "knowledge"
    assert run("init", bundle=nv).returncode == 0
    (nolog / "docs/n.txt").write_text("original n", encoding="utf-8")
    assert run("capture", "N", "--source", (nolog / "docs/n.txt").as_uri(), "--body-file", "-", bundle=nv,
               body="## Part\n\nText n.").returncode == 0
    (nv / "log.md").unlink()
    template = root / "nolog-map.jsonl"
    assert run("repair", "--write-mapping", str(template), bundle=nv).returncode == 0
    nolog_map = mapping("nolog-ok.jsonl", lambda e: {**e, "source_id": "doc-n", "confirmed": True})
    nolog_applied = run("repair", "--mapping", str(nolog_map), "--apply", bundle=nv)
    nolog_log = (nv / "log.md").read_text(encoding="utf-8") if (nv / "log.md").is_file() else ""
    nolog_after = snapshot(nv)
    nolog_again = run("repair", "--mapping", str(nolog_map), "--apply", bundle=nv)
    nolog_unchanged = snapshot(nv) == nolog_after
    # Interrupted after creating the log: the same job resumes instead of seeing a changed plan.
    nolog_record = next((nv / ".history/sb-repair").glob("*/job.md"))
    nolog_record.write_text(nolog_record.read_text(encoding="utf-8").replace("- state: complete", "- state: started"),
                            encoding="utf-8")
    nolog_log_bytes = (nv / "log.md").read_bytes()
    nolog_resumed = run("repair", "--mapping", str(nolog_map), "--apply", bundle=nv)
    nolog_ok = (nolog_resumed.returncode == 0 and (nv / "log.md").read_bytes() == nolog_log_bytes
                and "- state: complete" in nolog_record.read_text(encoding="utf-8")
                and nolog_applied.returncode == 0 and nolog_log.startswith("# Update Log\n")
                and nolog_log.count("**Repair**") == 1 and nolog_again.returncode == 0
                and "nothing to do" in nolog_again.stdout and nolog_unchanged)
    verified_twin_hidden = legacy_e.name + ")" not in (run("index", bundle=ev) and
                                                       (ev / "sources" / day / "index.md").read_text(encoding="utf-8"))
    return {
        "repair previews change nothing and write an exclusive private template": (
            doctor_before.returncode == 1 and "index" in doctor_before.stdout and "repair" in doctor_before.stdout
            and dry.returncode == 0 and unconfirmed.returncode == 0 and confirmed_dry.returncode == 0
            and preview_unchanged and confirmed_unchanged and written.returncode == 0
            and sorted(re.findall(r"^ +cited by (.+)$", dry.stdout, re.M))
            == sorted(p.relative_to(vault).as_posix() for p in switched if p != log)
            and sorted(e["address"] for e in lines) == ["repo:docs/a.txt", "repo:docs/b.txt", "repo:docs/c.txt"]
            and all(e["source_id"] == "" and e["confirmed"] is False for e in lines)
            and all(r.returncode != 0 for r in refused) and not (vault / "map.jsonl").exists()
            and apply_only.returncode != 0 and str(repo / "docs") not in out and "file:" not in out),
        "repair writes byte-exact twins and switches every confirmed citation": (
            applied.returncode == 0 and len(twin_fields) == 3
            and all(path.read_bytes() == legacy_bytes[n] for n, path in legacy.items())
            and all(text_part(twins[n]) == text_part(legacy[n]) for n in "abc")
            and all(twin_fields[n]["content_sha256"] == old_fields[n]["content_sha256"]
                    and twin_fields[n]["original_sha256"] == old_fields[n]["original_sha256"]
                    and twin_fields[n]["capture_scope"] == old_fields[n]["capture_scope"]
                    and twin_fields[n]["source_id"] == f"doc-{n}" for n in "abc")
            and twin_fields["a"].get("origin_projects") == "proj-x"
            and f"(../sources/{day}/doc-a-2.md#rule-a)" in page_a
            and f"`[quoted](../sources/{day}/doc-a.md)`" in page_a
            and all("file:" not in p.read_text(encoding="utf-8") for p in switched)
            and not any(".history" in p.read_text(encoding="utf-8") for p in twins.values())
            and backups == sorted([*(p.relative_to(vault).as_posix() for p in switched)])
            and log.read_text(encoding="utf-8").count("**Repair**") == 1),
        "repeated repair writes nothing and doctor no longer asks for migration": (
            again.returncode == 0 and second_unchanged and "nothing to do" in again.stdout
            and doctor_after.returncode == 0 and "repair" not in doctor_after.stdout
            and "legacy" not in doctor_after.stdout),
        "replaced legacy captures leave navigation and default search but stay local with --all": (
            bool(hits(search, vault)) and all("-2.md" in h or "2001" not in h and "doc-c.md" in h
                                       for h in hits(search, vault) if h.startswith("sources/"))
            and f"sources/{day}/doc-a.md" not in hits(search, vault)
            and f"sources/{day}/doc-a.md" in hits(search_all, vault)
            and not any(f"/{day}/doc-a.md#" in h for h in hits(passages, vault))
            and "2001-01-01" not in sources_index and "doc-c.md" not in private_index
            and "# 2001-01-01" in private_index and "doc-a.md)" not in day_index and "doc-a-2.md" in day_index),
        "graph impact runs from twin to legacy capture and lint reports remaining legacy citations": (
            impact_twin.returncode == 0 and "concepts/page-a.md" in impact_twin.stdout
            and "0 file(s)" in impact_legacy.stdout and lint_clean.returncode == 0
            and "0 uncited capture(s)" in lint_clean.stdout
            and f"superseded evidence: concepts/page-four.md cites sources/{day}/doc-a.md; "
                f"current is sources/{day}/doc-a-2.md" in lint_left.stdout),
        "a team checkout without private files indexes and finds the same knowledge": (
            shared.returncode == 0 and share_untouched and leaked.returncode == 1
            and clone_index.returncode == 0 and clone_lint.returncode == 0 and clone_status == ""
            and hits(clone_search, clone_vault) == hits(search, vault)),
        "repair keeps each version's evidence and needs an owner choice for a bare local source": (
            unresolved.returncode == 1 and unresolved_unchanged and "assign the version" in unresolved.stdout
            and contradicting.returncode == 1 and "contradicts the version this file links" in contradicting.stdout
            and duplicate.returncode == 1 and "contradictory version assignments" in duplicate.stdout
            and contra_unchanged
            and multi_template["citations"] == [{"file": loose, "version": ""}]
            and multi_applied.returncode == 0 and f"(../sources/{day}/doc-3.md#clause-1)" in uses
            and f"sources/{day}/doc-4.md" in loose_text and "doc-3.md" not in loose_text
            and v1.is_file() and v2.is_file() and _capture_fields(t2)["source_id"] == "doc"
            and "(doc-3.md)" in t2.read_text(encoding="utf-8").rsplit("## Previous capture", 1)[1]
            and f"superseded evidence: concepts/uses-v1.md cites sources/{day}/doc-3.md; "
                f"current is sources/{day}/doc-4.md" in multi_lint.stdout
            and "concepts/uses-v1.md" in multi_impact.stdout and "-supersedes->" in multi_impact.stdout),
        "an interrupted repair resumes without duplicates and stops on foreign edits": (
            doctor_interrupted.returncode == 1 and "interrupted repair" in doctor_interrupted.stdout
            and resumed.returncode == 0 and resumed_same and partial.returncode == 0 and partial_same
            and len(list((mv / "sources").rglob("doc*.md"))) == 4
            and foreign.returncode == 1 and "changed by someone else" in foreign.stdout
            and (mv / edited[0]).read_bytes() == foreign_bytes and backups_kept
            and (mv / "log.md").read_text(encoding="utf-8").count("**Repair**") == 1),
        "repair keeps owner metadata, code spans and quoted values while switching real sources": (
            completed.returncode == 0 and state_completed == ["complete"]
            and f'owner_block: |\n  - {{ resource: "{uri_e}" }}\n' in owner_text
            and f'sources:\n  - {{ resource: "sources/{day}/{twin_e.name}" }}\n' in owner_text
            and f'owner_note: "{uri_e}"' in owner_text and f'title_note: "{long_title}"' in owner_text
            and "status: stable" in owner_text and "verified" not in owner_text and "agent:x" not in owner_text
            and f'source: "sources/{day}/{twin_e.name}"' in owner_text
            and f"Real [E]({twin_e.name})".replace(twin_e.name, f"../sources/{day}/{twin_e.name}") in owner_text
            and f"code `<{uri_e}>` and `[q](<{uri_e}>)`" in owner_text and f"```text\n<{uri_e}>\n```" in owner_text),
        "repair refuses symlinked write paths, completes only after lint and prints no values": (
            redirected.returncode != 0 and no_redirect and lint_blocked.returncode == 1
            and state_after_lint == ["switched"] and "[knowflake] lint:" in lint_blocked.stdout
            and restored.returncode == 1 and restored_kept and state_restored == ["switched"]
            and "changed by someone else" in restored.stdout
            and "weird" not in edge_out and str(edge) not in edge_out and "file:" not in edge_out),
        "a twin interrupted while publishing is rewritten whole on the next run": restart_ok,
        "repair creates a missing log once and then writes nothing": nolog_ok,
        "a damaged repair pair is reported and neither hides nor supersedes the legacy capture": (
            damaged_doctor.returncode == 1 and "no longer matches" in damaged_doctor.stdout
            and legacy_e.name in damaged_search.stdout.replace(str(ev), "")
            and legacy_e.relative_to(ev).as_posix() not in damaged_graph.stdout
            and f"({legacy_e.name})" in damaged_nav and verified_twin_hidden),
        "repair blocks conflicts and invalid entries before any write and reuses exact twins": (
            all(r.returncode == 1 and "blocked; nothing was written" in r.stdout
                for r in (conflict, invalid, bad_id, stale)) and blocked_unchanged
            and "not an exact portable copy" in conflict.stdout
            and all(secret not in r.stdout + r.stderr for r in (invalid, bad_id))
            and "versions do not match" in stale.stdout
            and reused.returncode == 0 and len(list((xv / "sources").rglob("*.md"))) == captures_before
            and "open" in reused.stdout
            and f"sources/{day}/twin-a.md" in (xv / "concepts/mixed-a.md").read_text(encoding="utf-8")
            and f"superseded evidence: concepts/mixed-a.md cites {portable_a}; current is sources/{day}/twin-a-2.md"
                in mixed_lint.stdout),
    }


def share_checks(root: Path) -> dict[str, bool]:
    """Spec 0006 C1: lint --share reads the Git index and blocks local or private material."""
    repo = root / "share-repo"
    vault = repo / "knowledge"
    marker = "SHAREmarker42"  # Stands in for a private path segment that must never be printed.

    def run(*args: str, body: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([*CLI, "--vault", str(vault), *args],
                              input=body, text=True, capture_output=True)

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

    def blockers(result: subprocess.CompletedProcess) -> list[str]:
        return [line.strip() for line in result.stdout.splitlines() if line.strip().startswith("blocker:")]

    (repo / "docs").mkdir(parents=True)
    (repo / "docs/rules.pdf").write_bytes(b"%PDF rules")
    assert run("init").returncode == 0
    outside_git = run("lint", "--share")
    git("init", "-q")
    git("config", "user.email", "t@example.org")
    git("config", "user.name", "t")
    assert run("capture", "Regeln", "--source-id", "regeln", "--source", "repo:docs/rules.pdf",
               "--body-file", "-", body="## Regel\n\nYF.\n").returncode == 0
    capture = next((vault / "sources").glob("*/regeln.md")).relative_to(vault).as_posix()
    assert run("page", "reference", "Werke", "--body-file", "-", "--related", capture,
               "--stale-after", "2000-01-01", body=f"YF ([Regeln](../{capture}#regel)).").returncode == 0
    (repo / ".gitignore").write_text("knowledge/index.db\nknowledge/.sb.lock\nknowledge/personal/\n",
                                     encoding="utf-8")
    git("add", ".gitignore", "docs", "knowledge")
    clean = run("lint", "--share")
    checks = {
        "lint --share needs a Git repository": (
            outside_git.returncode != 0 and "Git repository" in outside_git.stderr),
        "a clean candidate with a tracked repo: original passes; an expired page is a hint": (
            clean.returncode == 0 and not blockers(clean)
            and "hint: references/werke.md — expired stale_after" in clean.stdout),
    }

    # A tracked index, personal files (a personal database too) and an archive, despite the ignore rules.
    (vault / "personal" / f"{marker}.md").write_text("---\ntype: observation\n---\n# P\n\nprivat\n",
                                                     encoding="utf-8")
    (vault / "personal" / f"{marker}.sqlite").write_bytes(b"SQLite")
    (vault / "_raw" / "copy.pdf").write_bytes(b"%PDF")
    git("add", "-f", "knowledge/index.db", f"knowledge/personal/{marker}.md", f"knowledge/personal/{marker}.sqlite",
        "knowledge/_raw/copy.pdf")
    tracked = run("lint", "--share")
    checks["tracked index and personal files block despite ignore rules; archives are hints"] = (
        tracked.returncode == 1 and "blocker: index.db — tracked local database" in tracked.stdout
        and "2 tracked personal/ file(s); names withheld" in tracked.stdout and "hint: _raw/copy.pdf" in tracked.stdout)
    git("rm", "-q", "--cached", "knowledge/index.db", f"knowledge/personal/{marker}.md",
        f"knowledge/personal/{marker}.sqlite", "knowledge/_raw/copy.pdf")

    # A file: URI in staged log or history text blocks too; an archive stays a hint otherwise.
    history = vault / ".history" / "old.txt"
    history.parent.mkdir(exist_ok=True)
    history.write_text(f"Old page with [x](file:///Users/{marker}/x.pdf)\n", encoding="utf-8")
    log = vault / "log.md"
    log_before = log.read_text(encoding="utf-8")
    log.write_text(log_before + f"* **Source capture**: `sources/x.md` from file:///home/{marker}/x.pdf\n",
                   encoding="utf-8")
    git("add", "-f", "knowledge/.history/old.txt", "knowledge/log.md")
    leaked = run("lint", "--share")
    git("rm", "-q", "--cached", "knowledge/.history/old.txt")
    log.write_text(log_before, encoding="utf-8")
    git("add", "knowledge/log.md")
    checks["local URIs in staged log and history text block sharing"] = (
        "blocker: .history/old.txt — reference to a local" in leaked.stdout
        and "blocker: log.md — reference to a local" in leaked.stdout)

    # Images, autolinks and absolute metadata paths are local references; a bundle-root link is not.
    probes = {
        "image.md": f"See ![d](file:///Users/{marker}/d.png).",
        "emptyimage.md": f"See ![](/Users/{marker}/p.png).",  # An empty label is still an image.
        "autolink.md": f"See <file:///Users/{marker}/d.png>.",
        "absolute.md": "Text.",
        "rootlink.md": "Back to [home](../) and [index](/index.md).",
        "imageout.md": "See ![d](../../docs/rules.pdf).",  # An image is a link too.
    }
    for name, body in probes.items():
        meta = f"source_uri: /data/{marker}/report.pdf\n" if name == "absolute.md" else ""
        (vault / "notes" / name).parent.mkdir(exist_ok=True)
        (vault / "notes" / name).write_text(f"---\ntype: observation\n{meta}---\n# P\n\n{body}\n", encoding="utf-8")
        git("add", f"knowledge/notes/{name}")
    forms = run("lint", "--share")
    for name in probes:
        git("rm", "-q", "--cached", f"knowledge/notes/{name}")
    checks["images, autolinks and absolute metadata paths block; bundle-root links pass"] = (
        all(f"blocker: notes/{n} — reference to a local" in forms.stdout
            for n in ("image.md", "emptyimage.md", "autolink.md", "absolute.md"))
        and "blocker: notes/imageout.md — link leaves the bundle" in forms.stdout
        and "notes/rootlink.md" not in forms.stdout and marker not in forms.stdout + forms.stderr)

    # The repo: original must be tracked; a plain page link to the same file never counts.
    git("rm", "-q", "--cached", "docs/rules.pdf")
    local_only = run("lint", "--share")
    git("add", "docs/rules.pdf")
    plain = vault / "notes/plain.md"
    plain.parent.mkdir(exist_ok=True)
    plain.write_text("---\ntype: observation\n---\n# Plain\n\nSee [rules](../../docs/rules.pdf).\n", encoding="utf-8")
    git("add", "knowledge/notes/plain.md")
    page_link = run("lint", "--share")
    git("rm", "-q", "--cached", "knowledge/notes/plain.md")
    # An ordinary page sourced from repo: and a capture of a repo: database are refused too.
    assert run("page", "concept", "Repo Quelle", "--body-file", "-", "--source", "repo:docs/rules.pdf",
               body="Aus der Regel.").returncode == 0
    (repo / "other").mkdir()
    (repo / "other/index.db").write_bytes(b"SQLite")
    assert run("capture", "Fremde DB", "--source-id", "fremde-db", "--source", "repo:other/index.db",
               "--body-file", "-", body="db").returncode == 0
    db_capture = next((vault / "sources").glob("*/fremde-db.md")).relative_to(vault).as_posix()
    git("add", "-f", "knowledge/concepts/repo-quelle.md", f"knowledge/{db_capture}", "other/index.db")
    repo_cases = run("lint", "--share")
    git("rm", "-q", "--cached", "knowledge/concepts/repo-quelle.md", f"knowledge/{db_capture}", "other/index.db")
    # A generated sources/ index linking an unstaged capture is checked like any other file.
    day_index = next((vault / "sources").glob("*/index.md")).relative_to(vault).as_posix()
    git("rm", "-q", "--cached", f"knowledge/{capture}")
    omitted = run("lint", "--share")
    git("add", f"knowledge/{capture}")
    # The exception covers exactly one generated Original bullet with the declared target.
    capture_file = vault / capture
    generated_text = capture_file.read_text(encoding="utf-8")
    bullet = next(line for line in generated_text.splitlines() if line.startswith("- [docs/rules.pdf]"))
    tampered = {}
    for case, text in (("retargeted", generated_text.replace(bullet, "- [docs/rules.pdf](../../index.md)")),
                       ("duplicated", generated_text.replace(bullet, f"{bullet}\n{bullet}"))):
        capture_file.write_text(text, encoding="utf-8")
        git("add", f"knowledge/{capture}")
        tampered[case] = run("lint", "--share")
    capture_file.write_text(generated_text, encoding="utf-8")
    git("add", f"knowledge/{capture}")
    restored_clean = run("lint", "--share")
    # Supported: --archive-original adds a second bullet to the preserved copy in _raw/ (a hint).
    (repo / "docs/manual.pdf").write_bytes(b"%PDF manual")
    (repo / "docs/rules#v1.pdf").write_bytes(b"%PDF v1")
    assert run("capture", "Handbuch", "--source-id", "handbuch", "--source", "repo:docs/manual.pdf",
               "--original", str(repo / "docs/manual.pdf"), "--archive-original", "--body-file", "-",
               body="manual").returncode == 0
    assert run("capture", "Raute", "--source-id", "raute", "--source", "repo:docs/rules#v1.pdf",
               "--body-file", "-", body="v1").returncode == 0
    archived = next((vault / "sources").glob("*/handbuch.md")).relative_to(vault).as_posix()
    hashed = next((vault / "sources").glob("*/raute.md"))
    git("add", "-f", "docs", f"knowledge/{archived}", f"knowledge/{hashed.relative_to(vault).as_posix()}",
        "knowledge/_raw")
    with_archive = run("lint", "--share")
    # A literal `#` turns the rest into a fragment: never the exact declared file.
    hashed_text = hashed.read_text(encoding="utf-8")
    hashed.write_text(hashed_text.replace("rules%23v1.pdf)", "rules#v1.pdf)"), encoding="utf-8")
    git("add", f"knowledge/{hashed.relative_to(vault).as_posix()}")
    literal_hash = run("lint", "--share")
    hashed.write_text(hashed_text, encoding="utf-8")
    git("add", f"knowledge/{hashed.relative_to(vault).as_posix()}")
    checks["only the generated original link may reach a tracked repo: file"] = (
        "rules%23v1.pdf)" in hashed_text
        and f"blocker: {capture} — the Original section's first link is not exactly" in tampered["retargeted"].stdout
        and f"blocker: {capture} — link leaves the bundle" in tampered["duplicated"].stdout
        and restored_clean.returncode == 0 and not blockers(with_archive)
        and "hint: _raw/" in with_archive.stdout
        and f"blocker: {hashed.relative_to(vault).as_posix()} — the Original section's first link" in literal_hash.stdout and
        f"blocker: {capture} — declared repo: original is missing" in local_only.stdout
        and page_link.returncode == 1 and "blocker: notes/plain.md — link leaves the bundle" in page_link.stdout
        and "blocker: concepts/repo-quelle.md — link leaves the bundle" in repo_cases.stdout
        and f"blocker: {db_capture} — declared repo: original is a database" in repo_cases.stdout
        and f"blocker: {day_index} — link target is not in the publication candidate" in omitted.stdout)

    # The Git index decides whether a bundle is staged, not the working tree's marker files.
    for marker_file in ("index.md", "schema.md"):
        (vault / marker_file).rename(vault / f"{marker_file}.away")
    markers_gone = run("lint", "--share")
    for marker_file in ("index.md", "schema.md"):
        (vault / f"{marker_file}.away").rename(vault / marker_file)
    checks["lint --share does not depend on working-tree bundle markers"] = (
        markers_gone.returncode == 0 and "blocker:" not in markers_gone.stdout)

    # Only the Git index decides: a staged file:// reference blocks although the working copy is clean,
    # and a clean staged note passes although the working copy is dirty.
    note = vault / "notes/local.md"
    note.write_text(f"---\ntype: observation\nsource: \"file:///Users/{marker}/x.pdf\"\n---\n# Local\n\nText.\n",
                    encoding="utf-8")
    git("add", "knowledge/notes/local.md")
    note.write_text("---\ntype: observation\n---\n# Local\n\nText.\n", encoding="utf-8")
    staged_dirty = run("lint", "--share")
    git("add", "knowledge/notes/local.md")
    note.write_text(f"---\ntype: observation\n---\n# Local\n\nSee [x](file:///home/{marker}/x.pdf).\n",
                    encoding="utf-8")
    staged_clean = run("lint", "--share")
    checks["lint --share judges the Git index, not the working tree, and never prints values"] = (
        "blocker: notes/local.md — reference to a local file:// or user path" in staged_dirty.stdout
        and staged_clean.returncode == 0 and not blockers(staged_clean)
        and all(marker not in r.stdout + r.stderr for r in (tracked, staged_dirty, staged_clean)))
    return checks


def graph_checks(root: Path) -> dict[str, bool]:
    """Spec 0006 B3: impact follows evidence, dependencies and older versions, never navigation."""
    vault = root / "graph"

    def run(*args: str, body: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([*CLI, "--vault", str(vault), *args],
                              input=body, text=True, capture_output=True)

    def targets(result: subprocess.CompletedProcess) -> dict[str, str]:
        lines = result.stdout.splitlines()[1:]
        return {lines[i]: lines[i + 1].strip() for i in range(0, len(lines) - 1, 2)}

    assert run("init").returncode == 0
    for text in ("## Regel\n\nYF = Bad Neustadt.\n", "## Regel\n\nYF = Bad Neustadt ab 1998.\n"):
        assert run("capture", "Vorschrift", "--source", "https://example.org/v", "--body-file", "-",
                   body=text).returncode == 0
    v1 = next((vault / "sources").glob("*/vorschrift.md")).relative_to(vault).as_posix()
    v2 = next((vault / "sources").glob("*/vorschrift-2.md")).relative_to(vault).as_posix()

    def page(kind: str, title: str, body: str, related: str) -> None:
        made = run("page", kind, title, "--body-file", "-", "--related", related, body=body)
        assert made.returncode == 0, made.stderr

    page("reference", "Werke", f"YF ([Vorschrift](../{v1}#regel)).", v1)
    page("playbook", "Abfrage", "Nutze die Werke.\n\n## Relations\n\n- depends_on: [Werke](../references/werke.md)",
         "references/werke.md")
    page("concept", "Verwandt", "Siehe auch.\n\n## Relations\n\n- related_to: [Werke](../references/werke.md)\n"
         "- applies_to: [Vorschrift](../" + v1 + "#regel)", "references/werke.md")
    page("concept", "Nur Related", "Lesenswert.", "references/werke.md")
    page("concept", "Neu", f"YF ab 1998 ([Vorschrift](../{v2}#regel)).", v2)
    page("concept", "Gegenregel", f"YF gilt nicht ([Vorschrift](../{v2}#regel)).\n\n## Relations\n\n"
         "- contradicts: [Werke](../references/werke.md)", v2)
    page("concept", "Ableitung", f"Abgeleitet.\n\n## Relations\n\n- derived_from: [Vorschrift](../{v1}#regel)\n"
         "- contradicts: [Neu](neu.md)", v1)
    # A cycle: Abfrage and Kreis depend on each other.
    page("concept", "Kreis", "Kreis.\n\n## Relations\n\n- depends_on: [Abfrage](../playbooks/abfrage.md)",
         "playbooks/abfrage.md")
    abfrage = vault / "playbooks/abfrage.md"
    revised = run("page", "playbook", "Abfrage", "--body-file", "-", "--related", "references/werke.md",
                  "--expect-sha256", file_sha256(abfrage), "--reason", "Kreis",
                  body="Nutze die Werke.\n\n## Relations\n\n- depends_on: [Werke](../references/werke.md)\n"
                       "- depends_on: [Kreis](../concepts/kreis.md)")
    # Expected sets and paths are worked by hand from spec 0006 B3, not taken from output.
    from_v1 = run("graph", "impact", v1)
    from_v2 = run("graph", "impact", v2)
    expected_v1 = {
        "references/werke.md": f"{v1} <-cites- references/werke.md",
        "playbooks/abfrage.md": f"{v1} <-cites- references/werke.md <-depends_on- playbooks/abfrage.md",
        "concepts/kreis.md": f"{v1} <-cites- references/werke.md <-depends_on- playbooks/abfrage.md "
                             "<-depends_on- concepts/kreis.md",
        "concepts/ableitung.md": f"{v1} <-derived_from- concepts/ableitung.md",
    }
    bad = run("page", "concept", "Kaputt", "--body-file", "-", "--related", v1,
              body="X.\n\n## Relations\n\n- blessed_by: [Werke](../references/werke.md)")
    private = run("page", "concept", "Privat", "--body-file", "-", "--related", v1,
                  body="X.\n\n## Relations\n\n- depends_on: [Notiz](../personal/notiz.md)")
    schema = run("page", "concept", "Schema-Ziel", "--body-file", "-", "--related", v1,
                 body="X.\n\n## Relations\n\n- depends_on: [Schema](../schema.md)")
    page_anchor = run("page", "concept", "Seitenanker", "--body-file", "-", "--related", v1,
                      body="X.\n\n## Relations\n\n- depends_on: [Werke](../references/werke.md#gibt-es-nicht)")
    page("concept", "Mit Prüfung", "Text.\n\n## Prüfung\n\nDetails.", v1)
    encoded = run("page", "concept", "Kodiert", "--body-file", "-", "--related", v1,
                  body="X.\n\n## Relations\n\n- depends_on: [Prüfung](mit-prufung.md#pr%C3%BCfung)")
    conflicts = run("graph", "contradictions")
    checks = {
        "impact follows evidence and dependencies, not navigation, and ends on a cycle": (
            revised.returncode == 0 and from_v1.returncode == 0 and targets(from_v1) == expected_v1),
        "impact of a newer version reaches users of the older one, never the reverse": (
            targets(from_v2).get("references/werke.md") == f"{v2} -supersedes-> {v1} <-cites- references/werke.md"
            and "concepts/neu.md" in targets(from_v2) and "concepts/neu.md" not in targets(from_v1)
            and v1 not in targets(from_v2)),
        "relations refuse unknown types and targets the graph would drop": (
            bad.returncode != 0 and "invalid relation" in bad.stderr and private.returncode != 0
            and schema.returncode != 0 and page_anchor.returncode != 0 and "is missing" in page_anchor.stderr
            and encoded.returncode == 0
            and not any((vault / "concepts" / name).exists()
                        for name in ("kaputt.md", "privat.md", "schema-ziel.md", "seitenanker.md"))),
        "a declared contradiction shows both sides with their evidence": (
            "concepts/gegenregel.md contradicts references/werke.md" in conflicts.stdout
            and f"concepts/gegenregel.md rests on: {v2}#regel" in conflicts.stdout
            and f"references/werke.md rests on: {v1}#regel" in conflicts.stdout
            and f"concepts/ableitung.md rests on: {v1}#regel" in conflicts.stdout),
    }
    # A hand-written bad relation is a lint defect; graph answers do not need index.db.
    (vault / "concepts/verwandt.md").write_text((vault / "concepts/verwandt.md").read_text(encoding="utf-8")
                                                .replace("related_to:", "loves:"), encoding="utf-8")
    lint = run("lint")
    db_path(vault).unlink()
    without_index = run("graph", "impact", v1)
    checks["lint reports a bad relation; graph answers need no index.db"] = (
        lint.returncode == 1 and "1 invalid relation(s)" in lint.stdout
        and targets(without_index) == expected_v1)
    (vault / "concepts/verwandt.md").write_text((vault / "concepts/verwandt.md").read_text(encoding="utf-8")
                                                .replace("loves:", "related_to:"), encoding="utf-8")

    # A superseded note's generated footer is history, whichever section it follows.
    # Successor titles may hold brackets; the CLI writes them verbatim into the footer.
    for title, tail in (("Alt Quellen", "## Sources"), ("Alt Relationen", "## Relations")):
        body = ("Alte Aussage.\n\n## Relations\n\n- depends_on: [Werke](../../references/werke.md)"
                if tail == "## Relations" else "Alte Aussage.")
        flags = ("--source", f"{v1}") if tail == "## Sources" else ()
        made = run("add", title, "--body-file", "-", *flags, body=body)
        assert made.returncode == 0, made.stderr
        old = next(vault.glob(f"notes/*/{slugify(title)}.md")).relative_to(vault).as_posix()
        assert run("add", title + " [v2]", "-b", "Neue Aussage.", "--supersedes", old).returncode == 0
    footer_lint = run("lint")
    new_note = next(vault.glob("notes/*/alt-quellen-v2.md")).relative_to(vault).as_posix()
    old_note = next(vault.glob("notes/*/alt-quellen.md")).relative_to(vault).as_posix()
    old_relations = next(vault.glob("notes/*/alt-relationen.md")).relative_to(vault).as_posix()
    new_relations = next(vault.glob("notes/*/alt-relationen-v2.md")).relative_to(vault).as_posix()
    checks["a generated Superseded-by footer is neither evidence nor a malformed relation"] = (
        "0 invalid relation(s)" in footer_lint.stdout
        and old_note not in targets(run("graph", "impact", new_note))
        and new_note in run("graph", "neighbors", old_note).stdout.split("superseded by:", 1)[-1]
        and new_relations in run("graph", "neighbors", old_relations).stdout.split("superseded by:", 1)[-1])
    return checks


def citation_checks(root: Path) -> dict[str, bool]:
    """Spec 0006 B1: evidence anchors bind a claim to one heading of one capture version."""
    vault = root / "anchors"

    def run(*args: str, body: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([*CLI, "--vault", str(vault), *args],
                              input=body, text=True, capture_output=True)

    assert run("init").returncode == 0
    v1_text = ("## Tabelle 2: Werkskennungen\n\nYF = Bad Neustadt.\n\n## Prüfung:  Maß_A-1!\n\nRegel v1.\n\n"
               "~~~md\n## Nur im Code\n~~~\n\n## Hinweis\n\nErster.\n\n## Hinweis\n\nZweiter.\n")
    assert run("capture", "Rules", "--source", "https://example.org/rules", "--body-file", "-",
               body=v1_text).returncode == 0
    v1 = next((vault / "sources").glob("*/rules.md")).relative_to(vault).as_posix()
    link = f"../{v1}"
    # Expected anchors follow the written rule, worked by hand: "Prüfung:  Maß_A-1!" -> "prüfung--maß_a-1".
    good = run("page", "reference", "Werke", "--body-file", "-", "--related", v1,
               body=f"YF steht für Bad Neustadt ([Rules, Tabelle 2]({link}#tabelle-2-werkskennungen)).\n\n"
                    f"Die Regel ([Rules]({link}#prüfung--maß_a-1)) gilt.")
    refused = {name: run("page", "reference", name, "--body-file", "-", "--related", v1,
                         body=f"Claim ([Rules]({link}#{anchor})).")
               for name, anchor in (("Missing", "tabelle-3"), ("Duplicate", "hinweis"),
                                    ("Code", "nur-im-code"), ("Generated", "original"), ("Empty", ""))}
    note_refused = run("add", "Bad note", "-b", f"See [Rules](../../{v1}#tabelle-3).")
    page = vault / "references/werke.md"
    checks = {
        "evidence anchors resolve to one heading of the captured text": (
            good.returncode == 0 and all(r.returncode != 0 and "evidence anchor" in r.stderr for r in refused.values())
            and "is missing" in refused["Missing"].stderr and "occurs 2 times" in refused["Duplicate"].stderr
            and note_refused.returncode != 0 and not any((vault / "notes").rglob("bad-note.md"))
            and not any((vault / "references" / f"{n.lower()}.md").exists() for n in refused)),
    }

    # v2 of the source: the v1 anchor still binds to v1; lint shows the newer version.
    assert run("capture", "Rules", "--source", "https://example.org/rules", "--body-file", "-",
               body=v1_text.replace("Regel v1.", "Regel v2.")).returncode == 0
    v2 = next((vault / "sources").glob("*/rules-2.md")).relative_to(vault).as_posix()
    after_v2 = run("lint")
    checks["a v1 anchor stays valid after v2 and lint shows the newer version"] = (
        "0 invalid evidence anchor(s)" in after_v2.stdout and "Regel v1." in (vault / v1).read_text(encoding="utf-8")
        and f"superseded evidence: references/werke.md cites {v1}; current is {v2}" in after_v2.stdout)

    # Dropping one anchor while the page still links the capture is a removal of evidence.
    before = page.read_bytes()
    dropped = run("page", "reference", "Werke", "--body-file", "-", "--related", v1,
                  "--expect-sha256", file_sha256(page), "--reason", "Shorter",
                  body=f"YF steht für Bad Neustadt ([Rules, Tabelle 2]({link}#tabelle-2-werkskennungen)).")
    allowed = run("page", "reference", "Werke", "--body-file", "-", "--related", v1, "--drop-evidence",
                  "--expect-sha256", file_sha256(page), "--reason", "Shorter",
                  body=f"YF steht für Bad Neustadt ([Rules, Tabelle 2]({link}#tabelle-2-werkskennungen)).")
    checks["removing an evidence anchor needs --drop-evidence"] = (
        dropped.returncode != 0 and f"{v1}#prüfung--maß_a-1" in dropped.stderr and allowed.returncode == 0
        and before != page.read_bytes())

    # A hand edit that breaks an anchor is a structural lint defect; a link without fragment stays valid.
    page.write_text(page.read_text(encoding="utf-8").replace("#tabelle-2-werkskennungen", "#tabelle-9")
                    + f"\nPlain [Rules]({link}).\n", encoding="utf-8")
    broken = run("lint")
    checks["lint reports a broken evidence anchor, not a plain capture link"] = (
        broken.returncode == 1 and "1 invalid evidence anchor(s)" in broken.stdout
        and "invalid evidence anchor: references/werke.md" in broken.stdout and "#tabelle-9" in broken.stdout)
    return checks


def retract_check() -> bool:
    """A value planted in six text places and one binary is removed, never echoed, dry run untouched."""
    with tempfile.TemporaryDirectory() as td:
        vault = Path(td) / "vault"
        value = "s3cr3t-t0ken-XYZ"

        def run(*args: str, stdin: str = "") -> subprocess.CompletedProcess:
            return subprocess.run([*CLI, "--vault", str(vault), *args],
                                  input=stdin, text=True, capture_output=True)

        def fingerprints() -> dict[str, str]:
            return {str(p.relative_to(vault)): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in vault.rglob("*") if p.is_file() and p.name != ".sb.lock"}

        assert run("init").returncode == 0
        captured = run("capture", "Leaky", "--source", "https://example.org/leak", "--body-file", "-",
                       stdin=f"line with {value}\n")
        leak = next((vault / "sources").glob("*/leaky.md")).relative_to(vault).as_posix()
        page = run("page", "concept", "Claim", "--body-file", "-", "--related", leak,
                   stdin=f"Key [{value}](../{leak}).")
        revised = run("page", "concept", "Claim", "--body-file", "-", "--related", leak,
                      "--expect-sha256", file_sha256(vault / "concepts/claim.md"), "--reason", f"rotate {value}",
                      stdin=f"Rotated key {value}.")
        noted = run("add", "Todo", "-b", f"replace {value}")
        (vault / "personal/private.md").write_text(f"---\ntype: observation\n---\n# Private\n\npw {value}\n",
                                                     encoding="utf-8")
        (vault / "_raw/blob.bin").write_bytes(b"\x00\xff" + value.encode() + b"\x00")
        assert run("index").returncode == 0
        assert all(r.returncode == 0 for r in (captured, page, revised, noted))
        texts = [leak, "concepts/claim.md", "log.md", "notes/" + dt.date.today().isoformat() + "/todo.md",
                 "personal/private.md"]
        texts += [str(p.relative_to(vault)) for p in (vault / ".history").rglob("*.txt")]
        before = fingerprints()

        dry = run("retract", stdin=value + "\n")  # the trailing line ending of a pipe is not part of the value
        leaked = value in dry.stdout or value in dry.stderr
        listed = all(path in dry.stdout for path in texts) and "_raw/blob.bin" in dry.stdout
        dry_ok = (dry.returncode == 0 and not leaked and listed and "6 text file(s), 1 binary file(s)" in dry.stdout
                  and "nothing changed" in dry.stdout and "index.db will be rebuilt" in dry.stdout
                  and fingerprints() == before)

        applied = run("retract", "--apply", stdin=value)
        rewritten = all("[RETRACTED]" in (vault / path).read_text(encoding="utf-8")
                        and value not in (vault / path).read_text(encoding="utf-8") for path in texts)
        log = (vault / "log.md").read_text(encoding="utf-8")
        found = run("search", "s3cr3t")
        binary_kept = fingerprints()["_raw/blob.bin"] == before["_raw/blob.bin"]
        apply_ok = (applied.returncode == 1 and rewritten and value not in applied.stdout + applied.stderr
                    and "p.md" not in found.stdout and "leaky" not in found.stdout
                    and "**Retraction**:" in log and value not in log and binary_kept)

        (vault / "_raw/blob.bin").unlink()
        final = run("retract", "--apply", stdin=value)
        settled = fingerprints()
        again = run("retract", "--apply", stdin=value)
        final_ok = (final.returncode == 0 and "0 text file(s)" in final.stdout
                    and again.returncode == 0 and fingerprints() == settled
                    and (vault / "log.md").read_text(encoding="utf-8").count("**Retraction**:") == 1)
        empty = run("retract", stdin="")
        padded = run("retract", stdin="  abc  ")
        positional = run("retract", "abc")
        refused = (empty.returncode != 0 and padded.returncode != 0 and positional.returncode != 0
                  and "nonempty" in empty.stderr + padded.stderr)
        return dry_ok and apply_ok and final_ok and refused


def recall_checks() -> dict[str, bool]:
    """Audit round 2: natural-language recall, owned index directories and lint exits."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        vault = root / "vault"

        def run(*args: str, body: str = "", cwd: Path | None = None) -> subprocess.CompletedProcess:
            return subprocess.run([*CLI, "--vault", str(vault), *args],
                                  input=body, text=True, capture_output=True, cwd=cwd)

        checks: dict[str, bool] = {}
        assert run("init").returncode == 0
        assert run("add", "UV workspace gotcha", "-b",
                   "uv sync ignores workspace members. C++ and node.js notes. See api-v2.").returncode == 0
        queries = ("uv-sync", "C++", "node.js", "api-v2", "what does uv sync do?",
                   "how do I configure uv workspace members", "UV (sync)")
        results = [run("search", query) for query in queries]
        checks["search accepts natural-language terms"] = all(
            result.returncode == 0 and "uv-workspace-gotcha.md" in result.stdout for result in results)
        expert = run("search", "workspace NOT members")
        checks["search keeps explicit FTS5 syntax with --fts"] = (
            run("search", "--fts", "uv AND workspace").returncode == 0
            and run("search", "--fts", "uv-sync").returncode != 0 and expert.returncode == 0)
        note = next(vault.glob("notes/*/uv-workspace-gotcha.md"))
        cases = root / "cases.jsonl"
        cases.write_text(json.dumps({"q": "what does uv sync do?",
                                     "gold": [note.relative_to(vault).as_posix()]}) + "\n")
        checks["eval ranks natural-language questions like search"] = "MRR@10=1.000" in run("eval", str(cases)).stdout

        # Hand edits are pointed out instead of looking like missing knowledge.
        manual = vault / "notes" / "manual.md"
        manual.write_text("---\ntype: observation\n---\n# Manual\n\nmanualtokenxyz\n", encoding="utf-8")
        stale = run("search", "manualtokenxyz")
        checks["search hints at an index older than the Markdown"] = (
            stale.returncode != 0 and "older than" in stale.stdout
            and "rg -i -F --glob '!**/personal/**' -- manualtokenxyz" in stale.stdout)

        # Paths printed by search are accepted where a bundle path is expected.
        printed = run("search", "workspace").stdout.splitlines()[0]
        relative_to_cwd = os.path.relpath(printed, root)
        follow = subprocess.run([*CLI, "--vault", "vault", "add", "Follow-up", "-b", "More.",
                                 "--related", relative_to_cwd], text=True, capture_output=True, cwd=root)
        checks["--related accepts the path search printed"] = follow.returncode == 0

        # Personal notes stay out of default recall and out of generated navigation.
        personal = vault / "personal"
        (personal / "sub").mkdir(parents=True, exist_ok=True)
        owner_index = "# My own index\n\nOwner text.\n"
        (personal / "index.md").write_text(owner_index, encoding="utf-8")
        (personal / "diary.md").write_text("# Diary\n\nprivatetoken [[Owner link]]\n", encoding="utf-8")
        (personal / "sub" / "log.md").write_text("# Training log\n\nlogtoken\n", encoding="utf-8")
        plugin = vault / ".obsidian" / "plugins" / "x"
        plugin.mkdir(parents=True)
        (plugin / "README.md").write_text("# Plugin\n\nplugintoken\n", encoding="utf-8")
        assert run("index").returncode == 0
        default = run("search", "privatetoken")
        requested = run("search", "--personal", "privatetoken")
        checks["personal notes need --personal in search"] = (
            default.returncode != 0 and "diary.md" not in default.stdout
            and requested.returncode == 0 and "diary.md" in requested.stdout
            and run("search", "--personal", "logtoken").returncode == 0)
        checks["index never writes into personal/ or dot-directories"] = (
            (personal / "index.md").read_text(encoding="utf-8") == owner_index
            and not (personal / "sub" / "index.md").exists()
            and not any((vault / ".obsidian").rglob("index.md"))
            and run("search", "plugintoken", "--all").returncode != 0)

        # Lint fails on structural defects and flags invalid lifecycle values.
        clean = run("lint")
        bad = vault / "notes" / "bad.md"
        bad.write_text("---\ntype: observation\nstatus: depricated\nstale_after: next week\n---\n"
                       "# Bad\n\nSee [`code`](missing-code.md).\n", encoding="utf-8")
        broken = run("lint")
        checks["lint exits non-zero on structural defects"] = (
            clean.returncode == 0 and broken.returncode != 0
            and "invalid status: notes/bad.md" in broken.stdout
            and "invalid stale_after: notes/bad.md" in broken.stdout
            and "missing-code.md" in broken.stdout)
        bad.unlink()
        # Quoted links inside a capture describe the source, not the wiki.
        assert run("capture", "Paper", "--source", "https://example.org/p", "--body-file", "-",
                   body="Quoted: see [Appendix](appendix.md) and [[Main Page]].").returncode == 0
        assert run("index").returncode == 0
        checks["lint ignores links quoted inside captures and personal notes"] = run("lint").returncode == 0
        # A deleted note leaves a broken link only inside a generated index; --fix repairs it fully.
        gone = next(vault.glob("notes/*/follow-up.md"))
        gone.unlink()
        fixed = run("lint", "--fix")
        checks["lint --fix exits by what remains after the rebuild"] = (
            fixed.returncode == 0 and "rechecking" in fixed.stdout and run("lint").returncode == 0)
        wikilink_add = run("add", "Wiki", "-b", "See [[Evidence]].")
        wikilink_page = run("page", "concept", "Wiki page", "--body-file", "-", "--related",
                            note.relative_to(vault).as_posix(), body="See [[Evidence]].")
        code_label = run("add", "Code label", "-b", "See [`x.md`](missing-x.md).")
        checks["writers reject wikilinks and broken code-label links"] = (
            wikilink_add.returncode != 0 and wikilink_page.returncode != 0 and code_label.returncode != 0)
        checks.update(passage_checks(root))
        return checks


def passage_checks(root: Path) -> dict[str, bool]:
    """Spec 0006 B2: search --passages returns the heading section, with a narrow partial-word fallback."""
    vault = root / "passages"

    def run(*args: str, body: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([*CLI, "--vault", str(vault), *args],
                              input=body, text=True, capture_output=True)

    def hits(result: subprocess.CompletedProcess) -> list[str]:
        return [line.split("/passages/", 1)[1] for line in result.stdout.splitlines() if "/passages/" in line]

    assert run("init").returncode == 0
    manual = ("## Bremse\n\nDie Bremse wirkt auf die Welle.\n\n## Bremsenhaltemoment\n\n"
              "Das Bremsenhaltemoment beträgt 12 Nm.\n\n## Prüfmerkmal\n\nE0257 ist das Prüfmerkmal.\n\n"
              "## Hinweis\n\nEins.\n\n## Hinweis\n\nZwei.\n\n## Norm\n\nSiehe 102-IN-38.\n\n"
              "## Unterpunkt\n\nE0257.1 ist ein anderes Merkmal.\n")
    trigram = has_trigram(sqlite3.connect(":memory:"))
    assert run("capture", "Handbuch", "--source", "https://example.org/handbuch", "--body-file", "-",
               "--scope", "full", body=manual).returncode == 0
    capture = next((vault / "sources").glob("*/handbuch.md")).relative_to(vault).as_posix()
    assert run("page", "concept", "Stückliste", "--body-file", "-", "--related", capture,
               "--alias", "bill of materials", "--alias", "BOM-7",
               body="Die Stückliste nennt alle Teile.").returncode == 0
    partial = run("search", "Haltemoment", "--passages")
    mixed = run("search", "Bremse Haltemoment", "--passages")
    similar = run("search", "E0258", "--passages")
    exact = run("search", "E0257", "--passages")
    alias = run("search", "bill of materials", "--passages")
    duplicate = run("search", "Zwei", "--passages")
    other_separator = run("search", "102_IN_38", "--passages")
    same_separator = run("search", "102-IN-38", "--passages")
    two_codes = run("search", "E0257 102-IN-38", "--passages")
    word_and_code = run("search", "Bremse E0257", "--passages")
    alias_code = run("search", "BOM-7", "--passages")
    # Reviewer's case, in its own bundle: Norm A repeats the other spelling of the code, Norm B
    # holds the searched spelling once. The literal match must rank first and be highlighted.
    norm_vault = root / "norm-ranking"
    norm_run = [*CLI, "--vault", str(norm_vault)]
    assert subprocess.run([*norm_run, "init"], capture_output=True).returncode == 0
    assert subprocess.run([*norm_run, "capture", "Normen", "--source", "https://example.org/normen",
                           "--body-file", "-"], input="## Norm A\n\n102-IN-38 102-IN-38\n\n"
                          "## Norm B\n\n102_IN_38 999-IN-99\n", text=True, capture_output=True).returncode == 0
    mixed_code = subprocess.run([*norm_run, "search", "Norm 102_IN_38", "--passages", "-n", "1"],
                                text=True, capture_output=True)
    mixed_first = [line for line in mixed_code.stdout.splitlines() if "/norm-ranking/" in line]
    # Without the trigram tokenizer (SQLite < 3.34) a partial word is simply not found.
    checks = {
        "search --passages finds a compound word by its part, marked as partial": (
            partial.returncode == 0 and hits(partial) == [f"{capture}#bremsenhaltemoment"]
            and "partial word" in partial.stdout) if trigram else (
            not hits(partial) and "fallback unavailable" in partial.stdout),
        "regular passage matches come before partial-word matches, without duplicates": (
            hits(mixed) == [f"{capture}#bremse", f"{capture}#bremsenhaltemoment"][:2 if trigram else 1]),
        "codes stay exact in passage search, separators included": (
            similar.returncode != 0 and not hits(similar) and hits(exact) == [f"{capture}#prüfmerkmal"]
            and not hits(other_separator) and hits(same_separator) == [f"{capture}#norm"]),
        "each term matches independently; codes match in aliases too": (
            len(mixed_first) == 1 and mixed_first[0].endswith("#norm-b") and ">>102_IN_38<<" in mixed_code.stdout
            and sorted(hits(two_codes)) == sorted([f"{capture}#prüfmerkmal", f"{capture}#norm"])
            and sorted(hits(word_and_code)) == sorted([f"{capture}#bremse", f"{capture}#prüfmerkmal"])
            and hits(alias_code) == ["concepts/stuckliste.md#stückliste"]),
        "an alias leads to the explaining page, a duplicate heading is not citable": (
            hits(alias) == ["concepts/stuckliste.md"] or any(
                h.startswith("concepts/stuckliste.md") for h in hits(alias))) and (
            "no unique anchor; not citable" in duplicate.stdout),
    }

    # Without trigram the index has no fallback table: exact matches still work, with one notice.
    con = sqlite3.connect(db_path(vault))
    con.execute("DROP TABLE IF EXISTS passages_trigram")
    con.commit()
    con.close()
    degraded = run("search", "Bremse Haltemoment", "--passages")
    checks["without trigram, passage search stays exact and says so once"] = (
        hits(degraded) == [f"{capture}#bremse"] and degraded.stdout.count("fallback unavailable") == 1)

    # A file removed after indexing (checkout, rename) is reported, not shown and not a crash;
    # the limit applies to what remains. The removed file ranks first: "Bremse" three times.
    assert run("capture", "Entfernt", "--source", "https://example.org/weg", "--body-file", "-",
               body="## Bremse Bremse\n\nBremse Bremse Bremse.\n").returncode == 0
    removed = next((vault / "sources").glob("*/entfernt.md"))
    ranked_first = hits(run("search", "Bremse", "--passages", "-n", "1"))
    removed.unlink()
    after_removal = run("search", "Bremse", "--passages", "-n", "1")
    checks["a passage of a removed file is reported as stale, not shown"] = (
        bool(ranked_first) and "entfernt.md" in ranked_first[0]
        and after_removal.returncode == 0 and "no longer exist" in after_removal.stdout
        and "authorized `index` run" in after_removal.stdout
        and len(hits(after_removal)) == 1 and "entfernt.md" not in hits(after_removal)[0])

    # An index from before passages existed asks for an authorized rebuild.
    con = sqlite3.connect(db_path(vault))
    con.execute("DROP TABLE passages")
    con.commit()
    con.close()
    old = run("search", "Bremse", "--passages")
    page_search = run("search", "Bremse")
    lint = run("lint")
    checks["an index without passages asks for an authorized index run"] = (
        old.returncode != 0 and "older layout" in old.stderr and page_search.returncode != 0
        and "FTS drift" in lint.stdout and "authorized `index` run" in lint.stdout
        and run("index").returncode == 0
        and hits(run("search", "Bremse", "--passages"))[:1] == [f"{capture}#bremse"])

    # A captured document with its own `## Original` and a long dash line indexes quickly.
    hostile = "## Original\n\n" + "- " * 4000 + "x\n\nweiterer Text\n"
    try:  # capture already indexes, so the timeout guards the import itself.
        quick = all(subprocess.run([*CLI, "--vault", str(vault), *args],
                                   input=body, text=True, capture_output=True, timeout=30).returncode == 0
                    for args, body in ((("capture", "Feindlich", "--source", "https://example.org/f",
                                         "--body-file", "-"), hostile), (("index",), "")))
    except subprocess.TimeoutExpired:
        quick = False
    checks["capture-tail parsing stays fast on hostile captured text"] = quick
    return checks


def cmd_selftest() -> int:
    with tempfile.TemporaryDirectory() as td:
        vault = Path(td) / "vault"
        rc0 = cmd_init(vault)
        rc1 = cmd_add(vault, _ns(title="UV Workspace Gotcha", type="failure", tags="python, uv",
                                 origin_project=["featherbi", "featherbi"],
                                 status="stable", supersedes=None, source=[],
                                 body="uv sync ignores workspace members without an explicit source. Fix: set tool.uv.sources."))
        old = next(vault.glob("notes/*/uv-workspace*"))
        rc2 = cmd_add(vault, _ns(title="UV Workspace Final", type="decision", tags="python, uv",
                                 status="stable",
                                 supersedes=str(old.relative_to(vault)), source=[],
                                 body="Final solution: tool.uv.sources + workspace members."))
        rc3 = cmd_idea(vault, "Marimo batch reporting as the default", _ns(tags="", supersedes=None, source=[], origin_project=["featherbi"]))
        rc3b = cmd_add(vault, _ns(title="Marimo Batch Reporting Copy", type="insight", tags="",
                                  status="stable", supersedes=None, source=[],
                                  body="Marimo batch reporting as the default"))
        rc4 = cmd_add(vault, _ns(title="UV Duplicate", type="failure", tags="python",
                                 status="stable", supersedes=None, source=["https://docs.astral.sh/uv/"],
                                 body="uv sync ignores workspace members without an explicit source. Fix: set tool.uv.sources."))
        manual_broken_link = vault / "notes" / "manual-broken-link.md"
        manual_broken_link.write_text(
            "---\ntype: observation\n---\n# Manual Broken Link\n\nSee [Documentation](not-there.md).\n",
            encoding="utf-8",
        )
        final_note = next(vault.glob("notes/*/uv-workspace-final*"))
        rc2v = cmd_verify(vault, str(final_note.relative_to(vault)), "human:test")
        block_note = vault / "notes" / "block-verified.md"
        block_note.write_text(
            "---\ntype: observation\nverified:\n  - by: human:old\n"
            "    at: 2026-01-01T00:00:00Z\n---\n# Block Verified\nBody\n",
            encoding="utf-8",
        )
        rc2vb = cmd_verify(vault, str(block_note.relative_to(vault)), "human:new")
        rc_t = cmd_add(vault, _ns(title="Custom Type Test", type="profile", tags="",
                                  status="stable", supersedes=None, source=[],
                                  body="Free-form OKF type."))
        long_body = "Plain prose should wrap into readable Markdown paragraphs. " * 4
        rc_format = cmd_add(vault, _ns(title="Formatted Plain Body", type="observation", tags="",
                                       status="stable", supersedes=None,
                                       source=[], related=[], body=long_body))
        formatted_note = next(vault.glob("notes/*/formatted-plain-body*"))
        formatted_body = parse_note(formatted_note, vault)["body"]
        body_file = Path(td) / "body.md"
        body_file.write_text("## Context\n\n- first item\n- second item\n\n"
                             "```python\nprint('ok')\n```\n", encoding="utf-8")
        body_file_proc = subprocess.run(
            [*CLI, "--vault", str(vault),
             "add", "Body File Markdown", "--body-file", str(body_file),
             "--related", str(old.relative_to(vault))],
            capture_output=True, text=True,
        )
        body_file_note = next(vault.glob("notes/*/body-file-markdown*"), None)
        stdin_proc = subprocess.run(
            [*CLI, "--vault", str(vault),
             "add", "Stdin Body Markdown", "--body-file", "-",
             "--related", str(old.relative_to(vault))],
            input="A stdin body with enough words to verify Markdown input.\n",
            capture_output=True, text=True,
        )
        stdin_note = next(vault.glob("notes/*/stdin-body-markdown*"), None)
        bad_fence_proc = subprocess.run(
            [*CLI, "--vault", str(vault),
             "add", "Malformed Fence", "--body-file", "-"],
            input="## Unclosed\n\n```python\nprint('broken')\n",
            capture_output=True, text=True,
        )
        bad_link_proc = subprocess.run(
            [*CLI, "--vault", str(vault),
             "add", "Broken Markdown Link", "-b", "See [missing](missing-note.md)."],
            capture_output=True, text=True,
        )
        idea_vault = Path(td) / "idea-vault"
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(idea_vault)
        idea_link_proc = subprocess.run(
            [*CLI, "--vault", str(idea_vault),
             "idea", "Capture [draft link](later.md)"],
            capture_output=True, text=True,
        )
        bad_source_proc = subprocess.run(
            [*CLI, "--vault", str(vault),
             "add", "Missing Local Source", "--source", "file://personal/missing.md", "-b", "Claim."],
            capture_output=True, text=True,
        )
        graph_vault = Path(td) / "graph-vault"
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(graph_vault)
        (graph_vault / "index.md").write_text(
            "# Human index\n\nKeep root curation.\n\n```html\n"
            "<!-- sb:index:start -->\nPreserve quoted markers.\n<!-- sb:index:end -->\n````\n\n"
            "[Missing curated target](curated-missing.md)\n",
            encoding="utf-8",
        )
        nested = graph_vault / "topics" / "research"
        nested.mkdir(parents=True)
        (nested / "index.md").write_text("# Research notes\n\nKeep folder curation.\n", encoding="utf-8")
        nested_note = nested / "deep note.md"
        nested_note.write_text("---\ntype: reference\n---\n# Deep Note\n\nNested index token.\n", encoding="utf-8")
        node_a = graph_vault / "notes" / "node-a.md"
        node_b = graph_vault / "notes" / "node-b.md"
        node_a.write_text("---\ntype: observation\n---\n# Node A\n\nSee [Node B](node-b.md).\n", encoding="utf-8")
        node_b.write_text(
            "---\ntype: observation\n---\n# Node B\n\n```md\n[Not a real link](not-real.md)\n```\n",
            encoding="utf-8",
        )
        broken_note = graph_vault / "notes" / "broken.md"
        broken_note.write_text("---\ntype: observation\n---\n# Broken\n\n[Missing](missing.md)\n", encoding="utf-8")
        wiki_note = graph_vault / "notes" / "wiki-syntax.md"
        wiki_note.write_text("---\ntype: observation\n---\n# Wiki Syntax\n\n[[Node A]]\n", encoding="utf-8")
        personal = graph_vault / "personal" / "handwritten.md"
        personal.parent.mkdir(parents=True, exist_ok=True)
        personal.write_text("# Handwritten\n\nquartzsource personal-only term.\n", encoding="utf-8")
        personal_original = personal.read_bytes()
        ingest_proc = subprocess.run(
            [*CLI, "--vault", str(graph_vault),
             "add", "Ingested Personal Source", "--source", "file://personal/handwritten.md",
             "--related", "notes/node-a.md", "-b", "A durable fact distilled from the handwritten source."],
            capture_output=True, text=True,
        )
        ingested_note = next(graph_vault.glob("notes/*/ingested-personal-source*"), None)
        untyped_concept = graph_vault / "notes" / "untyped.md"
        untyped_concept.write_text("# Untyped concept\n\nThis still needs OKF type metadata.\n", encoding="utf-8")
        index_output_buf = io.StringIO()
        with contextlib.redirect_stdout(index_output_buf):
            rc_graph_index = cmd_index(graph_vault)
        index_report = index_output_buf.getvalue()
        root_index = graph_vault / "index.md"
        notes_index = graph_vault / "notes" / "index.md"
        topics_index = graph_vault / "topics" / "index.md"
        personal_index = graph_vault / "personal" / "index.md"
        nested_index = nested / "index.md"
        first_index = root_index.read_text(encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_index(graph_vault)
        repeated_index = root_index.read_text(encoding="utf-8")
        node_b.write_text(node_b.read_text(encoding="utf-8") + "\nManual edit that must make FTS stale.\n", encoding="utf-8")
        root_index.write_text(repeated_index.replace("notes/index.md", "notes/missing-index.md", 1), encoding="utf-8")
        lint_buf = io.StringIO()
        with contextlib.redirect_stdout(lint_buf):
            rc_graph_lint = cmd_lint(graph_vault, fix=False)
        drift_report = lint_buf.getvalue()
        original_broken_note = broken_note.read_bytes()
        original_node_b = node_b.read_bytes()
        fix_buf = io.StringIO()
        with contextlib.redirect_stdout(fix_buf):
            rc_graph_fix = cmd_lint(graph_vault, fix=True)
        fix_report = fix_buf.getvalue()
        orphan_buf = io.StringIO()
        with contextlib.redirect_stdout(orphan_buf):
            rc_graph_orphans = cmd_orphans(graph_vault)
        graph_search_buf = io.StringIO()
        with contextlib.redirect_stdout(graph_search_buf):
            rc_personal_search = cmd_search(graph_vault, "quartzsource", 5, False, personal=True)
        graph_orphans = orphan_buf.getvalue()
        personal_search = graph_search_buf.getvalue()
        proc = subprocess.run(  # Regression: exercise idea through argparse, not injected namespaces.
            [*CLI, "--vault", str(vault),
             "idea", "Subprocess Idea Regression"],
            capture_output=True, text=True,
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc5 = cmd_search(vault, "workspace", 10, False)
            rc6 = cmd_search(vault, "workspace", 10, True)
            rc7 = cmd_lint(vault, fix=False)
            rc8 = cmd_orphans(vault)
            rc9 = cmd_dedup(vault, 0.75)
        out = buf.getvalue()
        init_entries = (vault / "log.md").read_text(encoding="utf-8").count("**Initialization**")
        with contextlib.redirect_stdout(io.StringIO()):
            rc0b = cmd_init(vault)
        init_entries_after = (vault / "log.md").read_text(encoding="utf-8").count("**Initialization**")
        wiki_vault = Path(td) / "wiki-vault"
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(wiki_vault)
        schema = wiki_vault / "schema.md"
        initial_schema = schema.read_text(encoding="utf-8") if schema.exists() else ""
        if schema.exists():
            schema.write_text(initial_schema + "\nOwner convention.\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(wiki_vault)
        source = wiki_vault / "personal" / "field-notes.md"
        source.write_text("# Field notes\n\nA measured claim.\n", encoding="utf-8")
        first_capture = subprocess.run(
            [*CLI, "--vault", str(wiki_vault),
             "capture", "Research agent study", "--source", "https://example.org/study",
             "--body-file", "-"], input="Measured: bounded tasks succeed.",
            capture_output=True, text=True,
        )
        capture_day = dt.date.today().isoformat()
        captured = wiki_vault / "sources" / capture_day / "research-agent-study.md"
        original_capture = captured.read_bytes() if captured.exists() else b""
        second_capture = subprocess.run(
            [*CLI, "--vault", str(wiki_vault),
             "capture", "Research agent counterstudy", "--source", "https://example.org/counterstudy",
             "--body-file", "-"], input="Contrary finding: bounded tasks often fail.",
            capture_output=True, text=True,
        )
        counterstudy = wiki_vault / "sources" / capture_day / "research-agent-counterstudy.md"
        captured_rel = captured.relative_to(wiki_vault).as_posix()
        counterstudy_rel = counterstudy.relative_to(wiki_vault).as_posix()
        original = Path(td) / "primary paper.md"
        original.write_bytes(b"# Original\n\nUnmodified source bytes.\n")
        original_capture_proc = subprocess.run(
            [*CLI, "--vault", str(wiki_vault),
             "capture", "Primary paper", "--source", original.as_uri(),
             "--original", str(original), "--archive-original", "--body-file", "-"],
            input="Extracted primary text.", capture_output=True, text=True,
        )
        copied_original = wiki_vault / "_raw" / f"{dt.date.today().isoformat()}-primary-paper" / original.name
        source_with_original = wiki_vault / "sources" / capture_day / "primary-paper.md"
        before_index = copied_original.read_bytes() if copied_original.exists() else b""
        protected_original = Path(td) / "protected-original.md"
        protected_original.write_bytes(b"A distinct incoming original for the collision test.")
        occupied_copy = wiki_vault / "_raw" / f"{dt.date.today().isoformat()}-protected-original" / protected_original.name
        occupied_copy.parent.mkdir(parents=True)
        occupied_copy.write_bytes(b"User-owned original bytes")
        protected_capture = subprocess.run(
            [*CLI, "--vault", str(wiki_vault),
             "capture", "Protected original", "--source", protected_original.as_uri(),
             "--original", str(protected_original), "--archive-original", "--body-file", "-"],
            input="Excerpt.", capture_output=True, text=True,
        )
        capture_vault = Path(td) / "capture-vault"
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(capture_vault)
        capture_original = Path(td) / "capture-original.txt"
        capture_original.write_bytes(b"original revision one")
        capture_url = "https://example.org/evidence"

        def capture_case(body: str, *, title: str = "Evidence", source: str = capture_url,
                         scope: str = "full", body_file: str = "-",
                         origin_project: str | None = None) -> subprocess.CompletedProcess:
            return subprocess.run(
                [*CLI, "--vault", str(capture_vault),
                 "capture", title, "--source", source, "--body-file", body_file,
                  "--original", str(capture_original), "--archive-original", "--scope", scope,
                  *(["--origin-project", origin_project] if origin_project is not None else [])],
                input=body if body_file == "-" else None, capture_output=True, text=True,
            )

        first_body = "first source text\n\n"
        captured_first = capture_case(first_body)
        capture_first_path = capture_vault / "sources" / capture_day / "evidence.md"
        capture_first_bytes = capture_first_path.read_bytes() if capture_first_path.exists() else b""
        capture_log_before = (capture_vault / "log.md").read_bytes()
        capture_index_before = (capture_vault / "index.db").stat().st_ino
        captured_repeat = capture_case(first_body, title="Another title")
        capture_repeat_unchanged = (
            (capture_vault / "log.md").read_bytes() == capture_log_before
            and (capture_vault / "index.db").stat().st_ino == capture_index_before
            and len([p for p in (capture_vault / "sources").rglob("*.md") if p.name not in RESERVED]) == 1
        )
        captured_changed = capture_case("second source text")
        capture_second_path = capture_vault / "sources" / capture_day / "evidence-2.md"
        captured_other_uri = capture_case(first_body, source="https://other.example/evidence")
        captured_excerpt = capture_case(first_body, scope="excerpt")
        capture_original.write_bytes(b"original revision two")
        captured_new_original = capture_case(first_body)
        captured_bad_body = capture_case("", body_file=str(Path(td) / "no-such-body.md"))
        capture_pages = [p for p in (capture_vault / "sources").rglob("*.md") if p.name not in RESERVED]
        reserved_capture = capture_case("Reserved capture filename.", title="Index",
                                        source="https://example.org/reserved-capture")
        reserved_capture_path = capture_vault / "sources" / capture_day / "index-2.md"
        origin_url = "https://example.org/project-evidence"
        origin_capture = capture_case("Project evidence.", title="Project evidence", source=origin_url,
                                      origin_project="featherbi")
        origin_path = capture_vault / "sources" / capture_day / "project-evidence.md"
        origin_verify_output = io.StringIO()
        with contextlib.redirect_stdout(origin_verify_output):
            origin_verify_rc = cmd_verify(
                capture_vault, str(origin_path.relative_to(capture_vault)), "human:test")
        origin_bytes = origin_path.read_bytes() if origin_path.exists() else b""
        origin_repeat = capture_case("Project evidence.", source=origin_url, origin_project="featherbi")
        origin_other = capture_case("Project evidence.", title="Project evidence", source=origin_url,
                                    origin_project="skills")
        origin_other_path = origin_path.with_stem(origin_path.stem + "-2")
        origin_invalid = capture_case("Project evidence.", source=origin_url, origin_project="/local/project")
        legacy_capture = capture_vault / "sources" / "legacy.md"
        legacy_capture.write_text("---\ntype: source\nstatus: draft\n---\n\n# Legacy\n\nOld capture.\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_index(capture_vault)
        index_con = sqlite3.connect(db_path(capture_vault))
        try:
            indexed_origin_status = index_con.execute(
                "SELECT status FROM notes WHERE path = ?", (origin_path.relative_to(capture_vault).as_posix(),)
            ).fetchone()[0]
            indexed_legacy_status = index_con.execute(
                "SELECT status FROM notes WHERE path = ?", (legacy_capture.relative_to(capture_vault).as_posix(),)
            ).fetchone()[0]
        finally:
            index_con.close()
        source_lint_output = io.StringIO()
        with contextlib.redirect_stdout(source_lint_output):
            cmd_lint(capture_vault, fix=False)
        legacy_capture_vault = Path(td) / "legacy-capture-vault"
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(legacy_capture_vault)
        legacy_flat_capture = legacy_capture_vault / "sources" / "2000-01-01-evidence.md"
        legacy_body = "Legacy source text."
        legacy_flat_capture.write_text(
            f'---\ntype: source\nstatus: draft\ncapture_scope: "excerpt"\n'
            f'source_uri: {json.dumps(capture_url)}\n'
            f'content_sha256: {hashlib.sha256(legacy_body.encode()).hexdigest()}\n'
            'original_sha256: ""\n---\n\n# Evidence\n\nLegacy source text.\n',
            encoding="utf-8",
        )
        legacy_flat_bytes = legacy_flat_capture.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_index(legacy_capture_vault)
        legacy_repeat = subprocess.run(
            [*CLI, "--vault", str(legacy_capture_vault),
             "capture", "Evidence", "--source", capture_url, "--body-file", "-"],
            input=legacy_body, capture_output=True, text=True,
        )
        legacy_revision = subprocess.run(
            [*CLI, "--vault", str(legacy_capture_vault),
             "capture", "Evidence", "--source", capture_url, "--body-file", "-"],
            input="Updated source text.", capture_output=True, text=True,
        )
        legacy_dated_capture = legacy_capture_vault / "sources" / capture_day / "evidence.md"
        eval_vault = Path(td) / "eval-vault"
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(eval_vault)
        alpha = eval_vault / "notes" / "alpha.md"
        beta = eval_vault / "notes" / "beta.md"
        retired = eval_vault / "notes" / "retired.md"
        alpha.write_text("---\ntype: reference\n---\n# Alpha\n\nfirsttoken cobalt cobalt cobalt cobalt cobalt.\n", encoding="utf-8")
        beta.write_text("---\ntype: reference\n---\n# Beta\n\ncobalt.\n", encoding="utf-8")
        retired.write_text("---\ntype: reference\nstatus: deprecated\n---\n# Retired\n\nretiredtoken.\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_index(eval_vault)
        eval_cases = Path(td) / "cases.jsonl"
        eval_cases.write_text("\n".join(json.dumps(case) for case in (
            {"q": "firsttoken", "gold": ["notes/alpha.md"]},
            {"q": "cobalt", "gold": ["notes/beta.md"]},
            {"q": "missingtoken", "gold": ["notes/alpha.md"]},
            {"q": "retiredtoken", "gold": ["notes/retired.md"]},
        )) + "\n", encoding="utf-8")
        eval_before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in
                       (alpha, beta, retired, eval_vault / "index.md", eval_vault / "log.md", eval_vault / "index.db")}
        eval_proc = subprocess.run(
            [*CLI, "--vault", str(eval_vault),
             "eval", str(eval_cases)], capture_output=True, text=True,
        )
        eval_search = subprocess.run(
            [*CLI, "--vault", str(eval_vault),
             "search", "cobalt", "-n", "10"], capture_output=True, text=True,
        )
        eval_unchanged = all((p.read_bytes(), p.stat().st_mtime_ns) == old for p, old in eval_before.items())
        bad_cases = Path(td) / "bad-cases.jsonl"
        bad_cases.write_text('{"q":"cobalt","gold":[]}\n', encoding="utf-8")
        eval_bad = subprocess.run(
            [*CLI, "--vault", str(eval_vault),
             "eval", str(bad_cases)], capture_output=True, text=True,
        )
        page_command = [*CLI, "--vault", str(wiki_vault),
                        "page", "concept", "Research agents"]
        page_create = subprocess.run(
            [*page_command, "--body-file", "-", "--source", "file://personal/field-notes.md",
             "--origin-project", "featherbi"],
            input="Research agents assist with bounded tasks [Source](../personal/field-notes.md).",
            capture_output=True, text=True,
        )
        page = wiki_vault / "concepts" / "research-agents.md"
        first_page = page.read_bytes() if page.exists() else b""
        # Owner-authored block lists must survive CLI revisions too.
        first_page = first_page.replace(b'origin_projects: ["featherbi"]', b'origin_projects:\n  - featherbi')
        if page.exists():
            page.write_bytes(first_page)
        digest = hashlib.sha256(first_page).hexdigest()
        page_unchanged = subprocess.run(
            [*page_command, "--body-file", "-", "--source", "file://personal/field-notes.md"],
            input="Another claim", capture_output=True, text=True,
        )
        page_wrong_digest = subprocess.run(
            [*page_command, "--body-file", "-", "--source", "file://personal/field-notes.md",
             "--expect-sha256", "0" * 64, "--reason", "New evidence"],
            input="Changed claim", capture_output=True, text=True,
        )
        unchanged_after_rejections = page.read_bytes() if page.exists() else b""
        page_bad_link = subprocess.run(
            [*CLI, "--vault", str(wiki_vault),
            "page", "topic", "Broken topic", "--body-file", "-", "--related", captured_rel],
            input="Claim [without evidence](../sources/absent.md).", capture_output=True, text=True,
        )
        page_update = subprocess.run(
            [*page_command, "--body-file", "-", "--source", "file://personal/field-notes.md",
             "--related", captured_rel, "--related", counterstudy_rel,
             "--expect-sha256", digest, "--reason", "New field evidence",
             "--origin-project", "skills", "--origin-project", "featherbi"],
            input=(f"One [study](../{captured_rel}) reports success; "
                   f"another [study](../{counterstudy_rel}) reports failures.\n\n"
                   "## Offen\n\nWhich conditions explain the difference?"),
            capture_output=True, text=True,
        )
        page_after = page.read_text(encoding="utf-8") if page.exists() else ""
        origin_page_revision = subprocess.run(
            [*page_command, "--body-file", "-", "--source", "file://personal/field-notes.md",
             "--related", captured_rel, "--related", counterstudy_rel,
             "--expect-sha256", hashlib.sha256(page_after.encode()).hexdigest(),
             "--reason", "Clarified wording without new origin"],
            input=(f"One [study](../{captured_rel}) reports success; "
                   f"another [study](../{counterstudy_rel}) reports failures under other conditions."),
            capture_output=True, text=True,
        )
        topic_create = subprocess.run(
            [*CLI, "--vault", str(wiki_vault),
             "page", "topic", "Research workflows", "--body-file", "-", "--related", "concepts/research-agents.md"],
            input="A workflow summarized from [research agents](../concepts/research-agents.md).",
            capture_output=True, text=True,
        )
        other_pages = []
        for kind, folder, title in (
            ("entity", "entities", "Research Lab"),
            ("reference", "references", "Model Pricing"),
            ("playbook", "playbooks", "Research Procedure"),
        ):
            result = subprocess.run(
                [*CLI, "--vault", str(wiki_vault),
                 "page", kind, title, "--body-file", "-", "--related", captured_rel],
                input=f"{title} documented in [source](../{captured_rel}).",
                capture_output=True, text=True,
            )
            other_pages.append((result.returncode, wiki_vault / folder / f"{slugify(title)}.md", kind))
        wiki_search_buf = io.StringIO()
        if topic_create.returncode == 0:
            with contextlib.redirect_stdout(wiki_search_buf):
                cmd_search(wiki_vault, "workflow", 5, False)
        wiki_lint_buf = io.StringIO()
        if topic_create.returncode == 0:
            with contextlib.redirect_stdout(wiki_lint_buf):
                cmd_lint(wiki_vault, fix=False)
        # Daily writers must coexist with legacy flat notes and older day folders.
        def add_note_fixture(target: Path, title: str, body: str, *, note_type: str = "observation",
                             supersedes: str | None = None) -> int:
            with contextlib.redirect_stdout(io.StringIO()):
                return cmd_add(target, _ns(
                    title=title, type=note_type, tags="", status="stable",
                    supersedes=supersedes, source=[], body=body))

        legacy = vault / "notes" / "2000-01-01-legacy.md"
        legacy_bytes = b"---\ntype: observation\n---\n# Legacy\n\nKeep this original note.\n"
        legacy.write_bytes(legacy_bytes)
        prior = vault / "notes" / "2000-01-01-prior.md"
        prior.write_text("---\ntype: observation\n---\n# Prior\n\nOriginal flat claim.\n", encoding="utf-8")
        prior_day = vault / "notes" / "2000-01-02" / "prior.md"
        prior_day.parent.mkdir(parents=True)
        prior_day.write_text("---\ntype: observation\n---\n# Prior day\n\nOriginal daily claim.\n", encoding="utf-8")
        daily_notes = vault / "notes" / dt.date.today().isoformat()
        rc_collision1 = add_note_fixture(vault, "Daily collision", "First observation.")
        collision = daily_notes / "daily-collision.md"
        collision_original = collision.read_bytes() if collision.exists() else b""
        rc_collision2 = add_note_fixture(vault, "Daily collision", "Second observation.")
        rc_legacy_replace = add_note_fixture(
            vault, "Flat replacement", "Current flat successor.",
            note_type="decision", supersedes=str(prior.relative_to(vault)))
        rc_day_replace = add_note_fixture(
            vault, "Daily replacement", "Current daily successor.",
            note_type="decision", supersedes=str(prior_day.relative_to(vault)))
        compatibility_lint = io.StringIO()
        with contextlib.redirect_stdout(compatibility_lint):
            cmd_lint(vault, fix=False)
        legacy_search = io.StringIO()
        with contextlib.redirect_stdout(legacy_search):
            rc_legacy_search = cmd_search(vault, "legacy", 5, False)
        reserved_notes_preserved = []
        for title in ("Index", "Log", "Schema"):
            reserved_vault = Path(td) / f"reserved-{title.lower()}"
            with contextlib.redirect_stdout(io.StringIO()):
                cmd_init(reserved_vault)
            add_note_fixture(reserved_vault, title, "Preserve this captured content.")
            reserved_note = reserved_vault / "notes" / dt.date.today().isoformat() / f"{title.lower()}-2.md"
            before = reserved_note.read_bytes() if reserved_note.exists() else b""
            add_note_fixture(reserved_vault, "Ordinary note", "A subsequent capture.")
            reserved_search = io.StringIO()
            with contextlib.redirect_stdout(reserved_search):
                rc_reserved_search = cmd_search(reserved_vault, title.lower(), 5, False)
            reserved_notes_preserved.append(
                bool(before) and reserved_note.read_bytes() == before
                and reserved_note in note_files(reserved_vault)
                and rc_reserved_search == 0 and str(reserved_note) in reserved_search.getvalue())
        date_only = parse_instant("2000-01-01")
        local_vault = Path(td) / "local-original-vault"
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(local_vault)
        local_document = Path(td) / "existing-document.txt"
        local_document.write_bytes(b"Existing local version one.")
        local_original_hash = file_sha256(local_document)
        local_capture = subprocess.run(
            [*CLI, "--vault", str(local_vault),
             "capture", "Local original", "--source", local_document.as_uri(),
             "--original", str(local_document), "--body-file", "-"],
            input="Source excerpt.", capture_output=True, text=True,
        )
        local_sources = [p for p in (local_vault / "sources").rglob("*.md") if p.name not in RESERVED]
        implicit_local_capture = subprocess.run(
            [*CLI, "--vault", str(local_vault),
             "capture", "Local file URI", "--source", local_document.as_uri(), "--body-file", "-"],
            input="Source excerpt.", capture_output=True, text=True,
        )
        missing_archive_original = subprocess.run(
            [*CLI, "--vault", str(local_vault),
             "capture", "Invalid archive", "--source", local_document.as_uri(),
             "--archive-original", "--body-file", "-"],
            input="Source excerpt.", capture_output=True, text=True,
        )
        implicit_local_source_count = len([p for p in (local_vault / "sources").rglob("*.md") if p.name not in RESERVED])
        local_first_bytes = local_sources[0].read_bytes() if local_sources else b""
        local_document.write_bytes(b"Existing local version two.")
        changed_local_capture = subprocess.run(
            [*CLI, "--vault", str(local_vault),
             "capture", "Local version update", "--source", local_document.as_uri(), "--body-file", "-"],
            input="Source excerpt.", capture_output=True, text=True,
        )
        changed_local_sources = [p for p in (local_vault / "sources").rglob("*.md") if p.name not in RESERVED]
        local_archive_files = [p for name in ("raw", "_raw") for p in (local_vault / name).rglob("*") if p.is_file()]
        archive_vault = Path(td) / "archive-exclusion-vault"
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(archive_vault)
        for archive_name in ("raw", "_raw"):
            archive_dir = archive_vault / archive_name
            archive_dir.mkdir(exist_ok=True)
            (archive_dir / "original.md").write_text("Unchanged original bytes.\n", encoding="utf-8")
        legacy_asset_vault = Path(td) / "legacy-original-vault"
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_init(legacy_asset_vault)
        legacy_asset_source = legacy_asset_vault / "sources" / "2000-01-01-legacy-asset.md"
        legacy_asset = legacy_asset_vault / "raw" / legacy_asset_source.stem / original.name
        legacy_asset.parent.mkdir(parents=True)
        legacy_asset.write_bytes(original.read_bytes())
        legacy_body = "Previously captured source text."
        legacy_asset_uri = "https://example.org/legacy-asset"
        legacy_asset_source.write_text(
            f'---\ntype: source\nstatus: draft\ncapture_scope: excerpt\nsource_uri: {json.dumps(legacy_asset_uri)}\n'
            f'content_sha256: {hashlib.sha256(legacy_body.encode()).hexdigest()}\noriginal_sha256: {file_sha256(original)}\n---\n'
            f'\n# Legacy asset\n\n{legacy_body}\n\n[Original](../raw/{legacy_asset_source.stem}/{urllib.parse.quote(original.name)})\n',
            encoding="utf-8",
        )
        legacy_asset_before = legacy_asset_source.read_bytes()
        reused_legacy_asset = subprocess.run(
            [*CLI, "--vault", str(legacy_asset_vault),
             "capture", "Legacy asset", "--source", legacy_asset_uri,
             "--original", str(original), "--archive-original", "--body-file", "-"],
            input=legacy_body, capture_output=True, text=True,
        )
        uv_dup = next(vault.glob("notes/*/uv-duplicate*"))
        custom_type = next(vault.glob("notes/*/custom-type-test*"))
        checks = {
            "provided original paths are hashed without copying by default": local_capture.returncode == 0
                and len(local_sources) == 1 and not local_archive_files
                and _capture_fields(local_sources[0]).get("original_sha256") == local_original_hash,
            "local file URIs preserve provenance without extra original flags": implicit_local_capture.returncode == 0
                and str(local_sources[0]) in implicit_local_capture.stdout
                and _capture_fields(local_sources[0]).get("original_uri") == local_document.resolve().as_uri()
                and implicit_local_source_count == 1,
            "local version changes create honest captures without archived copies": changed_local_capture.returncode == 0
                and len(changed_local_sources) == 2 and not local_archive_files
                and local_sources[0].read_bytes() == local_first_bytes
                and any(_capture_fields(p).get("original_sha256") == file_sha256(local_document) for p in changed_local_sources),
            "archiving requires an explicitly supplied original": missing_archive_original.returncode != 0
                and "--archive-original requires --original" in missing_archive_original.stderr,
            "recaptures reuse stored bytes across excerpts and source URIs":
                len([p for p in (capture_vault / "_raw").rglob("*") if p.is_file()]) == 2
                and len(capture_pages) == 5,
            "legacy raw originals and source links are reused without migration": reused_legacy_asset.returncode == 0
                and legacy_asset_source.read_bytes() == legacy_asset_before
                and legacy_asset.read_bytes() == original.read_bytes()
                and not any(p.is_file() for p in (legacy_asset_vault / "_raw").rglob("*")),
            "new and legacy original archives are excluded from knowledge indexes": not note_files(archive_vault)
                and archive_vault / "_raw" not in index_catalog(archive_vault)
                and archive_vault / "raw" not in index_catalog(archive_vault),
            "add and idea use day folders without dating their titles":
                old.parent == vault / "notes" / dt.date.today().isoformat()
                and old.name == "uv-workspace-gotcha.md"
                and parse_note(old, vault)["title"] == "UV Workspace Gotcha"
                and (vault / "notes" / dt.date.today().isoformat() / "marimo-batch-reporting-as-the-default.md").exists(),
            "daily note collisions preserve earlier bytes": rc_collision1 == 0 and rc_collision2 == 0
                and collision_original and collision.read_bytes() == collision_original
                and (daily_notes / "daily-collision-2.md").is_file(),
            "reserved daily filenames remain searchable captures": all(reserved_notes_preserved),
            "legacy flat notes remain unmigrated and searchable": legacy.read_bytes() == legacy_bytes
                and legacy in note_files(vault)
                and rc_legacy_search == 0 and str(legacy) in legacy_search.getvalue()
                and "2000-01-01-legacy.md" in (vault / "notes" / "index.md").read_text(encoding="utf-8"),
            "supersession links work across legacy and daily layouts": rc_legacy_replace == 0 and rc_day_replace == 0
                and parse_note(prior, vault)["status"] == "deprecated"
                and parse_note(prior_day, vault)["status"] == "deprecated"
                and ("Prior", "../2000-01-01-prior.md") in md_links((daily_notes / "flat-replacement.md").read_text(encoding="utf-8"))
                and ("Prior day", "../2000-01-02/prior.md") in md_links((daily_notes / "daily-replacement.md").read_text(encoding="utf-8"))
                and "1 broken links" in compatibility_lint.getvalue(),
            "day folders have navigable indexes": (daily_notes / "index.md").is_file()
                and f"{dt.date.today().isoformat()}/index.md" in (vault / "notes" / "index.md").read_text(encoding="utf-8"),
            "init prints a portable project hook": init_hook_check(Path(td)),
            "wiki schema and category directories": all((wiki_vault / name).is_dir() for name in
                ("_raw", "entities", "references", "playbooks"))
                and all(f"`{folder}/`" in initial_schema for folder in (
                    "_raw", "personal", "entities", "concepts", "references", "topics", "playbooks"))
                and schema.read_text(encoding="utf-8") == initial_schema + "\nOwner convention.\n"
                and "schema.md" in (wiki_vault / "index.md").read_text(encoding="utf-8")
                and schema not in note_files(wiki_vault),
            "capture preserves original outside FTS": original_capture_proc.returncode == 0
                and before_index == original.read_bytes()
                and copied_original.read_bytes() == before_index
                and urllib.parse.quote(copied_original.name) in source_with_original.read_text(encoding="utf-8")
                and not any(p.is_relative_to(wiki_vault / "_raw") for p in note_files(wiki_vault)),
            "capture never overwrites a raw original": protected_capture.returncode != 0
                and occupied_copy.read_bytes() == b"User-owned original bytes"
                and not (wiki_vault / "sources" / capture_day / "protected-original.md").exists(),
            "source capture is a distinct immutable input": first_capture.returncode == 0
                and second_capture.returncode == 0
                and b"type: \"source\"" in original_capture
                and b"Measured: bounded tasks succeed." in original_capture
                and captured.read_bytes() == original_capture,
            "capture is repeat-safe and retains honest source revisions": captured_first.returncode == 0
                and captured_repeat.returncode == 0 and captured_changed.returncode == 0
                and captured_other_uri.returncode == 0 and captured_excerpt.returncode == 0
                and captured_new_original.returncode == 0 and captured_bad_body.returncode != 0
                and capture_repeat_unchanged and len(capture_pages) == 5
                and str(capture_first_path) in captured_repeat.stdout
                and capture_first_path.read_bytes() == capture_first_bytes
                and b'capture_scope: "full"' in capture_first_bytes
                and hashlib.sha256(first_body.encode("utf-8")).hexdigest().encode() in capture_first_bytes
                and b"first source text\n\n\n\n## Original" in capture_first_bytes
                and b'capture_scope: "excerpt"' in b"".join(p.read_bytes() for p in capture_pages)
                and capture_second_path.exists()
                and any(target == capture_first_path.name for _, target in md_links(
                    capture_second_path.read_text(encoding="utf-8")))
                and (capture_vault / "_raw" / f"{capture_day}-{capture_first_path.stem}" / capture_original.name).read_bytes()
                    == b"original revision one"
                and parse_note(legacy_capture, capture_vault)["capture_scope"] == "unknown",
            "new captures use day folders and legacy flat captures remain linkable":
                captured.parent == wiki_vault / "sources" / capture_day
                and captured.name == "research-agent-study.md"
                and legacy_repeat.returncode == 0 and str(legacy_flat_capture) in legacy_repeat.stdout
                and legacy_flat_capture.read_bytes() == legacy_flat_bytes
                and legacy_revision.returncode == 0 and legacy_dated_capture.is_file()
                and legacy_flat_capture.read_bytes() == legacy_flat_bytes
                and ("Evidence", "../2000-01-01-evidence.md") in md_links(
                    legacy_dated_capture.read_text(encoding="utf-8")),
            "source capture names avoid reserved folder indexes": reserved_capture.returncode == 0
                and reserved_capture_path.is_file()
                and b"Reserved capture filename." in reserved_capture_path.read_bytes(),
            "eval measures real search ranking without writes": eval_proc.returncode == 0
                and eval_search.returncode == 0
                and [line for line in eval_search.stdout.splitlines() if line.startswith(str(eval_vault))]
                    == [str(alpha), str(beta)]
                and eval_unchanged and eval_proc.stdout.count("rank=1") == 1
                and eval_proc.stdout.count("rank=2") == 1
                and "hit@1=25.0%" in eval_proc.stdout
                and "hit@10=50.0%" in eval_proc.stdout
                and "MRR@10=0.375" in eval_proc.stdout,
            "eval rejects empty gold instead of scoring a miss": eval_bad.returncode != 0
                and "gold" in eval_bad.stderr,
            "wiki concept created with source": page_create.returncode == 0
                and b"type: \"concept\"" in first_page and b"status: draft" in first_page
                and b"field-notes.md" in first_page,
            "wiki update requires revision": page_unchanged.returncode != 0
                and page_wrong_digest.returncode != 0 and page_update.returncode == 0
                and unchanged_after_rejections == first_page,
            "invalid wiki link rejected before creation": page_bad_link.returncode != 0
                and not (wiki_vault / "topics" / "broken-topic.md").exists(),
            "wiki revision preserves old content": b"bounded tasks" in first_page
                and "## Offen" in page_after and counterstudy.name in page_after
                and "New field evidence" in (wiki_vault / "log.md").read_text(encoding="utf-8")
                and any(p.read_bytes() == first_page for p in (wiki_vault / ".history" / "concepts" / "research-agents").glob("*.txt")),
            "wiki topic navigable and searchable": topic_create.returncode == 0
                and (wiki_vault / "topics" / "research-workflows.md").exists()
                and (wiki_vault / "concepts" / "index.md").exists()
                and (wiki_vault / "sources" / "index.md").exists()
                and "topics/research-workflows.md" in wiki_search_buf.getvalue()
                and "0 broken links" in wiki_lint_buf.getvalue(),
            "additional page kinds": all(rc == 0 and path.exists()
                and parse_note(path, wiki_vault)["type"] == kind
                and f"{path.parent.name}/index.md" in (wiki_vault / "index.md").read_text(encoding="utf-8")
                for rc, path, kind in other_pages) and "0 broken links" in wiki_lint_buf.getvalue(),
            "non-Latin page slugs are distinct": slugify("知识") != slugify("研究")
                and slugify("知识") == slugify("知识"),
            "init ok": rc0 == 0 and rc0b == 0 and (vault / "index.md").exists(),
            "init idempotent": init_entries == init_entries_after,
            "project source captures retain immutable provenance": origin_capture.returncode == 0
                and origin_repeat.returncode == 0 and str(origin_path) in origin_repeat.stdout
                and origin_other.returncode == 0 and origin_path.read_bytes() == origin_bytes
                and _capture_fields(origin_path).get("origin_projects") == "featherbi"
                and origin_other_path.exists()
                and _capture_fields(origin_other_path).get("origin_projects") == "skills"
                and origin_path.name in origin_other_path.read_text(encoding="utf-8")
                and origin_invalid.returncode != 0 and "stable lowercase project ID" in origin_invalid.stderr,
            "source captures have no lifecycle status": origin_verify_rc == 0
                and "status" not in _capture_fields(origin_path)
                and "human:test" in parse_note(origin_path, capture_vault)["verified"]
                and parse_note(origin_path, capture_vault)["status"] == ""
                and parse_note(legacy_capture, capture_vault)["status"] == ""
                and indexed_origin_status == indexed_legacy_status == ""
                and "0 draft" in source_lint_output.getvalue(),
            "wiki revisions merge and retain project origins": page_create.returncode == 0
                and page_update.returncode == 0 and origin_page_revision.returncode == 0
                and 'origin_projects: ["featherbi", "skills"]' in page_after
                and _capture_fields(page).get("origin_projects") == "featherbi, skills",
            "ideas accept project provenance": rc3 == 0
                and _capture_fields(next(vault.glob("notes/*/marimo-batch-reporting-as-the-default*"))).get("origin_projects") == "featherbi",
            "project origin is distinct from tags and deduplicated":
                _capture_fields(old).get("origin_projects") == "featherbi"
                and _capture_fields(old).get("tags") == "python, uv"
                and "origin_projects" not in _capture_fields(final_note),
            "add ok": rc1 == 0 and rc2 == 0 and rc4 == 0,
            "idea ok": rc3 == 0 and any(vault.glob("notes/*/marimo-batch-reporting-as-the-default*")),
            "idea is draft": "status: draft" in next(vault.glob("notes/*/marimo-batch-reporting-as-the-default*")).read_text(encoding="utf-8"),
            "source ok": "https://docs.astral.sh/uv/" in uv_dup.read_text(encoding="utf-8"),
            "search ok": rc5 == 0 and rc6 == 0,
            "deprecated entries are hidden": "UV Workspace Gotcha" not in out.split("UV Workspace Final")[0],
            "superseded entries visible with --all": out.count("UV Workspace Gotcha") >= 1,
            "deprecated status recorded": "status: deprecated" in old.read_text(encoding="utf-8"),
            "verification recorded": rc2v == 0 and "human:test" in final_note.read_text(encoding="utf-8") and "verified:" in final_note.read_text(encoding="utf-8"),
            "verification preserves block mappings": rc2vb == 0 and "human:old" in block_note.read_text(encoding="utf-8") and "human:new" in block_note.read_text(encoding="utf-8"),
            "custom type supported": rc_t == 0 and parse_note(custom_type, vault)["type"] == "profile",
            "plain body is stored as written": rc_format == 0 and formatted_body.endswith(long_body.strip()),
            "body-file preserves Markdown": body_file_proc.returncode == 0 and body_file_note is not None
                and "## Context" in body_file_note.read_text(encoding="utf-8")
                and "- first item\n- second item" in body_file_note.read_text(encoding="utf-8")
                and "```python\nprint('ok')\n```" in body_file_note.read_text(encoding="utf-8"),
            "related links use standard Markdown": body_file_note is not None
                and ("UV Workspace Gotcha", old.name) in md_links(body_file_note.read_text(encoding="utf-8")),
            "body-file stdin works": stdin_proc.returncode == 0 and stdin_note is not None
                and "A stdin body with enough words" in stdin_note.read_text(encoding="utf-8"),
            "unclosed fence rejected before write": bad_fence_proc.returncode != 0
                and "unclosed fenced code block" in bad_fence_proc.stderr.lower()
                and not any(vault.glob("notes/*/malformed-fence*")),
            "broken body links rejected before write": bad_link_proc.returncode != 0
                and "link target not found" in bad_link_proc.stderr.lower()
                and not any(vault.glob("notes/*/broken-markdown-link*")),
            "idea captures unresolved links": idea_link_proc.returncode == 0
                and any(idea_vault.glob("notes/*/capture-draft-link*")),
            "missing local source rejected": bad_source_proc.returncode != 0
                and "source" in bad_source_proc.stderr.lower()
                and not any(vault.glob("notes/*/missing-local-source*")),
            "all content directories have indexes": all(path.exists() for path in (
                root_index, notes_index, topics_index, nested_index,
            )) and not personal_index.exists() and all((
                True,
            )),
            "generated indexes preserve curation and link documents": "Keep root curation." in first_index
                and "Preserve quoted markers." in first_index
                and "Keep folder curation." in nested_index.read_text(encoding="utf-8")
                and "notes/index.md" in first_index and "node-a.md" in notes_index.read_text(encoding="utf-8")
                and "deep%20note.md" in nested_index.read_text(encoding="utf-8"),
            "index rebuild is deterministic": first_index == repeated_index,
            "lint detects index drift and broken links": rc_graph_lint == 1
                and "index drift" in drift_report.lower() and "FTS drift" in drift_report
                and "missing.md" in drift_report and "curated-missing.md" in drift_report
                and "deep%20note.md" not in drift_report,
            "lint fix repairs only generated artifacts": rc_graph_fix == 1  # broken links remain
                and broken_note.read_bytes() == original_broken_note
                and node_b.read_bytes() == original_node_b
                and "notes/index.md" in root_index.read_text(encoding="utf-8")
                and "Keep root curation." in root_index.read_text(encoding="utf-8")
                and "curated-missing.md" in root_index.read_text(encoding="utf-8")
                and "missing-index.md" not in root_index.read_text(encoding="utf-8"),
            "orphan check excludes catalogs and personal sources": rc_graph_orphans == 0
                and "topics/research/deep note.md" in graph_orphans and "notes/node-b.md" not in graph_orphans
                and "personal/handwritten.md" not in graph_orphans,
            "personal sources are FTS searchable": rc_personal_search == 0
                and "personal/handwritten.md" in personal_search,
            "personal ingestion creates source and graph links": ingest_proc.returncode == 0
                and ingested_note is not None
                and ("Handwritten", "../../personal/handwritten.md") in md_links(ingested_note.read_text(encoding="utf-8"))
                and ("Node A", "../node-a.md") in md_links(ingested_note.read_text(encoding="utf-8"))
                and personal.read_bytes() == personal_original,
            "personal source exempt but concepts still require type": rc_graph_index == 0
                and "personal/handwritten.md" not in index_report and "notes/untyped.md" in index_report,
            "lint reports unsupported wikilinks, not code samples": "[[Node A]]" in drift_report
                and "not-real.md" not in drift_report,
            "idea through the actual CLI": proc.returncode == 0 and any(vault.glob("notes/*/subprocess-idea-regression*")),
            "supersession links intact": out.count("    broken:") == 1,  # Only the intentionally missing fixture.
            "log uses OKF §9 groups": f"## {dt.date.today().isoformat()}" in (vault / "log.md").read_text(encoding="utf-8"),
            "verification is visible": "human-verified" in out,
            "log written": (vault / "log.md").exists(),
            "OKF type recorded": parse_note(old, vault)["type"] == "failure",
            "lint finds broken links": rc7 == 1 and "not-there.md" in out,
            "orphans runs": rc8 == 0,
            "dedup finds the pair": rc3b == 0 and rc9 == 0 and "marimo-batch-reporting-as-the-default" in out and "marimo-batch-reporting-copy" in out and "~" in out,
            "date-only stale_after": date_only is not None and date_only.tzinfo is not None,
            "Markdown parser handles labels and excludes non-links": md_links(
                "[Missing](missing.md) and [A \\[B\\]](node-b.md) "
                "and [space](<space note.md>) and [web](https://example.com/a).\n"
                "```md\n[Code](ignored.md)\n```"
            ) == [
                ("Missing", "missing.md"),
                (r"A \[B\]", "node-b.md"),
                ("space", "space note.md"),
            ],
        }
        checks.update(regression_checks())
        checks.update(integrity_checks())
        checks.update(audit_checks())
        checks.update(coverage_checks())
        checks["retract removes a secret everywhere without echoing it"] = retract_check()
        checks.update(recall_checks())
        checks["tied search ranks retain Path ordering"] = index_order_check()
        failed = [k for k, v in checks.items() if not v]
        if failed:
            sys.exit(f"[knowflake] selftest FAILED: {failed}\n{out}")
    print(f"[knowflake] selftest OK ({len(checks)} checks: init/add/idea/verify/cli/capture/supersede/search/eval/lint/orphans/dedup/coverage/retract/log)")
    return 0
