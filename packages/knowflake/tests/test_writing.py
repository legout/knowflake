"""Alternate the installed CLI and Python API on the same bundle."""

import contextlib
import dataclasses
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast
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

    def test_source_selection_changed_address_and_cancellation(self):
        bundle = Bundle.init(self.vault)
        address = "https://example.org/manual"
        first = bundle.ingest(text="Blue: 12", title="Manual", source_id="manual", address=address)  # type: ignore[call-arg]
        repeat = bundle.ingest(text="Blue: 12", title="Manual", address=address)  # type: ignore[call-arg]
        self.assertEqual((repeat.status, repeat.source_id, repeat.capture_id),
                         ("reused", "manual", first.capture_id))
        before = self.snapshot()
        choice = bundle.ingest(text="Blue: 15", title="Manual", address=address)  # type: ignore[call-arg]
        self.assertEqual(choice.status, "needs_selection")
        self.assertFalse(choice.capture_id)
        self.assertFalse(choice.preferred)
        candidates = dataclasses.asdict(choice)["candidates"]
        self.assertEqual({candidate["source_id"] for candidate in candidates}, {"manual"})
        self.assertIn("Manual", json.dumps(candidates))
        self.assertEqual(self.snapshot(), before)

        cli = subprocess.run(["knowflake", "--vault", str(self.vault), "ingest", "-",
                              "--title", "Manual", "--address", address, "--json"],
                             input="Blue: 15", capture_output=True, text=True, timeout=15)
        self.assertEqual(cli.returncode, 3)
        result = json.loads(cli.stdout)
        self.assertEqual(result["status"], "needs_selection")
        self.assertEqual({candidate["source_id"] for candidate in result["candidates"]}, {"manual"})
        self.assertNotIn("?", cli.stderr)
        self.assertEqual(self.snapshot(), before)

        relocated = bundle.ingest(text="Blue: 12", title="Manual", source_id="manual",
                                  address="https://example.org/moved")  # type: ignore[call-arg]
        self.assertEqual((relocated.status, relocated.capture_id), ("reused", first.capture_id))
        self.assertEqual(bundle.read(first.path).metadata["source_address"], address)
        record = json.loads((self.vault / "sources" / "manual" / "source.json").read_text(encoding="utf-8"))
        self.assertEqual(record["addresses"], [{"address": address, "current": False},
                                               {"address": "https://example.org/moved", "current": True}])
        retry = bundle.ingest(text="Blue: 12", title="Manual", address=address)  # type: ignore[call-arg]
        self.assertEqual((retry.status, retry.source_id, retry.capture_id), ("reused", "manual", first.capture_id))
        self.assertEqual(bundle.read(first.path).metadata["source_address"], address)
        record = json.loads((self.vault / "sources" / "manual" / "source.json").read_text(encoding="utf-8"))
        self.assertEqual(record["addresses"], [{"address": address, "current": False},
                                               {"address": "https://example.org/moved", "current": True}])
        before = self.snapshot()
        record_only = bundle.ingest(text="Blue: 14", title="Manual",  # type: ignore[call-arg]
                                    address="https://example.org/moved")
        self.assertEqual(record_only.status, "needs_selection")
        self.assertEqual({c["source_id"] for c in dataclasses.asdict(record_only)["candidates"]}, {"manual"})
        self.assertEqual(self.snapshot(), before)
        moved = bundle.ingest(text="Blue: 15", title="Manual", source_id="manual",
                              address="https://example.org/moved")  # type: ignore[call-arg]
        self.assertEqual((moved.status, moved.source_id), ("created", "manual"))
        self.assertNotEqual(first.capture_id, moved.capture_id)
        old_capture = bundle.read(first.path)
        new_capture = bundle.read(moved.path)
        self.assertIn("Blue: 12", old_capture.body)
        self.assertIn("Blue: 15", new_capture.body)
        self.assertEqual(old_capture.metadata["source_address"], address)
        self.assertEqual(new_capture.metadata["source_address"], "https://example.org/moved")
        old_address = bundle.ingest(text="Blue: 16", title="Manual", address=address)  # type: ignore[call-arg]
        self.assertEqual(old_address.status, "needs_selection")
        self.assertEqual({c["source_id"] for c in dataclasses.asdict(old_address)["candidates"]}, {"manual"})

    def test_source_retry_ambiguity_and_independent_creation(self):
        bundle = Bundle.init(self.vault)
        original = self.root / "shared.txt"
        original.write_text("Shared evidence", encoding="utf-8")
        first = bundle.ingest(original, title="Shared", source_id="first")
        retry = bundle.ingest(original, title="Shared", source_id="first")
        self.assertEqual((retry.status, retry.capture_id), ("reused", first.capture_id))
        second = bundle.ingest(original, title="Shared", source_id="second")
        self.assertNotEqual(first.source_id, second.source_id)
        self.assertNotEqual(first.capture_id, second.capture_id)
        archived = [bundle.read(result.path).metadata["preserved_original"] for result in (first, second)]
        self.assertEqual(archived[0], archived[1])
        self.assertEqual((self.vault / cast(str, archived[0])).read_bytes(), b"Shared evidence")
        before = self.snapshot()
        ambiguous = bundle.ingest(original, title="Shared")  # type: ignore[call-arg]
        self.assertEqual(ambiguous.status, "needs_selection")
        self.assertEqual({c["source_id"] for c in dataclasses.asdict(ambiguous)["candidates"]},
                         {"first", "second"})
        self.assertEqual(self.snapshot(), before)
        for _ in range(2):
            result = bundle.ingest(original, title="Shared", new_source=True)  # type: ignore[call-arg]
            self.assertEqual(result.status, "created")
            self.assertNotIn(result.source_id, {first.source_id, second.source_id})
            first = result
        before = self.snapshot()
        with self.assertRaises(ValueError):
            bundle.ingest(original, title="Shared", source_id="first", new_source=True)  # type: ignore[call-arg]
        self.assertEqual(self.snapshot(), before)
        cli = subprocess.run(["knowflake", "--vault", str(self.vault), "ingest", str(original),
                              "--title", "Shared", "--source-id", "first", "--new-source", "--json"],
                             capture_output=True, text=True, timeout=15)
        self.assertEqual(cli.returncode, 2)
        self.assertEqual(self.snapshot(), before)
        # A mapped capture from main 688b2f9 stored no coverage when its mapping omitted it (D5, D10).
        older = self.root / "older.txt"
        older.write_text("Blue twelve", encoding="utf-8")
        mapping = self.root / "older-mapping.json"
        mapping.write_text(json.dumps({"schema_version": 1, "items": [
            {"kind": "text", "byte_range": [0, 11], "locations": [{"printed_label": "1"}]}]}), encoding="utf-8")
        made = bundle.ingest(older, metadata=mapping, title="Older", source_id="older")  # type: ignore[call-arg]
        capture = self.vault / made.path
        companion = json.loads(capture.with_name("capture.json").read_text(encoding="utf-8"))
        companion.pop("coverage", None)
        companion_bytes = (json.dumps(companion, indent=2, ensure_ascii=False) + "\n").encode()
        capture.with_name("capture.json").write_bytes(companion_bytes)
        capture.write_bytes(re.sub(rb"companion_sha256: \w+", b"companion_sha256: "
                                   + hashlib.sha256(companion_bytes).hexdigest().encode(), capture.read_bytes()))
        before = self.snapshot()
        for kwargs in ({"source_id": "older"}, {}):
            again = bundle.ingest(older, metadata=mapping, title="Older", **kwargs)  # type: ignore[call-arg]
            self.assertEqual((again.status, again.source_id, again.capture_id), ("reused", "older", made.capture_id))
            self.assertEqual(self.snapshot(), before)

    def test_candidate_visibility_and_safe_display(self):
        bundle = Bundle.init(self.vault)
        address = "https://example.org/shared"
        bundle.ingest(text="Public evidence", title="Public manual", source_id="public", address=address)  # type: ignore[call-arg]
        hidden = self.vault / "personal" / "secret-name.md"
        hidden.parent.mkdir(exist_ok=True)
        hidden.write_text("---\ntitle: Secret title\nsource_id: hidden\n"
                          "source_uri: https://example.org/shared\n---\n\nPrivate evidence", encoding="utf-8")
        history = self.vault / "sources" / ".history" / "old.md"
        history.parent.mkdir()
        history.write_text("---\ntitle: History title\nsource_id: retired\n"
                           "source_uri: https://example.org/shared\n---\n\nRetired evidence", encoding="utf-8")
        private = self.vault / "personal" / "private-source"
        private.mkdir()
        (private / "source.json").write_text(json.dumps({
            "schema_version": 1, "source_id": "alias", "title": "Alias title",
            "addresses": [{"address": address, "current": True}]}), encoding="utf-8")
        (self.vault / "sources" / "alias").symlink_to(private, target_is_directory=True)
        before = self.snapshot()
        choice = bundle.ingest(text="Changed evidence", title="Public manual", address=address)  # type: ignore[call-arg]
        self.assertEqual(choice.status, "needs_selection")
        candidates = dataclasses.asdict(choice)["candidates"]
        self.assertEqual({c["source_id"] for c in candidates}, {"public"})
        rendered = json.dumps(candidates)
        for secret in ("hidden", "Secret title", "secret-name", "retired", "History title", "alias",
                       "Alias title", str(self.root)):
            self.assertNotIn(secret, rendered)
        self.assertEqual(self.snapshot(), before)
        unsafe = "https://user:password@example.org/shared?token=secret-token"
        cli = subprocess.run(["knowflake", "--vault", str(self.vault), "ingest", "-",
                              "--title", "Public manual", "--address", unsafe, "--json"],
                             input="Changed evidence", capture_output=True, text=True, timeout=15)
        self.assertNotIn("password", cli.stdout + cli.stderr)
        self.assertNotIn("secret-token", cli.stdout + cli.stderr)
        self.assertNotIn(str(self.root), cli.stdout + cli.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_legacy_bundle_id_only_after_confirmed_intake(self):
        bundle = Bundle.init(self.vault)
        first = bundle.capture("Manual", "Old content", source_id="manual",
                               source="https://example.org/manual")
        descriptor = self.vault / "bundle.json"
        descriptor.unlink()
        before = self.snapshot()
        bundle = Bundle(self.vault)
        self.assertIn("Old content", bundle.read(first.path).body)
        selection = bundle.ingest(text="Changed content", title="Manual",  # type: ignore[call-arg]
                                  address="https://example.org/manual")  # type: ignore[call-arg]
        self.assertEqual(selection.status, "needs_selection")
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(descriptor.exists())
        confirmed = bundle.ingest(text="Changed content", title="Manual", source_id="manual",
                                  address="https://example.org/manual")  # type: ignore[call-arg]
        self.assertEqual(confirmed.status, "created")
        identity = json.loads(descriptor.read_text(encoding="utf-8"))["bundle_id"]
        self.assertTrue(identity)
        Bundle(self.vault).read(first.path)
        self.assertEqual(json.loads(descriptor.read_text(encoding="utf-8"))["bundle_id"], identity)

    def test_mapped_original_remains_available_after_inputs_are_removed(self):
        for case in ("fresh", "legacy", "interrupted"):
            with self.subTest(case=case):
                self.vault = self.root / case / "knowledge"
                self.check_mapped_original(legacy=case != "fresh", interrupted=case == "interrupted")

    def check_mapped_original(self, legacy, interrupted):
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
        legacy_archive = None
        if legacy:  # An original archived by an earlier capture is reused where it lies (D1, B7).
            earlier = bundle.capture("Manual (earlier)", "Earlier capture", source="https://example.com/manual",
                                     original=original, archive_original=True)
            legacy_path = bundle.read(earlier.path).metadata["preserved_original"]
            assert isinstance(legacy_path, str)
            legacy_archive = self.vault / legacy_path
            self.assertEqual(legacy_archive.read_bytes(), original_bytes)
        if interrupted:  # An earlier copy attempt failed after creating the digest directory (D5).
            (self.vault / "_raw" / "sha256" / hashlib.sha256(original_bytes).hexdigest()).mkdir(parents=True)
        result = bundle.ingest(original, reading_copy=reading, metadata=mapping,  # type: ignore[call-arg]
                               title="Manual", source_id="manual")
        self.assertEqual(result.status, "created")
        capture = bundle.read(result.path)
        archive_path = capture.metadata["preserved_original"]
        assert isinstance(archive_path, str)
        archive = self.vault / archive_path
        if legacy_archive is not None:
            self.assertEqual(archive, legacy_archive)
        copies = [p for p in (self.vault / "_raw").rglob("*") if p.is_file() and p.read_bytes() == original_bytes]
        self.assertEqual(copies, [archive])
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
            evidence = cast(Any, bundle.resolve(hit.citation))
            self.assertEqual(evidence.text, quotation)
            self.assertIn({"pdf_page": page, "printed_label": label}, evidence.locations)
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
        pending, = (self.vault / "sources" / "manual").rglob("capture.md")
        match = re.search(r'^capture_id:\s*["\']?([0-9a-f-]+)', pending.read_text(), re.MULTILINE)
        self.assertIsNotNone(match)
        assert match is not None
        pending_id = match.group(1)
        with self.assertRaises((ValueError, OSError)):
            cast(Any, bundle).promote(pending_id)
        record = json.loads((pending.parent.parent / "source.json").read_text())
        self.assertNotEqual(record.get("preferred_capture_id"), pending_id)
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

        # Finalization (source record, then overview) is part of intake: a stop there keeps the guard.
        notes = self.root / "notes.md"
        notes.write_text("Final dependable notes", encoding="utf-8")
        for sid, stage in (("record-stop", "source.json"), ("overview-stop", "index.md")):
            folder = self.vault / "sources" / sid

            def fail_finalization(src, dst, folder=folder, stage=stage):
                # The record is created without os.replace; the overview only after the preference.
                record = folder / "source.json"
                if Path(dst) == folder / stage and (stage == "source.json" or record.exists()
                                                    and "preferred_capture_id" in json.loads(record.read_text())):
                    raise OSError("simulated full disk during finalization")
                return real_replace(src, dst)

            with patch("os.replace", side_effect=fail_finalization):
                stopped_at = bundle.ingest(notes, title="Notes", source_id=sid)  # type: ignore[call-arg]
            self.assertEqual(stopped_at.status, "incomplete")
            pending_id = stopped_at.capture_id
            with self.assertRaises(ValueError):
                cast(Any, bundle).promote(pending_id)
            if stage == "index.md":  # A preference to an unfinished capture is not current.
                with self.assertRaises(ValueError):
                    bundle.search("dependable", passages=True, source_id=sid)
            retry = bundle.ingest(notes, title="Notes", source_id=sid)  # type: ignore[call-arg]
            self.assertEqual((retry.status, retry.capture_id, retry.preferred), ("reused", pending_id, True))
            overview = (folder / "index.md").read_text()
            self.assertIn(f"Preferred capture: `{pending_id}`", overview)
            self.assertNotIn("not found", overview)
            hit, = bundle.search("dependable", passages=True, source_id=sid).hits
            assert hit.citation is not None
            self.assertEqual(bundle.resolve(hit.citation).text, "Final dependable notes")
            cast(Any, bundle).promote(pending_id)

    def test_original_availability_and_explicit_verification(self):
        bundle = cast(Any, Bundle.init(self.vault))
        original = self.root / "manual.pdf"
        original.write_bytes(synthetic_manual())
        reading = self.root / "manual.md"
        reading.write_text("Verifiable original evidence", encoding="utf-8")
        result = bundle.ingest(original, reading_copy=reading, title="Manual", source_id="manual")
        hit, = bundle.search("Verifiable", passages=True, source_id="manual").hits
        citation = hit.citation
        self.assertIsNotNone(citation)
        archive = self.vault / bundle.read(result.path).metadata["preserved_original"]
        original.unlink()

        def check(status):
            evidence = bundle.resolve(citation, verify=True)
            cli = json.loads(self.cli("evidence", citation, "--verify", "--json"))
            self.assertEqual(evidence.text, "Verifiable original evidence")
            self.assertEqual(evidence.original_status, status)
            self.assertTrue(evidence.verified_now)
            self.assertEqual(cli["text"], evidence.text)
            self.assertEqual(cli["original_status"], status)
            self.assertTrue(cli["verified_now"])

        check("available")
        archive.write_bytes(b"damaged original")
        check("damaged")
        archive.unlink()
        check("missing")

    def test_prohibited_original_is_not_copied_on_python_and_cli(self):
        bundle = cast(Any, Bundle.init(self.vault))
        original = self.root / "manual.pdf"
        original.write_bytes(synthetic_manual())
        reading = self.root / "manual.md"
        reading.write_text("Restricted archival evidence", encoding="utf-8")
        result = bundle.ingest(original, reading_copy=reading, title="Python", source_id="python",
                               archive_original=False)
        self.assertEqual(result.status, "created")
        cli_result = json.loads(self.cli("ingest", str(original), "--reading-copy", str(reading),
                                          "--title", "CLI", "--source-id", "cli",
                                          "--no-archive-original", "--json"))
        self.assertEqual(cli_result["status"], "created")
        original.unlink()
        for source in ("python", "cli"):
            hit, = bundle.search("Restricted", passages=True, source_id=source).hits
            evidence = bundle.resolve(hit.citation, verify=True)
            self.assertEqual(evidence.text, "Restricted archival evidence")
            self.assertEqual(evidence.original_status, "not_archived")
            self.assertTrue(evidence.verified_now)
            cli = json.loads(self.cli("evidence", hit.citation, "--verify", "--json"))
            self.assertEqual(cli["original_status"], "not_archived")
            self.assertEqual(cli["text"], evidence.text)
            self.assertTrue(cli["verified_now"])
        self.assertFalse(any(p.is_file() for p in (self.vault / "_raw").rglob("*")))

    def test_unmapped_excerpt_and_missing_page_are_searchable_gaps(self):
        bundle = cast(Any, Bundle.init(self.vault))
        original = self.root / "manual.pdf"
        original.write_bytes(synthetic_manual())
        reading = self.root / "manual.md"
        reading.write_text("1. Blue: 12 minutes\n\n1. Green: 20 minutes", encoding="utf-8")
        mapping = self.root / "mapping.json"
        mapping.write_text(json.dumps({
            "schema_version": 1, "capture_scope": "excerpt",
            "coverage": {"page_count": 8, "pages": [
                *[{"pdf_page": p, "status": "blank", "method": "manual"} for p in (1, 2, 4, 5, 6, 8)],
                {"pdf_page": 3, "status": "text", "method": "native"}]},
            "items": [{"kind": "text", "byte_range": [0, 19],
                       "locations": [{"pdf_page": 3, "printed_label": "1"}]}],
        }), encoding="utf-8")
        result = bundle.ingest(original, reading_copy=reading, metadata=mapping,
                               title="Manual", source_id="manual")
        self.assertEqual(result.status, "created")
        self.assertTrue(result.warnings)
        cli_result = json.loads(self.cli("ingest", str(original), "--reading-copy", str(reading),
                                          "--metadata", str(mapping), "--title", "Manual",
                                          "--source-id", "cli-manual", "--json"))
        self.assertEqual(cli_result["status"], "created")
        self.assertTrue(cli_result["warnings"])
        companion = json.loads((self.vault / result.path).with_name("capture.json").read_text())

        def gaps(coverage):
            if dataclasses.is_dataclass(coverage) and not isinstance(coverage, type):
                coverage = dataclasses.asdict(coverage)
            coverage = cast(dict[str, Any], coverage)
            self.assertEqual(coverage["page_count"], 8)
            pages = {p["pdf_page"]: p["status"] for p in coverage["pages"]}
            return {p for p in range(1, 9) if p not in pages or pages[p] == "unknown"}

        for coverage in (result.coverage, cli_result["coverage"], companion["coverage"]):
            self.assertEqual(gaps(coverage), {7})
        cli_hits = json.loads(self.cli("search", "Green", "--passages", "--source-id", "cli-manual", "--json"))
        self.assertEqual(len(cli_hits["hits"]), 1)
        hit, = bundle.search("Green", passages=True, source_id="manual").hits
        evidence = bundle.resolve(hit.citation)
        self.assertEqual(evidence.text, "1. Green: 20 minutes")
        self.assertFalse(evidence.locations)
        cli = json.loads(self.cli("evidence", hit.citation, "--json"))
        self.assertFalse(cli["locations"])
        self.assertEqual(cli["text"], evidence.text)

    def test_explicit_incomplete_preference_retains_gap_after_complete_intake(self):
        bundle = cast(Any, Bundle.init(self.vault))
        original = self.root / "manual.pdf"
        original.write_bytes(synthetic_manual())
        reading = self.root / "manual.md"
        reading.write_text("1. Blue: 12 minutes", encoding="utf-8")
        mapping = self.root / "mapping.json"
        def write_mapping(include_seven):
            pages = [{"pdf_page": p, "status": "text" if p == 3 else "blank", "method": "native"}
                     for p in range(1, 9) if include_seven or p != 7]
            mapping.write_text(json.dumps({"schema_version": 1, "capture_scope": "full",
                "coverage": {"page_count": 8, "pages": pages},
                "items": [{"kind": "text", "byte_range": [0, 19],
                           "locations": [{"pdf_page": 3}]}]}), encoding="utf-8")
        write_mapping(False)
        incomplete = bundle.ingest(original, reading_copy=reading, metadata=mapping,
                                   title="Manual", source_id="manual")
        self.assertEqual(incomplete.status, "created")
        self.assertTrue(incomplete.warnings)
        record = self.vault / "sources" / "manual" / "source.json"
        self.assertNotIn("preferred_capture_id", json.loads(record.read_text()))
        self.cli("promote", incomplete.capture_id, "--json")
        self.assertEqual(json.loads(record.read_text())["preferred_capture_id"], incomplete.capture_id)

        def assert_visible_coverage_warning():
            inspection = self.cli("source", "manual")
            self.assertRegex(inspection.lower(),
                r"(?:\b(?:coverage|pages?)\b[^\n]*\b(?:incomplete|gaps?|missing|unaccounted|partial|failed|unknown|not captured)\b"
                r"|\b(?:incomplete|gaps?|missing|unaccounted|partial|failed|unknown|not captured)\b[^\n]*\b(?:coverage|pages?)\b)")

        assert_visible_coverage_warning()
        write_mapping(True)
        complete = bundle.ingest(original, reading_copy=reading, metadata=mapping,
                                 title="Manual", source_id="manual")
        self.assertNotEqual(incomplete.capture_id, complete.capture_id)
        self.assertEqual(json.loads(record.read_text())["preferred_capture_id"], incomplete.capture_id)
        assert_visible_coverage_warning()
        hit, = bundle.search("Blue", passages=True, source_id="manual").hits
        self.assertEqual(hit.capture_id, incomplete.capture_id)
        companion = json.loads((self.vault / incomplete.path).with_name("capture.json").read_text())
        pages = {p["pdf_page"]: p["status"] for p in companion["coverage"]["pages"]}
        self.assertTrue(7 not in pages or pages[7] == "unknown")
        cli = json.loads(self.cli("search", "Blue", "--passages", "--source-id", "manual", "--json"))
        self.assertEqual(cli["hits"][0]["citation"], hit.citation)
        self.assertEqual(bundle.resolve(hit.citation).text, "1. Blue: 12 minutes")

        # Confirmed blank pages without contradictory text are accounted for: preferred at once.
        consistent = bundle.ingest(original, reading_copy=reading, metadata=mapping,
                                   title="Manual", source_id="consistent")
        self.assertTrue(consistent.preferred)
        # Text mapped to a page reported blank is an inconsistent mapping: kept, never automatic.
        data = json.loads(mapping.read_text())
        data["items"][0]["locations"] = [{"pdf_page": 1}]
        mapping.write_text(json.dumps(data), encoding="utf-8")
        contradicted = bundle.ingest(original, reading_copy=reading, metadata=mapping,
                                     title="Manual", source_id="contradicted")
        self.assertFalse(contradicted.preferred)
        mismatch = [w for w in contradicted.warnings if "blank" in w]
        self.assertTrue(mismatch)
        self.assertNotIn("preferred_capture_id",
                         json.loads((self.vault / "sources" / "contradicted" / "source.json").read_text()))
        bundle.promote(contradicted.capture_id)
        inspected, = bundle.source("contradicted").captures
        self.assertTrue(set(mismatch) <= set(inspected.warnings))
        hit, = bundle.search("Blue", passages=True, source_id="contradicted").hits
        self.assertTrue(set(mismatch) <= set(hit.warnings))
        self.assertIn(mismatch[0], self.cli("source", "contradicted"))

        # The same contradiction through a supplied CSV row location (D3, D4, D9).
        (self.root / "limits.csv").write_text("code,limit\n0012,12\n", encoding="utf-8")
        data["items"] = [{"kind": "text", "byte_range": [0, 19], "locations": [{"pdf_page": 3}]},
                         {"kind": "table", "path": "limits.csv", "locations": [{"pdf_page": 3}],
                          "rows": [{"row": 1, "locations": [{"pdf_page": 1}]}]}]
        mapping.write_text(json.dumps(data), encoding="utf-8")
        row_contradicted = bundle.ingest(original, reading_copy=reading, metadata=mapping, assets=["limits.csv"],
                                         title="Manual", source_id="row-contradicted")
        self.assertFalse(row_contradicted.preferred)
        mismatch = [w for w in row_contradicted.warnings if "blank" in w]
        self.assertTrue(mismatch)
        self.assertNotIn("preferred_capture_id",
                         json.loads((self.vault / "sources" / "row-contradicted" / "source.json").read_text()))
        bundle.promote(row_contradicted.capture_id)
        inspected, = bundle.source("row-contradicted").captures
        self.assertTrue(set(mismatch) <= set(inspected.warnings))
        hit, = bundle.search("0012", passages=True, source_id="row-contradicted").hits
        self.assertTrue(set(mismatch) <= set(hit.warnings))
        self.assertTrue(set(mismatch) <= set(bundle.resolve(hit.citation).warnings))

        # A supplied mapping that locates nothing keeps its warning: kept, never automatic.
        plain = self.root / "plain.txt"
        plain.write_text("Blue twelve", encoding="utf-8")
        mapping.write_text(json.dumps({"schema_version": 1, "items": []}), encoding="utf-8")
        unlocated = bundle.ingest(plain, metadata=mapping, title="Plain", source_id="unlocated")
        self.assertFalse(unlocated.preferred)
        located = [w for w in unlocated.warnings if "location" in w]
        self.assertTrue(located)
        bundle.promote(unlocated.capture_id)
        inspected, = bundle.source("unlocated").captures
        self.assertTrue(set(located) <= set(inspected.warnings))
        hit, = bundle.search("Blue", passages=True, source_id="unlocated").hits
        self.assertTrue(set(located) <= set(hit.warnings))
        # The same text original without a mapping is accounted for: preferred at once.
        self.assertTrue(bundle.ingest(plain, title="Plain", source_id="unmapped").preferred)

    def test_retry_after_archive_and_capture_publication_interruptions(self):
        for stage in ("archive", "capture"):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as temp:
                vault = Path(temp) / "knowledge"
                bundle = cast(Any, Bundle.init(vault))
                bundle.ingest(text="Earlier dependable evidence", title="Earlier", source_id="earlier")
                old, = bundle.search("dependable", passages=True, source_id="earlier").hits
                original = Path(temp) / "manual.pdf"
                original.write_bytes(synthetic_manual())
                reading = Path(temp) / "manual.md"
                reading.write_text("New searchable evidence", encoding="utf-8")
                real_replace = os.replace
                stopped = False

                def stop_after_publication(src, dst, *, vault=vault, stage=stage, real_replace=real_replace):
                    nonlocal stopped
                    target = Path(dst)
                    relative = target.relative_to(vault) if target.is_relative_to(vault) else None
                    matches = (relative is not None and
                               ((stage == "archive" and relative.parts[0] == "_raw" and
                                 target.name.startswith("original.")) or
                                (stage == "capture" and relative.parts[0] == "sources" and
                                 target.name == "capture.md")))
                    result = real_replace(src, dst)
                    if matches and not stopped:
                        stopped = True
                        raise OSError("simulated interruption after publication")
                    return result

                with patch("os.replace", side_effect=stop_after_publication):
                    try:
                        interrupted = bundle.ingest(original, reading_copy=reading,
                                                    title="Manual", source_id="manual")
                    except OSError:
                        pass
                    else:
                        self.assertEqual(interrupted.status, "incomplete")
                self.assertTrue(stopped, f"interruption must reach {stage} publication")
                self.assertEqual(bundle.resolve(old.citation).text, "Earlier dependable evidence")
                retry = bundle.ingest(original, reading_copy=reading, title="Manual", source_id="manual")
                self.assertIn(retry.status, ("created", "reused"))
                hit, = bundle.search("searchable", passages=True, source_id="manual").hits
                self.assertEqual(bundle.resolve(hit.citation).text, "New searchable evidence")
                archive = bundle.read(retry.path).metadata["preserved_original"]
                self.assertEqual((vault / archive).read_bytes(), original.read_bytes())
                digest = hashlib.sha256(original.read_bytes()).hexdigest()
                self.assertEqual(len(list((vault / "_raw" / "sha256" / digest).glob("original.*"))), 1)

    def test_figure_and_page_spanning_text_survive_relocation(self):
        self.check_figure_and_page_spanning_text_survive_relocation(inline=False)

    def test_inline_figure_and_page_spanning_text_survive_relocation(self):
        self.check_figure_and_page_spanning_text_survive_relocation(inline=True)

    def check_figure_and_page_spanning_text_survive_relocation(self, inline):
        bundle = cast(Any, Bundle.init(self.vault))
        inputs = self.root / "input"
        (inputs / "images").mkdir(parents=True)
        image = b"\x89PNG\r\n\x1a\nsynthetic-image-A"
        (inputs / "images" / "a.png").write_bytes(image)
        plot = b"\x89PNG\r\n\x1a\nsynthetic-plot"
        (inputs / "images" / "plot(1).png").write_bytes(plot)
        nested_plot = b"\x89PNG\r\n\x1a\nsynthetic-plot-rev"
        (inputs / "images" / "plot(rev(1)).png").write_bytes(nested_plot)
        original = inputs / "manual.pdf"
        original.write_bytes(synthetic_manual())
        figure_line = ("Before diagram ![Layout](images/a.png) after diagram."
                       if inline else "![Layout](images/a.png)")
        text = ("# System\n\nOuter marker.\n\n## Limits\n\n1. Blue: 12 minutes\n\n"
                f"1. Green: 20 minutes\n\n{figure_line}\n\nFigure 1: Layout\n\n"
                "![Plot](images/plot(1).png)\n\n"
                "Revised ![Rev](images/plot(rev(1)).png) inline.\n\n"
                "Across two pages: exact continuation.\n\n## Other\n\nUnrelated marker.")
        reading = inputs / "manual.md"
        reading.write_text(text, encoding="utf-8")
        def span(s):
            start = len(text[:text.index(s)].encode())
            return [start, start + len(s.encode())]
        mapping = inputs / "mapping.json"
        mapping.write_text(json.dumps({
            "schema_version": 1, "capture_scope": "full",
            "coverage": {"page_count": 8, "pages": [
                {"pdf_page": n, "status": "visual_only" if n == 8 else "text", "method": "manual"}
                for n in range(1, 9)]},
            "items": [
                {"kind": "text", "byte_range": span("1. Blue: 12 minutes"),
                 "locations": [{"pdf_page": 3, "printed_label": "1"}]},
                {"kind": "text", "byte_range": span("1. Green: 20 minutes"),
                 "locations": [{"pdf_page": 7, "printed_label": "5"}]},
                {"kind": "figure", "byte_range": span("![Layout](images/a.png)"),
                 "path": "images/a.png", "label": "Figure 1",
                 "caption_range": span("Figure 1: Layout"), "locations": [{"pdf_page": 8}]},
                {"kind": "text", "byte_range": span("Figure 1: Layout"),
                 "locations": [{"pdf_page": 8}]},
                {"kind": "figure", "byte_range": span("![Plot](images/plot(1).png)"),
                 "path": "images/plot(1).png", "locations": [{"pdf_page": 8}]},
                {"kind": "figure", "byte_range": span("![Rev](images/plot(rev(1)).png)"),
                 "path": "images/plot(rev(1)).png", "locations": [{"pdf_page": 8}]},
                {"kind": "text", "byte_range": span("Across two pages: exact continuation."),
                 "locations": [{"pdf_page": 7}, {"pdf_page": 8}]},
            ]}), encoding="utf-8")
        result = bundle.ingest(original, reading_copy=reading, metadata=mapping, assets=["images/a.png", "images/plot(1).png",
                                                                                   "images/plot(rev(1)).png"],
                               title="Manual", source_id="manual", edition="A")
        self.assertEqual(result.status, "created")
        shutil.rmtree(inputs)
        moved = self.root / "relocated"
        shutil.move(self.vault, moved)
        self.vault = moved
        bundle = cast(Any, Bundle(moved))
        capture = bundle.read(result.path)
        embed = re.search(r"!\[Layout\]\(([^)]+)\)", capture.body)
        self.assertIsNotNone(embed)
        assert embed is not None
        retained = (moved / result.path).parent / embed.group(1)
        self.assertTrue(retained.resolve().is_relative_to(moved.resolve()))
        self.assertEqual(retained.read_bytes(), image)
        if inline:
            self.assertIn("Before diagram ", capture.body)
            self.assertIn(" after diagram.", capture.body)
            self.assertIn("Before diagram " + embed.group(0) + " after diagram.", capture.body)
        for query, quotation, locations in (
            ("Blue", "1. Blue: 12 minutes", [{"pdf_page": 3, "printed_label": "1"}]),
            ("Green", "1. Green: 20 minutes", [{"pdf_page": 7, "printed_label": "5"}]),
            ("continuation", "Across two pages: exact continuation.", [{"pdf_page": 7}, {"pdf_page": 8}]),
            ("Layout", "Figure 1: Layout", [{"pdf_page": 8}]),
        ):
            hits = bundle.search(query, passages=True, source_id="manual").hits
            candidates = [h for h in hits if bundle.resolve(h.citation).text == quotation]
            self.assertEqual(len(candidates), 1)
            evidence = bundle.resolve(candidates[0].citation, verify=True)
            cli = json.loads(self.cli("evidence", candidates[0].citation, "--verify", "--json"))
            self.assertEqual((evidence.text, cli["text"]), (quotation, quotation))
            for location in locations:
                self.assertIn(location, evidence.locations)
                self.assertIn(location, cli["locations"])
        hits = bundle.search("Figure 1", passages=True, source_id="manual").hits
        self.assertTrue(hits)
        companion = json.loads((moved / result.path).with_name("capture.json").read_text())
        figure_ids = {p["passage_id"] for p in companion["passages"] if p["kind"] == "figure"}
        figure = next(h for h in hits if h.citation.rsplit("/", 1)[-1] in figure_ids)
        self.assertIn({"pdf_page": 8}, bundle.resolve(figure.citation, verify=True).locations)
        self.assertNotIn("12 volts", bundle.resolve(figure.citation, verify=True).text)
        baseline = json.loads(self.cli("evidence", figure.citation, "--verify", "--json"))
        plot_ids = [p["passage_id"] for p in companion["passages"]
                    if p["kind"] == "figure" and p["passage_id"] not in {figure.citation.rsplit("/", 1)[-1]}]
        self.assertEqual(len(plot_ids), 2)
        plot_evidence = [bundle.resolve(figure.citation.rsplit("/", 1)[0] + "/" + i, verify=True) for i in plot_ids]
        for evidence, quotation, name, data in zip(
                plot_evidence, ("![Plot](images/plot(1).png)", "![Rev](images/plot(rev(1)).png)"),
                ("plot(1).png", "plot(rev(1)).png"), (plot, nested_plot), strict=True):
            self.assertEqual(evidence.text, quotation)
            self.assertIn({"pdf_page": 8}, evidence.locations)
            self.assertEqual(evidence.figure_status, "available")
            self.assertEqual(((moved / result.path).parent / "images" / name).read_bytes(), data)
        self.assertEqual(bundle.resolve(figure.citation, verify=True).figure_status, "available")
        self.assertEqual(baseline["figure_status"], "available")
        relative_asset = retained.relative_to(moved)
        for damage in ("changed", "missing"):
            with self.subTest(damage=damage):
                copy = self.root / damage
                shutil.copytree(moved, copy)
                target = copy / relative_asset
                if damage == "changed":
                    target.write_bytes(b"corrupted image")
                else:
                    target.unlink()
                run = subprocess.run(["knowflake", "--vault", str(copy), "evidence", figure.citation,
                                      "--verify", "--json"], capture_output=True, text=True, timeout=15)
                if run.returncode == 0:
                    self.assertNotEqual(json.loads(run.stdout), baseline,
                                        "damaged image must not repeat intact verified success")
                else:
                    self.assertNotIn("Traceback", run.stderr)

    def test_context_is_separate_from_exact_quote_on_python_and_cli(self):
        bundle = cast(Any, Bundle.init(self.vault))
        text = ("# System\n\nOuter marker.\n\n## Limits\n\nPrevious sentence.\n\n"
                "Target exact quote.\n\nFollowing sentence.\n\n# Other\n\nUnrelated marker.")
        bundle.ingest(text=text, title="Manual", source_id="context")
        hit, = bundle.search("Target exact", passages=True, source_id="context").hits
        bundle.ingest(text="# System\n\nOther capture marker.", title="Manual", source_id="context")
        for scope in ("section", "parent", "neighbors"):
            with self.subTest(scope=scope):
                result = bundle.context(hit.citation, scope=scope)
                cli = json.loads(self.cli("context", hit.citation, "--scope", scope, "--json"))
                self.assertEqual((result.citation, result.text, result.scope),
                                 (hit.citation, "Target exact quote.", scope))
                self.assertEqual((cli["citation"], cli["text"], cli["scope"]),
                                 (hit.citation, "Target exact quote.", scope))
                self.assertEqual(result.context, cli["context"])
                context = cli["context"]
                self.assertNotIn("Other capture marker.", json.dumps(context))
                if scope == "neighbors":
                    self.assertIn("Previous sentence.", context["before"])
                    self.assertIn("Following sentence.", context["after"])
                else:
                    self.assertIn("Target exact quote.", context)
                    self.assertIn("Previous sentence.", context)
                    self.assertNotIn("Unrelated marker.", context)
                    if scope == "parent":
                        self.assertIn("Outer marker.", context)
                    else:
                        self.assertNotIn("Outer marker.", context)

    def test_changed_figure_creates_new_capture_without_rewriting_old(self):
        bundle = cast(Any, Bundle.init(self.vault))
        inputs = self.root / "input"
        inputs.mkdir()
        original = inputs / "manual.pdf"
        original.write_bytes(synthetic_manual())
        reading = inputs / "manual.md"
        reading.write_text("![Figure](a.png)\n\nFigure 1: Layout", encoding="utf-8")
        image = inputs / "a.png"
        image.write_bytes(b"first synthetic figure")
        first = bundle.ingest(original, reading_copy=reading, assets=["a.png"],
                              title="Manual", source_id="manual")
        first_dir = (self.vault / first.path).parent
        repeat = bundle.ingest(original, reading_copy=reading, assets=["a.png"], title="Manual")
        self.assertEqual((repeat.status, repeat.source_id, repeat.capture_id),
                         ("reused", "manual", first.capture_id))
        saved = {p.relative_to(first_dir): p.read_bytes() for p in first_dir.rglob("*") if p.is_file()}
        image.write_bytes(b"second synthetic figure")
        second = bundle.ingest(original, reading_copy=reading, assets=["a.png"],
                               title="Manual", source_id="manual")
        self.assertNotEqual(first.capture_id, second.capture_id)
        self.assertEqual({p.relative_to(first_dir): p.read_bytes() for p in first_dir.rglob("*") if p.is_file()}, saved)
        self.assertTrue(any(p.read_bytes() == b"second synthetic figure"
                            for p in (self.vault / second.path).parent.rglob("*") if p.is_file()))

    def test_unauthorized_assets_are_not_read_or_fetched(self):
        bundle = cast(Any, Bundle.init(self.vault))
        inputs = self.root / "input"
        inputs.mkdir()
        outside = self.root / "secret.png"
        outside.write_bytes(b"unrelated private bytes")
        (inputs / "escape.png").symlink_to(outside)
        reading = inputs / "manual.md"
        original = inputs / "manual.pdf"
        original.write_bytes(synthetic_manual())
        for index, (reference, assets) in enumerate((
            ("../secret.png", ["../secret.png"]),
            (outside.as_posix(), [outside.as_posix()]),
            ("escape.png", ["escape.png"]),
            ("https://example.invalid/a.png", ["https://example.invalid/a.png"]),
        )):
            with self.subTest(reference=reference):
                reading.write_text(f"![image]({reference})", encoding="utf-8")
                real_read = Path.read_bytes
                def guarded_read(path, real_read=real_read):
                    if path.resolve() == outside.resolve():
                        raise AssertionError("read outside authorized input")
                    return real_read(path)
                with patch.object(Path, "read_bytes", guarded_read), \
                     patch("socket.socket", side_effect=AssertionError("unexpected network access")):
                    try:
                        result = bundle.ingest(original, reading_copy=reading, assets=assets,
                                               title="Manual", source_id=f"denied-{index}")
                    except (ValueError, OSError):
                        pass
                    else:
                        self.assertNotIn(result.status, ("created", "reused"))
        reading.write_text("![image](../secret.png)", encoding="utf-8")
        run = subprocess.run(["knowflake", "--vault", str(self.vault), "ingest", str(original),
                              "--reading-copy", str(reading), "--title", "Manual",
                              "--source-id", "unauthorized", "--json"],
                             capture_output=True, text=True, timeout=15)
        self.assertNotIn("unrelated private bytes", run.stdout)
        self.assertFalse(any(p.is_file() and p.read_bytes() == outside.read_bytes()
                             for p in self.vault.rglob("*")))

    def test_forbidden_references_never_open_unrelated_file(self):
        Bundle.init(self.vault)
        inputs = self.root / "input"
        inputs.mkdir()
        original = inputs / "manual.pdf"
        original.write_bytes(synthetic_manual())
        outside = self.root / "secret.png"
        outside.write_bytes(b"synthetic private bytes")
        (inputs / "escape.png").symlink_to(outside)
        reading = inputs / "manual.md"
        mapping = inputs / "mapping.json"
        script = '''
import json, os, sys
from knowflake import Bundle
vault, original, reading, mapping, outside, asset, source = sys.argv[1:]
def audit(event, args):
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)) and os.path.realpath(args[0]) == outside:
        print("FORBIDDEN_OPEN", flush=True)
        raise OSError("forbidden file read")
    if event in ("socket.connect", "socket.getaddrinfo"):
        print("NETWORK_ATTEMPT", flush=True)
        raise OSError("forbidden network access")
sys.addaudithook(audit)
try:
    kwargs = {"assets": [asset]} if asset else {}
    result = Bundle(vault).ingest(original, reading_copy=reading, metadata=mapping, title="Manual", source_id=source, **kwargs)
except (OSError, ValueError):
    print("REJECTED")
else:
    print(json.dumps({"status": result.status}))
'''
        for index, (reference, explicit) in enumerate((
            ("../secret.png", True), (str(outside), True), ("escape.png", True),
            ("https://example.invalid/a.png", True), ("../secret.png", False),
            ("escape.png", False), ("https://example.invalid/a.png", False),
        )):
            with self.subTest(reference=reference, explicit=explicit):
                text = f"![image]({reference})"
                reading.write_text(text, encoding="utf-8")
                mapping.write_text(json.dumps({"schema_version": 1, "capture_scope": "excerpt",
                    "items": [{"kind": "figure", "byte_range": [0, len(text.encode())],
                               "path": reference}]}), encoding="utf-8")
                run = subprocess.run([sys.executable, "-c", script, str(self.vault), str(original),
                                      str(reading), str(mapping), str(outside.resolve()),
                                      reference if explicit else "", f"denied-{index}"],
                                     capture_output=True, text=True, timeout=15)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertNotIn("FORBIDDEN_OPEN", run.stdout)
                self.assertNotIn("NETWORK_ATTEMPT", run.stdout)
                if explicit and "REJECTED" not in run.stdout:
                    self.assertNotIn(json.loads(run.stdout.splitlines()[-1])["status"], ("created", "reused"))

    def test_interrupted_asset_read_preserves_old_evidence_and_retry(self):
        for stage, opens in (("hash", 1), ("copy", 2)):
            with self.subTest(stage=stage):
                self.vault = self.root / stage / "knowledge"
                self.check_interrupted_asset_read(self.root / stage / "input", opens)

    def check_interrupted_asset_read(self, inputs, opens):
        """Fail the opens-th open of the supplied image: the first hashes it, the second copies it."""
        bundle = cast(Any, Bundle.init(self.vault))
        bundle.ingest(text="Earlier dependable evidence", title="Earlier", source_id="earlier")
        old, = bundle.search("dependable", passages=True, source_id="earlier").hits
        inputs.mkdir()
        original = inputs / "manual.pdf"
        original.write_bytes(synthetic_manual())
        reading = inputs / "manual.md"
        reading.write_text("![Figure](a.png)\n\nFigure 1: Layout", encoding="utf-8")
        image = inputs / "a.png"
        image.write_bytes(b"synthetic figure")
        script = '''
import json, os, sys
from knowflake import Bundle
vault, original, reading, image, opens = sys.argv[1:]
seen = 0
def audit(event, args):
    global seen
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)) and os.path.realpath(args[0]) == image:
        seen += 1
        if seen == int(opens):
            print("ASSET_READ_REACHED", flush=True)
            raise OSError("simulated asset read interruption")
sys.addaudithook(audit)
try:
    result = Bundle(vault).ingest(original, reading_copy=reading, assets=["a.png"], title="Manual", source_id="manual")
except OSError:
    print("INTERRUPTED")
else:
    print(json.dumps({"status": result.status}))
'''
        run = subprocess.run([sys.executable, "-c", script, str(self.vault), str(original),
                              str(reading), str(image.resolve()), str(opens)],
                             capture_output=True, text=True, timeout=15)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("ASSET_READ_REACHED", run.stdout)
        self.assertTrue("INTERRUPTED" in run.stdout or json.loads(run.stdout.splitlines()[-1])["status"] == "incomplete")
        self.assertEqual(bundle.resolve(old.citation).text, "Earlier dependable evidence")
        retry = bundle.ingest(original, reading_copy=reading, assets=["a.png"], title="Manual", source_id="manual")
        self.assertIn(retry.status, ("created", "reused"))
        hit, = bundle.search("Layout", passages=True, source_id="manual").hits
        self.assertEqual(bundle.resolve(hit.citation).text, "Figure 1: Layout")

    def test_cli_asset_and_missing_asset(self):
        bundle = Bundle.init(self.vault)
        inputs = self.root / "input"
        inputs.mkdir()
        original = inputs / "manual.pdf"
        original.write_bytes(synthetic_manual())
        reading = inputs / "manual.md"
        reading.write_text("![Figure](a.png)\n\nFigure 1: Layout", encoding="utf-8")
        mapping = inputs / "mapping.json"
        mapping.write_text(json.dumps({"schema_version": 1, "items": [
            {"kind": "figure", "byte_range": [0, 16], "path": "a.png", "label": "Figure 1",
             "caption_range": [18, 34], "locations": [{"pdf_page": 8}]}]}), encoding="utf-8")
        # Mapped but not supplied: the locator is kept with an explicit limitation; a.png does not exist.
        unsupplied = cast(Any, bundle).ingest(original, reading_copy=reading, metadata=mapping,
                                              title="Manual", source_id="mapped")
        self.assertEqual(unsupplied.status, "created")
        self.assertTrue(unsupplied.warnings)
        companion = json.loads((self.vault / unsupplied.path).with_name("capture.json").read_text())
        figure_id, = (p["passage_id"] for p in companion["passages"] if p["kind"] == "figure")
        hit = bundle.search("Layout", passages=True, source_id="mapped").hits[0]
        assert hit.citation is not None
        citation = hit.citation.rsplit("/", 1)[0] + "/" + figure_id
        mapped = cast(Any, bundle).resolve(citation, verify=True)
        mapped_cli = json.loads(self.cli("evidence", citation, "--verify", "--json"))
        self.assertEqual((mapped.text, mapped_cli["text"]), ("![Figure](a.png)", "![Figure](a.png)"))
        self.assertIn({"pdf_page": 8}, mapped.locations)
        self.assertEqual((mapped.figure_status, mapped_cli["figure_status"]), ("not_supplied", "not_supplied"))
        args = ["ingest", str(original), "--reading-copy", str(reading), "--asset", "a.png",
                "--title", "Manual", "--source-id", "manual", "--json"]
        failed = subprocess.run(["knowflake", "--vault", str(self.vault), *args],
                                capture_output=True, text=True, timeout=15)
        self.assertNotEqual(failed.returncode, 0)
        self.assertFalse(bundle.search("Layout", passages=True, source_id="manual").hits)
        (inputs / "a.png").write_bytes(b"synthetic figure")
        result = json.loads(self.cli(*args))
        self.assertEqual(result["status"], "created")
        hit, = bundle.search("Layout", passages=True, source_id="manual").hits
        assert hit.citation is not None
        self.assertEqual(bundle.resolve(hit.citation).text, "Figure 1: Layout")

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
        self.assertNotIn("preserved_original", bundle.read(new).metadata)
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
