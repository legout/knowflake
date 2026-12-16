"""Exercise the public reader against data produced by the installed command."""

import contextlib
import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from knowflake import Bundle


class ReadingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / "A"
        self.sb("init")

    def sb(self, *args, body=None):
        return subprocess.run(
            ["knowflake", "--vault", str(self.vault), *args],
            input=body, capture_output=True, text=True, check=True,
        ).stdout

    def capture(self, version, body):
        original = self.root / "original.txt"
        original.write_text(body, encoding="utf-8")
        self.sb("capture", "Fristen", "--source-id", "fristen", "--source-version", version,
                "--source", "https://example.org/rules", "--original", str(original),
                "--body-file", "-", body=body)
        return next(p.relative_to(self.vault).as_posix()
                    for p in (self.vault / "sources").rglob("*.md")
                    if p.name != "index.md" and body in p.read_text(encoding="utf-8"))

    def test_follow_evidence_to_the_cited_version(self):
        first = "## Grenze\n12 Minuten\n\n## Hinweis\nEins\n\n## Hinweis\nZwei"
        old = self.capture("v1", first)
        new = self.capture("v2", "## Grenze\n15 Minuten")
        body = f"Historische Fristen: [Regel](../{old}#grenze)."
        self.sb("page", "reference", "Zeiten", "--body-file", "-", "--related", old,
                "--alias", "Time, limits", "--source", "https://example.org/context", body=body)
        bundle = Bundle(self.vault)
        hit, = bundle.search("Historische", passages=True).hits
        self.assertIn(f"{hit.path}#{hit.anchor}", self.sb("search", "Historische", "--passages"))
        self.assertEqual((hit.kind, hit.status), ("page", "draft"))
        page = bundle.read(hit.path)
        self.assertEqual(page.body, body)
        self.assertEqual(page.aliases, ["Time, limits"])
        self.assertEqual(page.related, [old])
        self.assertEqual(page.sources, ["https://example.org/context"])
        self.assertEqual(page.sha256, hashlib.sha256((self.vault / hit.path).read_bytes()).hexdigest())
        self.assertEqual(page.citations, [f"{old}#grenze"])
        evidence = bundle.resolve(page.citations[0])
        self.assertEqual((evidence.path, evidence.heading, evidence.text), (old, "Grenze", "12 Minuten"))
        capture = bundle.read(evidence.path)
        self.assertEqual(capture.metadata["source_id"], "fristen")
        self.assertEqual(capture.metadata["source_version"], "v1")
        self.assertEqual(capture.metadata["original_sha256"], hashlib.sha256(first.encode()).hexdigest())
        self.assertEqual(capture.anchors, ["grenze"])
        self.assertEqual([(s.heading, s.text, s.anchor) for s in capture.sections],
                         [("Grenze", "12 Minuten", "grenze"), ("Hinweis", "Eins", None),
                          ("Hinweis", "Zwei", None)])
        cli = json.loads(self.sb("evidence", old))
        self.assertEqual(cli["path"], old)
        self.assertEqual(cli["capture_scope"], "excerpt")
        for field in ("source_id", "source_version", "original_sha256", "capture_scope"):
            self.assertEqual(cli[field], capture.metadata[field])
        self.assertEqual(cli["sections"], [vars(section) for section in capture.sections])
        self.assertEqual(bundle.resolve(old).text, first)
        self.assertIsNone(bundle.resolve(old).anchor)
        self.assertEqual(bundle.resolve(new + "#grenze").text, "15 Minuten")
        for suffix in ("#hinweis", "#fehlt", "#"):
            with self.assertRaises(ValueError):
                bundle.resolve(old + suffix)
        duplicate, = bundle.search("Zwei", passages=True, show_all=True).hits
        self.assertEqual(duplicate.heading, "Hinweis")
        self.assertIn("Zwei", duplicate.snippet)
        self.assertIsNone(duplicate.anchor)

    def test_equal_source_bytes_do_not_merge_identity_or_imply_a_twin(self):
        bundle = Bundle(self.vault)
        original = self.root / "shared.txt"
        original.write_text("Equal bytes", encoding="utf-8")
        paths = [bundle.capture("Same", "Equal bytes", source="https://example.org/shared",
                                original=original, source_id=sid).path for sid in ("one", "two", "one")]
        self.assertEqual(paths[0], paths[2])
        self.assertNotEqual(paths[0], paths[1])
        (self.vault / "index.db").unlink()
        for path, sid in zip(paths, ("one", "two", "one")):
            doc = bundle.read(path)
            self.assertEqual(doc.metadata["source_id"], sid)
            self.assertEqual(doc.metadata["capture_scope"], "excerpt")
            self.assertIsNone(doc.twin)
            self.assertIsNone(json.loads(self.sb("evidence", path))["twin"])
        self.assertFalse((self.vault / "index.db").exists())

    def test_explicit_bundle_and_personal_filter(self):
        old = self.capture("v1", "## First\nOrchard in A")
        self.sb("page", "reference", "Garden", "--related", old, "--body-file", "-",
                body=f"Orchard.\n\n## Relations\n\n- depends_on: [First](../{old})")
        private = self.vault / "personal" / "note.md"
        private.parent.mkdir(exist_ok=True)
        private.write_text("# Personal\n\nOrchard", encoding="utf-8")
        self.sb("index")
        with contextlib.chdir(self.root):
            bundle = Bundle("A")
        other = self.root / "B"
        (other / old).parent.mkdir(parents=True)
        (other / old).write_text("## First\nOther", encoding="utf-8")
        (other / "index.md").touch()
        with contextlib.chdir(other), patch.dict(os.environ, KNOWFLAKE_DIR=str(other)):
            self.assertEqual(bundle.resolve(old + "#first").text, "Orchard in A")
            self.assertEqual(bundle.read("references/garden.md").relations, [("depends_on", old)])
            with self.assertRaises(ValueError):
                bundle.read("../B/" + old)
            with self.assertRaises(ValueError):
                bundle.read("personal/note.md")
            self.assertEqual(bundle.read("personal/note.md", personal=True).title, "Personal")
            for passages in (False, True):
                for personal in (False, True):
                    hits = bundle.search("Orchard", personal=personal, passages=passages).hits
                    args = ["search", "Orchard"]
                    if passages:
                        args.append("--passages")
                    if personal:
                        args.append("--personal")
                    paths = [line.split("#")[0] for line in self.sb(*args).splitlines()
                             if line.startswith(str(self.vault))]
                    self.assertEqual([str(self.vault / h.path) for h in hits], paths)
                    self.assertEqual(len(hits), 3 if personal else 2)

    def test_errors_are_silent_and_reads_do_not_write(self):
        def snapshot():
            return {p: p.read_bytes() if p.is_file() else None for p in self.root.rglob("*")}

        (self.vault / "index.db").unlink(missing_ok=True)
        before = snapshot()
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            with self.assertRaises(FileNotFoundError):
                Bundle(self.root / "missing")
            bundle = Bundle(self.vault)
            with self.assertRaises(FileNotFoundError):
                bundle.search("missing")
            self.assertEqual(snapshot(), before)
            self.sb("index")
            indexed = snapshot()
            with self.assertRaises(ValueError):
                bundle.search("missing", limit=0)
            self.assertEqual(bundle.search("missing").hits, [])
            self.assertEqual(snapshot(), indexed)
        self.assertEqual(output.getvalue(), "")
