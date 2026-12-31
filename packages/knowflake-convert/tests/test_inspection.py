"""Public inspection contract, using small PDFs constructed independently of the reader."""

import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import pypdfium2

from knowflake_convert import InspectionError, inspect_pdf


def make_pdf(contents, *, label=False, widget=False, rotations=None):
    """Write a minimal PDF with independently specified page streams and objects."""
    # The codes tests author as ß and µ are undefined in the built-in encoding: PDFium would report them unmapped.
    objects = [None, None, b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica '
                           b'/Encoding << /BaseEncoding /WinAnsiEncoding /Differences [160 /nbspace 233 /Oslash] >> >>']

    def add(data):
        objects.append(data)
        return len(objects)

    image = add(b'<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Length 3 >>\nstream\n\xff\x00\x00\nendstream')
    page_ids = []
    field = None
    for i, content in enumerate(contents):
        data = content.encode('ascii')
        stream = add(b'<< /Length %d >>\nstream\n' % len(data) + data + b'\nendstream')
        annots = b''
        if widget and i == 0:
            field = add(b'<< /Type /Annot /Subtype /Widget /FT /Tx /T (sample) /Rect [20 20 100 40] /F 4 >>')
            annots = b' /Annots [%d 0 R]' % field
        rotation = (rotations or {}).get(i, 0)
        page_ids.append(add(b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Rotate %d /Resources << /Font << /F1 3 0 R >> /XObject << /Im1 %d 0 R >> >> /Contents %d 0 R' % (rotation, image, stream) + annots + b' >>'))
    objects[1] = b'<< /Type /Pages /Count %d /Kids [' % len(page_ids) + b' '.join(b'%d 0 R' % n for n in page_ids) + b'] >>'
    labels = b' /PageLabels << /Nums [0 << /S /r /St 4 >>] >>' if label else b''
    acroform = b' /AcroForm << /Fields [%d 0 R] >>' % field if widget else b''
    objects[0] = b'<< /Type /Catalog /Pages 2 0 R' + labels + acroform + b' >>'
    out = bytearray(b'%PDF-1.7\n%\xe2\xe3\xcf\xd3\n')
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(b'%d 0 obj\n' % number + obj + b'\nendobj\n')
    start = len(out)
    out.extend(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1))
    for offset in offsets[1:]:
        out.extend(b'%010d 00000 n \n' % offset)
    out.extend(b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, start))
    return bytes(out)


TEXT = 'BT /F1 12 Tf 20 150 Td (37) Tj ET'
IMAGE = 'q 100 0 0 100 20 20 cm /Im1 Do Q'
PATH = '10 10 m 80 80 l S'


class InspectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def pdf(self, data, name='fixture.pdf'):
        path = self.root / name
        path.write_bytes(data)
        return path

    def cli(self, *args):
        return subprocess.run(['knowflake-convert', *map(str, args)], capture_output=True, text=True, cwd=self.root)

    def check_error(self, path, code):
        with self.assertRaises(InspectionError) as caught:
            inspect_pdf(path)
        self.assertEqual(caught.exception.code, code)
        run = self.cli('inspect', path, '--json')
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(json.loads(run.stdout), {'schema_version': 1, 'kind': 'pdf_inspection', 'status': 'error', 'code': code})
        human = self.cli('inspect', path)
        self.assertEqual(human.returncode, 1)
        self.assertIn(code, human.stderr)
        self.assertNotIn(str(path), human.stderr)

    def test_observations_cli_agreement_integrity_and_privacy(self):
        header = 'BT /F1 12 Tf 20 150 Td (37 PRIVATE_CONTENT_MARKER) Tj ET'
        data = make_pdf([header + ' ' + IMAGE + ' ' + PATH, IMAGE, ''], label=True, widget=True, rotations={0: 90})
        path = self.pdf(data, 'private-name.pdf')
        before = set(self.root.iterdir())
        report = inspect_pdf(path)
        self.assertEqual(report['schema_version'], 1)
        self.assertEqual(report['kind'], 'pdf_inspection')
        self.assertEqual(report['status'], 'ok')
        self.assertEqual(report['source_sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(report['page_count'], 3)
        self.assertEqual([p['pdf_page'] for p in report['pages']], [1, 2, 3])
        first, scan, empty = report['pages']
        self.assertEqual(first['status'], 'inspected')
        self.assertEqual(first['native_chars'], 25)
        self.assertEqual((first['images'], first['paths'], first['widgets'], first['rotation'], first['page_label']), (1, 1, 1, 90, 'iv'))
        self.assertEqual(first['review'], ['form_fields', 'visual_content'])
        self.assertEqual(scan['review'], ['no_native_text', 'visual_content'])
        self.assertEqual(empty['review'], ['no_native_text'])
        self.assertEqual(report['issues'], [])
        run = self.cli('inspect', path, '--json')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout), report)
        self.assertNotIn(str(path), run.stdout)
        self.assertNotIn('private-name', run.stdout)
        self.assertNotIn('PRIVATE_CONTENT_MARKER', run.stdout)
        human = self.cli('inspect', path)
        self.assertEqual(human.returncode, 0, human.stderr)
        summary = human.stdout.lower().replace('_', ' ')
        for word in ('ok', '3', 'no native text', 'visual content', 'form fields'):
            self.assertIn(word, summary)
        self.assertNotIn(str(path), human.stdout)
        self.assertNotIn('PRIVATE_CONTENT_MARKER', human.stdout)
        self.assertEqual(path.read_bytes(), data)
        self.assertEqual(set(self.root.iterdir()), before)
        renamed = self.pdf(data, 'renamed.pdf')
        self.assertEqual(inspect_pdf(str(renamed)), report)

    def test_physical_ceiling_and_short_read(self):
        path = self.pdf(make_pdf([''] * 1000 + [TEXT]))
        report = inspect_pdf(path)
        self.assertEqual(report['status'], 'ok')
        self.assertEqual(report['page_count'], 1001)
        self.assertEqual([p['pdf_page'] for p in report['pages']], list(range(1, 1002)))
        self.assertEqual(report['pages'][-1]['native_chars'], 2)
        original = pypdfium2.PdfDocument.get_page
        def short_read(document, index, *args, **kwargs):
            if index == 1000:
                raise IndexError('page unavailable')
            return original(document, index, *args, **kwargs)
        with mock.patch.object(pypdfium2.PdfDocument, 'get_page', short_read):
            partial = inspect_pdf(path)
        self.assertEqual(partial['status'], 'partial')
        self.assertIn('page_incomplete', partial['issues'])
        self.assertEqual([p['pdf_page'] for p in partial['pages']], list(range(1, 1002)))
        self.assertEqual(partial['pages'][-1]['status'], 'failed')
        self.assertIsNone(partial['pages'][-1]['native_chars'])
        self.assertEqual(partial['pages'][-1]['review'], ['page_failed'])

    def test_failed_page_and_failed_observation_remain_distinct(self):
        path = self.pdf(make_pdf([TEXT, TEXT, TEXT]))
        original = pypdfium2.PdfDocument.get_page
        def missing_page(document, index, *args, **kwargs):
            if index == 1:
                raise RuntimeError('unavailable page')
            return original(document, index, *args, **kwargs)
        with mock.patch.object(pypdfium2.PdfDocument, 'get_page', missing_page):
            report = inspect_pdf(path)
        self.assertEqual(report['status'], 'partial')
        self.assertIn('page_incomplete', report['issues'])
        self.assertEqual([p['pdf_page'] for p in report['pages']], [1, 2, 3])
        middle = report['pages'][1]
        self.assertEqual(middle['status'], 'failed')
        self.assertEqual(middle['review'], ['page_failed'])
        for key in ('native_chars', 'images', 'paths', 'widgets', 'rotation', 'page_label'):
            self.assertIsNone(middle[key])
        self.assertEqual(report['pages'][2]['native_chars'], 2)
        rotation = pypdfium2.PdfPage.get_rotation
        count = 0
        def fail_second(page):
            nonlocal count
            count += 1
            if count == 2:
                raise RuntimeError('observation unavailable')
            return rotation(page)
        with mock.patch.object(pypdfium2.PdfPage, 'get_rotation', fail_second):
            report = inspect_pdf(path)
        self.assertEqual(report['status'], 'partial')
        self.assertIn('page_incomplete', report['issues'])
        self.assertEqual([p['status'] for p in report['pages']], ['inspected', 'partial', 'inspected'])
        self.assertIsNone(report['pages'][1]['rotation'])
        self.assertEqual(report['pages'][1]['native_chars'], 2)
        self.assertIn('unknown_observation', report['pages'][1]['review'])
        # An absent label is not a failed one, and no physical number is invented for it.
        self.assertEqual([(p['status'], p['page_label']) for p in inspect_pdf(path)['pages']], [('inspected', None)] * 3)
        with mock.patch.object(pypdfium2.PdfDocument, 'get_page_label', side_effect=RuntimeError('label failed')):
            report = inspect_pdf(path)
        self.assertEqual(report['status'], 'partial')
        self.assertEqual([(p['status'], p['page_label']) for p in report['pages']], [('partial', None)] * 3)

    def test_local_input_failures_and_invalid_cli(self):
        self.check_error(self.root / 'missing.pdf', 'input_unavailable')
        self.check_error(self.root, 'input_unavailable')
        self.check_error(self.pdf(b'not a PDF'), 'invalid_pdf')
        self.check_error(Path(__file__).parent / 'fixtures' / 'password.pdf', 'password_required')
        run = self.cli('inspect', '--not-an-option')
        self.assertEqual(run.returncode, 2)
        run = self.cli('inspect', self.pdf(make_pdf([TEXT])), 'PRIVATE_EXTRA.pdf')
        self.assertEqual((run.returncode, run.stdout), (2, ''))
        self.assertIn('unrecognized or invalid arguments', run.stderr)
        self.assertNotIn('PRIVATE_EXTRA', run.stderr)
        retired = self.cli('analyze', self.pdf(make_pdf([TEXT])))
        self.assertEqual((retired.returncode, retired.stdout), (2, ''))

    def test_unexpected_backend_failure(self):
        path = self.pdf(make_pdf([TEXT]))
        with mock.patch.object(pypdfium2.PdfDocument, '__init__', side_effect=RuntimeError('sensitive backend details')), self.assertRaises(InspectionError) as caught:
            inspect_pdf(path)
        self.assertEqual(caught.exception.code, 'inspection_failed')
        self.assertNotIn(str(path), str(caught.exception))
        self.assertNotIn('sensitive backend details', str(caught.exception))

    def test_source_replacement_during_open_cannot_mix_revisions(self):
        path = self.pdf(make_pdf([TEXT]))
        replacement = self.pdf(make_pdf(['']), 'replacement.pdf')
        original = pypdfium2.PdfDocument.__init__
        def replace_then_open(document, *args, **kwargs):
            replacement.replace(path)
            return original(document, *args, **kwargs)
        with mock.patch.object(pypdfium2.PdfDocument, '__init__', replace_then_open):
            try:
                report = inspect_pdf(path)
            except InspectionError as error:
                self.assertEqual(error.code, 'source_changed')
            else:
                # A snapshot of the original bytes is consistent, not a detected change.
                self.assertEqual(report['source_sha256'], hashlib.sha256(make_pdf([TEXT])).hexdigest())
                self.assertEqual(report['pages'][0]['native_chars'], 2)


if __name__ == '__main__':
    unittest.main()
