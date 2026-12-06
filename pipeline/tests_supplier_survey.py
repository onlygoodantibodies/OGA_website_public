"""``import_supplier_survey`` writes what the survey found, and only where it still holds.

The silent shapes: a pk naming a different reagent, a later board edit
overwritten by a 3 Oct reading, and a catalogue-search miss taking a product off
its gene page. Each is pinned here, along with the link half, since a
``URLField`` validates nothing on save.
"""
import csv
import pathlib
import tempfile
from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from pipeline.management.commands.import_supplier_survey import (
    DECEMBER_CSV, SYSY_CSV, OCTOBER_CSV)
from pipeline.models import Antibody, Company, Target

COLUMNS = ["id", "catalogue_number", "company", "gene", "out_of_market_now",
           "set_out_of_market", "set_never_released", "current_supplier_url", "set_supplier_url",
           "clear_supplier_url", "evidence", "evidence_type", "note"]


class SupplierSurveyTests(TestCase):
    databases = {"pipeline_db", "academy_db"}

    @classmethod
    def setUpTestData(cls):
        company = Company.objects.create(name="GeneTex")
        target = Target.objects.create(protein_name="Epoxide hydrolase 2",
                                       gene_name="EPHX2")
        cls.ab = Antibody.objects.create(
            target=target, company=company, catalogue_number="GTX84570",
            supplier_url="https://old.example/GTX84570")

    def _run(self, *rows, apply=False):
        path = pathlib.Path(tempfile.mkdtemp()) / "survey.csv"
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=COLUMNS)
            w.writeheader()
            for row in rows:
                w.writerow({"id": self.ab.pk, "catalogue_number": "GTX84570",
                            "out_of_market_now": "FALSE",
                            "current_supplier_url": "https://old.example/GTX84570",
                            **row})
        out = StringIO()
        call_command("import_supplier_survey", str(path),
                     *(["--apply"] if apply else []), stdout=out)
        self.ab.refresh_from_db()
        return out.getvalue()

    def test_a_dry_run_writes_nothing(self):
        report = self._run({"set_out_of_market": "TRUE",
                            "evidence_type": "on_page_statement"})
        self.assertFalse(self.ab.out_of_market)
        self.assertIn("DRY RUN", report)

    def test_a_statement_withdraws_and_a_link_is_replaced(self):
        self._run({"set_out_of_market": "TRUE", "evidence_type": "on_page_statement",
                   "set_supplier_url": "https://www.genetex.com/GTX84570"},
                  apply=True)
        self.assertTrue(self.ab.out_of_market)
        self.assertEqual(self.ab.supplier_url, "https://www.genetex.com/GTX84570")

    def test_a_search_miss_is_held_but_its_link_still_clears(self):
        report = self._run({"set_out_of_market": "TRUE",
                            "evidence_type": "catalogue_search_miss",
                            "clear_supplier_url": "TRUE"}, apply=True)
        self.assertFalse(self.ab.out_of_market)
        self.assertEqual(self.ab.supplier_url, "")
        self.assertIn("not written", report)

    def test_a_catalogue_number_that_disagrees_is_refused(self):
        report = self._run({"catalogue_number": "GTX99999",
                            "clear_supplier_url": "TRUE"}, apply=True)
        self.assertEqual(self.ab.supplier_url, "https://old.example/GTX84570")
        self.assertIn("Refused", report)

    def test_a_link_edited_since_the_survey_is_left_alone(self):
        report = self._run({"current_supplier_url": "https://other.example/x",
                            "set_supplier_url": "https://www.genetex.com/GTX84570"},
                           apply=True)
        self.assertEqual(self.ab.supplier_url, "https://old.example/GTX84570")
        self.assertIn("changed since", report)

    def test_the_survey_read_links_without_their_query_string(self):
        # The first live dry run (3 Oct) refused 24 rows nobody had edited:
        # the survey dropped ?srsltid=… tracking codes and search terms, and
        # read a bare catalogue number in the link cell as empty.
        Antibody.objects.filter(pk=self.ab.pk).update(
            supplier_url="https://old.example/GTX84570?srsltid=AfmBOo")
        self._run({"set_supplier_url": "https://www.genetex.com/GTX84570"},
                  apply=True)
        self.assertEqual(self.ab.supplier_url, "https://www.genetex.com/GTX84570")

        Antibody.objects.filter(pk=self.ab.pk).update(supplier_url="GTX84570*")
        report = self._run({"current_supplier_url": "",
                            "set_supplier_url": "https://www.genetex.com/x"},
                           apply=True)
        self.assertEqual(self.ab.supplier_url, "https://www.genetex.com/x")
        self.assertIn("Link added (1)", report)

    def test_a_different_address_behind_the_query_is_still_refused(self):
        Antibody.objects.filter(pk=self.ab.pk).update(
            supplier_url="https://other.example/GTX84570?srsltid=AfmBOo")
        report = self._run({"set_supplier_url": "https://www.genetex.com/x"},
                           apply=True)
        self.assertIn("changed since", report)

    def test_a_link_that_is_not_one_is_refused(self):
        report = self._run({"set_supplier_url": "www.genetex.com/GTX84570"},
                           apply=True)
        self.assertEqual(self.ab.supplier_url, "https://old.example/GTX84570")
        self.assertIn("not a usable link", report)

    def test_the_committed_file_holds_back_exactly_the_three_search_misses(self):
        with open(OCTOBER_CSV, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 292)
        misses = sorted(r["id"] for r in rows
                        if r["evidence_type"] == "catalogue_search_miss")
        self.assertEqual(misses, ["415", "4560", "4561"])
        withdrawals = [r for r in rows if r["set_out_of_market"] == "TRUE"]
        self.assertEqual(len(withdrawals), 16)

    # ── 6 Dec 2026: never released, kept apart from discontinued ──────────

    def test_never_released_is_written_on_a_distributor_miss(self):
        report = self._run({"set_never_released": "TRUE",
                            "evidence_type": "distributor_catalogue_miss"},
                           apply=True)
        self.assertTrue(self.ab.never_released)
        self.assertFalse(self.ab.out_of_market)
        self.assertIn("1 never released", report)

    def test_never_released_on_a_plain_search_miss_is_held(self):
        report = self._run({"set_never_released": "TRUE",
                            "evidence_type": "catalogue_search_miss"},
                           apply=True)
        self.assertFalse(self.ab.never_released)
        self.assertIn("not written", report)

    def test_a_row_asking_for_both_flags_is_refused(self):
        report = self._run({"set_never_released": "TRUE",
                            "set_out_of_market": "TRUE",
                            "evidence_type": "on_page_statement"}, apply=True)
        self.assertFalse(self.ab.never_released)
        self.assertFalse(self.ab.out_of_market)
        self.assertIn("Refused", report)

    def test_the_december_file_flags_what_the_owner_decided(self):
        with open(DECEMBER_CSV, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 43)
        unreleased = sorted(int(r["id"]) for r in rows
                            if r["set_never_released"] == "TRUE")
        self.assertEqual(unreleased, [2053, 2054, *range(4456, 4462)])
        self.assertTrue(all(r["set_out_of_market"] == "" for r in rows
                            if r["set_never_released"] == "TRUE"))
        # The three October holds are asked for again and held again.
        misses = sorted(r["id"] for r in rows
                        if r["evidence_type"] == "catalogue_search_miss")
        self.assertEqual(misses, ["415", "4560", "4561"])
        statements = sorted(r["id"] for r in rows
                            if r["set_out_of_market"] == "TRUE"
                            and r["evidence_type"] == "on_page_statement")
        self.assertEqual(statements, ["2251", "2884", "404"])
        self.assertEqual(sum(1 for r in rows if r["set_supplier_url"]), 30)


