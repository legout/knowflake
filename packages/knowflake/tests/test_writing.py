"""Alternate the installed CLI and Python API on the same bundle."""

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


def synthetic_manual():
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Count 8 /Kids [3 0 R 4 0 R 5 0 R 6 0 R 7 0 R 8 0 R 9 0 R 10 0 R] >>"]
    for page in range(1, 9):
        content = 11 if page == 3 else 12 if page == 7 else None
        suffix = f" /Contents {content} 0 R" if content else ""
        objects.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                        "/Resources << /Font << /F1 13 0 R >> >>" + suffix + " >>").encode())
    for line in (b"1. Blue: 12 minutes", b"1. Green: 20 minutes"):
        stream = b"BT /F1 12 Tf 72 720 Td (" + line + b") Tj ET"
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    result = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(result))
        result.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(result)
    result.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        result.extend(f"{offset:010d} 00000 n \n".encode())
    result.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(result)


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

    def test_mapped_original_remains_available_after_inputs_are_removed(self):
        bundle = Bundle.init(self.vault)
        original = self.root / "manual.pdf"
        original_bytes = synthetic_manual()
        original.write_bytes(original_bytes)
        reading = self.root / "manual.md"
        text = "1. Blue: 12 minutes\n\n1. Green: 20 minutes"
        reading.write_text(text, encoding="utf-8")
        mapping = self.root / "mapping.json"
        mapping.write_text(json.dumps({
            "schema_version": 1, "capture_scope": "excerpt",
            "coverage": {"page_count": 8, "pages": [
                {"pdf_page": 3, "status": "text", "method": "native"},
                {"pdf_page": 7, "status": "text", "method": "native"}]},
            "items": [
                {"kind": "text", "byte_range": [0, 19],
                 "locations": [{"pdf_page": 3, "printed_label": "1"}]},
                {"kind": "text", "byte_range": [21, 41],
                 "locations": [{"pdf_page": 7, "printed_label": "5"}]}],
        }), encoding="utf-8")
        result = bundle.ingest(original, reading_copy=reading, metadata=mapping,  # type: ignore[call-arg]
                               title="Manual", source_id="manual")
        self.assertEqual(result.status, "created")
        capture = bundle.read(result.path)
        archive_path = capture.metadata["preserved_original"]
        assert isinstance(archive_path, str)
        archive = self.vault / archive_path
        self.assertEqual(capture.metadata["original_sha256"], hashlib.sha256(original_bytes).hexdigest())
        original.unlink()
        reading.unlink()
        mapping.unlink()
        self.assertEqual(archive.read_bytes(), original_bytes)
        companion = json.loads((self.vault / result.path).with_name("capture.json").read_text())
        for query, quotation, page, label in (("Blue", "1. Blue: 12 minutes", 3, "1"),
                                               ("Green", "1. Green: 20 minutes", 7, "5")):
            hit, = bundle.search(query, passages=True, source_id="manual").hits
            assert hit.citation is not None
            evidence = bundle.resolve(hit.citation)
            self.assertEqual(evidence.text, quotation)
            passage = next(p for p in companion["passages"] if p["passage_id"] == hit.citation.rsplit("/", 1)[-1])
            self.assertIn({"pdf_page": page, "printed_label": label}, passage["locations"])
            cli = json.loads(self.cli("evidence", hit.citation, "--json"))
            self.assertEqual(cli["text"], quotation)
            self.assertIn({"pdf_page": page, "printed_label": label}, cli["locations"])
        self.assertTrue(result.warnings)

    def test_retry_after_index_replacement_failure_preserves_evidence(self):
        bundle = Bundle.init(self.vault)
        old = bundle.ingest(text="Earlier dependable evidence", title="Earlier", source_id="earlier")
        old_hit, = bundle.search("dependable", passages=True, source_id="earlier").hits
        assert old_hit.citation is not None
        original = self.root / "manual.pdf"
        original.write_bytes(synthetic_manual())
        reading = self.root / "manual.md"
        reading.write_text("New searchable evidence", encoding="utf-8")
        real_replace = os.replace
        stopped = False

        def fail_index(src, dst):
            nonlocal stopped
            if Path(dst) == self.vault / "index.db":
                stopped = True
                raise OSError("simulated interrupted index replacement")
            return real_replace(src, dst)

        with patch("os.replace", side_effect=fail_index):
            try:
                interrupted = bundle.ingest(original, reading_copy=reading, title="Manual",  # type: ignore[call-arg]
                                            source_id="manual")
            except OSError:
                pass
            else:
                self.assertEqual(interrupted.status, "incomplete")
        self.assertTrue(stopped, "the interruption must reach index replacement")
        self.assertEqual(bundle.resolve(old_hit.citation).text, "Earlier dependable evidence")
        self.assertEqual(bundle.read(old.path).title, "Earlier")
        retry = bundle.ingest(original, reading_copy=reading, title="Manual",  # type: ignore[call-arg]
                              source_id="manual")
        self.assertIn(retry.status, ("created", "reused"))
        hit, = bundle.search("searchable", passages=True, source_id="manual").hits
        assert hit.citation is not None
        self.assertEqual(bundle.resolve(hit.citation).text, "New searchable evidence")
        archive = bundle.read(retry.path).metadata["preserved_original"]
        assert isinstance(archive, str)
        self.assertEqual((self.vault / archive).read_bytes(), original.read_bytes())
        digest = hashlib.sha256(original.read_bytes()).hexdigest()
        self.assertEqual(len(list((self.vault / "_raw" / "sha256" / digest).glob("original.*"))), 1)

    def test_pdf_without_reading_copy_is_a_json_error(self):
        Bundle.init(self.vault)
        original = self.root / "manual.pdf"
        original.write_bytes(synthetic_manual())
        before = self.snapshot()
        run = subprocess.run(["knowflake", "--vault", str(self.vault), "ingest", str(original),
                              "--title", "Manual", "--source-id", "manual", "--json"],
                             capture_output=True, text=True, timeout=15)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(json.loads(run.stdout)["code"], "reading_copy_required")
        self.assertEqual(self.snapshot(), before)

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
