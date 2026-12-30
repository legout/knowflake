"""Visual conversion against synthetic page images, independent of the converter."""

import hashlib
import json
import re
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

import pypdfium2
from knowflake_convert import InspectionError
from knowflake_convert.conversion import stage_pdf
from PIL import Image, ImageDraw, ImageFont
from test_conversion import line, with_annotation, without_models
from test_conversion_tables import grid


def raster():
    image = Image.new('RGB', (1200, 360), 'white')
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 74)
    draw.text((40, 35), 'Limit: -5 to +8 mm', font=font, fill='black')
    draw.text((40, 155), 'Tolerance: ± 3 mm', font=font, fill='black')
    return image


def scanned_pdf(image, contents=None):
    # Header is a real PDF text object; the independent body is a single RGB image.
    raw = zlib.compress(image.tobytes())
    if contents is None:
        contents = b'BT /F1 12 Tf 20 180 Td (Running header) Tj ET q 180 0 0 90 10 60 cm /Im1 Do Q'
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Count 1 /Kids [6 0 R] >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        (b'<< /Type /XObject /Subtype /Image /Width 1200 /Height 360 /ColorSpace /DeviceRGB '
         b'/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n' % len(raw) + raw + b'\nendstream'),
        b'<< /Length %d >>\nstream\n' % len(contents) + contents + b'\nendstream',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Resources << /Font << /F1 3 0 R >> /XObject << /Im1 4 0 R >> >> /Contents 5 0 R >>',
    ]
    out = bytearray(b'%PDF-1.7\n')
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(f'{number} 0 obj\n'.encode() + obj + b'\nendobj\n')
    xref = len(out)
    out.extend(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]:
        out.extend(f'{offset:010d} 00000 n \n'.encode())
    out.extend(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return bytes(out)


def nested_image_pdf(content, *, crop=None, rotation=0, form_depth=0, form_matrix=b''):
    """One 200-point page drawing the 1x1 image ``/Im1``, optionally inside nested forms ``/Fm``."""
    def stream(data, extra=b''):
        data = data.encode('ascii')
        return b'<< /Length %d ' % len(data) + extra + b' >>\nstream\n' + data + b'\nendstream'

    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', None,
               (b'<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceRGB /BitsPerComponent 8 '
                b'/Length 3 >>\nstream\n\xff\x00\x00\nendstream')]

    def add(data):
        objects.append(data)
        return len(objects)

    child = None
    for _ in range(form_depth):
        resources = b'/Resources << /XObject << /Im1 3 0 R' + (b' /Fm %d 0 R' % child if child else b'') + b' >> >>'
        child = add(stream('/Fm Do' if child else '/Im1 Do',
                           b'/Type /XObject /Subtype /Form /BBox [0 0 200 200] ' + form_matrix + resources))
    resources = b'/XObject << /Im1 3 0 R' + (b' /Fm %d 0 R' % child if child else b'') + b' >>'
    crop_box = b' /CropBox [%s]' % ' '.join(map(str, crop)).encode() if crop else b''
    page = add(b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Rotate %d /Resources << ' % rotation
               + resources + b' >> /Contents %d 0 R' % add(stream(content)) + crop_box + b' >>')
    objects[1] = b'<< /Type /Pages /Count 1 /Kids [%d 0 R] >>' % page
    out, offsets = bytearray(b'%PDF-1.7\n'), []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(b'%d 0 obj\n' % number + obj + b'\nendobj\n')
    xref = len(out)
    out.extend(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1))
    for offset in offsets:
        out.extend(b'%010d 00000 n \n' % offset)
    out.extend(b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, xref))
    return bytes(out)


