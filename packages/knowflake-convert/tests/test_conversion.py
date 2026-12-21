"""Digital conversion against hand-positioned, synthetic source pages."""

import dataclasses
import hashlib
import importlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pypdfium2
from knowflake_convert import InspectionError
from test_analysis import positioned_pdf as outlined_pdf
from test_extraction import positioned_pdf as unicode_pdf
from test_inspection import make_pdf

CPU_AVAILABLE = importlib.util.find_spec('liteparse') is not None


def line(text, x, y, size=10):
    return f'BT /F1 {size} Tf {x} {y} Td ({text}) Tj ET'


def digital_pdf():
    # The stream is deliberately NOT in column order: layout, not stream order,
    # establishes left-top -> left-bottom -> right-top -> right-bottom.
    return outlined_pdf([('1 Introduction', None, 0, 165), ('2 Later', None, 1, 155)], [
        ' '.join([line('2 Later', 20, 190), line('1 Introduction', 20, 160, 14),
                  line(r'Ma\337: 10 \265m', 20, 140), line('repeat', 20, 120),
                  line(r'\133literal\135 <tag>', 20, 100)]),
        ' '.join([line('2 Later', 20, 190), line('before heading', 20, 170),
                  line('2 Later', 20, 150, 14), line('left top', 20, 125),
                  line('right top', 110, 125), line('left bottom', 20, 105),
                  line('right bottom', 110, 105), line('repeat', 20, 80)])])


