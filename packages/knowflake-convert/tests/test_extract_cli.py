"""CLI extraction protocol against independently constructed local PDFs."""

import copy
import hashlib
import json
import os
import selectors
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from knowflake_convert import extract_pdf
from test_extract_pdf import line, summary
from test_extraction import positioned_pdf
from test_inspection import IMAGE, make_pdf
from test_outline import outlined_pdf


HEADER = ('schema_version', 'kind', 'source_sha256', 'page_count', 'selected_pages',
          'characters', 'extractor', 'outline')


def consume(records):
    """Disposable strict consumer: incomplete or inconsistent streams are not reports."""
    if not records or any(set(r) != {'record', 'data'} for r in records):
        raise ValueError('malformed records')
    if records[0]['record'] != 'header' or records[-1]['record'] != 'summary':
        raise ValueError('missing boundary')
    if any(r['record'] != 'page' for r in records[1:-1]):
        raise ValueError('unexpected record')
    header, result = records[0]['data'], records[-1]['data']
    pages = [r['data'] for r in records[1:-1]]
    if [p['pdf_page'] for p in pages] != header['selected_pages']:
        raise ValueError('page sequence')
    counts = {status: sum(p['status'] == status for p in pages)
              for status in ('extracted', 'partial', 'failed')}
    if (result['selected_count'] != len(pages)
            or any(result[k + '_count'] != v for k, v in counts.items())
            or result['no_native_text_count'] != sum('no_native_text' in p['issues'] for p in pages)):
        raise ValueError('counts')
    return {**header, 'pages': pages, 'summary': result}


def python_result(path, pages=None, characters=False):
    with extract_pdf(path, pages=pages, characters=characters) as doc:
        header = {name: getattr(doc, name) for name in HEADER}
        values = [vars(page) for page in doc]
        return {**header, 'pages': values, 'summary': doc.summary}


# Patch only the PDFium boundary, then call the same CLI entry point as the executable.
FAULT_SCRIPT = r'''
import io
import os
import signal
import sys
import weakref
import pypdfium2
import pypdfium2.raw as pdfium_c
from pypdfium2.internal.bases import AutoCastable
from knowflake_convert.cli import main
mode = sys.argv.pop(1)
get_page = pypdfium2.PdfDocument.get_page
get_charbox = pypdfium2.PdfTextPage.get_charbox
close = pypdfium2.PdfPage.close
current = -1
armed = fired = False
def interrupt():  # one Ctrl-C (two for sigint-twice), delivered at exactly this call
    signal.raise_signal(signal.SIGINT)
    if mode == 'sigint-twice':
        signal.raise_signal(signal.SIGINT)
def parameter(self):  # ctypes argument conversion: an exception raised here leaves as ctypes.ArgumentError
    global armed
    if armed:
        armed = False
        interrupt()
    return self.raw
AutoCastable._as_parameter_ = property(parameter)
def page(document, index, *args, **kwargs):
    global current, armed
    current = index
    if index == 1 and mode in ('sigint-load', 'sigint-twice'):
        armed = True
    if index == 1 and mode == 'sigint-finalizer':  # an exception raised in a finalizer is printed and dropped
        weakref.finalize(set(), interrupt)
    if mode == 'partial' and index == 2:
        raise ValueError('PRIVATE_BACKEND_MARKER')
    if mode in ('wait', 'fatal') and index == 2:
        sys.stdin.buffer.read(1)
    return get_page(document, index, *args, **kwargs)
def charbox(textpage, index, loose=False):
    global armed, fired
    if current == 1 and mode in ('sigint-box', 'sigint-font') and not fired:
        fired = True
        armed = mode == 'sigint-box'
        if mode == 'sigint-font':
            obj = pdfium_c.FPDFText_GetTextObject
            def text_object(*args):
                global armed
                pdfium_c.FPDFText_GetTextObject = obj
                armed = True  # delivered inside this call's argument conversion
                return obj(*args)
            pdfium_c.FPDFText_GetTextObject = text_object
    if mode == 'partial' and current == 3 and index == 1:
        raise ValueError('PRIVATE_BACKEND_MARKER')
    return get_charbox(textpage, index, loose=loose)
def page_close(page):
    close(page)
    if mode == 'sigint-fatal' and current == 2:  # one Ctrl-C, then a fatal error before the next checkpoint
        interrupt()
        raise ValueError('PRIVATE_BACKEND_MARKER')
    if mode == 'fatal' and current == 2:
        raise ValueError('PRIVATE_BACKEND_MARKER')
load = pdfium_c.FPDF_LoadMemDocument64
def opening(*args):  # one Ctrl-C before PDFium reads the input
    interrupt()
    return load(*args)
if mode == 'sigint-open':
    pdfium_c.FPDF_LoadMemDocument64 = opening
pypdfium2.PdfDocument.get_page = page
pypdfium2.PdfTextPage.get_charbox = charbox
pypdfium2.PdfPage.close = page_close
class Stdout(io.RawIOBase):  # fd 1, but the final summary write blocks like a full pipe until a signal
    held = False
    def writable(self):
        return True
    def fileno(self):
        return 1
    def write(self, data):
        if mode == 'final' and not Stdout.held and b'"summary"' in bytes(data):
            Stdout.held = True
            sys.stderr.write('final write blocked\n')
            sys.stderr.flush()
            sys.stdin.buffer.read(1)
        return os.write(1, data)
if mode == 'final':
    sys.stdout = io.TextIOWrapper(io.BufferedWriter(Stdout()), encoding='utf-8')
sys.exit(main())
'''


class ExtractCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / 'PRIVATE_PATH_MARKER.pdf'

    def pdf(self, data):
        self.path.write_bytes(data)
        return self.path

    def cli(self, *args, fault=None, stdout=None):
        command = (['knowflake-convert'] if fault is None else
                   [sys.executable, '-c', FAULT_SCRIPT, fault])
        return subprocess.run([*command, 'extract', str(self.path), *args], cwd=self.root,
                              stdout=subprocess.PIPE if stdout is None else stdout, stderr=subprocess.PIPE, text=True, timeout=10)

    def records(self, output):
        return [json.loads(line) for line in output.splitlines()]

    def cleanup_process(self, proc):
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()

    def assert_private(self, text):
        for secret in (str(self.root), 'PRIVATE_PATH_MARKER', 'PRIVATE_BODY_MARKER',
                       'PRIVATE_TITLE_MARKER', 'PRIVATE_BACKEND_MARKER', 'sample'):
            self.assertNotIn(secret, text)

    def test_selection_parity_and_document_wide_outline(self):
        data = outlined_pdf([('PRIVATE_TITLE_MARKER', None, 1, None)])
        self.pdf(data)
        # The existing outline fixture has three pages: page 2 remains outside this selection.
        expected = python_result(self.path, pages=[3, 1, 3])
        for mode in ('--json', '--jsonl'):
            with self.subTest(mode=mode):
                result = self.cli('--pages', '3,1,3-3', mode)
                self.assertEqual((result.returncode, result.stderr), (0, ''))
                actual = json.loads(result.stdout) if mode == '--json' else consume(self.records(result.stdout))
                self.assertEqual(actual, expected)
                self.assertEqual(actual['source_sha256'], hashlib.sha256(data).hexdigest())
                self.assertEqual(actual['selected_pages'], [1, 3])
                self.assertEqual([p['pdf_page'] for p in actual['pages']], [1, 3])
                self.assertEqual(actual['outline'], [{'title': 'PRIVATE_TITLE_MARKER', 'depth': 1, 'pdf_page': 2}])
                self.assertEqual(actual['summary'], summary('ok', 2, 2, 0, 0, 0, []))
        self.pdf(make_pdf([line('one'), line('two'), line('three'), line('four')]))
        result = self.cli('--pages', '4,1,3-4', '--json')
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual(report['selected_pages'], [1, 3, 4])
        self.assertEqual([p['pdf_page'] for p in report['pages']], [1, 3, 4])
        self.assertEqual(report['summary'], summary('ok', 3, 3, 0, 0, 0, []))

    def test_unicode_and_optional_detail_are_transported_verbatim(self):
        self.pdf(positioned_pdf(r'BT /F1 12 Tf 20 160 Td (Ma\337: 10 \265m) Tj ET'))
        for detail in (False, True):
            args = ['--characters'] if detail else []
            expected = python_result(self.path, characters=detail)
            results = [self.cli(*args, mode) for mode in ('--json', '--jsonl')]
            for result in results:
                self.assertEqual((result.returncode, result.stderr), (0, ''))
            obj = json.loads(results[0].stdout)
            self.assertEqual(obj, consume(self.records(results[1].stdout)))
            self.assertEqual(obj, expected)
            page = obj['pages'][0]
            self.assertEqual(page['text'], 'Maß: 10 µm')
            self.assertEqual(page['text'].encode()[0:4].decode(), 'Maß')
            self.assertEqual(page['text'].encode()[9:11].decode(), 'µ')
            self.assertEqual('characters' in page, detail)
            if detail:
                self.assertEqual([c['byte_range'] for c in page['characters']],
                                 [[0, 1], [1, 2], [2, 4], [4, 5], [5, 6], [6, 7],
                                  [7, 8], [8, 9], [9, 11], [11, 12]])

    def test_invalid_requests_are_usage_errors_not_unknown_command(self):
        self.pdf(make_pdf([line('one'), line('two'), line('three'), line('four')]))
        invalid = [('--pages', value, '--json') for value in
                   ('', '0', '4-2', '1,5', '1-999999999999999999999999999999',
                    '1,,2', '1 -2', '+1', '1-', '١')]
        invalid += [('--json', '--jsonl'), ('--pages',), ('--unknown-option',),
                    ('--json', str(self.root / 'PRIVATE_PATH_MARKER_2.pdf')),
                    ('--json=PRIVATE_PATH_MARKER',), ('--pages', '2', '--pages', '1', '--json'),
                    ('--pages', '1-' + '9' * 5000, '--json'), ('--pages', '9' * 5000, '--json')]
        for args in invalid:
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, '')
                self.assertIn('usage:', result.stderr.lower())
                self.assertNotIn('invalid choice', result.stderr.lower())
                self.assert_private(result.stderr)
                self.assertNotIn('9' * 30, result.stderr)
                self.assertNotIn('Traceback', result.stderr)
        for value, pages in (('01,003-004', [1, 3, 4]), ('3-3', [3]), ('0' * 4400 + '2', [2])):
            result = self.cli('--pages', value, '--json')
            self.assertEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout)['selected_pages'], pages)

    def test_fatal_envelopes_and_human_privacy(self):
        encrypted = (Path(__file__).parent / 'fixtures' / 'password.pdf').read_bytes()
        for data, code in ((b'not a PDF', 'invalid_pdf'), (encrypted, 'password_required'),
                           (None, 'input_unavailable')):
            if data is not None:
                self.pdf(data)
            elif self.path.exists():
                self.path.unlink()
            for mode in ('--json', '--jsonl', None):
                with self.subTest(code=code, mode=mode):
                    result = self.cli(*([mode] if mode else []))
                    self.assertEqual(result.returncode, 1)
                    envelope = {'schema_version': 1, 'kind': 'pdf_extraction', 'status': 'error', 'code': code}
                    if mode == '--json':
                        self.assertEqual(json.loads(result.stdout), envelope)
                    elif mode == '--jsonl':
                        self.assertEqual(self.records(result.stdout), [{'record': 'error', 'data': envelope}])
                    else:
                        self.assertEqual(result.stdout, '')
                        self.assertIn(code, result.stderr)
                    self.assert_private(result.stderr)
        self.pdf(make_pdf([line('PRIVATE_BODY_MARKER')], widget=True))
        result = self.cli()
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        self.assertIn('ok', result.stdout.lower())
        for item in ('selected', 'extracted', 'partial', 'failed', 'no_native_text'):
            self.assertIn(item, result.stdout.lower().replace('-', '_').replace(' ', '_'))
        self.assert_private(result.stdout)
        self.pdf(outlined_pdf([('PRIVATE_TITLE_MARKER', None, 1, None)]))
        result = self.cli()
        self.assertEqual(result.returncode, 0)
        self.assert_private(result.stdout + result.stderr)
        # An unwritable output (fatal envelope, report or human summary) is a failure, not a traceback.
        if os.path.exists('/dev/full'):
            for data in (b'not a PDF', make_pdf([line('PRIVATE_BODY_MARKER')])):
                self.pdf(data)
                for mode in ('--json', '--jsonl', None):
                    with self.subTest(sink='full', mode=mode, valid=data != b'not a PDF'), \
                            open('/dev/full', 'w') as full:
                        result = self.cli(*([mode] if mode else []), stdout=full)
                        self.assertEqual(result.returncode, 1)
                        # A human fatal error writes nothing to stdout, so only its code is expected.
                        self.assertIn('output' if mode or data != b'not a PDF' else 'invalid_pdf', result.stderr)
                        self.assertNotIn('Traceback', result.stderr)
                        self.assertNotIn('Exception ignored', result.stderr)
                        self.assert_private(result.stderr)

    def test_partial_completion_and_strict_consumer(self):
        self.pdf(make_pdf([line('Header') + ' ' + IMAGE, IMAGE, line('unreadable'),
                           line('ABC'), line('Final')]))
        reports = []
        for mode in ('--json', '--jsonl'):
            result = self.cli('--characters', mode, fault='partial')
            self.assertEqual(result.returncode, 1)
            self.assert_private(result.stderr)
            records = self.records(result.stdout) if mode == '--jsonl' else None
            report = consume(records) if records is not None else json.loads(result.stdout)
            self.assertEqual([(p['pdf_page'], p['status'], p['text']) for p in report['pages']],
                             [(1, 'extracted', 'Header'), (2, 'extracted', ''),
                              (3, 'failed', None), (4, 'partial', 'ABC'), (5, 'extracted', 'Final')])
            self.assertIsNone(report['pages'][3]['characters'][1]['box'])
            self.assertEqual(report['summary'], summary('partial', 5, 3, 1, 1, 1, ['page_incomplete']))
            reports.append(report)
        self.assertEqual(reports[0], reports[1])
        human = self.cli('--characters', fault='partial')
        self.assertEqual(human.returncode, 1)
        self.assertIn('partial', human.stdout.lower())
        self.assert_private(human.stdout + human.stderr)
        assert records is not None
        mutations = [records[:-1], records[1:], [records[0], *records],
                     [records[0], records[2], records[1], *records[3:]],
                     [records[0], records[1], records[1], *records[2:]],
                     [*records, records[-1]], records[:2] + records[3:]]
        inconsistent = copy.deepcopy(records)
        inconsistent[-1]['data']['failed_count'] += 1
        mutations.append(inconsistent)
        for altered in mutations:
            with self.assertRaises((ValueError, KeyError, TypeError)):
                consume(altered)

    def test_incremental_output_and_interruption(self):
        self.pdf(make_pdf([line('first'), line('second'), line('third')]))
        for mode in ('--json', '--jsonl'):
            for fault in ('wait', 'fatal', 'interrupt', 'final'):
                with self.subTest(mode=mode, fault=fault):
                    script_mode = 'wait' if fault == 'interrupt' else fault
                    proc = subprocess.Popen([sys.executable, '-c', FAULT_SCRIPT, script_mode, 'extract',
                                             str(self.path), mode], cwd=self.root, stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    self.addCleanup(self.cleanup_process, proc)
                    selector = selectors.DefaultSelector()
                    self.addCleanup(selector.close)
                    assert proc.stdout is not None
                    selector.register(proc.stdout, selectors.EVENT_READ)
                    prefix = b''
                    # Wait for the first page while the backend blocks before the third page.
                    while b'first' not in prefix:
                        self.assertTrue(selector.select(timeout=5), 'page not emitted before later work')
                        chunk = os.read(proc.stdout.fileno(), 4096)
                        self.assertTrue(chunk, 'CLI exited before emitting a page')
                        prefix += chunk
                        self.assertLess(len(prefix), 100000)
                    self.assertIn(b'pdf_extraction', prefix)
                    if fault == 'interrupt':  # the backend is still blocked before the third page
                        proc.send_signal(signal.SIGINT)
                    early = b''
                    if fault == 'final':  # SIGINT while the summary is pending in a blocked write
                        assert proc.stderr is not None
                        selector.unregister(proc.stdout)
                        selector.register(proc.stderr, selectors.EVENT_READ)
                        while b'final write blocked' not in early:
                            self.assertTrue(selector.select(timeout=5), 'final write not reached')
                            chunk = os.read(proc.stderr.fileno(), 4096)
                            self.assertTrue(chunk, 'CLI exited before the final write')
                            early += chunk
                        proc.send_signal(signal.SIGINT)
                        self.assertEqual(proc.wait(timeout=10), 1)  # exits before the reader drains stdout
                    stdout, stderr = proc.communicate(input=None if fault == 'final' else b'x', timeout=10)
                    stderr = early + stderr
                    output = (prefix + stdout).decode()
                    self.assert_private(stderr.decode())
                    self.assertNotIn(b'Traceback', stderr)
                    if fault == 'wait':
                        self.assertEqual(proc.returncode, 0)
                        report = json.loads(output) if mode == '--json' else consume(self.records(output))
                        self.assertEqual(report['summary'], summary('ok', 3, 3, 0, 0, 0, []))
                    else:
                        self.assertEqual(proc.returncode, 1)
                        if mode == '--json':
                            try:
                                incomplete = json.loads(output)
                            except json.JSONDecodeError:
                                pass
                            else:
                                self.assertNotIn('summary', incomplete)
                        else:
                            records = self.records(output)
                            self.assertEqual(sum(r['record'] == 'header' for r in records), 1)
                            self.assertNotIn('summary', [r['record'] for r in records])
                            with self.assertRaises(ValueError):
                                consume(records)
                        self.assertEqual(output.count('pdf_extraction'), 1)

        # One SIGINT at the calls that used to turn it into a failed page or a fatal error, or to drop it.
        for fault in ('sigint-load', 'sigint-box', 'sigint-font', 'sigint-finalizer', 'sigint-twice'):
            for args in (('--jsonl',), ()):
                with self.subTest(fault=fault, args=args):
                    result = self.cli(*args, fault=fault)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertTrue(result.stderr.startswith('error: interrupted: extraction stopped'), result.stderr)
                    self.assertEqual(result.stderr.count('\n'), 1, result.stderr)
                    if args:
                        records = self.records(result.stdout)
                        self.assertNotIn('summary', [r['record'] for r in records])
                        self.assertEqual([r['data']['status'] for r in records[1:]],
                                         ['extracted'] * len(records[1:]))
                    else:
                        self.assertEqual(result.stdout, '')

        # The Ctrl-C wins over a failure found after it: no error object, no second diagnostic.
        valid = self.path.read_bytes()
        for fault, data, options in (('sigint-open', b'%PDF-1.4 broken', ()), ('sigint-open', valid, ('--pages', '9')),
                                     ('sigint-fatal', valid, ())):
            self.pdf(data)
            for mode in ('--json', '--jsonl', None):
                with self.subTest(fault=fault, options=options, mode=mode):
                    result = self.cli(*options, *([mode] if mode else []), fault=fault)
                    started = fault == 'sigint-fatal' and mode is not None
                    self.assertEqual((result.returncode, result.stderr), (
                        1, 'error: interrupted: extraction stopped' + ('; the output is incomplete' if started else '')
                        + ', re-run the extraction\n'))
                    self.assertNotIn('"error"', result.stdout)
                    self.assertNotIn('"summary"', result.stdout)
                    if not started:
                        self.assertEqual(result.stdout, '')


if __name__ == '__main__':
    unittest.main()
