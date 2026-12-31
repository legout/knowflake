"""Public conversion and publication against synthetic PDF pages."""

import contextlib
import csv
import ctypes
import dataclasses
import errno
import hashlib
import importlib
import io
import itertools
import json
import logging
import os
import re
import signal
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import knowflake_convert
from knowflake_convert import InspectionError, conversion, inspect_pdf
from PIL import Image, ImageDraw
from rapidocr import RapidOCR
from rapidocr.utils.output import RapidOCROutput
from test_conversion import (
    NAME,
    SENTINEL,
    line,
    make_pdf,
    outlined_pdf,
    with_annotation,
    with_attachment,
    without_models,
)
from test_conversion_tables import grid
from test_conversion_visual import controlled_lines, raster, scanned_pdf
from test_extraction import positioned_pdf


GOOD = [['Code', 'Value', 'Remark'], ['001', '-5', 'tea'], ['002', '+8', 'milk']]
BAD = [['', 'Min', 'Max'], ['003', '1', 'low'], ['004', '2', 'high']]
EMPTY = [['Name', 'Unit', 'Note'], ['Speed', '', 'fast'], ['Force', 'N', '']]


def bold_pdf(content, media=200):
    pages = [content] if isinstance(content, str) else content
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', None,
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>']
    page_ids = []
    for content in pages:
        stream = content.encode('latin-1')
        stream_id = len(objects) + 1
        objects.append(b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream')
        page_ids.append(len(objects) + 1)
        objects.append(b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %s 400] /CropBox [0 0 200 400] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R >>' % (str(media).encode(), stream_id))
    objects[1] = (b'<< /Type /Pages /Count %d /Kids [' % len(page_ids)
                  + b' '.join(b'%d 0 R' % number for number in page_ids) + b'] >>')
    out, offsets = bytearray(b'%PDF-1.4\n'), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b'%d 0 obj\n' % number + body + b'\nendobj\n'
    start = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1)
    out += b''.join(b'%010d 00000 n \n' % offset for offset in offsets)
    out += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, start)
    return bytes(out)


def bold_table(rows, top, xs=(15, 70, 120, 190)):
    ys = [top - 16 * k for k in range(len(rows) + 1)]
    rules = [f'{xs[0]} {y} m {xs[-1]} {y} l S' for y in ys]
    rules += [f'{x} {ys[0]} m {x} {ys[-1]} l S' for x in xs]
    cells = [line(value, xs[col] + 5, ys[row] - 11, 8).replace('/F1', '/F2' if row == 0 else '/F1')
             for row, values in enumerate(rows) for col, value in enumerate(values) if value]
    return ' '.join(rules + cells)


def raised_line(before, raised, after='', x=20, y=160, size=12, rise=2.15):
    """One text object, with a smaller raised run and no artificial inter-character gap."""
    return (f'BT /F1 {size} Tf {x} {y} Td ({before}) Tj '
            f'/F1 {size * .75} Tf {rise} Ts ({raised}) Tj '
            f'0 Ts /F1 {size} Tf ({after}) Tj ET')


def with_character(data, code, utf16):
    """``positioned_pdf`` whose Courier map (object 5) also reads ``code`` as the UTF-16 units ``utf16``."""
    previous = int(data.rsplit(b'startxref\n', 1)[1].splitlines()[0])
    cmap = re.search(rb'\n5 0 obj\n<<[^>]*>>\nstream\n(.*?)\nendstream', data, re.DOTALL).group(1)
    cmap = cmap.replace(b'2 beginbfchar', b'3 beginbfchar <%02X> <%s>' % (ord(code), utf16.encode()))
    out = bytearray(data)
    offset = len(out)
    out.extend(b'5 0 obj\n<< /Length %d >>\nstream\n' % len(cmap) + cmap + b'\nendstream\nendobj\n')
    xref = len(out)
    out.extend(b'xref\n5 1\n%010d 00000 n \n' % offset)
    out.extend(b'trailer\n<< /Size 6 /Root 1 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n' % (previous, xref))
    return bytes(out)


def lined_table(rows, top, across=True, down=False, xs=(15, 60, 100, 190)):
    """A table whose cells may hold several lines, the header's standing on its lower edge."""
    ys, cells = [top], []
    for row, values in enumerate(rows):
        height = max(value.count('\n') for value in values)
        for x, value in zip(xs, values, strict=False):
            first = ys[-1] - 11 - 10 * (height - value.count('\n') if row == 0 else 0)
            cells += [line(text, x + 5, first - 10 * n, 8).replace('/F1', '/F2' if row == 0 else '/F1')
                      for n, text in enumerate(value.split('\n'))]
        ys.append(ys[-1] - 16 - 10 * height)
    rules = [f'{xs[0]} {y} m {xs[-1]} {y} l S' for y in ys] if across else []
    rules += [f'{x} {ys[0]} m {x} {ys[-1]} l S' for x in xs] if down else []
    return ' '.join(['0.5 w', *rules, *cells])


def unreadable_page(data, number):
    """Redefine one ``make_pdf`` page (1-based) with a zero-width CropBox in an incremental update: PDFium cannot read
    its text (Spec 0004 R2), so the converter meets a failed native page."""
    previous = int(data.rsplit(b'startxref\n', 1)[1].splitlines()[0])
    size = re.search(rb'/Size (\d+)', data).group(1)
    number = 6 + 2 * (number - 1)  # make_pdf numbers page i's content 5 + 2i and its page object 6 + 2i
    match = re.search(rb'\n%d 0 obj\n(.*?)\nendobj' % number, data, re.DOTALL)
    assert match is not None
    out = bytearray(data)
    offset = len(out)
    out.extend(b'%d 0 obj\n' % number + match.group(1)[:-2] + b' /CropBox [20 0 20 200] >>\nendobj\n')
    xref = len(out)
    out.extend(b'xref\n%d 1\n%010d 00000 n \n' % (number, offset))
    out.extend(b'trailer\n<< /Size %s /Root 1 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n' % (size, previous, xref))
    return bytes(out)


def with_private_glyphs(data):
    """``make_pdf``'s Helvetica (object 3) with a ToUnicode map, so five ASCII codes read as characters that no
    other font defines: ``~`` U+E000, ``^`` U+F8FF, ``{`` U+E123, and outside the range ``|`` U+F900, ````` U+2022."""
    previous = int(data.rsplit(b'startxref\n', 1)[1].splitlines()[0])
    cmap = (b'/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /T def /CMapType 2 def '
            b'1 begincodespacerange <00> <FF> endcodespacerange 5 beginbfchar <7E> <E000> <5E> <F8FF> <7B> <E123> '
            b'<7C> <F900> <60> <2022> endbfchar endcmap CMapName currentdict /CMap defineresource pop end end')
    out, offsets = bytearray(data), []
    for number, body in ((3, b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 200 0 R '
                          b'/Encoding << /BaseEncoding /WinAnsiEncoding /Differences [94 /g1 96 /g2 123 /g3 /g4 126 /g5] >> >>'),
                         (200, b'<< /Length %d >>\nstream\n' % len(cmap) + cmap + b'\nendstream')):
        offsets.append(len(out))
        out.extend(b'%d 0 obj\n' % number + body + b'\nendobj\n')
    xref = len(out)
    out.extend(b'xref\n3 1\n%010d 00000 n \n200 1\n%010d 00000 n \n' % tuple(offsets))
    out.extend(b'trailer\n<< /Size 201 /Root 1 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n' % (previous, xref))
    return bytes(out)


def with_unmapped_font(data):
    """``make_pdf`` pages with a second font F2 that has no character map: Identity-H over an Adobe-Identity CID font,
    so PDFium returns each code itself as the character and reports a Unicode mapping error for it."""
    previous = int(data.rsplit(b'startxref\n', 1)[1].splitlines()[0])
    pages = [(int(number), body.replace(b'/F1 3 0 R', b'/F1 3 0 R /F2 210 0 R')) for number, body in
             re.findall(rb'\n(\d+) 0 obj\n(<< /Type /Page /Parent[^\n]*)\nendobj', data)]
    fonts = [(210, b'<< /Type /Font /Subtype /Type0 /BaseFont /Unmapped /Encoding /Identity-H '
                   b'/DescendantFonts [211 0 R] >>'),
             (211, b'<< /Type /Font /Subtype /CIDFontType0 /BaseFont /Unmapped /DW 600 /FontDescriptor 212 0 R '
                   b'/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> >>'),
             (212, b'<< /Type /FontDescriptor /FontName /Unmapped /Flags 4 /FontBBox [0 -200 600 800] '
                   b'/ItalicAngle 0 /Ascent 800 /Descent -200 /CapHeight 700 /StemV 80 >>')]
    out, entries = bytearray(data), []
    for number, body in pages + fonts:
        entries.append(b'%d 1\n%010d 00000 n \n' % (number, len(out)))
        out.extend(b'%d 0 obj\n' % number + body + b'\nendobj\n')
    xref = len(out)
    out.extend(b'xref\n' + b''.join(entries))
    out.extend(b'trailer\n<< /Size 213 /Root 1 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n' % (previous, xref))
    return bytes(out)


