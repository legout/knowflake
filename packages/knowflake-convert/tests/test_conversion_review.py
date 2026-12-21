"""Selective second opinions on hand-positioned digital pages."""

import contextlib
import dataclasses
import importlib
import importlib.util
import inspect
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from knowflake_convert import InspectionError
from test_conversion import line, make_pdf

CPU_AVAILABLE = importlib.util.find_spec('liteparse') is not None


@unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
class SelectiveReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'input.pdf'
        self.stage = self.root / 'stage'
        self.stage.mkdir()
        self.models = self.root / 'models'
        self.models.mkdir()
        self.source.write_bytes(make_pdf([
            line('Easy first page 10 V', 20, 160),
            line('Easy second page 20 V', 20, 160),
            ' '.join((line('Late native value 150 kB', 20, 160),
                      line('Native lower text', 20, 130))),
            line('Easy intervening page 30 V', 20, 160),
            ' '.join((line('CPU 200 kB', 20, 160),
                      line('Last lower text', 20, 130),
                      line('Right upper', 110, 160), line('Right lower', 110, 130))),
        ]))

    @contextlib.contextmanager
    def offline(self):
        with (mock.patch('socket.getaddrinfo', side_effect=AssertionError('DNS forbidden')) as resolve,
              mock.patch('socket.socket.connect', side_effect=AssertionError('network forbidden')) as connect):
            yield
            self.assertFalse(resolve.called or connect.called, 'network was attempted')

    def without_first_pass_pages(self, *missing):
        LiteParse = importlib.import_module('liteparse').LiteParse
        original = LiteParse.parse_batches

        def damaged(parser, *args, **kwargs):
            for batch in original(parser, *args, **kwargs):
                pages = [page for page in batch.result.pages if page.page_num not in missing]
                yield dataclasses.replace(batch, result=dataclasses.replace(batch.result, pages=pages))

        return mock.patch.object(LiteParse, 'parse_batches', damaged)

    def test_missing_late_first_pass_page_requires_local_docling(self):
        # A real native page exists, but the selected first-pass engine omits it.
        stage_pdf = importlib.import_module('knowflake_convert.conversion').stage_pdf

        with (self.without_first_pass_pages(3), self.offline(),
              self.assertRaises(InspectionError) as caught):
            stage_pdf(self.source, self.stage)
        self.assertEqual(caught.exception.code, 'docling_unavailable')
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_incompatible_column_orders_require_local_docling(self):
        LiteParse = importlib.import_module('liteparse').LiteParse
        parser = LiteParse(ocr_enabled=False, quiet=True, extract_blocks=True, normalize_punctuation=False,
                           keep_headers_footers=True, preserve_very_small_text=True)
        batches = list(parser.parse_batches(self.source.read_bytes(), batch_size=16))
        page = next(page for batch in batches for page in batch.result.pages if page.page_num == 5)
        items = {item.text: item for item in page.text_items}
        self.assertLess(items['CPU 200 kB'].x, items['Right upper'].x)
        self.assertLess(items['CPU 200 kB'].y, items['Last lower text'].y)
        self.assertLess(items['Right upper'].y, items['Right lower'].y)
        structure = ' '.join(block.text for block in page.blocks)
        self.assertLess(structure.index('Right upper'), structure.index('Last lower text'))

        stage_pdf = importlib.import_module('knowflake_convert.conversion').stage_pdf
        with (self.offline(), self.assertRaises(InspectionError) as caught):
            stage_pdf(self.source, self.stage)
        self.assertEqual(caught.exception.code, 'docling_unavailable')
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_empty_local_models_are_irrelevant_on_easy_pages(self):
        from docling.document_converter import DocumentConverter

        stage_pdf = importlib.import_module('knowflake_convert.conversion').stage_pdf

        self.source.write_bytes(make_pdf([
            line('An easy single column page', 20, 160),
            ' '.join((line('left upper', 20, 160), line('right upper', 110, 160))),
        ]))
        with (mock.patch.object(DocumentConverter, '__init__', side_effect=AssertionError('Docling loaded')),
              self.offline()):
            stage_pdf(self.source, self.stage, artifacts_path=self.models)
        report = json.loads((self.stage / 'report.json').read_text(encoding='utf-8'))
        self.assertEqual([p['second_pass'] for p in report['pages']], ['not_needed', 'not_needed'])
        self.assertTrue(all('docling' not in p['engines'] for p in report['pages']))

    def test_missing_models_after_late_dispute_is_fatal(self):
        stage_pdf = importlib.import_module('knowflake_convert.conversion').stage_pdf

        with (self.without_first_pass_pages(3), self.offline(),
              self.assertRaises(InspectionError) as caught):
            stage_pdf(self.source, self.stage, artifacts_path=self.models)
        self.assertEqual(caught.exception.code, 'docling_unavailable')
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_failed_required_docling_call_is_not_an_unavailable_model(self):
        from docling.document_converter import DocumentConverter

        stage_pdf = importlib.import_module('knowflake_convert.conversion').stage_pdf
        with (self.without_first_pass_pages(3),
              mock.patch.object(DocumentConverter, 'initialize_pipeline', return_value=None),
              mock.patch.object(DocumentConverter, 'convert', side_effect=RuntimeError('engine failed')) as convert,
              self.offline(),
              self.assertRaises(InspectionError) as caught):
            stage_pdf(self.source, self.stage, artifacts_path=self.models)
        self.assertTrue(convert.called, 'required Docling call was not reached')
        self.assertEqual(caught.exception.code, 'docling_failed')
        self.assertEqual(list(self.stage.iterdir()), [])

    def test_inconclusive_review_is_selective_reused_and_preserves_native_evidence(self):
        from docling.backend.docling_parse_backend import DoclingParseDocumentBackend
        from docling.datamodel.base_models import ConversionStatus, InputFormat
        from docling.datamodel.document import ConversionResult, InputDocument
        from docling.document_converter import DocumentConverter
        from docling_core.types.doc.base import Size
        from docling_core.types.doc.document import DoclingDocument

        stage_pdf = importlib.import_module('knowflake_convert.conversion').stage_pdf
        input_document = InputDocument(self.source, format=InputFormat.PDF, backend=DoclingParseDocumentBackend)
        self.assertTrue(input_document.valid)
        signature = inspect.signature(DocumentConverter.convert)
        calls = []

        def inconclusive(converter, *args, **kwargs):
            parameters = signature.bind(converter, *args, **kwargs)
            parameters.apply_defaults()
            start, end = parameters.arguments['page_range']
            if (start, end) not in ((3, 3), (5, 5)):
                raise AssertionError('Docling received an unaffected page')
            options = converter.format_to_options[InputFormat.PDF].pipeline_options
            calls.append((converter, (start, end), options))
            document = DoclingDocument(name='inconclusive')
            for page in range(start, end + 1):
                document.add_page(page_no=page, size=Size(width=200, height=200))
            return ConversionResult(input=input_document, status=ConversionStatus.SUCCESS, document=document)

        with (self.without_first_pass_pages(3),
              mock.patch.object(DocumentConverter, 'initialize_pipeline', return_value=None),
              mock.patch.object(DocumentConverter, 'convert', autospec=True, side_effect=inconclusive),
              self.offline()):
            stage_pdf(self.source, self.stage, artifacts_path=self.models)

        self.assertEqual([call[1] for call in calls], [(3, 3), (5, 5)])
        self.assertIs(calls[0][0], calls[1][0], 'the loaded engine must be reused')
        for _, _, options in calls:
            self.assertEqual(Path(options.artifacts_path), self.models)
            self.assertFalse(options.do_ocr)
            self.assertFalse(options.enable_remote_services)
            self.assertEqual(str(options.accelerator_options.device).lower().split('.')[-1], 'cpu')
            self.assertFalse(options.do_picture_description)
            self.assertFalse(options.do_chart_extraction)
            self.assertFalse(options.do_code_enrichment)
            self.assertFalse(options.do_formula_enrichment)

        document = (self.stage / 'document.md').read_bytes()
        mapping = json.loads((self.stage / 'mapping.json').read_text(encoding='utf-8'))
        report = json.loads((self.stage / 'report.json').read_text(encoding='utf-8'))
        self.assertEqual(report['status'], 'partial')
        self.assertIn('docling', [engine['name'] for engine in report['engines']])
        for number, reason, value in ((3, 'page_unaccounted', 'Late native value 150 kB'),
                                      (5, 'reading_order_conflict', 'CPU 200 kB')):
            with self.subTest(page=number):
                page = report['pages'][number - 1]
                coverage = mapping['coverage']['pages'][number - 1]
                self.assertEqual(page['pdf_page'], number)
                self.assertIn(reason, page['second_pass_reasons'])
                self.assertEqual(page['second_pass'], 'unresolved')
                self.assertIn('docling', page['engines'])
                self.assertIn('pdfium', page['engines'])
                self.assertEqual(coverage['status'], 'partial')
                notices = [block for block in page['blocks']
                           if block['method'] == 'generated' and block['kind'] == 'notice']
                self.assertTrue(notices)
                self.assertTrue(any(document[b['byte_range'][0]:b['byte_range'][1]].decode('utf-8').strip()
                                    for b in notices))
                self.assertTrue(any(value in document[item['byte_range'][0]:item['byte_range'][1]].decode('utf-8')
                                    and any(loc['pdf_page'] == number for loc in item['locations'])
                                    for item in mapping['items'] if item['kind'] == 'text'))
                native = [block for block in page['blocks'] if block['method'] == 'native'
                          and value in document[block['byte_range'][0]:block['byte_range'][1]].decode('utf-8')]
                self.assertTrue(native)
                for block in native:
                    self.assertIn('box', block)
                    self.assertIn('native_byte_ranges', block)
                    if block['box'] is not None:
                        x0, y0, x1, y1 = block['box']
                        self.assertTrue(0 <= x0 < x1 <= 200 and 0 <= y0 < y1 <= 200)
        self.assertEqual([report['pages'][i]['second_pass'] for i in (0, 1, 3)], ['not_needed'] * 3)
