"""`antibody_methods` — the published methods, and only those.

What would be *silently* wrong, and nothing else: methods served for an
unpublished gene, beside a result that is not Supportive, without the report
they came from, or with the lab's own provenance columns attached; an outage
reported as "no methods"; and `antibody_validation` carrying the text it is
only supposed to point at. The seed (`seed_scratch.py`, "Published methods")
puts each of those states within reach.
"""
from __future__ import annotations

import pytest

from mcp_servers.common import portal

_PAYLOAD_KEYS = {"text", "amount", "amount_basis", "source", "conditions"}


@pytest.fixture(scope="module", autouse=True)
def _django(_seeded_pipeline_db):
    portal.setup()


def _one(**kw):
    reply = portal.antibody_methods(**kw)
    assert reply["in_dataset"] is True
    assert reply["count"] == 1
    return reply["antibodies"][0]


# ── served: the API's record, with its citation ─────────────────────────────

def test_supportive_methods_are_the_apis_record():
    """Same writer, same fields, same values as the API's `oga_methods`."""
    from core.api_views import _serialise_antibody, _target_has_recommendations
    from pipeline.public import published_antibodies

    ab = _one(catalogue="ab212184")
    assert set(ab["methods"]) == {"WB", "IP"}
    for payload in ab["methods"].values():
        assert set(payload) == _PAYLOAD_KEYS

    row = published_antibodies().get(catalogue_number="ab212184")
    api = _serialise_antibody(row, _target_has_recommendations(row.target),
                              include_results=True)["oga_methods"]
    assert ab["methods"]["WB"] == api["WB"]
    assert ab["methods"]["IP"] == api["IP"]


def test_the_report_doi_is_always_cited():
    ab = _one(catalogue="ab212184")
    wb = ab["methods"]["WB"]
    assert wb["source"]
    assert f"\nMethod as published in {wb['source']}.\n" in wb["text"]
    # ...and then the two resources, by RRID (core/citing.py).
    assert wb["text"].rstrip().endswith(
        "data from the Only Good Antibodies Project (RRID:SCR_029103).")
    assert "YCharOS (RRID:SCR_021331)" in wb["text"]
    assert wb["amount"] == "1/1000" and wb["amount_basis"] == "report_named"
    assert ab["report_dois"]


def test_one_application_when_asked_everyday_names_accepted():
    ab = _one(catalogue="ab212184", application="western blot")
    assert set(ab["methods"]) == {"WB"}
    assert portal.antibody_methods(catalogue="ab212184",
                                   application="westen")["error"].startswith(
        "Unknown application")


def test_nothing_is_invented_where_the_report_is_silent():
    """The WB record states no imaging system or exposure: no clause, no gap."""
    text = _one(catalogue="ab212184", application="WB")["methods"]["WB"]["text"]
    for absent in ("exposure", "iBright", "imaging", "[", "not recorded"):
        assert absent not in text, absent


def test_the_labs_provenance_columns_never_leave():
    assert "INTERNAL" not in repr(portal.antibody_methods(catalogue="ab212184"))


# ── not served, and said plainly ───────────────────────────────────────────

@pytest.mark.parametrize("catalogue", ["2642", "ab27766"])
def test_no_methods_beside_a_result_that_is_not_supportive(catalogue):
    """The WB record holds a value for both; neither result is Supportive."""
    ab = _one(catalogue=catalogue, application="WB")
    assert ab["methods"] == {}
    assert "Supportive" in ab["not_served"]["WB"]
    assert ab["methods_status"] == "none"


def test_supportive_with_no_record_says_so():
    ab = _one(catalogue="ab212184", application="IF")
    assert ab["methods"] == {}
    assert "no methods record" in ab["not_served"]["IF"]


def test_never_served_without_a_doi_to_cite():
    """SYT1 has a record and a Supportive IF result but no report DOI."""
    ab = _one(catalogue="NB120-1234")
    assert ab["methods"] == {}
    assert "no report DOI" in ab["not_served"]["IF"]


def test_no_record_at_all_is_a_plain_sentence():
    ab = _one(catalogue="ab171939")        # QPRT: public, uncurated, no record
    assert ab["methods"] == {} and "not_served" not in ab
    assert ab["message"].startswith("No published methods")


# ── nothing unreleased is reachable ────────────────────────────────────────

def test_an_unpublished_genes_record_is_unreachable():
    reply = portal.antibody_methods(catalogue="ab8069")      # MAPT, no figure
    assert reply["in_dataset"] is False and reply["antibodies"] == []
    assert "PVDF" not in repr(reply)


def test_an_outage_is_not_reported_as_no_methods(monkeypatch):
    from pipeline.services import methods_text
    monkeypatch.setattr(methods_text, "available", lambda: False)
    ab = _one(catalogue="ab212184")
    assert ab["methods_status"] == "unavailable" and "methods" not in ab
    assert "do not tell the person there are none" in ab["message"]
    rows, _ = portal.antibody_validation(catalogue="ab212184")
    assert rows[0]["methods_available"] is None


# ── antibody_validation points, it does not carry ──────────────────────────

def test_validation_lists_what_can_be_fetched_and_not_the_text():
    rows, _ = portal.antibody_validation(catalogue="ab212184")
    assert rows[0]["methods_available"] == ["WB", "IP"]
    assert "oga_methods" not in rows[0]
    assert "Method as published" not in repr(rows[0])
    for catalogue in ("2642", "NB120-1234", "ab171939"):
        rows, _ = portal.antibody_validation(catalogue=catalogue)
        assert rows[0]["methods_available"] == [], catalogue


def test_the_offer_is_in_the_descriptions_and_the_instructions():
    import asyncio

    from mcp_servers.common.tutor_guidance import DATA_ONLY_INSTRUCTIONS
    from mcp_servers.server_a_readonly import build_server

    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    assert "antibody_methods" in tools
    assert "ONLY WHEN THE PERSON HAS SAID YES" in tools["antibody_methods"].description
    assert "ONE short line" in tools["antibody_validation"].description
    assert "methods_available" in DATA_ONLY_INSTRUCTIONS
    assert tools["antibody_methods"].annotations.readOnlyHint is True
