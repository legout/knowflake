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
from PIL import Image, ImageDraw, ImageFont

from knowflake_convert.conversion import stage_pdf


def raster():
    image = Image.new('RGB', (1200, 360), 'white')
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 74)
    draw.text((40, 35), 'Limit: -5 to +8 mm', font=font, fill='black')
    draw.text((40, 155), 'Tolerance: ± 3 mm', font=font, fill='black')
    return image


def scanned_pdf(image):
    # Header is a real PDF text object; the independent body is a single RGB image.
    raw = zlib.compress(image.tobytes())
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
        from docling.backend.docling_parse_backend import DoclingParseDocumentBackend
        from docling.datamodel.base_models import ConversionStatus, InputFormat
        from docling.datamodel.document import ConversionResult, InputDocument
        from docling.document_converter import DocumentConverter
        from docling_core.types.doc.base import Size
        from docling_core.types.doc.document import DoclingDocument

        source = InputDocument(self.source, format=InputFormat.PDF, backend=DoclingParseDocumentBackend)
        opinion = DoclingDocument(name='inconclusive')
        opinion.add_page(page_no=1, size=Size(width=200, height=200))
        response = ConversionResult(input=source, status=ConversionStatus.SUCCESS, document=opinion)
        models = self.root / 'models'
        models.mkdir(exist_ok=True)
        with (mock.patch.object(DocumentConverter, 'initialize_pipeline', return_value=None),
              mock.patch.object(DocumentConverter, 'convert', autospec=True, return_value=response)):
            return stage_pdf(self.source, self.stage, artifacts_path=models, **kwargs)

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

    def test_real_rapidocr_sees_authored_raster(self):
        from rapidocr import RapidOCR
        result = RapidOCR()(raster())
        texts = getattr(result, 'txts', None)
        self.assertTrue(texts)
        recognized = ' '.join(texts or ())
        for value in ('-5', '+8', 'mm', '±'):
            self.assertIn(value, recognized)
