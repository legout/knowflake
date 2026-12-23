"""Independent, offline disclosure-preview contract for the public Python and CLI surfaces."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast

from knowflake import Bundle, KnowflakeError

TARGET = "s3://example-bucket/manuals?endpoint=https://storage.example.org"
OPENED: list[Path] = []  # The real path of every file this process opens, through any symlink.


def record_open(event, args):
    if event == "open" and isinstance(args[0], (str, os.PathLike)):
        OPENED.append(Path(os.path.realpath(args[0])))


sys.addaudithook(record_open)


class PublicationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.vault = self.root / "bundle"
        self.bundle = cast(Any, Bundle.init(self.vault))
        original = self.root / "shared.txt"
        original.write_bytes(b"Shared original bytes\n")
        self.shared = hashlib.sha256(original.read_bytes()).hexdigest()
        reading = self.root / "reading.md"
        reading.write_text("# Limits\n\nBlue limit.\n\n![Figure](figure.png)\n", encoding="utf-8")
        (self.root / "figure.png").write_bytes(b"synthetic figure bytes")
        (self.root / "limits.csv").write_bytes(b"code,limit\nblue,12\n")
        mapping = self.root / "mapping.json"
        mapping.write_text(json.dumps({"schema_version": 1, "capture_scope": "excerpt",
                                       "extraction": {"tool": "synthetic", "version": "1", "review": "checked"},
                                       "coverage": {"page_count": 1, "pages": [
                                           {"pdf_page": 1, "status": "text", "method": "native"}]},
                                       "items": [
            {"kind": "table", "path": "limits.csv", "label": "Limits", "locations": [{"pdf_page": 1}]}
        ]}), encoding="utf-8")
        self.a = self.bundle.ingest(original, reading_copy=reading, metadata=mapping,
                                    assets=["figure.png", "limits.csv"], title="Manual", source_id="manual",
                                    address="https://example.org/manual", edition="A")
        self.b = self.bundle.ingest(original, title="Other selected", source_id="selected")
        other = self.root / "not-retained.txt"
        other.write_bytes(b"Not retained original\n")
        self.not_retained = hashlib.sha256(other.read_bytes()).hexdigest()
        self.c = self.bundle.ingest(other, title="No archive", source_id="no-archive", archive_original=False)
        self.omitted = self.bundle.ingest(text="OmittedSecretText", title="OmittedSecretTitle",
                                          source_id="manual", edition="old")
        private_original = self.root / "unselected.txt"
        private_original.write_bytes(b"UnselectedSecretText")
        self.unselected_digest = hashlib.sha256(private_original.read_bytes()).hexdigest()
        self.unselected = self.bundle.ingest(private_original, title="UnselectedSecretTitle",
                                             source_id="unselected-secret")
        self.bundle.promote(self.a.capture_id)
        personal = self.vault / "personal" / "note.md"
        personal.parent.mkdir(exist_ok=True)
        personal.write_text("PrivateSecretText", encoding="utf-8")
        self.selection = {"sources": {"manual": [self.a.capture_id], "selected": [self.b.capture_id],
                                      "no-archive": [self.c.capture_id]}}
        self.selection_file = self.root / "selection.json"

    def cli(self, selection=None, target=TARGET, *, raw=None, plain=False):
        self.selection_file.write_text(raw if raw is not None else json.dumps(selection or self.selection), encoding="utf-8")
        return subprocess.run(["knowflake", "--vault", str(self.vault), "publish", "--to", target,
                               "--selection", str(self.selection_file), "--preview", *([] if plain else ["--json"])],
                              capture_output=True, text=True, timeout=30)

    def preview(self, selection=None, target=TARGET, **kwargs):
        result = dataclasses.asdict(self.bundle.preview_publication(target, selection or self.selection, **kwargs))
        return json.loads(json.dumps(result))

    def file_entry(self, path, kind):
        data = (self.vault / path).read_bytes()
        return {"path": path, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "kind": kind}

    def snapshot(self):
        return {p.relative_to(self.vault).as_posix(): ("link", os.readlink(p)) if p.is_symlink() else
                ("file", p.read_bytes()) if p.is_file() else ("dir",)
                for p in self.vault.rglob("*")}

    def test_fixture_is_valid_on_existing_public_surfaces(self):
        infos = {s.source_id: s for s in self.bundle.sources()}
        self.assertEqual(set(infos), {"manual", "selected", "no-archive", "unselected-secret"})
        for capture, query in ((self.a, "Blue"), (self.b, "Shared"), (self.c, "retained"),
                               (self.omitted, "OmittedSecretText"), (self.unselected, "UnselectedSecretText")):
            hits = self.bundle.search(query, passages=True, capture_id=capture.capture_id).hits
            self.assertTrue(hits)
            for hit in hits:
                evidence = self.bundle.resolve(hit.citation, verify=True)
                self.assertEqual(evidence.capture_id, capture.capture_id)
        self.assertEqual(infos["manual"].preferred_capture_id, self.a.capture_id)
        self.assertEqual(infos["manual"].addresses, ({"address": "https://example.org/manual", "current": True},))
        manual = next(c for c in infos["manual"].captures if c.capture_id == self.a.capture_id)
        self.assertEqual(manual.edition, "A")
        self.assertEqual(manual.coverage["page_count"], 1)
        for name in ("capture.json", "limits.csv", "figure.png"):
            self.assertTrue(((self.vault / self.a.path).parent / name).is_file())

    def test_exact_inventory_originals_and_no_unselected_disclosure(self):
        result = self.preview()
        self.assertEqual(set(result), {"fingerprint", "destination", "bundle_id", "index", "sources", "originals"})
        self.assertEqual(result["bundle_id"], json.loads((self.vault / "bundle.json").read_text())["bundle_id"])
        self.assertRegex(result["fingerprint"], r"^[0-9a-f]{64}$")
        self.assertEqual(result["destination"], {"endpoint": "https://storage.example.org",
                                                 "bucket": "example-bucket", "prefix": "manuals"})
        self.assertEqual(set(result["index"]), {"backend", "analyzer", "modes", "vectors"})
        self.assertEqual(result["index"]["backend"], "lancedb")
        self.assertTrue(result["index"]["analyzer"])
        self.assertEqual(result["index"]["modes"], ["text"])
        self.assertIsNone(result["index"]["vectors"])
        sources = result["sources"]
        self.assertEqual([s["source_id"] for s in sources], ["manual", "no-archive", "selected"])
        infos = {s.source_id: s for s in self.bundle.sources()}
        captures = {c["capture_id"]: c for s in sources for c in s["captures"]}
        self.assertEqual(set(captures), {self.a.capture_id, self.b.capture_id, self.c.capture_id})
        for source in sources:
            self.assertEqual(set(source), {"source_id", "title", "addresses", "preferred_capture_id", "record", "captures"})
            info = infos[source["source_id"]]
            self.assertEqual(source["title"], info.title)
            self.assertEqual(source["addresses"], list(info.addresses))
            self.assertEqual(source["preferred_capture_id"], info.preferred_capture_id)
            self.assertEqual(source["record"], self.file_entry(f"sources/{source['source_id']}/source.json", "record"))
            self.assertEqual([c["capture_id"] for c in source["captures"]],
                             sorted(c["capture_id"] for c in source["captures"]))
            by_id = {c.capture_id: c for c in info.captures}
            for capture in source["captures"]:
                self.assertEqual(set(capture), {"capture_id", "title", "edition", "captured_at", "scope", "coverage",
                                                "warnings", "extraction", "files", "original"})
                stored = by_id[capture["capture_id"]]
                self.assertEqual(capture["extraction"], {"tool": "synthetic", "version": "1", "review": "checked"}
                                 if capture["capture_id"] == self.a.capture_id else None)
                for field in ("title", "edition", "captured_at", "scope", "coverage", "warnings"):
                    self.assertEqual(capture[field], json.loads(json.dumps(getattr(stored, field))))
        expected = {}
        for item in (self.a, self.b, self.c):
            self.assertEqual(item.path, f"sources/{item.source_id}/{item.capture_id}/capture.md")
            base = Path(item.path).parent
            expected[item.capture_id] = [self.file_entry(item.path, "reading_copy"),
                                         self.file_entry((base / "capture.json").as_posix(), "companion")]
        # These are the two expressly supplied, bound assets, not a walk of the output directory.
        base = (self.vault / self.a.path).parent
        for name, kind in (("limits.csv", "table"), ("figure.png", "image")):
            expected[self.a.capture_id].append(self.file_entry((base / name).relative_to(self.vault).as_posix(), kind))
        for cid, files in expected.items():
            self.assertEqual(captures[cid]["files"], sorted(files, key=lambda x: x["path"]))
        self.assertEqual(captures[self.a.capture_id]["original"], {"sha256": self.shared, "status": "withheld"})
        self.assertEqual(captures[self.b.capture_id]["original"], {"sha256": self.shared, "status": "withheld"})
        self.assertEqual(captures[self.c.capture_id]["original"], {"sha256": self.not_retained, "status": "not_retained"})
        self.assertEqual(result["originals"], [])
        serialized = json.dumps(result)
        for forbidden in (self.omitted.capture_id, "OmittedSecretTitle", "OmittedSecretText",
                          self.unselected.capture_id, "unselected-secret", "UnselectedSecretTitle",
                          "UnselectedSecretText", "PrivateSecretText"):
            self.assertNotIn(forbidden, serialized)
        included = self.preview({**self.selection, "originals": [self.shared]})
        self.assertEqual(included["originals"], [{"sha256": self.shared, "bytes": len(b"Shared original bytes\n"),
                                                  "captures": sorted([self.a.capture_id, self.b.capture_id])}])
        for source in included["sources"]:
            for capture in source["captures"]:
                if capture["capture_id"] in (self.a.capture_id, self.b.capture_id):
                    self.assertEqual(capture["original"]["status"], "included")

        # Plain output states the same coverage facts as JSON, each with its page.
        pages = [{"pdf_page": 1, "status": "text", "method": "native"},
                 {"pdf_page": 2, "status": "text", "method": "native"},
                 {"pdf_page": 3, "status": "text", "method": "ocr", "issues": ["faint print", "torn corner"]},
                 {"pdf_page": 4, "status": "text", "method": "ocr"}]
        reading, mapping = self.root / "scan.md", self.root / "scan.json"
        reading.write_text("Scanned limit.", encoding="utf-8")
        mapping.write_text(json.dumps({"schema_version": 1, "capture_scope": "excerpt",
                                       "coverage": {"page_count": 4, "pages": pages}}), encoding="utf-8")
        scan = self.bundle.ingest(self.root / "shared.txt", reading_copy=reading, metadata=mapping,
                                  title="Scan", source_id="scan")
        selection = {"sources": {"scan": [scan.capture_id]}}
        shown = json.loads(self.cli(selection).stdout)["sources"][0]["captures"][0]["coverage"]["pages"]
        self.assertEqual(shown, pages)
        run = self.cli(selection, plain=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        lines = run.stdout.splitlines()
        for issue in ("faint print", "torn corner"):
            line = next((line for line in lines if issue in line), "")
            self.assertRegex(line, r"\b3\b.*\btext\b.*\bocr\b")
            self.assertNotRegex(line, r"\b[124]\b")
        self.assertTrue(any(re.search(r"\b1-2\b.*\btext\b.*\bnative\b", line) for line in lines), run.stdout)
        self.assertTrue(any(re.search(r"\b4\b.*\btext\b.*\bocr\b", line) for line in lines), run.stdout)

    def assert_rejected(self, selection, code, target=TARGET, named="", unopened=None):
        """Also: the preview opened no file outside the bundle and none in the folder `unopened`."""
        OPENED.clear()
        with self.assertRaises(KnowflakeError) as caught:
            self.bundle.preview_publication(target, selection)
        opened, root, vault = list(OPENED), self.root.resolve(), self.vault.resolve()
        self.assertEqual([p for p in opened if p.is_relative_to(root) and (
            not p.is_relative_to(vault) or unopened and p.is_relative_to(unopened.resolve()))], [])
        self.assertEqual(caught.exception.code, code)
        run = self.cli(selection, target)
        self.assertEqual(run.returncode, 1)
        response = json.loads(run.stdout)
        self.assertEqual((response["status"], response["code"]), ("error", code))
        plain = self.cli(selection, target, plain=True)
        self.assertEqual(plain.returncode, 1)
        for shown in (str(caught.exception), run.stdout + run.stderr, plain.stdout + plain.stderr):
            self.assertIn(named, shown)
            self.assertNotIn(str(self.root), shown)
            self.assertNotIn("Traceback", shown)

    def test_selection_rejections(self):
        invalid = [
            {"sources": {}}, {"sources": {"manual": []}}, {"sources": {"manual": "bad"}},
            {"sources": {"manual": [self.a.capture_id, self.a.capture_id]}},
            {"sources": {"manual": [self.b.capture_id]}},
            {"sources": {"unknown": [self.a.capture_id]}},
            {"sources": {"manual": [self.omitted.capture_id]}},
            {**self.selection, "extra": True}, {**self.selection, "originals": ["0" * 64]},
            {**self.selection, "originals": [self.not_retained]},
            {**self.selection, "originals": [self.unselected_digest]},
            {**self.selection, "originals": [self.shared, self.shared]},
        ]
        for selection in invalid:
            with self.subTest(selection=selection):
                self.assert_rejected(selection, "selection_invalid")
        # The omitted preferred capture is not approved, so it is not read either.
        self.assert_rejected({"sources": {"manual": [self.omitted.capture_id]}}, "selection_invalid",
                             unopened=(self.vault / self.a.path).parent)
        for raw in ('{"sources": {}, "sources": {}}',
                    '{"sources": {"manual": [], "manual": []}}', '{broken'):
            with self.subTest(raw=raw):
                run = self.cli(raw=raw)
                self.assertEqual(run.returncode, 1)
                self.assertEqual((json.loads(run.stdout)["status"], json.loads(run.stdout)["code"]),
                                 ("error", "selection_invalid"))

    def test_damaged_and_escaping_bound_files_are_rejected(self):
        self.bundle.promote(self.omitted.capture_id)
        selection = {"sources": {"manual": [self.a.capture_id, self.omitted.capture_id]}}
        base = (self.vault / self.a.path).parent
        for path in (base / "capture.json", base / "limits.csv", base / "figure.png"):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                try:
                    path.write_bytes(b"damaged")
                    self.assert_rejected(selection, "damaged_capture")
                finally:
                    path.write_bytes(original)
        record, folder = "sources/manual/source.json", f"sources/manual/{self.a.capture_id}"
        preferred = f"sources/manual/{self.omitted.capture_id}"
        archive = self.bundle.read(self.a.path).metadata["preserved_original"]
        nested = {}
        for kind, name in (("figure", "assets/figure.png"), ("table", "assets/limits.csv")):
            (self.root / "assets").mkdir(exist_ok=True)
            (self.root / name).write_bytes((self.root / Path(name).name).read_bytes())
            reading, mapping = self.root / f"{kind}.md", self.root / f"{kind}.json"
            reading.write_text("Nested ![Figure](assets/figure.png)" if kind == "figure" else "Nested table",
                               encoding="utf-8")
            mapping.write_text(json.dumps({"schema_version": 1, "capture_scope": "excerpt", "items": [
                {"kind": "table", "path": name, "label": "Limits", "locations": [{"pdf_page": 1}]}
            ] if kind == "table" else []}), encoding="utf-8")
            nested[kind] = self.bundle.ingest(self.root / "not-retained.txt", reading_copy=reading, metadata=mapping,
                                              assets=[name], title=kind, source_id=f"nested-{kind}",
                                              archive_original=False)
        every = {"sources": {**selection["sources"], **{c.source_id: [c.capture_id] for c in nested.values()}},
                 "originals": [self.shared]}
        self.preview(every)  # Valid until one path below leads out of the bundle to the same, intact files.
        for escaping, code in (
                ("sources", "selection_invalid"), ("sources/manual", "selection_invalid"),
                (record, "selection_invalid"),
                (preferred, "broken_preference"), (f"{preferred}/capture.md", "broken_preference"),
                (f"{preferred}/capture.json", "broken_preference"),
                (folder, "selection_invalid"),
                *((f"{folder}/{name}", "damaged_capture")
                  for name in ("capture.md", "capture.json", "limits.csv", "figure.png")),
                *((f"{Path(c.path).parent}/assets", "damaged_capture") for c in nested.values()),
                ("_raw", "original_unavailable"), (Path(archive).parent.as_posix(), "original_unavailable"),
                (archive, "original_unavailable")):
            path, outside = self.vault / escaping, self.root / "outside"
            with self.subTest(escaping=escaping):
                path.rename(outside)
                path.symlink_to(outside)
                try:
                    self.assert_rejected(every, code)
                finally:
                    path.unlink()
                    outside.rename(path)
        for denied, code, named in (
                (record, "unreadable_source", record), ("sources/manual", "unreadable_source", record),
                (folder, "damaged_capture", f"{folder}/capture.md"),
                *((f"{folder}/{name}", "damaged_capture", f"{folder}/{name}")
                  for name in ("capture.md", "capture.json", "limits.csv", "figure.png")),
                (preferred, "broken_preference", f"{preferred}/capture.md"),
                (f"{preferred}/capture.json", "broken_preference", f"{preferred}/capture.json"),
                (archive, "original_unavailable", archive),
                (Path(archive).parent.as_posix(), "original_unavailable", archive)):
            path = self.vault / denied
            mode = path.stat().st_mode
            with self.subTest(denied=denied):
                if os.geteuid() == 0:
                    self.skipTest("root reads files regardless of their mode")
                try:
                    path.chmod(0)
                    self.assert_rejected(selection, code, named=named)
                finally:
                    path.chmod(mode)

    def test_interrupted_intake_is_rejected(self):
        from unittest.mock import patch

        real_replace = os.replace
        interrupted_path = []

        def interrupt_after_capture(src, dst):
            target = Path(dst)
            result = real_replace(src, dst)
            if target.name == "capture.md" and target.is_relative_to(self.vault / "sources" / "manual"):
                interrupted_path.append(target)
                raise OSError("synthetic interruption")
            return result

        with patch("os.replace", side_effect=interrupt_after_capture):
            try:
                result = self.bundle.ingest(text="Interrupted evidence", title="Interrupted", source_id="manual")
            except OSError:
                pass
            else:
                self.assertEqual(result.status, "incomplete")
        self.assertEqual(len(interrupted_path), 1)
        interrupted_id = interrupted_path[0].parent.name
        with self.assertRaises(KnowflakeError) as incomplete:
            self.bundle.promote(interrupted_id)
        self.assertEqual(incomplete.exception.code, "incomplete_capture")
        selection = {"sources": {"manual": [self.a.capture_id, interrupted_id]}}
        folder, record = interrupted_path[0].parent, self.vault / "sources" / "manual" / "source.json"
        self.assert_rejected(selection, "incomplete_capture", unopened=folder)
        for name in ("capture.md", "capture.json"):
            (folder / name).chmod(0)
        self.assert_rejected(selection, "incomplete_capture", unopened=folder)
        # Even a record that prefers it does not make the unfinished capture readable.
        record.write_text(json.dumps({**json.loads(record.read_text(encoding="utf-8")),
                                      "preferred_capture_id": interrupted_id}), encoding="utf-8")
        self.assert_rejected(selection, "broken_preference", unopened=folder)

    def test_selected_original_must_remain_intact(self):
        path = self.vault / self.bundle.read(self.a.path).metadata["preserved_original"]
        path.write_bytes(b"damaged archive")
        selection = {**self.selection, "originals": [self.shared]}
        with self.assertRaises(KnowflakeError) as caught:
            self.bundle.preview_publication(TARGET, selection)
        self.assertTrue(caught.exception.code)
        run = self.cli(selection)
        self.assertEqual(run.returncode, 1)
        response = json.loads(run.stdout)
        self.assertEqual(response["status"], "error")
        self.assertEqual(response["code"], caught.exception.code)

    def test_source_with_no_preference_stays_null(self):
        from test_writing import synthetic_manual

        original = self.root / "manual.pdf"
        original.write_bytes(synthetic_manual())
        reading = self.root / "partial.md"
        reading.write_text("1. Blue: 12 minutes", encoding="utf-8")
        mapping = self.root / "partial.json"
        pages = [{"pdf_page": p, "status": "text" if p == 3 else "blank", "method": "native"}
                 for p in range(1, 9) if p != 7]
        mapping.write_text(json.dumps({"schema_version": 1, "capture_scope": "full",
                                       "coverage": {"page_count": 8, "pages": pages},
                                       "items": [{"kind": "text", "byte_range": [0, 19],
                                                  "locations": [{"pdf_page": 3}]}]}), encoding="utf-8")
        capture = self.bundle.ingest(original, reading_copy=reading, metadata=mapping,
                                     title="Partial", source_id="partial")
        self.assertIsNone(self.bundle.source("partial").preferred_capture_id)
        result = self.preview({"sources": {"partial": [capture.capture_id]}})
        self.assertIsNone(result["sources"][0]["preferred_capture_id"])

    def test_broken_preference_is_not_silently_replaced(self):
        import shutil
        shutil.rmtree((self.vault / self.a.path).parent)
        selection = {"sources": {"manual": [self.omitted.capture_id]}}
        self.assert_rejected(selection, "broken_preference")

    def test_target_rejections(self):
        for target in ("", "https://example.com/prefix", "s3://bucket", "s3://bucket/a/../b",
                       "s3://user:password@bucket/prefix", "s3://bucket/a?unknown=x",
                       "s3://bucket/a?endpoint=https://one&endpoint=https://two",
                       "s3://bucket/a#fragment", "s3://bucket/a?endpoint=http://example.com"):
            with self.subTest(target=target):
                self.assert_rejected(self.selection, "invalid_request", target)

    def test_fingerprint_repeat_reopen_order_cli_and_read_only(self):
        before = self.snapshot()
        first = self.preview()
        self.assertEqual(first["fingerprint"], self.preview()["fingerprint"])
        reopened = dataclasses.asdict(cast(Any, Bundle(self.vault)).preview_publication(TARGET, self.selection))
        self.assertEqual(first["fingerprint"], reopened["fingerprint"])
        reverse = {"sources": dict(reversed(list(self.selection["sources"].items())))}
        self.assertEqual(first["fingerprint"], self.preview(reverse)["fingerprint"])
        two = {"sources": {"manual": [self.a.capture_id, self.omitted.capture_id]}}
        two_reverse = {"sources": {"manual": [self.omitted.capture_id, self.a.capture_id]}}
        self.assertEqual(self.preview(two)["fingerprint"], self.preview(two_reverse)["fingerprint"])
        cli = self.cli()
        self.assertEqual(cli.returncode, 0, cli.stderr)
        parsed = json.loads(cli.stdout)
        self.assertEqual(parsed.pop("status"), "ok")
        self.assertEqual(parsed, json.loads(json.dumps(first)))
        self.assertEqual(self.snapshot(), before)

    def test_fingerprint_changes_for_each_input_and_not_unrelated_changes(self):
        first = self.preview()["fingerprint"]
        options = [
            ({"sources": {"manual": [self.a.capture_id]}}, TARGET),
            (self.selection, "s3://another-bucket/manuals?endpoint=https://storage.example.org"),
            (self.selection, "s3://example-bucket/other?endpoint=https://storage.example.org"),
            (self.selection, "s3://example-bucket/manuals?endpoint=https://other.example.org"),
            ({**self.selection, "originals": [self.shared]}, TARGET),
        ]
        for selection, target in options:
            with self.subTest(selection=selection, target=target):
                self.assertNotEqual(first, self.preview(selection, target)["fingerprint"])
        self.bundle.ingest(text="Another unrelated capture", title="Unrelated", source_id="unselected-secret")
        self.assertEqual(first, self.preview()["fingerprint"])
        self.bundle.promote(self.omitted.capture_id)
        selection = {"sources": {**self.selection["sources"], "manual": [self.a.capture_id, self.omitted.capture_id]}}
        other_preference = self.preview(selection)["fingerprint"]
        self.bundle.promote(self.a.capture_id)
        self.assertNotEqual(other_preference, self.preview(selection)["fingerprint"])
        another = self.bundle.ingest(text="New valid bound bytes", title="New", source_id="manual")
        self.bundle.promote(another.capture_id)
        new_selection = {"sources": {**self.selection["sources"], "manual": [another.capture_id]}}
        self.assertNotEqual(first, self.preview(new_selection)["fingerprint"])

    def test_changed_bound_bytes_change_fingerprint_at_fixed_selection(self):
        before = self.preview()
        self.bundle.verify(self.a.path, by="agent:synthetic")  # Changes capture.md, not its evidence.
        after = self.preview()
        self.assertNotEqual(before["fingerprint"], after["fingerprint"])
        files = [next(c for s in r["sources"] for c in s["captures"] if c["capture_id"] == self.a.capture_id)["files"]
                 for r in (before, after)]
        self.assertEqual([old["path"] for old, new in zip(*files, strict=True) if old != new], [self.a.path])
        self.assertIn(self.file_entry(self.a.path, "reading_copy"), files[1])

    def test_lost_or_altered_archive_is_not_reported_as_withheld(self):
        path = self.vault / self.bundle.read(self.a.path).metadata["preserved_original"]
        for status, change in (("damaged", lambda: path.write_bytes(b"altered")), ("missing", path.unlink)):
            change()
            with self.subTest(status=status):
                originals = {c["capture_id"]: c["original"] for s in self.preview()["sources"] for c in s["captures"]}
                self.assertEqual(originals[self.a.capture_id], {"sha256": self.shared, "status": status})
                self.assertEqual(originals[self.c.capture_id]["status"], "not_retained")

    @unittest.skipUnless(os.environ.get("KNOWFLAKE_TEST_E5_DIR"), "local E5 model not supplied")
    def test_model_recipe_changes_fingerprint(self):
        text = self.preview()
        hybrid = self.preview(model=os.environ["KNOWFLAKE_TEST_E5_DIR"])
        self.assertNotEqual(text["fingerprint"], hybrid["fingerprint"])
        self.assertEqual(hybrid["index"]["modes"], ["text", "hybrid"])
        self.assertIsNotNone(hybrid["index"]["vectors"])
        self.assertNotIn(os.environ["KNOWFLAKE_TEST_E5_DIR"], json.dumps(hybrid))

    def test_cli_makes_no_socket_connection(self):
        self.selection_file.write_text(json.dumps(self.selection), encoding="utf-8")
        code = ("import runpy,socket,sys; "
                "deny=lambda *a,**k: (_ for _ in ()).throw(AssertionError('network attempted')); "
                "socket.socket.connect=deny; socket.socket.connect_ex=deny; "
                "script=sys.argv[1]; sys.argv=sys.argv[1:]; runpy.run_path(script,run_name='__main__')")
        run = subprocess.run([sys.executable, "-c", code, str(Path(sys.executable).parent / "knowflake"),
                              "--vault", str(self.vault), "publish", "--to", TARGET,
                              "--selection", str(self.selection_file), "--preview", "--json"],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["status"], "ok")


SSE_KEY = "c3ludGhldGljLWtleS1mb3ItYW5vdGhlci1idWNrZXQ="  # Synthetic.
OPTIONAL_PUBLICATION = all(importlib.util.find_spec(name) for name in ("obstore", "lancedb", "moto", "boto3"))


class PublicationTargetOracleTest(unittest.TestCase):
    def test_selected_fixture_has_three_publicly_resolvable_targets(self):
        fixture = PublicationTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        bundle_id = json.loads((fixture.vault / "bundle.json").read_text())["bundle_id"]
        prefix = f"knowflake://{bundle_id}/{fixture.a.capture_id}/p"
        for number in (1, 2, 3):
            self.assertEqual(fixture.bundle.resolve(f"{prefix}{number:06}").capture_id, fixture.a.capture_id)
        with self.assertRaises(KnowflakeError):
            fixture.bundle.resolve(f"{prefix}000004")


@unittest.skipUnless(OPTIONAL_PUBLICATION, "publication tests need obstore, lancedb, moto and boto3")
class S3HarnessTest(unittest.TestCase):
    def test_wire_faults_and_iam_are_real(self):
        from botocore.exceptions import ClientError, ConnectionClosedError
        from s3_service import S3Service

        service = S3Service()
        self.addCleanup(service.close)
        client, bucket = service.client, service.bucket
        client.put_object(Bucket=bucket, Key="conditional", Body=b"first", IfNoneMatch="*")
        with self.assertRaises(ClientError) as duplicate:
            client.put_object(Bucket=bucket, Key="conditional", Body=b"second", IfNoneMatch="*")
        self.assertEqual(duplicate.exception.response["ResponseMetadata"]["HTTPStatusCode"], 412)
        self.assertEqual(client.get_object(Bucket=bucket, Key="conditional")["Body"].read(), b"first")
        service.fault = lambda method, path: "drop" if method == "PUT" and path.endswith("/lost") else None
        with self.assertRaises(ConnectionClosedError):
            client.put_object(Bucket=bucket, Key="lost", Body=b"stored")
        service.fault = None
        self.assertEqual(client.get_object(Bucket=bucket, Key="lost")["Body"].read(), b"stored")
        key, secret = service.enforce_read_only()
        reader = service.client_for(key, secret)
        self.assertEqual(reader.get_object(Bucket=bucket, Key="conditional")["Body"].read(), b"first")
        with self.assertRaises(ClientError) as denied:
            reader.put_object(Bucket=bucket, Key="denied", Body=b"denied")
        self.assertEqual(denied.exception.response["ResponseMetadata"]["HTTPStatusCode"], 403)


@unittest.skipUnless(OPTIONAL_PUBLICATION, "publication tests need obstore, lancedb, moto and boto3")
class PublicationUploadTest(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch

        from s3_service import S3Service

        self.fixture = PublicationTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.f = self.fixture
        self.service = S3Service()
        self.addCleanup(self.service.close)
        self.target = f"s3://{self.service.bucket}/manuals?endpoint={self.service.endpoint}"
        self.selection = {"sources": {"manual": [self.f.a.capture_id]}}
        env = patch.dict(os.environ, {"AWS_ACCESS_KEY_ID": "fixture-key", "AWS_SECRET_ACCESS_KEY": "fixture-secret",
                                      "AWS_DEFAULT_REGION": "us-east-1"})
        env.start()
        self.addCleanup(env.stop)

    def fingerprint(self, selection=None, target=None, model=None):
        return self.f.bundle.preview_publication(target or self.target, selection or self.selection,
                                                 model=model).fingerprint

    def publish(self, fingerprint, operation, *, selection=None, target=None, model=None):
        return self.f.bundle.publish(target or self.target, selection or self.selection, model=model,
                                     expect=fingerprint, operation_id=operation)

    def operation(self):
        import uuid
        return str(uuid.uuid4())

    def writes(self, start=0):
        return [r for r in self.service.requests[start:] if r[0] in ("PUT", "POST", "DELETE", "PATCH")]

    def objects(self):
        return self.service.objects()

    def assert_error(self, code, call):
        with self.assertRaises(KnowflakeError) as caught:
            call()
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def assert_no_write(self, code, call):
        start = len(self.service.requests)
        error = self.assert_error(code, call)
        self.assertEqual(self.writes(start), [])
        return error

    def cli(self, expect=None, operation=None, *, json_output=True, target=None, selection=None, raw=None,
            model=None, env=None):
        """`raw` replaces the text of the selection file; "" removes the file."""
        self.f.selection_file.write_text(json.dumps(selection or self.selection) if raw is None else raw, encoding="utf-8")
        if raw == "":
            self.f.selection_file.unlink()
        args = ["knowflake", "--vault", str(self.f.vault), "publish", "--to", target or self.target,
                "--selection", str(self.f.selection_file)]
        if expect is not None:
            args += ["--expect", expect]
        if operation is not None:
            args += ["--operation-id", operation]
        if model is not None:
            args += ["--model", model]
        if json_output:
            args.append("--json")
        return subprocess.run(args, capture_output=True, text=True, timeout=60, env={**os.environ, **(env or {})})

    def assert_disclosure(self, *, original=False, model=None, use_cli=False):
        from types import SimpleNamespace

        import lancedb

        selection = {**self.selection, **({"originals": [self.f.shared]} if original else {})}
        before = self.f.snapshot()
        fingerprint, operation = self.fingerprint(selection, model=model), self.operation()
        if use_cli:
            run = self.cli(fingerprint, operation, selection=selection)
            self.assertEqual(run.returncode, 0, run.stderr)
            result = SimpleNamespace(**json.loads(run.stdout))
        else:
            result = self.publish(fingerprint, operation, selection=selection, model=model)
        self.assertEqual((result.status, result.operation_id, result.fingerprint), ("created", operation, fingerprint))
        self.assertEqual(self.f.snapshot(), before)
        objects = self.objects()
        prefix = f"manuals/publications/{result.publication_id}/"
        base = Path(self.f.a.path).parent
        approved = ["sources/manual/source.json", self.f.a.path, f"{base}/capture.json",
                    f"{base}/figure.png", f"{base}/limits.csv"]
        if original:
            approved.append(self.f.bundle.read(self.f.a.path).metadata["preserved_original"])
        expected = {prefix + "files/" + path: (self.f.vault / path).read_bytes() for path in approved}
        for key, data in expected.items():
            self.assertEqual(objects[key], data)
        index_keys = {k for k in objects if k.startswith(prefix + "index/")}
        self.assertTrue(index_keys)
        self.assertEqual(set(objects), set(expected) | index_keys |
                         {"manuals/current.json", prefix + "manifest.json", prefix + "catalog.json"})
        if original:
            archived = objects[prefix + "files/" + approved[-1]]
            self.assertEqual(hashlib.sha256(archived).hexdigest(), self.f.shared)
        else:
            self.assertNotIn((self.f.root / "shared.txt").read_bytes(), objects.values())
        markers = ["OmittedSecretText", "OmittedSecretTitle", self.f.omitted.capture_id,
                   "UnselectedSecretText", "UnselectedSecretTitle", self.f.unselected.capture_id,
                   "PrivateSecretText", str(self.f.root), "fixture-key", "fixture-secret"]
        if model:
            markers.append(str(model))
        for marker in markers:
            needle = marker.encode()
            for key, data in objects.items():
                self.assertNotIn(needle, key.encode())
                self.assertNotIn(needle, data)
            self.assertNotIn(marker, repr(self.service.requests))
        index = self.f.root / "downloaded-index"
        for key in index_keys:
            path = index / key.removeprefix(prefix + "index/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(objects[key])
        tables = [p for p in index.rglob("*.lance") if p.is_dir()]
        self.assertEqual(len(tables), 1)
        table = lancedb.connect(str(tables[0].parent)).open_table(tables[0].stem)
        rows = table.to_arrow().to_pylist()
        bundle = result.bundle_id
        citations = {f"knowflake://{bundle}/{self.f.a.capture_id}/p{i:06}" for i in (1, 2, 3)}
        for citation in citations:
            self.assertEqual(self.f.bundle.resolve(citation).capture_id, self.f.a.capture_id)
        with self.assertRaises(KnowflakeError):
            self.f.bundle.resolve(f"knowflake://{bundle}/{self.f.a.capture_id}/p000004")
        self.assertEqual({row["citation"] for row in rows}, citations)
        self.assertEqual(len(rows), len(citations))
        if model:
            self.assertTrue(all(len(row["vector"]) == 384 for row in rows))

    def test_exact_disclosure_and_approved_original(self):
        self.assert_disclosure()
        # A separate destination shows the default did not imply permission for the archive.
        from s3_service import S3Service
        other = S3Service()
        self.addCleanup(other.close)
        self.service = other
        self.target = f"s3://{other.bucket}/manuals?endpoint={other.endpoint}"
        self.assert_disclosure(original=True, use_cli=True)

    @unittest.skipUnless(os.environ.get("KNOWFLAKE_TEST_E5_DIR"), "local E5 model not supplied")
    def test_hybrid_disclosure_has_the_same_rows_and_vectors(self):
        self.assert_disclosure(model=os.environ["KNOWFLAKE_TEST_E5_DIR"])

    def test_confirmation_is_bound_and_missing_inputs_are_invalid(self):
        original = self.fingerprint()
        operation = self.operation()
        self.f.bundle.verify(self.f.a.path, by="agent:synthetic")
        self.assert_no_write("preview_changed", lambda: self.publish(original, operation))
        current = self.fingerprint()
        changed_selection = {"sources": {"manual": [self.f.a.capture_id, self.f.omitted.capture_id]}}
        self.assert_no_write("preview_changed", lambda: self.publish(current, operation, selection=changed_selection))
        self.assert_no_write("preview_changed", lambda: self.publish(current, operation,
                                                                      target=self.target.replace("/manuals?", "/other?")))
        self.f.bundle.promote(self.f.omitted.capture_id)
        self.assert_no_write("preview_changed", lambda: self.publish(current, operation, selection=changed_selection))
        if os.environ.get("KNOWFLAKE_TEST_E5_DIR"):
            self.f.bundle.promote(self.f.a.capture_id)
            current = self.fingerprint()
            self.assert_no_write("preview_changed", lambda: self.publish(current, operation,
                            model=os.environ["KNOWFLAKE_TEST_E5_DIR"]))
        for expect, op in ((None, operation), (current, None)):
            start = len(self.service.requests)
            run = self.cli(expect, op)
            self.assertEqual((run.returncode, json.loads(run.stdout)["code"]), (1, "invalid_request"))
            self.assertEqual(self.writes(start), [])

    def test_commit_is_immutable_and_creates_are_conditional(self):
        first_op = self.operation()
        first = self.publish(self.fingerprint(), first_op)
        first_writes = self.writes()
        first_end = len(self.service.requests)
        first_objects = self.objects()
        self.assertTrue(first_writes)
        self.assertTrue(all(r[2].get("if-none-match") == "*" for r in first_writes if r[0] == "PUT"))
        selection = {"sources": {"manual": [self.f.a.capture_id, self.f.omitted.capture_id]}}
        self.f.bundle.promote(self.f.omitted.capture_id)
        before = self.f.snapshot()
        second_op = self.operation()
        second = self.publish(self.fingerprint(selection), second_op, selection=selection)
        self.assertEqual((first.status, second.status), ("created", "created"))
        self.assertNotEqual(first.publication_id, second.publication_id)
        after = self.objects()
        self.assertEqual(self.f.snapshot(), before)
        self.assertNotEqual(first_objects["manuals/current.json"], after["manuals/current.json"])
        for key, value in first_objects.items():
            if key != "manuals/current.json":
                self.assertEqual(after[key], value)
        catalog = after[f"manuals/publications/{second.publication_id}/catalog.json"].decode()
        for value in (first.publication_id, second.publication_id, first_op, second_op):
            self.assertIn(value, catalog)
        second_writes = [r for r in self.writes(first_end) if r[0] == "PUT"]
        for _, path, conditions in second_writes:
            if not path.endswith("/current.json"):
                self.assertEqual(conditions.get("if-none-match"), "*")

    def test_interruptions_do_not_switch_and_same_operation_retries(self):
        for later, cut_at in ((False, "files/"), (False, "current.json"),
                              (True, "files/"), (True, "current.json")):
            with self.subTest(later=later, cut_at=cut_at):
                from s3_service import S3Service
                service = S3Service()
                self.addCleanup(service.close)
                self.service = service
                self.target = f"s3://{service.bucket}/manuals?endpoint={service.endpoint}"
                if later:
                    self.publish(self.fingerprint(), self.operation())
                previous = self.objects().get("manuals/current.json")
                op, fingerprint = self.operation(), self.fingerprint()
                before = self.f.snapshot()
                hit = []
                def fail(method, path, cut_at=cut_at, hit=hit):
                    if method == "PUT" and cut_at in path and not hit:
                        hit.append(path)
                        return "fail"
                    return None
                service.fault = fail
                self.assert_error("publication_incomplete", lambda fingerprint=fingerprint, op=op: self.publish(fingerprint, op))
                self.assertTrue(hit)
                service.fault = None
                self.assertEqual(self.objects().get("manuals/current.json"), previous)
                self.assertEqual(self.f.snapshot(), before)
                # Whatever was left behind names its bundle; only a complete upload has a catalog.
                staged = [key.rsplit("/", 1)[0] for key in self.objects() if key.endswith("/manifest.json")]
                folders = {"/".join(key.split("/")[:3]) for key in self.objects() if "/publications/" in key}
                self.assertEqual(set(staged), folders)
                self.assertEqual(len(folders), 2 if later else 1)
                catalogs = [key for key in self.objects() if key.endswith("/catalog.json")]
                self.assertEqual(len(catalogs), later + (cut_at == "current.json"))
                result = self.publish(fingerprint, op)
                self.assertEqual(result.status, "created")
                catalog = self.objects()[f"manuals/publications/{result.publication_id}/catalog.json"].decode()
                self.assertEqual(catalog.count(op), 1)
                self.assertEqual(self.f.snapshot(), before)

    def test_lost_ack_retry_never_rolls_back_newer_publication(self):
        hit = []
        def drop(method, path):
            if method == "PUT" and path.endswith("/current.json") and not hit:
                hit.append(path)
                return "drop"
            return None
        self.service.fault = drop
        op, fingerprint = self.operation(), self.fingerprint()
        try:
            first = self.publish(fingerprint, op)
            self.assertEqual(first.status, "created")
            first_id = first.publication_id
        except KnowflakeError as error:
            self.assertEqual(error.code, "publication_incomplete")
            first_id = None
        self.assertTrue(hit)
        self.service.fault = None
        first_objects = self.objects()
        self.assertIn("manuals/current.json", first_objects)
        next_result = self.publish(self.fingerprint(), self.operation())
        current = self.objects()["manuals/current.json"]
        self.f.bundle.verify(self.f.a.path, by="agent:synthetic")
        start = len(self.service.requests)
        retried = self.publish(fingerprint, op)
        self.assertEqual(retried.status, "reused")
        if first_id is not None:
            self.assertEqual(retried.publication_id, first_id)
        self.assertNotEqual(retried.publication_id, next_result.publication_id)
        self.assertIn(retried.publication_id, first_objects["manuals/current.json"].decode())
        # The receipt needs neither the selection nor the model any more, only a well-formed request.
        absent = str(self.f.root / "no-model")
        self.assertEqual(self.f.bundle.publish(self.target, None, absent, expect=fingerprint, operation_id=op), retried)
        for raw, code in (("", "unreadable_input"), ("{broken", "selection_invalid")):
            with self.subTest(raw=raw):
                run = self.cli(fingerprint, op, raw=raw, model=absent)
                self.assertEqual(json.loads(run.stdout), dataclasses.asdict(retried))
                self.assertEqual(run.returncode, 0, run.stderr)
                run = self.cli(fingerprint, self.operation(), raw=raw)
                self.assertEqual((run.returncode, json.loads(run.stdout)["code"]), (1, code))
                seen = len(self.service.requests)
                run = self.cli(fingerprint, "not-a-uuid", raw=raw)
                self.assertEqual((run.returncode, json.loads(run.stdout)["code"]), (1, "invalid_request"))
                self.assertEqual(self.service.requests[seen:], [])
        self.assert_error("selection_invalid", lambda: self.f.bundle.publish(
            self.target, None, expect=fingerprint, operation_id=self.operation()))
        self.assertEqual(self.writes(start), [])
        self.assertEqual(self.objects()["manuals/current.json"], current)

    def put(self, key, data):
        self.service.client.put_object(Bucket=self.service.bucket, Key=key, Body=data)

    def assert_first_publication_needs_own_prefix(self, other_bundle, foreign_selection):
        """Without current.json only an empty prefix or this bundle's own interrupted uploads are usable."""
        from unittest.mock import patch

        def publish(prefix):
            target = self.target.replace("/manuals?", f"/{prefix}?")
            return self.publish(self.fingerprint(target=target), self.operation(), target=target)

        # Another bundle's upload was interrupted. Its own retry works, this bundle is refused.
        target = self.target.replace("/manuals?", "/staged?")
        other = {"expect": other_bundle.preview_publication(target, foreign_selection).fingerprint,
                 "operation_id": self.operation()}
        self.service.fault = lambda method, path: "fail" if method == "PUT" and "/files/" in path else None
        self.assert_error("publication_incomplete", lambda: other_bundle.publish(target, foreign_selection, **other))
        self.service.fault = None
        self.assert_no_write("destination_conflict", lambda: publish("staged"))
        self.assertEqual(other_bundle.publish(target, foreign_selection, **other).status, "created")

        folder = f"publications/{self.operation()}"
        identity = json.loads((self.f.vault / "bundle.json").read_text())["bundle_id"]
        own = json.dumps({"schema_version": 1, "publication_id": folder.split("/")[1], "bundle_id": identity}).encode()
        for name, objects in {
            "stray": {"notes.txt": b"x"},
            "stray-folder": {"other/": b""},
            "odd-key": {"a//b": b"x"},
            "marker-with-content": {"": b"x"},
            "no-publication-id": {"publications/latest/manifest.json": own},
            "no-manifest": {f"{folder}/files/a": b"x"},
            "unreadable": {f"{folder}/manifest.json": b"{broken"},
            "other-folder": {f"publications/{self.operation()}/manifest.json": own},
            "stray-beside-own": {f"{folder}/manifest.json": own, "zzz": b"x"},
        }.items():
            for key, data in objects.items():
                self.put(f"{name}/{key}", data)
            with self.subTest(prefix=name):
                self.assert_no_write("destination_conflict", lambda name=name: publish(name))
        self.put("usable/", b"")
        self.put(f"usable/{folder}/manifest.json", own)
        self.put("usable-neighbor/notes.txt", b"x")
        with patch("knowflake.publication_s3.LEFTOVERS", 1):
            self.assert_no_write("destination_conflict", lambda: publish("usable"))
        self.assertEqual(publish("usable").status, "created")
        # The listing is refused although the record is reported as absent.
        self.service.fault = lambda method, path: "echo" if path.rstrip("/") == f"/{self.service.bucket}" else None
        self.assert_no_write("access_denied", lambda: publish("unlisted"))
        self.service.fault = None
        target = f"s3://missing-bucket/manuals?endpoint={self.service.endpoint}"
        self.assert_no_write("publication_unavailable", lambda: self.publish(
            self.fingerprint(target=target), self.operation(), target=target))

    def assert_duplicate_receipts_are_damage(self):
        target = self.target.replace("/manuals?", "/duplicates?")
        fingerprint, operations = self.fingerprint(target=target), [self.operation(), self.operation()]
        latest = [self.publish(fingerprint, operation, target=target).publication_id for operation in operations][-1]
        name = f"duplicates/publications/{latest}/catalog.json"
        catalog = json.loads(self.objects()[name])
        self.assertEqual([entry["operation_id"] for entry in catalog["publications"]], operations)
        for field in ("operation_id", "publication_id"):
            first, last = catalog["publications"]
            data = json.dumps({**catalog, "publications": [{**first, field: last[field]}, last]}).encode()
            self.put(name, data)
            self.put("duplicates/current.json", json.dumps({
                "schema_version": 1, "bundle_id": catalog["bundle_id"], "publication_id": latest,
                "catalog_sha256": hashlib.sha256(data).hexdigest()}).encode())
            for operation in (operations[1], self.operation()):
                with self.subTest(duplicate=field, committed=operation in operations):
                    self.assert_no_write("destination_conflict",
                                         lambda operation=operation: self.publish(fingerprint, operation, target=target))

    def test_refusals_do_not_write_or_redirect(self):
        from unittest.mock import patch

        from s3_service import S3Service

        op, fingerprint = self.operation(), self.fingerprint()
        self.publish(fingerprint, op)
        other = {**self.selection, "originals": [self.f.shared]}
        self.assert_no_write("operation_conflict", lambda: self.publish(self.fingerprint(other), op, selection=other))
        foreign = self.f.root / "foreign"
        other_bundle = cast(Any, Bundle.init(foreign))
        capture = other_bundle.ingest(text="Foreign evidence", title="Foreign", source_id="foreign")
        foreign_selection = {"sources": {"foreign": [capture.capture_id]}}
        foreign_fingerprint = other_bundle.preview_publication(self.target, foreign_selection).fingerprint
        self.assert_no_write("destination_conflict", lambda: other_bundle.publish(
            self.target, foreign_selection, expect=foreign_fingerprint, operation_id=self.operation()))
        self.service.client.put_object(Bucket=self.service.bucket, Key="foreign/current.json", Body=b"foreign")
        target = self.target.replace("/manuals?", "/foreign?")
        self.assert_no_write("destination_conflict", lambda: self.publish(self.fingerprint(target=target),
                                                                          self.operation(), target=target))
        self.assert_first_publication_needs_own_prefix(other_bundle, foreign_selection)
        self.assert_duplicate_receipts_are_damage()
        with patch.dict(os.environ, {"AWS_ACCESS_KEY_ID": "", "AWS_SECRET_ACCESS_KEY": ""}):
            self.assert_no_write("credentials_unavailable", lambda: self.publish(fingerprint, self.operation()))
        listener = S3Service()
        self.addCleanup(listener.close)
        listener.requests.clear()
        with patch.dict(os.environ, {"AWS_ENDPOINT_URL_S3": listener.endpoint}):
            self.assert_no_write("invalid_environment", lambda: self.publish(fingerprint, self.operation()))
        self.assertEqual(listener.requests, [])
        stopped = S3Service()
        target = f"s3://{stopped.bucket}/manuals?endpoint={stopped.endpoint}"
        stopped.close()
        self.assert_no_write("publication_unavailable", lambda: self.publish(self.fingerprint(target=target),
                                                                               self.operation(), target=target))
        before = self.objects()
        key, secret = self.service.enforce_read_only()
        denied = self.service.client_for(key, secret)
        from botocore.exceptions import ClientError
        with self.assertRaises(ClientError) as caught:
            denied.put_object(Bucket=self.service.bucket, Key="denial-probe", Body=b"no")
        self.assertEqual(caught.exception.response["ResponseMetadata"]["HTTPStatusCode"], 403)
        self.service.client = denied
        start = len(self.service.requests)
        with patch.dict(os.environ, {"AWS_ACCESS_KEY_ID": key, "AWS_SECRET_ACCESS_KEY": secret}):
            self.assert_error("access_denied", lambda: self.publish(fingerprint, self.operation()))
        writes = self.writes(start)
        self.assertLessEqual(len(writes), 1)
        self.assertTrue(all(request[0] == "PUT" for request in writes))
        self.assertEqual(self.objects(), before)

    def test_error_output_redacts_paths_and_credentials(self):
        self.service.client.put_object(Bucket=self.service.bucket, Key="manuals/current.json", Body=b"{}")
        self.service.fault = lambda method, path: "echo" if method == "GET" else None
        fingerprint = self.fingerprint()
        error = self.assert_error("access_denied", lambda: self.publish(fingerprint, self.operation()))
        outputs = [str(error), repr(error)]
        for json_output in (False, True):
            run = self.cli(fingerprint, self.operation(), json_output=json_output)
            self.assertEqual(run.returncode, 1)
            if json_output:
                self.assertEqual(json.loads(run.stdout)["code"], "access_denied")
            outputs += [run.stdout, run.stderr]
        for value in outputs:
            for marker in ("fixture-key", "fixture-secret", str(self.f.root)):
                self.assertNotIn(marker, value)

    def test_too_large_file_is_refused_before_any_write(self):
        from unittest.mock import patch

        fingerprint = self.fingerprint()
        largest = max(p.stat().st_size for p in (self.f.vault / self.f.a.path).parent.iterdir())
        # First a bundle file is too large, then only a file of the index built from them.
        for limit, named in ((largest - 1, "sources/"), (largest, "index/")):
            with self.subTest(named=named), patch("knowflake.publication_s3.MAX_BYTES", limit):
                error = self.assert_no_write("file_too_large", lambda: self.publish(fingerprint, self.operation()))
                self.assertTrue(str(error).startswith(named), error)

    def test_environment_cannot_change_the_approved_connection(self):
        from unittest.mock import patch

        from s3_service import S3Service

        listener = S3Service()
        self.addCleanup(listener.close)
        listener.requests.clear()
        fingerprint, other = self.fingerprint(), listener.endpoint
        for settings in ({"AWS_ENDPOINT": other}, {"aws_endpoint_url": other}, {"TOKEN": "stray-value"},
                         {"AWS_TOKEN": "stray-value"}, {"AWS_SESSION_TOKEN": ""}, {"AWS_PROXY_URL": other},
                         {"PROXY_URL": other}, {"HTTP_PROXY": other}, {"all_proxy": other},
                         {"HTTP_PROXY": other, "NO_PROXY": "*"}, {"AWS_REGION": "example.org/"},
                         {"AWS_SSE_CUSTOMER_KEY_BASE64": SSE_KEY, "AWS_SERVER_SIDE_ENCRYPTION": "sse-c"},
                         {"sse_customer_key_base64": SSE_KEY, "server_side_encryption": "sse-c"},
                         *({prefix + name: "stray-value"} for prefix in ("AWS_", "", "aws_") for name in (
                             "SERVER_SIDE_ENCRYPTION", "SSE_KMS_KEY_ID", "SSE_BUCKET_KEY_ENABLED",
                             "SSE_CUSTOMER_KEY_BASE64", "REQUEST_PAYER", "CHECKSUM_ALGORITHM", "USER_AGENT",
                             "DEFAULT_CONTENT_TYPE", "PROXY_CA_CERTIFICATE", "PROXY_EXCLUDES",
                             "DISABLE_SYSTEM_CERTIFICATES", "HTTP1_ONLY", "HTTP2_ONLY", "HTTP2_KEEP_ALIVE_INTERVAL",
                             "HTTP2_KEEP_ALIVE_TIMEOUT", "HTTP2_KEEP_ALIVE_WHILE_IDLE", "HTTP2_MAX_FRAME_SIZE",
                             "POOL_IDLE_TIMEOUT", "POOL_MAX_IDLE_PER_HOST", "RANDOMIZE_ADDRESSES")),
                         {"AWS_ALLOW_HTTP": "false"}, {"AZURE_STORAGE_ALLOW_HTTP": "false"},
                         {"AZURE_STORAGE_USE_HTTP": "false"}, {"OBJECT_STORE_CLIENT_MAX_RETRIES": "77"},
                         {"OBJECT_STORE_CLIENT_RETRY_TIMEOUT": "77"}, {"LANCE_AIMD_MAX_RETRIES": "77"},
                         {"AWS_EC2_METADATA_SERVICE_ENDPOINT": other}):
            name, value = next(iter(settings.items()))
            with self.subTest(settings=sorted(settings)), patch.dict(os.environ, settings):
                start = len(self.service.requests)
                error = self.assert_error("invalid_environment", lambda: self.publish(fingerprint, self.operation()))
                self.assertEqual(self.service.requests[start:], [])
                self.assertIn(name, str(error))
                if value:
                    self.assertNotIn(value, str(error))
        # With a profile but no region LanceDB would ask a metadata service, here the one the profile names.
        config = self.f.root / "aws-config"
        config.write_text(f"[profile work]\nec2_metadata_service_endpoint = {other}\n")
        plain = {name: value for name, value in os.environ.items() if name not in ("AWS_REGION", "AWS_DEFAULT_REGION")}
        for settings in ({"AWS_PROFILE": "work"}, {"AWS_PROFILE": ""},
                         {"AWS_PROFILE": "work", "AWS_REGION": "", "AWS_DEFAULT_REGION": ""}):
            with self.subTest(settings=settings), patch.dict(
                    os.environ, {**plain, "AWS_CONFIG_FILE": str(config), **settings}, clear=True):
                start = len(self.service.requests)
                error = self.assert_error("invalid_environment", lambda: self.publish(fingerprint, self.operation()))
                self.assertEqual((self.service.requests[start:], listener.requests), ([], []))
                self.assertIn("AWS_PROFILE", str(error))
                self.assertIn("set AWS_REGION", str(error))
        # An https target must not be opened up for unencrypted requests either.
        target = f"s3://{self.service.bucket}/manuals?endpoint={self.service.endpoint.replace('http:', 'https:')}"
        for name in ("AWS_ALLOW_HTTP", "AZURE_STORAGE_ALLOW_HTTP", "AZURE_STORAGE_USE_HTTP"):
            with self.subTest(https=name), patch.dict(os.environ, {name: "true"}):
                error = self.assert_error("invalid_environment", lambda: self.publish(
                    self.fingerprint(target=target), self.operation(), target=target))
                self.assertIn(name, str(error))
        # An ordinary shell keeps working, with both clients and without a request to any other service.
        config = self.f.root / "aws-config"
        config.write_text(f"[profile work]\nregion = eu-west-1\nendpoint_url = {other}\n"
                          "aws_access_key_id = profile-key\naws_secret_access_key = profile-secret\n")
        harmless = {"AWS_PROFILE": "work", "AWS_CONFIG_FILE": str(config), "AWS_OUTPUT": "json", "AWS_PAGER": "",
                    "AWS_REGION": "us-east-1", "AWS_ROLE_ARN": "stray", "AWS_ROLE_SESSION_NAME": "stray",
                    "AWS_WEB_IDENTITY_TOKEN_FILE": "stray", "AWS_CONTAINER_CREDENTIALS_FULL_URI": other,
                    "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI": "/stray", "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE": "stray",
                    "AWS_METADATA_ENDPOINT": other, "AWS_IMDSV1_FALLBACK": "stray", "AWS_ENDPOINT_URL_STS": other,
                    "AWS_DISABLE_TAGGING": "stray", "AWS_DISABLE_BULK_DELETE": "stray", "AWS_COPY_IF_NOT_EXISTS": "stray",
                    "AWS_S3_EXPRESS": "stray", "AWS_UNSIGNED_PAYLOAD": "stray", "AWS_CONDITIONAL_PUT": "stray",
                    "AWS_BUCKET_NAME": "stray", "BUCKET": "stray", "ENDPOINT": other, "REGION": "stray", "TIMEOUT": "stray",
                    "AWS_CONNECT_TIMEOUT": "stray", "AWS_READ_TIMEOUT": "stray", "DYNAMODB_ENDPOINT": other,
                    "LANCEDB_API_KEY": "stray"}
        run = self.cli(fingerprint, self.operation(), env=harmless)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(json.loads(run.stdout)["status"], "created")
        self.assertEqual(listener.requests, [])
        # Settings without effect: the signed read succeeds, then one conditional write to this bucket is denied.
        key, secret = self.service.enforce_read_only()
        with patch.dict(os.environ, {"AWS_ACCESS_KEY_ID": key, "AWS_SECRET_ACCESS_KEY": secret,
                                     "AWS_SKIP_SIGNATURE": "true", "AWS_CONDITIONAL_PUT": "disabled",
                                     "AWS_BUCKET": "other", "AWS_VIRTUAL_HOSTED_STYLE_REQUEST": "true",
                                     "HTTP_PROXY": other, "NO_PROXY": "127.0.0.1"}):
            start = len(self.service.requests)
            self.assert_error("access_denied", lambda: self.publish(fingerprint, self.operation()))
        write, = self.writes(start)
        self.assertTrue(write[1].startswith(f"/{self.service.bucket}/manuals/publications/"))
        self.assertEqual(write[2], {"if-none-match": "*"})
        self.assertEqual(listener.requests, [])

    def test_second_writer_is_not_overwritten(self):
        for later in (False, True):
            with self.subTest(later=later):
                self.target = f"s3://{self.service.bucket}/writers-{later}?endpoint={self.service.endpoint}"
                if later:
                    self.publish(self.fingerprint(), self.operation())
                other = []

                def second(method, path, other=other):
                    if method == "PUT" and path.endswith("/manifest.json") and not other:
                        other.append(None)
                        other[0] = self.publish(self.fingerprint(), self.operation()).publication_id

                fingerprint, operation = self.fingerprint(), self.operation()
                self.service.fault = second
                self.assert_error("publication_incomplete", lambda f=fingerprint, o=operation: self.publish(f, o))
                self.service.fault = None
                current = json.loads(self.objects()[f"writers-{later}/current.json"])
                self.assertEqual(current["publication_id"], other[0])
                result = self.publish(fingerprint, operation)
                self.assertEqual(result.status, "created")
                catalog = self.objects()[f"writers-{later}/publications/{result.publication_id}/catalog.json"].decode()
                self.assertIn(other[0], catalog)

    def test_prefix_is_used_literally(self):
        self.target = self.target.replace("/manuals?", "/a%20b ü?")
        self.assertEqual(self.publish(self.fingerprint(), self.operation()).status, "created")
        self.assertIn("a%20b ü/current.json", self.objects())

    def remote_citation(self, capture=None, passage=1):
        bundle_id = json.loads((self.f.vault / "bundle.json").read_text())["bundle_id"]
        return f"knowflake://{bundle_id}/{(capture or self.f.a).capture_id}/p{passage:06}"

    def remote_reader(self, version=None):
        import knowflake
        start = len(self.service.requests)
        publication = cast(Any, knowflake).Publication(self.target, version=version)
        self.assertEqual(self.service.requests[start:], [])
        return publication

    def assert_remote_requests(self, start):
        requests = self.service.requests[start:]
        prefix = f"/{self.service.bucket}/manuals/"
        self.assertTrue(requests)
        for method, path, _ in requests:
            self.assertIn(method, ("GET", "HEAD"))
            self.assertTrue(path.startswith(prefix), path)
            self.assertNotIn("/index/", path)

    def test_remote_evidence_without_bundle_or_index(self):
        from botocore.exceptions import ClientError

        original = self.f.root / "rows-original.txt"
        original.write_text("Synthetic original", encoding="utf-8")
        reading = self.f.root / "rows.md"
        reading.write_text("# Limits\n\nBlue limit.\n\n![Figure](figure.png)\n", encoding="utf-8")
        mapping = self.f.root / "rows.json"
        mapping.write_text(json.dumps({"schema_version": 1, "capture_scope": "excerpt", "items": [
            {"kind": "table", "path": "limits.csv", "label": "Limits", "locations": [{"pdf_page": 1}],
             "rows": [{"row": 1, "locations": [{"pdf_page": 1}]}]}]}), encoding="utf-8")
        capture = self.f.bundle.ingest(original, reading_copy=reading, metadata=mapping,
                                       assets=["figure.png", "limits.csv"], title="Rows", source_id="rows")
        self.f.bundle.promote(capture.capture_id)
        selection = {"sources": {"rows": [capture.capture_id]}}
        result = self.publish(self.fingerprint(selection), self.operation(), selection=selection)
        hits = self.f.bundle.search("blue", passages=True, capture_id=capture.capture_id).hits
        row_hit, = [h for h in hits if self.f.bundle.resolve(h.citation).row == 1]
        row = self.f.bundle.resolve(row_hit.citation)
        self.assertEqual((row.text, row.row), ("blue,12", 1))
        citations = [self.remote_citation(capture, number) for number in (1, 2)]
        citations.extend([row_hit.citation.rsplit("/", 1)[0] + "/" + row.table_passage_id, row_hit.citation])
        local = [json.loads(json.dumps(dataclasses.asdict(self.f.bundle.resolve(c)))) for c in citations]
        self.assertTrue(any(e["figure_status"] == "available" for e in local))
        import shutil
        shutil.rmtree(self.f.vault)
        self.assertFalse(self.f.vault.exists())
        key, secret = self.service.enforce_read_only(objects_only=True)
        reader_client = self.service.client_for(key, secret)
        self.assertEqual(json.loads(reader_client.get_object(Bucket=self.service.bucket,
                                                               Key="manuals/current.json")["Body"].read())[
                             "publication_id"], result.publication_id)
        with self.assertRaises(ClientError) as denied:
            reader_client.list_objects_v2(Bucket=self.service.bucket, Prefix="manuals/")
        self.assertEqual(denied.exception.response["ResponseMetadata"]["HTTPStatusCode"], 403)
        home, tmp, work = (self.f.root / name for name in ("reader-home", "reader-tmp", "reader-work"))
        for directory in (home, tmp, work):
            directory.mkdir()
        env = {**os.environ, "AWS_ACCESS_KEY_ID": key, "AWS_SECRET_ACCESS_KEY": secret,
               "HOME": str(home), "TMPDIR": str(tmp), "PYTHONDONTWRITEBYTECODE": "1"}
        script = ("import dataclasses,json,sys; from knowflake import Publication; "
                  "p=Publication(sys.argv[1]); print(json.dumps([dataclasses.asdict(p.resolve(c)) "
                  "for c in sys.argv[2:]]))")
        start = len(self.service.requests)
        run = subprocess.run([sys.executable, "-c", script, self.target, *citations], cwd=work,
                             env=env, text=True, capture_output=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        remote = json.loads(run.stdout)
        for citation, expected, actual in zip(citations, local, remote, strict=True):
            self.assertEqual(actual.pop("bundle_id"), result.bundle_id)
            self.assertEqual(actual.pop("publication_id"), result.publication_id)
            expected["original_status"] = "withheld"
            self.assertEqual(actual, expected)
            cli = subprocess.run(["knowflake", "evidence", citation, "--remote", self.target, "--json"],
                                 cwd=work, env=env, text=True, capture_output=True, timeout=60)
            self.assertEqual(cli.returncode, 0, cli.stderr)
            payload = json.loads(cli.stdout)
            self.assertEqual(payload.pop("status"), "ok")
            self.assertEqual(payload, {**actual, "bundle_id": result.bundle_id,
                                       "publication_id": result.publication_id})
        self.assert_remote_requests(start)
        for directory in (home, tmp, work):
            self.assertEqual(list(directory.rglob("*")), [])

    def test_remote_current_and_pinned_follow_publication_switch(self):
        def capture(value, page):
            original = self.f.root / f"page-{page}.txt"
            original.write_text("Synthetic original", encoding="utf-8")
            reading = self.f.root / f"page-{page}.md"
            reading.write_text(f"# Limits\n\n{value} kB.\n", encoding="utf-8")
            metadata = self.f.root / f"page-{page}.json"
            metadata.write_text(json.dumps({"schema_version": 1, "items": [
                {"kind": "text", "byte_range": [10, 10 + len(f"{value} kB.")],
                 "locations": [{"pdf_page": page}]}]}), encoding="utf-8")
            return self.f.bundle.ingest(original, reading_copy=reading, metadata=metadata,
                                        title=f"Edition {value}", source_id="versions")

        a = capture(100, 28)
        self.f.bundle.promote(a.capture_id)
        selection_a = {"sources": {"versions": [a.capture_id]}}
        first = self.publish(self.fingerprint(selection_a), self.operation(), selection=selection_a)
        client, bucket = self.service.client, self.service.bucket
        first_pointer = client.get_object(Bucket=bucket, Key="manuals/current.json")["Body"].read()
        citation = self.remote_citation(a)
        reference = self.f.bundle.resolve(citation)
        self.assertIn("100 kB", reference.text)
        self.assertIn({"pdf_page": 28}, reference.locations)
        current, pinned = self.remote_reader(), self.remote_reader(first.publication_id)
        start = len(self.service.requests)
        initial = current.resolve(citation)
        self.assertEqual((initial.publication_id, initial.preferred), (first.publication_id, True))
        self.assert_remote_requests(start)
        b = capture(150, 26)
        self.f.bundle.promote(b.capture_id)
        selection_b = {"sources": {"versions": [a.capture_id, b.capture_id]}}
        second = self.publish(self.fingerprint(selection_b), self.operation(), selection=selection_b)
        start = len(self.service.requests)
        latest, historical = current.resolve(citation), pinned.resolve(citation)
        self.assertEqual((latest.publication_id, latest.preferred), (second.publication_id, False))
        self.assertEqual((historical.publication_id, historical.preferred), (first.publication_id, True))
        for evidence in (latest, historical):
            self.assertEqual((evidence.text, evidence.locations), (reference.text, reference.locations))
        self.assert_remote_requests(start)
        second_pointer = client.get_object(Bucket=bucket, Key="manuals/current.json")["Body"].read()
        client.put_object(Bucket=bucket, Key="manuals/current.json", Body=first_pointer)
        switched = []

        def switch(method, path):
            if method == "GET" and path.endswith(f"/publications/{first.publication_id}/manifest.json") and not switched:
                switched.append(True)
                client.put_object(Bucket=bucket, Key="manuals/current.json", Body=second_pointer)

        self.service.fault = switch
        start = len(self.service.requests)
        try:
            evidence = current.resolve(citation)
        finally:
            self.service.fault = None
        self.assertTrue(switched)
        self.assertEqual((evidence.publication_id, evidence.preferred, evidence.text, evidence.locations),
                         (first.publication_id, True, reference.text, reference.locations))
        wire = self.service.requests[start:]
        injected = [r for r in wire if r[0] == "PUT"]
        self.assertEqual(len(injected), 1)
        self.assertTrue(injected[0][1].endswith("/manuals/current.json"))
        self.assertTrue(all(method in ("GET", "HEAD") and path.startswith(f"/{bucket}/manuals/")
                            and "/index/" not in path for method, path, _ in wire if method != "PUT"))

    def test_remote_uncommitted_and_unselected_capture(self):
        first = self.publish(self.fingerprint(), self.operation())
        citation = self.remote_citation()
        original_current = self.service.client.get_object(Bucket=self.service.bucket,
                                                           Key="manuals/current.json")["Body"].read()
        selection = {"sources": {"manual": [self.f.a.capture_id, self.f.omitted.capture_id]}}
        self.f.bundle.promote(self.f.omitted.capture_id)
        fingerprint, operation = self.fingerprint(selection), self.operation()
        self.service.fault = lambda method, path: "fail" if method == "PUT" and path.endswith("/catalog.json") else None
        self.assert_error("publication_incomplete", lambda: self.publish(fingerprint, operation, selection=selection))
        self.service.fault = None
        self.assertEqual(self.service.client.get_object(Bucket=self.service.bucket,
                                                        Key="manuals/current.json")["Body"].read(), original_current)
        objects = self.objects()
        staged, = {key.split("/")[2] for key in objects if key.endswith("/manifest.json")} - {first.publication_id}
        for version in (staged, self.operation()):
            with self.subTest(version=version):
                start = len(self.service.requests)
                self.assert_error("unknown_publication", lambda version=version: self.remote_reader(version).resolve(citation))
                self.assert_remote_requests(start)
        start = len(self.service.requests)
        self.assert_error("invalid_request", lambda: self.remote_reader("NOT-A-UUID").resolve(citation))
        self.assertEqual(self.service.requests[start:], [])
        start = len(self.service.requests)
        self.assertEqual(self.remote_reader().resolve(citation).publication_id, first.publication_id)
        self.assert_error("unknown_capture", lambda: self.remote_reader().resolve(self.remote_citation(self.f.omitted)))
        self.assert_remote_requests(start)
        paths = [path for _, path, _ in self.service.requests[start:]]
        self.assertTrue(all("/publications/" not in path or f"/publications/{first.publication_id}/" in path
                            for path in paths))
        later = self.publish(fingerprint, operation, selection=selection)
        self.assertNotEqual(later.publication_id, first.publication_id)
        start = len(self.service.requests)
        self.assert_error("unknown_capture", lambda: self.remote_reader(first.publication_id).resolve(
            self.remote_citation(self.f.omitted)))
        self.assert_remote_requests(start)
        self.assertTrue(all("/publications/" not in path or f"/publications/{first.publication_id}/" in path or
                            f"/publications/{later.publication_id}/catalog.json" in path
                            for _, path, _ in self.service.requests[start:]))

    def test_remote_original_status_and_access(self):
        selection = {"sources": {"manual": [self.f.a.capture_id], "no-archive": [self.f.c.capture_id]}}
        first = self.publish(self.fingerprint(selection), self.operation(), selection=selection)
        citation, never = self.remote_citation(), self.remote_citation(self.f.c)
        original_path = self.f.bundle.read(self.f.a.path).metadata["preserved_original"]
        start = len(self.service.requests)
        withheld = self.remote_reader().resolve(citation, verify=True)
        self.assertEqual(withheld.original_status, "withheld")
        self.assertEqual(self.remote_reader().resolve(never, verify=True).original_status, "not_archived")
        self.assertFalse(any(path.endswith("/files/" + original_path) for _, path, _ in self.service.requests[start:]))
        self.assert_remote_requests(start)
        selection = {**selection, "originals": [self.f.shared]}
        second = self.publish(self.fingerprint(selection), self.operation(), selection=selection)
        key = f"manuals/publications/{second.publication_id}/files/{original_path}"
        client, bucket = self.service.client, self.service.bucket
        data = client.get_object(Bucket=bucket, Key=key)["Body"].read()
        self.assertEqual(hashlib.sha256(data).hexdigest(), self.f.shared)
        start = len(self.service.requests)
        available = self.remote_reader().resolve(citation, verify=True)
        self.assertEqual((available.original_status, available.verified_now), ("available", True))
        self.assert_remote_requests(start)
        client.put_object(Bucket=bucket, Key=key, Body=b"altered")
        start = len(self.service.requests)
        self.assertEqual(self.remote_reader().resolve(citation).original_status, "available")
        self.assertEqual(self.remote_reader().resolve(citation, verify=True).original_status, "damaged")
        self.assert_remote_requests(start)
        client.delete_object(Bucket=bucket, Key=key)
        start = len(self.service.requests)
        self.assertEqual(self.remote_reader().resolve(citation, verify=True).original_status, "missing")
        self.assert_remote_requests(start)
        client.put_object(Bucket=bucket, Key=key, Body=data)
        self.service.fault = lambda method, path: "echo" if path.endswith("/" + key) else None
        start = len(self.service.requests)
        self.assert_error("access_denied", lambda: self.remote_reader().resolve(citation, verify=True))
        self.assert_remote_requests(start)
        self.service.fault = None
        self.assertNotEqual(first.publication_id, second.publication_id)

    def test_remote_integrity_of_records_and_bound_files(self):
        from botocore.exceptions import ClientError

        published = self.publish(self.fingerprint(), self.operation())
        client, bucket = self.service.client, self.service.bucket
        prefix = f"manuals/publications/{published.publication_id}/"
        base = str(Path(self.f.a.path).parent)
        keys = ["manuals/current.json", prefix + "catalog.json", prefix + "manifest.json",
                prefix + "files/sources/manual/source.json", prefix + "files/" + self.f.a.path,
                prefix + "files/" + base + "/capture.json"]
        citation = self.remote_citation()
        for key in keys:
            data = client.get_object(Bucket=bucket, Key=key)["Body"].read()
            for change in ("altered", "removed"):
                with self.subTest(key=key, change=change):
                    if change == "altered":
                        client.put_object(Bucket=bucket, Key=key, Body=b"damaged")
                    else:
                        client.delete_object(Bucket=bucket, Key=key)
                    try:
                        if change == "altered":
                            self.assertEqual(client.get_object(Bucket=bucket, Key=key)["Body"].read(), b"damaged")
                        else:
                            with self.assertRaises(ClientError) as missing:
                                client.head_object(Bucket=bucket, Key=key)
                            self.assertEqual(missing.exception.response["ResponseMetadata"]["HTTPStatusCode"], 404)
                        start = len(self.service.requests)
                        code = ("publication_unavailable" if key == "manuals/current.json" and change == "removed"
                                else "damaged_publication")
                        self.assert_error(code, lambda: self.remote_reader().resolve(citation, verify=True))
                        self.assert_remote_requests(start)
                    finally:
                        client.put_object(Bucket=bucket, Key=key, Body=data)
        for name, passage, field in (("limits.csv", 3, "table_status"), ("figure.png", 2, "figure_status")):
            key = prefix + "files/" + base + "/" + name
            data = client.get_object(Bucket=bucket, Key=key)["Body"].read()
            for change in ("altered", "removed"):
                with self.subTest(name=name, change=change):
                    if change == "altered":
                        client.put_object(Bucket=bucket, Key=key, Body=b"damaged")
                    else:
                        client.delete_object(Bucket=bucket, Key=key)
                    try:
                        if change == "altered":
                            self.assertEqual(client.get_object(Bucket=bucket, Key=key)["Body"].read(), b"damaged")
                        else:
                            with self.assertRaises(ClientError) as missing:
                                client.head_object(Bucket=bucket, Key=key)
                            self.assertEqual(missing.exception.response["ResponseMetadata"]["HTTPStatusCode"], 404)
                        start = len(self.service.requests)
                        try:
                            evidence = self.remote_reader().resolve(self.remote_citation(passage=passage), verify=True)
                        except KnowflakeError as error:
                            self.assertEqual(error.code, "damaged_publication")
                        else:
                            self.assertEqual(getattr(evidence, field), "damaged" if change == "altered" else "missing")
                            if field == "table_status":
                                self.assertFalse(evidence.text)
                        self.assert_remote_requests(start)
                    finally:
                        client.put_object(Bucket=bucket, Key=key, Body=data)

    def test_remote_resolution_does_not_read_index(self):
        published = self.publish(self.fingerprint(), self.operation())
        objects = self.objects()
        index = [key for key in objects if key.startswith(f"manuals/publications/{published.publication_id}/index/")]
        self.assertTrue(index)
        for key in index:
            self.service.client.delete_object(Bucket=self.service.bucket, Key=key)
        start = len(self.service.requests)
        result = self.remote_reader().resolve(self.remote_citation(), verify=True)
        self.assertEqual(result.text, self.f.bundle.resolve(self.remote_citation(), verify=True).text)
        self.assert_remote_requests(start)

    def test_remote_refuses_unknown_schema_and_escaping_manifest_path(self):
        published = self.publish(self.fingerprint(), self.operation())
        client, bucket = self.service.client, self.service.bucket
        prefix = f"manuals/publications/{published.publication_id}/"
        current_key, catalog_key, manifest_key = "manuals/current.json", prefix + "catalog.json", prefix + "manifest.json"
        saved = {key: client.get_object(Bucket=bucket, Key=key)["Body"].read()
                 for key in (current_key, catalog_key, manifest_key)}
        current = json.loads(saved[current_key])
        current["schema_version"] = 999
        client.put_object(Bucket=bucket, Key=current_key, Body=json.dumps(current).encode())
        start = len(self.service.requests)
        self.assert_error("unsupported_publication", lambda: self.remote_reader().resolve(self.remote_citation()))
        self.assert_remote_requests(start)
        manifest = json.loads(saved[manifest_key])
        entry = next(item for item in manifest["objects"] if item["path"].endswith("/capture.json"))
        entry["path"] = "../../outside-secret"
        manifest_bytes = json.dumps(manifest).encode()
        catalog = json.loads(saved[catalog_key])
        item = next(item for item in catalog["publications"] if item["publication_id"] == published.publication_id)
        item["manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
        catalog_bytes = json.dumps(catalog).encode()
        current = json.loads(saved[current_key])
        current["catalog_sha256"] = hashlib.sha256(catalog_bytes).hexdigest()
        for key, data in ((manifest_key, manifest_bytes), (catalog_key, catalog_bytes),
                          (current_key, json.dumps(current).encode())):
            client.put_object(Bucket=bucket, Key=key, Body=data)
        start = len(self.service.requests)
        self.assert_error("damaged_publication", lambda: self.remote_reader().resolve(self.remote_citation()))
        self.assert_remote_requests(start)
        self.assertFalse(any("outside-secret" in path for _, path, _ in self.service.requests[start:]))
        reading_path = self.f.a.path
        companion_path = str(Path(reading_path).with_name("capture.json"))
        companion_key, reading_key = prefix + "files/" + companion_path, prefix + "files/" + reading_path
        companion = json.loads(client.get_object(Bucket=bucket, Key=companion_key)["Body"].read())
        next(p for p in companion["passages"] if p["kind"] == "figure")["path"] = "../../outside-secret"
        companion_bytes = json.dumps(companion).encode()
        reading_bytes = client.get_object(Bucket=bucket, Key=reading_key)["Body"].read()
        reading_bytes, count = re.subn(rb"(?m)^companion_sha256: [0-9a-f]{64}$",
                                       b"companion_sha256: " + hashlib.sha256(companion_bytes).hexdigest().encode(),
                                       reading_bytes)
        self.assertEqual(count, 1)
        manifest = json.loads(saved[manifest_key])
        for path, data in ((companion_path, companion_bytes), (reading_path, reading_bytes)):
            entries = [item for item in manifest["objects"] if item["path"] == "files/" + path]
            entries += [item for source in manifest["sources"] for capture in source["captures"]
                        for item in capture["files"] if item["path"] == path]
            self.assertEqual(len(entries), 2)
            for entry in entries:
                entry["sha256"], entry["bytes"] = hashlib.sha256(data).hexdigest(), len(data)
        manifest_bytes = json.dumps(manifest).encode()
        catalog = json.loads(saved[catalog_key])
        next(item for item in catalog["publications"] if item["publication_id"] == published.publication_id)[
            "manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
        catalog_bytes = json.dumps(catalog).encode()
        current = json.loads(saved[current_key])
        current["catalog_sha256"] = hashlib.sha256(catalog_bytes).hexdigest()
        for key, data in ((companion_key, companion_bytes), (reading_key, reading_bytes),
                          (manifest_key, manifest_bytes), (catalog_key, catalog_bytes),
                          (current_key, json.dumps(current).encode())):
            client.put_object(Bucket=bucket, Key=key, Body=data)
        start = len(self.service.requests)
        self.assert_error("damaged_publication", lambda: self.remote_reader().resolve(
            self.remote_citation(passage=2), verify=True))
        self.assert_remote_requests(start)
        self.assertFalse(any("outside-secret" in path for _, path, _ in self.service.requests[start:]))

    def test_remote_refusals_do_not_disclose_or_redirect(self):
        from unittest.mock import patch

        published = self.publish(self.fingerprint(), self.operation())
        citation = self.remote_citation()
        foreign = citation.replace(published.bundle_id, self.operation())
        cases = [(foreign, "unknown_bundle"), (self.remote_citation(passage=999999), "unknown_passage")]
        for value, code in cases:
            with self.subTest(code=code):
                start = len(self.service.requests)
                error = self.assert_error(code, lambda value=value: self.remote_reader().resolve(value))
                self.assert_remote_requests(start)
                forbidden = ("fixture-key", "fixture-secret", self.f.omitted.capture_id,
                             "OmittedSecretTitle", str(self.f.root))
                for secret in forbidden:
                    self.assertNotIn(secret, str(error))
                for json_output in (False, True):
                    args = ["knowflake", "evidence", value, "--remote", self.target]
                    if json_output:
                        args.append("--json")
                    start = len(self.service.requests)
                    run = subprocess.run(args, cwd=self.f.root, capture_output=True, text=True, timeout=60)
                    self.assertEqual(run.returncode, 1)
                    if json_output:
                        self.assertEqual(json.loads(run.stdout)["code"], code)
                    for secret in forbidden:
                        self.assertNotIn(secret, run.stdout + run.stderr)
                    self.assert_remote_requests(start)
        for action in ("echo", "echo-path"):
            self.service.fault = lambda method, path, action=action: action if path.endswith("/capture.json") else None
            for json_output in (False, True):
                args = ["knowflake", "evidence", citation, "--remote", self.target]
                if json_output:
                    args.append("--json")
                start = len(self.service.requests)
                run = subprocess.run(args, cwd=self.f.root, capture_output=True, text=True, timeout=60)
                self.assertEqual(run.returncode, 1)
                if json_output:
                    self.assertEqual(json.loads(run.stdout)["code"], "access_denied")
                for forbidden in ("fixture-key", "fixture-secret", self.f.omitted.capture_id,
                                  "OmittedSecretTitle", str(self.f.root)):
                    self.assertNotIn(forbidden, run.stdout + run.stderr)
                self.assert_remote_requests(start)
        self.service.fault = None
        empty_target = self.target.replace("/manuals?", "/empty?")
        start = len(self.service.requests)
        with patch.object(self, "target", empty_target):
            self.assert_error("publication_unavailable", lambda: self.remote_reader().resolve(citation))
        self.assertTrue(all(method in ("GET", "HEAD") and path.startswith(f"/{self.service.bucket}/empty/")
                            for method, path, _ in self.service.requests[start:]))
        unreachable = self.target.replace(self.service.endpoint, "http://127.0.0.1:1")
        with patch.object(self, "target", unreachable):
            self.assert_error("publication_unavailable", lambda: self.remote_reader().resolve(citation))
        for env, code in (({"AWS_ENDPOINT_URL": "http://wrong.invalid"}, "invalid_environment"),
                          ({"AWS_ACCESS_KEY_ID": "", "AWS_SECRET_ACCESS_KEY": ""}, "credentials_unavailable")):
            with self.subTest(code=code), patch.dict(os.environ, env):
                start = len(self.service.requests)
                error = self.assert_error(code, lambda: self.remote_reader().resolve(citation))
                self.assertEqual(self.service.requests[start:], [])
                for json_output in (False, True):
                    args = ["knowflake", "evidence", citation, "--remote", self.target]
                    if json_output:
                        args.append("--json")
                    run = subprocess.run(args, cwd=self.f.root, capture_output=True, text=True, timeout=60)
                    self.assertEqual(run.returncode, 1)
                    if json_output:
                        self.assertEqual(json.loads(run.stdout)["code"], code)
                    for secret in ("fixture-key", "fixture-secret", self.f.omitted.capture_id,
                                   "OmittedSecretTitle", str(self.f.root)):
                        self.assertNotIn(secret, str(error) + run.stdout + run.stderr)
                self.assertEqual(self.service.requests[start:], [])
        refusals = [(self.remote_citation(self.f.omitted), ("--remote", self.target), "unknown_capture"),
                    (citation, ("--remote", empty_target), "publication_unavailable"),
                    (citation, ("--remote", unreachable), "publication_unavailable"),
                    (citation, ("--publication", published.publication_id), "invalid_request"),
                    ("not-a-citation", ("--remote", self.target), "invalid_request")]
        for value, options, code in refusals:
            for json_output in (False, True):
                args = ["knowflake", "evidence", value, *options, *(["--json"] if json_output else [])]
                start = len(self.service.requests)
                run = subprocess.run(args, cwd=self.f.root, capture_output=True, text=True, timeout=60)
                prefix = "empty" if empty_target in options else "manuals"
                self.assertTrue(all(method in ("GET", "HEAD") and path.startswith(f"/{self.service.bucket}/{prefix}/")
                                    and "/index/" not in path for method, path, _ in self.service.requests[start:]))
                self.assertEqual(run.returncode, 1)
                if json_output:
                    self.assertEqual(json.loads(run.stdout)["code"], code)
                for secret in ("fixture-key", "fixture-secret", self.f.unselected.capture_id,
                               "UnselectedSecretTitle", "OmittedSecretTitle", str(self.f.root)):
                    self.assertNotIn(secret, run.stdout + run.stderr)

    def test_remote_reads_only_what_the_citation_needs(self):
        selection = {**self.selection, "originals": [self.f.shared]}
        published = self.publish(self.fingerprint(selection), self.operation(), selection=selection)
        folder = f"/{self.service.bucket}/manuals/publications/{published.publication_id}/"
        files, base = folder + "files/", str(Path(self.f.a.path).parent)
        always = [("GET", path) for path in (
            f"/{self.service.bucket}/manuals/current.json", folder + "catalog.json", folder + "manifest.json",
            files + "sources/manual/source.json", files + self.f.a.path, files + base + "/capture.json")]
        original = files + self.f.bundle.read(self.f.a.path).metadata["preserved_original"]
        for verify, checked in ((False, "HEAD"), (True, "GET")):
            for passage, needed in ((1, []), (2, [(checked, f"{files}{base}/figure.png")]),
                                    (3, [("GET", f"{files}{base}/limits.csv")])):
                with self.subTest(verify=verify, passage=passage):
                    start = len(self.service.requests)
                    evidence = self.remote_reader().resolve(self.remote_citation(passage=passage), verify=verify)
                    self.assertEqual((evidence.original_status, evidence.verified_now), ("available", verify))
                    self.assertEqual([(method, path) for method, path, _ in self.service.requests[start:]],
                                     [*always, *needed, (checked, original)])
        # Reading works without the packages of the search index.
        code = ("import sys; sys.modules['lancedb'] = None; from knowflake import Publication; "
                "print(Publication(sys.argv[1]).resolve(sys.argv[2]).publication_id)")
        run = subprocess.run([sys.executable, "-c", code, self.target, self.remote_citation()],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual((run.returncode, run.stdout.strip()), (0, published.publication_id), run.stderr)
        # Material that is gone was not verified.
        self.service.client.delete_object(Bucket=self.service.bucket, Key=original.split("/", 2)[2])
        self.assertFalse(self.remote_reader().resolve(self.remote_citation(), verify=True).verified_now)


@unittest.skipUnless(OPTIONAL_PUBLICATION, "publication tests need obstore, lancedb, moto and boto3")
class PublishedSearchTest(unittest.TestCase):
    f: Any
    service: Any
    selection: Any
    target: str
    setUp = PublicationUploadTest.setUp
    fingerprint = PublicationUploadTest.fingerprint
    publish = PublicationUploadTest.publish
    operation = PublicationUploadTest.operation
    objects = PublicationUploadTest.objects
    assert_error = PublicationUploadTest.assert_error
    remote_reader = PublicationUploadTest.remote_reader
    remote_citation = PublicationUploadTest.remote_citation

    def oracle(self, selection, model=None):
        import shutil

        path = self.f.root / ("oracle-" + self.operation())
        shutil.copytree(self.f.vault, path)
        for source in (path / "sources").iterdir():
            if not source.is_dir():
                continue
            if source.name not in selection["sources"]:
                shutil.rmtree(source)
                continue
            for child in source.iterdir():
                if child.is_dir() and child.name not in selection["sources"][source.name]:
                    shutil.rmtree(child)
        bundle = Bundle(path)
        bundle.refresh_search(backend="lancedb", model=model)
        return bundle

    def check_equal(self, result, local, published):
        actual = dataclasses.asdict(result)
        self.assertEqual(actual.pop("bundle_id"), published.bundle_id)
        self.assertEqual(actual.pop("publication_id"), published.publication_id)
        self.assertEqual(actual, dataclasses.asdict(local))

    def test_selected_oracle_is_local_and_excludes_unpublished_capture(self):
        oracle = self.oracle(self.selection)
        hit = oracle.search("Blue", passages=True, backend="lancedb")
        self.assertTrue(hit.hits)
        self.assertTrue(all(h.capture_id == self.f.a.capture_id for h in hit.hits))
        self.assertEqual(oracle.search("OmittedSecretText", passages=True, backend="lancedb").hits, [])
        self.assertEqual(oracle.search("missingword", passages=True, backend="lancedb", source_id="manual").hits, [])

    def exercise_reader(self, model=None):
        from unittest.mock import patch

        from botocore.exceptions import ClientError

        mode = "hybrid" if model else "text"
        published = self.publish(self.fingerprint(model=model), self.operation(), model=model)
        oracle = self.oracle(self.selection, model=model)
        local = [oracle.search(q, passages=True, backend="lancedb", mode=mode, model=model)
                 for q in ("Blue", "999-ABSENT-123")]
        self.assertTrue(local[0].hits)
        self.assertEqual(local[1].hits, [])
        self.service.client.put_object(Bucket=self.service.bucket, Key="outside/hidden", Body=b"no")
        key, secret = self.service.enforce_read_only(prefix_only=True)
        client = self.service.client_for(key, secret)
        for forbidden in (lambda: client.put_object(Bucket=self.service.bucket, Key="manuals/denied", Body=b"no"),
                          lambda: client.get_object(Bucket=self.service.bucket, Key="outside/hidden"),
                          lambda: client.list_objects_v2(Bucket=self.service.bucket, Prefix="outside/")):
            with self.assertRaises(ClientError) as denied:
                forbidden()
            self.assertEqual(denied.exception.response["ResponseMetadata"]["HTTPStatusCode"], 403)
        client.list_objects_v2(Bucket=self.service.bucket, Prefix="manuals/")
        home, tmp, work = (self.f.root / (mode + "-" + name) for name in ("home", "tmp", "work"))
        for directory in (home, tmp, work):
            directory.mkdir()
        env = {**os.environ, "AWS_ACCESS_KEY_ID": key, "AWS_SECRET_ACCESS_KEY": secret,
               "HOME": str(home), "TMPDIR": str(tmp), "PYTHONDONTWRITEBYTECODE": "1"}
        script = ("import dataclasses,json,sys; from knowflake import Publication; "
                  "p=Publication(sys.argv[1]); print(json.dumps([dataclasses.asdict(p.search(q,mode=sys.argv[2],"
                  "model=sys.argv[3] or None)) for q in sys.argv[4:]]))")
        with patch.dict(os.environ, {"AWS_ACCESS_KEY_ID": key, "AWS_SECRET_ACCESS_KEY": secret}):
            start = len(self.service.requests)
            proc = subprocess.run([sys.executable, "-c", script, self.target, mode, str(model or ""),
                                   "Blue", "999-ABSENT-123"], cwd=work, env=env,
                                  text=True, capture_output=True, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            for actual, expected in zip(payload, local, strict=True):
                self.assertEqual(actual.pop("bundle_id"), published.bundle_id)
                self.assertEqual(actual.pop("publication_id"), published.publication_id)
                self.assertEqual(actual, json.loads(json.dumps(dataclasses.asdict(expected))))
            for q, expected in zip(("Blue", "999-ABSENT-123"), local, strict=True):
                args = ["knowflake", "search", q, "--passages", "--remote", self.target]
                if model:
                    args += ["--mode", "hybrid", "--model", str(model)]
                for json_output in (False, True):
                    run = subprocess.run([*args, *(["--json"] if json_output else [])], cwd=work,
                                         env=env, text=True, capture_output=True, timeout=120)
                    self.assertEqual(run.returncode, 0 if json_output or expected.hits else 1, run.stderr)
                    if json_output:
                        result = json.loads(run.stdout)
                        self.assertEqual(result.pop("status"), "ok")
                        self.assertEqual(result.pop("bundle_id"), published.bundle_id)
                        self.assertEqual(result.pop("publication_id"), published.publication_id)
                        self.assertEqual(result, json.loads(json.dumps(dataclasses.asdict(expected))))
                    else:
                        self.assertIn(published.publication_id, run.stdout)
            for (method, path, _), query in zip(self.service.requests[start:], self.service.queries[start:], strict=True):
                self.assertIn(method, ("GET", "HEAD"))
                if path.rstrip("/") == f"/{self.service.bucket}":
                    self.assertEqual(query.get("list-type"), ["2"])
                    self.assertTrue(query.get("prefix", [""])[0].startswith(
                        f"manuals/publications/{published.publication_id}/"))
                else:
                    self.assertTrue(path.startswith(f"/{self.service.bucket}/manuals/"), path)
                    if "/index/" in path:
                        self.assertIn(f"/publications/{published.publication_id}/index/", path)
        for directory in (home, tmp, work):
            self.assertEqual(list(directory.rglob("*")), [])

    def test_text_python_and_cli_read_only(self):
        self.exercise_reader()

    def test_cli_remote_search_from_empty_directory(self):
        published = self.publish(self.fingerprint(), self.operation())
        oracle = self.oracle(self.selection)
        expected = oracle.search("Blue", passages=True, backend="lancedb")
        self.assertTrue(expected.hits)
        work = self.f.root / "empty-reader"
        work.mkdir()
        run = subprocess.run(["knowflake", "search", "Blue", "--passages", "--remote", self.target, "--json"],
                             cwd=work, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        payload = json.loads(run.stdout)
        self.assertEqual(payload.pop("status"), "ok")
        self.assertEqual(payload.pop("publication_id"), published.publication_id)
        self.assertEqual(payload.pop("bundle_id"), published.bundle_id)
        self.assertEqual(payload, json.loads(json.dumps(dataclasses.asdict(expected))))

    def test_independent_client_can_damage_index_without_damaging_evidence(self):
        from botocore.exceptions import ClientError

        published = self.publish(self.fingerprint(), self.operation())
        objects = self.objects()
        key = next(key for key in objects if key.startswith(f"manuals/publications/{published.publication_id}/index/"))
        client, bucket = self.service.client, self.service.bucket
        data = client.get_object(Bucket=bucket, Key=key)["Body"].read()
        client.put_object(Bucket=bucket, Key=key, Body=b"altered")
        self.assertEqual(client.get_object(Bucket=bucket, Key=key)["Body"].read(), b"altered")
        client.delete_object(Bucket=bucket, Key=key)
        with self.assertRaises(ClientError) as missing:
            client.head_object(Bucket=bucket, Key=key)
        self.assertEqual(missing.exception.response["ResponseMetadata"]["HTTPStatusCode"], 404)
        self.assertEqual(self.remote_reader().resolve(self.remote_citation()).capture_id, self.f.a.capture_id)
        client.put_object(Bucket=bucket, Key=key, Body=data)

    @unittest.skipUnless(os.environ.get("KNOWFLAKE_TEST_E5_DIR"), "local E5 model not supplied")
    def test_hybrid_python_and_cli_read_only(self):
        self.exercise_reader(model=os.environ["KNOWFLAKE_TEST_E5_DIR"])

    def exercise_scope(self, model=None):
        selected = self.f.bundle.ingest(text="storage range −25 to +75 °C", title="Selected",
                                        source_id="range", scope="excerpt")
        old = self.f.bundle.ingest(text="storage obsolete", title="Old", source_id="range")
        excluded = self.f.bundle.ingest(text="\n\n".join(["storage storage storage"] * 35),
                                        title="Competing", source_id="competitor")
        self.f.bundle.promote(selected.capture_id)
        selection = {"sources": {"range": [selected.capture_id, old.capture_id],
                                 "competitor": [excluded.capture_id]}}
        published = self.publish(self.fingerprint(selection, model=model), self.operation(),
                                 selection=selection, model=model)
        oracle = self.oracle(selection, model=model)
        mode = "hybrid" if model else "text"
        stronger = oracle.search("storage", passages=True, backend="lancedb", mode=mode, model=model, limit=25)
        self.assertEqual(len(stronger.hits), 25)
        self.assertEqual({hit.capture_id for hit in stronger.hits}, {excluded.capture_id})
        cases = [("storage", {"source_id": "range"}),
                 ("storage", {"source_id": "range", "history": True}),
                 ("storage", {"source_id": "competitor", "limit": 30}),
                 ("storage", {"capture_id": old.capture_id}),
                 ("storage", {"source_id": "range", "capture_id": excluded.capture_id}),
                 ("storage", {"source_id": "unknown"}),
                 ("storage", {"capture_id": self.f.omitted.capture_id}),
                 ("999-ABSENT-123", {"source_id": "range"})]
        for query, options in cases:
            with self.subTest(query=query, options=options):
                local = oracle.search(query, passages=True, backend="lancedb", mode=mode, model=model, **options)
                if query == "storage" and options == {"source_id": "range"}:
                    self.assertTrue(local.hits)
                    self.assertEqual({hit.capture_id for hit in local.hits}, {selected.capture_id})
                if options.get("source_id") == "competitor":
                    self.assertGreater(len(local.hits), 25)
                if query == "999-ABSENT-123":
                    self.assertEqual(local.hits, [])
                    self.assertIn("excerpt: coverage of the source is partial", local.warnings)
                actual = self.remote_reader().search(query, mode=mode, model=model, **options)
                self.check_equal(actual, local, published)

    def test_text_scope_before_cutoff(self):
        self.exercise_scope()

    @unittest.skipUnless(os.environ.get("KNOWFLAKE_TEST_E5_DIR"), "local E5 model not supplied")
    def test_hybrid_scope_before_cutoff(self):
        self.exercise_scope(model=os.environ["KNOWFLAKE_TEST_E5_DIR"])

    def test_identifier_rules_and_tie_across_cutoff(self):
        text = "\n\n".join(["shared text"] * 30 + ["102-IN-38", "102_IN_38", "E0257", "E0257.1", "X/E0257"])
        capture = self.f.bundle.ingest(text=text, title="Identifiers", source_id="identifiers")
        selection = {"sources": {"identifiers": [capture.capture_id]}}
        published = self.publish(self.fingerprint(selection), self.operation(), selection=selection)
        oracle = self.oracle(selection)
        for query, limit in (("shared", 27), ("102-IN-38", 5), ("E0257", 5)):
            with self.subTest(query=query):
                local = oracle.search(query, passages=True, backend="lancedb", limit=limit)
                if query == "shared":
                    self.assertEqual(len(local.hits), 27)
                    citations = [cast(str, h.citation) for h in local.hits]
                    self.assertEqual(citations, sorted(citations))
                else:
                    self.assertEqual(len(local.hits), 1)
                    self.assertEqual(oracle.resolve(cast(str, local.hits[0].citation)).text, query)
                self.check_equal(self.remote_reader().search(query, limit=limit), local, published)

    def test_index_failure_does_not_prevent_resolution(self):
        published = self.publish(self.fingerprint(), self.operation())
        objects = self.objects()
        keys = [key for key in objects if key.startswith(f"manuals/publications/{published.publication_id}/index/")]
        self.assertTrue(keys)
        client, bucket = self.service.client, self.service.bucket
        reader = self.remote_reader()
        citation = self.remote_citation()
        for change in ("missing", "altered", "denied", "all-missing"):
            with self.subTest(change=change):
                affected = keys if change == "all-missing" else keys[:1]
                try:
                    if change == "denied":
                        self.service.fault = lambda method, path: "echo" if path.endswith("/" + keys[0]) else None
                    elif change == "altered":
                        client.put_object(Bucket=bucket, Key=keys[0], Body=b"altered")
                    else:
                        for key in affected:
                            client.delete_object(Bucket=bucket, Key=key)
                    self.assert_error("access_denied" if change == "denied" else "index_unavailable",
                                      lambda: reader.search("Blue"))
                    self.assertEqual(reader.resolve(citation).capture_id, self.f.a.capture_id)
                finally:
                    self.service.fault = None
                    for key in affected:
                        client.put_object(Bucket=bucket, Key=key, Body=objects[key])

    def test_stalled_reads_and_steady_progress(self):
        import time
        from unittest.mock import patch

        self.publish(self.fingerprint(), self.operation())
        reader = self.remote_reader()

        def stall(method, path):
            if "/index/" in path:
                time.sleep(3)
                return "fail"

        self.service.fault = stall
        with patch("knowflake.publication_reader.READ_STALL", 1):
            start = time.monotonic()
            self.assert_error("publication_unavailable", lambda: reader.search("Blue"))
            # Allow for native retries, one diagnostic read and backoff.
            self.assertLess(time.monotonic() - start, 8)
            with patch("lancedb.connect", side_effect=OSError):
                start = time.monotonic()
                self.assert_error("publication_unavailable", lambda: reader.search("Blue"))
                elapsed = time.monotonic() - start
                self.assertGreaterEqual(elapsed, 1)
                self.assertLess(elapsed, 2)

            self.service.fault = lambda method, path: "slow" if path.endswith("/catalog.json") else None
            start = time.monotonic()
            self.assertTrue(reader.search("Blue").hits)
            self.assertGreater(time.monotonic() - start, 1)

    def test_foreign_index_object_unreachable_index_and_altered_capture(self):
        published = self.publish(self.fingerprint(), self.operation())
        client, bucket, reader = self.service.client, self.service.bucket, self.remote_reader()
        folder = f"manuals/publications/{published.publication_id}/"
        # LanceDB would open this name as a newer version of the table.
        newer = folder + "index/passages.lance/_versions/18446744073709551000.manifest"
        client.put_object(Bucket=bucket, Key=newer, Body=b"foreign")
        self.assert_error("index_unavailable", lambda: reader.search("Blue"))
        client.delete_object(Bucket=bucket, Key=newer)
        self.service.fault = lambda method, path: "fail" if "/index/" in path else None
        self.assert_error("publication_unavailable", lambda: reader.search("Blue"))
        # Only a listing that LanceDB sends itself is denied; the first one and every object stay readable.
        for listing in ("index/__manifest/_versions/", "index/passages.lance/_versions/"):
            with self.subTest(denied=listing):
                self.service.fault = lambda method, path, listing=listing: (
                    "echo" if self.service.queries[-1].get("prefix") == [folder + listing] else None)
                self.assert_error("access_denied", lambda: reader.search("Blue"))
        self.service.fault = None
        self.assertTrue(reader.search("Blue").hits)
        key = f"{folder}files/sources/manual/{self.f.a.capture_id}/capture.md"
        data = client.get_object(Bucket=bucket, Key=key)["Body"].read()
        client.put_object(Bucket=bucket, Key=key, Body=data[:-1] + b"~")
        self.assert_error("broken_preference", lambda: reader.search("Blue"))
        for options in ({"history": True}, {"capture_id": self.f.a.capture_id}):
            self.assert_error("damaged_publication", lambda options=options: reader.search("Blue", **options))

    def test_broken_preference_is_not_hidden_by_a_miss_or_an_index_failure(self):
        selection = {"sources": {"manual": [self.f.a.capture_id, self.f.omitted.capture_id],
                                 "selected": [self.f.b.capture_id]}}
        published = self.publish(self.fingerprint(selection), self.operation(), selection=selection)
        client, bucket, reader = self.service.client, self.service.bucket, self.remote_reader()
        folder = f"manuals/publications/{published.publication_id}/"
        objects = self.objects()
        source = f"{folder}files/sources/manual/"
        companion = f"{source}{self.f.a.capture_id}/capture.json"
        index = next(key for key in objects if key.startswith(folder + "index/"))
        miss = "999-ABSENT-123"

        def put(key, data):
            client.put_object(Bucket=bucket, Key=key, Body=data)

        # Unknown objects outside the index are ignored, also a key that S3 clients cannot normalize.
        for unknown in ("files/unknown", "other//key"):
            with self.subTest(unknown=unknown):
                put(folder + unknown, b"unknown")
                self.assertEqual(reader.search(miss).hits, [])
                self.assertTrue(reader.search("Blue").hits)
                client.delete_object(Bucket=bucket, Key=companion)
                self.assert_error("broken_preference", lambda: reader.search(miss))
                put(companion, objects[companion])
                client.delete_object(Bucket=bucket, Key=folder + unknown)

        for key, data in ((companion, None), (companion, objects[companion][:-1]), (source + "source.json", None),
                          (f"{source}{self.f.a.capture_id}/limits.csv", None)):
            with self.subTest(key=key.rsplit("/", 1)[-1], deleted=data is None):
                if data is None:
                    client.delete_object(Bucket=bucket, Key=key)
                else:
                    put(key, data)
                for options in ({}, {"source_id": "selected"}):
                    self.assert_error("broken_preference", lambda options=options: reader.search(miss, **options))
                for options in ({"history": True}, {"capture_id": self.f.omitted.capture_id}):
                    self.assertEqual(reader.search(miss, **options).hits, [])
                client.delete_object(Bucket=bucket, Key=index)
                self.assert_error("broken_preference", lambda: reader.search(miss))
                self.assert_error("index_unavailable", lambda: reader.search(miss, history=True))
                put(index, objects[index])
                put(key, objects[key])
        # The same size shows only when the search reads the file, here for the warnings of a scoped miss.
        put(companion, objects[companion][:-1] + b"~")
        self.assert_error("broken_preference", lambda: reader.search(miss, source_id="manual"))
        self.assert_error("damaged_publication", lambda: reader.search(miss, source_id="manual", history=True))
        put(companion, objects[companion])
        self.assertEqual(reader.search(miss).hits, [])

    def test_row_hit_needs_its_intact_table(self):
        mapping = self.f.root / "rows.json"
        mapping.write_text(json.dumps({"schema_version": 1, "capture_scope": "excerpt", "items": [
            {"kind": "table", "path": "limits.csv", "label": "Limits", "locations": [{"pdf_page": 1}],
             "rows": [{"row": 1, "locations": [{"pdf_page": 1}]}]}]}), encoding="utf-8")
        capture = self.f.bundle.ingest(self.f.root / "shared.txt", reading_copy=self.f.root / "reading.md",
                                       metadata=mapping, assets=["figure.png", "limits.csv"], title="Rows",
                                       source_id="rows")
        self.f.bundle.promote(capture.capture_id)
        selection = {"sources": {"rows": [capture.capture_id]}}
        published = self.publish(self.fingerprint(selection), self.operation(), selection=selection)
        reader = self.remote_reader()
        local = self.oracle(selection).search("12", passages=True, backend="lancedb")
        self.assertEqual([self.f.bundle.resolve(hit.citation).row for hit in local.hits], [1])
        self.check_equal(reader.search("12"), local, published)
        key = (f"manuals/publications/{published.publication_id}/files/sources/rows/{capture.capture_id}/limits.csv")
        client, bucket = self.service.client, self.service.bucket
        data = client.get_object(Bucket=bucket, Key=key)["Body"].read()
        self.service.fault = lambda method, path: "echo" if path.endswith(key) else None
        self.assert_error("access_denied", lambda: reader.search("12"))
        self.service.fault = None
        for body in (None, data.replace(b"12", b"99")):
            with self.subTest(deleted=body is None):
                if body is None:
                    client.delete_object(Bucket=bucket, Key=key)
                else:
                    client.put_object(Bucket=bucket, Key=key, Body=body)
                self.assert_error("broken_preference", lambda: reader.search("12"))
                self.assert_error("damaged_publication", lambda: reader.search("12", history=True))

    def test_text_publication_rejects_hybrid_but_still_resolves(self):
        published = self.publish(self.fingerprint(), self.operation())
        reader = self.remote_reader()
        model = os.environ.get("KNOWFLAKE_TEST_E5_DIR")
        if not model:
            self.skipTest("local E5 model not supplied")
        self.assert_error("index_unavailable", lambda: reader.search("Blue", mode="hybrid", model=model))
        self.assertEqual(reader.resolve(self.remote_citation()).publication_id, published.publication_id)
        self.assertTrue(reader.search("Blue").hits)

    @unittest.skipUnless(os.environ.get("KNOWFLAKE_TEST_E5_DIR"), "local E5 model not supplied")
    def test_hybrid_missing_and_altered_model(self):
        import shutil

        model = Path(os.environ["KNOWFLAKE_TEST_E5_DIR"])
        self.publish(self.fingerprint(model=model), self.operation(), model=model)
        altered = self.f.root / "altered-model"
        shutil.copytree(model, altered)
        (altered / "tokenizer.json").chmod(0o600)
        with (altered / "tokenizer.json").open("ab") as stream:
            stream.write(b" ")
        for path, code in ((self.f.root / "absent-model", "model_unavailable"), (altered, "model_mismatch")):
            with self.subTest(code=code):
                self.assert_error(code, lambda path=path: self.remote_reader().search("Blue", mode="hybrid", model=path))
                self.assertEqual(self.remote_reader().resolve(self.remote_citation()).capture_id, self.f.a.capture_id)
                self.assertTrue(self.remote_reader().search("Blue").hits)

    def test_current_pinned_and_switch_during_search(self):
        a = self.f.bundle.ingest(text="Memory limit 100 kB", title="A", source_id="versions")
        self.f.bundle.promote(a.capture_id)
        selection_a = {"sources": {"versions": [a.capture_id]}}
        first = self.publish(self.fingerprint(selection_a), self.operation(), selection=selection_a)
        client, bucket = self.service.client, self.service.bucket
        pointer_a = client.get_object(Bucket=bucket, Key="manuals/current.json")["Body"].read()
        current, pinned = self.remote_reader(), self.remote_reader(first.publication_id)
        saved = current.search("Memory")
        self.assertEqual(saved.publication_id, first.publication_id)
        self.assertEqual({hit.capture_id for hit in saved.hits}, {a.capture_id})
        b = self.f.bundle.ingest(text="Memory limit 150 kB", title="B", source_id="versions")
        self.f.bundle.promote(b.capture_id)
        selection_b = {"sources": {"versions": [a.capture_id, b.capture_id]}}
        fp, op = self.fingerprint(selection_b), self.operation()
        self.service.fault = lambda method, path: "fail" if method == "PUT" and path.endswith("/current.json") else None
        self.assert_error("publication_incomplete", lambda: self.publish(fp, op, selection=selection_b))
        self.service.fault = None
        self.assertEqual(current.search("Memory").publication_id, first.publication_id)
        second = self.publish(fp, op, selection=selection_b)
        self.assertEqual(pinned.search("Memory", capture_id=b.capture_id).hits, [])
        latest = current.search("Memory")
        self.assertEqual((latest.publication_id, {h.capture_id for h in latest.hits}),
                         (second.publication_id, {b.capture_id}))
        self.assertEqual(pinned.search("Memory"), saved)
        hit = saved.hits[0]
        replay = self.remote_reader(saved.publication_id)
        self.assertEqual(replay.search("Memory"), saved)
        self.assertEqual(replay.resolve(cast(str, hit.citation)).text, "Memory limit 100 kB")
        pointer_b = client.get_object(Bucket=bucket, Key="manuals/current.json")["Body"].read()
        client.put_object(Bucket=bucket, Key="manuals/current.json", Body=pointer_a)
        switched = []

        def switch(method, path):
            query = self.service.queries[-1]
            index_request = "/index/" in path or "/index/" in query.get("prefix", [""])[0]
            if index_request and not switched:
                switched.append(True)
                client.put_object(Bucket=bucket, Key="manuals/current.json", Body=pointer_b)

        self.service.fault = switch
        try:
            during = current.search("Memory")
        finally:
            self.service.fault = None
        self.assertTrue(switched)
        self.assertEqual(during, saved)

    def test_manifest_index_compatibility_and_count(self):
        published = self.publish(self.fingerprint(), self.operation())
        client, bucket = self.service.client, self.service.bucket
        folder = f"manuals/publications/{published.publication_id}/"
        manifest_key, catalog_key, current_key = folder + "manifest.json", folder + "catalog.json", "manuals/current.json"
        saved = {key: client.get_object(Bucket=bucket, Key=key)["Body"].read()
                 for key in (manifest_key, catalog_key, current_key)}
        for change, code in (("analyzer", "stale_index"), ("count", "index_unavailable")):
            with self.subTest(change=change):
                manifest = json.loads(saved[manifest_key])
                if change == "analyzer":
                    manifest["table"]["build"]["analyzer"] = "different analyzer"
                else:
                    manifest["table"]["targets"] += 1
                manifest_bytes = json.dumps(manifest).encode()
                catalog = json.loads(saved[catalog_key])
                next(item for item in catalog["publications"] if item["publication_id"] == published.publication_id)[
                    "manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
                catalog_bytes = json.dumps(catalog).encode()
                current = json.loads(saved[current_key])
                current["catalog_sha256"] = hashlib.sha256(catalog_bytes).hexdigest()
                try:
                    for key, data in ((manifest_key, manifest_bytes), (catalog_key, catalog_bytes),
                                      (current_key, json.dumps(current).encode())):
                        client.put_object(Bucket=bucket, Key=key, Body=data)
                    self.assert_error(code, lambda: self.remote_reader().search("Blue"))
                    self.assertEqual(self.remote_reader().resolve(self.remote_citation()).capture_id, self.f.a.capture_id)
                finally:
                    for key, data in saved.items():
                        client.put_object(Bucket=bucket, Key=key, Body=data)

    @unittest.skipUnless(os.environ.get("KNOWFLAKE_TEST_E5_DIR"), "local E5 model not supplied")
    def test_incompatible_vector_recipe(self):
        model = Path(os.environ["KNOWFLAKE_TEST_E5_DIR"])
        published = self.publish(self.fingerprint(model=model), self.operation(), model=model)
        client, bucket = self.service.client, self.service.bucket
        folder = f"manuals/publications/{published.publication_id}/"
        manifest_key, catalog_key, current_key = folder + "manifest.json", folder + "catalog.json", "manuals/current.json"
        saved = {key: client.get_object(Bucket=bucket, Key=key)["Body"].read()
                 for key in (manifest_key, catalog_key, current_key)}
        manifest = json.loads(saved[manifest_key])
        manifest["table"]["build"]["vectors"]["model"] = "different recipe"
        manifest_bytes = json.dumps(manifest).encode()
        catalog = json.loads(saved[catalog_key])
        next(item for item in catalog["publications"] if item["publication_id"] == published.publication_id)[
            "manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
        catalog_bytes = json.dumps(catalog).encode()
        current = json.loads(saved[current_key])
        current["catalog_sha256"] = hashlib.sha256(catalog_bytes).hexdigest()
        for key, data in ((manifest_key, manifest_bytes), (catalog_key, catalog_bytes),
                          (current_key, json.dumps(current).encode())):
            client.put_object(Bucket=bucket, Key=key, Body=data)
        self.assert_error("stale_index", lambda: self.remote_reader().search("Blue", mode="hybrid", model=model))
        self.assertEqual(self.remote_reader().resolve(self.remote_citation()).capture_id, self.f.a.capture_id)

    def test_remote_search_rejects_empty_and_damaged_records(self):
        from unittest.mock import patch

        self.publish(self.fingerprint(), self.operation())
        with patch.object(self, "target", self.target.replace("/manuals?", "/empty?")):
            self.assert_error("publication_unavailable", lambda: self.remote_reader().search("Blue"))
        client, bucket = self.service.client, self.service.bucket
        original = client.get_object(Bucket=bucket, Key="manuals/current.json")["Body"].read()
        for data in (b"{broken", json.dumps({**json.loads(original), "bundle_id": self.operation()}).encode()):
            with self.subTest(data=data):
                client.put_object(Bucket=bucket, Key="manuals/current.json", Body=data)
                try:
                    self.assert_error("damaged_publication", lambda: self.remote_reader().search("Blue"))
                finally:
                    client.put_object(Bucket=bucket, Key="manuals/current.json", Body=original)

    def test_remote_search_refusals_do_not_disclose(self):
        from unittest.mock import patch

        published = self.publish(self.fingerprint(), self.operation())
        options = [("--remote", self.target), ("--remote", self.target, "--fts"),
                   ("--remote", self.target, "--personal"),
                   ("--remote", self.target, "--backend", "sqlite"),
                   ("--remote", self.target, "--vault", str(self.f.vault)),
                   ("--publication", published.publication_id)]
        for args in options:
            for json_output in (False, True):
                with self.subTest(args=args, json=json_output):
                    vault = ("--vault", str(self.f.vault)) if "--vault" in args else ()
                    search_args = args[:-2] if vault else args
                    run = subprocess.run(["knowflake", *vault, "search", "Blue", *search_args,
                                          *([] if args == options[0] else ["--passages"]),
                                          *(["--json"] if json_output else [])], cwd=self.f.root,
                                         capture_output=True, text=True, timeout=60)
                    self.assertEqual(run.returncode, 1)
                    if json_output:
                        self.assertEqual(json.loads(run.stdout)["code"], "invalid_request")
                    for secret in ("fixture-key", "fixture-secret", self.f.omitted.capture_id,
                                   "OmittedSecretTitle", str(self.f.root)):
                        self.assertNotIn(secret, run.stdout + run.stderr)
        for env, code in (({"AWS_ENDPOINT_URL": "http://wrong.invalid"}, "invalid_environment"),
                          ({"AWS_ACCESS_KEY_ID": "", "AWS_SECRET_ACCESS_KEY": ""}, "credentials_unavailable")):
            with patch.dict(os.environ, env):
                start = len(self.service.requests)
                self.assert_error(code, lambda: self.remote_reader().search("Blue"))
                self.assertEqual(self.service.requests[start:], [])
