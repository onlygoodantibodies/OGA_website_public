"""Our own scripts, recognised by the name they give themselves.

The impact page keeps our own use out of its headline figures and prints it
apart. For a keyed API request the key says whose it was
(``APIConsumer.is_internal``), and for a signed-in MCP call the connector
matches the OAuth subject (``MCP_INTERNAL_SUBJECTS``). **A keyless API request
and a call through the MCP's no-sign-in address carry neither**, so the owner's
own paper work — the ``paper1-check`` script against the API, the
``OGA-benchmark-paper1`` client against the connector (owner, 21 Dec 2026) —
was counted as somebody else's reach: 50 keyless feed requests on 16 Dec 2026,
and 111 no-sign-in calls the same day.

The name is the only thing those requests say about themselves, so the name is
what this reads. **It is a label, not a credential**: anybody can send it, and
nothing is allowed or refused on it — same footing as the portal's
``X-OGA-Client`` header (``core/api_usage.py::PORTAL_HEADER``). A stranger who
chose one of these names would be filed as ours, which under-reports reach;
that is the direction this project prefers to err in for its own traffic only
when the owner has named the script, which is why the list is explicit.

Matched on the **product token** — the part before the first ``/`` or space —
case-folded, so ``paper1-check``, ``paper1-check/0.2`` and
``Paper1-Check (benchmark)`` are one script. A new script of ours is one more
entry here.
"""
from __future__ import annotations

import re

#: Script names that are ours. Product tokens, compared case-insensitively.
OUR_SCRIPTS = (
    'paper1-check',          # API, keyless — owner's paper benchmark
    'OGA-benchmark-paper1',  # MCP, no-sign-in — the same work
)

_OURS = {name.casefold() for name in OUR_SCRIPTS}

#: What the MCP connector puts in front of a no-sign-in caller's client name
#: (``core/mcp_usage.py::OPEN_CLIENT_PREFIX``). Spelled here rather than
#: imported, because ``core/mcp_usage.py`` imports this module.
_OPEN_CLIENT_PREFIX = 'no-sign-in/'


def product_token(name) -> str:
    """``paper1-check/0.2 (x)`` → ``paper1-check``; blank for nothing."""
    text = (name or '').strip()
    if text.startswith(_OPEN_CLIENT_PREFIX):
        text = text[len(_OPEN_CLIENT_PREFIX):]
    return re.split(r'[/\s]', text, maxsplit=1)[0] if text else ''


def is_ours(name) -> bool:
    """Is this user agent, or MCP client name, one of our own scripts?"""
    return product_token(name).casefold() in _OURS


def request_is_ours(request) -> bool:
    """``is_ours`` of an HTTP request's ``User-Agent``."""
    return is_ours(request.headers.get('User-Agent', ''))
