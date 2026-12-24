"""Public conversion and publication against synthetic PDF pages."""

import contextlib
import dataclasses
import hashlib
import json
import signal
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

    def convert(self, **kwargs) -> dict:
        convert = getattr(knowflake_convert, 'convert_pdf', None)
        if not callable(convert):
            self.fail('public convert_pdf is missing')
        result = convert(self.source, output=self.output, **kwargs)
        assert isinstance(result, dict)
        return result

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

    @contextlib.contextmanager
    def observed_reviews(self):
        from docling.backend.docling_parse_backend import DoclingParseDocumentBackend
        from docling.datamodel.base_models import ConversionStatus, InputFormat
        from docling.datamodel.document import ConversionResult, InputDocument
        from docling.document_converter import DocumentConverter
        from docling_core.types.doc.base import Size
        from docling_core.types.doc.document import DoclingDocument

        source = InputDocument(self.source, format=InputFormat.PDF, backend=DoclingParseDocumentBackend)

        def inconclusive(_converter, *args, **kwargs):
            first, last = kwargs['page_range']
            opinion = DoclingDocument(name='inconclusive')
            for page in range(first, last + 1):
                opinion.add_page(page_no=page, size=Size(width=200, height=200))
            return ConversionResult(input=source, status=ConversionStatus.SUCCESS, document=opinion)

        with (mock.patch.dict('os.environ', {'DOCLING_ARTIFACTS_PATH': str(self.root)}),
              mock.patch.object(DocumentConverter, 'initialize_pipeline', return_value=None),
              mock.patch.object(DocumentConverter, 'convert', autospec=True, side_effect=inconclusive) as review):
            yield review

    @contextlib.contextmanager
    def transform_first_pass(self, transform):
        from liteparse import LiteParse
        original = LiteParse.parse_batches

        def wrapped(parser, *args, **kwargs):
            for batch in original(parser, *args, **kwargs):
                pages = transform(batch.result.pages)
                yield dataclasses.replace(batch, result=dataclasses.replace(batch.result, pages=pages))

        with mock.patch.object(LiteParse, 'parse_batches', wrapped):
            yield

    def test_long_document_first_pass_covers_last_pages(self):
        self.source.write_bytes(make_pdf([line(f'Page {n:04d} text', 20, 160) for n in range(1, 1002)]))
        with self.observed_reviews() as review:
            report = self.convert()
        self.assertEqual(review.call_count, 0, 'all physical pages should be first-pass accepted')
        self.assertEqual(report['page_count'], 1001)
        document = (self.output / 'document.md').read_bytes()
        for number in (1000, 1001):
            page = report['pages'][number - 1]
            self.assertEqual((page['status'], page['second_pass']), ('text', 'not_needed'))
            self.assertIn('liteparse', page['engines'])
            self.assertTrue(any(f'Page {number:04d} text'.encode() in document[slice(*b['byte_range'])]
                                for b in page['blocks']))

    def test_missing_first_pass_page_is_reviewed_without_liteparse_provenance(self):
        self.source.write_bytes(make_pdf([line('First page', 20, 160), line('Missing page', 20, 160)]))
        with (self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2]),
              self.observed_reviews() as review):
            report = self.convert()
        self.assertEqual(review.call_count, 1)
        self.assertEqual(review.call_args.kwargs['page_range'], (2, 2))
        page = report['pages'][1]
        self.assertIn('page_unaccounted', page['second_pass_reasons'])
        self.assertEqual(page['second_pass'], 'unresolved')
        self.assertNotIn('liteparse', page['engines'])

    def test_document_engines_omit_first_pass_when_no_page_returned(self):
        self.source.write_bytes(make_pdf([line('Only page', 20, 160)]))
        with (self.transform_first_pass(lambda pages: []), self.observed_reviews() as review):
            report = self.convert()
        self.assertEqual(review.call_count, 1)
        self.assertIn('page_unaccounted', report['pages'][0]['second_pass_reasons'])
        self.assertNotIn('liteparse', [engine['name'] for engine in report['engines']])

    def test_line_end_hyphen_first_pass_preserves_text_and_native_ranges(self):
        self.source.write_bytes(make_pdf([line('inter-', 20, 160) + ' ' + line('national', 20, 148)]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            native = next(extraction).text
        self.assertEqual(native, 'inter\x02national')
        with self.observed_reviews() as review:
            report = self.convert()
        self.assertEqual(review.call_count, 0, 'a line-end hyphen does not require review')
        self.assertEqual(report['pages'][0]['second_pass'], 'not_needed')
        document = (self.output / 'document.md').read_bytes()
        self.assertIn(b'inter-\nnational', document)
        self.assertNotIn(b'\x02', document)
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        mapped = b'\n'.join(document[slice(*item['byte_range'])] for item in mapping['items']
                            if item['kind'] == 'text' and item['locations'] == [{'pdf_page': 1}])
        self.assertIn(b'inter-\nnational', mapped)
        blocks = [b for b in report['pages'][0]['blocks'] if b['method'] == 'native']
        spans = [r for b in blocks for r in (b['native_byte_ranges'] or [])]
        self.assertTrue(spans)
        encoded = native.encode('utf-8')
        self.assertEqual(b''.join(encoded[slice(*r)] for r in spans), b'inter\x02national')
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertEqual(next(extraction).text, native)

    def test_line_end_hyphen_in_unresolved_fallback(self):
        self.source.write_bytes(make_pdf([line('inter-', 20, 160) + ' ' + line('national', 20, 148)]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertEqual(next(extraction).text, 'inter\x02national')
        with (self.transform_first_pass(lambda pages: []), self.observed_reviews() as review):
            report = self.convert()
        self.assertEqual(review.call_count, 1)
        self.assertEqual(report['pages'][0]['second_pass'], 'unresolved')
        document = (self.output / 'document.md').read_bytes()
        self.assertIn(b'inter-\nnational', document)
        self.assertNotIn(b'\x02', document)

    def test_line_end_hyphen_in_table_cell(self):
        content = grid().replace(line(r'caf\351, tea', 125, 130, 8),
                                 line('inter-', 125, 135, 8) + ' ' + line('national', 125, 125, 8))
        self.source.write_bytes(make_pdf([content]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertIn('inter\x02national', next(extraction).text)
        with self.observed_reviews() as review:
            report = self.convert()
        self.assertEqual(review.call_count, 0)
        page = report['pages'][0]
        self.assertEqual((page['status'], page['second_pass']), ('partial', 'not_needed'))
        self.assertIn('table_structure_unresolved', page['second_pass_reasons'])  # wrapped cells are unsupported
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertFalse(any(item['kind'] == 'table' for item in mapping['items']))
        self.assertFalse((self.output / 'tables').exists())
        document = (self.output / 'document.md').read_bytes()
        self.assertIn(b'inter-\nnational', document)
        self.assertNotIn(b'\x02', document)

    def test_hyphen_ending_a_table_row_stays_in_its_cell(self):
        import csv

        self.source.write_bytes(make_pdf([grid().replace(line(r'caf\351, tea', 125, 130, 8),
                                                         line('tea-', 125, 130, 8))]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertIn('tea\x02002', next(extraction).text)
        with self.observed_reviews() as review:
            report = self.convert()
        self.assertEqual(review.call_count, 0)
        self.assertEqual(report['pages'][0]['status'], 'text')
        with (self.output / 'tables' / '0001.csv').open(encoding='utf-8', newline='') as table:
            self.assertEqual(list(csv.reader(table))[1:], [['001', '-5', 'tea-'], ['002', '+8', 'say "hi"']])
        self.assertNotIn(b'\x02', (self.output / 'document.md').read_bytes())

    def test_line_end_hyphen_ranges_stay_unknown_when_not_unique(self):
        # Two line-end hyphens in a row; "aligned" also stands alone further down.
        self.source.write_bytes(make_pdf([' '.join((line('A well-', 20, 175), line('known self-', 20, 163),
                                                    line('aligned', 20, 151), line('aligned', 20, 100)))]))
        with self.observed_reviews() as review:
            report = self.convert()
        self.assertEqual(review.call_count, 0)
        document = (self.output / 'document.md').read_bytes()
        blocks = [b for b in report['pages'][0]['blocks'] if b['method'] == 'native']
        self.assertEqual([document[slice(*b['byte_range'])] for b in blocks],
                         [b'A well-\nknown self-\naligned', b'aligned'])
        self.assertEqual([b['native_byte_ranges'] for b in blocks], [None, None])

    def test_line_end_hyphen_joins_only_the_items_it_belongs_to(self):
        joint = ' '.join((line('inter-', 20, 180), line('national 15', 20, 168)))
        listed = ' '.join((line('-', 20, 100), line('national 15', 30, 100), line('-', 20, 88), line('second', 30, 88)))
        wrapped = ' '.join((line('-', 20, 100), line('well inter-', 30, 100), line('national 15', 30, 88),
                            line('-', 20, 76), line('second', 30, 76)))
        numbered = ' '.join((line('1. well inter-', 20, 100), line('national 15', 30, 88), line('2. second', 20, 76)))
        # PDFium ends the page with a literal hyphen; LiteParse still reads the second pair as "international".
        repeated = ' '.join((line('inter-', 20, 180), line('national', 20, 168),
                             line('national', 20, 88), line('inter-', 20, 100)))
        twice = ' '.join((line('inter-', 20, 180), line('national', 20, 168),
                          line('inter-', 20, 100), line('national', 20, 88)))
        cases = {  # content, first list item's block text (None: as parsed), native text, accepted
            'joint of another pair': (repeated, None, 'inter\x02national\r\nnational\r\ninter-', False),
            'two joints of the same words': (twice, None, 'inter\x02national\r\ninter\x02national', True),
            'list item without its first word': (f'{joint} {listed}', '15',
                                                 'inter\x02national 15\r\n- national 15\r\n- second', False),
            'list item without a numbered word': (numbered, 'international 15',
                                                  '1. well inter\x02national 15\r\n2. second', False),
            'list item': (f'{joint} {listed}', None, 'inter\x02national 15\r\n- national 15\r\n- second', True),
            'no-break space': (joint.replace('inter-', r'10\240V inter-'), None,
                               '10\xa0V inter\x02national 15', True),
            'wrapped list item': (wrapped, None, '- well inter\x02national 15\r\n- second', True),
            'wrapped numbered item': (numbered, None, '1. well inter\x02national 15\r\n2. second', True),
        }
        for name, (content, damaged, native, accepted) in cases.items():
            with self.subTest(name):
                self.output = self.root / name
                self.source.write_bytes(make_pdf([content]))
                with knowflake_convert.extract_pdf(self.source) as extraction:
                    self.assertEqual(next(extraction).text, native)

                def damage(pages, text=damaged):
                    blocks = list(pages[0].blocks)
                    if text is not None:
                        first = next(i for i, b in enumerate(blocks) if b.kind == 'list_item')
                        self.assertTrue(blocks[first].text.endswith(' ' + text))
                        blocks[first] = dataclasses.replace(blocks[first], text=text)
                    return [dataclasses.replace(pages[0], blocks=blocks)]

                with self.transform_first_pass(damage), self.observed_reviews() as review:
                    page = self.convert()['pages'][0]
                self.assertEqual((review.call_count, page['second_pass_reasons']),
                                 (0, []) if accepted else (1, ['reading_order_conflict']))
                document = (self.output / 'document.md').read_bytes()
                self.assertIn(b'inter-\nnational', document)
                self.assertNotIn(b'\x02', document)

    def test_line_end_hyphen_inside_one_item_keeps_its_line_break(self):
        encoded, literal = line(r'VAL\002UE', 20, 180), line('VAL-UE', 20, 140)
        cases = {  # content, native text, native blocks, their native ranges
            'only': (encoded, 'VAL\x02UE', [b'VAL-\nUE'], [[[0, 6]]]),
            'beside a literal hyphen': (f'{encoded} {literal}', 'VAL\x02UE\r\nVAL-UE',
                                        [b'VAL-\nUE', b'VAL-UE'], [None, None]),
        }
        for name, (content, native, expected, ranges) in cases.items():
            with self.subTest(name):
                self.output = self.root / name
                self.source.write_bytes(make_pdf([content]))
                with knowflake_convert.extract_pdf(self.source) as extraction:
                    self.assertEqual(next(extraction).text, native)
                with self.observed_reviews() as review:
                    report = self.convert()
                self.assertEqual(review.call_count, 0)
                document = (self.output / 'document.md').read_bytes()
                blocks = [b for b in report['pages'][0]['blocks'] if b['method'] == 'native']
                self.assertEqual([document[slice(*b['byte_range'])] for b in blocks], expected)
                self.assertEqual([b['native_byte_ranges'] for b in blocks], ranges)

    def test_item_without_one_native_place_is_reviewed_not_flattened(self):
        # The parser gives both items the same box, so neither can be told from the other.
        self.source.write_bytes(make_pdf([line(r'VAL\002UE', 20, 180) + ' ' + line('VAL-UE', 20, 140)]))

        def displace(pages):
            first, second = pages[0].text_items
            return [dataclasses.replace(pages[0], text_items=[first, dataclasses.replace(second, y=first.y)])]

        with self.transform_first_pass(displace), self.observed_reviews() as review:
            report = self.convert()
        self.assertEqual(review.call_count, 1)
        self.assertEqual(report['pages'][0]['second_pass_reasons'], ['reading_order_conflict'])
        self.assertIn(b'VAL-\nUE\nVAL-UE', (self.output / 'document.md').read_bytes())

    def test_line_end_hyphen_on_a_page_of_equal_cells_is_checked_promptly(self):
        # The timer interrupts a lookup whose cost grows with items times occurrences times spans.
        cells = [line('1', 5 + 3.8 * x, 184 - 3 * y, 1.5) for y in range(60) for x in range(50)]
        self.source.write_bytes(make_pdf([' '.join([line('inter-', 5, 194, 4), line('national', 5, 189, 4), *cells])]))
        previous = signal.signal(signal.SIGALRM, signal.default_int_handler)
        self.addCleanup(signal.signal, signal.SIGALRM, previous)
        self.addCleanup(signal.alarm, 0)
        signal.alarm(20)
        try:
            report = self.convert()
        except KeyboardInterrupt:
            self.fail('the page was not converted within 20 s')
        page = report['pages'][0]
        self.assertEqual((page['second_pass'], page['second_pass_reasons']),
                         ('not_needed', ['table_structure_unresolved']))
        document = (self.output / 'document.md').read_bytes()
        native, = [document[slice(*b['byte_range'])] for b in page['blocks'] if b['method'] == 'native']
        self.assertEqual(b''.join(native.split()), b'inter-national' + b'1' * len(cells))

    def test_textless_rule_and_figure_do_not_trigger_review(self):
        drawings = {'rule': '20 110 m 180 110 l S',
                    'figure': '20 30 100 60 re S 20 30 m 120 90 l S'}
        for kind, drawing in drawings.items():
            with self.subTest(kind=kind):
                self.output = self.root / kind
                self.source.write_bytes(make_pdf([' '.join((line('First paragraph', 20, 175),
                                                            line('Second paragraph', 20, 145), drawing))]))

                def add_drawing(pages, drawing_kind=kind):
                    result = []
                    for page in pages:
                        block = dataclasses.replace(page.blocks[0], kind=drawing_kind, text='', text_item_indices=[])
                        result.append(dataclasses.replace(page, blocks=[*page.blocks, block]))
                    return result

                with (self.transform_first_pass(add_drawing), self.observed_reviews() as review):
                    report = self.convert(images=True)
                self.assertEqual(review.call_count, 0, 'textless drawing must not force a review')
                self.assertEqual(report['pages'][0]['second_pass'], 'not_needed')
                document = (self.output / 'document.md').read_text(encoding='utf-8')
                self.assertIn('First paragraph', document)
                self.assertIn('Second paragraph', document)
                if kind == 'figure':
                    mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                    self.assertFalse(any(item['kind'] == 'figure' for item in mapping['items']))

    def test_lost_text_item_still_requires_review(self):
        self.source.write_bytes(make_pdf([line('First paragraph', 20, 175) + ' ' +
                                          line('Second paragraph', 20, 145)]))

        def damage(pages):
            result = []
            for page in pages:
                block = dataclasses.replace(page.blocks[0], text_item_indices=page.blocks[0].text_item_indices[:-1])
                result.append(dataclasses.replace(page, blocks=[block, *page.blocks[1:]]))
            return result

        with (self.transform_first_pass(damage), self.observed_reviews() as review):
            report = self.convert()
        self.assertEqual(review.call_count, 1)
        self.assertIn('page_unaccounted', report['pages'][0]['second_pass_reasons'])
        self.assertEqual(report['pages'][0]['second_pass'], 'unresolved')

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

        from docling.document_converter import DocumentConverter

        self.source.write_bytes(make_pdf([grid(), grid(variant='missing_parent')]))
        with mock.patch.object(DocumentConverter, 'convert', side_effect=AssertionError('unexpected review')) as review:
            result = self.convert()
        self.assertEqual(review.call_count, 0)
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
