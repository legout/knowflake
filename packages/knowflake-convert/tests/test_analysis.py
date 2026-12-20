"""Public analysis contract on independently positioned synthetic PDFs."""

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import knowflake_convert
import pypdfium2
from knowflake_convert import InspectionError, inspect_pdf
from test_inspection import make_pdf
from test_outline import line, outlined_pdf


def positioned_pdf(entries, pages, *, rotated=False):
    # Reuse the outline writer, but supply page streams positioned independently
    # of bookmark destinations. It requires the three fixed page object IDs.
    data = make_pdf(pages, rotations={1: 90} if rotated else None)
    with mock.patch('test_outline.make_pdf', return_value=data):
        return outlined_pdf(entries)


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def pdf(self, data, name='private-name.pdf'):
        path = self.root / name
        path.write_bytes(data)
        return path

    def analyze(self, path):
        return vars(knowflake_convert)['analyze_pdf'](path)

    def cli(self, *args):
        return subprocess.run(['knowflake-convert', *map(str, args)], cwd=self.root,
                              capture_output=True, text=True)

    def candidate(self, report, index, page, match, number, parent, conflicts, lines=1):
        candidates = [c for c in report['heading_candidates'] if c['outline_index'] == index]
        self.assertEqual(len(candidates), 1)
        c = candidates[0]
        self.assertEqual((c['pdf_page'], c['line_count'], c['match'], c['section_number'],
                          c['parent_check'], c['conflicts']),
                         (page, lines, match, number, parent, conflicts))
        self.assertEqual(len(c['box']), 4)
        self.assertLess(c['box'][0], c['box'][2])
        self.assertLess(c['box'][1], c['box'][3])
        return c

    def test_cli_analysis_is_a_public_command(self):
        path = self.pdf(make_pdf([line('private body', 150)]))
        run = self.cli('analyze', path, '--json')
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual((report['kind'], report['status']), ('pdf_analysis', 'ok'))
        self.assertEqual(report['inspection'], inspect_pdf(path))
        self.assertEqual(report['heading_candidates'], [])

    def test_public_surfaces_privacy_summary_and_rule_hint_pages(self):
        # Page one has text, an image, a widget and a rule; page two only text.
        data = make_pdf([line('PRIVATE_BODY_MARKER', 170) +
                         ' q 20 0 0 20 10 10 cm /Im1 Do Q 0 w 10 80 m 100 80 l S',
                         line('other body', 100), ''], widget=True)
        path = self.pdf(data)
        before = set(self.root.iterdir())
        with mock.patch('socket.create_connection', side_effect=AssertionError('network')), \
             mock.patch('socket.socket', side_effect=AssertionError('network')):
            report = self.analyze(path)
        self.assertEqual((report['schema_version'], report['kind'], report['status']),
                         (1, 'pdf_analysis', 'ok'))
        self.assertEqual(report['inspection'], inspect_pdf(path))
        self.assertEqual(report['heading_candidates'], [])
        self.assertEqual(report['issues'], [])
        self.assertEqual([p['pdf_page'] for p in report['pages']], [1, 2, 3])
        self.assertEqual([bool(p['rule_hints']) for p in report['pages']], [True, False, False])
        machine = self.cli('analyze', path, '--json')
        human = self.cli('analyze', path)
        self.assertEqual((machine.returncode, human.returncode), (0, 0), machine.stderr + human.stderr)
        self.assertEqual(json.loads(machine.stdout), report)
        summary = human.stdout.lower().replace('_', ' ')
        self.assertIn('status: ok', summary)
        self.assertRegex(summary, r'(?i)\b3\b.*pages|pages.*\b3\b')
        for kind, count in (('text', 2), ('image', 1), ('widget', 1), ('hint', 1)):
            self.assertRegex(summary, rf'(\b{count}\b[^\n]*{kind}|{kind}[^\n]*\b{count}\b)')
        for output in (json.dumps(report), machine.stdout, human.stdout, human.stderr):
            self.assertNotIn('PRIVATE_BODY_MARKER', output)
            self.assertNotIn(str(path), output)
            self.assertNotIn('private-name', output)
        self.assertEqual(path.read_bytes(), data)
        self.assertEqual(set(self.root.iterdir()), before)
        self.assertEqual(self.analyze(str(self.pdf(data, 'renamed.pdf'))), report)

    def test_numbered_hierarchy_two_lines_and_conflicts(self):
        # An unnumbered grouping level puts 9.10.01 at depth four, deeper than its three components.
        entries = [('Part', None, None, None), ('9', 0, 0, 185), ('9.10', 1, 0, 150),
                   ('Interface', 2, 0, 115), ('Split title', 2, 1, 175),
                   ('Wrong parent', 1, 1, 115), ('Unknown parent', None, None, None),
                   ('Orphan', 6, 2, 150), ('8.2 Explicit', None, 2, 100)]
        pages = [' '.join([line('9', 180), line('9.10', 145), line('9.10.01 Interface', 110)]),
                 ' '.join([line('9.10.02 Split', 170), line('title', 157), line('9.10.03 Wrong parent', 110)]),
                 ' '.join([line('01.02 Orphan', 145), line('8.3 Explicit', 95)])]
        path = self.pdf(positioned_pdf(entries, pages))
        strict = inspect_pdf(path)
        report = self.analyze(path)
        self.assertEqual(report['inspection'], strict)
        self.assertEqual([(e['support'], e['reason']) for e in strict['outline']], [
            ('unresolved', 'no_local_page'),
            ('corroborated', None), ('corroborated', None), ('unresolved', 'text_mismatch'),
            ('unresolved', 'ambiguous'), ('unresolved', 'text_mismatch'),
            ('unresolved', 'no_local_page'), ('unresolved', 'text_mismatch'),
            ('unresolved', 'text_mismatch')])
        self.assertEqual(strict['outline'][3]['depth'], 4)
        self.assertEqual([c['outline_index'] for c in report['heading_candidates']], [4, 5, 6, 8])
        c = self.candidate(report, 4, 1, 'printed_prefix', '9.10.01', 'agrees', [])
        self.assertLess(c['box'][1], 111)
        self.assertGreater(c['box'][3], 110)
        self.candidate(report, 5, 2, 'printed_prefix', '9.10.02', 'agrees', [], 2)
        self.candidate(report, 6, 2, 'printed_prefix', '9.10.03', 'conflicts', ['parent_conflict'])
        self.candidate(report, 8, 3, 'printed_prefix', '01.02', 'unknown', [])
        self.assertNotIn('9.10.01 Interface', json.dumps(report))
        self.assertEqual(report['status'], 'ok')

    def test_candidate_parent_and_exact_match_with_extra_line(self):
        entries = [('Parent', None, 0, 180), ('Child', 0, 0, 140),
                   ('Solo', None, 1, 150)]
        pages = [' '.join([line('09.10 Parent', 175), line('09.10.01 Child', 135)]),
                 ' '.join([line('Solo', 145), line('other text', 133)]), '']
        path = self.pdf(positioned_pdf(entries, pages))
        strict = inspect_pdf(path)
        self.assertEqual([e['reason'] for e in strict['outline']],
                         ['text_mismatch', 'text_mismatch', 'ambiguous'])
        report = self.analyze(path)
        self.assertEqual(report['inspection'], strict)
        self.assertEqual([c['outline_index'] for c in report['heading_candidates']], [1, 2, 3])
        self.candidate(report, 1, 1, 'printed_prefix', '09.10', 'unknown', [])
        self.candidate(report, 2, 1, 'printed_prefix', '09.10.01', 'agrees', [])
        self.candidate(report, 3, 2, 'exact', None, 'unknown', ['additional_lines'])

    def test_counterexamples_and_conflicts_do_not_promote_strict_matches(self):
        entries = [('Header', None, 0, 190), ('Nearby', None, 0, 150),
                   ('Later', None, 0, 100), ('Repeated', None, 1, 150),
                   ('Duplicate', None, 1, 100), ('Duplicate', None, 1, 100),
                   ('Elsewhere', None, 1, 50), ('External', None, None, None),
                   ('table row A', None, 2, 100), ('Interface', None, 2, 150),
                   ('Interface', None, 2, 40)]
        pages = [' '.join([line('1 Header', 185), line('2 Nearby', 145), line('body secret', 135),
                           line('unrelated', 95), line('3 Later', 83)]),
                 ' '.join([line('1 Header', 185), line('4 Repeated', 145), line('4 Repeated', 132),
                           line('5 Duplicate', 95)]),
                 ' '.join([line('table row A', 95), line('6 Elsewhere', 50),
                           # split baseline: only '1' is inside the band 117..158 of the destination at 150
                           'BT /F1 10 Tf 20 117.04 Td (1 ) Tj ET BT /F1 10 Tf 32 116.96 Td (Interface) Tj ET',
                           # three runs, band 7..48 of the destination at 40: the middle run's letters and
                           # spaces fall below it, so only '1Interface' remains, never '1 Interface'
                           'BT /F1 10 Tf 20 7.04 Td (1) Tj ET BT /F1 10 Tf 25.56 6.96 Td (A - ) Tj ET',
                           'BT /F1 10 Tf 41.12 7.04 Td (Interface) Tj ET'])]
        path = self.pdf(positioned_pdf(entries, pages))
        strict = inspect_pdf(path)
        report = self.analyze(path)
        self.assertEqual(report['inspection'], strict)
        self.assertEqual([(e['support'], e['reason']) for e in strict['outline']], [
            ('unresolved', 'text_mismatch'), ('unresolved', 'ambiguous'),
            ('unresolved', 'ambiguous'), ('unresolved', 'ambiguous'),
            ('unresolved', 'ambiguous'), ('unresolved', 'ambiguous'),
            ('unresolved', 'text_mismatch'), ('unresolved', 'no_local_page'),
            ('corroborated', None), ('unresolved', 'text_mismatch'),
            ('unresolved', 'text_mismatch')])
        self.assertEqual([c['outline_index'] for c in report['heading_candidates']], [1, 2])
        self.candidate(report, 1, 1, 'printed_prefix', '1', 'unknown', ['repeated_margin'])
        self.candidate(report, 2, 1, 'printed_prefix', '2', 'unknown', ['additional_lines'])
        self.assertNotIn('body secret', json.dumps(report))
        self.assertEqual(report['status'], 'ok')
        human = self.cli('analyze', path)
        self.assertEqual(human.returncode, 0)
        summary = human.stdout.lower().replace('_', ' ')
        self.assertIn('conflict', summary)
        self.assertNotIn('body secret', summary)
        rotated = self.pdf(positioned_pdf([('Repeated', None, 1, 150)], pages, rotated=True))
        rotated_report = self.analyze(rotated)
        self.assertEqual(rotated_report['inspection']['outline'][0]['reason'], 'no_usable_position')
        self.assertEqual(rotated_report['heading_candidates'], [])

    def test_failed_comparison_page_and_interrupted_outline(self):
        path = self.pdf(positioned_pdf([('Header', None, 0, 190)],
                                       [line('1 Header', 185), '', '']))
        original = pypdfium2.PdfDocument.get_page
        def fail_second(document, index, *args, **kwargs):
            if index == 1:
                raise RuntimeError('unavailable page')
            return original(document, index, *args, **kwargs)
        with mock.patch.object(pypdfium2.PdfDocument, 'get_page', fail_second):
            partial = self.analyze(path)
        self.assertEqual(partial['status'], 'partial')
        self.assertEqual(partial['issues'], sorted(set(partial['issues'])))
        self.assertIn('layout_incomplete', partial['issues'])
        self.assertIn('heading_analysis_incomplete', partial['issues'])
        self.assertEqual([p['status'] for p in partial['pages']], ['analyzed', 'failed', 'analyzed'])
        self.candidate(partial, 1, 1, 'printed_prefix', '1', 'unknown', ['margin_unchecked'])
        failed_page_script = """
import sys
from unittest import mock
import pypdfium2
from knowflake_convert.cli import main
original = pypdfium2.PdfDocument.get_page
def fail_second(document, index, *args, **kwargs):
    if index == 1:
        raise RuntimeError('unavailable page')
    return original(document, index, *args, **kwargs)
with mock.patch.object(pypdfium2.PdfDocument, 'get_page', fail_second):
    sys.exit(main(sys.argv[1:]))
"""
        human = subprocess.run(['python', '-c', failed_page_script, 'analyze', str(path)],
                               cwd=self.root, capture_output=True, text=True)
        self.assertEqual(human.returncode, 1)
        self.assertRegex(human.stdout.lower(), r'incomplete[^\n]*\b2\b')
        with mock.patch.object(pypdfium2.raw, 'FPDFBookmark_GetFirstChild',
                               side_effect=RuntimeError('traversal interrupted')):
            partial = self.analyze(path)
        self.assertEqual(partial['status'], 'partial')
        self.assertIn('outline_incomplete', partial['issues'])
        self.assertIn('heading_analysis_incomplete', partial['issues'])
        self.assertEqual([p['status'] for p in partial['pages']], ['analyzed'] * 3)
        script = """
import sys
from unittest import mock
import pypdfium2
from knowflake_convert.cli import main
with mock.patch.object(pypdfium2.raw, 'FPDFBookmark_GetFirstChild',
                       side_effect=RuntimeError('traversal interrupted')):
    sys.exit(main(sys.argv[1:]))
"""
        results = [subprocess.run(['python', '-c', script, 'analyze', str(path), *args],
                                  cwd=self.root, capture_output=True, text=True)
                   for args in ([], ['--json'])]
        human, machine = results
        self.assertEqual((human.returncode, machine.returncode), (1, 1))
        self.assertIn('partial', human.stdout.lower())
        self.assertIn('heading_analysis_incomplete', human.stdout.lower())
        self.assertEqual(json.loads(machine.stdout)['status'], 'partial')

    def test_missing_and_failed_labels(self):
        path = self.pdf(make_pdf([line('text', 150)]))
        report = self.analyze(path)
        self.assertIsNone(report['inspection']['pages'][0]['page_label'])
        self.assertEqual(report['status'], 'ok')
        with mock.patch.object(pypdfium2.PdfDocument, 'get_page_label', side_effect=RuntimeError('label failed')):
            report = self.analyze(path)
        self.assertIsNone(report['inspection']['pages'][0]['page_label'])
        self.assertEqual(report['inspection']['pages'][0]['status'], 'partial')
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['pages'][0]['status'], 'analyzed')
        script = """
import sys
from unittest import mock
import pypdfium2
from knowflake_convert.cli import main
with mock.patch.object(pypdfium2.PdfDocument, 'get_page_label', side_effect=RuntimeError('label failed')):
    sys.exit(main(sys.argv[1:]))
"""
        failed = subprocess.run(['python', '-c', script, 'analyze', str(path)],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(failed.returncode, 1)
        self.assertRegex(failed.stdout, r'incomplete: 1\b')
        absent = self.cli('analyze', path)
        self.assertEqual(absent.returncode, 0)
        self.assertIn('incomplete: none', absent.stdout)

    def test_snapshot_replacement_and_fatal_inputs(self):
        data = make_pdf([line('original body', 150)])
        path = self.pdf(data)
        replacement = self.pdf(make_pdf(['']), 'replacement.pdf')
        original = pypdfium2.PdfDocument.__init__
        def replace_then_open(document, *args, **kwargs):
            if replacement.exists():
                replacement.replace(path)
            return original(document, *args, **kwargs)
        with mock.patch.object(pypdfium2.PdfDocument, '__init__', replace_then_open):
            try:
                report = self.analyze(path)
            except InspectionError as error:
                self.assertEqual(error.code, 'source_changed')
            else:
                self.assertEqual(report['inspection']['source_sha256'], hashlib.sha256(data).hexdigest())
                self.assertGreater(report['inspection']['pages'][0]['native_chars'], 0)
                self.assertTrue(any(r['kind'] == 'text' for r in report['pages'][0]['regions']))
        for bad, code in [(self.root / 'missing.pdf', 'input_unavailable'),
                          (self.pdf(b'not a PDF'), 'invalid_pdf'),
                          (Path(__file__).parent / 'fixtures' / 'password.pdf', 'password_required')]:
            with self.subTest(code=code):
                with self.assertRaises(InspectionError) as caught:
                    self.analyze(bad)
                self.assertEqual(caught.exception.code, code)
                run = self.cli('analyze', bad, '--json')
                self.assertEqual(run.returncode, 1)
                self.assertEqual(json.loads(run.stdout), {'schema_version': 1, 'kind': 'pdf_analysis',
                                                          'status': 'error', 'code': code})
                human = self.cli('analyze', bad)
                self.assertEqual(human.returncode, 1)
                self.assertIn(code, human.stderr)
                self.assertNotIn(str(bad), human.stderr)
        self.assertEqual(self.cli('analyze', '--not-an-option').returncode, 2)


if __name__ == '__main__':
    unittest.main()
