"""Migrate a versioned local source across the installed API and CLI."""

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from knowflake import Bundle


class RepairTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / "project" / "knowledge"
        self.bundle = Bundle.init(self.vault, project_root=self.root)
        self.original = self.root / "rules.txt"
        self.legacy = []
        for minutes in (12, 15):
            text = f"## Limit\n{minutes} minutes"
            self.original.write_text(text, encoding="utf-8")
            self.legacy.append(self.bundle.capture("Rules", text, source=self.original.as_uri()).path)
        self.page = self.bundle.page("reference", "Limits", f"See [rule](../{self.legacy[0]}#limit).",
                                     sources=[self.original.as_uri()]).path
        self.mapping = self.root / "private.jsonl"

    def snapshot(self):
        return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.vault.rglob("*") if p.is_file()}

    def confirm(self):
        entry = json.loads(self.mapping.read_text(encoding="utf-8"))
        self.assertFalse(entry["confirmed"])
        self.assertEqual(entry["address"], "repo:rules.txt")
        entry.update(confirmed=True, source_id="rules")
        self.mapping.write_text(json.dumps(entry) + "\n", encoding="utf-8")

    def cli_apply(self):
        return subprocess.run(
            ["knowflake", "--vault", str(self.vault), "repair", "--mapping", str(self.mapping),
             "--project-root", str(self.root), "--apply"],
            text=True, capture_output=True, timeout=15,
        )

    def test_preview_is_private_and_never_authorizes_a_later_write(self):
        (self.vault / ".sb.lock").unlink()
        before = self.snapshot()
        with contextlib.chdir(self.vault):
            preview = self.bundle.preview_repair()
            self.assertEqual(preview.chains[0].users, [self.page])
            self.assertNotIn(self.original.as_uri(), repr(preview))
            self.assertEqual(self.bundle.write_mapping(self.mapping.name), 1)
            for target in (self.mapping, self.vault / "private.jsonl"):
                with self.assertRaises(ValueError):
                    self.bundle.write_mapping(target)
            self.assertEqual(before, self.snapshot())
            self.assertEqual(self.bundle.apply_repair(self.mapping.name).state, "unchanged")
            self.assertFalse((self.vault / ".history").exists())
            self.confirm()
            before = self.snapshot()
            plan = self.bundle.preview_repair(self.mapping.name)
            self.assertEqual([t.legacy for t in plan.chains[0].twins], self.legacy)
            self.assertEqual(plan.switches, [self.page])
            self.assertEqual(before, self.snapshot())
            self.bundle.verify(self.legacy[0], by="agent:fixture")
            before = self.snapshot()
            refused = self.bundle.apply_repair(self.mapping.name)
            self.assertEqual(refused.state, "blocked")
            self.assertTrue(refused.blockers)
            self.assertEqual(before, self.snapshot())

    def test_cli_interruption_api_resume_and_cli_repeat(self):
        self.bundle.write_mapping(self.mapping)
        self.confirm()
        invalid = self.vault / "notes/invalid.md"
        invalid.write_text("---\ntype: observation\nstatus: invalid-test-value\n---\n# Bad\n", encoding="utf-8")
        interrupted = self.cli_apply()
        self.assertEqual(interrupted.returncode, 1)
        self.assertIn("interrupted", [a.kind for a in self.bundle.doctor().actions])
        self.assertNotIn("invalid-test-value", interrupted.stdout + interrupted.stderr)
        invalid.unlink()
        page = self.vault / self.page
        switched = page.read_bytes()
        page.write_bytes(switched + b"Foreign change\n")
        before = self.snapshot()
        stopped = self.bundle.apply_repair(self.mapping)
        self.assertEqual(stopped.state, "stopped")
        self.assertEqual(before, self.snapshot())
        page.write_bytes(switched)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            done = self.bundle.apply_repair(self.mapping)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(done.state, "complete")
        self.assertEqual(done.diagnosis, self.bundle.doctor())
        self.assertNotIn(self.original.as_uri(), repr(done))
        first = done.chains[0].twins[0].path
        self.assertEqual(self.bundle.read(self.legacy[0]).twin, first)
        self.assertEqual(self.bundle.read(first).twin, self.legacy[0])
        self.assertIn(first + "#limit", self.bundle.read(self.page).citations)
        self.assertEqual(self.bundle.resolve(first + "#limit").text, "12 minutes")
        self.assertEqual((self.vault / "log.md").read_text(encoding="utf-8").count("**Repair**"), 1)
        before = self.snapshot()
        self.assertEqual(self.cli_apply().returncode, 0)
        self.assertEqual(self.bundle.apply_repair(self.mapping).state, "unchanged")
        self.assertEqual(before, self.snapshot())