def with_attachment(data):
    """Append an embedded-file name tree, without ever opening the attachment."""
    previous = int(data.rsplit(b'startxref\n', 1)[1].splitlines()[0])
    out = bytearray(data)
    offsets = []
    for number, body in [(1, b'<< /Type /Catalog /Pages 2 0 R /Names << /EmbeddedFiles << /Names [(x) 20 0 R] >> >> >>'),
                         (20, b'<< /Type /Filespec /F (x) /EF << /F 21 0 R >> >>'),
                         (21, b'<< /Type /EmbeddedFile /Length 1 >>\nstream\nx\nendstream')]:
        offsets.append(len(out))
        out.extend(f'{number} 0 obj\n'.encode() + body + b'\nendobj\n')
    xref = len(out)
    out.extend(b'xref\n1 1\n%010d 00000 n \n20 2\n%010d 00000 n \n%010d 00000 n \n' % tuple(offsets))
    out.extend(f'trailer\n<< /Size 22 /Root 1 0 R /Prev {previous} >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return bytes(out)


class DigitalConversionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'input.pdf'
        self.stage = self.root / 'stage'
        self.stage.mkdir()

    def convert(self):
        # An internal staging seam only, not a proposed public API. The builder
        # may change this single adapter if its staging operation has another name.
        self.assertIsNotNone(importlib.util.find_spec('knowflake_convert.conversion'),
                             'digital staging operation is not implemented')
        module = importlib.import_module('knowflake_convert.conversion')
        return module.stage_pdf(self.source, self.stage)

    def outputs(self):
        document = (self.stage / 'document.md').read_bytes()
        mapping = json.loads((self.stage / 'mapping.json').read_text(encoding='utf-8'))
        report = json.loads((self.stage / 'report.json').read_text(encoding='utf-8'))
        return document, mapping, report

    def source_text(self, data):
        with pypdfium2.PdfDocument(data) as doc:
            texts = []
            for page in doc:
                text = page.get_textpage()
                try:
                    texts.append(text.get_text_bounded())
                finally:
                    text.close()
                    page.close()
            return texts

    def assert_occurrence(self, document, mapping, value, page):
        candidates = []
        for item in mapping['items']:
            if item['kind'] != 'text':
                continue
            start, end = item['byte_range']
            self.assertLess(start, end)
            self.assertLessEqual(end, len(document))
            text = document[start:end].decode('utf-8')
            if value in text and any(loc['pdf_page'] == page for loc in item['locations']):
                candidates.append((start, end))
        self.assertTrue(candidates, (value, page))
        return candidates

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_two_pages_persist_occurrences_and_column_order(self):
        data = digital_pdf()
        self.source.write_bytes(data)
        native = self.source_text(data)
        for page, values in enumerate((('1 Introduction', 'Maß: 10 µm', 'repeat', '[literal] <tag>'),
                                       ('before heading', 'left top', 'left bottom', 'right top', 'right bottom', 'repeat')), 1):
            for value in values:
                self.assertIn(value, native[page - 1])
        with mock.patch('socket.create_connection', side_effect=AssertionError('network forbidden')):
            LiteParse = importlib.import_module('liteparse').LiteParse
            batches = list(LiteParse(ocr_enabled=False, quiet=True).parse_batches(data, batch_size=1))
            self.assertEqual([p.page_num for b in batches for p in b.result.pages], [1, 2])
            self.convert()
        document, mapping, report = self.outputs()
        text = document.decode('utf-8')
        self.assertNotIn('\r', text)
        self.assertEqual(mapping['schema_version'], 1)
        self.assertEqual(mapping['capture_scope'], 'full')
        self.assertEqual(mapping['original_sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(mapping['coverage']['page_count'], 2)
        self.assertEqual([p['pdf_page'] for p in mapping['coverage']['pages']], [1, 2])
        self.assertEqual((report['schema_version'], report['kind'], report['page_count']), (1, 'pdf_conversion', 2))
        self.assertEqual(report['source_sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual([p['pdf_page'] for p in report['pages']], [1, 2])
        self.assert_occurrence(document, mapping, 'Maß: 10 µm', 1)
        first = self.assert_occurrence(document, mapping, 'repeat', 1)
        second = self.assert_occurrence(document, mapping, 'repeat', 2)
        self.assertTrue(all(a != b for a in first for b in second))
        self.assertNotIn('[literal] <tag>', text)  # literal markup must not become active
        self.assertIn('literal', text)
        self.assertIn('tag', text)
        # The body preceding the real heading cannot belong to that heading.
        self.assertLess(text.index('before heading'), text.rindex('2 Later'))
        positions = [text.index(s) for s in ('left top', 'left bottom', 'right top', 'right bottom')]
        if positions != sorted(positions):
            self.assertTrue(any(p['status'] in ('partial', 'unknown', 'failed')
                                for p in mapping['coverage']['pages'] if p['pdf_page'] == 2))
            self.assertNotEqual(report['status'], 'ok')

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_supplementary_unicode_byte_slice(self):
        data = unicode_pdf(r'BT /F2 12 Tf 20 140 Td (A\201B) Tj ET')
        self.assertIn('A😀B', self.source_text(data)[0])
        self.source.write_bytes(data)
        self.convert()
        document, mapping, _ = self.outputs()
        self.assert_occurrence(document, mapping, 'A😀B', 1)

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_replacing_path_does_not_mix_source_revisions(self):
        data = digital_pdf()
        self.source.write_bytes(data)
        replacement = self.root / 'replacement.pdf'
        replacement.write_bytes(make_pdf([line('different replacement', 20, 150)]))
        original = pypdfium2.PdfDocument.__init__

        def replace_then_open(document, *args, **kwargs):
            if replacement.exists():
                replacement.replace(self.source)
            return original(document, *args, **kwargs)

        with mock.patch.object(pypdfium2.PdfDocument, '__init__', replace_then_open):
            try:
                self.convert()
            except InspectionError as error:
                self.assertEqual(error.code, 'source_changed')
            else:
                document, mapping, report = self.outputs()
                self.assertEqual(mapping['original_sha256'], hashlib.sha256(data).hexdigest())
                self.assertEqual(report['source_sha256'], hashlib.sha256(data).hexdigest())
                self.assertEqual(report['page_count'], 2)
                self.assertNotIn(b'different replacement', document)
                self.assert_occurrence(document, mapping, 'Maß: 10 µm', 1)

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_attachment_refused_before_external_parser(self):
        LiteParse = importlib.import_module('liteparse').LiteParse
        self.source.write_bytes(with_attachment(digital_pdf()))
        with pypdfium2.PdfDocument(self.source.read_bytes()) as document:
            self.assertEqual(document.count_attachments(), 1)
        with (mock.patch.object(LiteParse, 'parse', side_effect=AssertionError('parser called')),
              mock.patch.object(LiteParse, 'parse_batches', side_effect=AssertionError('parser called')),
              mock.patch('pdfplumber.open', side_effect=AssertionError('parser called')),
              self.assertRaises(InspectionError) as caught):
            self.convert()
        self.assertEqual(caught.exception.code, 'unsupported_input')
        self.assertFalse((self.stage / 'document.md').exists())

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_missing_duplicate_and_capped_parser_pages_are_not_silent(self):
        LiteParse = importlib.import_module('liteparse').LiteParse
        self.source.write_bytes(digital_pdf())
        original = LiteParse.parse_batches
        for fault in ('missing', 'duplicate', 'cap'):
            with self.subTest(fault=fault):
                for path in self.stage.iterdir():
                    path.unlink()
                observed = []
                def damaged(parser, *args, _fault=fault, _observed=observed, **kwargs):
                    _observed.append(True)
                    if _fault == 'cap':
                        capped = LiteParse(ocr_enabled=False, max_pages=1, quiet=True)
                        yield from original(capped, *args, **kwargs)
                        return
                    for batch in original(parser, *args, **kwargs):
                        pages = list(batch.result.pages)
                        if _fault == 'missing':
                            pages = [p for p in pages if p.page_num != 2]
                        elif _fault == 'duplicate':
                            pages = [dataclasses.replace(p, page_num=1) if p.page_num == 2 else p for p in pages]
                        yield dataclasses.replace(batch, result=dataclasses.replace(batch.result, pages=pages))
                with mock.patch.object(LiteParse, 'parse_batches', damaged):
                    try:
                        self.convert()
                    except InspectionError:
                        self.assertTrue(observed, 'fault did not reach LiteParse')
                        continue
                self.assertTrue(observed, 'fault did not reach LiteParse')
                _, mapping, report = self.outputs()
                self.assertNotEqual(report['status'], 'ok')
                self.assertTrue(any(p['status'] in ('partial', 'unknown', 'failed')
                                    for p in mapping['coverage']['pages']))
