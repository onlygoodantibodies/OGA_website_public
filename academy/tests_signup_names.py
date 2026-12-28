"""Signing up to the Academy must not hand anybody pipeline access.

Silent if it breaks: the sign-up works, the pipeline opens, and the person
whose name was taken has no login to notice with. See ``academy/adapter.py``.
"""
from django.contrib.auth.models import User
from django.test import TestCase

from pipeline.models import Member, Site

PASSWORD = 'Zq9-long-pass'


class APipelineNameCannotBeSignedUpForTests(TestCase):
    databases = {'academy_db', 'pipeline_db'}

    @classmethod
    def setUpTestData(cls):
        site = Site.objects.using('pipeline_db').create(name='X', short_code='X')
        holder = User.objects.db_manager('pipeline_db').create_user('access_jo_bloggs')
        Member.objects.using('pipeline_db').create(
            user_id=holder.pk, site_id=site.pk, is_active=True)

    def _sign_up(self, url, username):
        return self.client.post(url, {
            'username': username, 'email': 'new@example.org',
            'password1': PASSWORD, 'password2': PASSWORD,
            'first_name': 'New', 'last_name': 'Person',
            'privacy_consent': 'on', 'g-recaptcha-response': 'x'})

    def test_a_members_name_is_refused_at_both_doors_in_any_case(self):
        for url in ('/academy/signup/', '/accounts/signup/'):
            for name in ('access_jo_bloggs', 'Access_Jo_Bloggs'):
                with self.subTest(url=url, name=name):
                    reply = self._sign_up(url, name)
                    self.assertContains(reply, 'username already exists')
                    self.assertNotIn('_auth_user_id', self.client.session)
        self.assertFalse(User.objects.using('academy_db').exists())

    def test_anybody_else_signs_up_and_the_pipeline_still_refuses_them(self):
        self.assertEqual(self._sign_up('/academy/signup/', 'newperson').status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)
        self.assertEqual(self.client.get('/pipeline/start/').status_code, 403)
