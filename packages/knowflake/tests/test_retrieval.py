"""Independent public-surface checks for the optional local SQLite search."""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast

from knowflake import Bundle, KnowflakeError


class SQLiteRetrievalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / "bundle"
        self.cli("init")
        self.bundle = cast(Any, Bundle(self.vault))

    def cli(self, *args, check=True):
        return subprocess.run(["knowflake", "--vault", str(self.vault), *args],
                              capture_output=True, text=True, check=check)

    def search(self, query, **kwargs):
        return self.bundle.search(query, passages=True, backend="sqlite", **kwargs)

    def mapped_capture(self, edition, text, page):
        original = self.root / (edition + ".txt")
        original.write_text(text, encoding="utf-8")
        mapping = self.root / (edition + ".json")
        mapping.write_text(json.dumps({"schema_version": 1, "capture_scope": "excerpt", "items": [
            {"kind": "text", "byte_range": [0, len(text.encode())],
             "locations": [{"pdf_page": page}]}]}), encoding="utf-8")
        return self.bundle.ingest(original, metadata=mapping, title="Manual", source_id="manual", edition=edition)

    def test_preference_and_citations_on_same_handle_and_cli(self):
        a = self.mapped_capture("A", "Memory limit 100 kB", 28)
        b = self.mapped_capture("B", "Memory limit 150 kB", 26)
        self.bundle.promote(a.capture_id)
        self.bundle.refresh_search(backend="sqlite")
        hit, = self.search("Memory", source_id="manual").hits
        saved = hit.citation
        self.assertEqual(self.bundle.resolve(saved).text, "Memory limit 100 kB")
        self.bundle.promote(b.capture_id)
        current, = self.search("Memory", source_id="manual").hits
        self.assertEqual(self.bundle.resolve(current.citation).text, "Memory limit 150 kB")
        old = self.bundle.resolve(saved)
        self.assertEqual((old.text, old.preferred), ("Memory limit 100 kB", False))
        self.assertIn({"pdf_page": 28}, old.locations)
        self.assertEqual({h.capture_id for h in self.search("Memory", source_id="manual", history=True).hits},
                         {a.capture_id, b.capture_id})
        self.assertEqual([h.capture_id for h in self.search("Memory", capture_id=a.capture_id).hits], [a.capture_id])
        self.assertEqual(self.search("Memory", capture_id=a.capture_id, source_id="other").hits, [])
        cli = json.loads(self.cli("search", "Memory", "--passages", "--backend", "sqlite",
                                   "--source-id", "manual", "--json").stdout)
        self.assertEqual([h["citation"] for h in cli["hits"]], [current.citation])
        resolved = json.loads(self.cli("evidence", saved, "--json").stdout)
        self.assertEqual((resolved["text"], resolved["preferred"]), ("Memory limit 100 kB", False))
        self.assertIn({"pdf_page": 28}, resolved["locations"])

    def test_added_changed_and_removed_inputs_require_refresh(self):
        a = self.bundle.ingest(text="Memory original", title="Manual", source_id="manual")
        self.bundle.refresh_search(backend="sqlite")
        c = self.bundle.ingest(text="Memory newly added", title="Another", source_id="another")
        self.assertEqual([h.capture_id for h in self.bundle.search("Memory", passages=True, capture_id=c.capture_id).hits],
                         [c.capture_id])
        with self.assertRaises(KnowflakeError) as stale:
            self.search("Memory")
        self.assertEqual(stale.exception.code, "stale_index")
        failed = self.cli("search", "Memory", "--passages", "--backend", "sqlite", "--json", check=False)
        self.assertEqual((failed.returncode, json.loads(failed.stdout)["code"]), (1, "stale_index"))
        self.cli("index", "--backend", "sqlite", "--json")
        self.assertEqual({h.capture_id for h in self.search("Memory").hits}, {a.capture_id, c.capture_id})
        capture = self.vault / c.path
        original = capture.read_bytes()
        capture.write_bytes(original + b"\nchanged")
        with self.assertRaises(KnowflakeError):
            self.search("Memory")
        capture.write_bytes(original)
        shutil.rmtree(capture.parent)
        with self.assertRaises(KnowflakeError) as stale:
            self.search("Memory")
        self.assertEqual(stale.exception.code, "stale_index")
        self.bundle.refresh_search(backend="sqlite")
        self.assertEqual([h.capture_id for h in self.search("Memory").hits], [a.capture_id])
        self.bundle.refresh_search(backend="sqlite")
        self.assertEqual([h.capture_id for h in self.search("Memory").hits], [a.capture_id])

    def test_failed_refresh_leaves_prior_complete_build_after_reopen(self):
        a = self.bundle.ingest(text="Memory original", title="Manual", source_id="manual")
        self.bundle.refresh_search(backend="sqlite")
        saved, = self.search("Memory").hits
        capture = self.vault / a.path
        original = capture.read_bytes()
        capture.write_bytes(original + b"\ndamaged")
        with self.assertRaises((KnowflakeError, ValueError)):
            self.bundle.refresh_search(backend="sqlite")
        capture.write_bytes(original)
        reopened = cast(Any, Bundle(self.vault))
        self.assertEqual([h.citation for h in reopened.search("Memory", passages=True, backend="sqlite").hits],
                         [saved.citation])
        reopened.refresh_search(backend="sqlite")
        self.assertEqual([h.citation for h in reopened.search("Memory", passages=True, backend="sqlite").hits],
                         [saved.citation])

    def test_scope_rows_warnings_literals_and_read_only_search(self):
        selected = self.bundle.ingest(text="## Storage\n\n| Range | Value |\n| --- | --- |\n| storage | −25 to +75 °C |",
                                      title="Selected", source_id="selected", scope="excerpt")
        self.bundle.ingest(text="\n\n".join(f"storage storage storage {i} −10 to +50 °C" for i in range(40)),
                           title="Excluded", source_id="excluded")
        self.bundle.ingest(text="102_IN_38\n\nE0257.1\n\nX/E0257", title="Wrong identifiers", source_id="wrong")
        private = self.vault / "personal" / "note.md"
        private.parent.mkdir(exist_ok=True)
        private.write_text("storage private", encoding="utf-8")
        self.bundle.refresh_search(backend="sqlite")
        before = {p.relative_to(self.vault): p.read_bytes() for p in self.vault.rglob("*") if p.is_file()}
        hits = self.search("storage", source_id="selected", limit=5).hits
        self.assertTrue(hits)
        self.assertTrue(all(hit.capture_id == selected.capture_id for hit in hits))
        rows = [self.bundle.resolve(hit.citation) for hit in hits]
        self.assertIn(("| storage | −25 to +75 °C |", 1), [(row.text, row.row) for row in rows])
        self.assertEqual(self.search("storage", source_id="absent").hits, [])
        self.assertEqual(self.search("102-IN-38", source_id="wrong").hits, [])
        self.assertEqual(self.search("E0257", source_id="wrong").hits, [])
        self.assertNotIn("personal/note.md", {h.path for h in self.search("storage", personal=True, limit=100).hits})
        miss = self.search("no-such-token", source_id="selected")
        self.assertEqual(miss.hits, [])
        self.assertIn("excerpt: coverage of the source is partial", miss.warnings)
        self.cli("search", "storage", "--passages", "--backend", "sqlite", "--json")
        plain = self.cli("search", "no-such-token", "--passages", "--backend", "sqlite", check=False)
        structured = self.cli("search", "no-such-token", "--passages", "--backend", "sqlite", "--json", check=False)
        self.assertEqual(plain.returncode, 1)
        self.assertEqual((structured.returncode, json.loads(structured.stdout)["hits"]), (0, []))
        self.assertEqual({p.relative_to(self.vault): p.read_bytes() for p in self.vault.rglob("*") if p.is_file()}, before)

    def test_broken_preference_is_not_hidden_by_a_miss(self):
        a = self.bundle.ingest(text="Memory original", title="Manual", source_id="manual", edition="A")
        b = self.bundle.ingest(text="Memory revised", title="Manual", source_id="manual", edition="B")
        self.bundle.promote(b.capture_id)
        self.bundle.refresh_search(backend="sqlite")
        shutil.rmtree((self.vault / b.path).parent)
        with self.assertRaises(KnowflakeError) as broken:
            self.search("no-such-token", source_id="manual")
        self.assertEqual(broken.exception.code, "broken_preference")
        failed = self.cli("search", "no-such-token", "--passages", "--backend", "sqlite",
                          "--source-id", "manual", "--json", check=False)
        self.assertEqual((failed.returncode, json.loads(failed.stdout)["code"]), (1, "broken_preference"))
        # Explicit and historical selection do not require the missing preference.
        with self.assertRaises(KnowflakeError) as stale:
            self.search("Memory", capture_id=a.capture_id)
        self.assertEqual(stale.exception.code, "stale_index")
