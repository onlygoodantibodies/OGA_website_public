"""The limit on wrong passwords: counted per visitor, and at every door.

Silent if it breaks. Miscounted, people are told "too many failed login
attempts" about somebody else's (``academy/adapter.py``). Bypassed, nothing
shows at all: Django's admin and the pipeline each had a sign-in page of their
own that took the same passwords with no limit.
"""
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase

LOGIN = '/accounts/login/'
#: The same socket for everybody, as behind Render's proxy.
PROXY = '10.0.0.1'


class SignInLimitsAreCountedPerVisitorTests(TestCase):
    databases = {'academy_db', 'pipeline_db'}

    @classmethod
    def setUpTestData(cls):
        User.objects.create_user('reader', 'reader@example.org', 'right-pw-1')

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def _sign_in(self, login, password, visitor, **extra):
        return self.client.post(
            LOGIN, {'login': login, 'password': password},
            REMOTE_ADDR=PROXY, HTTP_CF_CONNECTING_IP=visitor, **extra)

    def _exhaust(self, visitor, **extra):
        # A different name each time, so only the per-address limit can fill.
        for n in range(12):
            self._sign_in(f'nobody{n}', 'wrong', visitor, **extra)

    def test_another_visitor_can_still_sign_in(self):
        self._exhaust('203.0.113.9')
        reply = self._sign_in('reader', 'right-pw-1', '198.51.100.7')
        self.assertEqual(reply.status_code, 302)

    def test_the_visitor_who_used_the_allowance_is_refused(self):
        self._exhaust('203.0.113.9')
        reply = self._sign_in('reader', 'right-pw-1', '203.0.113.9')
        self.assertNotEqual(reply.status_code, 302)

    def test_a_forged_forwarded_address_does_not_buy_more_tries(self):
        self._exhaust('203.0.113.9')
        reply = self._sign_in('reader', 'right-pw-1', '203.0.113.9',
                              HTTP_X_FORWARDED_FOR='192.0.2.55')
        self.assertNotEqual(reply.status_code, 302)


class ThereIsOneSignInPageTests(TestCase):
    databases = {'academy_db', 'pipeline_db'}

    @classmethod
    def setUpTestData(cls):
        User.objects.create_superuser('boss', 'boss@example.org', 'right-pw-1')
        User.objects.create_user('reader', 'reader@example.org', 'right-pw-1')

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_the_other_doors_take_no_password(self):
        # The *right* password, so a door that still checks one signs us in.
        for door in ('/admin/login/', '/pipeline/login/'):
            with self.subTest(door=door):
                reply = self.client.post(
                    door, {'username': 'boss', 'password': 'right-pw-1'})
                self.assertEqual(reply.status_code, 302)
                self.assertTrue(reply['Location'].startswith(LOGIN))
                self.assertNotIn('_auth_user_id', self.client.session)

    def test_admin_is_reached_through_the_sign_in_page(self):
        page = self.client.get('/admin/', follow=True)
        self.assertEqual(page.request['PATH_INFO'], LOGIN)
        reply = self.client.post(LOGIN, {
            'login': 'boss', 'password': 'right-pw-1', 'next': '/admin/'})
        self.assertRedirects(reply, '/admin/')

    def test_an_account_that_is_not_staff_is_refused_admin(self):
        self.client.force_login(
            User.objects.get(username='reader'),
            backend='django.contrib.auth.backends.ModelBackend')
        self.assertEqual(
            self.client.get('/admin/', follow=True).status_code, 403)

    def test_five_wrong_passwords_hold_an_account_from_any_address(self):
        for n in range(5):
            self.client.post(LOGIN, {'login': 'boss', 'password': 'wrong'},
                             HTTP_CF_CONNECTING_IP=f'203.0.113.{n}')
        self.client.post(LOGIN, {'login': 'boss', 'password': 'right-pw-1'},
                         HTTP_CF_CONNECTING_IP='198.51.100.7')
        self.assertNotIn('_auth_user_id', self.client.session)


class BrowsersAreToldToStayOnHttpsTests(TestCase):
    databases = {'academy_db', 'pipeline_db'}

    def test_an_https_reply_carries_the_header_and_a_plain_one_does_not(self):
        secure = self.client.get(LOGIN, secure=True)
        self.assertEqual(secure['Strict-Transport-Security'], 'max-age=2592000')
        self.assertNotIn('Strict-Transport-Security', self.client.get(LOGIN))
