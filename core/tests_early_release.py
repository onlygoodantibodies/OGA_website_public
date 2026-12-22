"""A gene that is public before its report has a DOI says so, and says what to
cite (22 Dec 2026). Derived from the report, so what is pinned is both states:
a notice that outlives the DOI tells a reader to cite the wrong thing."""
from django.test import TestCase, override_settings

from core import citing
from pipeline.models import (Antibody, AntibodyOutcome, Company,
                             PublicationImage, Report, Target)

NOTICE = 'id="early-release"'


class EarlyReleaseTests(TestCase):
    databases = {"pipeline_db", "academy_db"}

    def setUp(self):
        self.target = Target.objects.create(gene_name="TFEB")
        self.ab = Antibody.objects.create(
            target=self.target, catalogue_number="abx005518",
            company=Company.objects.create(name="Abbexa"), wb_recommended=True)
        PublicationImage.objects.create(
            antibody=self.ab, application_type="WB", image="pubs/TFEB_x_WB.png")

    def _page(self):
        resp = self.client.get("/antibodies/TFEB/")
        self.assertEqual(resp.status_code, 200)
        return resp.content.decode()

    def test_no_doi_is_an_early_release_with_a_reference_to_use(self):
        body = self._page()
        self.assertIn(NOTICE, body)
        for part in (citing.OGA_RRID, citing.YCHAROS_RRID, citing.TOOLBOX_URL,
                     citing.FAIRSHARING_URL, citing.ACCESSED,
                     "https://onlygoodantibodies.co.uk/antibodies/TFEB/ (accessed"):
            self.assertIn(part, body)
        self.assertIn("core/copy_methods", body)
        self.assertIn("Early release", body.split("application/ld+json")[1])

    def test_a_doi_takes_the_notice_away(self):
        Report.objects.create(target=self.target,
                              zenodo_doi="https://doi.org/10.5281/zenodo.1")
        body = self._page()
        self.assertNotIn(NOTICE, body)
        self.assertNotIn(citing.TOOLBOX_URL, body)

    def test_the_embed_card_points_at_the_notice(self):
        body = self.client.get("/embed/", {"catalogue": "abx005518"}).content.decode()
        self.assertIn("/antibodies/TFEB/#early-release", body)

    @override_settings(OGA_WB_THREE_RESULTS=True)
    def test_other_bands_present_is_not_listed_as_supported(self):
        """The flag stays set under that result, and the "data supports" line
        read the flag (abx005518, live, 22 Dec 2026)."""
        line = '<span class="applications-list">'
        self.assertIn(line, self._page())
        AntibodyOutcome.objects.create(antibody=self.ab, application_type="WB",
                                       detects="yes", selective="no")
        body = self._page()
        self.assertIn("Other bands present", body)
        self.assertNotIn(line, body)
