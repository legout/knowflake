"""Physical table evidence in synthetic digital PDFs (Spec 0006 C3–C5)."""

import csv
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pypdfium2
from knowflake_convert import InspectionError
from test_conversion import line, make_pdf

CPU_AVAILABLE = importlib.util.find_spec('liteparse') is not None
ROWS = [['Code', 'Value', 'Remark'], ['001', '-5', 'cafØ, tea'], ['002', '+8', 'say "hi"']]


def grid(*, ruled=True, variant=None):
    cells = [row[:] for row in ROWS]
    if variant == 'missing_parent':
        cells[0] = ['', 'Min', 'Max']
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

    def stage_with_opinion(self, *, table=False):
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
        self.stage_with_opinion(table=True)
        self.assert_exported_table()

    def test_borderless_supported_cells_are_not_rejected_for_lack_of_grid(self):
        self.write_source(grid(ruled=False))
        self.assert_source_grid()
        self.stage_with_opinion(table=True)
        self.assert_exported_table()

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

    def test_disputed_structure_gets_second_opinion_and_no_row_claims(self):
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
                self.assertEqual(convert.call_count, 1, 'a structural dispute must reach Docling')
                self.assertEqual(convert.call_args.kwargs['page_range'], (2, 2))
                document, mapping, report = self.outputs()
                self.assertEqual(report['status'], 'partial')
                self.assertEqual(report['pages'][1]['second_pass'], 'unresolved')
                reasons = set(report['pages'][1]['second_pass_reasons'])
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

    def test_missing_required_models_for_disputed_table_is_fatal(self):
        from knowflake_convert.conversion import stage_pdf
        self.write_source(grid(variant='missing_parent'))
        with (mock.patch('socket.getaddrinfo', side_effect=AssertionError('DNS forbidden')),
              mock.patch('socket.socket.connect', side_effect=AssertionError('network forbidden')),
              self.assertRaises(InspectionError) as caught):
            stage_pdf(self.source, self.stage, artifacts_path=self.models)
        self.assertEqual(caught.exception.code, 'docling_unavailable')
        self.assertEqual(list(self.stage.iterdir()), [])
