"""Digital conversion against hand-positioned, synthetic source pages."""

import builtins
import contextlib
import dataclasses
import hashlib
import html
import importlib
import importlib.util
import io
import json
import logging
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pypdfium2
from knowflake_convert import InspectionError, convert_pdf, inspect_pdf
from test_extraction import positioned_pdf as unicode_pdf
from test_inspection import make_pdf
from test_outline import outlined_pdf as add_outline

CPU_AVAILABLE = importlib.util.find_spec('liteparse') is not None
MODELS = {'docling', 'docling_core', 'docling_ibm_models', 'torch', 'torchvision'}


@contextlib.contextmanager
def without_models():
    """Refuse every import of the second-opinion packages (Spec 0006 R6): the CPU extra no longer installs them."""
    original = builtins.__import__

    def importing(name, *args, **kwargs):
        if name.split('.')[0] in MODELS:
            raise AssertionError(f'{name} is not part of the CPU extra')
        return original(name, *args, **kwargs)

    with mock.patch.object(builtins, '__import__', importing):
        yield


def line(text, x, y, size=10):
    return f'BT /F1 {size} Tf {x} {y} Td ({text}) Tj ET'


def outlined_pdf(entries, pages):
    # Reuse the outline writer, but supply page streams positioned independently
    # of bookmark destinations. It requires the three fixed page object IDs.
    with mock.patch('test_outline.make_pdf', return_value=make_pdf(pages)):
        return add_outline(entries)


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


SENTINEL = b'INERT_ATTACHMENT_PAYLOAD_748291'
NAME = b'INERT_ATTACHMENT_NAME_561034'


