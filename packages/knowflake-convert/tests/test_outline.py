"""Outline destinations, against independently placed synthetic PDF text."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pypdfium2

from knowflake_convert import inspect_pdf
from test_inspection import make_pdf


def line(text, y):
    return f'BT /F1 10 Tf 20 {y} Td ({text}) Tj ET'


def outlined_pdf(entries, *, pages=None, conflict=False, rotated=False):
    """Append a PDF outline to the existing synthetic page fixture.

    Page object IDs 6, 8 and 10 follow make_pdf's fixed object layout.  Each
    entry is (title, parent index or None, page index or None, destination y).
    """
    pages = pages or [
        ' '.join([line('2 Controller B', 185), line('1 Controller A', 145),
                  line('1.1 Inputs', 110), line('table row A', 50)]),
        ' '.join([line('2 Controller B', 185), line('2 Controller B', 145),
                  line('2.1 Outputs', 110), line('table row B', 50),
                  line('conflicting line', 135) if conflict else '']),
        ' '.join([line('2 Controller B', 185), line('table row continued', 100),
                  line('1.1 Inputs', 50)]),
    ]
    data = make_pdf(pages, rotations={1: 90} if rotated else None)
    previous = int(data.rsplit(b'startxref\n', 1)[1].splitlines()[0])
    out = bytearray(data)
    offsets = {}

    def obj(number, content):
        offsets[number] = len(out)
        out.extend(f'{number} 0 obj\n'.encode() + content + b'\nendobj\n')

    obj(1, b'<< /Type /Catalog /Pages 2 0 R /Outlines 11 0 R >>')
    top = [i for i, e in enumerate(entries) if e[1] is None]
    obj(11, f'<< /Type /Outlines /First {12 + top[0]} 0 R /Last {12 + top[-1]} 0 R /Count {len(entries)} >>'.encode())
    for i, (title, parent, page, y) in enumerate(entries):
        siblings = [j for j, entry in enumerate(entries) if entry[1] == parent]
        at = siblings.index(i)
        children = [j for j, entry in enumerate(entries) if entry[1] == i]
        fields = [f'/Title ({title})', f'/Parent {11 if parent is None else 12 + parent} 0 R']
        if at:
            fields.append(f'/Prev {12 + siblings[at - 1]} 0 R')
        if at + 1 < len(siblings):
            fields.append(f'/Next {12 + siblings[at + 1]} 0 R')
        if children:
            fields.extend([f'/First {12 + children[0]} 0 R', f'/Last {12 + children[-1]} 0 R', f'/Count {len(children)}'])
        if page is None:
            fields.append('/A << /S /URI /URI (https://example.invalid/never-fetch) >>')
        elif y is None:
            fields.append(f'/Dest [{[6, 8, 10][page]} 0 R /Fit]')
        else:
            fields.append(f'/Dest [{[6, 8, 10][page]} 0 R /XYZ 0 {y} null]')
        obj(12 + i, ('<< ' + ' '.join(fields) + ' >>').encode())
    xref = len(out)
    out.extend(b'xref\n1 1\n%010d 00000 n \n' % offsets[1])
    out.extend(f'11 {len(entries) + 1}\n'.encode())
    for n in range(11, 12 + len(entries)):
        out.extend(b'%010d 00000 n \n' % offsets[n])
    out.extend(f'trailer\n<< /Size {12 + len(entries)} /Root 1 0 R /Prev {previous} >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return bytes(out)


BASE = [
    ('1 Controller A', None, 0, 150),
    ('1.1 Inputs', 0, 0, 115),
    ('2 Controller B', None, 1, 150),
    ('2.1 Outputs', 2, 1, 115),
]


def expected(title, depth, page, reason=None):
    return {'title': title, 'depth': depth, 'pdf_page': page,
            'support': 'corroborated' if reason is None else 'unresolved', 'reason': reason}


class OutlineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def pdf(self, data):
        path = self.root / 'input.pdf'
        path.write_bytes(data)
        return path

    def cli(self, path, *args):
        return subprocess.run(['knowflake-convert', 'inspect', str(path), *args],
                              cwd=self.root, capture_output=True, text=True)

    def test_midpage_parent_child_boundaries_and_continuing_table(self):
        path = self.pdf(outlined_pdf(BASE))
        report = inspect_pdf(path)
        self.assertEqual(report['status'], 'ok')
        self.assertEqual(report['issues'], [])
        self.assertEqual(report['outline'], [
            expected('1 Controller A', 1, 1), expected('1.1 Inputs', 2, 1),
            expected('2 Controller B', 1, 2), expected('2.1 Outputs', 2, 2),
        ])
        self.assertEqual([p['pdf_page'] for p in report['pages']], [1, 2, 3])
        self.assertTrue(all(p['status'] == 'inspected' for p in report['pages']))
        self.assertNotIn('table', json.dumps(report).lower())

    def test_mixed_counterexamples_and_both_cli_surfaces(self):
        # A moved destination must not use the running header or another page's title.
        entries = [BASE[0], ('1.1 Inputs', 0, 0, 75), BASE[2], BASE[3],
                   ('External', None, None, None)]
        path = self.pdf(outlined_pdf(entries))
        before = path.read_bytes()
        with mock.patch('socket.create_connection', side_effect=AssertionError('network')), \
             mock.patch('socket.socket', side_effect=AssertionError('network')):
            report = inspect_pdf(path)
        self.assertEqual(report['status'], 'ok')
        self.assertEqual(report['outline'], [
            expected('1 Controller A', 1, 1), expected('1.1 Inputs', 2, 1, 'text_mismatch'),
            expected('2 Controller B', 1, 2), expected('2.1 Outputs', 2, 2),
            expected('External', 1, None, 'no_local_page'),
        ])
        run = self.cli(path, '--json')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), report)
        human = self.cli(path)
        self.assertEqual(human.returncode, 0, human.stderr)
        self.assertIn('3 corroborated, 2 unresolved', human.stdout.lower())
        self.assertIn('status: ok', human.stdout.lower())
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual([p.name for p in self.root.iterdir()], ['input.pdf'])

        # Spec 0002 I4: the whole title must match, so a printed number prefix or a changed number does not.
        # The unnumbered grouping level puts the printed 9.10.01 heading at depth four.
        entries = [('Part', None, None, None), ('9', 0, 0, 185), ('9.10', 1, 0, 150),
                   ('Interface', 2, 0, 115), ('8.2 Explicit', None, 1, 100)]
        pages = [' '.join([line('9', 180), line('9.10', 145), line('9.10.01 Interface', 110)]),
                 line('8.3 Explicit', 95), '']
        report = inspect_pdf(self.pdf(outlined_pdf(entries, pages=pages)))
        self.assertEqual(report['outline'], [
            expected('Part', 1, None, 'no_local_page'), expected('9', 2, 1), expected('9.10', 3, 1),
            expected('Interface', 4, 1, 'text_mismatch'), expected('8.2 Explicit', 1, 2, 'text_mismatch'),
        ])

    def test_ambiguity_rotation_and_reason_precedence(self):
        entries = [BASE[0], BASE[1], BASE[2], BASE[3],
                   ('2 Controller B', None, 1, 150),
                   ('External', None, None, None)]
        path = self.pdf(outlined_pdf(entries, conflict=True))
        report = inspect_pdf(path)
        self.assertEqual([e['reason'] for e in report['outline']],
                         [None, None, 'ambiguous', None, 'ambiguous', 'no_local_page'])
        # A shared destination is ambiguous on its own, even over a single matching line.
        report = inspect_pdf(self.pdf(outlined_pdf([BASE[0], BASE[0]])))
        self.assertEqual(report['outline'], [expected('1 Controller A', 1, 1, 'ambiguous')] * 2)
        conflict_only = self.pdf(outlined_pdf(BASE, conflict=True))
        report = inspect_pdf(conflict_only)
        self.assertEqual([e['reason'] for e in report['outline']],
                         [None, None, 'ambiguous', None])
        rotated = self.pdf(outlined_pdf(entries, conflict=True, rotated=True))
        report = inspect_pdf(rotated)
        self.assertEqual([e['reason'] for e in report['outline']],
                         [None, None, 'no_usable_position', 'no_usable_position',
                          'no_usable_position', 'no_local_page'])

    def test_unavailable_page_precedes_missing_position(self):
        entries = [('1 Controller A', None, 0, None)]
        path = self.pdf(outlined_pdf(entries))
        report = inspect_pdf(path)
        self.assertEqual(report['outline'], [expected('1 Controller A', 1, 1, 'no_usable_position')])
        original = pypdfium2.PdfDocument.get_page
        def fail_first(document, index, *args, **kwargs):
            if index == 0:
                raise RuntimeError('page unavailable')
            return original(document, index, *args, **kwargs)
        with mock.patch.object(pypdfium2.PdfDocument, 'get_page', fail_first):
            partial = inspect_pdf(path)
        self.assertEqual(partial['status'], 'partial')
        self.assertIn('page_incomplete', partial['issues'])
        self.assertEqual(partial['outline'], [expected('1 Controller A', 1, 1, 'page_unavailable')])
        self.assertEqual([p['status'] for p in partial['pages']], ['failed', 'inspected', 'inspected'])

    def test_absent_outline(self):
        absent = self.pdf(make_pdf([line('ordinary text', 150)]))
        report = inspect_pdf(absent)
        self.assertEqual((report['status'], report['outline'], report['issues']), ('ok', [], []))
        human = self.cli(absent)
        self.assertEqual(human.returncode, 0)
        self.assertIn('0 corroborated, 0 unresolved', human.stdout.lower())
        self.assertEqual(json.loads(self.cli(absent, '--json').stdout), report)

    def test_interrupted_traversal_preserves_page_observations(self):
        path = self.pdf(outlined_pdf(BASE))
        normal = inspect_pdf(path)
        with mock.patch.object(pypdfium2.raw, 'FPDFBookmark_GetFirstChild',
                               side_effect=RuntimeError('outline traversal interrupted')):
            partial = inspect_pdf(path)
        self.assertEqual(partial['status'], 'partial')
        self.assertIn('outline_incomplete', partial['issues'])
        self.assertEqual(partial['pages'], normal['pages'])
        self.assertEqual([p['status'] for p in partial['pages']], ['inspected'] * 3)
        self.assertTrue(all(p['native_chars'] > 0 for p in partial['pages']))

        # Inject the same public traversal failure into a fresh CLI process.
        script = """
import sys
from unittest import mock
import pypdfium2
from knowflake_convert.cli import main
with mock.patch.object(pypdfium2.raw, 'FPDFBookmark_GetFirstChild',
                       side_effect=RuntimeError('outline traversal interrupted')):
    sys.exit(main(sys.argv[1:]))
"""
        results = []
        for args in ([], ['--json']):
            results.append(subprocess.run(['python', '-c', script, 'inspect', str(path), *args],
                                          cwd=self.root, capture_output=True, text=True))
        human, machine = results
        self.assertEqual((human.returncode, machine.returncode), (1, 1))
        self.assertIn('status: partial', human.stdout.lower())
        self.assertIn('outline_incomplete', human.stdout.lower())
        machine_report = json.loads(machine.stdout)
        self.assertEqual(machine_report['status'], 'partial')
        self.assertIn('outline_incomplete', machine_report['issues'])
        corroborated = sum(e['support'] == 'corroborated' for e in machine_report['outline'])
        unresolved = len(machine_report['outline']) - corroborated
        self.assertIn(f'{corroborated} corroborated, {unresolved} unresolved', human.stdout.lower())


if __name__ == '__main__':
    unittest.main()