def unmapped(codes, x, y, size=10):
    return f'BT /F2 {size} Tf {x} {y} Td <{"".join(f"{ord(c):04X}" for c in codes)}> Tj ET'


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
        with without_models():  # Spec 0006 R6: no page may need the second-opinion packages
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

    def assert_disputed(self, page, issues, document):
        """A disputed page: ``partial`` with exactly ``issues``, its notice in the reading copy, no model engine."""
        self.assertEqual((page['status'], page['issues']), ('partial', issues))
        notices = b' '.join(document[slice(*block['byte_range'])] for block in page['blocks']
                            if block['kind'] == 'notice')
        self.assertIn(b'the reading order could not be verified; '
                      b'text outside verified tables follows the order '
                      b'stored in the PDF, which can differ from the printed order', notices)
        self.assertNotIn('docling', page['engines'])

    def assert_accepted(self, page):
        self.assertEqual((page['status'], page['issues']), ('text', []))

    def convert_raised(self):
        inspection = inspect_pdf(self.source)
        with knowflake_convert.extract_pdf(self.source, characters=True) as extraction:
            native = [page.__dict__ for page in extraction]
        report = self.convert()
        self.assertEqual(inspect_pdf(self.source), inspection)
        with knowflake_convert.extract_pdf(self.source, characters=True) as extraction:
            self.assertEqual([page.__dict__ for page in extraction], native)
        return report

    def assert_conversion_ranges(self, report):
        document = (self.output / 'document.md').read_bytes()
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertEqual((report['schema_version'], mapping['schema_version']), (1, 1))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            native = [page.text.encode('utf-8') if page.text else b'' for page in extraction]
        for number, page in enumerate(report['pages']):
            for block in page['blocks']:
                start, end = block['byte_range']
                self.assertTrue(0 <= start < end <= len(document))
                self.assertTrue(document[start:end].decode('utf-8'))
                for start, end in block['native_byte_ranges'] or []:
                    self.assertTrue(0 <= start < end <= len(native[number]))
                    self.assertTrue(native[number][start:end].decode('utf-8'))
        for item in mapping['items']:
            if item['kind'] == 'text':
                start, end = item['byte_range']
                self.assertTrue(0 <= start < end <= len(document))
                self.assertTrue(document[start:end].decode('utf-8'))
        for asset in report['assets']:
            self.assertEqual(hashlib.sha256((self.output / asset['path']).read_bytes()).hexdigest(), asset['sha256'])

    def assert_table_native_ranges(self, report, rows):
        with knowflake_convert.extract_pdf(self.source) as extraction:
            native = next(extraction).text.encode('utf-8')
        ranges, pos = [], 0
        for row in rows:
            for value in row:
                start = native.index(value.encode('utf-8'), pos)
                pos = start + len(value.encode('utf-8'))
                ranges.append([start, pos])
        table, = [block for block in report['pages'][0]['blocks'] if block['kind'] == 'table']
        self.assertEqual(table['native_byte_ranges'], ranges)

    @contextlib.contextmanager
    def offline(self):
        """Refuse DNS and connections, and fail afterwards if either was attempted, even when the attempt was
        swallowed."""
        with (mock.patch('socket.getaddrinfo', side_effect=AssertionError('DNS forbidden')) as resolve,
              mock.patch('socket.socket.connect', side_effect=AssertionError('network forbidden')) as connect):
            yield
            self.assertFalse(resolve.called or connect.called, 'network was attempted')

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

    def test_raised_digit_fuses_in_native_text_and_is_marked_on_accepted_page(self):
        LiteParse = importlib.import_module('liteparse').LiteParse

        self.source.write_bytes(make_pdf([raised_line('400', '1')]))
        with knowflake_convert.extract_pdf(self.source, characters=True) as extraction:
            native = next(extraction)
        self.assertEqual(native.text, '4001')
        boxes = [char['box'] for char in native.characters]
        height = boxes[2][3] - boxes[2][1]
        self.assertTrue(.35 <= (boxes[3][3] - boxes[3][1]) / height <= .85)
        # Box bottoms, not C4f's baselines: extract gives no baseline.
        self.assertTrue(.15 <= (boxes[3][1] - boxes[2][1]) / height <= .70)
        self.assertLessEqual(abs(boxes[3][0] - boxes[2][2]), .1)
        parser = LiteParse(ocr_enabled=False, quiet=True, extract_blocks=True, normalize_punctuation=False,
                           keep_headers_footers=True, preserve_very_small_text=True)
        parsed = next(p for batch in parser.parse_batches(self.source.read_bytes(), batch_size=16)
                      for p in batch.result.pages)
        self.assertEqual([block.text for block in parsed.blocks], ['4001'])
        inspection = inspect_pdf(self.source)
        report = self.convert()
        self.assert_accepted(report['pages'][0])
        self.assertEqual(report['schema_version'], 1)
        document = (self.output / 'document.md').read_bytes()
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertEqual(mapping['schema_version'], 1)
        self.assertEqual(document.replace('\\[↑'.encode(), b'').replace(b'\\]', b''),
                         b'<!-- pdf_page: 1 -->\n\n4001\n\n')
        for block in report['pages'][0]['blocks']:
            self.assertTrue(document[slice(*block['byte_range'])].decode('utf-8'))
            for span in block['native_byte_ranges'] or []:
                self.assertTrue(native.text.encode()[slice(*span)].decode('utf-8'))
        for item in mapping['items']:
            if item['kind'] == 'text':
                self.assertTrue(document[slice(*item['byte_range'])].decode('utf-8'))
        self.assertEqual([block['native_byte_ranges'] for block in report['pages'][0]['blocks']
                          if block['method'] == 'native'], [[[0, 4]]])
        self.assertEqual(inspect_pdf(self.source), inspection)
        with knowflake_convert.extract_pdf(self.source, characters=True) as extraction:
            self.assertEqual(next(extraction).__dict__, native.__dict__)
        self.assertIn(r'400\[↑1\]'.encode(), document)

    def test_raised_examples_in_text_on_accepted_and_native_order_pages(self):
        cases = [('400', '1', '', r'400\[↑1\]'), ('CV', '1', '', r'CV\[↑1\]'),
                 ('DIR', '1, 2', '', r'DIR\[↑1, 2\]'), ('100/', '1', '80 kHz', r'100/\[↑1\]80 kHz'),
                 ('m', '2', '', r'm\[↑2\]'), ('Power 10', '-4', ' units', r'10\[↑-4\]')]
        for before, raised, after, expected in cases:
            for fallback in (False, True):
                with self.subTest(example=expected, native_order=fallback):
                    self.output = self.root / f'case-{cases.index((before, raised, after, expected))}-{fallback}'
                    self.source.write_bytes(make_pdf([raised_line(before, raised, after)]))
                    with knowflake_convert.extract_pdf(self.source, characters=True) as extraction:
                        native = next(extraction).text
                    self.assertEqual(native.replace('\r\n', ''), before + raised + after)
                    with self.transform_first_pass(lambda pages: []) if fallback else contextlib.nullcontext():
                        report = self.convert_raised()
                    page = report['pages'][0]
                    self.assertEqual((page['status'], page['issues']),
                                     ('partial', ['structure_unresolved']) if fallback else ('text', []))
                    self.assert_conversion_ranges(report)
                    text_blocks = [block for block in page['blocks'] if block['kind'] == 'text']
                    self.assertEqual([block['native_byte_ranges'] for block in text_blocks],
                                     [None] if fallback else [[[0, len((before + raised + after).encode())]]])
                    document = (self.output / 'document.md').read_text(encoding='utf-8')
                    notice = ('*Conversion notice (PDF page 1): the reading order could not be verified; '
                              'text outside verified tables follows the order '
                              'stored in the PDF, which can differ from the printed order.*\n\n') if fallback else ''
                    self.assertEqual(document.replace(r'\[↑', '').replace(r'\]', ''),
                                     '<!-- pdf_page: 1 -->\n\n' + notice + before + raised + after + '\n\n')
                    self.assertIn(expected, document)

    def test_raised_digit_in_confirmed_heading(self):
        cases = [('400', '1', '', r'400\[↑1\]'), ('CV', '1', '', r'CV\[↑1\]'),
                 ('DIR', '1, 2', '', r'DIR\[↑1, 2\]'), ('100/', '1', '80 kHz', r'100/\[↑1\]80 kHz'),
                 ('m', '2', '', r'm\[↑2\]'), ('Power 10', '-4', ' units', r'Power 10\[↑-4\] units')]
        for before, raised, after, expected in cases:
            for fallback in (False, True):
                with self.subTest(heading=expected, native_order=fallback):
                    self.output = self.root / f'heading-{cases.index((before, raised, after, expected))}-{fallback}'
                    self.source.write_bytes(outlined_pdf([(before + raised + after, None, 0, 170)],
                                                         [raised_line(before, raised, after)]))
                    with self.transform_first_pass(lambda pages: []) if fallback else contextlib.nullcontext():
                        report = self.convert_raised()
                    self.assertEqual((report['pages'][0]['status'], report['pages'][0]['issues']),
                                     ('partial', ['structure_unresolved']) if fallback else ('text', []))
                    self.assert_conversion_ranges(report)
                    document = (self.output / 'document.md').read_bytes()
                    heading_blocks = [block for block in report['pages'][0]['blocks'] if block['kind'] == 'heading']
                    self.assertEqual([block['native_byte_ranges'] for block in heading_blocks],
                                     [[[0, len((before + raised + after).encode())]]])
                    headings = [document[slice(*block['byte_range'])] for block in heading_blocks]
                    self.assertEqual(headings, [('# ' + expected).encode()])

    def test_raised_header_and_cell_in_kept_table(self):
        content = grid().replace(line('Code', 20, 155, 8), raised_line('Code', '1', x=20, y=155, size=8, rise=1.6))
        content = content.replace(line('001', 20, 130, 8), raised_line('400', '1', x=20, y=130, size=8, rise=1.6))
        content = line('Before table', 20, 185) + ' ' + content + ' ' + line('After table', 20, 75)
        self.source.write_bytes(make_pdf([content]))
        for fallback in (False, True):
            with self.subTest(native_order=fallback):
                self.output = self.root / f'table-{fallback}'
                def conflict(pages):
                    page, = pages
                    items = list(page.text_items)
                    before = next(item for item in items if item.text == 'Before table')
                    after = next(i for i, item in enumerate(items) if item.text == 'After table')
                    items[after] = dataclasses.replace(items[after], y=before.y)
                    return [dataclasses.replace(page, text_items=items)]
                with self.transform_first_pass(conflict) if fallback else contextlib.nullcontext():
                    report = self.convert_raised()
                self.assert_conversion_ranges(report)
                document = (self.output / 'document.md').read_bytes()
                mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                self.assertEqual(len([item for item in mapping['items'] if item['kind'] == 'table']), 1)
                page = report['pages'][0]
                self.assertEqual((page['status'], page['issues']),
                                 ('partial', ['structure_unresolved']) if fallback else ('text', []))
                expected_rows = [['Code1', 'Value', 'Remark'], ['4001', '-5', 'cafØ, tea'],
                                 ['002', '+8', 'say "hi"']]
                self.assert_table_native_ranges(report, expected_rows)
                notice = ('*Conversion notice (PDF page 1): the reading order could not be verified; '
                          'text outside verified tables follows the order '
                          'stored in the PDF, which can differ from the printed order.*\n\n') if fallback else ''
                self.assertEqual(document.decode('utf-8').replace(r'\[↑', '').replace(r'\]', ''),
                                 '<!-- pdf_page: 1 -->\n\n' + notice + 'Before table\n\n'
                                 '| Code1 | Value | Remark |\n| --- | --- | --- |\n| 4001 | -5 | cafØ, tea |\n'
                                 '| 002 | +8 | say "hi" |\n\nAfter table\n\n')
                with self.subTest(surface='markdown header'):
                    self.assertIn(r'Code\[↑1\]'.encode(), document)
                with self.subTest(surface='markdown cell'):
                    self.assertIn(r'400\[↑1\]'.encode(), document)
                with (self.output / 'tables/0001.csv').open(encoding='utf-8', newline='') as f:
                    rows = list(csv.reader(f))
                self.assertEqual([[cell.replace('[↑', '').replace(']', '') for cell in row] for row in rows],
                                 expected_rows)
                with self.subTest(surface='csv header'):
                    self.assertEqual(rows[0][0], 'Code[↑1]')
                with self.subTest(surface='csv cell'):
                    self.assertEqual(rows[1][0], '400[↑1]')

    def test_raised_examples_in_table_header_and_cell(self):
        cases = [('400', '1', '', '400[↑1]'), ('CV', '1', '', 'CV[↑1]'),
                 ('DIR', '1, 2', '', 'DIR[↑1, 2]'), ('100/', '1', '80 kHz', '100/[↑1]80 kHz'),
                 ('m', '2', '', 'm[↑2]'), ('Power 10', '-4', '', 'Power 10[↑-4]')]
        for before, raised, after, expected in cases:
            with self.subTest(example=expected):
                self.output = self.root / f'grid-example-{cases.index((before, raised, after, expected))}'
                content = bold_table(GOOD, 350, xs=(15, 55, 155, 190)).replace(
                    line('Value', 60, 339, 8).replace('/F1', '/F2'),
                    raised_line('V ' + before, raised, after + ' label', x=60, y=339, size=8, rise=1.6)
                    .replace('/F1', '/F2'))
                content = content.replace(line('-5', 60, 323, 8),
                                          raised_line(before, raised, after, x=60, y=323, size=8, rise=1.6))
                self.source.write_bytes(bold_pdf(content))
                report = self.convert_raised()
                self.assert_conversion_ranges(report)
                document = (self.output / 'document.md').read_text(encoding='utf-8')
                mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                self.assertEqual(len([item for item in mapping['items'] if item['kind'] == 'table']), 1)
                self.assert_accepted(report['pages'][0])
                with (self.output / 'tables/0001.csv').open(encoding='utf-8', newline='') as f:
                    rows = list(csv.reader(f))
                plain = [[cell.replace('[↑', '').replace(']', '') for cell in row] for row in rows]
                expected_plain = [['Code', 'V ' + before + raised + after + ' label', 'Remark'],
                                  ['001', before + raised + after, 'tea'], ['002', '+8', 'milk']]
                self.assertEqual(plain, expected_plain)
                self.assert_table_native_ranges(report, expected_plain)
                self.assertEqual(document.replace(r'\[↑', '').replace(r'\]', ''),
                                 '<!-- pdf_page: 1 -->\n\n| Code | V ' + before + raised + after +
                                 ' label | Remark |\n| --- | --- | --- |\n| 001 | ' + before + raised + after +
                                 ' | tea |\n| 002 | +8 | milk |\n\n')
                with self.subTest(surface='markdown'):
                    self.assertEqual(document.count(expected.replace('[', r'\[').replace(']', r'\]')), 2)
                with self.subTest(surface='csv header'):
                    self.assertEqual(rows[0][1], 'V ' + expected + ' label')
                with self.subTest(surface='csv cell'):
                    self.assertEqual(rows[1][1], expected)

    def test_raised_runs_remain_at_their_own_occurrences(self):
        content = (raised_line('CV', '1', ' and ', y=160) + ' ' +
                   raised_line('400', '1', y=160, x=100) + ' ' + line('CV1', 20, 130))
        self.source.write_bytes(make_pdf([content]))
        report = self.convert_raised()
        self.assert_conversion_ranges(report)
        document = (self.output / 'document.md').read_bytes()
        self.assert_accepted(report['pages'][0])
        text_blocks = [block for block in report['pages'][0]['blocks'] if block['kind'] == 'text']
        prefix = len(b'CV1 and')
        value_start = len(b'CV1 and ')
        self.assertEqual([block['native_byte_ranges'] for block in text_blocks],
                         [[[0, prefix]], [[value_start, value_start + len('4001')]], None])
        self.assertEqual(document.decode('utf-8'),
                         '<!-- pdf_page: 1 -->\n\nCV\\[↑1\\] and\n\n400\\[↑1\\]\n\nCV1\n\n')

    def test_raised_digit_with_uncertain_written_place_gets_one_notice(self):
        # The lower, plain occurrence is stored first; visual order is the reverse.
        self.source.write_bytes(make_pdf([line('CV1', 20, 120, 12) + ' ' + raised_line('CV', '1', y=160)]))
        with knowflake_convert.extract_pdf(self.source, characters=True) as extraction:
            native = next(extraction)
        self.assertEqual(native.text, 'CV1\r\nCV1')
        self.assertLess(native.characters[2]['box'][1], native.characters[7]['box'][1])
        first = native.characters[2]['box']
        second = native.characters[7]['box']
        neighbor = native.characters[6]['box']
        height = neighbor[3] - neighbor[1]
        self.assertLess(second[3] - second[1], .85 * (first[3] - first[1]))
        # Box bottoms, not C4f's baselines: extract gives no baseline.
        self.assertTrue(.15 <= (second[1] - neighbor[1]) / height <= .70)

        def mismatch_width(pages):
            page, = pages
            self.assertEqual([item.text for item in page.text_items], ['CV1', 'CV1'])
            self.assertEqual([block.text for block in page.blocks], ['CV1', 'CV1'])
            return [dataclasses.replace(page, width=page.width + .1)]

        for uncertain in (False, True):
            with self.subTest(uncertain=uncertain):
                self.output = self.root / f'uncertain-{uncertain}'
                with self.transform_first_pass(mismatch_width) if uncertain else contextlib.nullcontext():
                    report = self.convert_raised()
                self.assert_conversion_ranges(report)
                page = report['pages'][0]
                document = (self.output / 'document.md').read_bytes()
                self.assertEqual([block['native_byte_ranges'] for block in page['blocks'] if block['kind'] == 'text'],
                                 [None, None])
                if uncertain:
                    self.assertNotIn('↑'.encode(), document)
                    text_blocks = [document[slice(*block['byte_range'])] for block in page['blocks']
                                   if block['kind'] == 'text']
                    self.assertEqual(text_blocks, [b'CV1', b'CV1'])
                    with self.subTest(check='status'):
                        self.assertEqual((page['status'], page['issues']), ('partial', ['raised_digits_unmarked']))
                    with self.subTest(check='notice'):
                        notices = [block for block in page['blocks'] if block['kind'] == 'notice']
                        self.assertEqual(len(notices), 1)
                        self.assertEqual((notices[0]['method'], notices[0]['native_byte_ranges']), ('generated', None))
                else:
                    self.assert_accepted(page)
                    self.assertEqual(document.decode('utf-8'), '<!-- pdf_page: 1 -->\n\nCV\\[↑1\\]\n\nCV1\n\n')

    def test_raised_runs_side_by_side_in_text(self):
        notice = ('*Conversion notice (PDF page 1): the reading order could not be verified; '
                  'text outside verified tables follows the order '
                  'stored in the PDF, which can differ from the printed order.*\n\n')
        # On the accepted page LiteParse gives the raised digits as their own item, so the text has a line break.
        for name, low, high, body in (('accepted', 2.15, 3.8, '10\n'), ('native-order', 2.8, 4.9, notice + '10')):
            with self.subTest(case=name):
                self.output = self.root / f'tower-{name}'
                self.source.write_bytes(make_pdf([f'BT /F1 12 Tf 20 160 Td (10) Tj /F1 9 Tf {low} Ts (2) Tj '
                                                  f'/F1 7 Tf {high} Ts (3) Tj ET']))
                report = self.convert_raised()
                self.assert_conversion_ranges(report)
                self.assertNotIn('raised_digits_unmarked', report['pages'][0]['issues'])
                self.assertEqual((self.output / 'document.md').read_text(encoding='utf-8'),
                                 '<!-- pdf_page: 1 -->\n\n' + body + r'\[↑2\]\[↑3\]' + '\n\n')

    def test_raised_runs_side_by_side_in_kept_table(self):
        # The second raised digit counts by the normal letter after it.
        def tower(x, y):
            return (f'BT /F1 8 Tf {x} {y} Td (x10) Tj /F1 6 Tf 1.6 Ts (2) Tj 2.8 Ts (3) Tj '
                    f'0 Ts /F1 8 Tf (x) Tj ET')

        content = grid().replace(line('Code', 20, 155, 8), tower(20, 155)).replace(
            line('say "hi"', 125, 105, 8), tower(125, 105))
        content = line('Before table', 20, 185) + ' ' + content + ' ' + line('After table', 20, 75)
        self.source.write_bytes(make_pdf([content]))

        def conflict(pages):
            page, = pages
            items = list(page.text_items)
            before = next(item for item in items if item.text == 'Before table')
            after = next(i for i, item in enumerate(items) if item.text == 'After table')
            items[after] = dataclasses.replace(items[after], y=before.y)
            return [dataclasses.replace(page, text_items=items)]

        for fallback in (False, True):
            with self.subTest(native_order=fallback):
                self.output = self.root / f'tower-table-{fallback}'
                with self.transform_first_pass(conflict) if fallback else contextlib.nullcontext():
                    report = self.convert_raised()
                self.assert_conversion_ranges(report)
                self.assertEqual(report['pages'][0]['issues'], ['structure_unresolved'] if fallback else [])
                document = (self.output / 'document.md').read_text(encoding='utf-8')
                self.assertIn(r'| x10\[↑2\]\[↑3\]x | Value | Remark |', document)
                self.assertIn(r'| 002 | +8 | x10\[↑2\]\[↑3\]x |', document)
                with (self.output / 'tables/0001.csv').open(encoding='utf-8', newline='') as f:
                    rows = list(csv.reader(f))
                self.assertEqual((rows[0][0], rows[2][2]), ('x10[↑2][↑3]x', 'x10[↑2][↑3]x'))

    def test_raised_digit_beside_or_as_a_supplementary_character(self):
        content = 'BT /F2 12 Tf 20 140 Td (x) Tj /F2 9 Tf 2.4 Ts (2) Tj ET'
        for code, utf16, expected in (('x', 'D835DC65', '\U0001d465[↑2]'), ('2', 'D835DFD0', 'x[↑\U0001d7d0]')):
            with self.subTest(expected=expected):
                self.output = self.root / f'supplementary-{utf16}'
                self.source.write_bytes(with_character(positioned_pdf(content), code, utf16))
                report = self.convert_raised()
                self.assert_conversion_ranges(report)
                self.assertEqual(report['pages'][0]['issues'], ['structure_unresolved'])  # with or without marks
                self.assertEqual((self.output / 'document.md').read_text(encoding='utf-8'),
                                 '<!-- pdf_page: 1 -->\n\n*Conversion notice (PDF page 1): the reading order could '
                                 'not be verified; text outside verified tables follows the order '
                                 'stored in the PDF, which can differ from the printed order.*\n\n'
                                 + expected.replace('[', r'\[').replace(']', r'\]') + '\n\n')

    def test_raised_marks_move_no_markdown_escape(self):
        # (content, its line as 0.1.0 writes it, the line with the marks)
        cases = [(raised_line('400', '1', '. See note.'), r'4001\. See note.', r'400\[↑1\]\. See note.'),
                 (raised_line('', '-4', '2 units'), r'\-42 units', r'\[↑\-4\]2 units'),
                 (raised_line('', '+8', '2 units'), r'\+82 units', r'\[↑\+8\]2 units'),
                 (raised_line('', '1', '400. Next'), r'1400\. Next', r'\[↑1\]400\. Next'),
                 *[(raised_line(f'{start} 400', '1'), rf'\{start} 4001', rf'\{start} 400\[↑1\]')
                   for start in '#>+=-']]
        for number, (content, unmarked, marked) in enumerate(cases):
            for fallback in (False, True):
                with self.subTest(line=marked, native_order=fallback):
                    self.output = self.root / f'escape-{number}-{fallback}'
                    self.source.write_bytes(make_pdf([content]))
                    with self.transform_first_pass(lambda pages: []) if fallback else contextlib.nullcontext():
                        report = self.convert_raised()
                    self.assert_conversion_ranges(report)
                    self.assertNotIn('raised_digits_unmarked', report['pages'][0]['issues'])
                    written = (self.output / 'document.md').read_text(encoding='utf-8').splitlines()[-2]
                    self.assertEqual(written.replace(r'\[↑', '').replace(r'\]', ''), unmarked)
                    self.assertEqual(written, marked)

    def test_raised_orientation_follows_the_signed_font_size(self):
        # Two encodings of one upright and of one turned line: a negative font size undoes or causes the half turn.
        cases = [('upright', 'BT /F1 12 Tf 1 0 0 1 80 90 Tm (80) Tj /F1 9 Tf 2.45 Ts (7) Tj ET', r'80\[↑7\]'),
                 ('upright negative size',
                  'BT /F1 -12 Tf -1 0 0 -1 80 90 Tm (80) Tj /F1 -9 Tf -2.45 Ts (7) Tj ET', r'80\[↑7\]'),
                 ('turned negative size', 'BT /F1 -9 Tf 80 90 Td (7) Tj /F1 -12 Tf -2.4 Ts (3) Tj ET', '37'),
                 ('turned matrix', 'BT /F1 9 Tf -1 0 0 -1 80 90 Tm (7) Tj /F1 12 Tf 2.4 Ts (3) Tj ET', '37')]
        for name, content, expected in cases:
            with self.subTest(case=name):
                self.output = self.root / f'orientation-{name}'
                self.source.write_bytes(make_pdf([content]))
                report = self.convert_raised()
                self.assert_conversion_ranges(report)
                self.assert_accepted(report['pages'][0])
                self.assertEqual((self.output / 'document.md').read_text(encoding='utf-8'),
                                 '<!-- pdf_page: 1 -->\n\n' + expected + '\n\n')

    def test_raised_digit_exclusions_and_plain_control(self):
        cases = [('space', raised_line('x ', '1'), 'x 1'),
                 ('star', raised_line('x', '*'), r'x\*'),
                 ('letters', raised_line('4', 'th'), '4th'),
                 ('normal digit', line('401', 20, 160, 12), '401'),
                 ('same baseline', raised_line('400', '1', rise=0), '4001'),
                 ('lowered index', raised_line('400', '1', rise=-2), '4001'),
                 ('below the limit', raised_line('400', '1', rise=1.7), '4001'),  # baseline about 12 % higher
                 # One baseline, turned 15 degrees: the 1 lies higher on the page only because it lies further along.
                 ('sloped baseline', 'BT /F1 14 Tf .965926 .258819 -.258819 .965926 20 100 Tm (W) Tj '
                  '/F1 10 Tf (1) Tj ET', 'W1'),
                 ('sloped raised digit', raised_line('400', '1').replace(
                     '20 160 Td', '.965926 .258819 -.258819 .965926 20 100 Tm'), '4001'),
                 ('plain', line('plain text', 20, 160, 12), 'plain text')]
        for name, content, expected in cases:
            with self.subTest(case=name):
                self.output = self.root / f'control-{name}'
                self.source.write_bytes(make_pdf([content]))
                report = self.convert_raised()
                self.assert_conversion_ranges(report)
                document = (self.output / 'document.md').read_text(encoding='utf-8')
                self.assertIn(expected, document.replace('\n', ''))
                self.assertNotIn('↑', document)
                self.assertNotIn('raised_digits_unmarked', report['pages'][0]['issues'])
                if name not in ('star', 'sloped raised digit'):
                    self.assert_accepted(report['pages'][0])
                    self.assertEqual(document, '<!-- pdf_page: 1 -->\n\n' + expected + '\n\n')
                    text_blocks = [block for block in report['pages'][0]['blocks'] if block['kind'] == 'text']
                    self.assertEqual([block['native_byte_ranges'] for block in text_blocks],
                                     [[[0, len(expected.encode('utf-8'))]]])
                else:
                    self.assertEqual((report['pages'][0]['status'], report['pages'][0]['issues']),
                                     ('partial', ['structure_unresolved']))
                    notice = ('*Conversion notice (PDF page 1): the reading order could not be verified; '
                              'text outside verified tables follows the order '
                              'stored in the PDF, which can differ from the printed order.*')
                    self.assertEqual(document, '<!-- pdf_page: 1 -->\n\n' + notice + '\n\n' + expected + '\n\n')
                    self.assertEqual([block['native_byte_ranges'] for block in report['pages'][0]['blocks']
                                      if block['kind'] == 'text'], [None])
        self.output = self.root / 'control-ocr'
        self.source.write_bytes(scanned_pdf(raster()))
        with mock.patch.object(RapidOCR, '__call__', controlled_lines(['4001'])):
            report = self.convert_raised()
        self.assert_conversion_ranges(report)
        document = (self.output / 'document.md').read_text(encoding='utf-8')
        self.assertIn('4001', document)
        self.assertNotIn('↑', document)
        self.assertEqual((report['pages'][0]['status'], report['pages'][0]['issues']),
                         ('partial', ['visual_content_omitted']))
        data = (self.output / 'document.md').read_bytes()
        blocks = [block for block in report['pages'][0]['blocks'] if block['kind'] == 'text']
        self.assertEqual([(block['method'], data[slice(*block['byte_range'])], block['native_byte_ranges'])
                          for block in blocks],
                         [('native', b'Running header', [[0, len(b'Running header')]]), ('ocr', b'4001', None)])

    def test_raised_mark_line_end_and_line_end_hyphen(self):
        cases = [('end', raised_line('CV', '1', y=160) + ' ' + line('next words', 20, 148),
                  '<!-- pdf_page: 1 -->\n\nCV\\[↑1\\]\nnext words\n\n'),
                 ('hyphen', raised_line('CV', '1', '-', y=160) + ' ' + line('continued', 20, 148),
                  '<!-- pdf_page: 1 -->\n\n*Conversion notice (PDF page 1): the reading order could not be verified; '
                  'text outside verified tables follows the order '
                  'stored in the PDF, which can differ from the printed order.*\n\nCV\\[↑1\\]-\ncontinued\n\n')]
        for name, content, expected in cases:
            with self.subTest(case=name):
                self.output = self.root / f'line-{name}'
                self.source.write_bytes(make_pdf([content]))
                report = self.convert_raised()
                self.assert_conversion_ranges(report)
                page = report['pages'][0]
                self.assertEqual((page['status'], page['issues']),
                                 ('text', []) if name == 'end' else ('partial', ['structure_unresolved']))
                ranges = [block['native_byte_ranges'] for block in page['blocks'] if block['kind'] == 'text']
                first, second = len('CV1'), len('next words')
                self.assertEqual(ranges, [[[0, first], [first + 2, first + 2 + second]]] if name == 'end' else [None])
                self.assertEqual((self.output / 'document.md').read_text(encoding='utf-8'), expected)

    def test_private_use_and_unmapped_characters_are_kept_and_counted_in_one_notice_per_page(self):
        title = ''.join(f'\\{byte:03o}' for byte in '\ufeffSetup \ue000'.encode('utf-16-be'))
        accepted = ' '.join((line('Setup ~', 20, 185, 12), grid().replace(r'caf\351, tea', 'tea ^'),
                             line('After ~^ { | `', 20, 75)))
        outside = line('Only | and `', 20, 160)
        fallback = ' '.join((line('A heading spanning both body columns', 20, 180), line('Left ~', 20, 150),
                             line('Right top', 120, 150), line('Left bottom', 20, 120),
                             line('Right bottom', 120, 120)))  # printed row by row: no verified order
        self.source.write_bytes(with_private_glyphs(
            outlined_pdf([(title, None, 0, 195)], [accepted, outside, fallback])))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            native = [page.text for page in extraction]
        self.assertEqual(native[0].splitlines()[::4], ['Setup \ue000', 'After \ue000\uf8ff \ue123 \uf900 \u2022'])
        self.assertEqual(native[1], 'Only \uf900 and \u2022')

        report = self.convert()
        self.assertEqual((report['status'], [(p['status'], p['issues']) for p in report['pages']]),
                         ('partial', [('partial', ['private_use_characters']), ('text', []),
                                      ('partial', ['private_use_characters', 'structure_unresolved'])]))
        document = (self.output / 'document.md').read_bytes()
        shown = [[document[slice(*block['byte_range'])].decode('utf-8') for block in page['blocks']]
                 for page in report['pages']]
        notice = "*Conversion notice (PDF page {}): {} can only be shown by the document's font.*"
        # heading 1, table cell 1, body 3; U+F900 and U+2022 are not private use
        self.assertEqual(shown[0], [
            '<!-- pdf_page: 1 -->', '# Setup \ue000',
            '| Code | Value | Remark |\n| --- | --- | --- |\n| 001 | -5 | tea \uf8ff |\n| 002 | +8 | say "hi" |',
            'After \ue000\uf8ff \ue123 \uf900 \u2022', notice.format(1, '5 characters')])
        self.assertEqual(shown[1], ['<!-- pdf_page: 2 -->', 'Only \uf900 and \u2022'])
        self.assertEqual([text for text in shown[2] if text.startswith('*')], [
            '*Conversion notice (PDF page 3): the reading order could not be verified; '
            'text outside verified tables follows the order '
            'stored in the PDF, which can differ from the printed order.*',
            notice.format(3, '1 character')])
        self.assertIn('Left \ue000', document.decode('utf-8'))
        for page in report['pages']:
            for block in page['blocks']:
                if block['kind'] == 'notice':
                    self.assertEqual((block['method'], block['native_byte_ranges']), ('generated', None))
        raw = native[0].encode('utf-8')
        heading, body = (report['pages'][0]['blocks'][k]['native_byte_ranges'] for k in (1, 3))
        self.assertEqual([raw[slice(*span)].decode('utf-8') for span in heading + body],
                         ['Setup \ue000', 'After \ue000\uf8ff \ue123 \uf900 \u2022'])
        self.assertEqual((self.output / 'tables/0001.csv').read_bytes().decode('utf-8'),
                         'Code,Value,Remark\n001,-5,tea \uf8ff\n002,+8,"say ""hi"""\n')

        # Unmapped characters (#104): none above; here one, several beside a private-use one, and one that reads as
        # a space and is all the page holds: with its rendering kept, nothing but the new issue makes it partial.
        one = line('One code', 20, 160) + ' ' + unmapped('A', 20, 140)
        both = ' '.join((line('Both ~ kinds', 20, 160), unmapped('&CD', 20, 140), unmapped('&', 20, 120)))
        blank = unmapped(' ', 20, 160)
        self.source.write_bytes(with_unmapped_font(with_private_glyphs(make_pdf([one, both, blank]))))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertEqual([page.text for page in extraction],
                             ['One code\r\nA', 'Both \ue000 kinds\r\n&CD\r\n&', ' '])
        self.output = self.root / 'unmapped'
        report = self.convert(images=True)
        # LiteParse reads the unmapped codes differently from PDFium, so pages 1 and 2 have no verified order either.
        self.assertEqual((report['status'], [(p['status'], p['issues']) for p in report['pages']]),
                         ('partial', [('partial', ['structure_unresolved', 'unmapped_characters']),
                                      ('partial', ['private_use_characters', 'structure_unresolved',
                                                   'unmapped_characters']),
                                      ('partial', ['no_native_text', 'unmapped_characters'])]))
        document = (self.output / 'document.md').read_bytes()
        shown = [[document[slice(*block['byte_range'])].decode('utf-8') for block in page['blocks']]
                 for page in report['pages']]
        single = ('*Conversion notice (PDF page {}): the PDF does not say reliably which text 1 character stands for; '
                  'it can be wrong here, compare it with the original.*')
        several = ('*Conversion notice (PDF page {}): the PDF does not say reliably which text {} characters stand '
                   'for; they can be wrong here, compare them with the original.*')
        self.assertEqual((shown[0][2], shown[0][3:]), ('One code\nA', [single.format(1)]))
        self.assertEqual((shown[1][2], shown[1][3:]), ('Both \ue000 kinds\n\\&CD\n\\&',
                                                       [notice.format(2, '1 character'), several.format(2, 4)]))
        self.assertIn(single.format(3), shown[2])

        # A space PDFium keeps after text on the page counts although its box lies beyond the edge; a character
        # there that the native text does not hold does not.
        edge = line('Edge', 177, 160) + ' ' + unmapped(' ', 199.5, 160)
        outside = line('Edge', 20, 160) + ' ' + unmapped('&', 250, 160)
        self.source.write_bytes(with_unmapped_font(make_pdf([edge, outside])))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertEqual([page.text for page in extraction], ['Edge ', 'Edge '])
        self.output = self.root / 'edge'
        report = self.convert()
        self.assertEqual([(p['status'], p['issues']) for p in report['pages']],
                         [('partial', ['structure_unresolved', 'unmapped_characters']), ('text', [])])
        self.assertIn(single.format(1), (self.output / 'document.md').read_text(encoding='utf-8'))

    def test_unmapped_characters_without_an_exact_number_are_reported_without_one(self):
        # No authored file makes PDFium fail these calls, so each result is controlled. Page 1 has one unmapped
        # character, page 2 none.
        self.source.write_bytes(with_unmapped_font(make_pdf(
            [line('One code', 20, 160) + ' ' + unmapped('A', 20, 140), line('Plain page', 20, 160)])))
        cases = {  # PDFium call, its result, pages that must say so
            'replay does not reproduce the text': ('FPDFText_GetUnicode', ord('x'), [True, False]),
            'unreadable character slot': ('FPDFText_GetCharBox', 0, [True, False]),
            'map error check fails': ('FPDFText_HasUnicodeMapError', -1, [True, True]),
            'generated check fails': ('FPDFText_IsGenerated', -1, [True, False]),
        }
        notice = ('*Conversion notice (PDF page {}): the PDF does not say reliably which text some characters stand '
                  'for; they can be wrong here, compare them with the original.*')
        for name, (call, result, told) in cases.items():
            with self.subTest(name):
                self.output = self.root / call
                with mock.patch.object(conversion.pdfium_c, call, return_value=result):
                    report = self.convert()
                document = (self.output / 'document.md').read_bytes()
                for number, (page, expected) in enumerate(zip(report['pages'], told, strict=True), 1):
                    said = [text for block in page['blocks']
                            if 'does not say' in (text := document[slice(*block['byte_range'])].decode('utf-8'))]
                    self.assertEqual(said, [notice.format(number)] if expected else [])
                    self.assertEqual('unmapped_characters' in page['issues'], expected)
                    if expected:
                        self.assertEqual(page['status'], 'partial')

    def test_clear_grid_with_surrounding_text_is_accepted(self):
        content = ' '.join((line('Before table', 20, 185), grid(), line('After table', 20, 75)))
        self.source.write_bytes(make_pdf([content]))
        report = self.convert()
        self.assertEqual(report['status'], 'ok')
        self.assert_accepted(report['pages'][0])
        self.assertNotIn('docling', [engine['name'] for engine in report['engines']])
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertEqual(len([item for item in mapping['items'] if item['kind'] == 'table']), 1)

    def test_table_survives_unaccounted_text_after_first_pass(self):
        self.source.write_bytes(make_pdf([grid() + ' ' + line('After table', 20, 70)]))

        def omit_after(pages):
            page, = pages
            blocks = [dataclasses.replace(block, text_item_indices=[i for i in block.text_item_indices
                      if page.text_items[i].text != 'After table']) for block in page.blocks]
            return [dataclasses.replace(page, blocks=blocks)]

        with self.transform_first_pass(omit_after):
            report = self.convert()
        document = (self.output / 'document.md').read_bytes()
        self.assert_disputed(report['pages'][0], ['structure_unresolved'], document)
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertEqual(len([item for item in mapping['items'] if item['kind'] == 'table']), 1)
        self.assertLess(document.index(b'| Code'), document.index(b'After table'))

    def test_table_survives_a_reading_order_conflict(self):
        content = ' '.join((line('Before table', 20, 185), grid(), line('After table', 20, 75)))
        self.source.write_bytes(make_pdf([content]))

        def conflict(pages):
            page, = pages
            items = list(page.text_items)
            before = next(item for item in items if item.text == 'Before table')
            after = next(i for i, item in enumerate(items) if item.text == 'After table')
            items[after] = dataclasses.replace(items[after], y=before.y)
            return [dataclasses.replace(page, text_items=items)]

        with self.transform_first_pass(conflict):
            report = self.convert()
        page = report['pages'][0]
        document = (self.output / 'document.md').read_bytes()
        self.assert_disputed(page, ['structure_unresolved'], document)
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertEqual(len([item for item in mapping['items'] if item['kind'] == 'table']), 1)
        self.assertLess(document.index(b'Before table'), document.index(b'| Code'))
        self.assertLess(document.index(b'| Code'), document.index(b'After table'))
        for block in page['blocks']:
            self.assertTrue(document[slice(*block['byte_range'])].decode('utf-8'))
        for item in mapping['items']:
            if item['kind'] == 'text':
                self.assertTrue(document[slice(*item['byte_range'])].decode('utf-8'))

    def test_column_order_conflict_keeps_native_order_with_a_notice(self):
        # Printed row by row where the columns read top to bottom: the first pass cannot verify an order, and the
        # column order a valid second opinion once settled is not taken either (Spec 0006 R6).
        printed = [line('A heading spanning both body columns', 20, 180), line('Left top', 20, 150),
                   line('Right top', 120, 150), line('Left bottom', 20, 120), line('Right bottom', 120, 120)]
        self.source.write_bytes(make_pdf([line('Easy page', 20, 160), ' '.join(printed)]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertEqual([words.split() for words in list(extraction)[1].text.splitlines()],
                             [['A', 'heading', 'spanning', 'both', 'body', 'columns'], ['Left', 'top', 'Right', 'top'],
                              ['Left', 'bottom', 'Right', 'bottom']])
        from liteparse import LiteParse
        parser = LiteParse(ocr_enabled=False, quiet=True, extract_blocks=True, normalize_punctuation=False,
                           keep_headers_footers=True, preserve_very_small_text=True)
        page = next(p for batch in parser.parse_batches(self.source.read_bytes(), batch_size=16)
                    for p in batch.result.pages if p.page_num == 2)
        body, = [block for block in page.blocks if block.text_item_indices[1:]]
        self.assertLess(page.text_items[body.text_item_indices[0]].x, page.text_items[body.text_item_indices[1]].x)
        self.assertEqual([page.text_items[k].text for k in body.text_item_indices],
                         ['Left top', 'Right top', 'Left bottom', 'Right bottom'])  # read by rows, not by columns
        report = self.convert()
        self.assertEqual((report['status'], [p['status'] for p in report['pages']]), ('partial', ['text', 'partial']))
        page = report['pages'][1]
        self.assertEqual((page['method'], page['issues'], page['engines']),
                         ('native', ['structure_unresolved'], ['pdfium', 'liteparse']))
        document = (self.output / 'document.md').read_bytes()
        self.assertIn(b'*Conversion notice (PDF page 2): the reading order could not be verified; '
                      b'text outside verified tables follows the order '
                      b'stored in the PDF, which can differ from the printed order.*',
                      document)
        order = [value.encode() for value in ('A heading spanning both body columns', 'Left top', 'Right top',
                                               'Left bottom', 'Right bottom')]
        positions = [document.index(value) for value in order]
        self.assertEqual(positions, sorted(positions))  # as printed, row by row: not the left column, then the right
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertEqual(mapping['coverage']['pages'][1],
                         {'pdf_page': 2, 'status': 'partial', 'method': 'native', 'issues': ['structure_unresolved']})
        for value in order:
            self.assertEqual(document.count(value), 1)
            self.assertTrue(any(value in document[slice(*item['byte_range'])] and item['locations'] == [{'pdf_page': 2}]
                                for item in mapping['items'] if item['kind'] == 'text'))

    def test_numeric_first_row_or_repeated_header_number_is_not_a_table(self):
        cases = {
            'numeric': [['9', '7', '5', '3', '1'], ['8', '6', '4', '2', '0'],
                        ['7', '5', '3', '1', '9']],
            'repeated number': [['Speed 1:', '0', 'PWM 1:', '0'], ['Fast', '2', 'Pulse', '3'],
                                ['Slow', '4', 'Level', '5']],
        }
        for name, rows in cases.items():
            with self.subTest(name=name):
                self.output = self.root / name
                columns = [15 + 175 * n / len(rows[0]) for n in range(len(rows[0]) + 1)]
                rules = [f'{columns[0]} {y} m {columns[-1]} {y} l S' for y in (170, 145, 120, 95)]
                rules += [f'{x} 95 m {x} 170 l S' for x in columns]
                cells = [line(value, columns[i] + 2, y, 7) for row, y in zip(rows, (155, 130, 105), strict=True)
                         for i, value in enumerate(row)]
                self.source.write_bytes(make_pdf([' '.join(rules + cells)]))
                report = self.convert()
                document = (self.output / 'document.md').read_bytes()
                mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                self.assert_disputed(report['pages'][0], ['structure_unresolved', 'table_unresolved'], document)
                self.assertFalse([item for item in mapping['items'] if item['kind'] == 'table'])
                self.assertFalse(list(self.output.glob('tables/*.csv')))
                for value in {value for row in rows for value in row}:
                    self.assertIn(value.encode(), document)

    def test_good_table_is_kept_on_a_disputed_page_in_either_order(self):
        from knowflake_convert import tables
        from knowflake_convert.conversion import _open_document, extract_page

        for bad_name, bad in [('missing header', BAD), ('empty cell', EMPTY)]:
            for good_first in (True, False):
                with self.subTest(bad=bad_name, good_first=good_first):
                    self.output = self.root / f'{bad_name}-{good_first}'
                    rows = (GOOD, bad) if good_first else (bad, GOOD)
                    content = ' '.join((bold_table(rows[0], 370), line('Words between them', 15, 285, 8),
                                        bold_table(rows[1], 252), line('Closing words of this page', 15, 30, 8)))
                    self.source.write_bytes(bold_pdf(content))
                    verdicts = []
                    verify = tables._verify

                    def record(rects, box, native, corroboration, header=None, *, verify=verify, verdicts=verdicts):
                        result = verify(rects, box, native, corroboration, header)
                        verdicts.append((box[3], result is not None))
                        return result

                    with mock.patch.object(tables, '_verify', side_effect=record):
                        report = self.convert()
                    self.assertEqual([v for _, v in sorted(verdicts, reverse=True)],
                                     [good_first, not good_first])
                    page = report['pages'][0]
                    document = (self.output / 'document.md').read_bytes()
                    self.assert_disputed(page, ['structure_unresolved', 'table_unresolved'], document)
                    notices = b' '.join(document[slice(*block['byte_range'])].lower()
                                        for block in page['blocks'] if block['kind'] == 'notice')
                    self.assertIn(b'a table', notices)
                    self.assertNotIn(b'every table', notices)
                    self.assertNotIn(b'all tables', notices)
                    mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                    kept = [item for item in mapping['items'] if item['kind'] == 'table']
                    self.assertEqual(len(kept), 1)
                    table = kept[0]
                    self.assertEqual(table['path'], 'tables/0001.csv')
                    self.assertEqual(table['locations'], [{'pdf_page': 1}])
                    self.assertEqual(table['rows'], [{'row': 1, 'locations': [{'pdf_page': 1}]},
                                                     {'row': 2, 'locations': [{'pdf_page': 1}]}])
                    with (self.output / table['path']).open(encoding='utf-8', newline='') as f:
                        self.assertEqual(list(csv.reader(f)), GOOD)
                    self.assertIn(b'| Code | Value | Remark |\n| --- | --- | --- |\n| 001 | -5 | tea |\n| 002 | +8 | milk |', document)
                    for row in bad:
                        for value in row:
                            if value:
                                self.assertIn(value.encode(), document)
                    self.assertIn(b'Words between them', document)
                    self.assertIn(b'Closing words of this page', document)
                    source = _open_document(self.source.read_bytes())
                    native = extract_page(source, 0).text.encode('utf-8')
                    source.close()
                    covered = []
                    for block in page['blocks']:
                        rendered = document[slice(*block['byte_range'])].decode('utf-8')
                        self.assertTrue(rendered)
                        ranges = block['native_byte_ranges'] or []
                        source_text = ''.join(native[slice(*r)].decode('utf-8') for r in ranges)
                        if block['kind'] == 'table':
                            table_lines = rendered.splitlines()
                            rendered = ''.join(table_lines[:1] + table_lines[2:]).replace('|', '')
                        if block['kind'] in ('table', 'text'):
                            self.assertEqual(''.join(source_text.split()), ''.join(rendered.split()))
                        for start, end in ranges:
                            self.assertTrue(native[start:end].decode('utf-8'))
                            covered.extend(range(start, end))
                    nonspace = {i for i, byte in enumerate(native) if chr(byte).strip()}
                    self.assertEqual(len(covered), len(set(covered)))
                    self.assertEqual(set(covered) & nonspace, nonspace)
                    for value in (b'Words between them', b'Closing words of this page'):
                        self.assertTrue(any(value in b''.join(native[slice(*r)] for r in block['native_byte_ranges'] or [])
                                            for block in page['blocks'] if block['kind'] == 'text'))
                    for item in mapping['items']:
                        if item['kind'] == 'text':
                            self.assertTrue(document[slice(*item['byte_range'])].decode('utf-8'))

    def test_invalid_bold_headers_leave_their_tables_as_text(self):
        cases = [([['9', '7', '5'], ['IOx', 'IOy', 'IOz'], ['GND', 'VCC', 'NC']], (15, 70, 120, 190)),
                 ([['Speed 1:', '0', 'PWM 1:', '0'], ['Speed 2:', '10', 'PWM 2:', '1'],
                   ['Speed 3:', '20', 'PWM 3:', '2']], (15, 60, 105, 150, 190))]
        for number, (rows, xs) in enumerate(cases):
            with self.subTest(case=number):
                self.output = self.root / f'header-{number}'
                self.source.write_bytes(bold_pdf(bold_table(rows, 370, xs) + ' ' + line('Closing words', 15, 300, 8)))
                report = self.convert()
                page = report['pages'][0]
                mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                self.assertFalse([item for item in mapping['items'] if item['kind'] == 'table'])
                self.assertFalse(list(self.output.glob('tables/*.csv')))
                document = (self.output / 'document.md').read_bytes()
                self.assert_disputed(page, ['structure_unresolved', 'table_unresolved'], document)
                for row in rows:
                    for value in row:
                        self.assertIn(value.encode(), document)

    def test_good_table_is_kept_beside_numeric_header_table(self):
        numeric = [['9', '7', '5'], ['IOx', 'IOy', 'IOz'], ['GND', 'VCC', 'NC']]
        content = ' '.join((bold_table(GOOD, 370), line('Words between them', 15, 285, 8),
                            bold_table(numeric, 252)))
        self.source.write_bytes(bold_pdf(content))
        report = self.convert()
        self.assert_disputed(report['pages'][0], ['structure_unresolved', 'table_unresolved'],
                             (self.output / 'document.md').read_bytes())
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        tables = [item for item in mapping['items'] if item['kind'] == 'table']
        self.assertEqual([item['path'] for item in tables], ['tables/0001.csv'])
        with (self.output / 'tables/0001.csv').open(encoding='utf-8', newline='') as f:
            self.assertEqual(list(csv.reader(f)), GOOD)
        document = (self.output / 'document.md').read_bytes()
        for row in numeric:
            for value in row:
                self.assertIn(value.encode(), document)

    def test_table_that_ends_between_two_rows_is_kept_as_text(self):
        """Two printed tables with the same columns that the parsers propose as one (C4d 5)."""
        from knowflake_convert import tables
        upper = [['Bit number', 'Meaning', 'State of output'], ['16', 'reserved', 'off'], ['17', 'output', 'on']]
        lower = [['Drive type', 'Pins', 'Plug'], ['A1', '9', 'CN3'], ['A2', '13', 'CN4']]
        for drawn, gap in ((False, 4), (True, 2)):
            for native_order in (False, True):
                with self.subTest(drawn=drawn, gap=gap, native_order=native_order):
                    self.output = self.root / f'ends-{drawn}-{native_order}'
                    content = ' '.join(('0.5 w', bold_table(upper, 370), bold_table(lower, 370 - 48 - gap)))
                    if native_order:
                        content += ' ' + bold_table(BAD, 200)
                    self.source.write_bytes(bold_pdf(content))
                    verified, verify = [], tables._verify

                    def record(*args, verify=verify, verified=verified, **options):
                        result = verify(*args, **options)
                        verified.append(result and result['rows'])
                        return result

                    # without drawn candidates LiteParse alone proposes the table, as where the page boxes differ
                    ruled = contextlib.nullcontext() if drawn else mock.patch.object(
                        tables.RuledTables, 'candidates', return_value=None)
                    with ruled, mock.patch.object(tables, '_verify', side_effect=record):
                        report = self.convert()
                    self.assertIn(upper + lower, verified)  # every other check passes
                    page = report['pages'][0]
                    self.assertFalse(list(self.output.glob('tables/*.csv')))
                    document = (self.output / 'document.md').read_bytes()
                    self.assert_disputed(page, ['structure_unresolved', 'table_unresolved'], document)
                    for row in upper + lower:
                        for value in row:
                            self.assertIn(value.encode(), document)

    def test_row_separators_of_one_table_are_not_its_end(self):
        table = bold_table(GOOD, 370)
        cells = ' '.join(f'{x + .25} {y + .25} {w - .5} 15.5 re S' for y in (354, 338, 322)
                         for x, w in ((15, 55), (70, 50), (120, 70)))
        text = table[table.index('BT'):]
        cases = {
            'thick line': f'0.5 w {table} 15 352.5 175 3 re f',
            'doubled cell borders': f'0.2 w {cells} {text}',
            'shaded header': f'0.5 w 0.8 g 15 354 175 16 re f 0 g {table}',
            'double line under the header': f'0.4 w {table} 15 353 m 190 353 l S',
        }
        for name, content in cases.items():
            with self.subTest(name=name):
                self.output = self.root / name.replace(' ', '-')
                self.source.write_bytes(bold_pdf(content))
                report = self.convert()
                self.assert_accepted(report['pages'][0])
                with (self.output / 'tables/0001.csv').open(encoding='utf-8', newline='') as f:
                    self.assertEqual(list(csv.reader(f)), GOOD)

    def test_table_cut_inside_its_last_or_first_row_is_kept_as_text(self):
        """LiteParse's table ends inside the last printed cell or starts below the header's first line (C4d 1)."""
        from knowflake_convert import tables
        last = [['Index', 'Object', 'Meaning of the value'], ['6080h', 'VAR', 'Highest motor speed\nUnit: rpm'],
                ['6083h', 'VAR', 'Acceleration\nUnit: rpm/s'], ['6086h', 'VAR', 'Selection\n-1: S-curve\n0: Linear']]
        header = [['Index', 'Object', 'Largest\nvalue of the drive'], ['6080h', 'VAR', '15 rpm'],
                  ['6083h', 'VAR', '25 rpm'], ['6084h', 'VAR', '35 rpm'], ['6086h', 'VAR', '45 rpm']]
        key = [['Drive\nindex', 'Kind', 'Value of the drive'], *header[1:]]

        def cut(pages):  # with column lines LiteParse itself reads these cells whole
            page, = pages
            items = page.text_items

            def left(indices):
                return [i for i in indices if items[i].text not in ('0: Linear', 'Drive')]

            def shorten(cell):
                kept = left(cell.text_item_indices)
                return dataclasses.replace(cell, text=' '.join(items[i].text for i in kept),
                                           text_item_indices=kept, bbox=None)

            return [dataclasses.replace(page, blocks=[
                block if block.kind != 'table' else dataclasses.replace(
                    block, header=[shorten(cell) for cell in block.header],
                    rows=[[shorten(cell) for cell in row] for row in block.rows],
                    text_item_indices=left(block.text_item_indices)) for block in page.blocks])]

        cases = {
            'last cell, full grid in another page frame': (last, '\n0: Linear', True, True),
            'last cell, lines between rows': (last, '\n0: Linear', True, False),
            'last cell, no lines': (last, '\n0: Linear', False, False),
            'header, full grid in another page frame': (key, 'Drive\n', True, True),
            'header, lines between rows': (header, 'Largest\n', True, False),
            'header, no lines': (header, 'Largest\n', False, False),
        }
        for name, (rows, outside, across, down) in cases.items():
            with self.subTest(name=name):
                self.output = self.root / name.replace(' ', '-')
                content = ' '.join((lined_table(rows, 380, across, down), line('Words between them', 15, 260, 8),
                                    lined_table(GOOD, 230)))
                self.source.write_bytes(bold_pdf(content, media=200.22))
                verified, verify = [], tables._verify

                def record(*args, verify=verify, verified=verified, **options):
                    result = verify(*args, **options)
                    verified.append(result and result['rows'])
                    return result

                with (self.transform_first_pass(cut) if down else contextlib.nullcontext(),
                      mock.patch.object(tables, '_verify', side_effect=record)):
                    report = self.convert()
                part = [[value.replace(outside, '').replace('\n', ' ') for value in row] for row in rows]
                self.assertIn(part, verified)  # every other check passes
                written = []
                for path in sorted(self.output.glob('tables/*.csv')):
                    with path.open(encoding='utf-8', newline='') as f:
                        written.append(list(csv.reader(f)))
                self.assertEqual(written, [GOOD])
                page = report['pages'][0]
                raw = (self.output / 'document.md').read_bytes()
                self.assert_disputed(page, ['structure_unresolved', 'table_unresolved'], raw)
                document = raw.decode('utf-8')
                for text in (text for row in rows for value in row for text in value.split('\n')):
                    self.assertIn(text, document)

    def test_drawn_table_that_runs_on_past_its_outer_lines_is_kept_as_text(self):
        """A row at a page break has no outer line, so no drawn cell: the grid ends before it (C4d 1)."""
        from knowflake_convert import tables
        rows, xs = [['Raw', 'Measured'], ['-10', '-9.93'], ['-8', '-7.95']], (15, 100, 190)
        closed = lined_table(rows, 370, xs=xs)  # lines at 370, 354, 338 and 322

        def columns(top, bottom):
            return ' '.join(f'{x} {top} m {x} {bottom} l S' for x in xs)

        cases = {
            'open last row': (322, 306, line('-9', 20, 311, 8) + ' ' + line('-8.83', 105, 311, 8), False),
            'open row above the header': (386, 370, line('Unit V', 20, 375, 8) + ' ' + line('Port 1', 105, 375, 8), False),
            'open lines without text': (322, 306, '', True),
            'paragraph at the closed grid': (370, 322, line('This paragraph follows directly.', 15, 314, 8), True),
        }
        for name, (top, bottom, text, kept) in cases.items():
            content = ' '.join((closed, columns(370, 322), columns(top, bottom), text))
            for native_order in (False, True):
                with self.subTest(name=name, native_order=native_order):
                    self.output = self.root / f'{name}-{native_order}'.replace(' ', '-')
                    self.source.write_bytes(bold_pdf(content + (' ' + bold_table(BAD, 200) if native_order else '')))
                    verified, verify = [], tables._verify

                    def record(*args, verify=verify, verified=verified, **options):
                        result = verify(*args, **options)
                        verified.append(result and result['rows'])
                        return result

                    with mock.patch.object(tables, '_verify', side_effect=record):
                        report = self.convert()
                    self.assertIn(rows, verified)  # every other check passes
                    written = []
                    for path in sorted(self.output.glob('tables/*.csv')):
                        with path.open(encoding='utf-8', newline='') as f:
                            written.append(list(csv.reader(f)))
                    self.assertEqual(written, [rows] if kept else [])
                    page = report['pages'][0]
                    if not kept:
                        document = (self.output / 'document.md').read_bytes()
                        self.assert_disputed(page, ['structure_unresolved', 'table_unresolved'], document)
                        for value in (value for row in rows for value in row):
                            self.assertIn(value.encode(), document)
                    elif not native_order:  # the kept table leaves nothing to dispute
                        self.assert_accepted(page)

    def test_table_complete_at_both_edges_is_kept(self):
        rows = [['Index', 'Object', 'Meaning of the value'], ['6080h', 'VAR', 'Highest motor speed\nUnit: rpm'],
                ['6083h', 'VAR', 'Acceleration\nUnit: rpm/s'], ['6086h', 'VAR', 'Selection\n-1: S-curve']]  # ends at 276
        cases = {
            'last cell of several lines': lined_table(rows, 370),
            'full grid in another page frame': lined_table(rows, 370, down=True),
            'caption and paragraph at the lines': ' '.join((
                line('Table 1: Objects of the drive', 15, 373, 8), lined_table(rows, 370),
                line('This paragraph follows the closing line.', 15, 268, 8))),
            'no lines, paragraph below': ' '.join((
                lined_table(rows, 370, across=False), line('This paragraph follows the table.', 15, 248, 8))),
        }
        for name, content in cases.items():
            with self.subTest(name=name):
                self.output = self.root / name.replace(' ', '-')
                self.source.write_bytes(bold_pdf(content, media=200.22))
                report = self.convert()
                self.assert_accepted(report['pages'][0])
                with (self.output / 'tables/0001.csv').open(encoding='utf-8', newline='') as f:
                    self.assertEqual(list(csv.reader(f)), [[value.replace('\n', ' ') for value in row] for row in rows])

    def test_table_is_kept_when_the_first_pass_block_lost_an_item(self):
        """A verified table replaces its own text even where LiteParse's table block does not account for the page (R5)."""
        def omit_item(pages):
            page, = pages
            blocks = [dataclasses.replace(block, text_item_indices=block.text_item_indices[:-1])
                      if block.kind == 'table' else block for block in page.blocks]
            return [dataclasses.replace(page, blocks=blocks)]

        self.source.write_bytes(make_pdf([grid()]))
        with self.transform_first_pass(omit_item):
            report = self.convert()
        page = report['pages'][0]
        document = (self.output / 'document.md').read_bytes()
        self.assert_disputed(page, ['structure_unresolved'], document)
        self.assertEqual([block['kind'] for block in page['blocks']], ['page_marker', 'notice', 'table'])
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        table, = [item for item in mapping['items'] if item['kind'] == 'table']
        self.assertEqual((table['path'], table['locations']), ('tables/0001.csv', [{'pdf_page': 1}]))
        with (self.output / table['path']).open(encoding='utf-8', newline='') as f:
            self.assertEqual(list(csv.reader(f)), [['Code', 'Value', 'Remark'], ['001', '-5', 'cafØ, tea'],
                                                   ['002', '+8', 'say "hi"']])
        self.assertIn('| Code | Value | Remark |\n| --- | --- | --- |\n| 001 | -5 | cafØ, tea |\n'
                      '| 002 | +8 | say "hi" |'.encode('utf-8'), document)

    def test_confirmed_headings_around_good_table_on_disputed_page(self):
        from knowflake_convert import tables
        entries = [('Parent', None, 0, 160), ('Above table', 0, 1, 390), ('Between tables', 0, 1, 275)]
        content = ' '.join((line('Above table', 15, 390, 12), bold_table(GOOD, 365),
                            line('Between tables', 15, 275, 12), bold_table(BAD, 245),
                            line('Closing words', 15, 160, 8)))
        pages = [line('Parent', 20, 160), content]
        with mock.patch('test_conversion.make_pdf', return_value=bold_pdf(pages)):
            self.source.write_bytes(outlined_pdf(entries, pages))
        verdicts, verify = [], tables._verify

        def record(rects, box, native, corroboration, header=None):
            result = verify(rects, box, native, corroboration, header)
            verdicts.append((box[3], result is not None))
            return result

        with mock.patch.object(tables, '_verify', side_effect=record):
            report = self.convert()
        self.assertEqual([v for _, v in sorted(verdicts, reverse=True)], [True, False])
        document = (self.output / 'document.md').read_bytes()
        self.assert_disputed(report['pages'][1], ['structure_unresolved', 'table_unresolved'], document)
        self.assertIn(b'## Above table', document)
        self.assertIn(b'## Between tables', document)
        self.assertIn(b'| Code', document)
        self.assertLess(document.index(b'## Above table'), document.index(b'| Code'))
        self.assertLess(document.index(b'| Code'), document.index(b'## Between tables'))
        self.assertLess(document.index(b'## Between tables'), document.index(b'Min'))

    def test_merged_cell_remains_text_beside_a_kept_table(self):
        from knowflake_convert import tables
        merged = [['Unit', 'Limit', 'Name'], ['', '1', 'low'], ['', '2', 'high']]
        lower = bold_table(merged, 252).replace('15 220 m 190 220 l S', '70 220 m 190 220 l S')
        lower += ' ' + line('003', 20, 219, 8)
        content = ' '.join((bold_table(GOOD, 370), line('Words between them', 15, 285, 8), lower))
        self.source.write_bytes(bold_pdf(content))
        verdicts, verify = [], tables._verify

        def record(rects, box, native, corroboration, header=None):
            result = verify(rects, box, native, corroboration, header)
            verdicts.append((box[3], result is not None))
            return result

        with mock.patch.object(tables, '_verify', side_effect=record):
            report = self.convert()
        self.assertEqual([v for _, v in sorted(verdicts, reverse=True)], [True, False])
        document = (self.output / 'document.md').read_bytes()
        self.assert_disputed(report['pages'][0], ['structure_unresolved', 'table_unresolved'], document)
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        kept = [item for item in mapping['items'] if item['kind'] == 'table']
        self.assertEqual(len(kept), 1)
        with (self.output / kept[0]['path']).open(encoding='utf-8', newline='') as f:
            self.assertEqual(list(csv.reader(f)), GOOD)
        for value in ('Unit', 'Limit', 'Name', '003', 'low', 'high'):
            self.assertIn(value.encode(), document)

    def test_overlapping_proposed_tables_are_not_kept(self):
        from knowflake_convert import tables
        content = ' '.join((bold_table(GOOD, 370), line('Words between them', 15, 285, 8), bold_table(BAD, 252)))
        self.source.write_bytes(bold_pdf(content))

        def duplicate_proposal(pages):
            page, = pages
            first = next(block for block in page.blocks if block.kind == 'table')
            return [dataclasses.replace(page, blocks=[*page.blocks, dataclasses.replace(first)])]

        for name, transform in (('alone', None), ('duplicated', duplicate_proposal)):
            with self.subTest(proposal=name):
                self.output = self.root / name
                verdicts, verify = [], tables._verify

                def record(rects, box, native, corroboration, header=None, verify=verify, verdicts=verdicts):
                    result = verify(rects, box, native, corroboration, header)
                    verdicts.append((box[3], result is not None))
                    return result

                with (self.transform_first_pass(transform) if transform else contextlib.nullcontext(),
                      mock.patch.object(tables, '_verify', side_effect=record)):
                    report = self.convert()
                # the upper grid passes on its own and the lower one fails, whatever the proposals are
                self.assertEqual([v for _, v in sorted(verdicts, reverse=True)], [True, False])
                document = (self.output / 'document.md').read_bytes()
                self.assert_disputed(report['pages'][0], ['structure_unresolved', 'table_unresolved'], document)
                mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                kept = [item for item in mapping['items'] if item['kind'] == 'table']
                if transform is None:  # the premise: alone, the good table is kept and exactly its CSV is written
                    self.assertEqual(len(kept), 1)
                    with (self.output / kept[0]['path']).open(encoding='utf-8', newline='') as f:
                        self.assertEqual(list(csv.reader(f)), GOOD)
                else:  # a second proposal of the same table leaves neither table kept
                    self.assertFalse(kept)
                    self.assertFalse(list(self.output.glob('tables/*.csv')))
                    for row in GOOD + BAD:
                        for value in row:
                            if value:
                                self.assertIn(value.encode(), document)

    def test_markup_and_hyphen_survive_beside_kept_table(self):
        from knowflake_convert import tables
        content = ' '.join((line('A *star* [note] inter-', 15, 390, 8), line('national words', 15, 380, 8),
                            bold_table(GOOD, 350), line('Words between them', 15, 265, 8),
                            bold_table(BAD, 230)))
        self.source.write_bytes(bold_pdf(content))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertIn('inter\x02national', next(extraction).text)
        verdicts, verify = [], tables._verify

        def record(rects, box, native, corroboration, header=None):
            result = verify(rects, box, native, corroboration, header)
            verdicts.append((box[3], result is not None))
            return result

        with mock.patch.object(tables, '_verify', side_effect=record):
            report = self.convert()
        self.assertEqual([v for _, v in sorted(verdicts, reverse=True)], [True, False])
        document = (self.output / 'document.md').read_bytes()
        self.assert_disputed(report['pages'][0], ['structure_unresolved', 'table_unresolved'], document)
        self.assertNotIn(b'\x02', document)
        self.assertIn(b'\\*star\\* \\[note\\] inter-\nnational words', document)
        self.assertIn(b'| Code', document)

    def test_interleaved_native_text_disqualifies_only_its_table(self):
        grid_text = bold_table(GOOD, 370)
        cut = grid_text.rindex('BT', 0, grid_text.index('(002)'))
        grid_text = grid_text[:cut] + line('Stored in between', 15, 300, 8) + ' ' + grid_text[cut:]
        self.source.write_bytes(bold_pdf(grid_text + ' ' + bold_table(BAD, 280)))
        from knowflake_convert import tables
        verify, verdicts = tables._verify, []

        def record(rects, box, native, corroboration, header=None):
            result = verify(rects, box, native, corroboration, header)
            verdicts.append((box[3], result is not None))
            return result

        with mock.patch.object(tables, '_verify', side_effect=record):
            report = self.convert()
        self.assertEqual([v for _, v in sorted(verdicts, reverse=True)], [True, False])
        document = (self.output / 'document.md').read_bytes()
        self.assert_disputed(report['pages'][0], ['structure_unresolved', 'table_unresolved'], document)
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertFalse([item for item in mapping['items'] if item['kind'] == 'table'])
        self.assertFalse(list(self.output.glob('tables/*.csv')))
        for row in GOOD + BAD:
            for value in row:
                if value:
                    self.assertIn(value.encode(), document)
        self.assertIn(b'Stored in between', document)

    def test_csv_numbering_across_pages_ignores_unclear_tables(self):
        other = [['Pin', 'Level', 'Signal'], ['11', '24', 'red'], ['12', '48', 'blue']]
        third = [['Port', 'Mode', 'State'], ['21', '12', 'open'], ['22', '36', 'closed']]
        for unclear in (False, True):
            with self.subTest(unclear=unclear):
                self.output = self.root / f'numbering-{unclear}'
                if unclear:
                    first = ' '.join((bold_table(GOOD, 385), line('First gap', 15, 315, 8),
                                      bold_table(BAD, 290), line('Second gap', 15, 220, 8),
                                      bold_table(other, 195)))
                else:
                    first = ' '.join((bold_table(GOOD, 370), line('Words between them', 15, 285, 8),
                                      bold_table(other, 252)))
                self.source.write_bytes(bold_pdf([first, bold_table(third, 370)]))
                from knowflake_convert import tables as table_engine
                verify, verdicts = table_engine._verify, []

                def record(rects, box, native, corroboration, header=None, *, verify=verify, verdicts=verdicts):
                    result = verify(rects, box, native, corroboration, header)
                    verdicts.append(result is not None)
                    return result

                with mock.patch.object(table_engine, '_verify', side_effect=record):
                    report = self.convert()
                self.assertEqual(verdicts, [True, False, True, True] if unclear else [True, True, True])
                self.assertEqual((report['pages'][0]['status'], report['pages'][0]['issues']),
                                 ('partial', ['structure_unresolved', 'table_unresolved']) if unclear else ('text', []))
                self.assert_accepted(report['pages'][1])
                mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                tables = [item for item in mapping['items'] if item['kind'] == 'table']
                self.assertEqual([item['path'] for item in tables],
                                 ['tables/0001.csv', 'tables/0002.csv', 'tables/0003.csv'])
                self.assertEqual([item['locations'] for item in tables],
                                 [[{'pdf_page': 1}], [{'pdf_page': 1}], [{'pdf_page': 2}]])
                for item, expected in zip(tables, (GOOD, other, third), strict=True):
                    with (self.output / item['path']).open(encoding='utf-8', newline='') as f:
                        self.assertEqual(list(csv.reader(f)), expected)

    def test_long_document_first_pass_covers_last_pages(self):
        self.source.write_bytes(make_pdf([line(f'Page {n:04d} text', 20, 160) for n in range(1, 1002)]))
        report = self.convert()
        self.assertEqual(report['status'], 'ok')  # every physical page is first-pass accepted
        self.assertEqual(report['page_count'], 1001)
        document = (self.output / 'document.md').read_bytes()
        for number in (1000, 1001):
            page = report['pages'][number - 1]
            self.assertEqual((page['status'], page['issues']), ('text', []))
            self.assertIn('liteparse', page['engines'])
            self.assertTrue(any(f'Page {number:04d} text'.encode() in document[slice(*b['byte_range'])]
                                for b in page['blocks']))

    def test_dropped_first_pass_page_keeps_native_text_without_liteparse_provenance(self):
        self.source.write_bytes(make_pdf([line('First page', 20, 160), ' '.join((line('Late native value 150 kB', 20, 160),
                                                                                  line('Native lower text', 20, 130)))]))
        with self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2]):
            report = self.convert()
        self.assertEqual((report['status'], report['pages'][0]['status']), ('partial', 'text'))
        page = report['pages'][1]
        self.assertEqual((page['status'], page['method'], page['issues'], page['engines']),
                         ('partial', 'native', ['structure_unresolved'], ['pdfium']))
        document = (self.output / 'document.md').read_bytes()
        self.assertEqual([block['kind'] for block in page['blocks']], ['page_marker', 'notice', 'text'])
        self.assertIn(b'*Conversion notice (PDF page 2): the reading order could not be verified; '
                      b'text outside verified tables follows the order '
                      b'stored in the PDF, which can differ from the printed order.*',
                      document)
        block = page['blocks'][2]
        self.assertEqual(document[slice(*block['byte_range'])], b'Late native value 150 kB\nNative lower text')
        self.assertEqual(block['box'], [0, 0, 200, 200])
        self.assertIsNone(block['native_byte_ranges'])  # the whole native text: no exact byte-for-byte range
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertEqual(mapping['coverage']['pages'][1]['status'], 'partial')
        self.assertIn(block['byte_range'], [item['byte_range'] for item in mapping['items']
                                            if item['locations'] == [{'pdf_page': 2}]])

    def test_document_engines_omit_first_pass_when_no_page_returned(self):
        self.source.write_bytes(make_pdf([line('Only page', 20, 160)]))
        with self.transform_first_pass(lambda pages: []):
            report = self.convert()
        self.assert_disputed(report['pages'][0], ['structure_unresolved'], (self.output / 'document.md').read_bytes())
        self.assertNotIn('liteparse', [engine['name'] for engine in report['engines']])

    def test_mixed_document_publishes_every_page_without_models(self):
        """An accepted, a dropped, an excluded-table and an order-conflict page in one conversion (Spec 0006 R6)."""
        conflict = ' '.join((line('CPU 200 kB', 20, 160), line('Last lower text', 20, 130),
                             line('Right upper', 110, 160), line('Right lower', 110, 130)))
        self.source.write_bytes(make_pdf([
            line('Easy first page 10 V', 20, 160), line('Easy second page 20 V', 20, 160),
            ' '.join((line('Late native value 150 kB', 20, 160), line('Native lower text', 20, 130))),
            grid(variant='missing_parent'), conflict]))
        pages = [  # status, issues, engines that ran
            ('text', [], ['pdfium', 'liteparse']),
            ('text', [], ['pdfium', 'liteparse']),
            ('partial', ['structure_unresolved'], ['pdfium']),  # LiteParse returned no page: native text only
            ('partial', ['structure_unresolved', 'table_unresolved'], ['pdfium', 'liteparse', 'pdfplumber']),
            ('partial', ['structure_unresolved'], ['pdfium', 'liteparse'])]
        native = {3: ('Late native value 150 kB', 'Native lower text'),
                  4: ('Min', 'Max', '001', '-5', 'cafØ, tea', '002', '+8', 'say "hi"', 'Limits'),
                  5: ('CPU 200 kB', 'Last lower text', 'Right upper', 'Right lower')}  # as printed
        previous = None
        for number, artifacts in enumerate((None, '', str(self.root / 'missing-models'))):
            with self.subTest(artifacts=artifacts):
                self.output = self.root / f'reading-{number}'
                with mock.patch.dict(os.environ):
                    os.environ.pop('DOCLING_ARTIFACTS_PATH', None)  # ignored whatever its value (Spec 0006 R6)
                    if artifacts is not None:
                        os.environ['DOCLING_ARTIFACTS_PATH'] = artifacts
                    with (self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 3]),
                          self.offline()):  # a dropped and an order-conflict page: neither may touch the network
                        report = self.convert()
                self.assertEqual((report['schema_version'], report['status'], report['page_count']), (1, 'partial', 5))
                self.assertEqual([engine['name'] for engine in report['engines']],
                                 ['pdfium', 'liteparse', 'pdfplumber'])
                for page, (status, issues, engines) in zip(report['pages'], pages, strict=True):
                    with self.subTest(pdf_page=page['pdf_page']):
                        self.assertEqual((page['status'], page['method'], page['issues'], page['engines']),
                                         (status, 'native', issues, engines))
                document = (self.output / 'document.md').read_bytes()
                mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                self.assertEqual([p['status'] for p in mapping['coverage']['pages']],
                                 ['text', 'text', 'partial', 'partial', 'partial'])
                self.assertFalse(any(item['kind'] == 'table' for item in mapping['items']))
                self.assertFalse(list(self.output.glob('tables/*.csv')))
                for number, values in native.items():
                    order = [value.encode('utf-8') for value in values]
                    for value in order:
                        self.assertEqual(document.count(value), 1)
                    positions = [document.index(value) for value in order]
                    self.assertEqual(positions, sorted(positions))  # complete, once, in native order
                    page = report['pages'][number - 1]
                    native_blocks = [block for block in page['blocks'] if block['method'] == 'native']
                    for value in order:
                        self.assertTrue(any(value in document[slice(*block['byte_range'])] for block in native_blocks),
                                        f'{value!r} is not given by a native block of page {number}')
                        self.assertTrue(any(value in document[slice(*item['byte_range'])]
                                            and item['locations'] == [{'pdf_page': number}]
                                            for item in mapping['items'] if item['kind'] == 'text'))
                for number in (3, 4, 5):
                    page = report['pages'][number - 1]
                    notices = [document[slice(*block['byte_range'])] for block in page['blocks']
                               if block['method'] == 'generated' and block['kind'] == 'notice']
                    self.assertIn(f'*Conversion notice (PDF page {number}): the reading order could not be verified; '
                                  'text outside verified tables follows the order '
                                  'stored in the PDF, which can differ from the printed order.*'.encode(), notices)
                    for block in page['blocks']:
                        self.assertIn('box', block)
                        self.assertIn('native_byte_ranges', block)
                        if block['box'] is not None:
                            left, bottom, right, top = block['box']
                            self.assertTrue(0 <= left < right <= 200 and 0 <= bottom < top <= 200)
                current = (document, (self.output / 'mapping.json').read_bytes(),
                           (self.output / 'report.json').read_bytes())
                if previous is not None:
                    self.assertEqual(current, previous)
                previous = current

    def test_line_end_hyphen_first_pass_preserves_text_and_native_ranges(self):
        self.source.write_bytes(make_pdf([line('inter-', 20, 160) + ' ' + line('national', 20, 148)]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            native = next(extraction).text
        self.assertEqual(native, 'inter\x02national')
        report = self.convert()  # a line-end hyphen alone leaves the page accepted
        self.assert_accepted(report['pages'][0])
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

    def test_line_end_hyphen_in_native_order_fallback(self):
        self.source.write_bytes(make_pdf([line('inter-', 20, 160) + ' ' + line('national', 20, 148)]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertEqual(next(extraction).text, 'inter\x02national')
        with self.transform_first_pass(lambda pages: []):
            report = self.convert()
        page = report['pages'][0]
        self.assertEqual((page['status'], page['issues']), ('partial', ['structure_unresolved']))
        document = (self.output / 'document.md').read_bytes()
        self.assertIn(b'the reading order could not be verified; '
                      b'text outside verified tables follows the order '
                      b'stored in the PDF, which can differ from the printed order', document)
        self.assertIn(b'inter-\nnational', document)
        self.assertNotIn(b'\x02', document)

    def test_line_end_hyphen_in_table_cell(self):
        content = grid().replace(line(r'caf\351, tea', 125, 130, 8),
                                 line('inter-', 125, 135, 8) + ' ' + line('national', 125, 125, 8))
        self.source.write_bytes(make_pdf([content]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertIn('inter\x02national', next(extraction).text)
        report = self.convert()
        page = report['pages'][0]
        document = (self.output / 'document.md').read_bytes()
        self.assert_disputed(page, ['structure_unresolved', 'table_unresolved'], document)  # wrapped cells
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertFalse(any(item['kind'] == 'table' for item in mapping['items']))
        self.assertFalse((self.output / 'tables').exists())
        self.assertIn(b'inter-\nnational', document)
        self.assertNotIn(b'\x02', document)

    def test_hyphen_ending_a_table_row_stays_in_its_cell(self):
        import csv

        self.source.write_bytes(make_pdf([grid().replace(line(r'caf\351, tea', 125, 130, 8),
                                                         line('tea-', 125, 130, 8))]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertIn('tea\x02002', next(extraction).text)
        report = self.convert()
        self.assert_accepted(report['pages'][0])
        with (self.output / 'tables' / '0001.csv').open(encoding='utf-8', newline='') as table:
            self.assertEqual(list(csv.reader(table))[1:], [['001', '-5', 'tea-'], ['002', '+8', 'say "hi"']])
        self.assertNotIn(b'\x02', (self.output / 'document.md').read_bytes())

    def test_line_end_hyphen_ranges_stay_unknown_when_not_unique(self):
        # Two line-end hyphens in a row; "aligned" also stands alone further down.
        self.source.write_bytes(make_pdf([' '.join((line('A well-', 20, 175), line('known self-', 20, 163),
                                                    line('aligned', 20, 151), line('aligned', 20, 100)))]))
        report = self.convert()
        self.assert_accepted(report['pages'][0])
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

                with self.transform_first_pass(damage):
                    page = self.convert()['pages'][0]
                document = (self.output / 'document.md').read_bytes()
                self.assertEqual((page['status'], page['issues']),
                                 ('text', []) if accepted else ('partial', ['structure_unresolved']))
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
                report = self.convert()
                # The authored code 2 is in no encoding: the page says so, and its structure is still accepted.
                self.assertEqual((report['pages'][0]['status'], report['pages'][0]['issues']),
                                 ('partial', ['unmapped_characters']))
                document = (self.output / 'document.md').read_bytes()
                blocks = [b for b in report['pages'][0]['blocks'] if b['method'] == 'native']
                self.assertEqual([document[slice(*b['byte_range'])] for b in blocks], expected)
                self.assertEqual([b['native_byte_ranges'] for b in blocks], ranges)

    def test_item_without_one_native_place_keeps_the_native_lines(self):
        # The parser gives both items the same box, so neither can be told from the other.
        self.source.write_bytes(make_pdf([line(r'VAL\002UE', 20, 180) + ' ' + line('VAL-UE', 20, 140)]))

        def displace(pages):
            first, second = pages[0].text_items
            return [dataclasses.replace(pages[0], text_items=[first, dataclasses.replace(second, y=first.y)])]

        with self.transform_first_pass(displace):
            report = self.convert()
        document = (self.output / 'document.md').read_bytes()
        self.assert_disputed(report['pages'][0], ['structure_unresolved', 'unmapped_characters'], document)
        self.assertIn(b'VAL-\nUE\nVAL-UE', document)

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
        self.assertEqual((page['status'], page['issues']), ('partial', ['structure_unresolved', 'table_unresolved']))
        document = (self.output / 'document.md').read_bytes()
        native, = [document[slice(*b['byte_range'])] for b in page['blocks'] if b['method'] == 'native']
        self.assertEqual(b''.join(native.split()), b'inter-national' + b'1' * len(cells))

    def test_run_of_line_end_hyphens_is_checked_promptly(self):
        # A font may map any glyph to U+0002. Sixty in a row are compared with LiteParse's reading of the line.
        self.source.write_bytes(make_pdf([line('start' + r'\002' * 60 + 'end', 20, 160, 5)]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertEqual(next(extraction).text, 'start' + '\x02' * 60 + 'end')
        previous = signal.signal(signal.SIGALRM, signal.default_int_handler)
        self.addCleanup(signal.signal, signal.SIGALRM, previous)
        self.addCleanup(signal.alarm, 0)
        signal.alarm(20)
        try:
            report = self.convert()
        except KeyboardInterrupt:
            self.fail('the page was not converted within 20 s')
        page = report['pages'][0]
        # LiteParse reads the run as hyphens, so only the unmapped codes are left to report.
        self.assertEqual((page['status'], page['issues']), ('partial', ['unmapped_characters']))
        document = (self.output / 'document.md').read_bytes()
        self.assertNotIn(b'\x02', document)
        block, = [block for block in page['blocks'] if block['method'] == 'native']
        self.assertEqual(document[slice(*block['byte_range'])], b'start-\n' + b'\\-\n' * 59 + b'end')  # hyphen, line end
        self.assertEqual(block['native_byte_ranges'], [[0, 68]])

    def test_textless_rule_and_figure_leave_the_page_accepted(self):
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

                with self.transform_first_pass(add_drawing):
                    report = self.convert(images=True)
                self.assert_accepted(report['pages'][0])
                document = (self.output / 'document.md').read_text(encoding='utf-8')
                self.assertIn('First paragraph', document)
                self.assertIn('Second paragraph', document)
                if kind == 'figure':
                    mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                    self.assertFalse(any(item['kind'] == 'figure' for item in mapping['items']))

    def test_lost_text_item_keeps_the_native_text_with_a_notice(self):
        self.source.write_bytes(make_pdf([line('First paragraph', 20, 175) + ' ' +
                                          line('Second paragraph', 20, 145)]))

        def damage(pages):
            result = []
            for page in pages:
                block = dataclasses.replace(page.blocks[0], text_item_indices=page.blocks[0].text_item_indices[:-1])
                result.append(dataclasses.replace(page, blocks=[block, *page.blocks[1:]]))
            return result

        with self.transform_first_pass(damage):
            report = self.convert()
        document = (self.output / 'document.md').read_bytes()
        self.assert_disputed(report['pages'][0], ['structure_unresolved'], document)
        self.assertIn(b'First paragraph', document)
        self.assertIn(b'Second paragraph', document)

    def test_baseline_fixture_is_a_readable_single_page(self):
        report = inspect_pdf(self.source)
        self.assertEqual((report['status'], report['page_count']), ('ok', 1))
        self.assertEqual(report['source_sha256'], hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertFalse(self.output.exists())

    def test_public_success_persists_report_and_utf8_mapping(self):
        self.assertFalse(self.output.exists())
        self.assert_published(self.convert())

    def test_report_pages_carry_coverage_engines_issues_and_blocks_only(self):
        """Spec 0006 R6 C5: no review field; each page's engines list only the engines that ran."""
        conflict = ' '.join((line('CPU 200 kB', 20, 160), line('Last lower text', 20, 130),
                             line('Right upper', 110, 160), line('Right lower', 110, 130)))
        digital = self.source
        digital.write_bytes(unreadable_page(make_pdf([line('Easy page', 20, 160), conflict, '',
                                                      line('Unreadable page', 20, 160)]), 4))
        scanned = self.root / 'scanned.pdf'
        scanned.write_bytes(scanned_pdf(raster()))
        kinds = [  # document, pdf_page, status, method, issues, engines
            (digital, 1, 'text', 'native', [], ['pdfium', 'liteparse']),
            (digital, 2, 'partial', 'native', ['structure_unresolved'], ['pdfium', 'liteparse']),
            (digital, 3, 'blank', 'native', [], ['pdfium']),
            (digital, 4, 'failed', 'unknown', ['native_text_unavailable'], ['pdfium']),
            (scanned, 1, 'partial', 'mixed', ['visual_content_omitted'], ['pdfium', 'liteparse', 'rapidocr'])]
        folders, reports = {}, {}
        for source in (digital, scanned):  # the digital pages need no OCR; the scan reads its two lines
            self.source = source
            self.output = folders[source] = self.root / source.stem
            with mock.patch.object(RapidOCR, '__call__', controlled_lines(['Limit: -5 to +8 mm', 'Tolerance: ± 3 mm'])):
                reports[source] = self.convert()
        for source, number, status, method, issues, engines in kinds:
            with self.subTest(pdf_page=f'{source.stem}:{number}'):
                page = reports[source]['pages'][number - 1]
                self.assertEqual((page['pdf_page'], page['status'], page['method'], page['issues'], page['engines']),
                                 (number, status, method, issues, engines))
                mapping = json.loads((folders[source] / 'mapping.json').read_text(encoding='utf-8'))
                self.assertEqual(mapping['coverage']['pages'][number - 1],
                                 {'pdf_page': number, 'status': status, 'method': method, 'issues': issues})
                self.assertEqual(set(page), {'pdf_page', 'status', 'method', 'engines', 'issues', 'blocks'})
                for block in page['blocks']:
                    self.assertEqual(set(block), {'kind', 'method', 'byte_range', 'box', 'native_byte_ranges'})
        for report in reports.values():
            self.assertEqual(report['schema_version'], 1)
            self.assertEqual(set(report), {'schema_version', 'kind', 'status', 'source_sha256', 'page_count',
                                           'engines', 'pages', 'assets'})
            self.assertNotIn('docling', [engine['name'] for engine in report['engines']])
            self.assertTrue(all('docling' not in page['engines'] for page in report['pages']))
            self.assertEqual(report['status'], 'partial')
        self.assertEqual([engine['name'] for engine in reports[scanned]['engines']],
                         ['pdfium', 'liteparse', 'rapidocr'])
        document = (folders[digital] / 'document.md').read_bytes()
        self.assertEqual(document.count(b'<!-- pdf_page:'), 4)
        self.assertNotIn(b'Unreadable page', document)  # nothing is invented for a failed page
        self.assertIn(b'*Conversion notice (PDF page 4): native text could not be read; no text is given.*', document)
        self.assertIn(b'*Conversion notice (PDF page 2): the reading order could not be verified; '
                      b'text outside verified tables follows the order '
                      b'stored in the PDF, which can differ from the printed order.*',
                      document)

    def test_second_opinion_leaves_no_error_code_nor_staging_parameter(self):
        """Spec 0006 R6 C3 and C6, and the interface note on #97: ``stage_pdf`` loses ``artifacts_path``."""
        import inspect

        from knowflake_convert import conversion, inspection
        for code in ('docling_unavailable', 'docling_failed'):
            with self.subTest(code=code):
                self.assertNotIn(code, inspection.REMEDIES)
                with self.assertRaises(KeyError):
                    inspection.InspectionError(code)
        self.assertNotIn('docling', ' '.join(inspection.REMEDIES.values()).lower())
        self.assertNotIn('artifacts_path', inspect.signature(conversion.stage_pdf).parameters)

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

    def test_missing_exclusive_rename_fails_before_any_conversion(self):
        def failing(number):
            def rename(*_args):
                ctypes.set_errno(number)
                return -1
            return SimpleNamespace(renameat2=rename, renamex_np=rename)

        folder = self.root / 'folder'
        folder.mkdir()
        original = self.source.read_bytes()
        libcs = {errno.errorcode[n]: failing(n) for n in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP)}
        for case, libc in {**libcs, 'symbol missing': SimpleNamespace()}.items():
            with self.subTest(case=case):
                primitive = SimpleNamespace(CDLL=lambda *a, _libc=libc, **k: _libc, get_errno=ctypes.get_errno)
                with (mock.patch.object(conversion, 'ctypes', primitive),
                      mock.patch.object(conversion, 'stage_pdf', wraps=conversion.stage_pdf) as stage,
                      self.assertRaises(InspectionError) as caught):
                    knowflake_convert.convert_pdf(self.source, output=folder / 'reading')
                self.assertEqual(caught.exception.code, 'output_unavailable')
                stage.assert_not_called()
                self.assertEqual(list(folder.iterdir()), [])
                self.assertEqual(self.source.read_bytes(), original)

    def test_fatal_conversion_keeps_its_cause_in_one_debug_record(self):
        from liteparse import LiteParse
        from liteparse.types import ParseError
        from pdfplumber.utils.exceptions import PdfminerException
        from rapidocr.inference_engine.onnxruntime import ONNXRuntimeError

        def inconsistent(_source, staging, **_kwargs):
            for name in ('document.md', 'mapping.json', 'report.json'):
                (staging / name).write_bytes(b'not JSON')

        image = Image.new('RGB', (1200, 360), 'white')
        ImageDraw.Draw(image).rectangle((100, 100, 500, 250), fill='black')
        scan = scanned_pdf(image)
        # Real damage, no mock: the parser's error quotes a dictionary that names the attachment.
        attached = with_attachment(make_pdf([grid()]))
        catalog = attached.replace(b'/Names << /EmbeddedFiles << /Names [', b'/Names<</EmbeddedFiles<</Names[').replace(
            b'] >> >> >>\nendobj\n20', b'] >> >> /Lang>>\nendobj\n20')  # no value; the xref offsets stay
        previous = int(attached.rsplit(b'startxref\n', 1)[1].splitlines()[0])
        page = re.findall(rb'(?:^|\n)6 0 obj\n(.*?)\nendobj', attached, re.DOTALL)[-1][:-2]
        page += (b' /Annots [<< /Type /Annot /Subtype /FileAttachment /Rect [1 1 9 9] /FS << /Type /Filespec /F ('
                 + NAME + b') /EF << /F 21 0 R >> >> /Name >>] >>')
        damaged = b'6 0 obj\n' + page + b'\nendobj\n'
        annotation = (attached + damaged + b'xref\n6 1\n%010d 00000 n \ntrailer\n<< /Size 22 /Root 1 0 R /Prev %d >>\n'
                      b'startxref\n%d\n%%%%EOF\n' % (len(attached), previous, len(attached) + len(damaged)))
        cases = {
            'parser error': (None, ParseError, [mock.patch.object(
                LiteParse, 'parse_batches', side_effect=ParseError('PRIVATE excerpt'))]),
            'backend error': (None, RuntimeError, [mock.patch.object(
                LiteParse, 'parse_batches', side_effect=RuntimeError('PRIVATE excerpt'))]),
            'inconsistent output': (None, json.JSONDecodeError, [mock.patch.object(
                conversion, 'stage_pdf', side_effect=inconsistent)]),
            'recognition error': (scan, ONNXRuntimeError, [
                mock.patch.object(RapidOCR, '__init__', return_value=None),
                mock.patch.object(RapidOCR, '__call__', side_effect=ONNXRuntimeError('PRIVATE excerpt'))]),
            'damaged catalog': (catalog, PdfminerException, []),
            'damaged annotation': (annotation, PdfminerException, []),
        }
        logger = logging.getLogger('knowflake_convert')
        for case, (data, cause, patches) in cases.items():
            with self.subTest(case=case), contextlib.ExitStack() as stack:
                if data:
                    self.source.write_bytes(data)
                for patch in patches:
                    stack.enter_context(patch)
                with self.assertLogs(logger, 'DEBUG') as logs, self.assertRaises(InspectionError) as caught:
                    self.convert()
                self.assertEqual(caught.exception.code, 'conversion_failed')
                [record] = logs.records
                self.assertEqual(record.levelno, logging.DEBUG)
                [output] = logs.output  # as a handler formats it, traceback and all
                for secret in ('PRIVATE', NAME.decode(), SENTINEL.decode(), str(self.root)):
                    self.assertNotIn(secret, f'{output} {record.__dict__}')
                self.assertNotIn(os.sep, output)
                self.assertIsNone(record.exc_info)
                self.assertIn('conversion_failed', output)
                self.assertIn(f'{cause.__module__}.{cause.__qualname__}', output)
                self.assertRegex(output, r'\n  (conversion|visual)\.py:\d+ in \w+')
                if 'damaged' in case:
                    self.assertIn('pdfminer.psexceptions.PSSyntaxError', output)  # the chain, not only its end
                    self.assertRegex(output, r'\n  tables\.py:\d+ in candidates')
                self.assertFalse(self.output.exists())
        self.assertEqual((logger.level, logger.handlers), (logging.NOTSET, []))

    def test_invalid_source_leaves_destination_available_for_retry(self):
        original = self.source.read_bytes()
        for data, code in ((b'not a PDF', 'invalid_pdf'),):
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

    def test_attachments_preserve_page_content_and_native_ranges(self):
        original = outlined_pdf([('Inventory', None, 0, 190)],
                                [' '.join((line('Inventory', 20, 190, 14), grid())),
                                 line('Second page', 20, 160)])
        self.source.write_bytes(original)
        baseline = self.convert()
        self.assertTrue(all('attachment_omitted' not in page['issues'] for page in baseline['pages']))
        base_document = (self.output / 'document.md').read_bytes()
        base_mapping = json.loads((self.output / 'mapping.json').read_text())
        self.assertIn(b'# Inventory', base_document)
        self.assertTrue(any(item['kind'] == 'table' for item in base_mapping['items']))
        self.output.rename(self.root / 'baseline')
        for kind in ('document', 'annotation', 'both'):
            with self.subTest(kind=kind):
                data = original
                if kind in ('document', 'both'):
                    data = with_attachment(data)
                if kind in ('annotation', 'both'):
                    data = with_annotation(data, b'FileAttachment')
                self.source.write_bytes(data)
                result = self.convert_raised()
                document = (self.output / 'document.md').read_bytes()
                mapping = json.loads((self.output / 'mapping.json').read_text())
                self.assertEqual(mapping['schema_version'], 1)
                affected = {1} if kind == 'document' else {2} if kind == 'annotation' else {1, 2}
                self.assertEqual((result['schema_version'], result['status']), (1, 'partial'))
                for number, (before, after) in enumerate(zip(baseline['pages'], result['pages'], strict=True), 1):
                    self.assertEqual('attachment_omitted' in after['issues'], number in affected)
                    if number in affected:
                        notice = (f'*Conversion notice (PDF page {number}): the PDF carries 1 attached file; '
                                  'it was not opened and its content is not in this copy.*').encode()
                        self.assertEqual(document.count(notice), 1)
                    self.assertEqual(after['status'], 'partial' if number in affected else before['status'])
                    blocks = [b for b in after['blocks'] if not (b['kind'] == 'notice' and
                              b'attached file' in document[slice(*b['byte_range'])])]
                    self.assertEqual(len(blocks), len(before['blocks']))
                    for old, new in zip(before['blocks'], blocks, strict=True):
                        self.assertEqual(base_document[slice(*old['byte_range'])], document[slice(*new['byte_range'])])
                        self.assertEqual({k: v for k, v in old.items() if k != 'byte_range'},
                                         {k: v for k, v in new.items() if k != 'byte_range'})
                notices = [b for page in result['pages'] for b in page['blocks'] if b['kind'] == 'notice'
                           and b'attached file' in document[slice(*b['byte_range'])]]
                stripped = document
                for block in sorted(notices, key=lambda b: b['byte_range'][0], reverse=True):
                    start, end = block['byte_range']
                    stripped = stripped[:start] + stripped[end + 2:]
                self.assertEqual(stripped, base_document)
                base_items = base_mapping['items']
                items = [item for item in mapping['items'] if not (item.get('byte_range') and
                         b'attached file' in document[slice(*item['byte_range'])])]
                self.assertEqual(len(items), len(base_items))
                for old, new in zip(base_items, items, strict=True):
                    self.assertEqual({k: v for k, v in old.items() if k != 'byte_range'},
                                     {k: v for k, v in new.items() if k != 'byte_range'})
                    if 'byte_range' in old:
                        self.assertEqual(base_document[slice(*old['byte_range'])], document[slice(*new['byte_range'])])
                self.assertEqual((self.root / 'baseline/tables/0001.csv').read_bytes(),
                                 (self.output / 'tables/0001.csv').read_bytes())
                self.output.rename(self.root / kind)

    def test_attachment_notices_on_normal_blank_and_failed_first_pages(self):
        for page_kind in ('normal', 'blank', 'failed'):
            for count in (1, 2):
                with self.subTest(page=page_kind, count=count):
                    first = '' if page_kind == 'blank' else line('First page', 20, 160)
                    data = make_pdf([first, line('Second page', 20, 160)])
                    if page_kind == 'failed':
                        data = unreadable_page(data, 1)
                    data = with_attachment(data)
                    if count == 2:
                        data = with_annotation(data, b'FileAttachment', page_number=1)
                    self.source.write_bytes(data)
                    result = self.convert()
                    document = (self.output / 'document.md').read_bytes()
                    page = result['pages'][0]
                    wording = ('1 attached file; it was not opened and its content is not in this copy' if count == 1
                               else '2 attached files; they were not opened and their content is not in this copy')
                    notice = f'*Conversion notice (PDF page 1): the PDF carries {wording}.*'.encode()
                    self.assertEqual(document.count(notice), 1)
                    self.assertEqual(page['issues'].count('attachment_omitted'), 1)
                    self.assertNotIn('attachment_omitted', result['pages'][1]['issues'])
                    self.assertEqual(page['status'], 'failed' if page_kind == 'failed' else 'partial')
                    self.assertEqual(result['status'], 'partial')
                    self.output.rename(self.root / f'{page_kind}-{count}')

    def test_excluded_table_publishes_partial_report_without_models(self):
        import csv

        self.source.write_bytes(make_pdf([grid(), grid(variant='missing_parent')]))
        result = self.convert()
        persisted = json.loads((self.output / 'report.json').read_text(encoding='utf-8'))
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertEqual(result, persisted)
        self.assertEqual((persisted['schema_version'], persisted['status']), (1, 'partial'))
        page = persisted['pages'][1]
        self.assert_disputed(page, ['structure_unresolved', 'table_unresolved'],
                             (self.output / 'document.md').read_bytes())
        self.assertEqual(mapping['coverage']['pages'][1]['status'], 'partial')
        self.assert_accepted(persisted['pages'][0])
        table, = [item for item in mapping['items'] if item['kind'] == 'table']
        self.assertEqual(table['locations'], [{'pdf_page': 1}])
        self.assertEqual(table['rows'], [{'row': 1, 'locations': [{'pdf_page': 1}]},
                                         {'row': 2, 'locations': [{'pdf_page': 1}]}])
        with (self.output / table['path']).open(encoding='utf-8', newline='') as csv_file:
            self.assertEqual(list(csv.reader(csv_file)), [['Code', 'Value', 'Remark'],
                                                          ['001', '-5', 'cafØ, tea'],
                                                          ['002', '+8', 'say "hi"']])

    def test_bookmarked_heading_above_excluded_table_keeps_the_gap(self):
        content = ' '.join((line('Inventory', 20, 190, 8), grid(variant='missing_parent')))
        self.source.write_bytes(outlined_pdf([('Easy page', None, 0, 160),
                                              ('Inventory', 0, 1, 190)],
                                             [line('Easy page', 20, 160), content]))
        report = self.convert()
        document = (self.output / 'document.md').read_bytes()
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        page = report['pages'][1]
        self.assert_disputed(page, ['structure_unresolved', 'table_unresolved'], document)
        self.assertFalse(any(item['kind'] == 'table' and {'pdf_page': 2} in item['locations']
                             for item in mapping['items']))
        self.assertIn(b'## Inventory', document)

    def test_numbered_native_heading_keeps_printed_number(self):
        content = ' '.join((line('9.10.1 Interface', 20, 190, 8), grid(variant='missing_parent')))
        self.source.write_bytes(outlined_pdf([('9.10 Controller', None, 0, 160),
                                              ('Interface', 0, 1, 190)],
                                             [line('9.10 Controller', 20, 160), content]))
        report = self.convert()
        document = (self.output / 'document.md').read_bytes()
        self.assertIn(b'## 9.10.1 Interface', document)
        self.assert_disputed(report['pages'][1], ['structure_unresolved', 'table_unresolved'], document)

    def test_native_order_page_preserves_section_order(self):
        content = ' '.join((line('Before new section', 20, 170), line('New section', 20, 140, 12),
                            line('After new section', 20, 110)))
        self.source.write_bytes(outlined_pdf([('Previous section', None, 0, 160),
                                              ('New section', None, 1, 140)],
                                             [line('Previous section', 20, 160, 12), content]))
        with self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2]):
            report = self.convert()
        document = (self.output / 'document.md').read_text(encoding='utf-8')
        self.assert_disputed(report['pages'][1], ['structure_unresolved'], document.encode('utf-8'))
        expected = ('# Previous section', 'Before new section', '# New section', 'After new section')
        for value in expected:
            self.assertIn(value, document)
        self.assertEqual([document.index(value) for value in expected],
                         sorted(document.index(value) for value in expected))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            native = list(extraction)[1].text.encode('utf-8')
        raw = document.encode('utf-8')
        blocks = [b for b in report['pages'][1]['blocks'] if b['method'] == 'native']
        self.assertEqual([b['kind'] for b in blocks], ['text', 'heading', 'text'])
        self.assertEqual([raw[slice(*b['byte_range'])].decode().strip() for b in blocks],
                         ['Before new section', '# New section', 'After new section'])
        native_parts = [b''.join(native[slice(*r)] for r in b['native_byte_ranges']).strip().replace(b' ', b'')
                        for b in blocks]
        self.assertEqual(native_parts, [b'Beforenewsection', b'Newsection', b'Afternewsection'])

    def test_unconfirmed_bookmark_titles_remain_plain_with_notice(self):
        cases = (
            ('wrong_parent', [('9.11 Controller', None, 0, 160), ('Interface', 0, 1, 140)],
             '9.10.1 Interface'),
            ('wrong_own_number', [('9.10 Controller', None, 0, 160), ('9.10.2 Interface', 0, 1, 140)],
             '9.10.1 Interface'),
            ('inside_sentence', [('Interface', None, 1, 140)], 'The Interface is available'),
            ('shared_line', [('Interface', None, 1, 140), ('Interface', None, 1, 140)], 'Interface'),
            ('overlapping_two_line_title', [('Interface module', None, 1, 140), ('module', None, 1, 130)],
             'Interface) Tj 0 -14 Td (module'),
        )
        for name, entries, title in cases:
            with self.subTest(case=name):
                self.output = self.root / name
                self.source.write_bytes(outlined_pdf(entries, [line(entries[0][0], 20, 160),
                                                               line(title, 20, 140, 12)]))
                with self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2]):
                    report = self.convert()
                document = (self.output / 'document.md').read_text(encoding='utf-8')
                page = report['pages'][1]
                self.assertFalse(any(block['kind'] == 'heading' for block in page['blocks']))
                self.assertIn(title.rpartition('(')[2], document)
                self.assert_disputed(page, ['heading_unresolved', 'structure_unresolved'], document.encode('utf-8'))
                self.assertTrue(any(block['kind'] == 'notice' and 'bookmarked heading' in
                                    document.encode()[slice(*block['byte_range'])].decode()
                                    for block in page['blocks']))

    def test_bookmark_does_not_change_the_page_outcome(self):
        pages = [line('Parent', 20, 160, 12),
                 ' '.join((line('Section title', 20, 160, 12), line('Section body', 20, 130)))]
        for outcome, status, issues in (('accepted', 'text', []),
                                        ('unresolved', 'partial', ['structure_unresolved'])):
            observations = []
            for bookmarked in (False, True):
                self.output = self.root / f'{outcome}-{bookmarked}'
                data = (outlined_pdf([('Parent', None, 0, 160), ('Section title', 0, 1, 160)], pages)
                        if bookmarked else make_pdf(pages))
                self.source.write_bytes(data)
                first_pass = (self.transform_first_pass(lambda items: [p for p in items if p.page_num != 2])
                              if outcome == 'unresolved' else contextlib.nullcontext())
                with first_pass:
                    report = self.convert()
                document = (self.output / 'document.md').read_bytes()
                page = report['pages'][1]
                notices = [document[slice(*b['byte_range'])] for b in page['blocks'] if b['kind'] == 'notice']
                observations.append((page['status'], page['issues'], notices))
                self.assertEqual((page['status'], page['issues']), (status, issues))
                if bookmarked:
                    with self.subTest(outcome=outcome, check='heading'):
                        self.assertIn(b'## Section title', document)
            with self.subTest(outcome=outcome, check='outcome unchanged'):
                self.assertEqual(observations[0], observations[1])

    def test_out_of_order_native_text_makes_boundary_unsafe(self):
        for name, lines in (
            ('above_stored_after', (('Title', 140), ('Above title', 170), ('Below title', 110))),
            ('below_stored_before', (('Below title', 110), ('Title', 140), ('Above title', 170))),
        ):
            with self.subTest(case=name):
                self.output = self.root / name
                content = ' '.join(line(text, 20, y) for text, y in lines)
                self.source.write_bytes(outlined_pdf([('Title', None, 1, 140)],
                                                     [line('First page', 20, 160), content]))
                with self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2]):
                    report = self.convert()
                document = (self.output / 'document.md').read_text(encoding='utf-8')
                self.assertFalse(any(block['kind'] == 'heading' for block in report['pages'][1]['blocks']))
                self.assert_disputed(report['pages'][1], ['heading_unresolved', 'structure_unresolved'],
                                     document.encode('utf-8'))
                self.assertIn('bookmarked heading', document)
                positions = [document.index(text) for text, _ in lines]
                self.assertEqual(positions, sorted(positions))

    def test_repeated_margin_and_page_number_do_not_block_safe_heading(self):
        content = ' '.join((line('2', 20, 10), line('New topic', 20, 150, 12),
                            line('Body text', 20, 110), line('Running header', 20, 190)))
        self.source.write_bytes(outlined_pdf([('New topic', None, 1, 150)],
                                             [line('Running header', 20, 190), content]))
        with self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2]):
            report = self.convert()
        document = (self.output / 'document.md').read_text(encoding='utf-8')
        self.assert_disputed(report['pages'][1], ['structure_unresolved'], document.encode('utf-8'))
        self.assertIn('# New topic', document)
        self.assertIn('Body text', document)
        self.assertEqual(document.count('Running header'), 2)

    def test_footer_with_an_advancing_page_number_does_not_block_a_safe_heading(self):
        cases = {  # margin line of page 1 and its height, that of page 2, ignored
            'number first': ('19 1 SUMMARY', 10, '20 1 SUMMARY', True),
            'number last': ('1 SUMMARY 19', 10, '1 SUMMARY 20', True),
            'number does not follow the page': ('19 1 SUMMARY', 10, '21 1 SUMMARY', False),
            'number unchanged at one end, other text': ('19 1 SUMMARY', 10, '20 2 SUMMARY', False),
            'number at different ends': ('19 SUMMARY', 10, 'SUMMARY 20', False),
            'other margin': ('19 1 SUMMARY', 190, '20 1 SUMMARY', False),
            'decimal section number': ('1.1 SUMMARY', 10, '1.2 SUMMARY', False)}
        for name, (first, y, footer, ignored) in cases.items():
            with self.subTest(name):
                headings, issues, blocks = self.headings_of(
                    [('New topic', None, 1, 150)],
                    [(footer, 20, 10), ('New topic', 20, 150, 12), ('Body text', 20, 110)],
                    first=first, first_y=y, native=True)
                self.assertEqual(headings, ['# New topic'] if ignored else [])
                self.assertEqual('heading_unresolved' in issues, not ignored)
                self.assertTrue(blocks[0].startswith(footer))
        # In the body the same line is a row, not a footer.
        headings, _, _ = self.headings_of(
            [('New topic', None, 1, 150)], [('20 1 SUMMARY', 20, 30), ('New topic', 20, 150, 12), ('Body', 20, 110)],
            first='19 1 SUMMARY', first_y=30, native=True)
        self.assertEqual(headings, [])

    def test_unread_page_leaves_a_numbered_footer_in_the_order_check(self):
        from knowflake_convert import headings
        read, align = headings.extract_page, headings._aligned_slots

        def damaged(document, index):
            page = read(document, index)
            if index == 2:
                page.status, page.text, page.spans = 'failed', None, []
            return page

        def unread(textpage, page_box, text):
            if text == 'Third page':
                raise ValueError('unreadable character slot')
            return align(textpage, page_box, text)

        def unaligned(textpage, page_box, text):
            return [None] * len(text) if text == 'Third page' else align(textpage, page_box, text)

        self.source.write_bytes(outlined_pdf([('New topic', None, 1, 150)], [
            line('19 1 SUMMARY', 20, 10),
            ' '.join((line('20 1 SUMMARY', 20, 10), line('New topic', 20, 150, 12), line('Body text', 20, 110))),
            line('Third page', 20, 160)]))
        cases = {'read': (read, align), 'extraction failed': (damaged, align),
                 'positions failed': (read, unread), 'positions not aligned': (read, unaligned)}
        for name, (extract, slots) in cases.items():
            self.output = self.root / name
            with (self.subTest(name),
                  self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2]),
                  mock.patch.object(headings, 'extract_page', extract),
                  mock.patch.object(headings, '_aligned_slots', slots)):
                report = self.convert()
                self.assertEqual([text for kind, text in self.native_blocks(report) if kind == 'heading'],
                                 ['# New topic'] if name == 'read' else [])
                self.assertEqual('heading_unresolved' in report['pages'][1]['issues'], name != 'read')

    def test_margin_line_that_runs_into_the_body_stays_in_the_order_check(self):
        # PDFium joins a page number and the vertical label that starts above it into one native line.
        def footer(text, x, label):
            return f'{line(text, 70, 10)} BT /F1 10 Tf 0 1 -1 0 {x} 60 Tm ({label}) Tj ET'

        cases = {  # margin text of both pages, x and text of the label, native line of page 2
            'advancing number': ('1', '2', 80, 'CAUTION', '2 CAUTION'),
            'other number': ('1', '3', 80, 'CAUTION', '3 CAUTION'),
            'repeated line': ('Manual', 'Manual', 105, 'CAUTION', 'Manual CAUTION'),
            'bare number': ('First', '2', 75.7, '015', '2015')}
        for name, (first, second, x, label, native) in cases.items():
            with self.subTest(name):
                self.output = self.root / name
                self.source.write_bytes(outlined_pdf([('Topic', None, 1, 145)], [
                    footer(first, x, label),
                    ' '.join((footer(second, x, label), line('Topic', 20, 145), line('After', 20, 120)))]))
                with knowflake_convert.extract_pdf(self.source) as extraction:
                    self.assertEqual(list(extraction)[1].text.splitlines(), [native, 'Topic', 'After'])
                with self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2]):
                    report = self.convert()
                self.assertEqual(self.native_blocks(report), [('text', f'{native}\nTopic\nAfter')])
                self.assertEqual(report['pages'][1]['issues'], ['heading_unresolved', 'structure_unresolved'])

    def test_two_line_heading_caps_depth_and_escapes_markdown(self):
        entries: list[tuple[str, int | None, int | None, int | None]] = [
            (f'Parent {n}', n - 1 if n else None, None, None) for n in range(6)]
        entries.append(('Alpha [beta] & gamma #', 5, 1, 160))
        content = ' '.join((line('Before heading', 20, 185), line('Alpha [beta] &', 20, 160, 12),
                            line('gamma #', 20, 148, 12), line('After heading', 20, 110)))
        self.source.write_bytes(outlined_pdf(entries, [line('First page', 20, 160), content]))
        with self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2]):
            report = self.convert()
        document = (self.output / 'document.md').read_text(encoding='utf-8')
        self.assert_disputed(report['pages'][1], ['structure_unresolved'], document.encode('utf-8'))
        self.assertIn(r'###### Alpha \[beta\] \& gamma \#', document)
        self.assertEqual(document.count('Alpha'), 1)
        self.assertLess(document.index('Before heading'), document.index('Alpha'))
        self.assertLess(document.index('gamma'), document.index('After heading'))

    def test_heading_with_native_line_end_hyphen_has_no_control_character(self):
        content = ' '.join((line('inter-', 20, 160, 12), line('national', 20, 148, 12),
                            line('Body text', 20, 110)))
        self.source.write_bytes(outlined_pdf([('inter-national', None, 1, 160)],
                                             [line('First page', 20, 160), content]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertIn('inter\x02national', list(extraction)[1].text)
        with self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2]):
            report = self.convert()
        document = (self.output / 'document.md').read_bytes()
        self.assert_disputed(report['pages'][1], ['structure_unresolved'], document)
        headings = [b for b in report['pages'][1]['blocks'] if b['kind'] == 'heading']
        self.assertEqual(len(headings), 1)
        title = document[slice(*headings[0]['byte_range'])]
        self.assertIn(b'inter-', title)
        self.assertIn(b'national', title)
        self.assertNotIn(b'\x02', document)

    def test_running_header_bookmark_remains_plain_with_notice(self):
        self.source.write_bytes(outlined_pdf([('Running title', None, 1, 190)],
                                             [line('Running title', 20, 190),
                                              ' '.join((line('Running title', 20, 190),
                                                        line('Body text', 20, 140)))]))
        with self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2]):
            report = self.convert()
        document = (self.output / 'document.md').read_text(encoding='utf-8')
        self.assertNotIn('\n# Running title', document)
        self.assert_disputed(report['pages'][1], ['heading_unresolved', 'structure_unresolved'],
                             document.encode('utf-8'))
        self.assertIn('bookmarked heading', document)
        self.assertEqual(document.count('Running title'), 2)

    def test_no_bookmark_does_not_invent_heading(self):
        self.source.write_bytes(make_pdf([line('An unbookmarked title', 20, 160, 16)]))
        report = self.convert()
        self.assert_accepted(report['pages'][0])
        document = (self.output / 'document.md').read_text(encoding='utf-8')
        self.assertIn('An unbookmarked title', document)
        self.assertNotIn('\n# An unbookmarked title', document)

    def test_bookmark_matching_only_ocr_does_not_create_heading(self):
        from test_conversion_visual import controlled_lines, raster
        from test_outline import outlined_pdf as add_outline

        data = scanned_pdf(raster())
        with mock.patch('test_outline.make_pdf', return_value=data):
            self.source.write_bytes(add_outline([('Limit: -5 to +8 mm', None, 0, 130)]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertNotIn('Limit: -5 to +8 mm', next(extraction).text)
        with (mock.patch.object(RapidOCR, '__init__', return_value=None),
              mock.patch.object(RapidOCR, '__call__', autospec=True,
                                side_effect=controlled_lines(['Limit: -5 to +8 mm', 'Tolerance: ± 3 mm']))):
            report = self.convert()
        document = (self.output / 'document.md').read_text(encoding='utf-8')
        self.assertIn('Limit:', document)
        self.assertFalse(any(b['kind'] == 'heading' for b in report['pages'][0]['blocks']))

    def test_bookmark_without_vertical_position_is_not_a_heading_and_readers_unchanged(self):
        self.source.write_bytes(outlined_pdf([('Title without position', None, 0, None)],
                                             [line('Title without position', 20, 160, 12)]))
        before_inspection = inspect_pdf(self.source)
        with knowflake_convert.extract_pdf(self.source) as extraction:
            before_text = [page.text for page in extraction]
        report = self.convert()
        self.assertEqual(report['pages'][0]['issues'], ['heading_unresolved'])  # no position: never confirmed
        document = (self.output / 'document.md').read_text(encoding='utf-8')
        self.assertIn('Title without position', document)
        self.assertNotIn('\n# Title without position', document)
        self.assertEqual(inspect_pdf(self.source), before_inspection)
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertEqual([page.text for page in extraction], before_text)

    def native_blocks(self, report, page=2):
        document = (self.output / 'document.md').read_bytes()
        return [(b['kind'], document[slice(*b['byte_range'])].decode())
                for b in report['pages'][page - 1]['blocks'] if b['method'] == 'native']

    def test_heading_is_split_from_its_accepted_block_only_at_its_own_position(self):
        # One paragraph for LiteParse; the title's text also stands alone in the last line.
        content = ' '.join(line(text, 20, y) for text, y in
                           (('Before title', 160), ('Title', 148), ('After title', 136), ('Title', 60)))
        self.source.write_bytes(outlined_pdf([('Title', None, 1, 148)], [line('First page', 20, 160), content]))
        report = self.convert()
        self.assertEqual(self.native_blocks(report), [('text', 'Before title'), ('heading', '# Title'),
                                                      ('text', 'After title'), ('text', 'Title')])
        self.assertEqual(report['pages'][1]['status'], 'text')

    def test_word_of_a_printed_sentence_stored_as_its_own_native_line_is_not_a_heading(self):
        content = ' '.join((line('The', 20, 140, 12), line('is ready', 110, 140, 12), line('Next line', 20, 100, 12),
                            line('Interface', 51, 140, 12)))
        self.source.write_bytes(outlined_pdf([('Interface', None, 1, 140)], [line('First page', 20, 160), content]))
        with knowflake_convert.extract_pdf(self.source) as extraction:
            self.assertIn('Interface', list(extraction)[1].text.splitlines())
        report = self.convert()
        self.assertFalse(any(kind == 'heading' for kind, _ in self.native_blocks(report)))
        self.assertEqual(report['pages'][1]['issues'], ['heading_unresolved'])

    def test_bookmark_title_in_a_verified_table_is_not_a_heading(self):
        self.source.write_bytes(outlined_pdf([('Remark', None, 1, 155)], [line('Easy page', 20, 160), grid()]))
        report = self.convert()
        self.assertEqual([kind for kind, _ in self.native_blocks(report)], ['table'])
        self.assertEqual(report['pages'][1]['issues'], ['heading_unresolved'])

    def test_missing_page_leaves_margin_title_unconfirmed(self):
        # The unread page could repeat the title in its margin; a title in the page body needs no such evidence.
        from knowflake_convert import conversion, headings
        read = conversion.extract_page

        def damaged(document, index, **kwargs):
            page = read(document, index, **kwargs)
            if index == 2:
                page.status, page.text, page.spans = 'failed', None, []
            return page

        content = ' '.join((line('Margin title', 20, 190), line('Body title', 20, 120), line('Body text', 20, 80)))
        self.source.write_bytes(outlined_pdf([('Margin title', None, 1, 190), ('Body title', None, 1, 120)],
                                             [line('First page', 20, 160), content, line('Unread page', 20, 160)]))
        with mock.patch.object(conversion, 'extract_page', damaged), mock.patch.object(headings, 'extract_page', damaged):
            report = self.convert()
        self.assertEqual([text for kind, text in self.native_blocks(report) if kind == 'heading'], ['# Body title'])
        self.assertIn('heading_unresolved', report['pages'][1]['issues'])

    def headings_of(self, entries, lines, *, first='First page', first_y=160, native=False, drawn='', edit=None):
        """Headings and issues of page 2 with these printed lines, all of whose text must survive in output order."""
        self.output = self.root / f'reading-{len(list(self.root.iterdir()))}'
        self.source.write_bytes(outlined_pdf(entries, [line(first, 20, first_y),
                                                       ' '.join([drawn, *(line(*printed) for printed in lines)])]))
        if edit:
            self.source.write_bytes(edit(self.source.read_bytes()))
        first_pass = (self.transform_first_pass(lambda pages: [p for p in pages if p.page_num != 2])
                      if native else contextlib.nullcontext())
        with first_pass:
            report = self.convert()
        page = report['pages'][1]
        if native:  # LiteParse returned no page: the heading rule sees native order only
            self.assertIn('structure_unresolved', page['issues'])
            self.assertEqual(page['status'], 'partial')
        elif 'table_unresolved' not in page['issues']:  # an unclear table takes the same fallback; nothing else may
            self.assertNotIn('structure_unresolved', page['issues'])
        blocks = self.native_blocks(report)
        self.assertEqual(sorted(' '.join(text.removeprefix('# ').removeprefix('## ') for _, text in blocks).split()),
                         sorted(' '.join(printed[0] for printed in lines).split()))
        return [text for kind, text in blocks if kind == 'heading'], page['issues'], [text for _, text in blocks]

    def test_heading_beside_a_neighboring_column_stays_text(self):
        entries = [('Model A:', None, 1, 170), ('Model B', None, 1, 155)]
        interleaved = [('Model A:', 15, 170), ('500 watts', 15, 132), ('2 Model B', 110, 155, 12), ('700 watts', 110, 110)]
        self.assertEqual(self.headings_of(entries, interleaved),
                         (['# Model A:'], ['heading_unresolved'],
                          ['# Model A:', '2 Model B', '500 watts', '700 watts']))
        finished = [(text, x, y - drop) for x, drop, name, value in ((15, 0, 'Model A:', '500 watts'),
                                                                    (110, 15, '2 Model B', '700 watts'))
                    for text, y in ((name, 170), ('Rated power', 158), (value, 146))]
        self.assertEqual(self.headings_of(entries, finished),
                         (['# Model A:'], ['heading_unresolved'],
                          ['# Model A:', 'Rated power\n500 watts', '2 Model B\nRated power\n700 watts']))

    def test_value_never_falls_under_the_model_beside_it(self):
        two = [('Model A:', None, 1, 170), ('Model B', None, 1, 155)]
        one = [('Model A', None, 1, 145)]
        frames = '10 100 85 80 re S 105 100 85 80 re S'

        def cards(x, *shared):
            return [('Model A:', 15, 170), ('2 Model B', 110, 155, 12), ('500 W', x, 132), ('700 W', 151, 110), *shared]

        def side(x):
            return [('Input', 15, 170), ('Model B:', 110, 170), ('Model A', 15, 145, 12), ('500 watts', 15, 100),
                    ('700 W', x, 90)]

        shared = ('All models require protection', 15, 70)
        cases = {
            'shared line below': (two, cards(62, shared), ''), 'framed': (two, cards(62, shared), frames),
            'no shared line': (two, cards(62), ''), 'values under the labels': (two, cards(15, shared), ''),
            'column right of the heading': (one, side(156), ''), 'framed column': (one, side(156), '105 65 87 120 re S'),
            'column of equal left edges': (one, side(110), '')}
        for name, (entries, lines, drawn) in cases.items():
            for native in (False, True):
                with self.subTest(name, native=native):
                    headings, issues, blocks = self.headings_of(entries, lines, drawn=drawn, native=native)
                    self.assertEqual(headings, ['# Model A:'] if entries is two else [])
                    self.assertIn('heading_unresolved', issues)
                    self.assertEqual(' '.join(blocks).removeprefix('# ').split(),
                                     ' '.join(printed[0] for printed in lines).split())

    def test_value_never_falls_under_the_model_beside_it_above_an_excluded_table(self):
        cards = [('Model A:', 15, 170), ('2 Model B', 110, 155, 12), ('500 W', 62, 132), ('700 W', 151, 110),
                 ('All models require protection', 15, 70)]
        table = f"q 1 0 0 0.3 0 0 cm {grid(variant='missing_parent')} Q"
        self.source.write_bytes(outlined_pdf([('Model A:', None, 1, 170), ('Model B', None, 1, 155)], [
            line('First page', 20, 160), ' '.join([*(line(*printed) for printed in cards), table])]))
        report = self.convert()
        page = report['pages'][1]
        self.assert_disputed(page, ['heading_unresolved', 'structure_unresolved', 'table_unresolved'],
                             (self.output / 'document.md').read_bytes())
        self.assertEqual([text for kind, text in self.native_blocks(report) if kind == 'heading'], ['# Model A:'])

    MODELS = [('CPU A', None, 1, 188), ('CPU B', None, 1, 118)]
    BETWEEN = [('CPU A', 15, 188), ('Memory', 20, 166), ('100 KB', 120, 166), ('Inputs', 20, 146), ('14 pcs', 120, 146),
               ('CPU B', 15, 118, 12),
               ('Memory', 20, 86), ('150 KB', 120, 86), ('Inputs', 20, 66), ('24 pcs', 120, 66)]

    @staticmethod
    def rules(top, *, rows=2, columns=(15, 110, 185)):
        """The lines of a drawn table with rows of 20 points."""
        levels = [top - 20 * n for n in range(rows + 1)]
        return ' '.join([f'{columns[0]} {y} m {columns[-1]} {y} l S' for y in levels]
                        + [f'{x} {levels[-1]} m {x} {top} l S' for x in columns])

    def fractional(self, data):
        """A page width that PDFium rounds differently from pdfplumber."""
        self.assertIn(b' [0 0 200 200] /', data)
        return data.replace(b' [0 0 200 200] /', b'[0 0 200.1 200]/')

    def test_fractional_drawn_grid_preserves_cells_and_mapping(self):
        import csv

        import pdfplumber
        import pypdfium2
        from test_conversion_tables import ROWS

        data = make_pdf([line('Easy page', 20, 160), grid()])
        for fractional in (False, True):
            with self.subTest(fractional=fractional):
                self.output = self.root / str(fractional)
                self.source.write_bytes(self.fractional(data) if fractional else data)
                if fractional:
                    with pypdfium2.PdfDocument(self.source) as pdf, pdfplumber.open(self.source) as plumber:
                        self.assertNotEqual(pdf[1].get_width(), plumber.pages[1].width)
                report = self.convert()
                self.assert_accepted(report['pages'][1])
                with (self.output / 'tables/0001.csv').open(encoding='utf-8', newline='') as f:
                    self.assertEqual(list(csv.reader(f)), ROWS)
                mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                table, = [item for item in mapping['items'] if item['kind'] == 'table']
                self.assertEqual(table['path'], 'tables/0001.csv')
                self.assertEqual(table['locations'], [{'pdf_page': 2}])
                self.assertEqual(table['rows'], [{'row': 1, 'locations': [{'pdf_page': 2}]},
                                                 {'row': 2, 'locations': [{'pdf_page': 2}]}])

    def test_drawn_detection_engine_only_when_page_frame_is_usable(self):
        from pdfplumber.page import Page

        drawing = ' '.join([line('Circuit diagram', 20, 180),
                            '15 95 175 75 re S 70 95 m 70 170 l S 15 145 m 190 145 l S'])
        self.source.write_bytes(make_pdf([drawing]))
        original_init, original_find = Page.__init__, Page.find_tables

        def shifted(page, *args, **kwargs):
            original_init(page, *args, **kwargs)
            left, top, right, bottom = page.bbox
            page.bbox = (left, top, right + 0.22, bottom)

        for usable in (True, False):
            with self.subTest(usable=usable):
                self.output = self.root / str(usable)
                patch = contextlib.nullcontext() if usable else mock.patch.object(Page, '__init__', shifted)
                with (patch, mock.patch.object(Page, 'find_tables', autospec=True, side_effect=original_find)
                      as find):
                    report = self.convert()
                self.assertEqual(find.call_count, int(usable))
                self.assert_accepted(report['pages'][0])  # a drawing alone disputes nothing, whatever the frame
                self.assertNotIn('docling', [engine['name'] for engine in report['engines']])
                self.assertEqual(('pdfplumber' in report['pages'][0]['engines'],
                                  'pdfplumber' in [engine['name'] for engine in report['engines']]),
                                 (usable, usable))
                mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                self.assertFalse([item for item in mapping['items'] if item['kind'] == 'table'])
                self.assertFalse(list(self.output.glob('tables/*.csv')))

    def test_unproposed_drawn_tables_are_disputed(self):
        layouts = {
            'empty cell': ([('Name', 22, 150, 8), ('Meaning', 112, 150, 8),
                            ('Gamma words', 22, 130, 8), ('Delta words', 112, 110, 8)],
                           self.rules(160, rows=3, columns=(20, 110, 190))),
            'merged side heading': ([('Power', 22, 130, 8), ('Input value is high', 72, 150, 8),
                                     ('Output value is low', 72, 130, 8), ('Other value is mid', 72, 110, 8)],
                                    self.rules(160, rows=3, columns=(70, 190)) + ' 20 100 50 60 re S'),
        }
        for name, (words, drawing) in layouts.items():
            for fractional in (False, True):
                with self.subTest(layout=name, fractional=fractional):
                    self.output = self.root / f'{name}-{fractional}'
                    data = make_pdf([' '.join([*(line(*word) for word in words), drawing])])
                    self.source.write_bytes(self.fractional(data) if fractional else data)
                    kinds = []

                    def observe(pages):
                        kinds.extend(block.kind for page in pages for block in page.blocks)
                        return pages

                    with self.transform_first_pass(observe):
                        report = self.convert()
                    self.assertTrue(kinds)
                    self.assertNotIn('table', kinds)
                    page = report['pages'][0]
                    document = (self.output / 'document.md').read_bytes()
                    self.assertEqual(report['status'], 'partial')
                    self.assert_disputed(page, ['structure_unresolved', 'table_unresolved'], document)
                    self.assertTrue(any(b['kind'] == 'notice' and b'table' in document[slice(*b['byte_range'])].lower()
                                        for b in page['blocks']))
                    for text, *_ in words:
                        self.assertIn(text.encode(), document)
                    self.assertFalse(any(b['kind'] == 'table' for b in page['blocks']))
                    mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                    self.assertFalse(any(item['kind'] == 'table' for item in mapping['items']))
                    self.assertFalse(list(self.output.glob('tables/*.csv')))

    def test_nonzero_origin_does_not_use_drawn_detection(self):
        from pdfplumber.page import Page

        content = ' '.join((line('Circuit diagram', 30, 190),
                            '25 105 175 75 re S 80 105 m 80 180 l S 25 155 m 200 155 l S'))
        data = make_pdf([content])
        self.assertIn(b' [0 0 200 200] /', data)
        self.source.write_bytes(data.replace(b' [0 0 200 200] /', b' [10 10 210 210] /'))
        find = Page.find_tables
        with mock.patch.object(Page, 'find_tables', autospec=True, side_effect=find) as found:
            report = self.convert()
        self.assertEqual(found.call_count, 0)
        self.assert_accepted(report['pages'][0])
        self.assertNotIn('pdfplumber', report['pages'][0]['engines'])
        self.assertNotIn('pdfplumber', [engine['name'] for engine in report['engines']])
        self.assertIn('Circuit diagram', (self.output / 'document.md').read_text(encoding='utf-8'))
        self.assertFalse(list(self.output.glob('tables/*.csv')))

    def test_fractional_heading_and_table_share_drawn_detection(self):
        from pdfplumber.page import Page

        drawn = f'{self.rules(180)} {self.rules(100)}'
        find = Page.find_tables
        results = []
        for fractional in (False, True):
            with self.subTest(fractional=fractional):
                with mock.patch.object(Page, 'find_tables', autospec=True, side_effect=find) as found:
                    result = self.headings_of(self.MODELS, self.BETWEEN, drawn=drawn,
                                              edit=self.fractional if fractional else None)
                self.assertEqual(found.call_count, 1)
                results.append(result)
                self.assertEqual(result[0], ['# CPU A', '# CPU B'])
                self.assertIn('table_unresolved', result[1])
        self.assertEqual(results[0], results[1])

    def test_title_between_two_drawn_tables_is_a_heading(self):
        drawn = f'{self.rules(180)} {self.rules(100)}'
        for edit in (None, self.fractional):
            for native in (False, True):
                with self.subTest(native=native, fractional=bool(edit)):
                    headings, issues, blocks = self.headings_of(self.MODELS, self.BETWEEN, drawn=drawn, native=native,
                                                                edit=edit)
                    self.assertEqual(headings, ['# CPU A', '# CPU B'])
                    self.assertNotIn('heading_unresolved', issues)
                    self.assertEqual('table_unresolved' in issues, not native)
                    self.assertEqual(' '.join(blocks).split(),
                                     '# CPU A Memory 100 KB Inputs 14 pcs # CPU B Memory 150 KB Inputs 24 pcs'.split())

    def test_title_beside_text_outside_the_cells_above_and_below_it_stays_text(self):
        above, below = self.BETWEEN[1:5], self.BETWEEN[6:]
        title = self.BETWEEN[5]
        right = [('300 W', 130, 86), ('400 W', 130, 66)]
        cards = [('CPU A', 15, 166), ('CPU B', 115, 166), ('Power', 15, 146), ('500 W', 60, 146), ('Power', 115, 146),
                 ('700 W', 155, 146)]
        cases = {
            'no lines': ([*above, title, *below], ''),
            'table above, column text below': ([*above, title, *right], self.rules(180)),
            'table below, column text beside it': (
                [('Input', 130, 166), title, ('Memory', 20, 86), ('150', 70, 86), ('300 W', 130, 86), ('Inputs', 20, 66),
                 ('24', 70, 66), ('400 W', 130, 66)], self.rules(100, columns=(15, 65, 105))),
            'table beside the title': (
                [('Memory', 115, 166), ('1', 170, 166), title, ('Inputs', 115, 86), ('2', 170, 86)],
                self.rules(180, rows=6, columns=(110, 160, 190))),
            'table below, not under the title': (
                [('Memory', 115, 166), ('1', 170, 166), title, ('Inputs', 115, 86), ('2', 170, 86), ('Relays', 115, 66),
                 ('3', 170, 66)], self.rules(100, columns=(110, 160, 190))),
            'title in a cell': ([*above, title, *below], self.rules(180, rows=6)),
            'two cards': (cards, f'{self.rules(180, columns=(10, 55, 100))} {self.rules(180, columns=(110, 150, 195))}'),
            'two cards in one table': (cards, self.rules(180, columns=(10, 105, 195))),
            'free text above, text in a hole of the grid below': (
                [('Input', 15, 170), ('CPU C:', 110, 170), ('CPU B', 15, 145, 12), ('500 W', 15, 107), ('700 W', 116, 90),
                 ('10 inputs', 15, 78)],
                '10 64 88 61 re S 10 94 m 98 94 l S 10 34 180 30 re S 98 34 m 98 64 l S'),
            'free text above, two grids 2 points apart below': (
                [('CPU C:', 109, 170, 12), ('high power', 109, 158, 8), ('CPU B', 15, 145, 12),
                 *((text, x, y) for y, row in ((104, ('Power', '500 W', 'Power', '700 W')), (73, ('Inputs', '10', 'Inputs', '14')))
                   for text, x in zip(row, (15, 57, 109, 151), strict=True))],
                ' '.join([f'{a} {y} m {b} {y} l S' for y in (120, 90, 60) for a, b in ((10, 97), (99, 190))]
                         + [f'{x} 60 m {x} 120 l S' for x in (10, 52, 97, 99, 146, 190)])),
            'table above, text in a hole of the grid below': (
                [*above, title, ('500 W', 15, 87), ('700 W', 116, 70), ('10 inputs', 15, 58)],
                self.rules(180) + ' 10 44 88 61 re S 10 74 m 98 74 l S 10 24 180 20 re S 98 24 m 98 44 l S'),
            'text in a hole of the grid above, table below': (
                [('Input', 15, 170), ('24 V', 116, 170), ('500 W', 15, 153), ('700 W', 116, 146), title, *below],
                '10 165 180 20 re S 98 165 m 98 185 l S 10 135 88 30 re S 10 150 m 98 150 l S ' + self.rules(100))}
        for name, (lines, drawn) in cases.items():
            for native, edit in itertools.product((False, True), (None, self.fractional)):
                if not drawn and not native:
                    continue  # the first pass cannot verify this page either: native order, as in the native case
                with self.subTest(name, native=native, fractional=bool(edit)):
                    entries = [('CPU B', None, 1, next(printed[2] for printed in lines if printed[0] == 'CPU B'))]
                    headings, issues, blocks = self.headings_of(entries, lines, drawn=drawn, native=native, edit=edit)
                    self.assertEqual(headings, [])
                    self.assertIn('heading_unresolved', issues)
                    self.assertEqual(sorted(' '.join(blocks).replace('|', ' ').split()),
                                     sorted(' '.join(printed[0] for printed in lines).split()))

    def test_drawn_tables_read_only_for_a_heading_are_reported_and_optional(self):
        import pdfplumber
        import pypdfium2
        from pdfplumber.page import Page
        drawn = f'{self.rules(180)} {self.rules(100)}'

        def cropped(data):
            document = pypdfium2.PdfDocument(data)
            document[1].set_cropbox(0, 0, 199, 200)
            document.save(target := io.BytesIO())
            document.close()
            return target.getvalue()

        def engines():
            report = json.loads((self.output / 'report.json').read_text(encoding='utf-8'))
            return [page['engines'] for page in report['pages']][1], [engine['name'] for engine in report['engines']]

        find = Page.find_tables
        with mock.patch.object(Page, 'find_tables', autospec=True, side_effect=find) as found:
            for native in (False, True):
                found.reset_mock()
                self.assertEqual(self.headings_of(self.MODELS, self.BETWEEN, drawn=drawn, native=native)[0],
                                 ['# CPU A', '# CPU B'])
                self.assertEqual(found.call_count, 1)
            self.assertEqual(engines(), (['pdfium', 'pdfplumber'], ['pdfium', 'liteparse', 'pdfplumber']))
            found.reset_mock()
            safe = [self.BETWEEN[0], *self.BETWEEN[6:]]  # nothing above it: no table needs to be read
            self.assertEqual(self.headings_of(self.MODELS[:1], safe, drawn=drawn, native=True)[0], ['# CPU A'])
            self.assertEqual((found.call_count, engines()), (0, (['pdfium'], ['pdfium', 'liteparse'])))
        self.assertEqual(self.headings_of(self.MODELS, self.BETWEEN, drawn=drawn, native=True, edit=cropped)[0], ['# CPU A'])
        def malformed(data):  # the other page's box; pdfplumber fails on it again when it is closed
            self.assertIn(b'/Rotate 0 ', data)
            return data.replace(b'/Rotate 0 ', b'/ArtBox[] ', 1)

        failures = {
            'opening': (mock.patch.object(pdfplumber, 'open', side_effect=RuntimeError('damaged')), None),
            'detection': (mock.patch.object(Page, 'find_tables', side_effect=RuntimeError('damaged')), None),
            'pages and closing': (contextlib.nullcontext(), malformed)}
        for name, (failure, edit) in failures.items():
            with self.subTest(name), failure:
                headings, issues, _ = self.headings_of(self.MODELS, self.BETWEEN, drawn=drawn, native=True, edit=edit)
                self.assertEqual(headings, ['# CPU A'])
                self.assertIn('heading_unresolved', issues)
                self.assertEqual(engines(), (['pdfium'], ['pdfium', 'liteparse']))

    def test_heading_that_interrupts_the_right_column_stays_text_on_accepted_pages(self):
        # Read by columns, "Right start" belongs below the heading; read by rows, above it.
        lines = [('Left start', 15, 170), ('Right start', 110, 170), ('Model B', 15, 145, 12), ('700 watts', 15, 100)]
        self.assertEqual(self.headings_of([('Model B', None, 1, 145)], lines)[0], ['# Model B'])
        headings, issues, blocks = self.headings_of([('Model B', None, 1, 145)], [*lines, ('Right end', 110, 90)])
        self.assertEqual((headings, issues), ([], ['heading_unresolved']))
        self.assertEqual(blocks, ['Left start', 'Right start', 'Model B', '700 watts', 'Right end'])

    def test_heading_over_a_continued_left_column_is_unsafe_in_native_order(self):
        lines = [('Model A:', 15, 170), ('Model B', 110, 155), ('500 watts', 15, 132), ('700 watts', 110, 110)]
        headings, issues, _ = self.headings_of([('Model B', None, 1, 155)], lines, native=True)
        self.assertEqual(headings, [])
        self.assertIn('heading_unresolved', issues)
        # Nor does a line across both columns tell whose value stands below it.
        lines.insert(2, ('Both models share these limits today', 15, 143))
        self.assertEqual(self.headings_of([('Model B', None, 1, 155)], lines, native=True)[0], [])

    def test_centred_title_over_two_columns_stays_text(self):
        # "Short" stands wholly left of the title and below it: it could belong to another section.
        lines = [('Title', 88, 170), ('Short', 15, 145), ('Left column line is', 15, 133), ('Left end', 15, 121),
                 ('Right col', 125, 140), ('is here', 125, 128), ('Right end', 125, 116)]
        for native in (False, True):
            with self.subTest(native=native):
                headings, issues, _ = self.headings_of([('Title', None, 1, 170)], lines, native=native)
                self.assertEqual(headings, [])
                self.assertIn('heading_unresolved', issues)

    def test_text_within_a_running_line_is_not_exempt(self):
        footer = 'Manual' + ' ' * 40 + 'Edition'
        for extra, expected in (([], ['# Title']), ([('Changed', 70, 10)], [])):
            with self.subTest(extra=extra):
                headings, _, _ = self.headings_of(
                    [('Title', None, 1, 150)],
                    [(footer, 20, 10), ('Before', 20, 175), *extra, ('Title', 20, 150), ('After', 20, 110)],
                    first=footer, first_y=10, native=True)
                self.assertEqual(headings, expected)

    def test_heading_band_uses_baselines_inside_the_page(self):
        cases = {  # title baseline and size, bookmark height, confirmed; the band is 33 below to 8 above
            'far below': (94, 10, 135, False), 'just below': (101, 10, 135, False), 'lower end': (102, 10, 135, True),
            'upper end': (143, 10, 135, True), 'just above': (144, 10, 135, False),
            'target off the page': (187, 12, 220, False), 'target at the page edge': (170, 12, 200, True)}
        for name, (y, size, target, confirmed) in cases.items():
            with self.subTest(name):
                headings, issues, _ = self.headings_of([('Title', None, 1, target)],
                                                       [('Title', 20, y, size), ('After', 20, 60)])
                self.assertEqual((headings, issues), (['# Title'], []) if confirmed else ([], ['heading_unresolved']))

    def test_margin_uses_the_baseline(self):
        # The page is 200 high: a baseline at 19 is in the bottom margin, one at 177 is not in the top margin.
        for native in (False, True):
            with self.subTest(native=native):
                headings, issues, _ = self.headings_of([('Title', None, 1, 19)], [('Before', 20, 80), ('Title', 20, 19)],
                                                       first='Title', first_y=19, native=native)
                self.assertEqual(headings, [])
                self.assertIn('heading_unresolved', issues)
        headings, issues, _ = self.headings_of(
            [('Title', None, 1, 115)], [('Title', 20, 115), ('Body', 20, 85), ('Continued', 20, 177)],
            first='Continued', first_y=177, native=True)
        self.assertEqual(headings, [])
        self.assertIn('heading_unresolved', issues)

    def test_number_stored_apart_from_its_title_is_not_dropped(self):
        entries = [('1 Parent', None, 0, 160), ('Title', 0, 1, 135)]
        for number in ('3.4', '1.2', '7'):  # another parent's, this parent's, a bare one
            for x in (47, 120):
                with self.subTest(number=number, x=x):
                    headings, issues, _ = self.headings_of(
                        entries, [(number, 20, 135), ('Body', 47, 95), ('Title', x, 135)], first='1 Parent')
                    self.assertEqual((headings, issues), ([], ['heading_unresolved']))
        for number, size, y in (('3.4', 28, 135), ('3.4', 36, 135), ('1.2', 24, 135), ('Code            3.4', 28, 135),
                                ('7', 28, 10)):  # one baseline, another size; the last stands in the margin
            for native in (False, True):
                with self.subTest(number=number, size=size, native=native):
                    headings, issues, _ = self.headings_of(
                        [('1 Parent', None, 0, 160), ('Title', 0, 1, y)],
                        [(number, 10, y, size), ('Body', 150, 95), ('Title', 150, y)], first='1 Parent', native=native)
                    self.assertEqual(headings, [])
                    self.assertIn('heading_unresolved', issues)
        for number, expected in (('3.4', []), ('1.2', ['## 1.2 Title'])):  # stored together: one printed line
            with self.subTest(number=number):
                self.assertEqual(self.headings_of(entries, [(number, 20, 135), ('Title', 47, 135), ('Body', 47, 95)],
                                                  first='1 Parent')[0], expected)

    def test_notice_for_a_title_across_recognized_lines_of_one_region(self):
        from test_conversion_visual import controlled_lines
        from test_outline import outlined_pdf as add_outline

        drawn = Image.new('RGB', (1200, 360), 'white')
        for row in (40, 200):
            ImageDraw.Draw(drawn).text((40, row), 'Printed', fill='black', font_size=74)
        one = b'BT /F1 12 Tf 20 180 Td (Running header) Tj ET q 180 0 0 90 10 60 cm /Im1 Do Q'
        two = b'BT /F1 12 Tf 20 180 Td (Running header) Tj ET q 90 0 0 60 10 110 cm /Im1 Do Q q 90 0 0 60 10 20 cm /Im1 Do Q'
        cases = {  # page, title, lines read in each region, notice
            'one region': (one, 'System Controls', ['System', 'Controls'], True),
            'line-end hyphen': (one, 'inter-national', ['inter-', 'national'], True),
            'not adjacent': (one, 'System Controls', ['Controls', 'System'], False),
            'two regions': (two, 'Controls System', ['System', 'Controls'], False),
            'native and recognized': (one, 'header System', ['System', 'Controls'], False)}
        for name, (contents, title, read, notice) in cases.items():
            with self.subTest(name):
                self.output = self.root / name
                with mock.patch('test_outline.make_pdf', return_value=scanned_pdf(drawn, contents)):
                    self.source.write_bytes(add_outline([(title, None, 0, 130)]))
                with (mock.patch.object(RapidOCR, '__init__', return_value=None),
                      mock.patch.object(RapidOCR, '__call__', autospec=True, side_effect=controlled_lines(read))):
                    page = self.convert(images=True)['pages'][0]
                self.assertFalse(any(b['kind'] == 'heading' for b in page['blocks']))
                self.assertEqual(page['issues'], ['heading_unresolved'] if notice else [])



if __name__ == '__main__':
    unittest.main()
