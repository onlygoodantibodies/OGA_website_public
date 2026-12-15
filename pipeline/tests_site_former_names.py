"""A renamed site keeps answering to its old name, and never splits in two.

Ontario became uOttawa on 12 Dec 2026. The old spelling lives on in bookmarks
and in targets workbooks on people's disks, and `target_list_io._resolve_site`
creates any site name it cannot match — so a workbook still saying "Ontario"
would have made a sixth site for the same bench (`sites.FORMER_NAMES`).
"""
from django.test import TestCase

from pipeline.models import Site, Target
from pipeline.services import sites, target_list_io


class AFormerSiteNameFindsTheSiteOnFileTests(TestCase):
    databases = {"pipeline_db", "academy_db"}

    @classmethod
    def setUpTestData(cls):
        cls.site = Site.objects.using("pipeline_db").create(name="uOttawa", short_code="ONT")

    def test_resolve_reads_the_old_name(self):
        self.assertEqual(sites.resolve("Ontario"), self.site)
        self.assertEqual(sites.resolve(" ontario "), self.site)

    def test_a_board_filter_on_the_old_name_still_narrows(self):
        self.assertEqual(sites.filter_kind("Ontario"), (sites.ONE, self.site.pk))

    def test_a_workbook_saying_ontario_makes_no_new_site(self):
        before = Site.objects.using("pipeline_db").count()
        self.assertEqual(target_list_io._resolve_site("Ontario"), self.site)
        self.assertEqual(Site.objects.using("pipeline_db").count(), before)

    def test_a_genuinely_new_name_is_still_created_by_the_workbook(self):
        made = target_list_io._resolve_site("Toronto")
        self.assertEqual(made.name, "Toronto")
        self.assertNotEqual(made, self.site)

    def test_an_unknown_name_is_still_refused_where_a_person_types(self):
        with self.assertRaises(sites.UnknownSite):
            sites.strict_id("Ontaryo")
