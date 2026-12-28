"""How django-allauth asks this site a question it cannot answer for itself."""
from allauth.account.adapter import DefaultAccountAdapter
from django.contrib.auth.models import User

from core.api_throttle import client_ip


class AccountAdapter(DefaultAccountAdapter):
    """Who a visitor is, and which usernames a stranger may take.

    **The visitor** is what allauth's sign-in limits are counted against.

    allauth stopped trusting ``X-Forwarded-For`` in 65.14.2 and falls back to
    the socket's peer, which on Render is Render's own proxy — one address for
    every visitor. Its failed-sign-in limit is ten a minute per address, so
    ten wrong passwords from anybody would have refused everybody. The version
    before trusted the *first* ``X-Forwarded-For`` entry, which the caller
    writes, so the per-address limits could be walked round.

    ``client_ip`` reads ``CF-Connecting-IP`` first, which Cloudflare sets and a
    caller cannot. Not ``ALLAUTH_TRUSTED_CLIENT_IP_HEADER``: that refuses the
    request outright when the header is missing, which is every local checkout.
    """

    def get_client_ip(self, request):
        return client_ip(request)

    def clean_username(self, username, shallow=False):
        """Refuse a name the pipeline holds, whether or not it has a login.

        Pipeline access is matched to a login by username
        (``pipeline/decorators.py``) and anyone may sign up to the Academy, so
        taking such a name was taking that person's access. The Access import
        left members with no login at all, whose names nothing else reserved.
        A real member's login is made on the people board, which never asks
        this. ``shallow`` is ignored: it is how allauth *generates* a name, and
        a generated one must not be a member's either.
        """
        username = super().clean_username(username, shallow=shallow)
        if User.objects.using('pipeline_db').filter(
                username__iexact=username).exists():
            raise self.validation_error('username_taken')
        return username
