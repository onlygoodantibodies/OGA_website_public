"""The four-level western blot check (4 Dec 2026): a result is the three
values Judge outcomes stores, the readers' file never writes by itself, and
the number on the bulk button is what the press writes."""
from __future__ import annotations

import datetime
import json
import sys
import tempfile
from pathlib import Path
from unittest import skipIf

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from OGA_website.public_snapshot import REASON, withheld
from pipeline.models import (Antibody, JudgementChange, PublicationImage, Site,
                             Target)
from pipeline.services import outcomes as outcome_svc
from pipeline.services import wb_levels
from pipeline.tests_timeouts import DB, _member_client

FUTURE = "2099-01-01T00:00:00+00:00"
PAST = "2000-01-01T00:00:00+00:00"


class _Reads:
    """Point the service at a readings file of the test's own."""

    def use_reads(self, reads):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = Path(d.name) / "reads.json"
        path.write_text(json.dumps({"reads": reads}))
        old = wb_levels.READS_PATH
        wb_levels.READS_PATH = path
        wb_levels._cache.update(mtime=None, doc=None)

        def back():
            wb_levels.READS_PATH = old
            wb_levels._cache.update(mtime=None, doc=None)
        self.addCleanup(back)

    def read(self, ab, level, at=PAST, **extra):
        return {str(ab.pk): dict({
            "gene": "CTSB", "catalogue": ab.catalogue_number, "level": level,
            "levels": [level, level], "seen": "A band is lost.",
            "read_at": at}, **extra)}


