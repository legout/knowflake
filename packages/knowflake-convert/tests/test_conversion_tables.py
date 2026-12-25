"""Physical table evidence in synthetic digital PDFs (Spec 0006 C3–C5)."""

import csv
import gc
import hashlib
import importlib
import importlib.util
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pypdfium2
from test_conversion import line, make_pdf, outlined_pdf

CPU_AVAILABLE = importlib.util.find_spec('liteparse') is not None
ROWS = [['Code', 'Value', 'Remark'], ['001', '-5', 'cafØ, tea'], ['002', '+8', 'say "hi"']]


def grid(*, ruled=True, variant=None):
    cells = [row[:] for row in ROWS]
    if variant == 'missing_parent':
        cells[0] = ['', 'Min', 'Max']
    elif variant in ('headerless', 'headerless_dash'):
        cells[0] = ['000', '-' if variant == 'headerless_dash' else '-7', 'first record']
    elif variant == 'fused_key':
        cells[1][0], cells[2][0] = '', ''
    elif variant == 'clipped_number':
        cells[1][1] = '12345'
    out = []
    if ruled:
        for y in (170, 145, 120, 95):
            left = 70 if variant == 'fused_key' and y == 120 else 15
            out.append(f'{left} {y} m 190 {y} l S')
        out.extend(f'{x} 95 m {x} 170 l S' for x in (15, 70, 120, 190))
    for row, y in zip(cells, (155, 130, 105), strict=True):
        for value, x in zip(row, (20, 75, 125), strict=True):
            if value:
                if variant == 'clipped_number' and value == '12345':
                    x = 110
                text = line(value.replace('Ø', r'\351'), x, y, 8)
                if variant == 'clipped_number' and value == '12345':
                    text = f'q 109 126 11 14 re W n {text} Q'
                out.append(text)
    if variant == 'fused_key':
        out.append(line('001', 20, 117, 8))
    if variant == 'missing_parent':
        out.append(line('Limits', 76, 182, 8))
    return ' '.join(out)


def drawn_grids_pdf(pages):
    """``pages`` pages with a 2x2 grid each: the texts in the content stream, the rules in a form. Pages have their
    own of both, except that the first and the last two inherit one form and the last two share one content stream.
    ``/Contents`` is an array on even pages and the stream itself on odd ones."""
    def text(code):
        return '/Rules Do ' + ' '.join(line(value, x, y, 8) for value, x, y in (('Code', 20, 155), ('Value', 75, 155),
                                                                                (code, 20, 130), ('5', 75, 130)))

    data = make_pdf([text('shared' if i >= pages - 2 else f'{i:03}') for i in range(pages)])
    rules = b' '.join([b'15 %d m 120 %d l S' % (y, y) for y in (170, 145, 120)]
                      + [b'%d 120 m %d 170 l S' % (x, x) for x in (15, 70, 120)])
    form = (b'<< /Type /XObject /Subtype /Form /BBox [0 0 200 200] /Length %d >>\nstream\n' % len(rules)
            + rules + b'\nendstream')
    first = 5 + 2 * pages  # make_pdf numbers page i's content 5 + 2i and its page object 6 + 2i
    resources = b' /Resources << /Font << /F1 3 0 R >> /XObject << /Rules %d 0 R >> >>'
    objects = {2: b'<< /Type /Pages /Count %d /Kids [' % pages
                  + b' '.join(b'%d 0 R' % (6 + 2 * i) for i in range(pages)) + b']' + resources % first + b' >>'}
    for i in range(pages):
        inherits = i == 0 or i >= pages - 2
        content = 5 + 2 * min(i, pages - 2)
        objects[first + i] = form
        objects[6 + 2 * i] = (b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Contents '
                              + (b'%d 0 R' if i % 2 else b'[%d 0 R]') % content
                              + (b'' if inherits else resources % (first + i)) + b' >>')
    out, previous = bytearray(data), int(data.rsplit(b'startxref\n', 1)[1].splitlines()[0])
    entries = []
    for number, body in objects.items():
        entries.append(b'%d 1\n%010d 00000 n \n' % (number, len(out)))
        out += b'%d 0 obj\n' % number + body + b'\nendobj\n'
    start = len(out)
    out += b'xref\n' + b''.join(entries)
    out += b'trailer\n<< /Size %d /Root 1 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n' % (first + pages, previous, start)
    return bytes(out)


@unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
class TableConversionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'input.pdf'
        self.stage = self.root / 'stage'
        self.stage.mkdir()
        self.models = self.root / 'models'
        self.models.mkdir()

    def write_source(self, content):
        self.source.write_bytes(make_pdf([line('Easy page', 20, 160), content]))

    def stage_with_opinion(self, *, table=False, text_items=()):
        from docling.backend.docling_parse_backend import DoclingParseDocumentBackend
        from docling.datamodel.base_models import ConversionStatus, InputFormat
        from docling.datamodel.document import ConversionResult, InputDocument
        from docling.document_converter import DocumentConverter
        from docling_core.types.doc.base import BoundingBox, CoordOrigin, Size
        from docling_core.types.doc.common.reference import ProvenanceItem
        from docling_core.types.doc.document import DoclingDocument
        from docling_core.types.doc.items.table.table_data import TableCell, TableData
        from knowflake_convert.conversion import stage_pdf

        source = InputDocument(self.source, format=InputFormat.PDF, backend=DoclingParseDocumentBackend)
        self.assertTrue(source.valid)
        opinion = DoclingDocument(name='inconclusive')
        opinion.add_page(page_no=2, size=Size(width=200, height=200))
        if table:
            cells = []
            for row, (bottom, top) in enumerate(((145, 170), (120, 145), (95, 120))):
                for col, (left, right) in enumerate(((15, 70), (70, 120), (120, 190))):
                    cells.append(TableCell(text=ROWS[row][col], column_header=row == 0,
                                           start_row_offset_idx=row, end_row_offset_idx=row + 1,
                                           start_col_offset_idx=col, end_col_offset_idx=col + 1,
                                           bbox=BoundingBox(l=left, b=bottom, r=right, t=top,
                                                            coord_origin=CoordOrigin.BOTTOMLEFT)))
            opinion.add_table(data=TableData(num_rows=3, num_cols=3, table_cells=cells),
                              prov=ProvenanceItem(page_no=2, charspan=(0, 0),
                                                  bbox=BoundingBox(l=15, b=95, r=190, t=170,
                                                                   coord_origin=CoordOrigin.BOTTOMLEFT)))
        if text_items:
            from docling_core.types.doc.labels import DocItemLabel
            for value, (left, bottom, right, top) in text_items:
                opinion.add_text(label=DocItemLabel.TEXT, text=value, prov=ProvenanceItem(
                    page_no=2, charspan=(0, len(value)),
                    bbox=BoundingBox(l=left, b=bottom, r=right, t=top,
                                     coord_origin=CoordOrigin.BOTTOMLEFT)))
        result = ConversionResult(input=source, status=ConversionStatus.SUCCESS, document=opinion)
        with (mock.patch.object(DocumentConverter, 'initialize_pipeline', return_value=None),
              mock.patch.object(DocumentConverter, 'convert', autospec=True, return_value=result) as convert,
              mock.patch('socket.getaddrinfo', side_effect=AssertionError('DNS forbidden')),
              mock.patch('socket.socket.connect', side_effect=AssertionError('network forbidden'))):
            stage_pdf(self.source, self.stage, artifacts_path=self.models)
        return convert

    def outputs(self):
        document = (self.stage / 'document.md').read_bytes()
        mapping = json.loads((self.stage / 'mapping.json').read_text(encoding='utf-8'))
        report = json.loads((self.stage / 'report.json').read_text(encoding='utf-8'))
        return document, mapping, report

    def assert_source_grid(self):
        # Fixed authored cells and independent PDFium boxes, not another parser's table.
        with pypdfium2.PdfDocument(self.source) as pdf:
            page = pdf[1]
            text = page.get_textpage()
            for row, (bottom, top) in zip(ROWS, ((145, 170), (120, 145), (95, 120)), strict=True):
                for expected, (left, right) in zip(row, ((15, 70), (70, 120), (120, 190)), strict=True):
                    self.assertEqual(text.get_text_bounded(left, bottom, right, top).strip(), expected)
            text.close()
            page.close()

    def assert_exported_table(self):
        document, mapping, report = self.outputs()
        path = 'tables/0001.csv'
        self.assertTrue((self.stage / path).is_file(), 'supported table must produce a CSV asset')
        data = (self.stage / path).read_bytes()
        self.assertEqual(list(csv.reader(io.StringIO(data.decode('utf-8'), newline=''))), ROWS)
        table, = [item for item in mapping['items'] if item['kind'] == 'table']
        self.assertEqual(table['path'], path)
        self.assertEqual(table['locations'], [{'pdf_page': 2}])
        self.assertEqual(table['rows'], [{'row': 1, 'locations': [{'pdf_page': 2}]},
                                         {'row': 2, 'locations': [{'pdf_page': 2}]}])
        asset, = [asset for asset in report['assets'] if asset['path'] == path]
        self.assertEqual(asset['sha256'], hashlib.sha256(data).hexdigest())
        self.assertIn(asset['type'], ('table', 'csv'))
        markdown = document.decode('utf-8')
        lines = [line.strip() for line in markdown.splitlines() if line.strip().startswith('|')]
        self.assertGreaterEqual(len(lines), 4)
        for expected, actual in zip(ROWS, [lines[0], lines[2], lines[3]], strict=True):
            self.assertEqual([cell.strip() for cell in actual.strip('|').split('|')], expected)
        for table_line in (lines[0], lines[2], lines[3]):
            matched = [item for item in mapping['items'] if item['kind'] == 'text'
                       and table_line in document[slice(*item['byte_range'])].decode('utf-8')]
            self.assertTrue(any(item['locations'] == [{'pdf_page': 2}] for item in matched))

    def test_headed_grid_has_exact_cells_csv_locations_and_ranges(self):
        self.write_source(grid())
        self.assert_source_grid()
        convert = self.stage_with_opinion(table=True)
        self.assertEqual(convert.call_count, 0)
        self.assert_exported_table()

    def test_bookmarked_grid_retains_heading_and_table(self):
        content = ' '.join([line('Inventory', 20, 185, 12), grid(), line('End inventory', 20, 75)])
        self.source.write_bytes(outlined_pdf([('Inventory', None, 1, 185)],
                                             [line('Easy page', 20, 160), content]))
        self.assert_source_grid()
        self.stage_with_opinion(table=True)
        self.assert_exported_table()
        document, _, _ = self.outputs()
        self.assertIn(b'# Inventory', document)
        self.assertIn(b'End inventory', document)

    def test_borderless_supported_cells_are_not_rejected_for_lack_of_grid(self):
        self.write_source(grid(ruled=False))
        self.assert_source_grid()
        self.stage_with_opinion(table=True)
        self.assert_exported_table()

    def test_borderless_liteparse_simple_header_needs_no_review(self):
        self.check_liteparse_simple_header(ruled=False)

    def test_ruled_liteparse_simple_header_needs_no_review(self):
        self.check_liteparse_simple_header(ruled=True)

    def check_liteparse_simple_header(self, *, ruled):
        LiteParse = importlib.import_module('liteparse').LiteParse
        lines = []
        for row, y in zip(ROWS, (155, 143, 131), strict=True):
            for value, x in zip(row, (20, 75, 125), strict=True):
                item = line(value.replace('Ø', r'\351'), x, y, 8)
                lines.append(item.replace('/F1', '/F2') if y == 155 else item)
        if ruled:
            lines.extend(f'15 {y} m 190 {y} l S' for y in (170, 151, 139, 125))
            lines.extend(f'{x} 125 m {x} 170 l S' for x in (15, 70, 120, 190))
        data = make_pdf([line('Easy page', 20, 160), ' '.join(lines)])
        previous = int(data.rsplit(b'startxref\n', 1)[1].splitlines()[0])
        match = re.search(rb'8 0 obj\n(.*?)\nendobj', data, re.DOTALL)
        self.assertIsNotNone(match)
        assert match is not None
        page = match.group(1).replace(b'/F1 3 0 R', b'/F1 3 0 R /F2 20 0 R')
        out = bytearray(data)
        offsets = []
        for number, body in ((8, page), (20, b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>')):
            offsets.append(len(out))
            out.extend(f'{number} 0 obj\n'.encode() + body + b'\nendobj\n')
        xref = len(out)
        out.extend(b'xref\n8 1\n%010d 00000 n \n20 1\n%010d 00000 n \n' % tuple(offsets))
        out.extend(f'trailer\n<< /Size 21 /Root 1 0 R /Prev {previous} >>\nstartxref\n{xref}\n%%EOF\n'.encode())
        self.source.write_bytes(out)
        with pypdfium2.PdfDocument(self.source) as pdf:
            text = pdf[1].get_textpage()
            for row, (bottom, top) in zip(ROWS, ((152, 166), (140, 152), (128, 140)), strict=True):
                for expected, (left, right) in zip(row, ((15, 70), (70, 120), (120, 190)), strict=True):
                    self.assertEqual(text.get_text_bounded(left, bottom, right, top).strip(), expected)
        parser = LiteParse(ocr_enabled=False, quiet=True, extract_blocks=True, normalize_punctuation=False,
                           keep_headers_footers=True, preserve_very_small_text=True)
        batches = list(parser.parse_batches(bytes(out), batch_size=16))
        page = next(page for batch in batches for page in batch.result.pages if page.page_num == 2)
        table, = [block for block in page.blocks if block.kind == 'table']
        self.assertEqual([cell.text for cell in table.header], ROWS[0])
        self.assertEqual([[cell.text for cell in row] for row in table.rows], ROWS[1:])
        if ruled:
            import pdfplumber
            with pdfplumber.open(self.source) as pdf:
                self.assertEqual(pdf.pages[1].extract_table(), ROWS)
        convert = self.stage_with_opinion()
        self.assertEqual(convert.call_count, 0, 'a supported explicit header needs no review')
        self.assert_exported_table()

    def test_ruled_lookup_keeps_decoded_content_of_few_pages_only(self):
        from knowflake_convert.tables import RuledTables
        from pdfminer.pdftypes import PDFStream

        def decoded():
            gc.collect()
            return sum(isinstance(o, PDFStream) and o.data is not None for o in gc.get_objects())

        pages, before = 40, decoded()
        ruled = RuledTables(drawn_grids_pdf(pages))
        self.addCleanup(ruled.close)
        kept = []
        for i in range(pages):
            (cells, texts, box), = ruled.candidates(i, [0, 0, 200, 200])
            self.assertEqual(texts, [['Code', 'Value'], ['shared' if i >= pages - 2 else f'{i:03}', '5']])
            self.assertEqual(cells, [[[15, 145, 70, 170], [70, 145, 120, 170]],
                                     [[15, 120, 70, 145], [70, 120, 120, 145]]])
            self.assertEqual(box, [15, 120, 120, 170])
            kept.append(decoded() - before)
        self.assertLessEqual(max(kept), 4, 'at most the two streams each of two pages, however many were read')

    def test_drawing_rules_alone_are_not_a_table(self):
        from knowflake_convert.conversion import stage_pdf
        drawing = ' '.join([line('Circuit diagram', 20, 180),
                            '15 95 175 75 re S 70 95 m 70 170 l S 15 145 m 190 145 l S'])
        self.write_source(drawing)
        stage_pdf(self.source, self.stage, artifacts_path=self.models)
        _, mapping, report = self.outputs()
        self.assertFalse([item for item in mapping['items'] if item['kind'] == 'table'])
        self.assertFalse(list(self.stage.glob('tables/*.csv')))
        self.assertFalse([asset for asset in report['assets'] if asset['path'].endswith('.csv')])

    def test_disputed_structure_skips_review_and_has_no_row_claims(self):
        self.stage = self.root / 'baseline'
        self.stage.mkdir()
        self.write_source(grid())
        self.stage_with_opinion(table=True)
        _, _, baseline = self.outputs()
        baseline_reasons = set(baseline['pages'][1]['second_pass_reasons'])
        for variant in ('missing_parent', 'clipped_number', 'fused_key'):
            with self.subTest(variant=variant):
                self.stage = self.root / variant
                self.stage.mkdir()
                self.write_source(grid(variant=variant))
                convert = self.stage_with_opinion()
                self.assertEqual(convert.call_count, 0, 'a structural dispute excludes Docling')
                document, mapping, report = self.outputs()
                self.assertEqual(report['status'], 'partial')
                self.assertEqual(report['pages'][1]['second_pass'], 'not_needed')
                self.assertNotIn('docling', report['pages'][1]['engines'])
                reasons = set(report['pages'][1]['second_pass_reasons'])
                self.assertIn('table_structure_unresolved', reasons)
                self.assertTrue(reasons - baseline_reasons,
                                'the structural dispute must add a trigger beyond the clear grid')
                self.assertEqual(mapping['coverage']['pages'][1]['status'], 'partial')
                self.assertTrue(any(block['method'] == 'generated' and block['kind'] == 'notice'
                                    and document[slice(*block['byte_range'])].strip()
                                    for block in report['pages'][1]['blocks']))
                self.assertIn(b'001', document)
                self.assertIn(b'+8', document)
                self.assertFalse([item for item in mapping['items'] if item['kind'] == 'table'])
                self.assertFalse(list(self.stage.glob('tables/*.csv')))
                self.assertFalse([asset for asset in report['assets'] if asset['path'].endswith('.csv')])
                self.assertNotIn(b'| ---', document)

    def test_body_crossing_grid_boundary_excludes_review(self):
        self.write_source(grid() + ' ' + line('Crossing text', 5, 135, 8))
        convert = self.stage_with_opinion()
        document, mapping, report = self.outputs()
        page = report['pages'][1]
        self.assertIn('table_structure_unresolved', page['second_pass_reasons'])
        self.assertIn(b'Crossing text', document)
        self.assertEqual(mapping['coverage']['pages'][1]['status'], 'partial')
        self.assertFalse(any(item['kind'] == 'table' for item in mapping['items']))
        self.assertEqual(convert.call_count, 0)
        self.assertEqual(page['second_pass'], 'not_needed')

    def test_text_only_opinion_cannot_resolve_missing_parent(self):
        self.write_source(grid(variant='missing_parent'))
        opinion = [('001', (18, 127, 69, 142)), ('002', (18, 102, 69, 117)),
                   ('Limits', (74, 179, 119, 194)), ('Min', (73, 152, 119, 167)),
                   ('-5', (73, 127, 119, 142)), ('+8', (73, 102, 119, 117)),
                   ('Max', (123, 152, 189, 167)), ('cafØ, tea', (123, 127, 189, 142)),
                   ('say "hi"', (123, 102, 189, 117))]
        with pypdfium2.PdfDocument(self.source) as pdf:
            text = pdf[1].get_textpage()
            for value, box in opinion:
                self.assertEqual(text.get_text_bounded(*box).strip(), value)
        convert = self.stage_with_opinion(text_items=opinion)
        self.assertEqual(convert.call_count, 0)
        document, mapping, report = self.outputs()
        self.assertEqual(report['pages'][1]['second_pass'], 'not_needed')
        self.assertIn('table_structure_unresolved', report['pages'][1]['second_pass_reasons'])
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(mapping['coverage']['pages'][1]['status'], 'partial')
        self.assertTrue(any(block['method'] == 'generated' and block['kind'] == 'notice'
                            and document[slice(*block['byte_range'])].strip()
                            for block in report['pages'][1]['blocks']))
        for value in ('001', '002', '-5', '+8', 'Limits', 'Min', 'Max', 'cafØ, tea', 'say "hi"'):
            self.assertIn(value.encode(), document)
        self.assertFalse([item for item in mapping['items'] if item['kind'] == 'table'])
        self.assertFalse(list(self.stage.glob('tables/*.csv')))
        self.assertFalse([asset for asset in report['assets'] if asset['path'].endswith('.csv')])

    def test_headerless_grid_requires_review_without_row_claims(self):
        for variant, first_value in (('headerless', '-7'), ('headerless_dash', '-')):
            with self.subTest(first_value=first_value):
                self.stage = self.root / variant
                self.stage.mkdir()
                self.write_source(grid(variant=variant))
                with pypdfium2.PdfDocument(self.source) as pdf:
                    text = pdf[1].get_textpage()
                    for expected, box in zip(('000', first_value, 'first record'),
                                             ((15, 145, 70, 170), (70, 145, 120, 170), (120, 145, 190, 170)), strict=True):
                        self.assertEqual(text.get_text_bounded(*box).strip(), expected)
                LiteParse = importlib.import_module('liteparse').LiteParse
                parser = LiteParse(ocr_enabled=False, quiet=True, extract_blocks=True, normalize_punctuation=False,
                                   keep_headers_footers=True, preserve_very_small_text=True)
                batches = list(parser.parse_batches(self.source.read_bytes(), batch_size=16))
                page = next(page for batch in batches for page in batch.result.pages if page.page_num == 2)
                table, = [block for block in page.blocks if block.kind == 'table']
                self.assertFalse(table.header)
                convert = self.stage_with_opinion()
                self.assertEqual(convert.call_count, 0, 'ambiguous header excludes Docling')
                document, mapping, report = self.outputs()
                self.assertEqual(report['pages'][1]['second_pass'], 'not_needed')
                self.assertIn('table_structure_unresolved', report['pages'][1]['second_pass_reasons'])
                self.assertEqual(report['status'], 'partial')
                self.assertEqual(mapping['coverage']['pages'][1]['status'], 'partial')
                self.assertTrue(any(block['method'] == 'generated' and block['kind'] == 'notice'
                                    and document[slice(*block['byte_range'])].strip()
                                    for block in report['pages'][1]['blocks']))
                for value in ('000', first_value, 'first record', '001', '-5', 'cafØ, tea', '002', '+8', 'say "hi"'):
                    self.assertIn(value.encode(), document)
                if first_value == '-':
                    self.assertRegex(document.decode('utf-8'), r'000\s+\\?-\s+first record')
                self.assertFalse([item for item in mapping['items'] if item['kind'] == 'table'])
                self.assertFalse(list(self.stage.glob('tables/*.csv')))
                self.assertFalse([asset for asset in report['assets'] if asset['path'].endswith('.csv')])

    def test_disputed_table_does_not_access_missing_models(self):
        from docling.document_converter import DocumentConverter

        from knowflake_convert.conversion import stage_pdf
        self.write_source(grid(variant='missing_parent'))
        with (mock.patch.object(DocumentConverter, '__init__', side_effect=AssertionError('Docling accessed')),
              mock.patch('socket.getaddrinfo', side_effect=AssertionError('DNS forbidden')),
              mock.patch('socket.socket.connect', side_effect=AssertionError('network forbidden'))):
            stage_pdf(self.source, self.stage, artifacts_path=self.models)
        _, mapping, report = self.outputs()
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['pages'][1]['second_pass'], 'not_needed')
        self.assertIn('table_structure_unresolved', report['pages'][1]['second_pass_reasons'])
        self.assertNotIn('docling', report['pages'][1]['engines'])
        self.assertEqual(mapping['coverage']['pages'][1]['status'], 'partial')
