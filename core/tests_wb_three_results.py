"""The western blot's three public results stay off until go-live.

Pins the two things that would be silently wrong: the switch leaking the new
value before the owner turns it on, and the middle result being read as one
of the old two once it is on.
"""
from django.test import SimpleTestCase, override_settings

from core import recommendations as R
from core.views import unreleased_sections


class TheSwitchIsOffByDefaultTests(SimpleTestCase):

    def test_nothing_new_is_produced_or_documented(self):
        self.assertFalse(R.wb_three_results())
        self.assertEqual(R.support(R.RECOMMENDED, True, 'WB'), R.SUPPORTIVE)
        self.assertEqual(R.support(R.NOT_RECOMMENDED, True, 'WB'),
                         R.LIMITED_SUPPORT)
        self.assertNotIn(R.OTHER_BANDS, R.published_support_values())

    def test_api_md_hides_the_new_text(self):
        text = 'a <!-- wb3:off -->old<!-- /wb3:off --><!-- wb3:on -->new<!-- /wb3:on --> b'
        self.assertEqual(unreleased_sections(text), 'a old b')


@override_settings(OGA_WB_THREE_RESULTS=True)
class TheSwitchOnTests(SimpleTestCase):

    def test_both_old_middle_readings_are_one_result_on_a_western_blot(self):
        for verdict in (R.RECOMMENDED, R.NOT_RECOMMENDED):
            self.assertEqual(R.support(verdict, True, 'WB'), R.OTHER_BANDS)
            self.assertEqual(R.words(verdict, True, 'WB'), R.OTHER_BANDS_WORDS)
            self.assertEqual(R.tone(verdict, True, 'WB'), R.TONE_QUALIFIED)
            self.assertFalse(R.caveat_tab(verdict, True, 'WB'))

    def test_other_applications_and_clean_results_are_unchanged(self):
        self.assertEqual(R.support(R.NOT_RECOMMENDED, True, 'IP'),
                         R.LIMITED_SUPPORT)
        self.assertEqual(R.support(R.RECOMMENDED, False, 'WB'), R.SUPPORTIVE)
        self.assertEqual(R.support(R.NOT_RECOMMENDED, False, 'WB'),
                         R.NOT_SUPPORTIVE)
        # A caller that names no application keeps the four-value answer.
        self.assertEqual(R.support(R.RECOMMENDED, True), R.SUPPORTIVE)

    def test_the_vocabulary_is_documented_and_legacy_says_not_recommended(self):
        self.assertIn(R.OTHER_BANDS, R.published_support_values())
        self.assertEqual(R.LEGACY_VERDICT_OF[R.OTHER_BANDS], R.NOT_RECOMMENDED)
        self.assertEqual(set(R.SUPPORT_WORDS), set(R.SUPPORT_VALUES))
        self.assertEqual(set(R.SUPPORT_MEANINGS), set(R.SUPPORT_VALUES))

    def test_the_caption_says_the_result_once(self):
        axes = {'detects': {'value': 'yes'}, 'selective': {'value': 'no'}}
        caption = R.cell_caption('WB', R.RECOMMENDED, axes)
        self.assertTrue(caption.startswith(R.OTHER_BANDS_WORDS))
        self.assertNotIn('Supportive', caption)

    def test_api_md_shows_the_new_text(self):
        text = 'a <!-- wb3:off -->old<!-- /wb3:off --><!-- wb3:on -->new<!-- /wb3:on --> b'
        self.assertEqual(unreleased_sections(text), 'a new b')

    def test_the_gene_gate_counts_a_judged_western_blot(self):
        # Without this, a gene whose only flags were middle blots reads
        # "Not tested" everywhere once go-live clears them.
        self.assertIn('outcomes__application_type', str(R.curated_q()))

    def test_the_gene_gate_needs_a_western_blot_at_the_middle_result_or_better(self):
        # Owner, 5 Dec 2026: Other bands present (detects yes) counts;
        # Not supportive (detects no) does not.
        gate = str(R.curated_q())
        self.assertIn("'outcomes__detects', 'yes'", gate)
        self.assertNotIn('outcomes__detects__in', gate)

    def test_care_sentence_matches_the_check_page(self):
        from pipeline.services.wb_levels import CARE
        self.assertEqual(R.OTHER_BANDS_CARE, CARE)


