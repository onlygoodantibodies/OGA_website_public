"""`apply_definition_ratings`: the reviewed list lands exactly, or says why not.

What can go wrong silently: a result somebody changed since the review being
overwritten; a queued figure putting the old rating back at release; one
antibody's two applications saving over each other; and the bench reading
winning over the settled rating.
"""
from __future__ import annotations

import csv
import io
import os
import tempfile

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from core import recommendations as R
from pipeline.models import (Antibody, AntibodyOutcome, Company, JudgementChange,
                             PendingPublicationImage, PublicationImage, Target)

DB = "pipeline_db"
BACKGROUND = "Supportive, with non-specific background"


class ApplyDefinitionRatingsTests(TestCase):
    databases = {"pipeline_db", "academy_db"}

    @classmethod
    def setUpTestData(cls):
        cls.gene = Target.objects.using(DB).create(gene_name="TMEFF2")
        cls.company = Company.objects.using(DB).create(name="Acme")

    def _ab(self, cat, **flags):
        return Antibody.objects.using(DB).create(
            target=self.gene, company=self.company, catalogue_number=cat, **flags)

    def _public(self, ab, app):
        PublicationImage.objects.using(DB).create(
            antibody=ab, application_type=app, image="x.png")

    def _queue(self, ab, app, recommended):
        return PendingPublicationImage.objects.using(DB).create(
            antibody=ab, application_type=app, image="x.png", recommended=recommended)

    def _run(self, *rows, **options):
        handle, path = tempfile.mkstemp(suffix=".csv")
        self.addCleanup(os.remove, path)
        with os.fdopen(handle, "w", newline="", encoding="utf-8-sig") as out:
            writer = csv.writer(out)
            writer.writerow(["application", "antibody_id", "gene", "catalogue_number",
                             "rating_today", "new_rating"])
            for ab, app, today, new in rows:
                writer.writerow([app, ab.pk, "TMEFF2", ab.catalogue_number, today, new])
        said = io.StringIO()
        call_command("apply_definition_ratings", path, stdout=said, **options)
        return said.getvalue()

    def _axis(self, ab, app, axis):
        return getattr(AntibodyOutcome.objects.using(DB).get(
            antibody=ab, application_type=app), axis)

    def test_one_antibody_moves_in_both_applications(self):
        ab = self._ab("a1", fc_recommended=True)
        self._public(ab, "IP")
        self._public(ab, "FC")
        rows = [(ab, "IP", "Not supportive", "Supportive"),
                (ab, "FC", "Supportive", R.LIMITED_WORDS)]
        JudgementChange.objects.using(DB).all().delete()  # the fixture's own flag
        self.assertIn("will change               2", self._run(*rows))
        ab.refresh_from_db()
        self.assertFalse(ab.ip_recommended)  # the dry run wrote nothing
        self._run(*rows, apply=True, changes=2)
        ab.refresh_from_db()
        self.assertTrue(ab.ip_recommended)
        self.assertFalse(ab.fc_recommended)
        self.assertEqual(self._axis(ab, "IP", "enriches"), "yes")
        self.assertEqual(self._axis(ab, "FC", "detects"), "yes")
        self.assertFalse(JudgementChange.objects.using(DB)
                         .exclude(source__startswith="definition:").exists())
        self.assertIn("will change               0", self._run(*rows))

    def test_flow_background_and_not_supportive_are_stored(self):
        up, down = self._ab("a1"), self._ab("a2", ip_recommended=True)
        self._public(up, "FC")
        self._public(down, "IP")
        self._run((up, "FC", "Not supportive", BACKGROUND),
                  (down, "IP", "Supportive", "Not supportive"), apply=True, changes=2)
        up.refresh_from_db()
        self.assertTrue(up.fc_recommended)
        self.assertEqual(self._axis(up, "FC", "background"), "yes")
        self.assertEqual(self._axis(down, "IP", "enriches"), "no")

    def test_a_result_changed_since_the_review_is_left_alone(self):
        ab = self._ab("a1", ip_recommended=True)
        self._public(ab, "IP")
        said = self._run((ab, "IP", "Not supportive", R.LIMITED_WORDS),
                         apply=True, changes=0)
        self.assertIn("changed since the review", said)
        ab.refresh_from_db()
        self.assertTrue(ab.ip_recommended)

    def test_a_figure_waiting_for_review_keeps_the_rating_off_the_antibody(self):
        ab = self._ab("a1")
        item = self._queue(ab, "IP", False)
        self._run((ab, "IP", "Not supportive", "Supportive"), apply=True, changes=1)
        ab.refresh_from_db()
        item.refresh_from_db()
        self.assertFalse(ab.ip_recommended)
        self.assertTrue(item.recommended)

    def test_a_queued_re_crop_moves_with_its_published_figure(self):
        ab = self._ab("a1", ip_recommended=True)
        self._public(ab, "IP")
        item = self._queue(ab, "IP", True)
        self._run((ab, "IP", "Supportive", R.LIMITED_WORDS), apply=True, changes=1)
        item.refresh_from_db()
        self.assertFalse(item.recommended)

    def test_a_different_count_writes_nothing(self):
        ab = self._ab("a1")
        self._public(ab, "IP")
        with self.assertRaises(CommandError):
            self._run((ab, "IP", "Not supportive", "Supportive"), apply=True, changes=3)
        ab.refresh_from_db()
        self.assertFalse(ab.ip_recommended)
