"""Public conversion and publication against synthetic PDF pages."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import knowflake_convert
from knowflake_convert import InspectionError, inspect_pdf
from PIL import Image, ImageDraw
from rapidocr import RapidOCR
from rapidocr.utils.output import RapidOCROutput
from test_conversion import line, make_pdf, with_annotation
from test_conversion_tables import grid
from test_conversion_visual import scanned_pdf


class ConvertPdfTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'PRIVATE_SOURCE.pdf'
        self.output = self.root / 'reading'
        self.source.write_bytes(make_pdf([line(r'Ma\337: 10 \265m repeat repeat [literal]', 20, 160)]))

    def convert(self, **kwargs):
        convert = getattr(knowflake_convert, 'convert_pdf', None)
        if not callable(convert):
            self.fail('public convert_pdf is missing')
        return convert(self.source, output=self.output, **kwargs)

    def assert_published(self, result):
        report = json.loads((self.output / 'report.json').read_text(encoding='utf-8'))
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        document = (self.output / 'document.md').read_bytes()
        self.assertEqual(result, report)
        self.assertEqual((report['schema_version'], report['kind'], report['status'], report['page_count']),
                         (1, 'pdf_conversion', 'ok', 1))
        self.assertEqual(report['source_sha256'], hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(mapping['original_sha256'], report['source_sha256'])
        self.assertEqual(mapping['coverage']['page_count'], 1)
        self.assertEqual(mapping['coverage']['pages'][0]['pdf_page'], 1)
        text = document.decode('utf-8')
        for value in ('Maß', '10 µm', 'repeat repeat', r'\[literal\]'):
            self.assertIn(value, text)
        self.assertNotIn(str(self.root), json.dumps(report))
        self.assertFalse((self.output / 'images').exists())
        for item in mapping['items']:
            if item['kind'] == 'text':
                start, end = item['byte_range']
                self.assertTrue(document[start:end].decode('utf-8'))
                self.assertEqual(item['locations'], [{'pdf_page': 1}])

    def test_baseline_fixture_is_a_readable_single_page(self):
        report = inspect_pdf(self.source)
        self.assertEqual((report['status'], report['page_count']), ('ok', 1))
        self.assertEqual(report['source_sha256'], hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertFalse(self.output.exists())

    def test_public_success_persists_report_and_utf8_mapping(self):
        self.assertFalse(self.output.exists())
        self.assert_published(self.convert())

    def test_partial_graphic_is_published_as_a_gap(self):
        image = Image.new('RGB', (1200, 360), 'white')
        ImageDraw.Draw(image).rectangle((100, 40, 1100, 320), fill='blue')
        self.source.write_bytes(scanned_pdf(image))
        with (mock.patch.object(RapidOCR, '__init__', return_value=None),
              mock.patch.object(RapidOCR, '__call__', return_value=RapidOCROutput())):
            result = self.convert()
        report = json.loads((self.output / 'report.json').read_text(encoding='utf-8'))
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        document = (self.output / 'document.md').read_text(encoding='utf-8')
        self.assertEqual(result, report)
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(mapping['coverage']['pages'][0]['status'], 'partial')
        self.assertIn('Running header', document)
        self.assertTrue(report['pages'][0]['issues'])
        self.assertFalse((self.output / 'images').exists())
        self.assertNotRegex(document, r'!\[[^]]*\]\(')

    def test_requested_graphic_is_preserved_in_public_output(self):
        image = Image.new('RGB', (1200, 360), 'white')
        ImageDraw.Draw(image).rectangle((100, 40, 1100, 320), fill='blue')
        self.source.write_bytes(scanned_pdf(image, b'q 180 0 0 90 10 60 cm /Im1 Do Q'))
        with (mock.patch.object(RapidOCR, '__init__', return_value=None),
              mock.patch.object(RapidOCR, '__call__', return_value=RapidOCROutput())):
            result = self.convert(images=True)
        report = json.loads((self.output / 'report.json').read_text(encoding='utf-8'))
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        document = (self.output / 'document.md').read_bytes()
        self.assertEqual(result, report)
        self.assertEqual(report['status'], 'ok')
        self.assertEqual(mapping['coverage']['pages'][0]['status'], 'visual_only')
        figure, = [item for item in mapping['items'] if item['kind'] == 'figure']
        self.assertEqual(figure['locations'], [{'pdf_page': 1}])
        self.assertIn(b'images/0001.png', document[slice(*figure['byte_range'])])
        data = (self.output / 'images/0001.png').read_bytes()
        self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
        self.assertEqual(report['assets'][0]['sha256'], hashlib.sha256(data).hexdigest())

    def test_invalid_images_argument_has_no_output(self):
        with self.assertRaises(ValueError):
            self.convert(images='yes')
        self.assertFalse(self.output.exists())

    def test_existing_destinations_are_never_modified(self):
        convert = getattr(knowflake_convert, 'convert_pdf', None)
        if not callable(convert):
            self.fail('public convert_pdf is missing')
        for kind in ('empty_directory', 'populated_directory', 'file', 'symlink', 'dangling_symlink'):
            with self.subTest(kind=kind):
                target = self.root / kind
                if kind in ('empty_directory', 'populated_directory'):
                    target.mkdir()
                    if kind == 'populated_directory':
                        (target / 'keep').write_bytes(b'unchanged')
                elif kind == 'file':
                    target.write_bytes(b'unchanged')
                else:
                    target.symlink_to(self.source if kind == 'symlink' else self.root / 'absent')
                before = target.lstat(), target.readlink() if target.is_symlink() else None
                with self.assertRaises(InspectionError) as caught:
                    convert(self.source, output=target)
                self.assertEqual(caught.exception.code, 'output_unavailable')
                self.assertEqual((target.lstat(), target.readlink() if target.is_symlink() else None), before)
                if kind == 'populated_directory':
                    self.assertEqual((target / 'keep').read_bytes(), b'unchanged')
                if kind == 'file':
                    self.assertEqual(target.read_bytes(), b'unchanged')

    def test_invalid_source_and_attachment_leave_destination_available_for_retry(self):
        original = self.source.read_bytes()
        for data, code in ((b'not a PDF', 'invalid_pdf'),
                           (with_annotation(make_pdf([line('first', 20, 160), line('last', 20, 160)]),
                                            b'FileAttachment'), 'unsupported_input')):
            with self.subTest(code=code):
                self.source.write_bytes(data)
                before = set(self.root.iterdir())
                with self.assertRaises(InspectionError) as caught:
                    self.convert()
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(set(self.root.iterdir()), before)
                self.assertFalse(self.output.exists())
        self.source.write_bytes(original)
        self.assert_published(self.convert())

    def test_excluded_table_publishes_partial_report_without_models(self):
        import csv

        self.source.write_bytes(make_pdf([grid(), grid(variant='missing_parent')]))
        result = self.convert()
        persisted = json.loads((self.output / 'report.json').read_text(encoding='utf-8'))
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertEqual(result, persisted)
        self.assertEqual((persisted['schema_version'], persisted['status']), (1, 'partial'))
        page = persisted['pages'][1]
        self.assertEqual(page['second_pass'], 'not_needed')
        self.assertIn('table_structure_unresolved', page['second_pass_reasons'])
        self.assertNotIn('docling', page['engines'])
        self.assertEqual(mapping['coverage']['pages'][1]['status'], 'partial')
        table, = [item for item in mapping['items'] if item['kind'] == 'table']
        self.assertEqual(table['locations'], [{'pdf_page': 1}])
        self.assertEqual(table['rows'], [{'row': 1, 'locations': [{'pdf_page': 1}]},
                                         {'row': 2, 'locations': [{'pdf_page': 1}]}])
        with (self.output / table['path']).open(encoding='utf-8', newline='') as csv_file:
            self.assertEqual(list(csv.reader(csv_file)), [['Code', 'Value', 'Remark'],
                                                          ['001', '-5', 'cafØ, tea'],
                                                          ['002', '+8', 'say "hi"']])

    def test_failed_required_late_call_does_not_publish(self):
        from docling.document_converter import DocumentConverter

        self.source.write_bytes(make_pdf([
            grid(variant='missing_parent'),
            ' '.join((line('CPU 200 kB', 20, 160), line('Last lower text', 20, 130),
                      line('Right upper', 110, 160), line('Right lower', 110, 130))),
        ]))
        with (mock.patch.dict('os.environ', {'DOCLING_ARTIFACTS_PATH': str(self.root)}),
              mock.patch.object(DocumentConverter, 'initialize_pipeline', return_value=None),
              mock.patch.object(DocumentConverter, 'convert', autospec=True, return_value=None) as review,
              self.assertRaises(InspectionError) as caught):
            self.convert()
        self.assertEqual(caught.exception.code, 'docling_failed')
        self.assertEqual(review.call_count, 1)
        self.assertEqual(review.call_args.kwargs['page_range'], (2, 2))
        self.assertFalse(self.output.exists())

    def test_missing_required_model_late_leaves_no_destination(self):
        self.source.write_bytes(make_pdf([line('First easy page', 20, 160),
                                          grid(variant='missing_parent'),
                                          ' '.join((line('CPU 200 kB', 20, 160),
                                                    line('Last lower text', 20, 130),
                                                    line('Right upper', 110, 160),
                                                    line('Right lower', 110, 130)))]))
        before = set(self.root.iterdir())
        with self.assertRaises(InspectionError) as caught:
            self.convert()
        self.assertEqual(caught.exception.code, 'docling_unavailable')
        self.assertEqual(set(self.root.iterdir()), before)
        self.assertFalse(self.output.exists())
        from docling.backend.docling_parse_backend import DoclingParseDocumentBackend
        from docling.datamodel.base_models import ConversionStatus, InputFormat
        from docling.datamodel.document import ConversionResult, InputDocument
        from docling.document_converter import DocumentConverter
        from docling_core.types.doc.base import Size
        from docling_core.types.doc.document import DoclingDocument

        source = InputDocument(self.source, format=InputFormat.PDF, backend=DoclingParseDocumentBackend)
        opinion = DoclingDocument(name='inconclusive')
        opinion.add_page(page_no=3, size=Size(width=200, height=200))
        response = ConversionResult(input=source, status=ConversionStatus.SUCCESS, document=opinion)
        with (mock.patch.dict('os.environ', {'DOCLING_ARTIFACTS_PATH': str(self.root)}),
              mock.patch.object(DocumentConverter, 'initialize_pipeline', return_value=None),
              mock.patch.object(DocumentConverter, 'convert', autospec=True, return_value=response) as review):
            result = self.convert()
        self.assertIsInstance(result, dict)
        assert isinstance(result, dict)
        self.assertEqual(review.call_count, 1)
        self.assertEqual(review.call_args.kwargs['page_range'], (3, 3))
        persisted = json.loads((self.output / 'report.json').read_text(encoding='utf-8'))
        self.assertEqual(result, persisted)
        self.assertEqual(persisted['status'], 'partial')
        self.assertEqual(persisted['pages'][1]['second_pass'], 'not_needed')
        self.assertEqual(persisted['pages'][2]['second_pass'], 'unresolved')


if __name__ == '__main__':
    unittest.main()
