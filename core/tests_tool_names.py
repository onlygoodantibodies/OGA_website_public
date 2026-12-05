"""A tool has one name, and a public page prints that one.

`core/tools.py` is the one reader. These pin the two things that drifted in
silence: a retired name still printed somewhere (the Selection Tool was "the
Validation Planner" on four pages, months after that planner was retired), and
a description implying that all data access needs a key.
"""
import html
import re

from django.test import TestCase
from django.urls import reverse

from core import tools

PAGES = (
    "tools_hub", "home", "roadmap", "roadmap_institutions", "roadmap_funders",
    "roadmap_publishers", "roadmap_manufacturers", "validation_framework",
    "validation_record", "data_access", "connect_your_ai", "extension",
    "privacy_policy", "selector:tool", "academy:academy_home",
)


def _text(response):
    """What a reader sees: no scripts, styles, comments or tags."""
    page = response.content.decode()
    page = re.sub(r"(?s)<(script|style)\b.*?</\1>|<!--.*?-->", " ", page)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


class ToolNamesTests(TestCase):
    databases = {"pipeline_db", "academy_db"}

    def test_no_public_page_prints_a_retired_name(self):
        found = []
        for name in PAGES:
            response = self.client.get(reverse(name), follow=True)
            self.assertEqual(response.status_code, 200, name)
            text = _text(response).lower()
            found += [f"{name}: {old!r} (now {new!r})"
                      for old, new in tools.RETIRED_NAMES.items()
                      if old.lower() in text]
        self.assertEqual(found, [])

    def test_the_tools_page_draws_every_tool_under_its_kind(self):
        with self.settings(EXTENSION_PAGE_PUBLIC=True):
            text = _text(self.client.get(reverse("tools_hub")))
        for tool in tools.TOOLS:
            self.assertIn(tool.name, text)
            self.assertIn(tool.audience, text)
        for heading, _ in tools.KIND_HEADINGS.values():
            self.assertIn(heading, text)

    def test_the_public_api_is_not_described_as_needing_a_key(self):
        """It is its own entry so that neither description speaks for both."""
        self.assertIn("no key", tools.BY_KEY["public_api"].description.lower())
        self.assertIn("with a key", tools.BY_KEY["portal"].description.lower())

    def test_no_description_says_oga_validates_or_recommends(self):
        """Validation is the reader's work: the word is allowed only for the
        Record, the Framework and the Academy, which are about doing it."""
        own_work = {"record", "framework", "academy"}
        for tool in tools.TOOLS:
            words = tool.description.lower()
            self.assertNotIn("recommend", words, tool.key)
            if tool.key not in own_work:
                self.assertNotIn("validat", words, tool.key)

    def test_the_old_planner_address_still_arrives_at_the_selection_tool(self):
        response = self.client.get("/tools/validation-planner/")
        self.assertRedirects(response, reverse("selector:tool"), status_code=301)

    def test_every_guide_names_the_europe_pmc_annotations_where_it_names_tools(self):
        name = tools.BY_KEY["europepmc"].name
        for page in ("roadmap", "roadmap_funders", "roadmap_publishers",
                     "roadmap_manufacturers"):
            self.assertIn(name, _text(self.client.get(reverse(page))), page)
