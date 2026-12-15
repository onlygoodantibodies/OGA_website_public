"""The no-sign-in address (`/open/mcp`) and the rate limit in front of it.

What would be silently wrong: the address open when nobody switched it on; the
address open *without* the limit; a limit one caller can exhaust for everybody
with no total behind it; and open calls counted as signed-in reach.
"""
from __future__ import annotations

import asyncio

import httpx
import pytest

from mcp_servers.common import rate_limit, usage
from mcp_servers.common.rate_limit import RateLimit

from .test_http_transport import _serve


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _limit(per_caller=10, total=20):
    clock = Clock()
    return RateLimit(None, per_caller=per_caller, total=total, clock=clock), clock


def test_a_burst_is_allowed_and_then_refused_with_the_wait():
    limit, _ = _limit(per_caller=10)          # burst is half a minute's worth
    assert [limit.check("a") for _ in range(5)] == [0.0] * 5
    wait = limit.check("a")
    assert 5.9 < wait <= 6.0                  # 10 a minute is one every 6 s


def test_the_allowance_comes_back():
    limit, clock = _limit(per_caller=10)
    for _ in range(5):
        limit.check("a")
    assert limit.check("a") > 0
    clock.now += 6
    assert limit.check("a") == 0.0


def test_one_caller_running_out_does_not_refuse_another():
    limit, _ = _limit(per_caller=10, total=1000)
    for _ in range(6):
        limit.check("a")
    assert limit.check("b") == 0.0


def test_the_total_holds_however_many_addresses_a_caller_claims():
    """The address comes from a header, so the bound on the database cannot
    depend on it: a caller inventing a new address per request is still
    stopped by the total."""
    limit, _ = _limit(per_caller=10, total=20)
    answers = [limit.check(f"forged-{i}") for i in range(30)]
    assert answers[:10] == [0.0] * 10
    assert all(a > 0 for a in answers[10:])


def test_a_request_the_total_refuses_does_not_cost_the_caller():
    limit, clock = _limit(per_caller=10, total=2)
    limit.check("x")                           # the total's burst of one
    assert limit.check("a") > 0
    clock.now += 60
    assert [limit.check("a") for _ in range(1)] == [0.0]
    assert limit.callers["a"].tokens == pytest.approx(4.0)


def test_the_address_is_cloudflares_then_forwarded_then_the_socket():
    scope = {"headers": [(b"x-forwarded-for", b"203.0.113.9, 10.0.0.1")],
             "client": ("10.9.9.9", 1)}
    assert rate_limit.caller_of(scope) == "203.0.113.9"
    scope["headers"].append((b"cf-connecting-ip", b"198.51.100.7"))
    assert rate_limit.caller_of(scope) == "198.51.100.7"
    assert rate_limit.caller_of({"client": ("10.9.9.9", 1)}) == "10.9.9.9"


def test_a_refusal_is_a_429_that_says_how_long_and_what_else_to_do():
    async def inner(scope, receive, send):  # pragma: no cover - must not run
        raise AssertionError("a refused request reached the server")

    limit = RateLimit(inner, per_caller=2, total=100, clock=Clock())
    limit.check("testclient")                  # spend the burst of one
    client = httpx.AsyncClient(transport=httpx.ASGITransport(
        app=limit, client=("testclient", 1)), base_url="http://x")
    reply = asyncio.run(client.post("/open/mcp"))
    assert reply.status_code == 429
    assert int(reply.headers["retry-after"]) >= 1
    assert "connect-your-ai" in reply.json()["message"]


def test_an_open_call_is_reported_with_the_prefix_and_never_as_ours(monkeypatch):
    monkeypatch.setenv(usage.ENV_URL, "https://example.invalid/internal/mcp-usage/")
    monkeypatch.setenv(usage.ENV_TOKEN, "t0ken")
    monkeypatch.setattr(usage, "is_internal_caller", lambda: True)
    sent = []
    monkeypatch.setattr(usage, "report",
                        lambda tool, client="", internal=False:
                        sent.append((tool, client, internal)))
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("test")

    @mcp.tool()
    def echo(word: str) -> str:
        return word

    usage.instrument(mcp, open_route=True)
    asyncio.run(mcp._tool_manager.call_tool("echo", {"word": "hi"}))
    assert sent == [("echo", usage.OPEN_CLIENT_PREFIX, False)]


# ---- the real server -------------------------------------------------------

async def _list_tools(url):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as s:
            await s.initialize()
            return [t.name for t in (await s.list_tools()).tools]


def test_the_open_address_is_off_unless_switched_on():
    with _serve({"MCP_READONLY_TOKEN": "ro"}) as base:
        assert httpx.post(f"{base}/open/mcp").status_code == 404
        assert "open" not in httpx.get(f"{base}/healthz").json()["enabled"]


def test_switched_on_it_lists_the_tools_with_no_token_and_the_other_still_asks():
    with _serve({"MCP_READONLY_TOKEN": "ro", "MCP_OPEN_ENABLED": "1"}) as base:
        names = asyncio.run(_list_tools(f"{base}/open/mcp"))
        # `antibody_methods` too (owner, 15 Dec 2026: openly available, no
        # sign-in) — the methods are already public on every gene page.
        assert {"antibody_validation", "target_report",
                "antibody_methods"} <= set(names)
        assert httpx.post(f"{base}/readonly/mcp").status_code == 401
        assert httpx.get(f"{base}/healthz").json()["endpoints"]["open"] == "/open/mcp"


def test_the_running_server_refuses_past_the_limit():
    with _serve({"MCP_READONLY_TOKEN": "ro", "MCP_OPEN_ENABLED": "1",
                 "MCP_OPEN_PER_CALLER_PER_MIN": "4",
                 "MCP_OPEN_TOTAL_PER_MIN": "100"}) as base:
        codes = [httpx.post(f"{base}/open/mcp").status_code for _ in range(4)]
        assert codes[:2].count(429) == 0 and codes[-1] == 429
        # the signed-in address is not behind the limit
        assert httpx.post(f"{base}/readonly/mcp").status_code == 401
