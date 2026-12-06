"""A Target is not a public gene.

`/antibodies/GAPDH/` served a page reading "characterisation data for 0 GAPDH
antibodies" because the gene page keyed off *any* Target row, and the browser
extension shipped every Target as a gene it has data on. GAPDH is the standard
loading control — a target the lab has never characterised — so the extension
badged it amber and pointed at an empty page.

These lock the shared rule in `pipeline.public`: a public gene is a named gene
with at least one antibody carrying a published figure. That matters far more now
the target board imports hundreds of not-yet-started targets.
"""
from django.test import TestCase

from core import recommendations as R
from django.urls import reverse

from pipeline.models import (Antibody, AntibodyOutcome, Company,
                             PublicationImage, Target)
from pipeline.public import public_gene_names, public_targets, unpublished_targets

DB = "pipeline_db"


class PublicGeneTests(TestCase):
    databases = {"pipeline_db", "academy_db"}

    def setUp(self):
        company = Company.objects.create(name="Proteintech")
        # Characterised: an antibody with a published figure.
        self.done = Target.objects.create(protein_name="Synuclein", gene_name="SNCA")
        ab = Antibody.objects.create(
            target=self.done, company=company, catalogue_number="10842-1-AP")
        PublicationImage.objects.create(
            antibody=ab, application_type="WB", image="pubs/snca_wb.png")

        # A loading control: a real target, never characterised. This is GAPDH.
        self.bare = Target.objects.create(protein_name="GAPDH", gene_name="GAPDH")

        # Has an antibody logged, but nothing published — still not public.
        self.logged = Target.objects.create(protein_name="Tau", gene_name="MAPT")
        Antibody.objects.create(
            target=self.logged, company=company, catalogue_number="A00012")

    # --- the rule itself ---

    def test_public_set_needs_a_published_figure(self):
        self.assertEqual(public_gene_names(), ["SNCA"])

    def test_an_antibody_alone_is_not_enough(self):
        self.assertNotIn("MAPT", public_gene_names())

    def test_unpublished_is_the_exact_complement(self):
        self.assertEqual(
            sorted(unpublished_targets().values_list("gene_name", flat=True)),
            ["GAPDH", "MAPT"])

    def test_public_targets_yields_one_row_per_target(self):
        """Two published figures must not duplicate the gene in counts or lists."""
        ab = self.done.antibodies.first()
        PublicationImage.objects.create(
            antibody=ab, application_type="IP", image="pubs/snca_ip.png")
        self.assertEqual(public_targets().count(), 1)
        self.assertEqual(public_gene_names(), ["SNCA"])

    # --- the gene page ---

    def test_characterised_gene_page_renders(self):
        response = self.client.get(
            reverse("antibody_table", kwargs={"gene_name": "SNCA"}))
        self.assertEqual(response.status_code, 200)

    def test_gene_page_404s_when_there_is_nothing_to_show(self):
        for gene in ("GAPDH", "MAPT"):
            with self.subTest(gene=gene):
                response = self.client.get(
                    reverse("antibody_table", kwargs={"gene_name": gene}))
                self.assertEqual(response.status_code, 404)

    def test_unknown_gene_still_404s(self):
        response = self.client.get(
            reverse("antibody_table", kwargs={"gene_name": "NOTAGENE"}))
        self.assertEqual(response.status_code, 404)

    # --- the browser extension ---

    def test_extension_index_claims_only_public_genes(self):
        from core.extension_index import build_index
        index = build_index()
        self.assertEqual(index["genes"], ["SNCA"])
        self.assertNotIn("GAPDH", index["genes"])
        self.assertEqual(index["counts"]["genes"], 1)

    def test_every_gene_the_extension_claims_has_a_live_page(self):
        """The guarantee that actually matters: no amber badge links to a 404."""
        from core.extension_index import build_index
        for gene in build_index()["genes"]:
            with self.subTest(gene=gene):
                response = self.client.get(
                    reverse("antibody_table", kwargs={"gene_name": gene}))
                self.assertEqual(response.status_code, 200)

    # --- the counters agree with each other ---

    def test_homepage_count_matches_the_public_set(self):
        from core.views import get_live_stats
        self.assertEqual(get_live_stats()["gene_count"], len(public_gene_names()))

    def test_homepage_does_not_list_uncharacterised_genes(self):
        response = self.client.get(reverse("home"))
        listed = [t.gene_name for t in response.context["genes"]]
        self.assertEqual(listed, ["SNCA"])


