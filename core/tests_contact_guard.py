"""The contact form's bot checks (core/contact_guard.py).

Pins the two silent failures: a bot's message emailed, and a person's message
dropped while the page says thank you.
"""
import io
import json
import time
from unittest import mock

from django.core import mail, signing
from django.test import TestCase, override_settings

from core import contact_guard as G


def _stamp(seconds_ago):
    return signing.dumps(int(time.time() - seconds_ago), salt=G._SALT)


def _google(**answer):
    body = io.BytesIO(json.dumps(answer).encode())
    cm = mock.MagicMock()
    cm.__enter__.return_value = body
    return mock.patch.object(G.urllib.request, 'urlopen', return_value=cm)


@override_settings(RECAPTCHA_SECRET_KEY='test-secret',
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                   EMAIL_HOST_USER='inbox@example.org')
class ContactFormBotChecksTests(TestCase):
    databases = {"academy_db", "pipeline_db"}

    def post(self, **over):
        data = {'name': 'Ada', 'email': 'ada@example.org',
                'message': 'Do you test SOD1 in IP?',
                G.STAMP_FIELD: _stamp(60), 'g-recaptcha-response': 'tok'}
        data.update(over)
        return self.client.post('/contact/', data)

    def test_the_page_carries_the_hidden_fields(self):
        page = self.client.get('/contact/').content.decode()
        self.assertIn(f'name="{G.TRAP_FIELD}"', page)
        self.assertIn(f'name="{G.STAMP_FIELD}"', page)
        self.assertIn('recaptcha/api.js?render=', page)

    def test_a_person_is_emailed(self):
        with _google(success=True, action='contact', score=0.9):
            r = self.post()
        self.assertRedirects(r, '/success/', fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)

    def test_a_filled_trap_sends_nothing_and_says_thank_you(self):
        with _google(success=True, action='contact', score=0.9) as call:
            r = self.post(**{G.TRAP_FIELD: 'http://spam.example'})
        self.assertRedirects(r, '/success/', fetch_redirect_response=False)
        self.assertEqual(mail.outbox, [])
        call.assert_not_called()          # no outbound call spent on a bot

    def test_too_fast_sends_nothing(self):
        r = self.post(**{G.STAMP_FIELD: _stamp(0)})
        self.assertRedirects(r, '/success/', fetch_redirect_response=False)
        self.assertEqual(mail.outbox, [])

    def test_a_low_score_keeps_the_message_and_says_why(self):
        with _google(success=True, action='contact', score=0.1):
            r = self.post()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(mail.outbox, [])
        page = r.content.decode()
        self.assertIn('Do you test SOD1 in IP?', page)
        self.assertIn('onlygoodantibodies@gmail.com', page)
        self.assertIn('role="alert"', page)

    def test_no_token_or_no_stamp_asks_again_never_drops(self):
        for over in ({'g-recaptcha-response': ''}, {G.STAMP_FIELD: ''},
                     {G.STAMP_FIELD: 'forged'}):
            r = self.post(**over)
            self.assertEqual(r.status_code, 200, over)
            self.assertIn('Do you test SOD1 in IP?', r.content.decode())
        self.assertEqual(mail.outbox, [])

    def test_a_token_for_another_action_is_refused(self):
        with _google(success=True, action='signup', score=0.9):
            self.post()
        self.assertEqual(mail.outbox, [])

    def test_google_unreachable_lets_a_person_through(self):
        with mock.patch.object(G.urllib.request, 'urlopen', side_effect=OSError):
            self.post()
        self.assertEqual(len(mail.outbox), 1)
