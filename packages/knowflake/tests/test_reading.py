"""Exercise the public reader against data produced by the installed command."""

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

from knowflake import Bundle, KnowflakeError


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

    def test_inline_table_rows_are_distinct_evidence(self):
        bundle = cast(Any, Bundle(self.vault))
        text = ("## Blue limits\n\n| Code | Limit |\n| --- | --- |\n| 0012 | 12 |\n\n"
                "## Green limits\n\n| Code | Limit |\n| --- | --- |\n| 0012 | 20 |")
        capture = bundle.ingest(text=text, title="Inline limits", source_id="inline")
        hits = bundle.search("0012", passages=True, source_id="inline").hits
        self.assertEqual(len(hits), 2)
        evidence = [bundle.resolve(hit.citation) for hit in hits]
        self.assertEqual({e.text for e in evidence}, {"| 0012 | 12 |", "| 0012 | 20 |"})
        self.assertEqual({e.capture_id for e in evidence}, {capture.capture_id})
        self.assertEqual(len({e.citation for e in evidence}), 2)
        self.assertEqual(len({e.table_passage_id for e in evidence}), 2)
        self.assertEqual({e.row for e in evidence}, {1})
        self.assertEqual({e.sections[-1] for e in evidence}, {"Blue limits", "Green limits"})
        bundle.index()
        cli = json.loads(self.sb("search", "0012", "--passages", "--source-id", "inline", "--json"))
        self.assertEqual({h["citation"] for h in cli["hits"]}, {e.citation for e in evidence})
        self.assertEqual(len(cli["hits"]), 2)
        for item in evidence:
            resolved = json.loads(self.sb("evidence", item.citation, "--json"))
            self.assertEqual((resolved["text"], resolved["row"], resolved["table_passage_id"],
                              resolved["capture_id"]),
                             (item.text, 1, item.table_passage_id, capture.capture_id))

    def test_supplied_csv_rows_and_integrity(self):
        inputs = self.root / "csv-input"
        inputs.mkdir()
        original = inputs / "manual.txt"
        original.write_text("Synthetic original", encoding="utf-8")
        reading = inputs / "manual.md"
        reading.write_text("# CSV limits\n\nSee the supplied table.", encoding="utf-8")
        csv = inputs / "limits.csv"
        data = b'code,limit\n0001,"first\ncontinued"\n0012,12\n'
        csv.write_bytes(data)
        mapping = inputs / "mapping.json"
        mapping.write_text(json.dumps({"schema_version": 1, "items": [
            {"kind": "table", "path": "limits.csv", "label": "Table limits",
             "locations": [{"pdf_page": 38}],
             "rows": [{"row": 2, "locations": [{"pdf_page": 38, "printed_label": "A-12"}]}]}
        ]}), encoding="utf-8")
        result = json.loads(self.sb("ingest", str(original), "--reading-copy", str(reading),
                                    "--metadata", str(mapping), "--asset", "limits.csv",
                                    "--title", "CSV limits", "--source-id", "csv", "--json"))
        bundle = cast(Any, Bundle(self.vault))
        hit, = bundle.search("0012", passages=True, source_id="csv").hits
        evidence = bundle.resolve(hit.citation, verify=True)
        self.assertEqual((evidence.text, evidence.row, evidence.capture_id, evidence.table_status),
                         ("0012,12", 2, result["capture_id"], "available"))
        self.assertIn({"pdf_page": 38, "printed_label": "A-12"}, evidence.locations)
        table_citation = hit.citation.rsplit("/", 1)[0] + "/" + evidence.table_passage_id
        table = bundle.resolve(table_citation, verify=True)
        self.assertEqual(table.table_status, "available")
        self.assertIn({"pdf_page": 38}, table.locations)
        cli = json.loads(self.sb("evidence", hit.citation, "--verify", "--json"))
        self.assertEqual((cli["text"], cli["row"], cli["table_passage_id"], cli["capture_id"],
                          cli["table_status"]),
                         ("0012,12", 2, evidence.table_passage_id, result["capture_id"], "available"))
        self.assertIn({"pdf_page": 38, "printed_label": "A-12"}, cli["locations"])
        retained, = [p for p in (self.vault / result["path"]).parent.rglob("*.csv") if p.read_bytes() == data]
        shutil.rmtree(inputs)
        bundle.index()
        self.assertEqual([h.citation for h in bundle.search("0012", passages=True, source_id="csv").hits],
                         [hit.citation])
        for status in ("damaged", "missing"):
            with self.subTest(status=status):
                copy = self.root / status
                shutil.copytree(self.vault, copy)
                target = copy / retained.relative_to(self.vault)
                if status == "damaged":
                    target.write_bytes(data.replace(b"0012,12", b"0012,99"))
                else:
                    target.unlink()
                damaged = cast(Any, Bundle(copy))
                for citation in (hit.citation, table_citation):
                    self.assertEqual(damaged.resolve(citation, verify=True).table_status, status)
                    cli = json.loads(self.sb_for_vault(copy, "evidence", citation, "--verify", "--json"))
                    self.assertEqual(cli["table_status"], status)

    def sb_for_vault(self, vault, *args):
        return subprocess.run(["knowflake", "--vault", str(vault), *args],
                              capture_output=True, text=True, check=True).stdout

    def test_csv_without_reliable_rows_returns_table_and_limitation(self):
        inputs = self.root / "ambiguous"
        inputs.mkdir()
        original = inputs / "manual.txt"
        original.write_text("Synthetic original", encoding="utf-8")
        reading = inputs / "manual.md"
        reading.write_text("# Footnoted limits\n\nToken0012 ordinary text.", encoding="utf-8")
        (inputs / "limits.csv").write_text("code,limit\nToken0012,12*\n", encoding="utf-8")
        (inputs / "reliable.csv").write_text("code,limit\nToken0012,12\n", encoding="utf-8")
        mapping = inputs / "mapping.json"
        mapping.write_text(json.dumps({"schema_version": 1, "capture_scope": "excerpt", "items": [
            {"kind": "table", "path": "limits.csv", "label": "Footnoted limits",
             "locations": [{"pdf_page": 7}]},
            {"kind": "table", "path": "reliable.csv", "label": "Reliable limits",
             "locations": [{"pdf_page": 7}], "rows": [{"row": 1, "locations": [{"pdf_page": 7}]}]}
        ]}), encoding="utf-8")
        bundle = cast(Any, Bundle(self.vault))
        result = bundle.ingest(original, reading_copy=reading, metadata=mapping,
                               assets=["limits.csv", "reliable.csv"], title="Ambiguous", source_id="ambiguous")
        bundle.promote(result.capture_id)
        hits = bundle.search("Token0012", passages=True, source_id="ambiguous").hits
        self.assertEqual(len(hits), 3)
        by_text = {bundle.resolve(hit.citation).text: hit for hit in hits}
        uncertain = by_text["code,limit\nToken0012,12*"]
        evidence = bundle.resolve(uncertain.citation, verify=True)
        self.assertEqual(evidence.capture_id, result.capture_id)
        self.assertIsNone(evidence.row)
        self.assertIn({"pdf_page": 7}, evidence.locations)
        self.assertTrue(evidence.warnings)
        self.assertEqual(evidence.table_status, "available")
        cli = json.loads(self.sb("evidence", uncertain.citation, "--verify", "--json"))
        self.assertIsNone(cli["row"])
        self.assertTrue(cli["warnings"])
        self.assertIn({"pdf_page": 7}, cli["locations"])
        self.assertEqual(cli["capture_id"], result.capture_id)
        # The row-association limitation is on the hit itself, also after a rebuild (D9, D12).
        limitation = [w for w in evidence.warnings if re.search(r"\brows?\b", w)]
        self.assertTrue(limitation)
        common = "excerpt: coverage of the source is partial"
        for hit in hits:
            self.assertIn(common, hit.warnings)
            if hit.citation == uncertain.citation:
                self.assertTrue(set(limitation) <= set(hit.warnings))
            else:
                self.assertTrue(set(limitation).isdisjoint(hit.warnings))
        for scope in ({"source_id": "ambiguous"}, {"capture_id": result.capture_id}):
            miss = bundle.search("no-such-token", passages=True, **scope)
            self.assertEqual(miss.hits, [])
            self.assertIn(common, miss.warnings)
            self.assertTrue(set(limitation).isdisjoint(miss.warnings))
        bundle.index()
        hits = bundle.search("Token0012", passages=True, source_id="ambiguous").hits
        hit, = [hit for hit in hits if hit.citation == uncertain.citation]
        self.assertTrue(set(limitation) <= set(hit.warnings))
        cli_hits = json.loads(self.sb("search", "Token0012", "--passages", "--source-id", "ambiguous", "--json"))["hits"]
        cli_hit, = [hit for hit in cli_hits if hit["citation"] == uncertain.citation]
        self.assertTrue(set(limitation) <= set(cli_hit["warnings"]))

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

    def citation_fixture(self):
        bundle = Bundle(self.vault)
        a = bundle.ingest(text="## Limits\n\nBlue: 12 minutes", title="Manual", source_id="manual", edition="A")
        b = bundle.ingest(text="## Limits\n\nBlue: 15 minutes", title="Manual", source_id="manual", edition="B")
        hit, = bundle.search("Blue", passages=True, capture_id=a.capture_id).hits
        assert hit.citation is not None
        page = bundle.page("reference", "Recommendation", "Original wording.", related=[a.path]).path
        destination = os.path.relpath(self.vault / a.path, (self.vault / page).parent)
        link = f'[Manual A]({destination} "{hit.citation}")'
        return bundle, a, b, hit.citation, page, destination, link

    def set_page_link(self, page, link):
        path = self.vault / page
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("Original wording.", f"Original wording. {link}"), encoding="utf-8")

    def test_generated_citation_survives_page_read_and_promotion(self):
        bundle, a, b, citation, page, _, _ = self.citation_fixture()
        link = cast(Any, bundle).cite(citation, from_page=page)
        match = re.fullmatch(r'\[[^\]]+\]\(([^\s]+) "([^"]+)"\)', link)
        self.assertIsNotNone(match, link)
        assert match is not None
        destination, title = match.groups()
        self.assertEqual(title, citation)
        self.assertFalse(Path(destination.split("#", 1)[0]).is_absolute())
        self.assertEqual(((self.vault / page).parent / destination.split("#", 1)[0]).resolve(),
                         (self.vault / a.path).resolve())
        plain = self.sb("cite", citation, "--from-page", page).strip()
        self.assertEqual(plain, link)
        result = json.loads(self.sb("cite", citation, "--from-page", page, "--json"))
        def values(value):
            if isinstance(value, dict):
                return [item for child in value.values() for item in values(child)]
            if isinstance(value, list):
                return [item for child in value for item in values(child)]
            return [value]
        self.assertIn(link, values(result))
        self.set_page_link(page, link)
        bundle.promote(b.capture_id)
        document = bundle.read(page)
        self.assertIn("Original wording.", document.body)
        self.assertIn(citation, document.citations)
        evidence = cast(Any, bundle.resolve(citation))
        self.assertEqual((evidence.path, evidence.text, evidence.preferred),
                         (a.path, "Blue: 12 minutes", False))
        self.assertEqual(json.loads(self.sb("evidence", citation, "--json"))["text"], "Blue: 12 minutes")
        self.assertIn(page, bundle.impact(a.path))
        self.assertNotIn(page, bundle.impact(b.path))

    def test_bound_link_is_not_replaced_by_path_or_preference(self):
        bundle, a, b, citation, page, destination, link = self.citation_fixture()
        self.set_page_link(page, link)
        bundle.promote(b.capture_id)
        page_file = self.vault / page
        original = page_file.read_text(encoding="utf-8")
        other = os.path.relpath(self.vault / b.path, page_file.parent)
        page_file.write_text(original.replace(link, link.replace(destination, other)), encoding="utf-8")
        self.assertIn(citation, bundle.read(page).citations)
        self.assertEqual(bundle.resolve(citation).text, "Blue: 12 minutes")
        self.assertNotIn(page, bundle.impact(b.path))

    def test_unknown_bound_uri_cannot_fall_back_to_file(self):
        bundle, _, b, citation, page, _, link = self.citation_fixture()
        self.set_page_link(page, link)
        bundle.promote(b.capture_id)
        page_file = self.vault / page
        original = page_file.read_text(encoding="utf-8")
        unknown = citation.rsplit("/", 1)[0] + "/p999999"
        page_file.write_text(original.replace(citation, unknown), encoding="utf-8")
        self.assertIn(unknown, bundle.read(page).citations)
        with self.assertRaises(ValueError):
            bundle.resolve(unknown)
        result = subprocess.run(["knowflake", "--vault", str(self.vault), "evidence", unknown, "--json"],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Blue: 15 minutes", result.stdout + result.stderr)
        self.assertNotIn(page, bundle.impact(b.path))
        # Diagnosis agrees: the unresolved identity is no anchored evidence, so only the page-level
        # Related link remains (D7, D8).
        self.assertIn(("page_only", page), [(h.kind, h.path) for h in bundle.doctor().hints])

    def test_foreign_bundle_uri_does_not_expose_or_substitute_evidence(self):
        bundle, _, _, _, page, destination, _ = self.citation_fixture()
        foreign = Bundle.init(self.root / "foreign")
        foreign.ingest(text="Private foreign marker", title="Foreign", source_id="foreign")
        hit, = foreign.search("foreign", passages=True, source_id="foreign").hits
        assert hit.citation is not None
        self.set_page_link(page, f'[Manual]({destination} "{hit.citation}")')
        self.assertIn(hit.citation, bundle.read(page).citations)
        with self.assertRaises(ValueError):
            bundle.resolve(hit.citation)
        result = subprocess.run(["knowflake", "--vault", str(self.vault), "evidence", hit.citation, "--json"],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Private foreign marker", result.stdout + result.stderr)
        self.assertNotIn("Blue: 12 minutes", result.stdout + result.stderr)

    def test_stale_bound_link_resolves_moved_capture(self):
        bundle, a, _, citation, page, _, link = self.citation_fixture()
        self.set_page_link(page, link)
        old = self.vault / a.path
        moved = old.parent.parent / "relocated" / old.parent.name
        moved.parent.mkdir()
        shutil.move(str(old.parent), moved)
        new_path = (moved / old.name).relative_to(self.vault).as_posix()
        self.assertIn(citation, bundle.read(page).citations)
        evidence = bundle.resolve(citation)
        self.assertEqual((evidence.path, evidence.text), (new_path, "Blue: 12 minutes"))
        self.assertIn(page, bundle.impact(new_path))

    def test_stripping_title_removes_evidence_on_managed_revision(self):
        bundle, a, b, citation, page, destination, link = self.citation_fixture()
        self.set_page_link(page, link)
        current = bundle.read(page)
        stripped = current.body.replace(link, f"[Manual A]({destination})")
        replacement_hit, = bundle.search("Blue", passages=True, capture_id=b.capture_id).hits
        assert replacement_hit.citation is not None
        replaced = current.body.replace(citation, replacement_hit.citation)
        for changed in (stripped, replaced):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                bundle.page("reference", current.title, changed, related=current.related,
                            expect_sha256=current.sha256, reason="Edit wording")
        file = self.vault / page
        file.write_text(file.read_text(encoding="utf-8").replace(link, f"[Manual A]({destination})"),
                        encoding="utf-8")
        stripped_page = bundle.read(page)
        self.assertNotIn(citation, stripped_page.citations)
        self.assertEqual(bundle.resolve(a.path + "#limits").text, "Blue: 12 minutes")
        self.assertEqual(bundle.resolve(a.path).text, "## Limits\n\nBlue: 12 minutes")
        file.write_text(file.read_text(encoding="utf-8").replace(
            f"[Manual A]({destination})", f'[Manual A]({destination} "An ordinary title")'), encoding="utf-8")
        self.assertNotIn(citation, bundle.read(page).citations)

    def test_structured_passages_keep_occurrence_identity_across_rebuild(self):
        text = ("# System\n\n## Limits\n\n1. Blue: 12 minutes\n\n1. Identical item\n\n"
                "## Limits\n\n1. Green: 20 minutes\n\n1. Identical item")
        bundle = Bundle(self.vault)
        result = bundle.ingest(text=text, title="Limits manual", source_id="limits")
        self.assertEqual((result.status, result.source_id), ("created", "limits"))
        capture = bundle.read(result.path)
        self.assertFalse(capture.metadata.get("original_sha256"))
        self.assertFalse(capture.metadata.get("preserved_original"))
        self.assertFalse(capture.metadata.get("source_address"))

        blue, = bundle.search("Blue", passages=True, source_id="limits").hits
        green, = bundle.search("Green", passages=True, source_id="limits").hits
        same = bundle.search("Identical", passages=True, source_id="limits").hits
        self.assertEqual(len(same), 2)
        hits = [blue, green, *same]
        citations = [cast(str, hit.citation) for hit in hits]
        self.assertEqual(len(set(citations)), 4)
        expected = ["1. Blue: 12 minutes", "1. Green: 20 minutes",
                    "1. Identical item", "1. Identical item"]
        self.assertEqual([bundle.resolve(c).text for c in citations], expected)

        companion = json.loads((self.vault / result.path).with_name("capture.json").read_text(encoding="utf-8"))
        sections = companion["sections"]
        body = text.encode("utf-8")
        limits = [s for s in sections if body[s["byte_range"][0]:s["byte_range"][1]] == b"## Limits"]
        self.assertEqual(len(limits), 2)
        self.assertNotEqual(limits[0]["id"], limits[1]["id"])
        self.assertTrue(all(s.get("parent") for s in limits))
        passage_sections = {p["section_id"] for p in companion["passages"] if p.get("section_id")}
        self.assertTrue({s["id"] for s in limits} <= passage_sections)

        bundle.index()
        reopened = Bundle(self.vault)
        self.assertEqual([reopened.resolve(c).text for c in citations], expected)
        self.assertEqual({h.citation for h in reopened.search("Identical", passages=True, source_id="limits").hits},
                         set(citations[2:]))
        cli = json.loads(self.sb("search", "Blue", "--passages", "--source-id", "limits", "--json"))
        self.assertEqual(cli["hits"][0]["citation"], citations[0])
        resolved = json.loads(self.sb("evidence", citations[0], "--json"))
        self.assertEqual(resolved["text"], expected[0])

        # An exact word in another source must not suppress this source's partial-word hit.
        bundle.ingest(text="Bremsenhaltemoment: 5 Nm", title="A", source_id="brake-a")
        bundle.ingest(text="Haltemoment: 7 Nm", title="B", source_id="brake-b")
        partial, = bundle.search("Haltemoment", passages=True, source_id="brake-a").hits
        self.assertTrue(partial.partial)
        assert partial.citation
        self.assertEqual(bundle.resolve(partial.citation).text, "Bremsenhaltemoment: 5 Nm")

    def test_source_filter_before_limit_and_mixed_identifier_order(self):
        bundle = cast(Any, Bundle(self.vault))
        selected = bundle.ingest(text="1214C quiet\n\nArbeitsspeicher quiet", title="Selected", source_id="selected")
        bundle.ingest(text="\n\n".join(f"1214C Arbeitsspeicher {i}" for i in range(12)),
                      title="Excluded", source_id="excluded")
        unscoped = bundle.search("1214C Arbeitsspeicher", passages=True, limit=2).hits
        self.assertEqual([h.source_id for h in unscoped], ["excluded", "excluded"])
        hits = bundle.search("1214C Arbeitsspeicher", passages=True, source_id="selected", limit=2).hits
        self.assertEqual([bundle.resolve(h.citation).text for h in hits],
                         ["1214C quiet", "Arbeitsspeicher quiet"])
        self.assertEqual([h.capture_id for h in hits], [selected.capture_id, selected.capture_id])
        self.assertEqual(len({h.citation for h in hits}), 2)
        self.assertEqual(bundle.search("1214C Arbeitsspeicher", passages=True,
                                       source_id="absent", limit=2).hits, [])

    def test_cli_ingest_json_is_immediately_searchable_from_python(self):
        text = "## Limits\n\n1. Blue: 12 minutes"
        result = json.loads(self.sb("ingest", "-", "--title", "Manual", "--source-id", "manual",
                                    "--json", body=text))
        self.assertEqual((result["status"], result["source_id"]), ("created", "manual"))
        hit, = Bundle(self.vault).search("Blue", passages=True, source_id="manual").hits
        assert hit.citation is not None
        self.assertEqual(Bundle(self.vault).resolve(hit.citation).text, "1. Blue: 12 minutes")

        def run(*args, vault=self.vault, body=None):
            return subprocess.run(["knowflake", "--vault", str(vault), *args], input=body, capture_output=True)

        failures = {"missing bundle": run("search", "Blue", "--passages", "--json", vault=self.root / "none"),
                    "invalid UTF-8": run("ingest", "-", "--title", "T", "--source-id", "bad", "--json",
                                         body=b"\xff"),
                    "FTS syntax": run("search", '"', "--fts", "--passages", "--json")}
        for name, failed in failures.items():
            with self.subTest(name):
                self.assertEqual(failed.returncode, 1)
                error = json.loads(failed.stdout)
                self.assertEqual(error["status"], "error")
                self.assertTrue(error["code"] and error["message"])
        plain = [run("search", "Blue", vault=self.root / "none"),
                 run("ingest", "-", "--title", "T", "--source-id", "bad", body=b"\xff"),
                 run("search", '"', "--fts", "--passages")]
        for failed in plain:
            self.assertEqual((failed.returncode, failed.stdout), (1, b""))
            self.assertTrue(failed.stderr.startswith(b"[knowflake]"))
        self.assertEqual(run("search", "--json").returncode, 2)

    def test_edition_preference_history_and_source_navigation_survive_rebuild(self):
        bundle = cast(Any, Bundle(self.vault))
        # A supported legacy capture under the same source ID stays searchable beside the editions.
        bundle.capture("Manual notes", "Red: legacy note", source="https://example.org/manual",
                       source_id="manual")
        original = self.root / "manual.txt"
        original.write_text("1. Blue: 12 minutes", encoding="utf-8")
        a = bundle.ingest(original, title="Manual", source_id="manual", edition="A")
        blue, = bundle.search("Blue", passages=True, source_id="manual").hits
        saved = blue.citation
        record = self.vault / "sources" / "manual" / "source.json"
        self.assertEqual(json.loads(record.read_text())["preferred_capture_id"], a.capture_id)
        original.write_text("1. Blue: 15 minutes", encoding="utf-8")
        b = bundle.ingest(original, title="Manual", source_id="manual", edition="B")
        current, = bundle.search("Blue", passages=True, source_id="manual").hits
        self.assertEqual(bundle.resolve(current.citation).text, "1. Blue: 12 minutes")
        self.assertEqual(json.loads(record.read_text())["preferred_capture_id"], a.capture_id)
        legacy, = bundle.search("Red", passages=True, source_id="manual").hits
        self.assertIsNone(legacy.capture_id)
        self.assertEqual(bundle.search("unrelated-token", passages=True).hits, [])

        bundle.promote(b.capture_id)
        original.write_text("1. Blue: 12 minutes", encoding="utf-8")
        corrected = self.root / "corrected.md"
        corrected.write_text("1. Blue: 12 corrected minutes", encoding="utf-8")
        c = bundle.ingest(original, reading_copy=corrected, title="Manual", source_id="manual", edition="A")
        self.assertEqual(len({a.capture_id, b.capture_id, c.capture_id}), 3)
        current, = bundle.search("Blue", passages=True, source_id="manual").hits
        self.assertEqual(bundle.resolve(current.citation).text, "1. Blue: 15 minutes")
        self.assertEqual(bundle.resolve(saved).text, "1. Blue: 12 minutes")
        historical = bundle.search("Blue", passages=True, source_id="manual", history=True).hits
        self.assertEqual({h.capture_id for h in historical}, {a.capture_id, b.capture_id, c.capture_id})
        specific, = bundle.search("Blue", passages=True, capture_id=c.capture_id).hits
        self.assertEqual(bundle.resolve(specific.citation).text, "1. Blue: 12 corrected minutes")
        self.assertIn("manual", json.dumps(json.loads(self.sb("sources", "--json"))))
        inspection = json.dumps(json.loads(self.sb("source", "manual", "--json")))
        self.assertIsNotNone(bundle.sources())
        self.assertIsNotNone(bundle.source("manual"))
        for capture in (a, b, c):
            self.assertIn(capture.capture_id, inspection)

        overview = self.vault / "sources" / "manual" / "index.md"
        import re
        from urllib.parse import unquote, urlsplit
        def targets():
            links = re.findall(r"\]\(([^\s)]+)(?:\s+[^)]*)?\)", overview.read_text())
            return {(overview.parent / unquote(urlsplit(link).path)).resolve() for link in links}
        self.assertTrue({(self.vault / a.path).resolve(), (self.vault / b.path).resolve()} <= targets())
        before = {h.citation for h in historical}
        overview.unlink()
        (self.vault / "index.db").unlink()
        bundle.index()
        reopened = cast(Any, Bundle(self.vault))
        self.assertEqual(json.loads(record.read_text())["preferred_capture_id"], b.capture_id)
        self.assertEqual({h.citation for h in reopened.search("Blue", passages=True, source_id="manual", history=True).hits}, before)
        self.assertEqual(reopened.resolve(saved).text, "1. Blue: 12 minutes")
        self.assertTrue({(self.vault / a.path).resolve(), (self.vault / b.path).resolve()} <= targets())
        current, = reopened.search("Blue", passages=True, source_id="manual").hits
        self.assertEqual(reopened.resolve(current.citation).text, "1. Blue: 15 minutes")
        cli = json.loads(self.sb("search", "Blue", "--passages", "--source-id", "manual", "--history", "--json"))
        self.assertEqual({h["citation"] for h in cli["hits"]}, before)

        # A preference whose capture is gone is an error, never a miss or a fallback to A or C.
        import shutil
        shutil.rmtree((self.vault / b.path).parent)
        # The same open bundle must detect damage on the next search, even a miss.
        for query in ("Blue", "unrelated-token"):
            with self.assertRaises(KnowflakeError) as broken:
                reopened.search(query, passages=True, source_id="manual")
            self.assertEqual(broken.exception.code, "broken_preference")
        reopened.index()
        for scope in ({"source_id": "manual"}, {}):
            with self.assertRaises(KnowflakeError) as broken:
                reopened.search("Blue", passages=True, **scope)
            self.assertEqual(broken.exception.code, "broken_preference")
        failed = subprocess.run(["knowflake", "--vault", str(self.vault), "search", "Blue", "--passages",
                                 "--source-id", "manual", "--json"], capture_output=True, text=True)
        self.assertEqual(failed.returncode, 1)
        self.assertEqual(json.loads(failed.stdout)["code"], "broken_preference")
        self.assertEqual(reopened.resolve(saved).text, "1. Blue: 12 minutes")
        self.assertEqual(len(reopened.search("Blue", passages=True, source_id="manual", history=True).hits), 2)
        # Public inspection reports the broken preference too, on Python and the CLI.
        for inspect in (lambda: reopened.source("manual"), reopened.sources):
            with self.assertRaises(KnowflakeError) as broken:
                inspect()
            self.assertEqual(broken.exception.code, "broken_preference")
        for args in (("source", "manual"), ("sources",)):
            failed = subprocess.run(["knowflake", "--vault", str(self.vault), *args, "--json"],
                                    capture_output=True, text=True)
            self.assertEqual(failed.returncode, 1)
            self.assertEqual(json.loads(failed.stdout)["code"], "broken_preference")

    def test_source_inspection_and_promotion_on_python_and_cli(self):
        bundle = cast(Any, Bundle(self.vault))
        a = bundle.ingest(text="Blue twelve", title="Manual", source_id="manual", edition="A")
        b = bundle.ingest(text="Blue fifteen", title="Manual", source_id="manual", edition="B")
        self.assertIsNotNone(bundle.sources())
        self.assertIsNotNone(bundle.source("manual"))
        self.assertIn("manual", json.dumps(json.loads(self.sb("sources", "--json"))))
        source = json.dumps(json.loads(self.sb("source", "manual", "--json")))
        self.assertIn(a.capture_id, source)
        self.assertIn(b.capture_id, source)
        bundle.promote(a.capture_id)
        record = self.vault / "sources" / "manual" / "source.json"
        self.assertEqual(json.loads(record.read_text())["preferred_capture_id"], a.capture_id)
        self.sb("promote", b.capture_id, "--json")
        self.assertEqual(json.loads(record.read_text())["preferred_capture_id"], b.capture_id)

    def test_history_and_capture_filters_keep_distinct_evidence(self):
        bundle = cast(Any, Bundle(self.vault))
        a = bundle.ingest(text="Blue twelve", title="Manual", source_id="manual", edition="A")
        b = bundle.ingest(text="Blue fifteen", title="Manual", source_id="manual", edition="B")
        bundle.ingest(text="Blue elsewhere", title="Elsewhere", source_id="other")
        for capture, expected in ((a, "Blue twelve"), (b, "Blue fifteen")):
            hit, = bundle.search("Blue", passages=True, capture_id=capture.capture_id).hits
            self.assertEqual(bundle.resolve(hit.citation).text, expected)
            result = json.loads(self.sb("search", "Blue", "--passages", "--capture-id", capture.capture_id, "--json"))
            self.assertEqual([h["citation"] for h in result["hits"]], [hit.citation])
        hits = bundle.search("Blue", passages=True, source_id="manual", history=True).hits
        self.assertEqual({bundle.resolve(h.citation).text for h in hits}, {"Blue twelve", "Blue fifteen"})

    def test_plain_and_json_search_misses_keep_their_exit_contract(self):
        plain = subprocess.run(["knowflake", "--vault", str(self.vault), "search", "no-such-evidence-token"],
                               capture_output=True, text=True)
        structured = subprocess.run(["knowflake", "--vault", str(self.vault), "search", "no-such-evidence-token", "--json"],
                                    capture_output=True, text=True)
        self.assertEqual(plain.returncode, 1)
        self.assertEqual(structured.returncode, 0)
        self.assertEqual(json.loads(structured.stdout)["hits"], [])
        self.assertEqual(Bundle(self.vault).search("no-such-evidence-token").hits, [])

    def test_long_unstructured_text_uses_code_points_and_utf8_ranges(self):
        text = "é" * 4000 + "Z"
        bundle = Bundle(self.vault)
        result = bundle.ingest(text=text, title="Long", source_id="long")
        companion = json.loads((self.vault / result.path).with_name("capture.json").read_text(encoding="utf-8"))
        passages = companion["passages"]
        self.assertEqual([p["byte_range"] for p in passages], [[0, 8000], [8000, 8001]])
        identity = json.loads((self.vault / "bundle.json").read_text(encoding="utf-8"))["bundle_id"]
        citations = [f"knowflake://{identity}/{result.capture_id}/{p['passage_id']}" for p in passages]
        self.assertEqual([bundle.resolve(c).text for c in citations], ["é" * 4000, "Z"])

        # Neither a fence right after prose nor a table without outer pipes is cut to the limit.
        fence = "```\n" + "x" * 4001 + "\n```"
        table = "a | b\n--- | ---\n" + "\n".join(f"{i} | " + "y" * 50 for i in range(100))
        for title, text, quotes in (("Fence", "Intro:\n" + fence, ["Intro:", fence]),
                                    ("Table", table, [table])):
            with self.subTest(title):
                result = bundle.ingest(text=text, title=title, source_id=title.lower())
                companion = json.loads((self.vault / result.path).with_name("capture.json")
                                       .read_text(encoding="utf-8"))
                cited = [f"knowflake://{identity}/{result.capture_id}/{p['passage_id']}"
                         for p in companion["passages"]]
                self.assertEqual([bundle.resolve(c).text for c in cited], quotes)

        # A fenced Markdown table example stays one coherent code passage, never table rows (D2, D9).
        example = "```markdown\n| Code | Limit |\n| --- | --- |\n| 0012 | 12 |\n```"
        reader = cast(Any, bundle)
        reader.ingest(text="Example:\n\n" + example, title="Example", source_id="example")
        hit, = reader.search("0012", passages=True, source_id="example").hits
        evidence = reader.resolve(hit.citation)
        self.assertEqual((evidence.text, evidence.row, evidence.table_passage_id), (example, None, None))

    def test_long_prose_prefers_sentence_then_word_boundaries(self):
        bundle = Bundle(self.vault)
        examples = [("Sentence", "A" * 3990 + ". " + "B" * 20, {3991, 3992}),
                    ("Word", "A" * 3990 + " " + "B" * 20, {3990, 3991}),
                    ("Edge", "A. " + "B" * 3995 + ". " + "C" * 20, {3999, 4000})]
        for title, text, boundaries in examples:
            with self.subTest(title=title):
                result = bundle.ingest(text=text, title=title, source_id=title.lower())
                companion = json.loads((self.vault / result.path).with_name("capture.json").read_text(encoding="utf-8"))
                ranges = [p["byte_range"] for p in companion["passages"]]
                self.assertEqual(len(ranges), 2)
                self.assertEqual(ranges[0][0], 0)
                self.assertIn(ranges[0][1], boundaries)
                self.assertEqual(ranges[0][1], ranges[1][0])
                self.assertEqual(ranges[1][1], len(text.encode("utf-8")))

    def test_unsupported_bundle_version_is_reported_without_rewriting(self):
        # A supplied `## Original` tail is reading text, not the generated legacy tail.
        text = "## Limits\n\nBlue: 12 minutes\n\n## Original\n\n- supplied fact"
        bundle = Bundle(self.vault)
        path = bundle.ingest(text=text, title="Tail", source_id="tail").path
        document = bundle.read(path)
        self.assertEqual(document.body, text)
        self.assertEqual([(s.heading, s.text) for s in document.sections],
                         [("Limits", "Blue: 12 minutes"), ("Original", "- supplied fact")])
        self.assertEqual(bundle.resolve(path + "#original").text, "- supplied fact")
        citation, = [h.citation for h in bundle.search("supplied", passages=True, source_id="tail").hits]
        assert citation

        # A future companion version, correctly bound, is reported on every surface.
        capture = self.vault / path
        companion = capture.with_name("capture.json")
        future = companion.read_bytes().replace(b'"schema_version": 1', b'"schema_version": 2')
        companion.write_bytes(future)
        old_digest = capture.read_text(encoding="utf-8").split("companion_sha256: ")[1].split()[0]
        capture.write_text(capture.read_text(encoding="utf-8").replace(
            old_digest, hashlib.sha256(future).hexdigest()), encoding="utf-8")
        stored = {p: p.read_bytes() for p in (capture, companion)}
        for read in (lambda: bundle.read(path), lambda: bundle.resolve(path),
                     lambda: bundle.resolve(path + "#limits"), lambda: bundle.resolve(citation)):
            with self.assertRaises(KnowflakeError) as caught:
                read()
            self.assertEqual(caught.exception.code, "unsupported_companion")
        self.assertEqual(bundle.index().unusable, [f"{path}: unsupported_companion"])
        self.assertEqual({p: p.read_bytes() for p in stored}, stored)

        descriptor = self.vault / "bundle.json"
        descriptor.write_text(json.dumps({"schema_version": 999,
                                          "bundle_id": "bc46dbcb-790b-49fa-9114-73152ae170b3"}),
                              encoding="utf-8")
        before = descriptor.read_bytes()
        with self.assertRaises(ValueError):
            Bundle(self.vault)
        result = subprocess.run(["knowflake", "--vault", str(self.vault), "search", "missing", "--json"],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["status"], "error")
        self.assertEqual(descriptor.read_bytes(), before)

    def test_legacy_reads_never_assign_a_bundle_id(self):
        old = self.capture("v1", "## Limits\nOne\n\n## Limits\nTwo")
        (self.vault / "bundle.json").unlink(missing_ok=True)
        before = {p.relative_to(self.vault): p.read_bytes() for p in self.vault.rglob("*") if p.is_file()}
        bundle = Bundle(self.vault)
        self.assertEqual(bundle.resolve(old).text, "## Limits\nOne\n\n## Limits\nTwo")
        with self.assertRaises(ValueError):
            bundle.resolve(old + "#limits")
        bundle.read(old)
        self.assertEqual({p.relative_to(self.vault): p.read_bytes() for p in self.vault.rglob("*") if p.is_file()},
                         before)
        self.assertFalse((self.vault / "bundle.json").exists())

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
            before = {h.path for h in bundle.search("Orchard", show_all=True).hits}
            bundle.index()
            self.assertEqual({h.path for h in bundle.search("Orchard", show_all=True).hits}, before)
            history = cast(Any, bundle).search("Orchard", passages=True, history=True).hits
            self.assertNotIn("personal/note.md", {h.path for h in history})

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
