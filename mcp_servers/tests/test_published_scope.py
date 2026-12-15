"""The public-data boundary: Server A must never surface anything that isn't on
the public site. These tests pin the rule end-to-end against the seeded db.

The structured tools now enforce the boundary in the ORM (portal.py's
``publication_images__isnull=False`` filter); analytics_sql stays view-scoped.

Seed split (see seed_scratch.py):
  * PUBLIC (has a publication image): SNCA (ab212184, 2642), SYT1 (NB120-1234)
  * NON-public (no figure):           MAPT (ab8069), GFAP (3670)
"""
from __future__ import annotations

import pytest

from mcp_servers.common import portal


@pytest.fixture(scope="module", autouse=True)
def _django(_seeded_pipeline_db):
    portal.setup()


# ── unpublished targets are invisible ───────────────────────────────────────

def test_unpublished_target_not_listed():
    genes = {r["gene_name"] for r in portal.list_targets()}
    assert "MAPT" not in genes and "GFAP" not in genes


@pytest.mark.parametrize("gene", ["MAPT", "GFAP"])
def test_unpublished_target_report_not_found(gene):
    assert portal.gene_detail(gene)["found"] is False


# ── unpublished antibodies are invisible on every lookup ────────────────────

@pytest.mark.parametrize("needle", ["ab8069", "3670"])
def test_unpublished_antibody_not_searchable(needle):
    rows, _ = portal.search_antibodies(needle)
    assert rows == []


@pytest.mark.parametrize("gene", ["MAPT", "GFAP"])
def test_unpublished_antibody_no_validation(gene):
    rows, _ = portal.antibody_validation(gene=gene)
    assert rows == []


def test_unpublished_not_recommended_hidden():
    # MAPT's ab is not recommended for WB, but it is non-public -> never returned,
    # even on the per-gene "explain the non-recommendation" path.
    for rung in ("limited_support", "not_supportive"):
        rows, _ = portal.antibodies_by_support("WB", rung, "MAPT")
        assert rows == []
    # the public SNCA gene still surfaces its published negative ab (2642),
    # whichever of the two negative rungs it resolves to.
    found = set()
    for rung in ("limited_support", "not_supportive"):
        rows, _ = portal.antibodies_by_support("WB", rung, "SNCA")
        found |= {r["antibody_name"] for r in rows}
    assert "2642" in found


# ── internal columns never leave the database ───────────────────────────────

# The connector carries what the LIVE SITE and PORTAL API carry, and nothing that
# exists only inside the pipeline. Per-session lab results (wb_results / ip_results
# / if_results / fc_results) are pipeline-only models; they were once surfaced as an
# `evidence` array, which both leaked internal records and let the connector show
# session rows that disagreed with the published verdict.

#: Everything ``core.api_views._serialise_antibody`` returns — the public contract.
_PUBLIC_KEYS = {"antibody_name", "gene", "gene_is_characterised",
                "gene_page_url", "created_at", "metadata", "oga_support",
                "oga_qualifiers", "oga_display", "experiments", "embed_urls"}
# `oga_support` is the result per application as a controlled value;
# `oga_display` the site's own words, sentence and colour for it, and
# `oga_qualifiers` the clause alone — all derived from the public flags, the
# published figures and the public capability axes, and every one already
# printed on a public gene page. This set is what makes adding a key a decision
# rather than an accident.
#
# The API's `recommendations`, `oga_recommendations` (and before them
# `verdicts`) are gone from the API itself since 3.0.0 (owner, 5 Dec 2026: OGA
# characterises antibodies, it does not recommend them), and
# `gene_has_recommendations` is `gene_is_characterised` — whether OGA has set
# results for the gene, which it can have with no supportive result.
#: What this connector adds on top, all derived from public fields only.
_ADDED_KEYS = {"assessment", "summary", "provenance", "reports"}
#: `antibody_validation` alone also says which applications `antibody_methods`
#: can serve — the names, never the text (`test_antibody_methods.py`).
_VALIDATION_KEYS = {"methods_available"}
#: Keys that must never reach a reply: the API removed them in 3.0.0, and a
#: model repeats the words its reply hands it.
_DROPPED_KEYS = {"recommendations", "oga_recommendations", "verdicts",
                 "gene_has_recommendations"}