class SameSetAsBeforeTests(TestCase):
    """The refactor must not change *which* genes are live — only where the rule
    is written down.

    A gene moves through many pipeline stages and only goes live when the
    publication images land (via the cropper today, by other routes historically).
    Every earlier stage — antibodies logged, sessions run, even a recommendation
    set — must still count as not-live. The fixture below is shaped like the real
    dataset: genes that are live, genes that are live but have no recommendations
    (so they show on the site but not through the recommendations filter), and
    genes at earlier stages.
    """
    databases = {"pipeline_db", "academy_db"}

    # The definition as it stood before pipeline/public.py existed. Kept literal
    # so a future change to the shared helper has to prove itself against it.
    @staticmethod
    def _old_definition():
        return (Target.objects
                .filter(gene_name__isnull=False,
                        antibodies__publication_images__isnull=False)
                .exclude(gene_name="")
                .distinct())

    def setUp(self):
        self.company = Company.objects.create(name="Abcam")

    def _antibody(self, target, cat, *, images=(), recommended=()):
        ab = Antibody.objects.create(
            target=target, company=self.company, catalogue_number=cat,
            **{f"{a.lower()}_recommended": True for a in recommended})
        for app in images:
            PublicationImage.objects.create(
                antibody=ab, application_type=app,
                image=f"publication_images/2026/{cat}_{app}.png")
        return ab

    def _seed(self):
        # --- live ---
        live = Target.objects.create(protein_name="P1", gene_name="LIVE1")
        self._antibody(live, "A1", images=["WB"], recommended=["wb"])

        # Live, but nothing recommended — on the site, absent from the MCP's
        # only_with_supportive_results view. This is the real "4 of 159" case.
        norec = Target.objects.create(protein_name="P2", gene_name="LIVENOREC")
        self._antibody(norec, "A2", images=["WB", "IP", "ICC-IF"])

        # Live via two separate antibodies — must be counted once, not twice.
        two = Target.objects.create(protein_name="P3", gene_name="LIVETWOAB")
        self._antibody(two, "A3", images=["WB"])
        self._antibody(two, "A4", images=["FC"])

        # Live, where the recommended antibody is a *different* one from the
        # imaged antibody — matches how the old cross-join behaved.
        split = Target.objects.create(protein_name="P4", gene_name="LIVESPLIT")
        self._antibody(split, "A5", images=["WB"])
        self._antibody(split, "A6", recommended=["ip"])

        # --- earlier stages, all not live ---
        Target.objects.create(protein_name="P5", gene_name="STAGEBARE")
        logged = Target.objects.create(protein_name="P6", gene_name="STAGELOGGED")
        self._antibody(logged, "A7")
        flagged = Target.objects.create(protein_name="P7", gene_name="STAGEFLAGGED")
        self._antibody(flagged, "A8", recommended=["wb"])   # flagged, no image yet
        return {"live": ["LIVE1", "LIVENOREC", "LIVESPLIT", "LIVETWOAB"]}

    def test_new_definition_matches_the_old_one_exactly(self):
        expected = self._seed()["live"]
        old = sorted(self._old_definition().values_list("gene_name", flat=True))
        new = public_gene_names()
        self.assertEqual(new, old)
        self.assertEqual(new, expected)

    def test_counts_agree_and_do_not_double_count(self):
        self._seed()
        self.assertEqual(public_targets().count(), self._old_definition().count())
        self.assertEqual(public_targets().count(), 4)

    def test_a_recommendation_without_an_image_is_not_live(self):
        """Recommendation flags are set during the pipeline; images make it live."""
        self._seed()
        self.assertNotIn("STAGEFLAGGED", public_gene_names())
        response = self.client.get(
            reverse("antibody_table", kwargs={"gene_name": "STAGEFLAGGED"}))
        self.assertEqual(response.status_code, 404)

    def test_live_gene_with_no_recommendations_is_still_on_the_site(self):
        """It must show on the site and in the extension even though the MCP's
        recommendations view skips it — losing these would hide real data."""
        self._seed()
        self.assertIn("LIVENOREC", public_gene_names())
        response = self.client.get(
            reverse("antibody_table", kwargs={"gene_name": "LIVENOREC"}))
        self.assertEqual(response.status_code, 200)
        from core.extension_index import build_index
        self.assertIn("LIVENOREC", build_index()["genes"])

    def test_recommendations_filter_is_a_subset_of_live(self):
        """MCP list_targets(only_with_supportive_results=True) narrows the live set,
        it does not reach outside it."""
        expected = self._seed()["live"]
        from mcp_servers.common import portal
        all_public = {r["gene_name"] for r in portal.list_targets()}
        recommended = {r["gene_name"]
                       for r in portal.list_targets(only_with_supportive_results=True)}
        self.assertEqual(sorted(all_public), expected)
        self.assertTrue(recommended < all_public)
        self.assertEqual(sorted(recommended), ["LIVE1", "LIVESPLIT"])
        # The live-but-unrecommended genes are exactly the difference.
        self.assertEqual(sorted(all_public - recommended),
                         ["LIVENOREC", "LIVETWOAB"])