from django.contrib.auth import get_user_model
from django.test import TestCase


class TheResultsPageWaitsForGoLiveTests(TestCase):
    databases = {'academy_db', 'pipeline_db'}

    def test_hidden_from_the_public_and_readable_by_a_superuser(self):
        self.assertEqual(self.client.get('/western-blot-results/').status_code, 404)
        admin = get_user_model().objects.db_manager('academy_db').create_superuser(
            'owner', 'o@example.org', 'pw')
        self.client.force_login(admin)
        page = self.client.get('/western-blot-results/')
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'Other bands present, interpret data with care')
        self.assertContains(page, 'Preview.')

    @override_settings(OGA_WB_THREE_RESULTS=True)
    def test_public_once_live(self):
        page = self.client.get('/western-blot-results/')
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'Preview.')


class TheWesternBlotAnnouncementTests(SimpleTestCase):
    """The go-live email names no antibody and says no 'please' (CLAUDE.md:
    the manufacturers' emails are information only)."""

    def test_short_with_the_link_and_the_number(self):
        from types import SimpleNamespace
        from core import supplier_mail as SM
        digest = SimpleNamespace(consumer=SimpleNamespace(name='Acme'))
        parts = SM.wb_announcement_paragraphs(digest, (1777, 120))
        text = ' '.join(v for _, v in parts)
        self.assertIn('120 of the 1,777 blots (7%)', text)
        self.assertIn(R.WB_RESULTS_URL, text)
        self.assertNotIn('please', text.lower())
        msg = SM.build_message(digest, None, b'x', 'a.xlsx', ['a@b.c'], [], [],
                               False, parts=parts,
                               subject_text=SM.wb_announcement_subject(digest))
        self.assertIn('western blot results has changed', msg.subject)
        self.assertNotIn('ATP13A2', msg.body)


class TheAnnouncementIsScheduledTests(SimpleTestCase):
    """The cron holds every email before WB_ANNOUNCEMENT_ON and announces from it."""

    def test_due_by_date(self):
        import datetime, os
        from unittest import mock
        from django.utils import timezone
        from core.management.commands.supplier_mailing import announcement_due
        now = timezone.make_aware(datetime.datetime(2026, 12, 6, 4, 5))
        with mock.patch.dict(os.environ, {'WB_ANNOUNCEMENT_ON': ''}):
            self.assertIsNone(announcement_due(now))
        with mock.patch.dict(os.environ, {'WB_ANNOUNCEMENT_ON': '2026-12-07'}):
            self.assertIs(announcement_due(now), False)
            self.assertIs(announcement_due(now + datetime.timedelta(days=1)), True)


@override_settings(OGA_WB_THREE_RESULTS=True)
class WhichGenesCountTests(TestCase):
    """A gene counts once it has a western blot antibody at the middle result
    or better (owner, 5 Dec 2026) — read against real rows, since the gate is a
    join and a ``str(Q)`` check cannot see it match."""
    databases = {'pipeline_db'}

    def _gene(self, name, detects):
        from pipeline.models import Antibody, AntibodyOutcome, Target
        target = Target.objects.using('pipeline_db').create(gene_name=name)
        ab = Antibody.objects.using('pipeline_db').create(
            target=target, catalogue_number=f'{name}-1')
        AntibodyOutcome.objects.using('pipeline_db').create(
            antibody=ab, application_type='WB', detects=detects)
        return target

    def test_other_bands_present_counts_and_not_supportive_does_not(self):
        middle = self._gene('MIDDLE', 'yes')        # Other bands present
        none = self._gene('NONE', 'no')             # Not supportive
        counted = R.curated_gene_ids([middle.pk, none.pk])
        self.assertEqual(counted, {middle.pk})
