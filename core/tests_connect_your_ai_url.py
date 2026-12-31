"""`/tools/ai-tutor/` was renamed to `/tools/connect-your-ai/` on 22 Aug 2026.

The page is the MCP connector — "connect your AI to the OGA database" — and was
never the Academy's conversational tutor (retired 14 Oct 2026). Its own
`<title>` and `<h1>` say so, and every link on the site called it *Connect your
AI*: the address was the last place still carrying the wrong name.

Two things are pinned here, and only the first is obvious.

The old address must keep answering. It is in Google's index, it is the handoff
link inside every already-installed copy of the browser extension (which nobody
can be made to update), and it is in whatever anybody bookmarked. An indexed URL
that starts 404ing is silent to everyone except the person who followed it.

And the old route deliberately has **no url name**, so a template cannot link to
the old address by accident — one page, one name. Re-adding `ai_tutor` "so old
code keeps working" would undo that without breaking anything visible.
"""
from __future__ import annotations

from django.test import SimpleTestCase
from django.urls import NoReverseMatch, reverse


class ConnectYourAiUrlRenameTests(SimpleTestCase):

    def test_the_page_is_at_its_new_address(self):
        self.assertEqual(reverse('connect_your_ai'), '/tools/connect-your-ai/')

    def test_the_old_address_still_answers_and_sends_you_to_the_new_one(self):
        response = self.client.get('/tools/ai-tutor/')
        self.assertEqual(response.status_code, 301,
                         "the old URL is indexed and is baked into installed "
                         "copies of the browser extension — it must redirect, "
                         "not 404")
        self.assertEqual(response.headers['Location'],
                         reverse('connect_your_ai'))

    def test_the_old_url_has_no_name_so_nothing_can_link_to_it(self):
        with self.assertRaises(NoReverseMatch):
            reverse('ai_tutor')


class TheRetiredAcademyAssistantTests(SimpleTestCase):
    """The Academy's in-app AI assistant was retired on 14 Oct 2026. People who
    used it bookmarked it, so its address sends them to connecting their own
    AI — what the assistant itself offered once its daily limit ran out — and
    carries no url name, so nothing on the site can link to it again."""

    def test_both_old_addresses_go_to_connect_your_ai(self):
        for mode in ('database', 'elearning'):
            response = self.client.get(f'/academy/assistant/{mode}/')
            self.assertEqual(response.status_code, 301, mode)
            self.assertEqual(response['Location'], reverse('connect_your_ai'))

    def test_it_has_no_name_to_link_to(self):
        with self.assertRaises(NoReverseMatch):
            reverse('academy:assistant', args=['database'])


class TheReadingGuideOnThePageTests(SimpleTestCase):
    """Only Claude lists the connector's *How to read a paper* prompt in a menu;
    ChatGPT and Gemini users paste it (C9ORF72 demo, 28 Nov 2026). The page
    offers the connector's own text, so the two cannot drift, and a deploy
    without the file says so rather than drawing an empty box."""

    def test_the_page_offers_the_text_the_connector_serves(self):
        from mcp_servers.common.content_pack import SKILL_PATH, reading_guidance
        from OGA_website.public_snapshot import REASON, withheld

        if withheld(SKILL_PATH):
            self.skipTest(REASON)
        guide = reading_guidance()
        self.assertTrue(guide, "the skill file should ship with the repo")
        response = self.client.get(reverse('connect_your_ai'))
        self.assertEqual(response.context['reading_guide'], guide)
        self.assertContains(response, 'id="ait-guide-text"')

    def test_a_missing_guide_is_said_not_drawn_empty(self):
        from unittest import mock

        with mock.patch('mcp_servers.common.content_pack.reading_guidance',
                        return_value=None):
            response = self.client.get(reverse('connect_your_ai'))
        self.assertNotContains(response, 'id="ait-guide-text"')
        self.assertNotContains(response, 'id="ait-guide-copy"')
        self.assertContains(response, 'reading guide is not available')


class BothConnectorAddressesTests(SimpleTestCase):
    """The connector answers at two addresses and only one needs a sign-in. The
    page printed that one alone until 30 Dec 2026."""

    def test_the_page_gives_the_address_with_and_without_a_sign_in(self):
        response = self.client.get(reverse('connect_your_ai'))
        self.assertContains(response, 'https://oga-mcp.onrender.com/readonly/mcp')
        self.assertContains(response, 'https://oga-mcp.onrender.com/open/mcp')

    def test_the_example_links_to_the_gene_page_as_the_gene_is_spelled(self):
        """The gene page matches case exactly, so `/antibodies/C9ORF72/` was a
        404 from this page until 30 Dec 2026."""
        response = self.client.get(reverse('connect_your_ai'))
        self.assertContains(response, 'href="/antibodies/C9orf72/"')
