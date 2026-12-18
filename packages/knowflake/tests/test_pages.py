"""Plan, publish and resume mutually linked drafts via the installed CLI and library."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

from knowflake import Bundle, IncompleteBundleError, check_share


class PagePreviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / "knowledge"
        self.bundle = Bundle.init(self.vault)
        self.source = self.bundle.capture(
            "Regeln", "## Grenzwert\nab 12 Minuten prüfen\n\n## Hinweis\nA\n\n## Hinweis\nB",
            source="https://example.org/rules", source_id="rules",
        ).path
        self.pages: list[dict] = [{"kind": "reference", "title": "Fristen"}, {"kind": "playbook", "title": "Pruefen"}]
        (self.vault / ".sb.lock").unlink()

    def snapshot(self):
        return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.vault.rglob("*") if p.is_file()}

    def compare_cli(self, action, result, code):
        cli = subprocess.run(
            ["knowflake", "--vault", str(self.vault), "pages", action, "-"],
            input=json.dumps({"pages": self.pages}), text=True, capture_output=True, timeout=15,
        )
        self.assertEqual(cli.returncode, code, cli.stderr)
        self.assertEqual(cli.stderr, "")
        self.assertEqual(json.loads(cli.stdout), asdict(result))

    def pair(self):
        self.pages[0].update(
            related=[self.source], tags=["zeit"], aliases=["Deadline"], stale_after="2030-01-01",
            body=f"Ab 12 Minuten prüfen ([Regel](../{self.source}#grenzwert), S. 2). "
                 "Siehe [Ablauf](../playbooks/pruefen.md).",
        )
        self.pages[1].update(
            related=[self.source],
            body="Zeit ablesen und mit der [Frist](../references/fristen.md) vergleichen.\n\n"
                 "## Relations\n\n- depends_on: [Fristen](../references/fristen.md)",
        )
        preview = self.bundle.preview_pages(self.pages)
        assert preview.digest
        return preview.digest

    def cli(self, *args, body=""):
        return subprocess.run(
            ["knowflake", "--vault", str(self.vault), *args], input=body,
            text=True, capture_output=True, timeout=15,
        )

    def test_apply_and_revision(self):
        digest = self.pair()
        report = self.bundle.apply_pages(self.pages, expect_preview=digest)
        reference, playbook = report.paths
        current = self.bundle.read(reference)
        self.assertEqual(current.metadata["status"], "draft")
        self.assertEqual(current.aliases, ["Deadline"])
        self.assertEqual(current.metadata["stale_after"], "2030-01-01")
        self.assertEqual(self.bundle.read(playbook).relations, [("depends_on", reference)])
        self.assertIn(reference, self.cli("search", "Deadline").stdout)
        self.assertIn(playbook, self.bundle.impact(self.source))
        self.assertFalse(self.bundle.lint().blockers)
        log = (self.vault / "log.md").read_text(encoding="utf-8")
        self.assertEqual(log.count("**Wiki page**"), 2)
        self.assertNotIn("**Wiki revision**", log)
        self.assertFalse(list((self.vault / ".history").rglob("*.txt")))
        self.bundle.verify(reference, by="agent:fixture")
        reviewed = self.bundle.read(reference)
        change = self.bundle.page("reference", "Fristen", reviewed.body + "\n\nAusnahme beachten.",
                                  related=reviewed.related, expect_sha256=reviewed.sha256,
                                  reason="Ausnahme ergänzen")
        self.assertTrue(change.archive)
        self.assertNotIn("verified", self.bundle.read(reference).metadata)
        self.assertEqual(current.citations, self.bundle.read(reference).citations)
        before = self.snapshot()
        self.assertEqual(self.bundle.resume_pages(report.job_id), report)
        with self.assertRaises(ValueError):
            self.bundle.apply_pages(self.pages, expect_preview=digest)
        self.assertEqual(before, self.snapshot())

    def test_stale_preview_never_starts_a_job(self):
        digest = self.pair()
        for change in ("input", "occupied", "evidence"):
            with self.subTest(change=change):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(shutil.copytree(self.vault, Path(tmp) / "copy"))
                    pages = [dict(p) for p in self.pages]
                    if change == "input":
                        pages[0]["body"] += " Extra."
                    elif change == "occupied":
                        (root / "playbooks/pruefen.md").write_text("Owner text", encoding="utf-8")
                    else:
                        source = root / self.source
                        source.write_bytes(source.read_bytes().replace(b"12 Minuten", b"15 Minuten"))
                    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
                    with self.assertRaises(ValueError):
                        Bundle(root).apply_pages(pages, expect_preview=digest)
                    self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})

    def interrupt(self, phase):
        digest = self.pair()
        if phase == "index":
            self.pages[0]["body"] += " [Übersicht](index.md)"
            digest = self.bundle.preview_pages(self.pages).digest
            assert digest
        request = json.dumps({"pages": self.pages})
        # Terminate a real CLI process before B, or fail the API's final database replacement.
        child = """