class WbLevelTests(_Reads, TestCase):
    databases = {"pipeline_db", "academy_db"}

    def setUp(self):
        self.target = Target.objects.using(DB).create(gene_name="CTSB")
        self.abs = []
        for cat in ("ZRB1635", "31718", "ab58802"):
            ab = Antibody.objects.using(DB).create(
                target=self.target, catalogue_number=cat)
            PublicationImage.objects.using(DB).create(
                antibody=ab, application_type="WB", image=f"{cat}.png")
            self.abs.append(ab)
        self.client = _member_client(self, Site.objects.using(DB).create(
            name="Leicester", short_code="LEI"))

    def _stored(self, ab):
        ab = Antibody.objects.using(DB).get(pk=ab.pk)
        axes = outcome_svc.for_gene(ab.target_id, "WB")[ab.pk]
        return (ab.wb_recommended, axes["detects"]["value"],
                axes["selective"]["value"])

    def _level(self, ab):
        ab = Antibody.objects.using(DB).get(pk=ab.pk)
        return wb_levels.level_of(
            ab.wb_recommended, outcome_svc.for_gene(ab.target_id, "WB")[ab.pk])

    def _post(self, name, body):
        return self.client.post(reverse(f"pipeline:{name}"), json.dumps(body),
                                content_type="application/json")

    def test_each_level_stores_its_three_values_and_reads_back_as_itself(self):
        ab = self.abs[0]
        for code in wb_levels.ORDER:
            wb_levels.set_level(Antibody.objects.using(DB).get(pk=ab.pk), code,
                                actor="k")
            self.assertEqual(self._stored(ab), wb_levels.LEVELS[code]["stores"])
            self.assertEqual(self._level(ab), code)

    def test_a_press_sets_all_three_logs_them_and_marks_the_blot_checked(self):
        ab = self.abs[0]
        self.use_reads(self.read(ab, "SO"))
        r = self._post("wb_check_set", {"antibody_id": ab.pk, "level": "SO"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._stored(ab), (True, "yes", "no"))
        self.assertTrue(JudgementChange.objects.using(DB).filter(
            catalogue_number="ZRB1635", field="recommended").exists())
        card = next(c for c in r.json()["cards"] if c["id"] == ab.pk)
        self.assertTrue(card["checked"])
        self.assertTrue(card["agrees"])
        self.assertEqual(r.json()["changed"], 1)

    def test_agreeing_with_what_is_published_changes_nothing_and_still_checks(self):
        ab = self.abs[0]
        wb_levels.set_level(ab, "N", actor="k")
        self.use_reads(self.read(ab, "N", at=FUTURE))
        row = wb_levels.gene_state(self.target)[0]
        self.assertFalse(row["checked"])      # judged before it was read
        self.use_reads(self.read(ab, "N"))
        r = self._post("wb_check_set", {"antibody_id": ab.pk, "level": "N"})
        self.assertEqual(r.json()["changed"], 0)
        self.assertTrue(next(c for c in r.json()["cards"]
                             if c["id"] == ab.pk)["checked"])

    def test_the_bulk_press_writes_what_its_button_counted_or_nothing(self):
        a, b, c = self.abs
        wb_levels.set_level(a, "S", actor="k")
        wb_levels.set_level(b, "N", actor="k")
        # Read after those two judgements were made, so neither is checked.
        now = timezone.now().isoformat()
        reads = {}
        reads.update(self.read(a, "S", at=now))         # same as published
        reads.update(self.read(b, "L", at=now))         # read differently
        self.use_reads(reads)                           # c: not read
        page = self.client.get(reverse("pipeline:wb_check_gene"),
                               {"gene": "CTSB"}).json()
        self.assertEqual(page["accept"], {"count": 2, "changes": 1})
        self.assertEqual(page["counts"]["not_read"], 1)

        wrong = self._post("wb_check_accept",
                           {"gene": "CTSB", "count": 3, "changes": 1})
        self.assertEqual(wrong.status_code, 409)
        self.assertEqual(self._level(b), "N")

        ok = self._post("wb_check_accept",
                        {"gene": "CTSB", "count": 2, "changes": 1})
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertEqual(self._level(b), "L")
        self.assertEqual(self._level(a), "S")
        self.assertEqual(self._stored(c), (False, None, None))   # not read: untouched
        self.assertEqual(ok.json()["accept"]["count"], 0)

    def test_the_differences_view_holds_and_writes_only_what_differs(self):
        """Owner, 5 Dec 2026: only the blots read differently from the public
        page. The bulk press in that view must not reach a blot it does not
        draw, and a blot set this visit stays drawn."""
        a, b, c = self.abs
        wb_levels.set_level(a, "S", actor="k")
        wb_levels.set_level(b, "N", actor="k")
        now = timezone.now().isoformat()
        reads = {}
        reads.update(self.read(a, "S", at=now))         # same as published
        reads.update(self.read(b, "L", at=now))         # read differently
        self.use_reads(reads)
        url = reverse("pipeline:wb_check_gene")
        page = self.client.get(url, {"gene": "CTSB", "only": "differ"}).json()
        self.assertEqual([c_["id"] for c_ in page["cards"]], [b.pk])
        self.assertEqual(page["accept"], {"count": 1, "changes": 1})
        self.assertEqual(page["counts"]["figures"], 3)   # counted over the gene

        genes = self.client.get(reverse("pipeline:wb_check_genes")).json()["genes"]
        self.assertEqual((genes[0]["differ"], genes[0]["differ_any"]), (1, 1))

        ok = self._post("wb_check_accept", {"gene": "CTSB", "count": 1,
                                            "changes": 1, "only": "differ"})
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertEqual(self._level(b), "L")
        # ``a`` was not drawn, so it is not marked as checked by that press.
        every = self.client.get(url, {"gene": "CTSB"}).json()["cards"]
        self.assertFalse(next(x for x in every if x["id"] == a.pk)["checked"])
        # The blot just set no longer differs, and stays on screen all the same.
        self.assertEqual([x["id"] for x in ok.json()["cards"]], [b.pk])
        again = self.client.get(url, {"gene": "CTSB", "only": "differ",
                                      "keep": str(b.pk)}).json()
        self.assertEqual([x["id"] for x in again["cards"]], [b.pk])
        gone = self.client.get(url, {"gene": "CTSB", "only": "differ"}).json()
        self.assertEqual(gone["cards"], [])

    def test_a_read_of_another_blot_is_not_drawn_under_this_one(self):
        ab = self.abs[0]
        self.use_reads({str(ab.pk): {"gene": "CTSB", "catalogue": "SOMETHING-ELSE",
                                     "level": "S", "levels": ["S", "S"],
                                     "read_at": PAST}})
        self.assertIsNone(wb_levels.gene_state(self.target)[0]["read"])

    def test_the_page_and_its_picker_answer(self):
        self.use_reads(self.read(self.abs[0], "S"))
        self.assertEqual(self.client.get(reverse("pipeline:wb_check")).status_code, 200)
        genes = self.client.get(reverse("pipeline:wb_check_genes")).json()
        self.assertEqual([g["gene"] for g in genes["genes"]], ["CTSB"])
        self.assertEqual(genes["total_read"], 1)

    def test_the_gene_says_where_its_protein_runs_and_how_a_blot_was_read(self):
        """Owner, 5 Dec 2026: a gene is read whole. The sizes the readers
        agreed on are drawn once for the gene, and a blot read before that
        says it was read on its own."""
        ab = self.abs[0]
        self.use_reads(self.read(ab, "S"))
        doc = json.loads(wb_levels.READS_PATH.read_text())
        doc["genes"] = {"CTSB": {"target_kda": [28, 42]}}
        doc["reads"].update(self.read(self.abs[1], "N", context="gene"))
        wb_levels.READS_PATH.write_text(json.dumps(doc))
        wb_levels._cache.update(mtime=None, doc=None)
        page = self.client.get(reverse("pipeline:wb_check_gene"),
                               {"gene": "CTSB"}).json()
        self.assertEqual(page["sizes"], [28, 42])
        how = {c["id"]: c["read"]["context"] for c in page["cards"] if c["read"]}
        self.assertEqual(how, {ab.pk: "alone", self.abs[1].pk: "gene"})


class ReadingsFileTests(TestCase):
    databases = {"pipeline_db"}

    def test_the_scripts_and_the_page_know_the_same_four_results(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                               / "bin" / "wb_rating" / "blind_read"))
        try:
            import rule
        finally:
            sys.path.pop(0)
        self.assertEqual(tuple(rule.LEVELS), wb_levels.ORDER)
        obs = {"control": "KO", "lost": "lost", "distinct": True,
               "neighbour": "none", "remaining": "none_or_faint",
               "strongest_staying": "none"}
        self.assertEqual(rule.level(obs), "S")
        self.assertEqual(rule.level(dict(obs, strongest_staying="similar")), "SO")
        self.assertEqual(rule.level(dict(obs, strongest_staying="stronger")), "L")
        self.assertEqual(rule.level(dict(obs, lost="none")), "N")
        # A knockdown's residual is expected; a knockout's is other signal.
        self.assertEqual(rule.level(dict(obs, lost="obvious_partial")), "SO")
        self.assertEqual(rule.level(dict(obs, lost="obvious_partial",
                                         control="KD")), "S")

    def test_an_uncertain_or_unreadable_reduction_is_not_supportive(self):
        """Owner, 5 Dec 2026, after checking CTSB: three blots read as Limited
        support on a "perhaps", or on a band weaker but still there among
        stronger ones. Limited support prints as "detects the target"."""
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent
                               / "bin" / "wb_rating" / "blind_read"))
        try:
            import rule
        finally:
            sys.path.pop(0)
        obs = {"control": "KO", "distinct": True, "neighbour": "none",
               "remaining": "clear", "strongest_staying": "weaker"}
        self.assertEqual(rule.level(dict(obs, lost="ambiguous_partial")), "N")
        partial = dict(obs, lost="obvious_partial")
        self.assertEqual(rule.level(partial), "SO")
        self.assertEqual(rule.level(dict(partial, strongest_staying="stronger")), "N")
        self.assertEqual(rule.level(dict(partial, distinct=False)), "N")
        self.assertEqual(rule.level(dict(partial, interpretable=False)), "N")
        # A knockdown is given more room, and a band that is gone still
        # counts however crowded the blot.
        self.assertEqual(rule.level(dict(partial, control="KD",
                                         strongest_staying="stronger")), "L")
        self.assertEqual(rule.level(dict(obs, lost="lost",
                                         strongest_staying="stronger")), "L")

    @skipIf(withheld(wb_levels.READS_PATH), REASON)
    def test_every_read_in_the_shipped_file_is_one_the_page_can_draw(self):
        doc = json.loads(wb_levels.READS_PATH.read_text())
        for ab_id, read in doc["reads"].items():
            self.assertTrue(ab_id.isdigit(), ab_id)
            self.assertIn(read["level"], set(wb_levels.ORDER) | {None}, ab_id)
            self.assertTrue(read["gene"] and read["catalogue"], ab_id)
            datetime.datetime.fromisoformat(read["read_at"])