class OneColourPerCellTests(TestCase):
    """Three states, one colour each, and never two on one cell.

    Two defects, one after the other, both found on a live ATP2B1 page (owner,
    29 Aug 2026). First `Supportive - strongly selective` carried the amber
    modifier: the strongest result this dataset can record, marked in the
    colour the site uses to say the data fell short. Then, with that fixed, red
    and amber were still a couple of millimetres apart on one cell — a red
    border with an amber edge inside it — and on a phone they read as one
    thicker border.

    So the verdict and its qualifier together pick **one** colour. Amber is its
    own state, exactly *not supportive and yet it did the thing the application
    is for*, and a supportive verdict stays green whatever its qualifier says:
    "detects the target, but is not selective" is a real limitation, it belongs in the caption, and
    colouring the cell otherwise would contradict the word printed under it.
    """
    databases = {"pipeline_db", "academy_db"}

    @classmethod
    def setUpTestData(cls):
        company = Company.objects.create(name="Abcam")
        target = Target.objects.create(gene_name="ATP2B1")
        # Supportive on both, with qualifiers pointing opposite ways: the blot
        # fell short on selectivity, the stain exceeded the bar.
        cls.ab = Antibody.objects.create(
            target=target, company=company, catalogue_number="ab190355",
            wb_recommended=True, if_recommended=True)
        for app in ("WB", "ICC-IF"):
            PublicationImage.objects.create(
                antibody=cls.ab, application_type=app,
                image=f"pubs/atp2b1_{app}.png")
        AntibodyOutcome.objects.create(
            antibody=cls.ab, application_type="WB",
            detects="yes", selective="no")
        AntibodyOutcome.objects.create(
            antibody=cls.ab, application_type="ICC-IF",
            selective="strongly_selective")
        # The amber case, on a second antibody: negative, and it did detect.
        cls.amber = Antibody.objects.create(
            target=target, company=company, catalogue_number="ab-amber")
        PublicationImage.objects.create(
            antibody=cls.amber, application_type="WB",
            image="pubs/atp2b1_amber_WB.png")
        AntibodyOutcome.objects.create(
            antibody=cls.amber, application_type="WB", detects="yes")

    def _body(self):
        return self.client.get(reverse(
            "antibody_table", kwargs={"gene_name": "ATP2B1"})).content.decode()

    def test_a_supportive_cell_is_green_whichever_way_its_qualifier_points(self):
        """Green stays green when the data falls short of it — the antibody IS
        supported for the application — and the shortfall rides as a small
        yellow tab rather than a repaint (owner, 29 Aug 2026)."""
        body = self._body()
        # Held back: green, plus the tab.
        self.assertIn(
            'class="experiment-box supportive has-caveat" data-app="wb"', body)
        # Reinforced: green, and nothing else. The best result this records
        # must not be marked as though something were wrong with it.
        self.assertIn(
            'class="experiment-box supportive" data-app="icc_if"', body)
        # Both sentences are still there — it is only the colour that is one.
        self.assertIn("Supportive under the consensus protocols — strongly selective", body)
        self.assertIn("Supportive under the consensus protocols — detects the target, but is not selective", body)

    def test_a_blank_rrid_or_host_says_so_rather_than_printing_none(self):
        """189 antibodies have no RRID (1 Oct 2026), 45 of them published; the
        page printed Python's ``None`` beside the label (MAPT ZMS3420)."""
        body = self._body()
        self.assertNotIn("RRID: None", body)
        self.assertNotIn("Host: None", body)
        self.assertIn("RRID: not recorded", body)

    def test_the_amber_cell_carries_the_qualifier_as_its_colour_not_a_tab(self):
        """A tab as well would say one thing twice — and yellow-on-red is the
        pair that could not be told apart in the first place."""
        body = self._body()
        self.assertIn('class="experiment-box qualified" data-app="wb"', body)
        self.assertNotIn('qualified has-caveat', body)

    def test_the_caveated_negative_owns_its_own_colour(self):
        body = self._body()
        self.assertIn('class="experiment-box qualified" data-app="wb"', body)
        self.assertIn("Limited support under the consensus protocols — detects the target", body)

    def test_no_cell_carries_two_states(self):
        """The whole of the fix: amber inside a red border was the bug."""
        body = self._body()
        for pair in ('supportive qualified', 'not-supportive qualified',
                     'qualified not-supportive'):
            self.assertNotIn(f'class="experiment-box {pair}"', body)
        # The tab is the one modifier, and only a supportive cell takes it.
        for state in ('qualified', 'not-supportive'):
            self.assertNotIn(f'class="experiment-box {state} has-caveat"', body)