import json, os, sys
from pathlib import Path
from knowflake import Bundle
from knowflake.cli import main
phase, root, digest = sys.argv[1:]
def fault(event, args):
    if event == 'os.link' and phase == 'pages' and Path(args[1]).name == 'pruefen.md':
        os._exit(73)
    if event == 'os.rename' and phase == 'index' and Path(args[1]).name == 'index.db':
        raise OSError('synthetic index failure')
sys.addaudithook(fault)
if phase == 'pages':
    sys.argv = ['sb', '--vault', root, 'pages', 'apply', '-', '--expect-preview', digest]
    sys.exit(main())
Bundle(root).apply_pages(json.load(sys.stdin)['pages'], expect_preview=digest)
"""
        result = subprocess.run([sys.executable, "-I", "-c", child, phase, str(self.vault), digest],
                                input=request, text=True, capture_output=True, timeout=15)
        if phase == "pages":
            self.assertEqual(result.returncode, 73, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("IncompleteBundleError", result.stderr)
        return digest

    def assert_blocked(self, digest):
        before = self.snapshot()
        action, = self.bundle.doctor().actions
        self.assertEqual(action.kind, "pages")
        assert action.job_id
        report = self.cli("doctor")
        self.assertEqual(report.returncode, 1)
        self.assertIn(action.job_id, report.stdout)
        for passages in (True, False):
            with self.assertRaises(IncompleteBundleError):
                self.bundle.search("Minuten", passages=passages)
            result = self.cli("search", "Minuten", *(["--passages"] if passages else []))
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIn("Bestand unvollständig", result.stderr)
        for args in (("index",), ("lint", "--fix"), ("add", "Bad", "-b", "Bad"),
                     ("repair", "--mapping", "missing", "--apply"), ("init",)):
            result = self.cli(*args)
            self.assertIn("Bestand unvollständig", result.stderr)
        for call in (self.bundle.index, lambda: self.bundle.lint(fix=True),
                     lambda: self.bundle.apply_repair("missing"),
                     lambda: self.bundle.page("reference", "Other", "New", related=[self.source]),
                     lambda: self.bundle.apply_pages(self.pages, expect_preview=digest)):
            with self.assertRaises(IncompleteBundleError):
                call()
        self.assertEqual(before, self.snapshot())
        return action.job_id

    def test_interruption_blocks_writes_and_foreign_changes_stop_resume(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

        git("init", "-q")
        git("add", "--", "knowledge/*.md")
        log = self.vault / "log.md"
        prior = log.read_bytes()
        digest = self.interrupt("pages")
        first = self.vault / "references/fristen.md"
        second = self.vault / "playbooks/pruefen.md"
        self.assertEqual(self.bundle.read("references/fristen.md").body, self.pages[0]["body"])
        self.assertFalse(second.exists())
        self.assertEqual(prior, log.read_bytes())
        job = self.assert_blocked(digest)
        self.assertFalse(check_share(self.vault).blockers)
        self.assertEqual(self.cli("lint", "--share").returncode, 0)

        original = first.read_bytes()
        for change in ("edit", "delete", "occupy"):
            with self.subTest(change=change):
                if change == "delete":
                    first.unlink()
                elif change == "edit":
                    first.write_bytes(b"Owner change")
                else:
                    second.write_bytes(b"Foreign")
                before = self.snapshot()
                with self.assertRaises(IncompleteBundleError):
                    self.bundle.resume_pages(job)
                self.assertIn("conflict", self.cli("doctor").stdout)
                self.assertEqual(before, self.snapshot())
                if change == "occupy":
                    second.unlink()
                else:
                    first.write_bytes(original)

        self.assertIn("pages resume", self.cli("doctor").stdout)
        self.bundle.resume_pages(job)
        self.assertEqual(first.read_bytes(), original)
        self.assertEqual(log.read_text(encoding="utf-8").count("**Wiki page**"), 2)
        self.assertFalse(self.bundle.doctor().actions)
        self.assertFalse(self.bundle.lint().blockers)
        git("add", "--", "knowledge/*.md")
        checkout = self.root / "team"
        checkout.mkdir()
        git("checkout-index", "-a", f"--prefix={checkout}/")
        team = Bundle(checkout / "knowledge")
        self.assertFalse((checkout / "knowledge/.history").exists())
        team.index()
        self.assertEqual(team.search("Deadline").hits[0].path, "references/fristen.md")
        self.assertFalse(team.lint().blockers)
        clean_log = log.read_bytes()
        log.write_bytes(clean_log + b"\nfile:///tmp/not-for-sharing\n")
        git("add", "knowledge/log.md")
        log.write_bytes(clean_log)  # Only the staged candidate contains the blocked reference.
        self.assertTrue(check_share(self.vault).blockers)
        self.assertEqual(self.cli("lint", "--share").returncode, 1)
        self.assertFalse(self.bundle.doctor().actions)

    def test_index_failure_only_retries_the_index(self):
        old = (self.vault / "index.db").read_bytes()
        digest = self.interrupt("index")
        self.assertEqual(old, (self.vault / "index.db").read_bytes())
        job = self.assert_blocked(digest)
        self.assertIn("index pending", self.cli("doctor").stdout)
        navigation = self.vault / "references/index.md"
        expected = navigation.read_bytes()
        self.assertIn(b"fristen.md", expected)
        navigation.write_bytes(expected + b"\nOwner edit\n")
        with self.assertRaises(IncompleteBundleError):
            self.bundle.resume_pages(job)
        self.assertEqual(navigation.read_bytes(), expected + b"\nOwner edit\n")
        navigation.write_bytes(expected)
        before = self.snapshot()
        result = self.cli("pages", "resume", job)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["job_id"], job)
        after = self.snapshot()
        for path in ("references/fristen.md", "playbooks/pruefen.md", "log.md"):
            self.assertEqual(before[self.vault / path], after[self.vault / path])
        self.assertEqual(self.bundle.search("Deadline").hits[0].path, "references/fristen.md")
        self.assertFalse(self.bundle.lint().blockers)
        self.assertEqual(self.cli("pages", "resume", job).returncode, 0)
        self.assertEqual(after, self.snapshot())

    def test_paths_then_fully_bound_preview_in_either_order(self):
        before = self.snapshot()
        paths = self.bundle.page_paths(self.pages)
        self.assertEqual(paths.paths, ["references/fristen.md", "playbooks/pruefen.md"])
        self.assertIsNone(paths.digest)
        self.compare_cli("paths", paths, 0)
        self.assertIsNone(self.bundle.preview_pages(self.pages).digest)
        self.pair()
        preview = self.bundle.preview_pages(self.pages)
        self.assertFalse(preview.blockers)
        self.assertEqual(preview.requires, [self.source])
        self.assertTrue(preview.digest)
        self.compare_cli("preview", preview, 0)
        self.assertEqual(self.bundle.preview_pages(self.pages).digest, preview.digest)
        self.pages.reverse()
        reverse = self.bundle.preview_pages(self.pages)
        self.assertTrue(reverse.digest)
        self.assertEqual(reverse.paths, paths.paths[::-1])
        self.assertEqual(before, self.snapshot())

        self.pages.reverse()
        self.pages[0]["aliases"] = ["Time limit"]
        self.assertNotEqual(self.bundle.preview_pages(self.pages).digest, preview.digest)
        self.pages[0]["aliases"] = ["Deadline"]
        capture = self.vault / self.source
        unchanged = capture.read_bytes()
        capture.write_bytes(unchanged.replace(b"12 Minuten", b"15 Minuten"))
        self.assertNotEqual(self.bundle.preview_pages(self.pages).digest, preview.digest)
        capture.write_bytes(unchanged)
        (self.vault / "references/fristen.md").write_text("Foreign page", encoding="utf-8")
        occupied = self.bundle.preview_pages(self.pages)
        self.assertIsNone(occupied.digest)
        self.assertIn((1, "title"), [(p.entry, p.field) for p in occupied.blockers])

    def test_conflicts_and_independent_errors_are_reported_without_private_values(self):
        private = self.vault / "personal/PrivateMarker.md"
        private.write_text("# PrivateMarker", encoding="utf-8")
        (self.vault / "references/redirect.md").symlink_to(private)
        self.pages.append({"kind": "reference", "title": "Fristen!"})
        before = self.snapshot()
        paths = self.bundle.page_paths(self.pages)
        self.assertEqual([p.entry for p in paths.blockers], [1, 3])
        self.compare_cli("paths", paths, 1)
        self.pages[0].update(body=f"[Regel](../{self.source}#grenzwert) [missing](missing.md)\n\n"
                                  "## Relations\n\n- wrong: [PrivateMarker](missing.md)")
        self.pages[1].update(
            related=["references/fristen.md"],
            body=f"[x](../../PrivateMarker.md) [p](../personal/PrivateMarker.md) "
                 f"[s](../references/redirect.md) [ambiguous](../{self.source}#hinweis) "
                 "[file](file:///tmp/PrivateMarker) [db](../index.db) ![](../personal/PrivateMarker.md)",
        )
        self.pages[2].update(related=[self.source], body="Ok", status="stable", verify=True,
                             aliases=["two\nlines"], stale_after="invalid")
        result = self.bundle.preview_pages(self.pages)
        self.assertIsNone(result.digest)
        self.assertNotIn("PrivateMarker", repr(result))
        fields = {(p.entry, p.field) for p in result.blockers}
        self.assertTrue({(1, "title"), (1, "related"), (1, "body"), (1, "relations"),
                         (2, "related"), (3, "title"), (3, "status"), (3, "aliases"),
                         (3, "stale_after")} <= fields, result.blockers)
        self.assertGreaterEqual(sum(p.entry == 2 and p.field == "body" for p in result.blockers), 7)
        self.compare_cli("preview", result, 1)
        self.assertEqual(before, self.snapshot())

        # A knowflake:// link title is validated like a single-page write: a path naming another
        # capture or an unknown identity blocks the batch; the bound capture is a dependency (D8).
        a = self.bundle.ingest(text="## Limit\n\n12", title="Limit", source_id="limit", edition="A")
        b = self.bundle.ingest(text="## Limit\n\n15", title="Limit", source_id="limit", edition="B")
        uri = self.bundle.search("12", passages=True, capture_id=a.capture_id).hits[0].citation
        assert uri is not None
        unknown = uri.rsplit("/", 1)[0] + "/p999999"
        self.pages = [{"kind": "reference", "title": "Bound", "related": [b.path],
                       "body": f'[A](../{b.path} "{uri}") [U](../{a.path} "{unknown}")\n\n'
                               f'## Relations\n\n- depends_on: [B](../{b.path} "{unknown}")'}]
        bound = self.bundle.preview_pages(self.pages)
        self.assertIsNone(bound.digest)
        self.assertEqual([(p.entry, p.field) for p in bound.blockers],
                         [(1, "body"), (1, "body"), (1, "relations")], bound.blockers)
        self.compare_cli("preview", bound, 1)
        self.pages[0]["body"] = f'[A](../{a.path} "{uri}")'
        valid = self.bundle.preview_pages(self.pages)
        self.assertTrue(valid.digest, valid.blockers)
        self.assertEqual(valid.requires, sorted([a.path, b.path]))
        with self.assertRaises(ValueError):
            self.bundle.page("reference", "Single", f'[A](../{b.path} "{uri}")', related=[b.path])