def controlled_lines(values, threshold=100):
    """Return OCR's public result type, locating authored ink in the supplied rendering."""
    def recognize(_engine, image, *args, **kwargs):
        import numpy as np
        from rapidocr.utils.output import RapidOCROutput

        if isinstance(image, (str, Path)):
            image = Image.open(image)
        gray = np.asarray(Image.fromarray(image).convert('L') if isinstance(image, np.ndarray)
                          else image.convert('L'))
        ink = gray < threshold
        counts = ink.sum(axis=1)
        rows = np.flatnonzero(counts > 2)
        groups = []
        for row in rows:
            if not groups or row > groups[-1][-1] + 2:
                groups.append([int(row)])
            else:
                groups[-1].append(int(row))
        groups = sorted(groups, key=lambda group: int(counts[group].sum()), reverse=True)[:len(values)]
        groups.sort(key=lambda group: group[0])
        if len(groups) != len(values):
            raise AssertionError('fixture text lines are not visible in the OCR input')
        boxes = []
        for group in groups:
            columns = np.flatnonzero(ink[group[0]:group[-1] + 1].any(axis=0))
            left, right = int(columns[0]), int(columns[-1]) + 1
            top, bottom = group[0], group[-1] + 1
            boxes.append([[left, top], [right, top], [right, bottom], [left, bottom]])
        return RapidOCROutput(boxes=np.array(boxes, dtype=np.float32), txts=tuple(values),
                              scores=tuple(0.99 for _ in values))  # type: ignore[arg-type]
    return recognize


class VisualConversionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.stage = self.root / 'stage'
        self.stage.mkdir()
        self.source = self.root / 'source.pdf'
        self.source.write_bytes(scanned_pdf(raster()))

    def convert(self, **kwargs):
        with without_models():  # Spec 0006 R6: no page may need the second-opinion packages
            stage_pdf(self.source, self.stage, **kwargs)

    def outputs(self):
        document = (self.stage / 'document.md').read_bytes()
        mapping = json.loads((self.stage / 'mapping.json').read_text(encoding='utf-8'))
        report = json.loads((self.stage / 'report.json').read_text(encoding='utf-8'))
        return document, mapping, report

    def test_scanned_body_below_native_header_default_mode(self):
        # Independently confirm the image is not native PDF text and is visibly rendered.
        with pypdfium2.PdfDocument(self.source) as pdf:
            page = pdf[0]
            text = page.get_textpage()
            self.assertEqual(text.get_text_bounded().strip(), 'Running header')
            rendered = page.render(scale=3).to_pil().convert('RGB')
            self.assertLess(min(rendered.crop((30, 150, 570, 420)).convert('L').getextrema()), 50)
            text.close()
            page.close()
        self.convert()
        document, mapping, report = self.outputs()
        text = document.decode('utf-8')
        self.assertIn('Running header', text)
        for value in ('-5', '+8', 'mm', '±'):
            self.assertIn(value, text)
        self.assertNotRegex(text, r'!\[[^]]*\]\(')
        self.assertFalse(list(self.stage.glob('images/*.png')))
        self.assertEqual(mapping['original_sha256'], hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(mapping['coverage']['pages'][0]['pdf_page'], 1)
        self.assertEqual(mapping['coverage']['pages'][0]['method'], 'mixed')
        self.assertTrue(any(block['method'] == 'ocr' and block['box'] is not None
                            for block in report['pages'][0]['blocks']))
        for item in mapping['items']:
            if item['kind'] == 'text':
                start, end = item['byte_range']
                self.assertLess(start, end)
                self.assertTrue(document[start:end].decode('utf-8'))
                self.assertEqual(item['locations'], [{'pdf_page': 1}])

    def test_a_file_icon_is_not_read_or_rendered(self):
        icon = b'1 1 0 rg 0 0 20 20 re f 0 0 0 RG 2 w 6 6 m 14 14 l S'
        image_only = b'q 180 0 0 90 10 60 cm /Im1 Do Q'

        def read(name, data):
            """(report page, reading copy without the attachment notice, the PNG files) of one conversion."""
            self.source.write_bytes(data)
            self.stage = self.root / name
            self.stage.mkdir()
            self.convert(images=True)
            document, _, report = self.outputs()
            page = report['pages'][0]
            notices = [b for b in page['blocks'] if b['kind'] == 'notice'
                       and b'attached file' in document[slice(*b['byte_range'])]]
            for block in notices:
                start, end = block['byte_range']
                document = document[:start] + document[end + 2:]
                page['blocks'].remove(block)
            for block in page['blocks']:
                del block['byte_range']  # the notice shifts what follows it
            return page, document, {path.name: path.read_bytes() for path in sorted(self.stage.glob('images/*'))}

        for scan, contents in (('header', None), ('page', image_only)):
            data = scanned_pdf(raster(), contents)
            page, document, images = read(scan, data)
            self.assertTrue(images)
            self.assertIn(b'Tolerance', document)  # real OCR reads the scan
            for place, rect in (('beside', (163, 122, 183, 142)), ('over', (30, 122, 50, 142))):
                with self.subTest(scan=scan, icon=place):
                    def annotated(subtype, data=data, rect=rect):
                        return with_annotation(data, subtype, page_number=1, rect=rect, appearance=icon)

                    after, copy, crops = read(f'{scan}-{place}', annotated(b'FileAttachment'))
                    self.assertEqual(after['issues'], sorted([*page['issues'], 'attachment_omitted']))
                    self.assertEqual(after['status'], 'partial')
                    self.assertEqual((copy, crops), (document, images))
                    self.assertEqual(after['blocks'], page['blocks'])
                    # Any other annotation with the same appearance is still part of what is seen.
                    self.assertNotEqual(read(f'{scan}-{place}-stamp', annotated(b'Stamp'))[2], images)

    def test_requested_visual_is_embedded_and_hash_matches(self):
        self.convert(images=True)
        document, mapping, report = self.outputs()
        text = document.decode('utf-8')
        embeds = re.findall(r'!\[[^]]*\]\((images/\d+\.png)\)', text)
        self.assertTrue(embeds)
        for path in embeds:
            data = (self.stage / path).read_bytes()
            self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
            with Image.open(self.stage / path) as image:
                image.verify()
            asset, = [asset for asset in report['assets'] if asset['path'] == path]
            self.assertEqual(asset['sha256'], hashlib.sha256(data).hexdigest())
            self.assertTrue(any(path.encode() in document[slice(*item['byte_range'])]
                                and item['locations'] == [{'pdf_page': 1}]
                                for item in mapping['items'] if item['kind'] == 'figure'))

    def coincident_source(self, native):
        content = (b'q 180 0 0 90 10 60 cm /Im1 Do Q '
                   + f'BT /F1 11.1 Tf 3 Tr 16 124 Td (Limit: {native} to +8 mm) Tj ET'.encode())
        self.source.write_bytes(scanned_pdf(raster(), content))
        with pypdfium2.PdfDocument(self.source) as pdf:
            page = pdf[0]
            textpage = page.get_textpage()
            self.assertIn(f'Limit: {native} to +8 mm', textpage.get_text_bounded())
            textpage.close()
            page.close()

    def test_coincident_matching_text_is_not_duplicated(self):
        from rapidocr import RapidOCR

        self.coincident_source('-5')
        with mock.patch.object(RapidOCR, '__call__', controlled_lines(['Limit: -5 to +8 mm', 'Tolerance: ± 3 mm'])):
            self.convert()
        document, _, _ = self.outputs()
        self.assertEqual(document.decode('utf-8').count('Limit: -5 to +8 mm'), 1)

    def test_coincident_line_end_hyphen_is_no_conflict(self):
        from rapidocr import RapidOCR

        self.source.write_bytes(scanned_pdf(raster(), (
            b'q 180 0 0 90 10 60 cm /Im1 Do Q BT /F1 11.1 Tf 3 Tr 16 124 Td (Limit: -5 to inter-) Tj ET '
            b'BT /F1 11.1 Tf 3 Tr 16 106 Td (national 3 mm) Tj ET')))
        with pypdfium2.PdfDocument(self.source) as pdf:
            self.assertIn('inter\x02national', pdf[0].get_textpage().get_text_bounded())
        with mock.patch.object(RapidOCR, '__call__', controlled_lines(['Limit: -5 to inter-', 'national 3 mm'])):
            self.convert()
        document, _, report = self.outputs()
        page = report['pages'][0]
        self.assertEqual((page['status'], page['issues']), ('partial', ['visual_content_omitted']))  # no conflict
        self.assertEqual(document.count(b'inter-\nnational'), 1)
        self.assertNotIn(b'\x02', document)

    def test_coincident_conflict_keeps_both_readings(self):
        from rapidocr import RapidOCR

        self.coincident_source('-6')
        with (mock.patch.object(RapidOCR, '__init__', return_value=None),
              mock.patch.object(RapidOCR, '__call__', autospec=True,
                                side_effect=controlled_lines(['Limit: -5 to +8 mm', 'Tolerance: ± 3 mm'])) as recognize):
            self.convert()
        self.assertTrue(recognize.called)
        document, mapping, report = self.outputs()
        self.assertIn('Limit: -6 to +8 mm', document.decode('utf-8'))
        self.assertIn('Limit: -5 to +8 mm', document.decode('utf-8'))
        page = report['pages'][0]
        self.assertEqual((page['status'], mapping['coverage']['pages'][0]['status']), ('partial', 'partial'))
        self.assertEqual(page['issues'], ['ocr_native_conflict', 'structure_unresolved', 'visual_content_omitted'])
        self.assertNotIn('docling', page['engines'])

        image = Image.new('RGB', (1200, 360), 'white')
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 74)
        ImageDraw.Draw(image).text((40, 35), 'State: OFF', font=font, fill='black')
        content = (b'q 180 0 0 90 10 60 cm /Im1 Do Q '
                   b'BT /F1 11.1 Tf 3 Tr 16 124 Td (State: ON) Tj ET')
        self.source.write_bytes(scanned_pdf(image, content))
        with pypdfium2.PdfDocument(self.source) as pdf:
            page = pdf[0]
            textpage = page.get_textpage()
            self.assertEqual(textpage.get_text_bounded().strip(), 'State: ON')
            native_box = textpage.get_charbox(0)
            rendered = page.render(scale=4).to_pil().convert('RGB')
            boxes = controlled_lines(['State: OFF'])(None, rendered).boxes
            assert boxes is not None
            ocr_box = boxes[0]
            self.assertLess(ocr_box[0][0], native_box[2] * 4)
            self.assertGreater(ocr_box[2][0], native_box[0] * 4)
            self.assertLess(ocr_box[0][1], (200 - native_box[1]) * 4)
            self.assertGreater(ocr_box[2][1], (200 - native_box[3]) * 4)
            textpage.close()
            page.close()
        self.stage = self.root / 'second-stage'
        self.stage.mkdir()
        with (mock.patch.object(RapidOCR, '__init__', return_value=None),
              mock.patch.object(RapidOCR, '__call__', autospec=True,
                                side_effect=controlled_lines(['State: OFF']))):
            self.convert()
        document, mapping, report = self.outputs()
        self.assertIn('State: ON', document.decode('utf-8'))
        self.assertIn('State: OFF', document.decode('utf-8'))
        self.assertEqual(report['pages'][0]['issues'],
                         ['ocr_native_conflict', 'structure_unresolved', 'visual_content_omitted'])
        self.assertNotIn('docling', report['pages'][0]['engines'])
        self.assertEqual(mapping['coverage']['pages'][0]['status'], 'partial')
        self.assertEqual(report['status'], 'partial')
        self.assertIn('differs from the native text', document.decode('utf-8'))

    def test_ocr_conflict_with_order_or_table_dispute_keeps_both_readings_and_every_issue(self):
        from rapidocr import RapidOCR

        conflict = (b'q 180 0 0 90 10 60 cm /Im1 Do Q '
                    b'BT /F1 11.1 Tf 3 Tr 16 124 Td (Limit: -6 to +8 mm) Tj ET ')
        order = ' '.join((line('Left top', 20, 190), line('Left bottom', 20, 170),
                          line('Right top', 110, 190), line('Right bottom', 110, 170)))
        for name, extra in (('order', order), ('table', grid(variant='missing_parent'))):
            with self.subTest(name=name):
                positioned = b'q 1 0 0 1 0 -60 cm ' + conflict + b'Q ' if name == 'table' else conflict
                self.source.write_bytes(scanned_pdf(raster(), positioned + b'q ' + extra.encode() + b' Q'))
                self.stage = self.root / name
                self.stage.mkdir()
                with (mock.patch.object(RapidOCR, '__init__', return_value=None),
                      mock.patch.object(RapidOCR, '__call__', autospec=True,
                                        side_effect=controlled_lines(['Limit: -5 to +8 mm', 'Tolerance: ± 3 mm']))):
                    self.convert()
                document, mapping, report = self.outputs()
                page = report['pages'][0]
                issues = ['ocr_native_conflict', 'structure_unresolved', 'visual_content_omitted']
                self.assertEqual(page['issues'], sorted(issues + ['table_unresolved'] if name == 'table' else issues))
                self.assertEqual((page['status'], mapping['coverage']['pages'][0]['status']), ('partial', 'partial'))
                self.assertIn(b'Limit: -6 to +8 mm', document)
                self.assertIn(b'Limit: -5 to +8 mm', document)
                self.assertFalse(any(item['kind'] == 'table' for item in mapping['items']))
                self.assertNotIn('docling', page['engines'])
                self.assertNotIn('docling', [engine['name'] for engine in report['engines']])

    def test_ocr_only_table_has_no_csv_or_row_claims(self):
        from rapidocr import RapidOCR

        image = Image.new('RGB', (1200, 360), 'white')
        draw = ImageDraw.Draw(image)
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 55)
        for y, row in zip((20, 130, 240), ('Code    Value', '001       -5', '002       +8'), strict=True):
            draw.text((40, y), row, font=font, fill='black')
        self.source.write_bytes(scanned_pdf(image))
        with mock.patch.object(RapidOCR, '__call__', controlled_lines(['Code Value', '001 -5', '002 +8'])):
            self.convert()
        document, mapping, report = self.outputs()
        for value in ('001', '-5', '002', '+8'):
            self.assertIn(value, document.decode('utf-8'))
        self.assertFalse(list(self.stage.glob('tables/*.csv')))
        self.assertFalse(any(item['kind'] == 'table' or item.get('rows') for item in mapping['items']))
        self.assertEqual(mapping['coverage']['pages'][0]['status'], 'partial')
        self.assertTrue(any(block['method'] == 'generated' and block['kind'] == 'notice'
                            for block in report['pages'][0]['blocks']))

    def test_required_ocr_model_missing_is_fatal_without_staged_output(self):
        from rapidocr import RapidOCR

        with (mock.patch.object(RapidOCR, '__call__', side_effect=FileNotFoundError('missing model')),
              self.assertRaises(InspectionError) as error):
            self.convert()
        self.assertEqual(error.exception.code, 'ocr_unavailable')
        self.assertFalse(list(self.stage.iterdir()))

    def test_graphic_without_images_is_a_gap_not_blank(self):
        from rapidocr import RapidOCR
        from rapidocr.utils.output import RapidOCROutput

        image = Image.new('RGB', (1200, 360), 'white')
        ImageDraw.Draw(image).rectangle((100, 40, 1100, 320), fill='blue')
        self.source.write_bytes(scanned_pdf(image))
        with mock.patch.object(RapidOCR, '__call__', return_value=RapidOCROutput()):
            self.convert()
        document, mapping, report = self.outputs()
        self.assertIn('Running header', document.decode('utf-8'))
        self.assertEqual(mapping['coverage']['pages'][0]['status'], 'partial')
        self.assertTrue(report['pages'][0]['issues'])
        self.assertFalse(list(self.stage.glob('images/*.png')))
        self.assertNotRegex(document.decode('utf-8'), r'!\[[^]]*\]\(')

    def repeated_clipped_source(self):
        image = Image.new('RGB', (1200, 360), 'red')
        ImageDraw.Draw(image).rectangle((0, 0, 599, 359), fill='blue')
        content = (b'BT /F1 12 Tf 20 180 Td (Running header) Tj ET '
                   b'q 10 60 80 40 re W n 160 0 0 40 10 60 cm /Im1 Do Q '
                   b'q 110 60 80 40 re W n 160 0 0 40 110 60 cm /Im1 Do Q')
        self.source.write_bytes(scanned_pdf(image, content))
        with pypdfium2.PdfDocument(self.source) as pdf:
            page = pdf[0]
            rendered = page.render(scale=2).to_pil().convert('RGB')
            self.assertGreater(rendered.getpixel((60, 240))[2], 200)
            self.assertGreater(rendered.getpixel((260, 240))[2], 200)
            self.assertEqual(rendered.getpixel((190, 240)), (255, 255, 255))
            page.close()

    def test_repeated_clipped_images_omitted_by_default(self):
        from rapidocr import RapidOCR
        from rapidocr.utils.output import RapidOCROutput

        self.repeated_clipped_source()
        with mock.patch.object(RapidOCR, '__call__', return_value=RapidOCROutput()):
            self.convert()
        document, mapping, _ = self.outputs()
        self.assertNotRegex(document.decode('utf-8'), r'!\[[^]]*\]\(')
        self.assertFalse(list(self.stage.glob('images/*.png')))
        self.assertEqual(mapping['coverage']['pages'][0]['status'], 'partial')

    def test_repeated_clipped_images_are_visible_crops_with_provenance(self):
        import numpy as np
        from rapidocr import RapidOCR
        from rapidocr.utils.output import RapidOCROutput

        self.repeated_clipped_source()
        with mock.patch.object(RapidOCR, '__call__', return_value=RapidOCROutput()):
            self.convert(images=True)
        document, mapping, report = self.outputs()
        embeds = re.findall(r'!\[[^]]*\]\((images/\d+\.png)\)', document.decode('utf-8'))
        self.assertEqual(embeds, ['images/0001.png', 'images/0002.png'])
        for path, box in zip(embeds, ([10, 60, 90, 100], [110, 60, 190, 100]), strict=True):
            data = (self.stage / path).read_bytes()
            with Image.open(self.stage / path) as crop:
                pixels = np.asarray(crop.convert('RGB'))
                r, g, b = pixels[:, :, 0], pixels[:, :, 1], pixels[:, :, 2]
                self.assertTrue(((b > 200) & (r < 50)).any())
                self.assertFalse(((r > 200) & (g < 50) & (b < 50)).any())
            asset, = [asset for asset in report['assets'] if asset['path'] == path]
            self.assertEqual(asset['sha256'], hashlib.sha256(data).hexdigest())
            figures = [item for item in mapping['items'] if item['kind'] == 'figure'
                       and document[slice(*item['byte_range'])].decode('utf-8').endswith(f']({path})')]
            self.assertEqual(len(figures), 1)
            self.assertEqual(figures[0]['locations'], [{'pdf_page': 1}])
            blocks = [block for block in report['pages'][0]['blocks']
                      if block['byte_range'] == figures[0]['byte_range']]
            self.assertEqual(len(blocks), 1)
            self.assertEqual(blocks[0]['box'], box)
        self.assertEqual(mapping['original_sha256'], hashlib.sha256(self.source.read_bytes()).hexdigest())

    def test_image_boxes_are_unrotated_page_coordinates_clipped_to_the_page(self):
        from rapidocr import RapidOCR
        from rapidocr.utils.output import RapidOCROutput

        # Two adjacent 80 x 100 tiles with the first repeated, a strip that reaches 9.75 past the page's right
        # edge and an image wholly outside it, on a page displayed rotated.
        tiles = ' '.join(f'q {w} 0 0 {h} {x} {y} cm /Im1 Do Q' for w, h, x, y in (
            (80, 100, 0, 0), (80, 100, 80, 0), (80, 100, 0, 0), (80, 100, 40, 0), (10, 100, 199.75, 0),
            (10, 10, 210, 210)))
        # Two form matrices x -> .5x + .1, then scale 100 and translation (10, 20), place the image at
        # [25, 35, 50, 60]; the crop box cuts it to [30, 40, 50, 60].
        form = {'form_depth': 2, 'form_matrix': b'/Matrix [.5 0 0 .5 .1 .1] '}
        cases = (
            ('tiles', nested_image_pdf(tiles, rotation=90),
             [[0, 0, 80, 100], [0, 0, 80, 100], [40, 0, 120, 100], [80, 0, 160, 100], [199.75, 0, 200, 100]]),
            ('forms', nested_image_pdf('q 100 0 0 100 10 20 cm /Fm Do Q', crop=(30, 40, 130, 140), rotation=270,
                                       **form), [[30, 40, 50, 60]]),
            # x -> .001x in the form, then x -> .001x + 100 on the page: tiny, but still a placement.
            ('tiny', nested_image_pdf('q 0.001 0 0 100 100 0 cm /Fm Do Q', form_depth=1,
                                      form_matrix=b'/Matrix [.001 0 0 1 0 0] '), [[100, 0, 100.000001, 100]]),
        )
        for name, data, expected in cases:
            with self.subTest(name):
                self.stage = self.root / name
                self.stage.mkdir()
                self.source.write_bytes(data)
                with mock.patch.object(RapidOCR, '__call__', return_value=RapidOCROutput()):
                    self.convert(images=True)
                _, _, report = self.outputs()
                boxes = [block['box'] for block in report['pages'][0]['blocks'] if block['kind'] == 'figure']
                self.assertEqual(len(boxes), len(expected), boxes)
                for box, want in zip(boxes, expected, strict=True):
                    for got, value in zip(box, want, strict=True):
                        self.assertAlmostEqual(got, value, delta=0.001)
                if name == 'tiny':  # the coordinate tolerance above would also accept a collapsed box
                    self.assertAlmostEqual(boxes[0][2] - boxes[0][0], 1e-6, delta=1e-7)

    def test_graphic_without_text_can_be_preserved_on_request(self):
        from rapidocr import RapidOCR
        from rapidocr.utils.output import RapidOCROutput

        image = Image.new('RGB', (1200, 360), 'white')
        ImageDraw.Draw(image).rectangle((100, 40, 1100, 320), fill='blue')
        self.source.write_bytes(scanned_pdf(image, b'q 180 0 0 90 10 60 cm /Im1 Do Q'))
        with (mock.patch.object(RapidOCR, '__init__', return_value=None),
              mock.patch.object(RapidOCR, '__call__', return_value=RapidOCROutput())):
            self.convert(images=True)
        document, mapping, report = self.outputs()
        self.assertEqual(mapping['coverage']['pages'][0]['status'], 'visual_only')
        figures = [item for item in mapping['items'] if item['kind'] == 'figure']
        self.assertTrue(figures)
        self.assertEqual(figures[0]['locations'], [{'pdf_page': 1}])
        self.assertIn(b'images/', document[slice(*figures[0]['byte_range'])])
        self.assertTrue(report['assets'])
        self.assertEqual(report['pages'][0]['issues'], ['no_native_text'])
        self.assertEqual(report['status'], 'ok')

    def test_real_ocr_text_free_graphics_are_visual_only_when_preserved(self):
        for shape in ('rectangle', 'ellipse', 'solid'):
            with self.subTest(shape=shape):
                image = Image.new('RGB', (1200, 360), 'blue' if shape == 'solid' else 'white')
                draw = ImageDraw.Draw(image)
                if shape == 'rectangle':
                    draw.rectangle((100, 40, 1100, 320), fill='blue')
                elif shape == 'ellipse':
                    draw.ellipse((300, 70, 900, 290), fill='blue')
                self.source.write_bytes(scanned_pdf(image, b'q 180 0 0 90 10 60 cm /Im1 Do Q'))
                with pypdfium2.PdfDocument(self.source) as pdf:
                    page = pdf[0]
                    text = page.get_textpage()
                    self.assertFalse(text.get_text_bounded().strip())
                    rendered = page.render(scale=4).to_pil().convert('RGB')
                    self.assertEqual(rendered.getpixel((400, 380)), (0, 0, 255))
                    text.close()
                    page.close()
                self.stage = self.root / f'stage-{shape}'
                self.stage.mkdir()
                self.convert(images=True)
                document, mapping, report = self.outputs()
                self.assertEqual(mapping['coverage']['pages'][0]['status'], 'visual_only')
                self.assertEqual(report['status'], 'ok')
                self.assertFalse(any(block['method'] == 'ocr' for block in report['pages'][0]['blocks']))
                self.assertTrue(any(item['kind'] == 'figure' for item in mapping['items']))
                embed, = re.findall(rb'!\[[^]]*\]\((images/\d+\.png)\)', document)
                with Image.open(self.stage / embed.decode()) as crop:
                    self.assertEqual(crop.convert('RGB').getpixel((crop.width // 2, crop.height // 2)),
                                     (0, 0, 255))

    def test_real_ocr_omitted_graphic_is_a_gap_without_text_claims(self):
        image = Image.new('RGB', (1200, 360), 'blue')
        self.source.write_bytes(scanned_pdf(image))
        with pypdfium2.PdfDocument(self.source) as pdf:
            page = pdf[0]
            text = page.get_textpage()
            self.assertEqual(text.get_text_bounded().strip(), 'Running header')
            rendered = page.render(scale=4).to_pil().convert('RGB')
            self.assertEqual(rendered.getpixel((400, 380)), (0, 0, 255))
            text.close()
            page.close()
        self.convert()
        document, mapping, report = self.outputs()
        self.assertIn(b'Running header', document)
        self.assertEqual(mapping['coverage']['pages'][0]['status'], 'partial')
        self.assertFalse(any(block['method'] == 'ocr' for block in report['pages'][0]['blocks']))
        self.assertFalse(list(self.stage.glob('images/*.png')))

    def test_real_ocr_preserves_short_raster_labels(self):
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 160)
        for label in ('1', 'ON'):
            with self.subTest(label=label):
                image = Image.new('RGB', (1200, 360), 'white')
                ImageDraw.Draw(image).text((400, 100), label, font=font, fill='black')
                self.source.write_bytes(scanned_pdf(image, b'q 180 0 0 90 10 60 cm /Im1 Do Q'))
                with pypdfium2.PdfDocument(self.source) as pdf:
                    page = pdf[0]
                    text = page.get_textpage()
                    self.assertFalse(text.get_text_bounded().strip())
                    rendered = page.render(scale=4).to_pil().convert('L')
                    self.assertLess(rendered.getextrema()[0], 50)
                    text.close()
                    page.close()
                self.stage = self.root / f'stage-label-{label}'
                self.stage.mkdir()
                self.convert(images=True)
                document, mapping, report = self.outputs()
                self.assertEqual(mapping['coverage']['pages'][0]['status'], 'text')
                blocks = [block for block in report['pages'][0]['blocks'] if block['method'] == 'ocr']
                self.assertTrue(any(document[slice(*block['byte_range'])].decode('utf-8') == label
                                    for block in blocks))

    def test_faint_short_raster_label_is_retained_with_uncertainty(self):
        from rapidocr import RapidOCR

        image = Image.new('RGB', (1200, 360), 'white')
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 160)
        ImageDraw.Draw(image).text((400, 100), '1', font=font, fill=(248, 248, 248))
        self.source.write_bytes(scanned_pdf(image, b'q 180 0 0 90 10 60 cm /Im1 Do Q'))
        with pypdfium2.PdfDocument(self.source) as pdf:
            page = pdf[0]
            text = page.get_textpage()
            self.assertFalse(text.get_text_bounded().strip())
            rendered = page.render(scale=4).to_pil().convert('L')
            low, high = rendered.getextrema()
            self.assertGreaterEqual(low, 247)
            self.assertLess(low, high)
            self.assertEqual(high, 255)
            text.close()
            page.close()
        with (mock.patch.object(RapidOCR, '__init__', return_value=None),
              mock.patch.object(RapidOCR, '__call__', autospec=True,
                                side_effect=controlled_lines(['1'], threshold=255)) as recognize):
            self.convert(images=True)
        self.assertTrue(recognize.called)
        document, mapping, report = self.outputs()
        blocks = [block for block in report['pages'][0]['blocks'] if block['method'] == 'ocr']
        self.assertTrue(any(document[slice(*block['byte_range'])].decode('utf-8') == '1'
                            for block in blocks))
        self.assertIn('ocr_uncertain', report['pages'][0]['issues'])
        self.assertIn('could not be recognized reliably', document.decode('utf-8'))
        self.assertTrue(any(block['method'] == 'generated' and block['kind'] == 'notice'
                            for block in report['pages'][0]['blocks']))
        self.assertEqual(mapping['coverage']['pages'][0]['status'], 'partial')
        self.assertEqual(report['status'], 'partial')

    def test_entirely_unusable_nonblank_input_is_fatal(self):
        from rapidocr import RapidOCR
        from rapidocr.utils.output import RapidOCROutput

        image = Image.new('RGB', (1200, 360), 'white')
        ImageDraw.Draw(image).rectangle((100, 40, 1100, 320), fill='blue')
        self.source.write_bytes(scanned_pdf(image, b'q 180 0 0 90 10 60 cm /Im1 Do Q'))
        with (mock.patch.object(RapidOCR, '__call__', return_value=RapidOCROutput()),
              self.assertRaises(InspectionError) as error):
            self.convert()
        self.assertEqual(error.exception.code, 'no_usable_content')
        self.assertFalse(list(self.stage.iterdir()))

    def test_real_rapidocr_sees_authored_raster(self):
        from rapidocr import RapidOCR
        result = RapidOCR()(raster())
        texts = getattr(result, 'txts', None)
        self.assertTrue(texts)
        recognized = ' '.join(texts or ())
        for value in ('-5', '+8', 'mm', '±'):
            self.assertIn(value, recognized)