class TheDecemberFileAgainstTheDatabaseItDescribesTests(TestCase):
    """Every row of the committed 6 Dec file, against records holding what the
    file says live held that day: the totals are what the owner is told to
    expect from the dry run (PLATFORM_ROADMAP #116)."""

    databases = {"pipeline_db", "academy_db"}

    @classmethod
    def setUpTestData(cls):
        company = Company.objects.create(name="Any")
        with open(DECEMBER_CSV, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        for row in rows:
            target, _ = Target.objects.get_or_create(
                gene_name=row["gene"], defaults={"protein_name": row["gene"]})
            Antibody.objects.create(
                pk=int(row["id"]), target=target, company=company,
                catalogue_number=row["catalogue_number"],
                out_of_market=row["out_of_market_now"] == "TRUE",
                supplier_url=row["current_supplier_url"])

    def test_the_dry_run_totals(self):
        out = StringIO()
        call_command("import_supplier_survey", DECEMBER_CSV, stdout=out)
        report = out.getvalue()
        self.assertIn("Ready: 3 discontinued, 8 never released, 0 back on sale, "
                      "30 link(s) added, 0 replaced, 0 removed, "
                      "on 40 antibody(ies)", report)
        self.assertNotIn("Refused", report)
        for held in ("P1G12", "100 000m", "100 000p"):
            self.assertIn(held, report)


class TheSynapticSystemsFileTests(TestCase):
    """4560 and 4561 are never released on the lab's own record (owner,
    6 Dec 2026): the file writes that flag and nothing else. The file is kept
    out of the public copy, where this skips."""

    databases = {"pipeline_db", "academy_db"}

    @classmethod
    def setUpTestData(cls):
        company = Company.objects.create(name="Synaptic Systems")
        target = Target.objects.create(gene_name="NR4A2", protein_name="NURR1")
        for pk, cat in ((4560, "100 000m"), (4561, "100 000p")):
            Antibody.objects.create(pk=pk, target=target, company=company,
                                    catalogue_number=cat)

    def test_both_are_marked_never_released_and_not_discontinued(self):
        from OGA_website.public_snapshot import REASON, withheld
        if withheld(SYSY_CSV):
            self.skipTest(REASON)
        out = StringIO()
        call_command("import_supplier_survey", SYSY_CSV, "--apply", stdout=out)
        self.assertIn("Applied: 0 discontinued, 2 never released", out.getvalue())
        for ab in Antibody.objects.filter(pk__in=(4560, 4561)):
            self.assertTrue(ab.never_released)
            self.assertFalse(ab.out_of_market)