def with_annotation(data, subtype, *, page_number=2, rect=(20, 20, 40, 40), appearance=None):
    """Add an annotation to a page of a synthetic PDF."""
    previous = int(data.rsplit(b'startxref\n', 1)[1].splitlines()[0])
    page_id = 6 + 2 * (page_number - 1)
    matches = re.findall(rb'(?:^|\n)%d 0 obj\n(.*?)\nendobj' % page_id, data, re.DOTALL)
    assert matches
    page = matches[-1][:-2] + b' /Annots [30 0 R] >>'
    annotation = (b'<< /Type /Annot /Subtype /' + subtype +
                  b' /Rect [%d %d %d %d] /FS 31 0 R >>' % rect)
    objects = [(page_id, page), (30, annotation), (31, b'<< /Type /Filespec /F (inert) >>')]
    if appearance is not None:  # a 20 x 20 form drawn as the annotation's icon
        objects[1] = (30, annotation[:-2] + b' /F 0 /AP << /N 32 0 R >> >>')
        objects.append((32, b'<< /Type /XObject /Subtype /Form /BBox [0 0 20 20] /Length %d >>\nstream\n'
                        % len(appearance) + appearance + b'\nendstream'))
    out = bytearray(data)
    offsets = []
    for number, body in objects:
        offsets.append(len(out))
        out.extend(f'{number} 0 obj\n'.encode() + body + b'\nendobj\n')
    xref = len(out)
    out.extend(b'xref\n%d 1\n%010d 00000 n \n30 %d\n' % (page_id, offsets[0], len(offsets) - 1))
    out.extend(b''.join(b'%010d 00000 n \n' % offset for offset in offsets[1:]))
    out.extend(f'trailer\n<< /Size {29 + len(offsets)} /Root 1 0 R /Prev {previous} >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return bytes(out)


def with_attachment(data, *, associated=False):
    """Append an embedded file, without ever opening the attachment."""
    previous = int(data.rsplit(b'startxref\n', 1)[1].splitlines()[0])
    out = bytearray(data)
    offsets = []
    catalogs = re.findall(rb'(?:^|\n)1 0 obj\n(.*?)\nendobj', data, re.DOTALL)
    assert catalogs
    catalog = catalogs[-1][:-2]
    catalog += (b' /AF [20 0 R] >>' if associated else
                b' /Names << /EmbeddedFiles << /Names [(' + NAME + b') 20 0 R] >> >> >>')
    for number, body in [(1, catalog),
                         (20, b'<< /Type /Filespec /F (' + NAME + b') /EF << /F 21 0 R >> >>'),
                         (21, b'<< /Type /EmbeddedFile /Length %d >>\nstream\n' % len(SENTINEL) + SENTINEL + b'\nendstream')]:
        offsets.append(len(out))
        out.extend(f'{number} 0 obj\n'.encode() + body + b'\nendobj\n')
    xref = len(out)
    out.extend(b'xref\n1 1\n%010d 00000 n \n20 2\n%010d 00000 n \n%010d 00000 n \n' % tuple(offsets))
    out.extend(f'trailer\n<< /Size 22 /Root 1 0 R /Prev {previous} >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return bytes(out)


def multi_batch_bookmark_pdf():
    pages = [' '.join([line('Next section', 20, 185, 16),
                       line('1 Introduction' if i == 1 else f'body page {i + 1}', 20, 158 if i == 0 else 145, 14)])
             for i in range(17)]
    data = make_pdf(pages)
    previous = int(data.rsplit(b'startxref\n', 1)[1].splitlines()[0])
    out = bytearray(data)
    offsets = []
    for number, body in [
        (1, b'<< /Type /Catalog /Pages 2 0 R /Outlines 100 0 R >>'),
        (100, b'<< /Type /Outlines /First 101 0 R /Last 102 0 R /Count 2 >>'),
        (101, b'<< /Title (Next section) /Parent 100 0 R /Next 102 0 R /Dest [6 0 R /XYZ 0 180 null] >>'),
        (102, b'<< /Title (1 Introduction) /Parent 100 0 R /Prev 101 0 R /Dest [8 0 R /XYZ 0 150 null] >>'),
    ]:
        offsets.append(len(out))
        out.extend(f'{number} 0 obj\n'.encode() + body + b'\nendobj\n')
    xref = len(out)
    out.extend(b'xref\n1 1\n%010d 00000 n \n100 3\n%010d 00000 n \n%010d 00000 n \n%010d 00000 n \n' % tuple(offsets))
    out.extend(f'trailer\n<< /Size 103 /Root 1 0 R /Prev {previous} >>\nstartxref\n{xref}\n%%EOF\n'.encode())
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
        with without_models():  # Spec 0006 R6: no page may need the second-opinion packages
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
        # Stored row by row; LiteParse's block reads the page column by column, and that verified order is written.
        positions = [text.index(s) for s in ('left top', 'left bottom', 'right top', 'right bottom')]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual([p['status'] for p in mapping['coverage']['pages']], ['text', 'text'])
        self.assertEqual(report['status'], 'ok')

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_supplementary_unicode_byte_slice(self):
        data = unicode_pdf(r'BT /F2 12 Tf 20 140 Td (A\201B) Tj ET')
        self.assertIn('A😀B', self.source_text(data)[0])
        self.source.write_bytes(data)
        self.convert()
        document, mapping, report = self.outputs()
        page = report['pages'][0]
        self.assertEqual((page['status'], page['issues']), ('partial', ['structure_unresolved']))  # a code block
        self.assertIn(b'the reading order could not be verified; '
                      b'text outside verified tables follows the order '
                      b'stored in the PDF, which can differ from the printed order', document)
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
    def test_attachment_converts_without_content_requests(self):
        from test_conversion_tables import grid  # it imports this module

        for kind in ('name_tree', 'ruled', 'later_annotation'):
            with self.subTest(kind=kind):
                data = (with_attachment(digital_pdf()) if kind == 'name_tree' else
                        with_attachment(make_pdf([grid()])) if kind == 'ruled' else
                        with_annotation(make_pdf([line('first', 20, 150), line('second', 20, 150)]), b'FileAttachment'))
                self.source.write_bytes(data)
                with pypdfium2.PdfDocument(data) as document:
                    self.assertEqual(document.count_attachments(), 0 if kind == 'later_annotation' else 1)
                    if kind == 'later_annotation':
                        page = document.get_page(1)
                        self.assertEqual(pypdfium2.raw.FPDFPage_GetAnnotCount(page), 1)
                        annot = pypdfium2.raw.FPDFPage_GetAnnot(page, 0)
                        self.assertEqual(pypdfium2.raw.FPDFAnnot_GetSubtype(annot), pypdfium2.raw.FPDF_ANNOT_FILEATTACHMENT)
                        pypdfium2.raw.FPDFPage_CloseAnnot(annot)
                        page.close()
                stream = io.StringIO()
                handler = logging.StreamHandler(stream)
                root = logging.getLogger()
                previous_level = root.level
                root.addHandler(handler)
                root.setLevel(logging.DEBUG)
                with contextlib.ExitStack() as stack:
                    stack.callback(root.setLevel, previous_level)
                    stack.callback(root.removeHandler, handler)
                    calls = [stack.enter_context(mock.patch.object(pypdfium2.raw, name,
                             side_effect=AssertionError('attachment content requested')))
                             for name in ('FPDFDoc_GetAttachment', 'FPDFAnnot_GetFileAttachment',
                                          'FPDFAttachment_GetName', 'FPDFAttachment_GetFile',
                                          'FPDFAttachment_GetValueType', 'FPDFAttachment_GetStringValue',
                                          'FPDFAttachment_GetAFRelationship', 'FPDFAttachment_GetDescription',
                                          'FPDFAttachment_GetSubtype', 'FPDFAttachment_HasKey')]
                    report = convert_pdf(self.source, output=self.root / kind)
                self.assertFalse(any(call.called for call in calls))
                if kind == 'ruled':  # drawn lines: pdfplumber opened the file too
                    self.assertIn('pdfplumber', [engine['name'] for engine in report['engines']])
                self.assertNotIn(SENTINEL.decode(), stream.getvalue())
                self.assertNotIn(NAME.decode(), stream.getvalue())
                for path in (self.root / kind).rglob('*'):
                    if path.is_file():
                        self.assertNotIn(SENTINEL, path.read_bytes())
                        self.assertNotIn(NAME, path.read_bytes())

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_attachment_conversion_leaves_the_callers_logging_as_it_was(self):
        from test_conversion_tables import grid  # it imports this module

        self.source.write_bytes(with_attachment(make_pdf([grid()])))
        convert_pdf(self.source, output=self.root / 'first')  # every engine logger now exists
        names = [name for name, logger in logging.Logger.manager.loggerDict.items()
                 if name.startswith(('pdfminer', 'pdfplumber', 'knowflake')) and isinstance(logger, logging.Logger)]

        def state():
            return {name: (logger.level, logger.disabled, logger.propagate, list(logger.handlers), list(logger.filters))
                    for name in ['', *names] for logger in [logging.getLogger(name)]}

        for outcome, raised_by in (('success', None), ('error', RuntimeError('broken table engine')),
                                   ('interrupt', KeyboardInterrupt())):
            with self.subTest(outcome=outcome), self.assertLogs(level='DEBUG') as logs:
                before = state()
                logging.getLogger('caller').debug('own record before')
                with (contextlib.nullcontext() if raised_by is None else
                      mock.patch('pdfplumber.page.Page.find_tables', side_effect=raised_by)), (
                      contextlib.nullcontext() if raised_by is None else
                      self.assertRaises(KeyboardInterrupt if outcome == 'interrupt' else InspectionError)):
                    convert_pdf(self.source, output=self.root / outcome)
                logging.getLogger('pdfminer.psparser').debug('own engine record after')
                self.assertEqual(state(), before)
                output = '\n'.join(logs.output)
                self.assertNotIn(NAME.decode(), output)
                self.assertNotIn(SENTINEL.decode(), output)
                self.assertIn('own record before', output)
                self.assertIn('own engine record after', output)
                self.assertEqual('DEBUG:knowflake_convert:conversion_failed' in output, outcome == 'error')

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_preflight_observable_failures_are_refused(self):
        LiteParse = importlib.import_module('liteparse').LiteParse
        for target, name, result in [(pypdfium2.raw, 'FPDFAnnot_SetFlags', 0),  # the icon cannot be hidden
                                     (pypdfium2.raw, 'FPDFDoc_GetAttachmentCount', -1),
                                     (pypdfium2.raw, 'FPDFPage_GetAnnotCount', -1),
                                     (pypdfium2.raw, 'FPDFPage_GetAnnot', None),
                                     (pypdfium2.raw, 'FPDFAnnot_GetSubtype', 0),
                                     (pypdfium2.PdfDocument, 'get_page', RuntimeError('page unavailable'))]:
            with self.subTest(failure=name):
                self.source.write_bytes(with_annotation(
                    make_pdf([line('first', 20, 150), line('second', 20, 150)]),
                    b'FileAttachment' if name == 'FPDFAnnot_SetFlags' else b'Text'))
                before = set(self.root.iterdir())
                failure = (mock.patch.object(target, name, side_effect=result) if isinstance(result, Exception)
                           else mock.patch.object(target, name, return_value=result))
                with (failure,
                      mock.patch.object(LiteParse, 'parse', side_effect=AssertionError('parser called')) as parse,
                      mock.patch.object(LiteParse, 'parse_batches', side_effect=AssertionError('parser called')) as parser,
                      mock.patch('pdfplumber.open', side_effect=AssertionError('parser called')) as plumber,
                      mock.patch.object(pypdfium2.raw, 'FPDFAttachment_GetFile', side_effect=AssertionError('payload requested')) as payload,
                      self.assertRaises(InspectionError) as caught):
                    convert_pdf(self.source, output=self.root / 'converted')
                with self.subTest(check='error code'):
                    self.assertEqual(caught.exception.code, 'unsupported_input')
                with self.subTest(check='no downstream parser or attachment payload request'):
                    self.assertFalse(parse.called or parser.called or plumber.called or payload.called)
                with self.subTest(check='no output'):
                    self.assertFalse((self.root / 'converted').exists())
                    self.assertEqual(set(self.root.iterdir()), before)
                    self.assertEqual(list(self.stage.iterdir()), [])

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_literal_objstm_and_harmless_annotation_convert(self):
        for annotated in (False, True):
            with self.subTest(annotated=annotated):
                for path in self.stage.iterdir():
                    path.unlink()
                first = 'ordinary page' if annotated else 'PDF /ObjStm marker'
                data = make_pdf([line(first, 20, 150), line('second', 20, 150)])
                self.source.write_bytes(with_annotation(data, b'Text') if annotated else data)
                with mock.patch('socket.create_connection', side_effect=AssertionError('network forbidden')):
                    self.convert()
                document, _, _ = self.outputs()
                self.assertIn(first, document.decode('utf-8'))

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_unreported_associated_file_reaches_parser_without_exporting_payload(self):
        data = with_attachment(make_pdf([line('ordinary page', 20, 150)]), associated=True)
        self.source.write_bytes(data)
        with pypdfium2.PdfDocument(data) as document:
            self.assertEqual(document.count_attachments(), 0)
            for page in document:
                self.assertEqual(pypdfium2.raw.FPDFPage_GetAnnotCount(page), 0)
                page.close()
        LiteParse = importlib.import_module('liteparse').LiteParse
        original = LiteParse.parse_batches
        calls = []
        def observed(parser, *args, **kwargs):
            calls.append(True)
            yield from original(parser, *args, **kwargs)
        with (mock.patch.object(LiteParse, 'parse_batches', observed),
              mock.patch.object(pypdfium2.raw, 'FPDFAttachment_GetFile', side_effect=AssertionError('payload requested')) as payload,
              mock.patch('socket.create_connection', side_effect=AssertionError('network forbidden'))):
            convert_pdf(self.source, output=self.root / 'converted')
        self.assertTrue(calls, 'page parser was not reached')
        self.assertFalse(payload.called)
        output = self.root / 'converted'
        for path in output.rglob('*'):
            if path.is_file():
                self.assertNotIn(SENTINEL, path.read_bytes())
                self.assertNotIn(NAME, path.read_bytes())
        self.assertIn(b'ordinary page', (output / 'document.md').read_bytes())
        report = json.loads((output / 'report.json').read_text())
        self.assertEqual(report['schema_version'], 1)
        self.assertNotIn('attachment_omitted', report['pages'][0]['issues'])
        self.assertNotIn(b'attached file', (output / 'document.md').read_bytes())

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_ambiguous_repeated_margin_does_not_assign_a_section(self):
        pages = [' '.join([line('Next section', 20, 185, 16), line('unrelated body', 20, 158)]),
                 ' '.join([line('Next section', 20, 185, 16), line('other body', 20, 130)])]
        data = outlined_pdf([('Next section', None, 0, 180)], pages)
        self.source.write_bytes(data)
        bookmark = inspect_pdf(self.source)['outline'][0]
        self.assertEqual((bookmark['support'], bookmark['reason']), ('unresolved', 'ambiguous'))
        self.convert()
        document, mapping, _ = self.outputs()
        text = document.decode('utf-8')
        with self.subTest(check='preserve text without false heading'):
            self.assertIn('unrelated body', text)
            self.assertEqual(text.count('Next section'), 2)
            self.assertNotRegex(text, r'(?m)^#{1,6}\s+Next section\s*$')
        with self.subTest(check='intake-visible uncertainty'):
            self.assertIn(mapping['coverage']['pages'][0]['status'], ('partial', 'unknown', 'failed'))

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_unresolved_bookmark_and_supported_heading_across_batches(self):
        self.source.write_bytes(multi_batch_bookmark_pdf())
        outline = inspect_pdf(self.source)['outline']
        self.assertEqual((outline[0]['support'], outline[0]['reason']), ('unresolved', 'ambiguous'))
        self.assertEqual(outline[1]['support'], 'corroborated')
        LiteParse = importlib.import_module('liteparse').LiteParse
        original = LiteParse.parse_batches
        batches = []
        def observed(parser, *args, **kwargs):
            for batch in original(parser, *args, **kwargs):
                batches.append((batch.start_page, batch.end_page))
                yield batch
        with (mock.patch.object(LiteParse, 'parse_batches', observed),
              mock.patch('socket.create_connection', side_effect=AssertionError('network forbidden'))):
            self.convert()
        self.assertGreater(len(batches), 1)
        document, mapping, _ = self.outputs()
        text = document.decode('utf-8')
        self.assertEqual(text.count('Next section'), 17)
        self.assertNotRegex(text, r'(?m)^#{1,6}\s+Next section\s*$')
        self.assertRegex(text, r'(?m)^#{1,6}\s+1 Introduction\s*$')
        self.assertIn(mapping['coverage']['pages'][0]['status'], ('partial', 'unknown', 'failed'))
        self.assert_occurrence(document, mapping, 'body page 17', 17)

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_literal_decimal_and_numbered_item(self):
        self.source.write_bytes(make_pdf([' '.join([line('1.25 V', 20, 160), line('1. item', 20, 120)])]))
        self.convert()
        document, _, _ = self.outputs()
        text = document.decode('utf-8')
        with self.subTest(value='decimal'):
            self.assertIn('1.25 V', text)
            self.assertNotIn(r'\1.25 V', text)
        with self.subTest(value='numbered item'):
            self.assertNotRegex(text, r'(?m)^\\1[.)]\s+item\s*$')
            self.assertNotRegex(text, r'(?m)^1[.)]\s+item\s*$')
            visible = html.unescape(re.sub(r'\\([!"#$%&\'()*+,\-./:;<=>?@\[\\\]^_`{|}~])', r'\1', text))
            self.assertIn('1. item', visible)

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_partially_clipped_glyph_provenance_stays_in_page(self):
        self.source.write_bytes(make_pdf([line('A', 194, 150, 12)]))
        self.convert()
        document, _, report = self.outputs()
        self.assertIn('A', document.decode('utf-8'))
        native_blocks = [block for block in report['pages'][0]['blocks'] if block['method'] == 'native']
        self.assertTrue(native_blocks)
        for block in native_blocks:
            with self.subTest(box=block['box']):
                if block['box'] is not None:
                    x0, y0, x1, y1 = block['box']
                    self.assertTrue(0 <= x0 < x1 <= 200 and 0 <= y0 < y1 <= 200, block['box'])

    @unittest.skipUnless(CPU_AVAILABLE, 'CPU extra not installed')
    def test_missing_duplicate_and_capped_parser_pages_are_not_silent(self):
        LiteParse = importlib.import_module('liteparse').LiteParse
        self.source.write_bytes(digital_pdf())
        original = LiteParse.parse_batches
        for fault, statuses in (('missing', ['text', 'partial']), ('duplicate', ['partial', 'partial']),
                                ('cap', ['partial', 'partial'])):  # a capped parser returns no blocks at all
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
                    self.convert()
                self.assertTrue(observed, 'fault did not reach LiteParse')
                document, mapping, report = self.outputs()
                self.assertEqual(report['status'], 'partial')
                self.assertEqual([p['status'] for p in report['pages']], statuses)
                self.assertEqual([p['status'] for p in mapping['coverage']['pages']], statuses)
                self.assertEqual([p['issues'] for p in report['pages']],
                                 [[] if status == 'text' else ['structure_unresolved'] for status in statuses])
                self.assertIn(b'the reading order could not be verified; '
                              b'text outside verified tables follows the order '
                              b'stored in the PDF, which can differ from the printed order', document)
                text = document.decode('utf-8')
                for value in ('Ma\u00df: 10 \u00b5m', 'before heading', 'left top', 'left bottom', 'right top',
                              'right bottom'):
                    self.assertEqual(text.count(value), 1, value)
                self.assertEqual(text.count('repeat'), 2)
