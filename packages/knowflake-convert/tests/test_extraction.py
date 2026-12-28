"""Page extraction against independently placed synthetic PDF text."""

import json
import unittest
from unittest import mock

import pypdfium2

from test_inspection import IMAGE, make_pdf


def positioned_pdf(content, *, crop='0 0 200 200', rotation=0, form=None, media='0 0 200 200', inherit=False):
    """Two real standard fonts with WinAnsi Unicode and optional transformed form.

    ``crop=None`` omits the crop box; ``inherit`` declares both boxes on the page tree node instead of the page."""
    boxes = b' /MediaBox [' + media.encode() + b']' + (b'' if crop is None else b' /CropBox [' + crop.encode() + b']')
    objects = [None, None,
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>']

    def add(data):
        objects.append(data)
        return len(objects)

    def stream(data, extra=b''):
        data = data.encode('ascii')
        return b'<< /Length %d ' % len(data) + extra + b' >>\nstream\n' + data + b'\nendstream'

    cmap = ('/CIDInit /ProcSet findresource begin 12 dict begin begincmap '
            '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def '
            '/CMapName /Test def /CMapType 2 def '
            '1 begincodespacerange <00> <FF> endcodespacerange '
            '2 beginbfchar <80> <2212> <81> <D83DDE00> endbfchar endcmap CMapName currentdict /CMap defineresource pop end end')
    cmap_id = add(stream(cmap))
    objects[3] = objects[3][:-2] + b' /ToUnicode %d 0 R >>' % cmap_id
    form_resource = b''
    if form is not None:
        form_id = add(stream(form, b'/Type /XObject /Subtype /Form /BBox [0 0 200 200] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >>'))
        form_resource = b' /XObject << /Fm %d 0 R >>' % form_id
    content_id = add(stream(content))
    page_id = add(b'<< /Type /Page /Parent 2 0 R' + (b'' if inherit else boxes) + b' /Rotate %d /Resources << /Font << /F1 3 0 R /F2 4 0 R >>' % rotation + form_resource + b' >> /Contents %d 0 R >>' % content_id)
    objects[0] = b'<< /Type /Catalog /Pages 2 0 R >>'
    objects[1] = b'<< /Type /Pages' + (boxes if inherit else b'') + b' /Count 1 /Kids [%d 0 R] >>' % page_id
    out = bytearray(b'%PDF-1.7\n')
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(b'%d 0 obj\n' % number + obj + b'\nendobj\n')
    xref = len(out)
    out.extend(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1))
    for offset in offsets:
        out.extend(b'%010d 00000 n \n' % offset)
    out.extend(b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, xref))
    return bytes(out)


