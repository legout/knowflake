"""Run explicitly in separate base and [cpu] wheel environments, outside the checkout.

    python check_cpu_install.py base
    python check_cpu_install.py cpu
"""

import importlib
import importlib.metadata
import importlib.util
import sys
import sysconfig
import unittest
from pathlib import Path


ENGINES = ('liteparse', 'pdfplumber', 'rapidocr', 'onnxruntime', 'docling')
SITE_PACKAGES = Path(sysconfig.get_path('purelib')).resolve()


class InstalledWheelChecks(unittest.TestCase):
    def assert_installed_import(self, name):
        module = importlib.import_module(name)
        spec = module.__spec__
        if spec is None:
            self.fail(f'{name} has no import specification')
        origin = spec.origin or next(iter(spec.submodule_search_locations or ()))
        self.assertTrue(Path(origin).resolve().is_relative_to(SITE_PACKAGES),
                        f'{name} imported from {origin}')
        return module

    def test_converter_imports_from_installed_wheel(self):
        self.assert_installed_import('knowflake_convert')
        self.assert_installed_import('pypdfium2')

    def test_selected_installation_boundary(self):
        if sys.argv[1] == 'base':
            for name in (*ENGINES, 'knowflake'):
                with self.subTest(module=name):
                    self.assertIsNone(importlib.util.find_spec(name), f'{name} present in base environment')
        else:
            extras = importlib.metadata.metadata('knowflake-convert').get_all('Provides-Extra', [])
            self.assertIn('cpu', extras, 'installed wheel does not provide the cpu extra')
            for name in ENGINES:
                with self.subTest(module=name):
                    module = self.assert_installed_import(name)
                    if name == 'onnxruntime':
                        self.assertIn('CPUExecutionProvider', module.get_available_providers())


if __name__ == '__main__':
    if len(sys.argv) != 2 or sys.argv[1] not in ('base', 'cpu'):
        raise SystemExit('usage: check_cpu_install.py {base|cpu}')
    unittest.main(argv=[sys.argv[0]])
