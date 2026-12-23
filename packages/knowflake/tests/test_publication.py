"""Independent, offline disclosure-preview contract for the public Python and CLI surfaces."""

import dataclasses
import hashlib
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
