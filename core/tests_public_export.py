"""The public copy's rules for the paper figures' folder (28 Dec 2026).

`figures/` is left out as a whole until the resource paper is published, and
one day that rule becomes SHIP. These run the export as it will be on that day:
the usage records inside name manufacturers and what each did, and the folder's
package list was 104 vulnerabilities out of date with nothing saying so.
"""
import contextlib
import importlib.util
import io
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parent.parent


def _load():
    spec = importlib.util.spec_from_file_location(
        "export_public", ROOT / "tools" / "export_public.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FiguresFolderOpenedTests(SimpleTestCase):
    def setUp(self):
        self.export = _load()
        opened = [(p, self.export.SHIP if p == "figures/" else d, r)
                  for p, d, r in self.export.RULES]
        self.assertNotEqual(opened, self.export.RULES)
        self.export.RULES = opened

    def run_export(self, *files):
        out = io.StringIO()
        with mock.patch.object(self.export, "tracked_files", return_value=list(files)), \
                mock.patch("sys.argv", ["export_public.py"]), contextlib.redirect_stdout(out):
            return self.export.main(), out.getvalue()

    def test_the_usage_records_stay_out(self):
        # The .txt is the one the data-file check would not have caught.
        for name in ("impact_page_2026-11-29.txt", "api_usage_2026-11-29.csv",
                     "plausible/visitors.csv"):
            decision, *_ = self.export.classify(f"figures/assets/usage/{name}")
            self.assertEqual(decision, self.export.DROP, name)

    def test_a_package_list_is_refused_until_somebody_names_it(self):
        code, out = self.run_export("figures/style.py", "figures/requirements.txt")
        self.assertEqual(code, 1)
        self.assertIn("figures/requirements.txt", out)

    def test_a_named_package_list_prints_the_audit_to_run(self):
        code, out = self.run_export("requirements.txt", "browser-extension/package.json")
        self.assertEqual(code, 0, out)
        self.assertIn("pip-audit -r requirements.txt", out)
        self.assertIn("npm audit", out)
