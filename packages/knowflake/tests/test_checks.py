"""Public checks operate on Markdown or the staged candidate, not on CLI output."""

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

import knowflake as sb


class BundleChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.root = self.repo / "knowledge"
        self.root.mkdir()
        (self.root / "index.md").write_text("# Index\n", encoding="utf-8")
        self.bundle = sb.Bundle(self.root)

    def put(self, path, body):
        file = self.root / path
        file.parent.mkdir(exist_ok=True)
        file.write_text(body, encoding="utf-8")
        return file

    def test_graph_and_diagnosis_without_index(self):
        source = "sources/rule.md"
        rule = "references/limit.md"
        guide = "playbooks/check.md"
        other = "references/other.md"
        self.put(source, "# Rule\n\n## Limit\n12\n\n## Exception\n15")
        self.put(rule, "# Limit\n\n[Limit](../sources/rule.md#limit)\n\n"
                 "## Relations\n\n- contradicts: [Other](other.md)")
        self.put(other, "# Other\n\n[Exception](../sources/rule.md#exception)")
        self.put(guide, "# Check\n\n## Relations\n\n- depends_on: [Limit](../references/limit.md)")
        self.put("notes/nav.md", "# Navigation\n\nText contradicts [Limit](../references/limit.md).")
        bundle = self.bundle
        output = io.StringIO()
        with contextlib.chdir(self.root / "references"), contextlib.redirect_stdout(output):
            with self.assertRaises(ValueError):
                bundle.impact("limit.md")  # CLI-style cwd fallback would accidentally find it.
            self.assertEqual(bundle.impact(source)[guide],
                             [(source, "cites", rule), (rule, "depends_on", guide)])
            self.assertEqual(set(bundle.impact(rule)), {guide})
            self.assertEqual(bundle.path(source, guide),
                             [(source, "cites", rule, False), (rule, "depends_on", guide, False)])
            self.assertIn((guide, "depends_on", rule, ""), bundle.neighbors(rule))
            conflict, = bundle.contradictions()
            self.assertEqual((conflict.source, conflict.target), (rule, other))
            self.assertEqual(conflict.evidence[rule], [source + "#limit"])
            self.assertEqual(conflict.evidence[other], [source + "#exception"])
            self.assertEqual(bundle.contradictions(guide), [])
            self.assertIn("index", [action.kind for action in bundle.doctor().actions])
            self.assertIn("fts", [item.kind for item in bundle.lint().blockers])
            self.assertIn(guide, bundle.orphans().others)
        self.assertEqual(output.getvalue(), "")
        self.assertFalse((self.root / "index.db").exists())

        # A knowflake:// link title binds Relations, Sources and contradiction evidence to the
        # passage it names, never to the file behind its path (spec 0001 D8, D10).
        a = bundle.ingest(text="## Limit\n\n12", title="Edition", source_id="edition", edition="A")
        b = bundle.ingest(text="## Limit\n\n15", title="Edition", source_id="edition", edition="B")
        uri = bundle.search("12", passages=True, capture_id=a.capture_id).hits[0].citation
        assert uri is not None
        unknown = uri.rsplit("/", 1)[0] + "/p999999"
        self.put(rule, f'# Limit\n\n[Limit](../sources/rule.md#limit) [A](../{a.path} "{uri}")\n\n'
                 "## Relations\n\n- contradicts: [Other](other.md)")
        self.put(guide, "# Check\n\n## Relations\n\n- depends_on: [Limit](../references/limit.md)\n"
                 f'- depends_on: [B](../{b.path} "{uri}")\n- derived_from: [B](../{b.path} "{unknown}")')
        sourced = "references/sourced.md"
        self.put(sourced, f'# Sourced\n\nText.\n\n## Sources\n\n- [B](../{b.path} "{uri}")\n'
                 f'- [B](../{b.path} "{unknown}")')
        self.assertEqual(bundle.impact(a.path)[guide], [(a.path, "depends_on", guide)])
        self.assertEqual(bundle.impact(a.path)[sourced], [(a.path, "cites", sourced)])
        self.assertFalse({guide, sourced} & set(bundle.impact(b.path)))
        self.assertIn(("depends_on", uri), bundle.read(guide).relations)
        self.assertEqual(bundle.read(sourced).citations, sorted([uri, unknown]))
        conflict, = bundle.contradictions(rule)
        self.assertEqual(conflict.evidence[rule], sorted([source + "#limit", uri]))
        for evidence in conflict.evidence[rule]:
            bundle.resolve(evidence)

    def test_share_uses_staged_bytes_without_worktree_marker(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

        def cli():
            return subprocess.run(["knowflake", "--vault", str(self.root), "lint", "--share"],
                                  capture_output=True, text=True)

        git("init", "-q")
        with self.assertRaises(ValueError):
            sb.check_share(self.root)  # No staged bundle yet.
        note = self.put("notes/page.md", "[original](file:///tmp/not-for-return.txt)")
        private = self.put("personal/do-not-name.md", "Owner")
        git("add", "-f", "knowledge")
        (self.root / "index.md").unlink()
        note.write_text("Corrected", encoding="utf-8")
        result = sb.check_share(self.root)
        self.assertEqual(result.blockers, [("notes/page.md", "local"), ("personal/", "personal")])
        blocked = cli()
        self.assertEqual(blocked.returncode, 1)
        for marker in ("not-for-return", "do-not-name"):
            self.assertNotIn(marker, repr(result) + blocked.stdout + blocked.stderr)
        git("rm", "--cached", str(private))
        self.assertEqual(sb.check_share(self.root).blockers, [("notes/page.md", "local")])
        self.assertEqual(cli().returncode, 1)
        git("add", str(note))
        self.assertEqual(sb.check_share(self.root).blockers, [])
        self.assertEqual(cli().returncode, 0)

    def test_rank_and_duplicate_candidates_are_data(self):
        cases = [{"q": "Larch", "gold": ["notes/a.md"]}, {"q": "missing", "gold": ["notes/b.md"]}]
        with self.assertRaises(FileNotFoundError):
            self.bundle.eval(cases)
        with self.assertRaises(ValueError):
            self.bundle.eval([{"q": "x", "gold": ["../other.md"]}])
        with self.assertRaises(ValueError):
            self.bundle.dedup(2)
        for name, title in (("a", "Larch"), ("b", "Birch")):
            self.put(f"notes/{name}.md", f"---\ntype: observation\n---\n# {title}\n\nOne two three four")
        subprocess.run(["knowflake", "--vault", str(self.root), "index"], check=True, capture_output=True)
        self.assertEqual(self.bundle.dedup(), [("notes/a.md", "notes/b.md", 1.0)])
        result = self.bundle.eval(cases)
        self.assertEqual(result.ranks, [1, None])
        self.assertEqual(result.hit_at, {1: 0.5, 3: 0.5, 5: 0.5, 10: 0.5})
        self.assertEqual(result.mrr_at_10, 0.5)