class TheVerdictsAreInThePageTests(TestCase):
    """The recommendations are in the HTML the server sends.

    They used to be fetched by page JavaScript from a referer-gated endpoint, so
    the one field this site exists to publish was the only one absent from the
    document: invisible to a search engine, to a crawler, to an assistant, and
    to anybody with JS off. Rendering them server-side is easy to undo by
    accident and **silent when it happens** — the page still returns 200, still
    draws every antibody and every figure, and simply says nothing about which
    ones passed. That is what these pin.

    The JSON-LD is checked by parsing it rather than by matching a string: a
    block that does not parse is worse than no block, because a consumer reads
    the failure as the page having no structured data at all.
    """
    databases = {"pipeline_db", "academy_db"}

    @classmethod
    def setUpTestData(cls):
        company = Company.objects.create(name="Proteintech")
        cls.target = Target.objects.create(protein_name="Synuclein", gene_name="SNCA")
        # Recommended for WB, and tested-but-not-recommended for IP. The second
        # one only reads as a verdict because the gene is curated at all — the
        # distinction core/recommendations.py exists for.
        cls.ab = Antibody.objects.create(
            target=cls.target, company=company, catalogue_number="10842-1-AP",
            wb_recommended=True)
        for app in ("WB", "IP"):
            PublicationImage.objects.create(
                antibody=cls.ab, application_type=app,
                image=f"pubs/snca_{app}.png")

    def _page(self):
        return self.client.get(
            reverse("antibody_table", kwargs={"gene_name": "SNCA"}))

    def test_a_verdict_is_in_the_html(self):
        """The heading moved to the characterisation frame on 29 Aug 2026 — a
        gene page describes evidence rather than issuing advice — but what this
        pins is unchanged: the answer is in the document the server sent."""
        body = self._page().content.decode()
        self.assertIn(R.SUPPORTED_APPLICATIONS_LABEL, body)
        self.assertIn("Western Blot", body)
        # And the per-cell answer, in words rather than only as a colour.
        self.assertIn("Supportive", body)

    def test_every_tested_cell_is_marked_without_javascript(self):
        """Applied by the server. Its absence is what made the verdicts
        invisible; `data-app="wb"` alone is not evidence of a verdict.

        **A tested negative used to be unmarked**, which this test pinned: its
        cell rendered `class="experiment-box"`, exactly like an application
        nobody had run. So "tested and did not perform" and "not tested" — the
        one distinction this dataset must never blur — were the same pixels, and
        adding amber for the qualified case made the gap plain. Every tested
        cell now says which of the three it is (owner, 29 Aug 2026).
        """
        # A second antibody with a western blot only, so its IP cell is one
        # nobody ran, in a column the page draws.
        other = Antibody.objects.create(
            target=self.target, company=self.ab.company,
            catalogue_number="OTHER-1")
        PublicationImage.objects.create(
            antibody=other, application_type="WB", image="pubs/other_WB.png")
        body = self._page().content.decode()
        self.assertIn('class="experiment-box supportive" data-app="wb"', body)
        self.assertIn('class="experiment-box not-supportive" data-app="ip"', body)
        # Untested stays unmarked: the cell already carries a "No data
        # available" image, and marking it would claim a result.
        self.assertIn('class="experiment-box " data-app="ip"', body)
        # An application nobody ran on this gene has no column at all (26 Sep
        # 2026) — a column of "no data" down the whole page said nothing.
        self.assertNotIn('data-app="fc"', body)

    def test_the_filter_can_still_find_the_row(self):
        # The client-side application filter reads this off the row now that
        # nothing is fetched. A row whose verdicts render but whose attribute is
        # missing filters to nothing, with no error anywhere.
        self.assertContains(self._page(), 'data-recommended="wb"')

    def test_the_page_carries_parseable_jsonld(self):
        import json as _json
        import re

        body = self._page().content.decode()
        blocks = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', body, re.S)
        self.assertEqual(len(blocks), 1, "expected exactly one JSON-LD block")
        doc = _json.loads(blocks[0])
        self.assertEqual(doc["@type"], "Dataset")
        self.assertEqual(doc["license"],
                         "https://creativecommons.org/licenses/by/4.0/")
        self.assertIn("SNCA", doc["keywords"])

    def test_the_licence_is_on_the_page_as_well_as_in_the_markup(self):
        # The reuser who needs it most is the one copying a figure into a talk,
        # and they are not reading the <head>.
        self.assertContains(self._page(),
                            "https://creativecommons.org/licenses/by/4.0/")

    def test_the_recommendations_endpoint_answers_without_a_referer(self):
        # The gate is gone: the page publishes exactly this, so refusing a
        # client that does not send `Referer` only ever cost the well-behaved.
        response = self.client.get(reverse(
            "gene_recommendations", kwargs={"gene_name": "SNCA"}))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["recommendations"][str(self.ab.id)]["wb"])


