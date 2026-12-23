"""Independent public-surface checks for the optional local SQLite search."""

import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast

from knowflake import Bundle, KnowflakeError


class SQLiteRetrievalTest(unittest.TestCase):
    backend = "sqlite"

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
        return self.bundle.search(query, passages=True, backend=self.backend, **kwargs)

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
        self.bundle.refresh_search(backend=self.backend)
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
        cli = json.loads(self.cli("search", "Memory", "--passages", "--backend", self.backend,
                                   "--source-id", "manual", "--json").stdout)
        self.assertEqual([h["citation"] for h in cli["hits"]], [current.citation])
        resolved = json.loads(self.cli("evidence", saved, "--json").stdout)
        self.assertEqual((resolved["text"], resolved["preferred"]), ("Memory limit 100 kB", False))
        self.assertIn({"pdf_page": 28}, resolved["locations"])

    def test_added_changed_and_removed_inputs_require_refresh(self):
        a = self.bundle.ingest(text="Memory original", title="Manual", source_id="manual")
        self.bundle.refresh_search(backend=self.backend)
        c = self.bundle.ingest(text="Memory newly added", title="Another", source_id="another")
        self.assertEqual([h.capture_id for h in self.bundle.search("Memory", passages=True, capture_id=c.capture_id).hits],
                         [c.capture_id])
        with self.assertRaises(KnowflakeError) as stale:
            self.search("Memory")
        self.assertEqual(stale.exception.code, "stale_index")
        failed = self.cli("search", "Memory", "--passages", "--backend", self.backend, "--json", check=False)
        self.assertEqual((failed.returncode, json.loads(failed.stdout)["code"]), (1, "stale_index"))
        self.cli("index", "--backend", self.backend, "--json")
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
        self.bundle.refresh_search(backend=self.backend)
        self.assertEqual([h.capture_id for h in self.search("Memory").hits], [a.capture_id])
        self.bundle.refresh_search(backend=self.backend)
        self.assertEqual([h.capture_id for h in self.search("Memory").hits], [a.capture_id])

    def test_failed_refresh_leaves_prior_complete_build_after_reopen(self):
        a = self.bundle.ingest(text="Memory original", title="Manual", source_id="manual")
        self.bundle.refresh_search(backend=self.backend)
        saved, = self.search("Memory").hits
        capture = self.vault / a.path
        original = capture.read_bytes()
        capture.write_bytes(original + b"\ndamaged")
        with self.assertRaises((KnowflakeError, ValueError)):
            self.bundle.refresh_search(backend=self.backend)
        capture.write_bytes(original)
        reopened = cast(Any, Bundle(self.vault))
        self.assertEqual([h.citation for h in reopened.search("Memory", passages=True, backend=self.backend).hits],
                         [saved.citation])
        reopened.refresh_search(backend=self.backend)
        self.assertEqual([h.citation for h in reopened.search("Memory", passages=True, backend=self.backend).hits],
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
        self.bundle.refresh_search(backend=self.backend)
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
        self.cli("search", "storage", "--passages", "--backend", self.backend, "--json")
        plain = self.cli("search", "no-such-token", "--passages", "--backend", self.backend, check=False)
        structured = self.cli("search", "no-such-token", "--passages", "--backend", self.backend, "--json", check=False)
        self.assertEqual(plain.returncode, 1)
        self.assertEqual((structured.returncode, json.loads(structured.stdout)["hits"]), (0, []))
        self.assertEqual({p.relative_to(self.vault): p.read_bytes() for p in self.vault.rglob("*") if p.is_file()}, before)

    def test_broken_preference_is_not_hidden_by_a_miss(self):
        a = self.bundle.ingest(text="Memory original", title="Manual", source_id="manual", edition="A")
        b = self.bundle.ingest(text="Memory revised", title="Manual", source_id="manual", edition="B")
        self.bundle.promote(b.capture_id)
        self.bundle.refresh_search(backend=self.backend)
        shutil.rmtree((self.vault / b.path).parent)
        with self.assertRaises(KnowflakeError) as broken:
            self.search("no-such-token", source_id="manual")
        self.assertEqual(broken.exception.code, "broken_preference")
        failed = self.cli("search", "no-such-token", "--passages", "--backend", self.backend,
                          "--source-id", "manual", "--json", check=False)
        self.assertEqual((failed.returncode, json.loads(failed.stdout)["code"]), (1, "broken_preference"))
        # Explicit and historical selection do not require the missing preference.
        with self.assertRaises(KnowflakeError) as stale:
            self.search("Memory", capture_id=a.capture_id)
        self.assertEqual(stale.exception.code, "stale_index")


@unittest.skipUnless(os.environ.get("KNOWFLAKE_TEST_E5_DIR"), "set KNOWFLAKE_TEST_E5_DIR to the local E5 directory")
class SQLiteHybridRetrievalTest(unittest.TestCase):
    """Independent E5/cosine oracle; no optional imports during test discovery."""

    backend = "sqlite"
    root: Path
    vault: Path
    bundle: Any
    setUp = SQLiteRetrievalTest.setUp
    cli = SQLiteRetrievalTest.cli
    search = SQLiteRetrievalTest.search

    def test_exact_hybrid_scope_cutoff_fusion_and_cli(self):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model = Path(os.environ["KNOWFLAKE_TEST_E5_DIR"])
        repeated = "orchard trees and fruit"
        passages = [repeated] * 30 + [
            "orchard apples and pears", "orchard diesel engine", "orchard storage temperature"]
        self.bundle.ingest(text="\n\n".join(passages), title="Selected", source_id="selected")
        self.bundle.ingest(text="\n\n".join(["orchard"] * 30), title="Excluded", source_id="excluded")
        self.bundle.refresh_search(backend=self.backend)
        lexical = self.search("orchard", source_id="selected", limit=100).hits
        self.assertEqual(len(lexical), 33)
        self.assertEqual(len({h.citation for h in lexical}), 33)

        # Encode actual portable heading/body independently of the search implementation.
        inputs = ["query: orchard", "passage: orchard"] + [
            "passage: " + "\n".join(part for part in (h.heading, self.bundle.resolve(h.citation).text) if part)
            for h in lexical]
        tokenizer = Tokenizer.from_file(str(model / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=192)
        tokenizer.enable_padding()
        encoded = tokenizer.encode_batch(inputs)
        ids = np.asarray([e.ids for e in encoded], dtype=np.int64)
        mask = np.asarray([e.attention_mask for e in encoded], dtype=np.int64)
        session = ort.InferenceSession(str(model / "onnx" / "model_qint8_avx512_vnni.onnx"),
                                       providers=["CPUExecutionProvider"])
        feed = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in {i.name for i in session.get_inputs()}:
            feed["token_type_ids"] = np.zeros_like(ids)
        hidden = cast(Any, session.run(None, feed)[0])
        vectors = (hidden * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1)[:, None]
        vectors = vectors.astype(np.float32)
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        self.assertEqual(vectors.shape, (35, 384))
        self.assertTrue(np.isfinite(vectors).all())
        scores = vectors[2:] @ vectors[0]
        self.assertGreater(float(vectors[1] @ vectors[0]), float(scores.max()))
        vector = sorted(range(len(lexical)), key=lambda i: (-float(scores[i]), lexical[i].citation))
        self.assertEqual(len({float(scores[i]) for i in range(len(lexical))
                              if self.bundle.resolve(lexical[i].citation).text == repeated}), 1)

        self.bundle.refresh_search(backend=self.backend, model=model)
        for limit in (5, 28):
            budget = max(25, limit)
            lex_ranks = {h.citation: i + 1 for i, h in enumerate(lexical[:budget])}
            vec_ranks = {lexical[i].citation: rank + 1 for rank, i in enumerate(vector[:budget])}
            union = lex_ranks.keys() | vec_ranks.keys()
            expected = sorted(union, key=lambda c: (
                -(1 / (60 + lex_ranks[c]) if c in lex_ranks else 0)
                - (1 / (60 + vec_ranks[c]) if c in vec_ranks else 0),
                lex_ranks.get(c, float("inf")), c))[:limit]
            actual = self.search("orchard", source_id="selected", mode="hybrid", model=model, limit=limit).hits
            self.assertEqual([h.citation for h in actual], expected)
            self.assertTrue(all(h.source_id == "selected" for h in actual))
        cli = json.loads(self.cli("search", "orchard", "--passages", "--backend", self.backend, "--mode", "hybrid",
                                   "--model", str(model), "--source-id", "selected", "--limit", "28", "--json").stdout)
        self.assertEqual([h["citation"] for h in cli["hits"]], expected)

    def test_hybrid_literals_and_cli_index(self):
        model = Path(os.environ["KNOWFLAKE_TEST_E5_DIR"])
        exact = "A part identified as 102-IN-38 is used in the memory module"
        self.bundle.ingest(text="\n\n".join(["102_IN_38", "E0257.1", "X/E0257", exact, "Memory module"]),
                           title="Parts", source_id="parts")
        self.cli("index", "--backend", self.backend, "--model", str(model), "--json")
        for query in ("E0257", "16#8382"):
            self.assertEqual(self.search(query, mode="hybrid", model=model).hits, [])
        identifier = self.search("102-IN-38", mode="hybrid", model=model, limit=30).hits
        self.assertEqual([self.bundle.resolve(h.citation).text for h in identifier], [exact])
        mixed = self.search("102-IN-38 Memory", mode="hybrid", model=model, limit=30).hits
        texts = [self.bundle.resolve(h.citation).text for h in mixed]
        self.assertEqual(texts[0], exact)
        self.assertIn("Memory module", texts)
        self.assertEqual(len({h.citation for h in mixed}), len(mixed))

    def test_missing_and_incompatible_models_do_not_break_text(self):
        self.bundle.ingest(text="Memory module", title="Manual", source_id="manual")
        self.bundle.refresh_search(backend=self.backend, model=Path(os.environ["KNOWFLAKE_TEST_E5_DIR"]))
        missing = self.root / "missing-model"
        incompatible = self.root / "incompatible-model"
        incompatible.mkdir()
        (incompatible / "tokenizer.json").write_text("{}", encoding="utf-8")
        for model in (missing, incompatible):
            with self.subTest(model=model.name):
                self.assertEqual(len(self.search("Memory").hits), 1)
                with self.assertRaises(KnowflakeError) as failed:
                    self.search("Memory", mode="hybrid", model=model)
                self.assertIn(failed.exception.code, {"model_unavailable", "model_mismatch"})

    def test_cli_missing_and_incompatible_models_do_not_break_text(self):
        self.bundle.ingest(text="Memory module", title="Manual", source_id="manual")
        self.bundle.refresh_search(backend=self.backend, model=Path(os.environ["KNOWFLAKE_TEST_E5_DIR"]))
        missing = self.root / "missing-model"
        incompatible = self.root / "incompatible-model"
        incompatible.mkdir()
        (incompatible / "tokenizer.json").write_text("{}", encoding="utf-8")
        for model in (missing, incompatible):
            with self.subTest(model=model.name):
                self.assertEqual(len(self.search("Memory").hits), 1)
                cli = self.cli("search", "Memory", "--passages", "--backend", self.backend, "--mode", "hybrid",
                               "--model", str(model), "--json", check=False)
                self.assertEqual(cli.returncode, 1)
                self.assertIn(json.loads(cli.stdout)["code"], {"model_unavailable", "model_mismatch"})

    def test_hybrid_leaves_no_telemetry_state(self):
        model = os.environ["KNOWFLAKE_TEST_E5_DIR"]
        self.bundle.ingest(text="Memory module", title="Manual", source_id="manual")
        home = self.root / "home"
        home.mkdir()
        # Nothing else is inherited: ONNX Runtime also stays silent when it sees a CI variable.
        env = {"PATH": os.environ["PATH"], "HOME": str(home), "XDG_CACHE_HOME": str(home / ".cache")}
        for args in (("index", "--backend", self.backend, "--model", model),
                     ("search", "Memory", "--passages", "--backend", self.backend, "--mode", "hybrid",
                      "--model", model, "--json")):
            result = subprocess.run(["knowflake", "--vault", str(self.vault), *args],
                                    capture_output=True, text=True, check=True, env=env)
        self.assertEqual(len(json.loads(result.stdout)["hits"]), 1)
        self.assertEqual([str(p.relative_to(home)) for p in home.rglob("*") if p.is_file()], [])


@unittest.skipUnless(importlib.util.find_spec("lancedb"), "install lancedb to exercise the LanceDB backend")
class LanceDBRetrievalTest(SQLiteRetrievalTest):
    backend = "lancedb"

    def test_explicit_backend_errors_and_text_metadata(self):
        self.bundle.ingest(text="Memory module", title="Manual", source_id="manual")
        self.bundle.refresh_search(backend="sqlite")
        with self.assertRaises(KnowflakeError) as missing:
            self.search("Memory")
        self.assertEqual(missing.exception.code, "index_unavailable")
        failed = self.cli("search", "Memory", "--passages", "--backend", self.backend, "--json", check=False)
        self.assertEqual((failed.returncode, json.loads(failed.stdout)["code"]), (1, "index_unavailable"))
        self.cli("index", "--backend", self.backend, "--json")
        reopened = cast(Any, Bundle(self.vault))
        result = reopened.search("Memory", passages=True, backend=self.backend)
        self.assertEqual((result.backend, result.mode), ("lancedb", "text"))
        self.assertTrue(result.analyzer)
        self.assertEqual(len(result.hits), 1)
        cli = json.loads(self.cli("search", "Memory", "--passages", "--backend", self.backend, "--json").stdout)
        self.assertEqual((cli["backend"], cli["mode"]), ("lancedb", "text"))
        self.assertTrue(cli["analyzer"])
        with self.assertRaises(KnowflakeError) as invalid:
            reopened.search("Memory", passages=True, backend=self.backend, raw=True)
        self.assertEqual(invalid.exception.code, "invalid_request")
        failed = self.cli("search", "Memory", "--passages", "--backend", self.backend, "--fts", "--json", check=False)
        self.assertEqual((failed.returncode, json.loads(failed.stdout)["code"]), (1, "invalid_request"))

    def test_unpreferred_source_keeps_all_captures_before_limit(self):
        a = self.bundle.ingest(text="Memory alpha", title="M", source_id="m", edition="A", scope="excerpt")
        b = self.bundle.ingest(text="Memory beta", title="M", source_id="m", edition="B", scope="excerpt")
        self.bundle.ingest(text="\n\n".join(["Memory Memory Memory"] * 40), title="Other", source_id="other")
        self.assertIsNone(self.bundle.source("m").preferred_capture_id)
        self.bundle.refresh_search(backend=self.backend)
        result = self.search("Memory", source_id="m", limit=2)
        self.assertEqual({h.capture_id for h in result.hits}, {a.capture_id, b.capture_id})

    def test_text_does_not_consult_core_index(self):
        self.bundle.ingest(text="Memory module", title="Manual", source_id="manual")
        self.bundle.refresh_search(backend=self.backend)
        (self.vault / "index.db").write_bytes(b"not a sqlite database")
        reopened = cast(Any, Bundle(self.vault))
        hits = reopened.search("Memory", passages=True, backend=self.backend).hits
        self.assertEqual([reopened.resolve(h.citation).text for h in hits], ["Memory module"])


@unittest.skipUnless(importlib.util.find_spec("lancedb"), "install lancedb to exercise the LanceDB backend")
class LanceDBHybridRetrievalTest(SQLiteHybridRetrievalTest):
    backend = "lancedb"

    def test_unpreferred_scope_before_both_limits(self):
        model = Path(os.environ["KNOWFLAKE_TEST_E5_DIR"])
        a = self.bundle.ingest(text="Memory alpha", title="M", source_id="m", edition="A", scope="excerpt")
        b = self.bundle.ingest(text="Memory beta", title="M", source_id="m", edition="B", scope="excerpt")
        self.bundle.ingest(text="\n\n".join(["Memory Memory Memory"] * 40), title="Other", source_id="other")
        self.assertIsNone(self.bundle.source("m").preferred_capture_id)
        self.bundle.refresh_search(backend=self.backend, model=model)
        result = self.search("Memory", source_id="m", mode="hybrid", model=model, limit=2)
        self.assertEqual({h.capture_id for h in result.hits}, {a.capture_id, b.capture_id})

    def test_preference_and_capture_before_both_limits(self):
        model = Path(os.environ["KNOWFLAKE_TEST_E5_DIR"])
        old = self.bundle.ingest(text="\n\n".join(["Memory Memory Memory"] * 40),
                                 title="M", source_id="m", edition="A")
        new = self.bundle.ingest(text="Memory revised", title="M", source_id="m", edition="B")
        self.bundle.promote(new.capture_id)
        self.bundle.refresh_search(backend=self.backend, model=model)
        for options in ({}, {"mode": "hybrid", "model": model}):
            with self.subTest(options=options):
                hit, = self.search("Memory", source_id="m", limit=1, **options).hits
                self.assertEqual(hit.capture_id, new.capture_id)
                hits = self.search("Memory", source_id="m", capture_id=old.capture_id, limit=1, **options).hits
                self.assertEqual([h.capture_id for h in hits], [old.capture_id])
                hits = self.search("Memory", source_id="m", history=True, limit=50, **options).hits
                self.assertEqual({h.capture_id for h in hits}, {old.capture_id, new.capture_id})

    def test_literal_priority_with_more_than_a_branch_budget(self):
        model = Path(os.environ["KNOWFLAKE_TEST_E5_DIR"])
        exact = "orchard part 102-IN-38"
        self.bundle.ingest(text="\n\n".join(["orchard fruit"] * 30 + [exact]), title="M", source_id="m")
        self.bundle.refresh_search(backend=self.backend, model=model)
        lexical = self.search("102-IN-38 orchard", limit=25).hits
        self.assertIn(exact, [self.bundle.resolve(h.citation).text for h in lexical])
        hit, = self.search("102-IN-38 orchard", mode="hybrid", model=model, limit=1).hits
        self.assertEqual(self.bundle.resolve(hit.citation).text, exact)

    def test_hybrid_does_not_consult_core_index(self):
        model = Path(os.environ["KNOWFLAKE_TEST_E5_DIR"])
        self.bundle.ingest(text="Memory module", title="Manual", source_id="manual")
        self.bundle.refresh_search(backend=self.backend, model=model)
        (self.vault / "index.db").write_bytes(b"not a sqlite database")
        reopened = cast(Any, Bundle(self.vault))
        hits = reopened.search("Memory", passages=True, backend=self.backend, mode="hybrid", model=model).hits
        self.assertEqual([reopened.resolve(h.citation).text for h in hits], ["Memory module"])


class SQLiteRetrievalRulesTest(unittest.TestCase):
    """Contract rules next to the independent journeys above."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / "bundle"
        self.bundle = cast(Any, Bundle.init(self.vault))

    def search(self, query, **kwargs):
        return self.bundle.search(query, passages=True, backend="sqlite", **kwargs)

    def texts(self, query, **kwargs):
        return [self.bundle.resolve(h.citation).text for h in self.search(query, **kwargs).hits]

    def test_literal_priority_ties_and_snippets(self):
        folded = "\n\n".join(["102_IN_38"] * 40)
        exact = "A much longer remark which names 102_IN_38 before the part 102-IN-38 itself"
        self.bundle.ingest(text=f"{folded}\n\n{exact}\n\nMemory module", title="Parts", source_id="parts")
        self.bundle.refresh_search(backend="sqlite")
        hit, = self.search("102-IN-38", limit=1).hits
        self.assertEqual(self.bundle.resolve(hit.citation).text, exact)
        self.assertIn(">>102-IN-38<<", hit.snippet)
        self.assertNotIn(">>102_IN_38<<", hit.snippet)
        self.assertEqual(self.texts("102-IN-38", limit=100), [exact])
        self.assertEqual(self.texts("102-IN-38 Memory", limit=100), [exact, "Memory module"])
        tied = [h.citation for h in self.search("IN", limit=7).hits]
        self.assertEqual((len(tied), tied), (7, sorted(tied)))
        self.assertEqual(self.texts('Memory" OR (NEAR'), ["Memory module"])

    def test_preferred_scope_applies_before_the_limit(self):
        old = self.bundle.ingest(text="\n\n".join(["Limit Limit Limit"] * 40), title="M", source_id="m", edition="A")
        new = self.bundle.ingest(text="The limit is stated once in this rather long sentence", title="M",
                                 source_id="m", edition="B")
        self.bundle.promote(new.capture_id)
        self.bundle.refresh_search(backend="sqlite")
        hit, = self.search("Limit", limit=1).hits
        self.assertEqual((hit.capture_id, hit.preferred), (new.capture_id, True))
        hit, = self.search("Limit", limit=1, history=True).hits
        self.assertEqual((hit.capture_id, hit.preferred), (old.capture_id, False))

    def test_review_damage_availability_and_core_retraction(self):
        inputs = self.root / "in"
        inputs.mkdir()
        (inputs / "o.txt").write_text("Original", encoding="utf-8")
        (inputs / "r.md").write_text("See table.", encoding="utf-8")
        (inputs / "t.csv").write_text("code,limit\n0012,12\n", encoding="utf-8")
        (inputs / "m.json").write_text(json.dumps({"schema_version": 1, "items": [
            {"kind": "table", "path": "t.csv", "locations": [{"pdf_page": 1}],
             "rows": [{"row": 1, "locations": [{"pdf_page": 1}]}]}]}), encoding="utf-8")
        capture = self.bundle.ingest(inputs / "o.txt", reading_copy=inputs / "r.md", metadata=inputs / "m.json",
                                     assets=["t.csv"], title="T", source_id="t")
        with self.assertRaises(KnowflakeError) as missing:
            self.search("0012")
        self.assertEqual(missing.exception.code, "index_unavailable")
        first = self.bundle.refresh_search(backend="sqlite")
        self.assertEqual(self.bundle.refresh_search(backend="sqlite"), first)
        self.assertEqual(self.texts("0012"), ["0012,12"])
        self.bundle.verify(capture.path, by="human:reader")
        self.assertEqual([h.verification for h in self.search("0012").hits], ["human-verified"])
        table = (self.vault / capture.path).with_name("t.csv")
        table.write_text("code,limit\n0012,99\n", encoding="utf-8")
        for call in (lambda: self.search("0012"), lambda: self.bundle.refresh_search(backend="sqlite")):
            with self.assertRaises(KnowflakeError) as damaged:
                call()
            self.assertEqual(damaged.exception.code, "damaged_capture")
        table.write_text("code,limit\n0012,12\n", encoding="utf-8")
        self.assertEqual(self.texts("0012"), ["0012,12"])
        index = self.vault / "search-sqlite.db"
        intact = index.read_bytes()
        for damage in ("missing row", "missing binding field"):
            for surface in ("python", "cli"):
                with self.subTest(damage=damage, surface=surface):
                    index.write_bytes(intact)
                    with sqlite3.connect(index) as con:
                        if damage == "missing row":
                            con.execute("DELETE FROM build")
                        else:
                            binding = json.loads(con.execute("SELECT binding FROM build").fetchone()[0])
                            del binding["inputs"]
                            con.execute("UPDATE build SET binding = ?", (json.dumps(binding),))
                    if surface == "python":
                        with self.assertRaises(KnowflakeError) as unavailable:
                            self.search("0012")
                        self.assertEqual(unavailable.exception.code, "index_unavailable")
                    else:
                        failed = subprocess.run(
                            ["knowflake", "--vault", str(self.vault), "search", "0012", "--passages",
                             "--backend", "sqlite", "--json"], capture_output=True, text=True)
                        self.assertEqual(failed.returncode, 1)
                        self.assertEqual(json.loads(failed.stdout)["code"], "index_unavailable")
        index.write_bytes(intact)
        for options in ({"raw": True}, {"passages": False}, {"backend": "other"}):
            with self.assertRaises(KnowflakeError) as invalid:
                self.bundle.search("0012", **{"passages": True, "backend": "sqlite", **options})
            self.assertEqual(invalid.exception.code, "invalid_request")
        core_vault = self.root / "core-bundle"
        core = cast(Any, Bundle.init(core_vault))
        unrelated_index = core_vault / "search-sqlite.db"
        with sqlite3.connect(unrelated_index) as con:
            con.execute("CREATE TABLE unrelated (value TEXT)")
            con.execute("INSERT INTO unrelated VALUES ('keep this data')")
        unrelated = unrelated_index.read_bytes()
        core.add("Note", "Secret-Marker")
        subprocess.run(["knowflake", "--vault", str(core_vault), "retract", "--apply"], input="Secret-Marker",
                       capture_output=True, text=True, check=True)
        self.assertTrue(unrelated_index.is_file(), "Core retraction deleted an unrelated database")
        self.assertEqual(unrelated_index.read_bytes(), unrelated)
