"""Is a contact-form submission from a person? Three checks, cheapest first.

The form emails the inbox from the inbox's own account, so Gmail's spam filter
sees a message from itself and trusts every one — filtering has to happen
here, before the email exists (17 Dec 2026, owner: the form was mostly bots).

1. **A trap field** nobody can see. A bot fills every box; a person never sees
   this one. Filled → dropped.
2. **A timing check.** The page carries a signed time from when it was drawn;
   a submission under ``MIN_SECONDS`` after that is a script. Too fast →
   dropped.
3. **reCAPTCHA v3**, the same keys the sign-up page uses. Asked last, so the
   bots the first two catch never cost an outbound call on a four-thread site.

The answer is three-valued, and the difference is who might be reading it:

- ``BOT`` — only a script gets here (a hidden box filled, a form sent faster
  than anyone types). The view shows the ordinary thank-you page and sends
  nothing, so the script learns nothing to adapt to.
- ``ASK_AGAIN`` — a person might get here: a tab left open across a deploy has
  no signed time, a privacy blocker stops reCAPTCHA loading, a low score. The
  form is drawn again **with their message still in it** and a sentence saying
  why and offering the email address. Silently dropping one of these is a
  message somebody watched succeed and nobody received.
- ``OK`` — send it.

Google being unreachable lets the message through (as the sign-up page does):
an outage is not evidence about the visitor.
"""

import json
import logging
import time
import urllib.parse
import urllib.request

from django.conf import settings
from django.core import signing

logger = logging.getLogger(__name__)

OK, BOT, ASK_AGAIN = 'ok', 'bot', 'ask_again'

TRAP_FIELD = 'website'          # a name a bot is keen to fill
STAMP_FIELD = 'form_drawn'
MIN_SECONDS = 3
RECAPTCHA_ACTION = 'contact'
RECAPTCHA_MIN_SCORE = 0.5
RECAPTCHA_TIMEOUT = 4           # under Render's 5 s health check
_SALT = 'core.contact_guard'
_VERIFY_URL = 'https://www.google.com/recaptcha/api/siteverify'

# What the visitor is told, by reason. Each names the way round.
_EMAIL = 'onlygoodantibodies@gmail.com'
REASONS = {
    'no_stamp': ("This page was open from before an update to the site, so "
                 "we couldn't check it. Your message is still below — please "
                 "press Send again."),
    'no_token': ("The security check didn't load, which a browser privacy "
                 "blocker often causes. Your message is still below — please "
                 "allow reCAPTCHA for this page and send again, or email us "
                 f"at {_EMAIL}."),
    'low_score': ("Our security check couldn't confirm this was sent by a "
                  "person. Your message is still below — please send again, "
                  f"or email us at {_EMAIL}."),
}


def stamp():
    """The signed time the form was drawn, for the hidden ``STAMP_FIELD``."""
    return signing.dumps(int(time.time()), salt=_SALT)


def _seconds_since_drawn(value):
    try:
        drawn = signing.loads(value, salt=_SALT)
    except signing.BadSignature:
        return None
    return time.time() - drawn


def _recaptcha(token, remote_ip):
    """``True``/``False`` from Google, or ``True`` if it could not be asked."""
    secret = getattr(settings, 'RECAPTCHA_SECRET_KEY', '')
    if not secret:
        logger.warning('Contact form: RECAPTCHA_SECRET_KEY unset, reCAPTCHA not checked')
        return True
    data = urllib.parse.urlencode({'secret': secret, 'response': token,
                                   'remoteip': remote_ip}).encode()
    try:
        req = urllib.request.Request(_VERIFY_URL, data=data, method='POST')
        with urllib.request.urlopen(req, timeout=RECAPTCHA_TIMEOUT) as resp:
            result = json.loads(resp.read().decode())
    except Exception:
        logger.warning('Contact form: reCAPTCHA could not be reached; letting it through',
                       exc_info=True)
        return True
    return (result.get('success') is True
            and result.get('action') == RECAPTCHA_ACTION
            and result.get('score', 0) >= RECAPTCHA_MIN_SCORE)


def check(post, remote_ip=''):
    """``(verdict, reason)`` — reason is a ``REASONS`` key for ``ASK_AGAIN``."""
    if post.get(TRAP_FIELD, '').strip():
        return BOT, 'trap'
    age = _seconds_since_drawn(post.get(STAMP_FIELD, ''))
    if age is None:
        return ASK_AGAIN, 'no_stamp'
    if age < MIN_SECONDS:
        return BOT, 'too_fast'
    token = post.get('g-recaptcha-response', '').strip()
    if not token:
        return ASK_AGAIN, 'no_token'
    if not _recaptcha(token, remote_ip):
        return ASK_AGAIN, 'low_score'
    return OK, ''