class TheHeadingNamesOnlyWhatWasImagedTests(TestCase):
    """The intro line said "across WB, IP, ICC-IF and FC" on every gene page,
    whatever had been imaged (MAPT, 25 Sep 2026) — a heading the table under it
    contradicts. It names the applications with a published figure now."""
    databases = {"pipeline_db", "academy_db"}

    @classmethod
    def setUpTestData(cls):
        company = Company.objects.create(name="Proteintech")
        target = Target.objects.create(protein_name="Tau", gene_name="MAPT")
        ab = Antibody.objects.create(
            target=target, company=company, catalogue_number="10274-1-AP")
        for app in ("WB", "ICC-IF"):
            PublicationImage.objects.create(
                antibody=ab, application_type=app, image=f"pubs/mapt_{app}.png")

    def test_the_intro_line_and_description_name_wb_and_icc_if_only(self):
        body = self.client.get(
            reverse("antibody_table", kwargs={"gene_name": "MAPT"})
        ).content.decode()
        self.assertIn("1 MAPT antibody across WB and ICC-IF.", body)
        self.assertIn("antibodies tested across WB and ICC-IF.", body)
        self.assertNotIn("ICC-IF and FC", body)


class TheReportLinkNamesItsJournalTests(TestCase):
    """The banner's report button says which journal published the paper.

    `Report.f1000_doi` holds the gene's journal article; C9orf72's is eLife,
    and the page labelled it "F1000 Report" (28 Nov 2026)."""
    databases = {"pipeline_db", "academy_db"}

    def _label(self, **report):
        from core.views import _get_report_link
        from pipeline.models import Report
        target = Target.objects.create(gene_name="C9orf72")
        Report.objects.create(target=target, **report)
        return _get_report_link(target)[1]

    def test_an_elife_paper_is_called_one(self):
        self.assertEqual(self._label(f1000_doi="https://doi.org/10.7554/eLife.48363"),
                         "eLife Paper")

    def test_an_f1000_paper_is_still_an_f1000_report(self):
        self.assertEqual(self._label(
            f1000_doi="https://doi.org/10.12688/f1000research.192373.1"),
            "F1000 Report")

    def test_another_publisher_is_named_generically(self):
        self.assertEqual(self._label(
            f1000_doi="https://doi.org/10.1371/journal.pbio.3003984"),
            "Published Paper")

    def test_zenodo_is_unchanged(self):
        self.assertEqual(self._label(zenodo_doi="https://doi.org/10.5281/zenodo.1"),
                         "Zenodo Report")
