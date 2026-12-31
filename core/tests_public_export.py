"""The public copy's rules for the paper figures' folder (28 Dec 2026).

`figures/` is left out as a whole until the resource paper is published, and
one day that rule becomes SHIP. These run the export as it will be on that day:
the usage records inside name manufacturers and what each did, and the folder's
package list was 104 vulnerabilities out of date with nothing saying so.
"""
import contextlib
import importlib.util
import io
import json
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


class CitationDataTests(SimpleTestCase):
    """CiteAb's record is public only for antibodies OGA has tested and released
    (owner, 31 Dec 2026). A failure here would publish a product under test."""

    TABLE = "core/data/citeab_papers_2026_05.json"
    REPLIES = "benchmarks/2026-12-30-evidence-trial-v1/replies.json.gz"

    def setUp(self):
        self.export = _load()
        self.table = json.loads((ROOT / self.TABLE).read_bytes())["rrids"]

    def api(self, rrids, support="supportive"):
        return json.dumps({"antibodies": [
            {"metadata": {"rrid": r}, "oga_support": {"WB": support, "IP": "not_tested"}}
            for r in rrids]}).encode()

    def run_export(self, reply, *files):
        out = io.StringIO()
        with mock.patch.object(self.export, "tracked_files", return_value=list(files)), \
                mock.patch.object(self.export, "fetch_released", **reply), \
                mock.patch("sys.argv", ["export_public.py"]), contextlib.redirect_stdout(out):
            return self.export.main(), out.getvalue()

    def test_it_exports_when_every_antibody_has_a_released_result(self):
        code, out = self.run_export({"return_value": self.api(self.table)}, self.TABLE)
        self.assertEqual(code, 0, out)

    def test_one_antibody_without_a_released_result_stops_it_and_is_named(self):
        code, out = self.run_export({"return_value": self.api(self.table[1:])}, self.TABLE)
        self.assertEqual(code, 1)
        self.assertIn(self.table[0], out)

    def test_published_but_tested_in_nothing_is_not_a_released_result(self):
        code, out = self.run_export(
            {"return_value": self.api(self.table, "not_tested")}, self.TABLE)
        self.assertEqual(code, 1)

    def test_not_being_able_to_ask_is_a_refusal(self):
        code, out = self.run_export({"side_effect": OSError("down")}, self.TABLE)
        self.assertEqual(code, 1)
        self.assertIn("could not be read", out)

    def test_the_saved_replies_are_held_to_the_same_rule(self):
        named = sorted(self.export.CITATION_DATA[self.REPLIES](
            (ROOT / self.REPLIES).read_bytes()))
        self.assertGreater(len(named), 100)
        code, _ = self.run_export({"return_value": self.api(named)}, self.REPLIES)
        self.assertEqual(code, 0)
        code, out = self.run_export({"return_value": self.api(named[1:])}, self.REPLIES)
        self.assertEqual(code, 1)
        self.assertIn(named[0], out)

    def test_no_citation_table_ships_unchecked(self):
        """A table under a new name would otherwise pass without being asked about."""
        for path in ROOT.glob("core/data/citeab*"):
            rel = path.relative_to(ROOT).as_posix()
            if self.export.classify(rel)[0] == self.export.SHIP:
                self.assertIn(rel, self.export.CITATION_DATA)


class TestedVersionChecksumsTests(SimpleTestCase):
    """The open copy's checksums: the tested version's own, less what is not public."""

    def test_every_line_is_the_tested_versions_and_names_a_public_file(self):
        export = _load()
        public = (ROOT / "mcp_servers" / "evidence-trial-v1.SHA256SUMS").read_text().splitlines()
        self.assertGreater(len(public), 300)
        frozen = ROOT / "benchmarks" / "2026-12-30-evidence-trial-v1"
        for line in public:
            self.assertEqual(export.classify(line[66:])[0], export.SHIP, line)
        if (frozen / "SHA256SUMS").is_file():
            self.assertLessEqual(set(public),
                                 set((frozen / "SHA256SUMS").read_text().splitlines()))