class ExtractionPageTests(unittest.TestCase):
    def extract(self, data, index=0, characters=False):
        from knowflake_convert.extraction import extract_page
        with pypdfium2.PdfDocument(data) as document:
            return extract_page(document, index, characters=characters)

    def assert_box(self, actual, expected):
        self.assertIsNotNone(actual)
        for got, want in zip(actual, expected, strict=True):
            self.assertAlmostEqual(got, want, delta=0.01)

    def assert_coverage(self, page):
        encoded = page.text.encode('utf-8')
        covered = []
        last = 0
        for span in page.spans:
            start, end = span['byte_range']
            self.assertGreaterEqual(start, last)
            self.assertLess(start, end)
            self.assertLessEqual(end, len(encoded))
            piece = encoded[start:end].decode('utf-8')
            self.assertTrue(all(not char.isspace() for char in piece))
            covered.extend(range(start, end))
            last = end
        expected = []
        offset = 0
        for char in page.text:
            length = len(char.encode('utf-8'))
            if not char.isspace():
                expected.extend(range(offset, offset + length))
            offset += length
        self.assertEqual(covered, expected)
        json.dumps(page.spans, allow_nan=False)

    def test_unicode_repeated_occurrences_font_runs_and_detail(self):
        content = (r'BT /F1 12 Tf 20 160 Td (Ma\337: 10 \265m) Tj ET '
                   r'BT /F2 12 Tf 20 120 Td (001 \2000,15 \261) Tj ET '
                   r'BT /F1 12 Tf 20 80 Td (same) Tj ET '
                   r'BT /F1 12 Tf 120 80 Td (same) Tj ET')
        data = positioned_pdf(content)
        with pypdfium2.PdfDocument(data) as document:
            raw_page = document[0]
            textpage = raw_page.get_textpage()
            try:
                bounded = textpage.get_text_bounded(0, 0, 200, 200, errors='strict')
            finally:
                textpage.close()
                raw_page.close()
        self.assertIn('Maß: 10 µm', bounded)
        self.assertIn('001 −0,15 ±', bounded)
        self.assertEqual(bounded.count('same'), 2)
        self.assertEqual(bounded.encode('utf-8')[0:4].decode(), 'Maß')
        self.assertEqual(bounded.encode('utf-8')[6:12].decode(), '10 µm')
        self.assertEqual(bounded.encode('utf-8')[9:11].decode(), 'µ')
        compact = self.extract(data)
        detail = self.extract(data, characters=True)
        self.assertEqual(compact.pdf_page, 1)
        self.assertEqual(compact.text, bounded)
        self.assertEqual(detail.text, bounded)
        self.assertEqual(detail.spans, compact.spans)
        self.assertFalse(hasattr(compact, 'characters'))
        self.assert_coverage(compact)
        self.assertEqual(len(detail.characters), len(bounded))
        for char, record in zip(bounded, detail.characters, strict=True):
            start, end = record['byte_range']
            self.assertEqual(bounded.encode('utf-8')[start:end].decode(), char)
            if char.isspace():
                self.assertIsNone(record['box'])
        for span in compact.spans:
            start, end = span['byte_range']
            boxes = [char['box'] for char in detail.characters
                     if start <= char['byte_range'][0] and char['byte_range'][1] <= end]
            self.assertTrue(boxes)
            self.assertTrue(all(box is not None for box in boxes))
            enclosure = [min(box[0] for box in boxes), min(box[1] for box in boxes),
                         max(box[2] for box in boxes), max(box[3] for box in boxes)]
            self.assert_box(span['box'], enclosure)
        runs = [(bounded.encode('utf-8')[slice(*span['byte_range'])].decode(), span) for span in compact.spans]
        same = [span for text, span in runs if text == 'same']
        self.assertEqual(len(same), 2)
        self.assertTrue(20 <= same[0]['box'][0] < 30)
        self.assertTrue(120 <= same[1]['box'][0] < 130)
        self.assertEqual(next(span for text, span in runs if text == '001')['font']['name'], 'Courier')
        self.assertEqual(next(span for text, span in runs if text == 'Maß:')['font']['name'], 'Helvetica')

    def test_supplementary_character_keeps_neighbouring_positions_and_fonts(self):
        # <81> maps to U+1F600, which PDFium exposes as two UTF-16 slots.
        data = positioned_pdf(r'BT /F2 12 Tf 20 140 Td (A\201B) Tj ET BT /F1 12 Tf 110 70 Td (End) Tj ET')
        compact = self.extract(data)
        detail = self.extract(data, characters=True)
        self.assertEqual(compact.text, 'A\U0001F600B\r\nEnd')
        self.assertEqual((compact.status, compact.issues), ('extracted', []))
        self.assertEqual(detail.spans, compact.spans)
        self.assert_coverage(compact)
        self.assertEqual([span['byte_range'] for span in compact.spans], [[0, 6], [8, 11]])
        courier, helvetica = compact.spans
        self.assertEqual((courier['font']['name'], courier['font']['size']), ('Courier', 12))
        self.assertEqual((helvetica['font']['name'], helvetica['font']['size']), ('Helvetica', 12))
        # Courier 600/1000 em and Helvetica E+n+d = 1779/1000 em at 12 units; vertical extents as in the other fixtures.
        self.assert_box(courier['box'], [20, 137.024, 41.6, 149.636])
        self.assert_box(helvetica['box'], [110, 67.312, 131.348, 81.34])
        self.assertEqual([record['byte_range'] for record in detail.characters],
                         [[0, 1], [1, 5], [5, 6], [6, 7], [7, 8], [8, 9], [9, 10], [10, 11]])
        self.assert_box(detail.characters[0]['box'], [20, 137.024, 27.2, 149.636])
        self.assert_box(detail.characters[1]['box'], [27.2, 137.024, 34.4, 149.636])
        self.assert_box(detail.characters[2]['box'], [34.4, 137.024, 41.6, 149.636])
        self.assert_box(detail.characters[5]['box'], [110, 67.312, 118.004, 81.34])

    def test_signed_native_font_size_is_preserved(self):
        page = self.extract(positioned_pdf(r'BT /F2 -10 Tf -1 0 0 -1 20 100 Tm (AB) Tj ET'))
        self.assertEqual(page.text, 'AB')
        self.assertEqual([span['byte_range'] for span in page.spans], [[0, 2]])
        self.assertEqual((page.spans[0]['font']['name'], page.spans[0]['font']['size']), ('Courier', -10))

    def test_crop_exclusion_does_not_shift_repeated_word_and_rotation(self):
        content = (r'BT /F1 12 Tf 5 150 Td (same) Tj ET '
                   r'BT /F1 12 Tf 70 100 Td (same) Tj ET')
        page = self.extract(positioned_pdf(content, crop='50 40 180 170', rotation=90), characters=True)
        self.assertEqual(page.page_box, [50, 40, 180, 170])
        self.assertEqual(page.rotation, 90)
        self.assertEqual(page.text, 'same')
        self.assertEqual(page.status, 'extracted')
        self.assertEqual(len(page.spans), 1)
        self.assert_box(page.spans[0]['box'], [70, 97.312, 99.34, 111.34])
        self.assert_coverage(page)

    def test_transformed_hidden_ocr_text_in_canvas_coordinates(self):
        data = positioned_pdf('q 2 0 0 2 40 50 cm /Fm Do Q', crop='30 40 180 170', rotation=270,
                              form=r'BT /F2 10 Tf 3 Tr 10 20 Td (OCR) Tj ET')
        page = self.extract(data, characters=True)
        self.assertEqual(page.text, 'OCR')
        self.assertEqual(page.rotation, 270)
        self.assertEqual(page.page_box, [30, 40, 180, 170])
        self.assertEqual(page.status, 'extracted')
        self.assertEqual(len(page.spans), 1)
        self.assert_box(page.spans[0]['box'], [60, 85.04, 96, 106.06])
        self.assert_coverage(page)

    def test_page_outcomes_empty_header_and_later_page(self):
        header = 'BT /F1 12 Tf 20 150 Td (Header) Tj ET'
        data = make_pdf([header + ' ' + IMAGE, IMAGE, 'BT /F1 12 Tf 20 150 Td (Final) Tj ET'])
        first = self.extract(data, 0)
        empty = self.extract(data, 1, characters=True)
        final = self.extract(data, 2)
        self.assertEqual((first.pdf_page, first.text, first.status, first.issues), (1, 'Header', 'extracted', []))
        self.assertEqual((empty.pdf_page, empty.text, empty.status, empty.issues), (2, '', 'extracted', ['no_native_text']))
        self.assertEqual((empty.spans, empty.characters), ([], []))
        self.assertEqual((final.pdf_page, final.text, final.status), (3, 'Final', 'extracted'))

    def test_whitespace_only_is_preserved_and_informational(self):
        data = positioned_pdf(r'BT /F1 12 Tf 20 150 Td (   ) Tj ET')
        with pypdfium2.PdfDocument(data) as document:
            raw_page = document[0]
            textpage = raw_page.get_textpage()
            try:
                expected = textpage.get_text_bounded(0, 0, 200, 200, errors='strict')
            finally:
                textpage.close()
                raw_page.close()
        self.assertEqual(expected, ' ')
        page = self.extract(data, characters=True)
        self.assertEqual((page.text, page.status, page.issues), (expected, 'extracted', ['no_native_text']))
        self.assertEqual(page.spans, [])
        self.assertEqual(page.characters, [{'byte_range': [0, 1], 'box': None}])

    def test_failed_text_and_metadata_are_local(self):
        data = make_pdf(['BT /F1 12 Tf 20 150 Td (first) Tj ET', 'BT /F1 12 Tf 20 150 Td (last) Tj ET'])
        with mock.patch.object(pypdfium2.PdfTextPage, 'get_text_bounded', side_effect=ValueError('unreadable')):
            failed = self.extract(data, characters=True)
        self.assertEqual((failed.pdf_page, failed.status, failed.text, failed.spans, failed.characters, failed.issues),
                         (1, 'failed', None, [], [], ['text_unavailable']))
        with mock.patch.object(pypdfium2.PdfPage, 'get_rotation', side_effect=ValueError('unavailable')):
            partial = self.extract(data)
        self.assertEqual((partial.text, partial.rotation, partial.status, partial.issues),
                         ('first', None, 'partial', ['metadata_incomplete']))
        self.assertEqual(self.extract(data, 1).text, 'last')

    def test_missing_middle_position_does_not_shift_later_evidence(self):
        data = positioned_pdf(r'BT /F2 10 Tf 20 100 Td (ABC) Tj ET')
        get_charbox = pypdfium2.PdfTextPage.get_charbox

        def missing_middle(textpage, index, loose=False):
            if index == 1:
                raise ValueError('measurement unavailable')
            return get_charbox(textpage, index, loose=loose)

        with mock.patch.object(pypdfium2.PdfTextPage, 'get_charbox', missing_middle):
            page = self.extract(data, characters=True)
        self.assertEqual((page.text, page.status, page.issues), ('ABC', 'partial', ['position_incomplete']))
        self.assert_coverage(page)
        self.assertEqual([span['byte_range'] for span in page.spans], [[0, 1], [1, 2], [2, 3]])
        self.assertIsNone(page.spans[1]['box'])
        self.assertIsNone(page.characters[1]['box'])
        self.assert_box(page.spans[0]['box'], [20, 97.52, 26, 108.03])
        self.assert_box(page.spans[2]['box'], [32, 97.52, 38, 108.03])

    def test_invalid_local_crop_is_not_replaced_by_pdfium_fallback(self):
        page = self.extract(positioned_pdf('BT /F1 12 Tf 20 150 Td (text) Tj ET', crop='20 0 20 200'), characters=True)
        self.assertEqual((page.status, page.text, page.spans, page.characters, page.issues),
                         ('failed', None, [], [], ['geometry_unavailable']))

    def test_effective_page_box_of_local_inherited_and_unmeasurable_boxes(self):
        # Spec 0004 R2: a degenerate local box is unsafe, which PDFium would hide behind Letter; an inherited
        # one reports PDFium's effective geometry (Letter for the media box, the media box for the crop).
        content = 'BT /F1 12 Tf 30 100 Td (text) Tj ET'
        unsafe = (None, None, ['geometry_unavailable'])
        cases = (
            ('local_empty_media', {'media': '0 0 200 0', 'crop': None}, unsafe),
            ('inherited', {'crop': None}, ('text', [0, 0, 200, 200], [])),
            ('inherited_letter', {'media': '0 0 612 792', 'crop': None}, ('text', [0, 0, 612, 792], [])),
            ('inherited_empty_media', {'media': '0 0 200 0', 'crop': None}, ('text', [0, 0, 612, 792], [])),
            ('inherited_empty_crop', {'crop': '20 0 20 200'}, ('text', [0, 0, 200, 200], [])),
            ('inherited_crop', {'crop': '20 20 180 180'}, ('text', [20, 20, 180, 180], [])),
        )
        for name, boxes, expected in cases:
            with self.subTest(name):
                page = self.extract(positioned_pdf(content, inherit=name.startswith('inherited'), **boxes))
                self.assertEqual((page.text, page.page_box, page.issues), expected)
        with mock.patch.object(pypdfium2.PdfPage, 'get_bbox', side_effect=RuntimeError('geometry unavailable')):
            page = self.extract(positioned_pdf(content))
        self.assertEqual((page.text, page.page_box, page.issues), unsafe)


if __name__ == '__main__':
    unittest.main()
