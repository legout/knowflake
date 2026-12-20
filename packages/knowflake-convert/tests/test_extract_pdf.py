"""Document extraction contract through the public Python context."""

import hashlib
from importlib.metadata import version
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import pypdfium2
import pypdfium2.raw

from knowflake_convert import InspectionError
from test_inspection import IMAGE, make_pdf
from test_outline import outlined_pdf


def line(text):
    return f'BT /F1 12 Tf 20 150 Td ({text}) Tj ET'


def summary(status, selected, extracted, partial, failed, empty, issues):
    return {'status': status, 'selected_count': selected, 'extracted_count': extracted,
            'partial_count': partial, 'failed_count': failed, 'no_native_text_count': empty,
            'issues': issues}


class ExtractPdfTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'source.pdf'

    def write(self, data):
        self.path.write_bytes(data)
        return self.path

    def test_selection_header_digest_versions_and_physical_labels(self):
        from knowflake_convert import extract_pdf
        data = make_pdf([line('one'), line('two'), line('three'), line('four')], label=True)
        path = self.write(data)
        with extract_pdf(path, pages=iter([4, 1, 3, 4]), characters=True) as doc:
            self.assertEqual((doc.schema_version, doc.kind), (1, 'pdf_extraction'))
            self.assertEqual(doc.source_sha256, hashlib.sha256(data).hexdigest())
            self.assertEqual((doc.page_count, doc.selected_pages, doc.characters), (4, [1, 3, 4], True))
            self.assertEqual(doc.extractor, {'name': 'knowflake-convert', 'version': version('knowflake-convert'),
                                             'backend': 'pypdfium2', 'backend_version': version('pypdfium2'),
                                             'pdfium_version': str(pypdfium2.PDFIUM_INFO.version)})
            self.assertEqual(doc.outline, [])
            self.assertIsNone(doc.summary)
            pages = list(doc)
            self.assertEqual([(p.pdf_page, p.page_label, p.text) for p in pages],
                             [(1, 'iv', 'one'), (3, 'vi', 'three'), (4, 'vii', 'four')])
            self.assertTrue(all(isinstance(p.characters, list) for p in pages))
            self.assertEqual(doc.summary, summary('ok', 3, 3, 0, 0, 0, []))
        self.assertEqual(pages[0].text, 'one')
        self.assertEqual(doc.summary, summary('ok', 3, 3, 0, 0, 0, []))

    def test_outline_is_document_wide_and_preserves_nonlocal_targets(self):
        from knowflake_convert import extract_pdf
        data = outlined_pdf([('Outside', None, 1, None), ('Child', 0, 0, None),
                             ('Remote', None, None, None)])
        with extract_pdf(self.write(data), pages=[3, 1, 3]) as doc:
            self.assertEqual(doc.outline, [{'title': 'Outside', 'depth': 1, 'pdf_page': 2},
                                           {'title': 'Child', 'depth': 2, 'pdf_page': 1},
                                           {'title': 'Remote', 'depth': 1, 'pdf_page': None}])
            self.assertEqual([p.pdf_page for p in doc], [1, 3])
            self.assertEqual(doc.summary, summary('ok', 2, 2, 0, 0, 0, []))

    def test_invalid_requests_fail_before_any_page(self):
        from knowflake_convert import extract_pdf
        path = self.write(make_pdf([line('one'), line('two')]))
        for pages in ([], [0], [-1], [3], [1, 3], [True], [1.0], ['1'], 1, range(1, 10**30)):
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                with extract_pdf(path, pages=pages) as doc:
                    next(iter(doc))
        for detail in (None, 0, 1, 'yes'):
            with self.subTest(characters=detail), self.assertRaises(ValueError):
                with extract_pdf(path, characters=detail) as doc:
                    next(iter(doc))

    def test_selected_outcomes_and_unselected_faults(self):
        from knowflake_convert import extract_pdf
        path = self.write(make_pdf([line('Header') + ' ' + IMAGE, IMAGE, line('unreadable'),
                                    line('ABC'), line('Final')]))
        get_page = pypdfium2.PdfDocument.get_page
        get_charbox = pypdfium2.PdfTextPage.get_charbox

        def fail_third(document, index, *args, **kwargs):
            if index == 2:
                raise ValueError('page unavailable')
            return get_page(document, index, *args, **kwargs)

        def missing_middle(textpage, index, loose=False):
            if index == 1:
                raise ValueError('position unavailable')
            return get_charbox(textpage, index, loose=loose)

        with mock.patch.object(pypdfium2.PdfDocument, 'get_page', fail_third):
            with extract_pdf(path, characters=True) as doc:
                it = iter(doc)
                pages = [next(it), next(it), next(it)]
                with mock.patch.object(pypdfium2.PdfTextPage, 'get_charbox', missing_middle):
                    pages.append(next(it))
                pages.extend(it)
                self.assertEqual([(p.pdf_page, p.status, p.text) for p in pages],
                                 [(1, 'extracted', 'Header'), (2, 'extracted', ''),
                                  (3, 'failed', None), (4, 'partial', 'ABC'), (5, 'extracted', 'Final')])
                self.assertIn('no_native_text', pages[1].issues)
                self.assertIn('page_failed', pages[2].issues)
                self.assertIn('position_incomplete', pages[3].issues)
                self.assertIsNone(pages[3].characters[1]['box'])
                self.assertEqual(doc.summary, summary('partial', 5, 3, 1, 1, 1, ['page_incomplete']))
            with extract_pdf(path, pages=[5, 1]) as doc:
                self.assertEqual([p.pdf_page for p in doc], [1, 5])
                self.assertEqual(doc.summary, summary('ok', 2, 2, 0, 0, 0, []))
            with extract_pdf(path, pages=[3]) as doc:
                self.assertEqual([p.status for p in doc], ['failed'])
                self.assertEqual(doc.summary, summary('partial', 1, 0, 0, 1, 0, ['page_incomplete']))

    def test_absent_and_failed_label_are_distinct(self):
        from knowflake_convert import extract_pdf
        path = self.write(make_pdf([line('one')]))
        with extract_pdf(path) as doc:
            page, = doc
            self.assertEqual((page.page_label, page.status), (None, 'extracted'))
            self.assertEqual(doc.summary, summary('ok', 1, 1, 0, 0, 0, []))
        with mock.patch.object(pypdfium2.PdfDocument, 'get_page_label', side_effect=ValueError('label unavailable')):
            with extract_pdf(path) as doc:
                page, = doc
                self.assertEqual((page.page_label, page.status), (None, 'partial'))
                self.assertIn('metadata_incomplete', page.issues)
                self.assertEqual(doc.summary, summary('partial', 1, 0, 1, 0, 0, ['page_incomplete']))

    def test_outline_interruption_keeps_known_entries_and_pages(self):
        from knowflake_convert import extract_pdf
        data = outlined_pdf([('First', None, 0, None), ('Second', None, 1, None)])
        with mock.patch.object(pypdfium2.raw, 'FPDFBookmark_GetNextSibling', side_effect=ValueError('outline interrupted')):
            with extract_pdf(self.write(data)) as doc:
                self.assertEqual(doc.outline, [{'title': 'First', 'depth': 1, 'pdf_page': 1}])
                self.assertEqual([p.pdf_page for p in doc], [1, 2, 3])
                self.assertEqual(doc.summary, summary('partial', 3, 3, 0, 0, 0, ['outline_incomplete']))

    def test_fatal_inputs_raise_inspection_error_not_page_failure(self):
        from knowflake_convert import extract_pdf
        invalid = self.write(b'not a PDF')
        encrypted = Path(__file__).parent / 'fixtures' / 'password.pdf'
        for path, code in ((invalid, 'invalid_pdf'), (self.path.parent / 'missing.pdf', 'input_unavailable'),
                           (encrypted, 'password_required')):
            with self.subTest(code=code), self.assertRaises(InspectionError) as caught:
                with extract_pdf(path, pages=[1]) as doc:
                    list(doc)
            self.assertEqual(caught.exception.code, code)
        valid = self.write(make_pdf([line('one'), line('two')]))
        fault = mock.patch.object(pypdfium2.PdfDocument, '__init__', side_effect=RuntimeError('sensitive backend details'))
        with fault, self.assertRaises(InspectionError) as caught, extract_pdf(valid, pages=[1]) as doc:
            list(doc)
        self.assertEqual(caught.exception.code, 'inspection_failed')
        self.assertNotIn('sensitive backend details', str(caught.exception))

    def test_lazy_iteration_early_close_and_exception_do_not_drain(self):
        from knowflake_convert import extract_pdf
        path = self.write(make_pdf([line('one'), line('two'), line('three')]))
        get_page = pypdfium2.PdfDocument.get_page
        visited = []

        def count_page(document, index, *args, **kwargs):
            visited.append(index)
            return get_page(document, index, *args, **kwargs)

        with mock.patch.object(pypdfium2.PdfDocument, 'get_page', count_page):
            with extract_pdf(path, characters=True) as doc:
                self.assertEqual(visited, [])
                page = next(iter(doc))
                self.assertEqual(visited, [0])
                self.assertIsNone(doc.summary)
            self.assertEqual(visited, [0])
            self.assertIsNone(doc.summary)
            self.assertEqual(page.text, 'one')
            self.assertTrue(page.characters)
            visited.clear()
            retained_docs = []
            with self.assertRaisesRegex(RuntimeError, 'caller'), extract_pdf(path) as other:
                retained_docs.append(other)
                next(iter(other))
                raise RuntimeError('caller')
            self.assertEqual(visited, [0])
            self.assertIsNone(retained_docs[0].summary)

    def test_replacement_after_entry_does_not_mix_revisions(self):
        from knowflake_convert import extract_pdf
        original = make_pdf([line('old one'), line('old two')])
        replacement = make_pdf([line('new one'), line('new two')])
        path = self.write(original)
        with extract_pdf(path, characters=True) as doc:
            first = next(iter(doc))
            other = path.with_name('replacement.pdf')
            other.write_bytes(replacement)
            other.replace(path)
            rest = list(doc)
            self.assertEqual(doc.source_sha256, hashlib.sha256(original).hexdigest())
            self.assertEqual([first.text] + [p.text for p in rest], ['old one', 'old two'])
            self.assertEqual(doc.summary, summary('ok', 2, 2, 0, 0, 0, []))
        self.assertTrue(first.characters)
        with extract_pdf(str(path)) as fresh:
            self.assertEqual(fresh.source_sha256, hashlib.sha256(replacement).hexdigest())
            self.assertEqual([p.text for p in fresh], ['new one', 'new two'])
            self.assertEqual(fresh.summary, summary('ok', 2, 2, 0, 0, 0, []))


if __name__ == '__main__':
    unittest.main()
