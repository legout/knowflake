"""Alternate the installed CLI and Python API on the same bundle."""

import contextlib
import hashlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from knowflake import Bundle


class WritingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / "work" / "knowledge"

    def cli(self, *args, body=None):
        return subprocess.run(
            ["knowflake", "--vault", str(self.vault), *args],
            input=body, capture_output=True, text=True, check=True, timeout=15,
        ).stdout

    def snapshot(self):
        return {p.relative_to(self.vault): p.read_bytes()
                for p in self.vault.rglob("*") if p.is_file()}

    def test_revision_requires_the_current_bytes_reason_and_evidence(self):
        bundle = Bundle.init(self.vault, language="de", project_root=self.root)
        original = self.root / "rules.md"

        def capture(version, minutes):
            text = f"## Grenze\n{minutes} Minuten"
            original.write_text(text, encoding="utf-8")
            return bundle.capture("Regeln", text, source_id="rules", source="repo:rules.md",
                                  source_version=version, scope="full").path

        with contextlib.chdir(self.vault), patch.dict(os.environ, KNOWFLAKE_DIR=str(self.root)):
            old = capture("v1", 12)
            new = capture("v2", 15)
        self.assertNotEqual(old, new)
        self.assertEqual(bundle.read(new).metadata["original_sha256"],
                         hashlib.sha256(original.read_bytes()).hexdigest())
        body = (f"Historisch: [Regel](../{old}#grenze).\n\n"
                f"## Relations\n\n- depends_on: [Quelle](../{old})")
        result = bundle.page("reference", "Fristen", body, related=[old], aliases=["Altfrist"])
        self.assertIn(result.path, self.cli("search", "Altfrist"))
        start = bundle.read(result.path)
        self.assertEqual(start.relations, [("depends_on", old)])
        self.assertEqual(start.citations, [old + "#grenze"])
        self.cli("page", "reference", start.title, "--body-file", "-", "--related", old,
                 "--expect-sha256", start.sha256, "--reason", "Add translation",
                 "--alias", start.aliases[0], "--alias", "Deadline", body=start.body)
        self.cli("verify", start.path, "--by", "agent:test")
        current = bundle.read(start.path)
        self.assertEqual(current.aliases, ["Altfrist", "Deadline"])
        self.assertIn("verified", current.metadata)
        before = self.snapshot()
        updated = "Beispiel. " + current.body
        for digest, reason, content in (
            (start.sha256, "Clarify", updated),
            (current.sha256, "", updated),
            (current.sha256, "Clarify", "Removed the anchored evidence."),
        ):
            with self.assertRaises(ValueError):
                bundle.page("reference", current.title, content, related=current.related,
                            expect_sha256=digest, reason=reason)
            self.assertEqual(self.snapshot(), before)
        change = bundle.page("reference", current.title, updated, related=current.related,
                             expect_sha256=current.sha256, reason="Clarify")
        assert change.archive is not None
        self.assertEqual((self.vault / change.archive).read_bytes(), before[Path(current.path)])
        final = bundle.read(change.path)
        self.assertNotIn("verified", final.metadata)
        self.assertEqual(final.relations, start.relations)
        self.assertEqual(bundle.resolve(final.citations[0]).text, "12 Minuten")
        found = self.cli("search", "Deadline")
        self.assertIn(final.path, found)
        self.assertNotIn("machine-verified", found)
        self.assertIn(old, self.cli("graph", "neighbors", final.path))

    def test_only_the_cli_expands_home_in_local_sources(self):
        bundle = Bundle.init(self.vault)
        original = self.root / "example.txt"
        original.write_text("Synthetic", encoding="utf-8")
        source = "file://~/example.txt"
        before = self.snapshot()
        with patch.dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root)):
            with self.assertRaises(ValueError):
                bundle.capture("Example", "Synthetic", source=source)
            with self.assertRaises(ValueError):
                bundle.page("reference", "Example", "Synthetic", sources=[source])
            self.assertEqual(self.snapshot(), before)
            self.cli("capture", "Example", "--source", source, "--body-file", "-", body="Synthetic")
        capture = next((self.vault / "sources").rglob("example.md"))
        saved = bundle.read(capture.relative_to(self.vault).as_posix())
        self.assertEqual(saved.metadata["source_uri"], source)
        self.assertEqual(saved.metadata["original_uri"], original.as_uri())

    def test_refused_portable_address_does_not_create_a_lock(self):
        bundle = Bundle.init(self.vault)
        (self.vault / ".sb.lock").unlink()
        before = self.snapshot()
        with self.assertRaises(ValueError) as error:
            bundle.capture("Unsafe", "text", source_id="source",
                           source="https://example.org/doc?signature=sensitive")
        self.assertNotIn("sensitive", str(error.exception))
        self.assertEqual(self.snapshot(), before)
        first = bundle.capture("Safe", "text", source_id="source", source="https://example.org/doc")
        self.assertTrue((self.vault / ".sb.lock").is_file())
        saved = self.snapshot()
        again = bundle.capture("Safe", "text", source_id="source", source="https://example.org/doc")
        self.assertEqual(first.path, again.path)
        self.assertIsNone(again.index)
        self.assertEqual(self.snapshot(), saved)

    def test_notes_verification_and_index_repair_are_silent(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            bundle = Bundle.init(self.vault)
            idea = bundle.idea("First idea.")
            note = bundle.add("Decision", "Adopted.", supersedes=idea.path, note_type="decision")
            self.assertEqual(bundle.read(idea.path).metadata["status"], "deprecated")
            bundle.verify(note.path, by="agent:reviewer")
            self.assertEqual(bundle.search("Adopted").hits[0].verification, "machine-verified")
            with contextlib.chdir((self.vault / note.path).parent):
                with self.assertRaises(ValueError):
                    bundle.verify(Path(note.path).name, by="agent:wrong")
            personal = self.vault / "personal" / "owner.md"
            personal.write_text("---\ntype: decision\n---\n# Owner\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                bundle.verify("personal/owner.md", by="agent:test")
            self.assertEqual(bundle.index().files, 3)
            (self.vault / "index.db").unlink()
            expected = self.snapshot()
            self.assertFalse(bundle.lint(fix=True).blockers)
            self.assertEqual(bundle.search("Adopted").hits[0].path, note.path)
            self.assertEqual({k: v for k, v in self.snapshot().items() if k != Path("index.db")}, expected)
        self.assertEqual(output.getvalue(), "")