def test_the_recommendation_worded_keys_are_not_passed_on():
    rows, _ = portal.antibody_validation(catalogue="2642")
    assert _DROPPED_KEYS & set(rows[0]) == set()
    assert rows[0]["oga_support"]


def test_no_pipeline_session_results_are_surfaced():
    rows, _ = portal.antibody_validation(catalogue="2642")
    ab = rows[0]
    assert "evidence" not in ab
    blob = repr(ab).lower()
    for internal in ("wb_results", "ip_results", "if_results", "fc_results",
                     "comments", "session"):
        assert internal not in blob, internal


def test_payload_carries_nothing_beyond_public_data_plus_our_layer():
    rows, _ = portal.antibody_validation(catalogue="2642")
    extra = set(rows[0]) - _PUBLIC_KEYS - _ADDED_KEYS - _VALIDATION_KEYS
    assert extra == set(), f"non-public keys surfaced: {sorted(extra)}"
    # `oga_methods` is a public key on the API and deliberately not on this
    # row: the text is `antibody_methods`'s, fetched on a yes.
    assert "oga_methods" not in rows[0]


def test_assessment_states_which_public_signals_it_rests_on():
    rows, _ = portal.antibody_validation(catalogue="2642")
    for app, a in rows[0]["assessment"].items():
        assert set(a["tested_from"]) <= {"supportive_flag", "published_figure",
                                         "gene_curated"}
        # tested must never be asserted without a public signal behind it
        assert a["tested"] is bool(a["tested_from"])


def test_cell_lines_not_surfaced():
    # Cell-line models are deliberately not exposed by the connector.
    rep = portal.gene_detail("SNCA")
    assert "cell_lines" not in rep


def test_antibody_rows_have_no_lot_number():
    rep = portal.gene_detail("SNCA")
    for ab in rep["antibodies"]:
        assert "lot_number" not in ab
        assert "lot_number" not in ab["metadata"]


# ── an UNCURATED gene must never read as "tested and failed" ─────────────────
# QPRT is public (its antibody has a published figure) but no antibody on the gene
# carries any recommendation — nobody has curated it. Deriving the verdict from the
# figure alone reported every such antibody as "tested and not recommended", i.e.
# telling users a real commercial product failed independent testing when it had
# simply never been assessed.

def test_uncurated_gene_reports_not_tested_not_failed():
    rows, _ = portal.antibody_validation(catalogue="ab171939")
    ab = rows[0]
    assert ab["gene"] == "QPRT"
    assert ab["gene_is_characterised"] is False
    for app, a in ab["assessment"].items():
        assert a["support"] == "not_tested", app
        assert a["tested"] is False
        assert a["tested_from"] == []
    assert "not recommended" not in ab["summary"].lower()


def test_curated_gene_without_a_flag_is_a_real_negative():
    rows, _ = portal.antibody_validation(catalogue="2642")     # SNCA is curated
    wb = rows[0]["assessment"]["WB"]
    assert wb["support"] in ("limited_support", "not_supportive")
    assert set(wb["tested_from"]) == {"published_figure", "gene_curated"}


def test_no_verdict_source_is_claimed_when_no_verdict_was_reached():
    # Previously emitted on not_tested entries, asserting a source for a verdict
    # that does not exist.
    for catalogue in ("2642", "ab212184", "ab171939"):
        rows, _ = portal.antibody_validation(catalogue=catalogue)
        for app, a in rows[0]["assessment"].items():
            if a["support"] == "not_tested":
                assert "verdict_source" not in a, f"{catalogue} {app}"
            else:
                assert a["verdict_source"]
