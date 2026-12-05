"""The rate limit in front of the connector's no-sign-in address.

The signed-in address needs none: an account is what keeps a crawler off it.
The open address (``/open/mcp``, 5 Dec 2026) has no account to ask for, and two
things make an unlimited one dangerous rather than merely busy:

* this service is on Render's own hostname, so neither our Cloudflare cache nor
  its crawl throttle is in front of it; and
* every tool reads the same pipeline database as the website, whose tenth of a
  CPU is what crawlers exhausted on 26 Sep, 3 Oct and 8 Oct 2026.

So there are **two limits and the second is the one that matters**. The
per-caller limit keeps one busy client from using the whole allowance. The
total limit bounds what every anonymous caller together can ask of the
database, and it holds whatever a caller claims its address to be — the address
is read from a header, and a header can be forged.

Both are token buckets: an allowance that refills steadily and can be spent in
a burst, because a model reading one paper makes a couple of dozen calls in a
few seconds and then none for an hour.

A refused request is answered **429 with ``Retry-After``** and a sentence
saying what to do, never queued: a queue would hold this service's workers the
way the uncached UniProt lookup held the website's four threads.

In memory, per process. The service runs on one instance; on two, each would
allow the full amount, which doubles the bound and does not remove it.
"""
from __future__ import annotations

import json
import math
import os
import time

#: Requests a minute, and the env vars that override them. The total is set
#: against the database, not against demand: raise it only after reading the
#: pipeline database's own CPU on Render.
ENV_PER_CALLER = "MCP_OPEN_PER_CALLER_PER_MIN"
ENV_TOTAL = "MCP_OPEN_TOTAL_PER_MIN"
DEFAULT_PER_CALLER = 60
DEFAULT_TOTAL = 120

#: How much of a minute's allowance may be spent at once.
BURST_FRACTION = 0.5

#: Callers remembered at once. Past this the oldest are forgotten, which gives
#: a forgotten caller a fresh allowance and costs the total limit nothing.
MAX_CALLERS = 5000

MESSAGE = ("The OGA connector's no-sign-in address is rate limited. Wait {wait} "
           "second{s} and try again. For regular use, connect with a free "
           "account at https://onlygoodantibodies.co.uk/connect-your-ai/ , "
           "which is not limited this way.")


def _per_minute(env: str, default: int) -> int:
    try:
        value = int((os.environ.get(env) or "").strip() or default)
    except ValueError:
        return default
    return value if value > 0 else default


class Bucket:
    """One allowance: ``per_minute`` requests, at most ``burst`` at once."""

    __slots__ = ("rate", "burst", "tokens", "stamp")

    def __init__(self, per_minute: int, now: float):
        self.rate = per_minute / 60.0
        self.burst = max(1.0, per_minute * BURST_FRACTION)
        self.tokens = self.burst
        self.stamp = now

    def _refill(self, now: float) -> None:
        self.tokens = min(self.burst, self.tokens + (now - self.stamp) * self.rate)
        self.stamp = now

    def wait(self, now: float) -> float:
        """Seconds until one request is allowed; 0 when one is allowed now."""
        self._refill(now)
        return 0.0 if self.tokens >= 1.0 else (1.0 - self.tokens) / self.rate

    def spend(self) -> None:
        self.tokens -= 1.0


def caller_of(scope) -> str:
    """The address a request says it came from.

    Render's edge sets ``cf-connecting-ip``; the first ``x-forwarded-for`` entry
    is the fallback and the socket's peer the last resort. All three can be
    wrong or forged, which is why the total limit does not depend on this.
    """
    headers = {k.lower(): v for k, v in (scope.get("headers") or [])}
    for name in (b"cf-connecting-ip", b"x-forwarded-for"):
        raw = headers.get(name, b"").decode("latin-1").split(",")[0].strip()
        if raw:
            return raw[:64]
    client = scope.get("client") or ("",)
    return str(client[0] or "unknown")


class RateLimit:
    """ASGI wrapper: allow a request only if the caller *and* the total have room.

    Asks both before spending either, so a request the total refuses does not
    also cost the caller its own allowance.
    """

    def __init__(self, app, per_caller=None, total=None, clock=time.monotonic):
        self.app = app
        self.clock = clock
        self.per_caller = per_caller or _per_minute(ENV_PER_CALLER, DEFAULT_PER_CALLER)
        self.total_per_minute = total or _per_minute(ENV_TOTAL, DEFAULT_TOTAL)
        self.total = Bucket(self.total_per_minute, clock())
        self.callers: dict = {}

    def _caller(self, key: str, now: float) -> Bucket:
        bucket = self.callers.get(key)
        if bucket is None:
            if len(self.callers) >= MAX_CALLERS:
                for old in sorted(self.callers, key=lambda k: self.callers[k].stamp
                                  )[:MAX_CALLERS // 10]:
                    del self.callers[old]
            bucket = self.callers[key] = Bucket(self.per_caller, now)
        return bucket

    def check(self, key: str) -> float:
        """0 and the request is counted, or the seconds to wait and it is not."""
        now = self.clock()
        mine = self._caller(key, now)
        wait = max(mine.wait(now), self.total.wait(now))
        if wait:
            return wait
        mine.spend()
        self.total.spend()
        return 0.0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        wait = self.check(caller_of(scope))
        if not wait:
            return await self.app(scope, receive, send)
        seconds = max(1, math.ceil(wait))
        body = json.dumps({
            "error": "rate_limited",
            "message": MESSAGE.format(wait=seconds, s="" if seconds == 1 else "s"),
        }).encode()
        await send({"type": "http.response.start", "status": 429, "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"retry-after", str(seconds).encode()),
        ]})
        await send({"type": "http.response.body", "body": body})
