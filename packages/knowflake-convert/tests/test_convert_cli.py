"""Real command-line conversion, diagnostics and atomic publication."""

import json
import os
import resource
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw
from test_conversion import NAME, SENTINEL, line, make_pdf, with_attachment
from test_conversion_tables import grid
from test_conversion_visual import scanned_pdf

# Inject only public third-party boundaries; the command and filesystem stay real.
INJECT = r'''
import builtins
import sys
mode = sys.argv.pop(1)
if mode == 'no_models':
    original = builtins.__import__
    def importing(name, *args, **kwargs):
        if name.split('.')[0] in {'docling', 'docling_core', 'docling_ibm_models', 'torch', 'torchvision'}:
            raise ImportError('model imports forbidden')
        return original(name, *args, **kwargs)
    builtins.__import__ = importing
elif mode == 'missing_extra':
    original = builtins.__import__
    def importing(name, *args, **kwargs):
        if name == 'liteparse' or name.startswith('liteparse.'):
            raise ImportError('PRIVATE_BACKEND_MARKER')
        return original(name, *args, **kwargs)
    builtins.__import__ = importing
elif mode == 'partial':
    from rapidocr import RapidOCR
    from rapidocr.utils.output import RapidOCROutput
    RapidOCR.__init__ = lambda *args, **kwargs: None
    RapidOCR.__call__ = lambda *args, **kwargs: RapidOCROutput()
elif mode == 'interrupt':
    from liteparse import LiteParse
    original_parse = LiteParse.parse_batches
    def pause(self, *args, **kwargs):
        sys.stderr.write('READY\n')
        sys.stderr.flush()
        sys.stdin.buffer.read(1)
        yield from original_parse(self, *args, **kwargs)
    LiteParse.parse_batches = pause
elif mode.startswith('sigint'):
    import signal
    import tempfile
    import weakref
    from liteparse import LiteParse
    from pypdfium2.internal.bases import AutoCastable
    armed = []
    def parameter(self):  # ctypes argument conversion: an exception raised here leaves as ctypes.ArgumentError
        if armed:
            armed.clear()
            signal.raise_signal(signal.SIGINT)
        return self.raw
    AutoCastable._as_parameter_ = property(parameter)
    original_parse = LiteParse.parse_batches
    def parse(self, *args, **kwargs):
        for batch in original_parse(self, *args, **kwargs):
            if mode == 'sigint_page':
                armed.append(True)
            elif mode == 'sigint_finalizer':  # an exception raised in a finalizer is printed and dropped
                weakref.finalize(set(), signal.raise_signal, signal.SIGINT)
            yield batch
    LiteParse.parse_batches = parse
    import pypdfium2
    if mode in ('sigint_open', 'sigint_close'):  # one Ctrl-C, then the input's own failure
        owner, name = ((pypdfium2.raw, 'FPDF_LoadMemDocument64') if mode == 'sigint_open'
                       else (pypdfium2.PdfDocument, 'close'))
        call = getattr(owner, name)
        def once(*args, **kwargs):
            setattr(owner, name, call)
            signal.raise_signal(signal.SIGINT)
            return call(*args, **kwargs)
        setattr(owner, name, once)
    if mode in ('sigint_first_batch', 'sigint_page_16'):  # every parsed batch leaves a line on stderr
        def reported(self, *args, **kwargs):
            batches = original_parse(self, *args, **kwargs)
            if mode == 'sigint_first_batch':
                signal.raise_signal(signal.SIGINT)
            def each():
                for batch in batches:
                    sys.stderr.write(f'BATCH {batch.start_page}\n')
                    yield batch
            return each()
        LiteParse.parse_batches = reported
        label = pypdfium2.PdfDocument.get_page_label
        def labelled(document, index):
            if mode == 'sigint_page_16' and index == 15:
                signal.raise_signal(signal.SIGINT)
            return label(document, index)
        pypdfium2.PdfDocument.get_page_label = labelled
    if mode == 'sigint_published':  # the private folder is removed right after the publication
        cleanup = tempfile.TemporaryDirectory.cleanup
        def removed(self):
            cleanup(self)
            signal.raise_signal(signal.SIGINT)
        tempfile.TemporaryDirectory.cleanup = removed
        tempfile.TemporaryDirectory.__exit__ = lambda self, *exc: self.cleanup()
elif mode == 'backend_failure':
    from liteparse import LiteParse
    def fail(self, *args, **kwargs):
        raise RuntimeError('PRIVATE_BACKEND_MARKER ' + ' '.join(sys.argv))
    LiteParse.parse_batches = fail
from knowflake_convert.cli import main
sys.exit(main())
'''


class ConvertCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'PRIVATE_SOURCE.pdf'
        self.output = self.root / 'reading'
        self.source.write_bytes(make_pdf([line(r'Ma\337: 10 \265m repeat repeat', 20, 160)]))

    def command(self, *args, inject=None):
        prefix = ['knowflake-convert'] if inject is None else [sys.executable, '-c', INJECT, inject]
        return [*prefix, 'convert', str(self.source), '--output', str(self.output), *args]

    def cli(self, *args, inject=None, stdout=subprocess.PIPE, preexec_fn=None, env=None):
        return subprocess.run(self.command(*args, inject=inject), cwd=self.root, stdout=stdout,
                              stderr=subprocess.PIPE, text=True, timeout=60, preexec_fn=preexec_fn, env=env)

    @staticmethod
    def close_process(proc):
        if proc.poll() is None:
            proc.kill()
        proc.communicate()

    def assert_private(self, text):
        for secret in (str(self.root), 'PRIVATE_SOURCE', 'PRIVATE_BACKEND_MARKER', 'Maß', 'repeat repeat'):
            self.assertNotIn(secret, text)
        self.assertNotIn('Traceback', text)

    def assert_report(self, report, status):
        persisted = json.loads((self.output / 'report.json').read_text(encoding='utf-8'))
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        document = (self.output / 'document.md').read_text(encoding='utf-8')
        self.assertEqual(report, persisted)
        self.assertEqual((report['schema_version'], report['kind'], report['status']), (1, 'pdf_conversion', status))
        self.assertEqual(mapping['coverage']['page_count'], 1)
        self.assertTrue(document)
        self.assertNotIn(str(self.root), json.dumps(report))
        return document, mapping

    def test_baseline_inspect_command_accepts_fixture(self):
        result = subprocess.run(['knowflake-convert', 'inspect', str(self.source), '--json'], cwd=self.root,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['page_count'], 1)
        self.assertFalse(self.output.exists())

    def test_json_success_and_human_summary(self):
        result = self.cli('--json')
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        document, _ = self.assert_report(report, 'ok')
        self.assertIn('Maß', document)
        self.assertIn('10 µm', document)
        self.assertIn('repeat repeat', document)
        self.assert_private(result.stderr)
        self.output.rename(self.root / 'first')
        human = self.cli()
        self.assertEqual(human.returncode, 0, human.stderr)
        self.assertIn('ok', human.stdout.lower())
        self.assertIn('1', human.stdout)
        self.assert_private(human.stdout + human.stderr)
        self.assertTrue((self.output / 'report.json').is_file())

    def test_attachment_is_partial_without_exposing_name_or_payload(self):
        self.source.write_bytes(with_attachment(self.source.read_bytes()))
        for index, args in enumerate((('--json',), ('--images', '--json'), ())):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 1, result.stderr)
                report = json.loads((self.output / 'report.json').read_text())
                self.assertEqual((report['schema_version'], report['status']), (1, 'partial'))
                if '--json' in args:
                    self.assertEqual(json.loads(result.stdout), report)
                else:
                    self.assertIn('partial', result.stdout.lower())
                self.assertEqual(report['pages'][0]['issues'], ['attachment_omitted'])
                document = (self.output / 'document.md').read_text()
                self.assertIn('*Conversion notice (PDF page 1): the PDF carries 1 attached file; '
                              'it was not opened and its content is not in this copy.*', document)
                self.assertNotIn(SENTINEL.decode(), result.stdout + result.stderr)
                self.assertNotIn(NAME.decode(), result.stdout + result.stderr)
                for path in self.output.rglob('*'):
                    if path.is_file():
                        self.assertNotIn(SENTINEL, path.read_bytes())
                        self.assertNotIn(NAME, path.read_bytes())
                self.output.rename(self.root / f'attachment-{index}')

    def test_partial_graphic_is_published_and_visible_as_gap(self):
        image = Image.new('RGB', (1200, 360), 'white')
        ImageDraw.Draw(image).rectangle((100, 40, 1100, 320), fill='blue')
        self.source.write_bytes(scanned_pdf(image))
        result = self.cli('--json', inject='partial')
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        document, mapping = self.assert_report(report, 'partial')
        self.assertIn('Running header', document)
        self.assertEqual(mapping['coverage']['pages'][0]['status'], 'partial')
        self.assertTrue(report['pages'][0]['issues'])
        self.assertNotRegex(document, r'!\[[^]]*\]\(')
        self.assertFalse((self.output / 'images').exists())
        self.assert_private(result.stderr)
        self.output.rename(self.root / 'partial-json')
        human = self.cli(inject='partial')
        self.assertEqual(human.returncode, 1, human.stderr)
        self.assertIn('partial', human.stdout.lower())
        self.assert_private(human.stdout + human.stderr)

    def test_images_flag_authorizes_a_portable_graphic(self):
        image = Image.new('RGB', (1200, 360), 'white')
        ImageDraw.Draw(image).rectangle((100, 40, 1100, 320), fill='blue')
        self.source.write_bytes(scanned_pdf(image, b'q 180 0 0 90 10 60 cm /Im1 Do Q'))
        result = self.cli('--images', '--json', inject='partial')
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        document, mapping = self.assert_report(report, 'ok')
        self.assertEqual(mapping['coverage']['pages'][0]['status'], 'visual_only')
        self.assertIn('images/0001.png', document)
        self.assertTrue((self.output / 'images/0001.png').is_file())

    def test_invalid_source_and_missing_extra_error_envelopes(self):
        for mode, code in (('invalid_source', 'invalid_pdf'), ('missing_extra', 'cpu_unavailable')):
            with self.subTest(mode=mode):
                original = self.source.read_bytes()
                if mode == 'invalid_source':
                    self.source.write_bytes(b'not a PDF')
                before = set(self.root.iterdir())
                result = self.cli('--json', inject='missing_extra' if mode == 'missing_extra' else None)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(json.loads(result.stdout), {'schema_version': 1, 'kind': 'pdf_conversion',
                                                             'status': 'error', 'code': code})
                self.assert_private(result.stderr)
                self.assertEqual(set(self.root.iterdir()), before)
                self.assertFalse(self.output.exists())
                self.source.write_bytes(original)

    def test_failed_conversion_prints_its_code_and_nothing_of_the_cause(self):
        result = self.cli(inject='backend_failure')
        self.assertEqual((result.returncode, result.stdout, result.stderr), (
            1, '', 'error: conversion_failed: the conversion could not complete; re-run on the intended original\n'))
        self.assertFalse(self.output.exists())

    def test_excluded_table_publishes_partial_json_without_models(self):
        self.source.write_bytes(make_pdf([line('Easy page', 20, 160), grid(variant='missing_parent')]))
        result = self.cli('--json')
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report['schema_version'], report['status']), (1, 'partial'))
        self.assertEqual(report, json.loads((self.output / 'report.json').read_text(encoding='utf-8')))
        page = report['pages'][1]
        self.assertIn('table_unresolved', page['issues'])
        self.assertNotIn('docling', page['engines'])
        mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
        self.assertEqual(mapping['coverage']['pages'][1]['status'], 'partial')
        self.assertFalse(any(item['kind'] == 'table' for item in mapping['items']))
        self.assert_private(result.stderr)

    def test_disputed_page_needs_no_models_or_artifacts(self):
        self.source.write_bytes(make_pdf([line('First easy page', 20, 160),
                                          grid(variant='missing_parent'),
                                          ' '.join((line('CPU 200 kB', 20, 160),
                                                    line('Last lower text', 20, 130),
                                                    line('Right upper', 110, 160),
                                                    line('Right lower', 110, 130)))]))
        previous = None
        for index, value in enumerate((None, '', str(self.root / 'missing-models'))):
            with self.subTest(artifacts=value):
                env = os.environ.copy()
                if value is None:
                    env.pop('DOCLING_ARTIFACTS_PATH', None)
                else:
                    env['DOCLING_ARTIFACTS_PATH'] = value
                result = self.cli('--json', inject='no_models', env=env)
                self.assertEqual(result.returncode, 1, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual((report['schema_version'], report['status']), (1, 'partial'))
                page = report['pages'][2]
                self.assertEqual((page['status'], page['issues']), ('partial', ['structure_unresolved']))
                document = (self.output / 'document.md').read_bytes()
                self.assertIn(b'the reading order could not be verified; '
                              b'text outside verified tables follows the order '
                              b'stored in the PDF, which can differ from the printed order', document)
                values = [b'CPU 200 kB', b'Last lower text', b'Right upper', b'Right lower']
                for text in values:
                    self.assertEqual(document.count(text), 1)
                self.assertEqual([document.index(text) for text in values], sorted(document.index(text) for text in values))
                mapping = json.loads((self.output / 'mapping.json').read_text(encoding='utf-8'))
                mapped = b'\n'.join(document[slice(*item['byte_range'])] for item in mapping['items']
                                    if item['kind'] == 'text' and item['locations'] == [{'pdf_page': 3}])
                for text in values:
                    self.assertIn(text, mapped)
                for reported in report['pages']:
                    self.assertEqual(set(reported), {'pdf_page', 'status', 'method', 'engines', 'issues', 'blocks'})
                    self.assertNotIn('docling', reported['engines'])
                self.assertNotIn('docling', [engine['name'] for engine in report['engines']])
                self.assert_private(result.stderr)
                current = (document, (self.output / 'mapping.json').read_bytes(),
                           (self.output / 'report.json').read_bytes())
                if previous is not None:
                    self.assertEqual(current, previous)
                previous = current
                self.output.rename(self.root / f'converted-{index}')

    def test_invalid_usage_is_not_an_unknown_command(self):
        for args in (('--unknown-option',), ('--images=bad',), ('extra-argument',)):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertIn('usage:', result.stderr.lower())
                self.assertNotIn('invalid choice', result.stderr.lower())
                self.assert_private(result.stdout + result.stderr)
                self.assertFalse(self.output.exists())

    def test_interruption_during_processing_and_retry_same_path(self):
        before = set(self.root.iterdir())
        proc = subprocess.Popen(self.command('--json', inject='interrupt'), cwd=self.root,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(self.close_process, proc)
        self.assertIsNotNone(proc.stderr)
        assert proc.stderr is not None
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stderr, selectors.EVENT_READ)
            self.assertTrue(selector.select(timeout=30), 'conversion did not reach the paused parser')
            self.assertEqual(proc.stderr.readline(), b'READY\n')
        self.assertFalse(self.output.exists())
        proc.send_signal(signal.SIGINT)
        _, stderr = proc.communicate(timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        self.assert_private(stderr.decode())
        self.assertFalse(self.output.exists())
        self.assertEqual(set(self.root.iterdir()), before)
        # One SIGINT at the calls that used to turn it into a failed page or to drop it.
        for inject in ('sigint_page', 'sigint_finalizer'):
            with self.subTest(inject=inject):
                result = self.cli('--json', inject=inject)
                self.assert_interrupted(result)
                self.assertEqual(set(self.root.iterdir()), before)
        # No parser batch starts after the Ctrl-C.
        single = self.source.read_bytes()
        self.source.write_bytes(make_pdf([line(f'page {n}', 20, 160) for n in range(1, 21)]))
        for inject, parsed in (('sigint_first_batch', ''), ('sigint_page_16', 'BATCH 1\n')):
            with self.subTest(inject=inject):
                self.assert_interrupted(self.cli('--json', inject=inject), parsed)
                self.assertEqual(set(self.root.iterdir()), before)
        # The Ctrl-C wins over a failure found after it: no error object, no second diagnostic.
        for inject, data in (('sigint_open', b'%PDF-1.4 broken'), ('sigint_close', make_pdf(['']))):
            self.source.write_bytes(data)
            for args in (('--json',), ()):
                with self.subTest(inject=inject, args=args):
                    self.assert_interrupted(self.cli(*args, inject=inject))
                    self.assertEqual(set(self.root.iterdir()), before)
        self.source.write_bytes(single)
        published = self.cli('--json', inject='sigint_published')
        self.assert_interrupted(published)
        self.assert_report(json.loads((self.output / 'report.json').read_text(encoding='utf-8')), 'ok')
        shutil.rmtree(self.output)
        retry = self.cli('--json')
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assert_report(json.loads(retry.stdout), 'ok')

    def assert_interrupted(self, result, earlier=''):
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stderr, earlier + 'error: interrupted: conversion stopped; '
                                        'if the output folder exists it is complete, otherwise re-run\n')
        self.assertEqual(result.stdout, '')

    def test_broken_stdout_does_not_remove_published_folder(self):
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        try:
            result = self.cli('--json', stdout=write_fd)
        finally:
            os.close(write_fd)
        self.assertNotEqual(result.returncode, 0)
        self.assert_private(result.stderr)
        self.assertTrue((self.output / 'report.json').is_file(), 'published report is missing')
        report = json.loads((self.output / 'report.json').read_text(encoding='utf-8'))
        self.assert_report(report, 'ok')

    def test_write_failure_cleans_staging_and_allows_retry(self):
        def limit_writes():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (1, 1))

        before = set(self.root.iterdir())
        failed = self.cli('--json', preexec_fn=limit_writes)
        self.assertEqual(failed.returncode, 1)
        error = json.loads(failed.stdout)
        self.assertIn(error['code'], ('conversion_failed', 'output_unavailable'))
        self.assertEqual(set(error), {'schema_version', 'kind', 'status', 'code'})
        self.assert_private(failed.stderr)
        self.assertFalse(self.output.exists())
        self.assertEqual(set(self.root.iterdir()), before)
        retry = self.cli('--json')
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assert_report(json.loads(retry.stdout), 'ok')


if __name__ == '__main__':
    unittest.main()
