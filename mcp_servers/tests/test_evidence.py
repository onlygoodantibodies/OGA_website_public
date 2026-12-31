"""The quick check a model runs without being asked.

What would be silently wrong: Other bands present counted as Not supportive; a
paper with no recorded use written off when it should not be; a paper a reviewer
cleared handed over with a concern; a supplier or a product leaking into the
summary; and the skill, the instructions and the replies saying different things.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from core import citations, target_confusions
from mcp_servers.common import (audit, content_pack, controls_rubric, evidence,
                                portal, tutor_guidance)


@pytest.fixture(scope="module", autouse=True)
def _django(_seeded_pipeline_db):
    portal.setup()


@pytest.fixture(scope="module")
def server():
    from mcp_servers import server_a_readonly
    return server_a_readonly.build_server()


@pytest.fixture
def three_results(monkeypatch):
    """Live has the western blot's three-result scale on; the default is off."""
    from django.conf import settings
    monkeypatch.setattr(settings, "OGA_WB_THREE_RESULTS", True, raising=False)


# ── target_summary ──────────────────────────────────────────────────────────

def test_the_counts_are_the_ones_the_full_report_gives():
    for gene in ("SNCA", "SQSTM1", "SYT1"):
        full, short = portal.gene_detail(gene), evidence.target_summary(gene)
        for app in portal._APPS:
            seen = [a["assessment"][app]["support"] for a in full["antibodies"]]
            seen = [s for s in seen if s != "not_tested"]
            got = short["results"].get(app)
            if not seen:
                assert got is None and app in short["not_tested_in"]
                continue
            assert got["tested"] == len(seen)
            assert sum(n for k, n in got.items() if k != "tested") == len(seen)
            for rung in set(seen):
                assert got[rung] == seen.count(rung)


def test_it_names_no_product_and_no_supplier():
    text = json.dumps(evidence.target_summary("SQSTM1"))
    for ab in portal._published_antibodies().filter(target__gene_name="SQSTM1"):
        assert ab.catalogue_number not in text
        assert (ab.company.display_name or ab.company.name) not in text


def test_pink1_other_bands_are_said_apart_from_not_supportive(three_results):
    """The owner's case: 0 Supportive, 2 Other bands present, 11 Not supportive."""
    counts = {"tested": 13, "supportive": 0, "other_bands_present": 2,
              "not_supportive": 11}
    assert evidence._summary_sentence("WB", counts, "GENEX") == (
        "Western blot: no antibody is Supportive for GENEX, of 13 tested; 2 have Other "
        "bands present; 11 are Not supportive.")
    assert evidence._rungs_for("WB") == ["supportive", "other_bands_present",
                                         "not_supportive"]
    assert evidence._rungs_for("IP") == ["supportive", "limited_support",
                                         "not_supportive"]


def test_an_untested_gene_is_no_information_and_an_unpublished_one_stays_hidden():
    for gene in ("NOTAGENE", "MAPT"):
        reply = evidence.target_summary(gene)
        assert reply["found"] is False and "results" not in reply
        assert reply["meaning"] == (
            "Having no result is not evidence against an antibody.")


def test_a_shared_name_is_matched_to_neither_gene():
    reply = evidence.target_summary("p65")
    assert reply["found"] is False
    assert reply["ambiguous_name"] == ["RELA", "SYT1"]


# ── check_papers ────────────────────────────────────────────────────────────

def _record(applications=(), terms=(), ambiguous=False):
    return {"applications": list(applications), "untested_terms": list(terms),
            "ambiguous": ambiguous}


@pytest.fixture
def table(monkeypatch):
    """One paper per id, each recorded as using the seeded SNCA antibodies."""
    papers = {}

    def paper_for(doi=None, pmid=None, title=None, year=None):
        found = papers.get(citations.normalise_doi(doi) or pmid)
        return ("covered", found) if found else ("not_covered", None)

    monkeypatch.setattr(citations, "paper_for", paper_for)
    return papers


def _snca():
    return portal._published_antibodies().filter(
        target__gene_name="SNCA", rrid__gt="").order_by("pk").first()


def test_a_recorded_use_gets_the_result_for_that_use(table):
    ab = _snca()
    table["12345"] = {ab.rrid: _record(["WB"], ["IHC-P"])}
    reply = evidence.check_papers(["12345", "99999"])
    row = reply["papers"][0]["antibodies"][0]
    full, _ = portal.antibody_validation(rrid=ab.rrid)
    assert row["oga_results"] == {"WB": full[0]["assessment"]["WB"]["support"]}
    # Tissue is named and never scored.
    assert row["used_for_without_an_oga_result"] == ["IHC-P"]
    assert reply["not_covered"] == ["99999"]
    assert (reply["what_the_results_mean"]["Not covered"]
            == content_pack.evidence_effect("Not covered"))


@pytest.mark.parametrize("results, counts_as", [
    ({"WB": "not_supportive", "IP": "not_supportive", "IF": "not_tested"},
     "not_supportive"),
    ({"WB": "not_supportive", "IP": "supportive"}, "unknown"),
    ({"WB": "other_bands_present", "IP": "not_supportive"}, "unknown"),
    ({"WB": "not_supportive", "IP": "limited_support"}, "unknown"),
    ({"WB": "other_bands_present"}, "unknown"),
    ({"WB": "not_tested"}, "unknown"),
])
def test_no_recorded_use_counts_against_only_if_every_result_does(results, counts_as):
    assert evidence._no_application(results, "GENEX")["counts_as"] == counts_as


def test_a_paper_with_no_recorded_use_says_so(table):
    table["12345"] = {_snca().rrid: _record()}
    row = evidence.check_papers(["12345"])["papers"][0]["antibodies"][0]
    assert row["application_recorded"] is False and row["counts_as"]
    assert "does not record what this paper used the antibody for" in row["reading"]


def test_bare_immunofluorescence_is_reported_and_not_applied(table):
    table["12345"] = {_snca().rrid: _record(ambiguous=True)}
    row = evidence.check_papers(["12345"])["papers"][0]["antibodies"][0]
    assert "oga_results" not in row and "counts_as" not in row
    assert "oga_result_in_cultured_cells" in row["immunofluorescence_type_not_recorded"]


def test_a_recorded_cell_use_is_not_also_called_unrecorded(table):
    table["12345"] = {_snca().rrid: _record(["IF"], ambiguous=True)}
    row = evidence.check_papers(["12345"])["papers"][0]["antibodies"][0]
    assert set(row["oga_results"]) == {"IF"}
    assert "immunofluorescence_type_not_recorded" not in row
    assert "counts_as" not in row


def test_each_result_names_its_protein_and_its_use():
    for rung, label in evidence._LABELS.items():
        assert evidence._use_reading(rung, "IF", "GENEX") == (
            f"{label} for GENEX in immunofluorescence.")


def test_what_a_result_means_is_said_once_and_in_the_guides_words(table):
    ab = _snca()
    table["12345"] = {ab.rrid: _record(["WB"])}
    reply = evidence.check_papers(["12345"])
    legend = reply["what_the_results_mean"]
    result = reply["papers"][0]["antibodies"][0]["oga_results"]["WB"]
    label = evidence._LABELS[result]
    assert legend[label] == content_pack.evidence_effect(label)


def test_results_in_uses_the_table_does_not_record_are_said(table):
    """Left out, the gap was read as "OGA has no result" for a use OGA had tested."""
    ab = _snca()
    every = evidence._results([ab])[ab.pk]
    table["12345"] = {ab.rrid: _record(["WB"])}
    entry = evidence.check_papers(["12345"])["papers"][0]["antibodies"][0]
    line = entry.get("oga_results_in_other_uses", "")
    for app, result in every.items():
        name = evidence._APP_NAMES[app].lower()
        listed = f"{name}: {evidence._LABELS[result]}".lower() in line.lower()
        assert listed == (app != "WB" and result != "not_tested"), app
    assert set(entry["oga_results"]) == {"WB"}        # never scored for this paper


def test_the_other_uses_line_in_words():
    results = {"WB": "supportive", "IP": "not_tested", "IF": "supportive",
               "FC": "not_supportive", "IHC": "not_tested"}
    assert evidence._other_uses(results, {"WB"}, "GENEX") == (
        "The table doesn't record these uses for this paper, but OGA also has results "
        "for GENEX in immunofluorescence (cultured cells): Supportive; flow cytometry: "
        "Not supportive.")
    assert not evidence._other_uses(results, {"WB", "IF", "FC"}, "GENEX")


def test_nothing_sent_is_dropped_in_silence(table):
    sent = [str(n) for n in range(10000, 10000 + evidence.MAX_PAPERS + 2)]
    reply = evidence.check_papers(sent + ["PMC10666931", "Smith 2019", sent[0]])
    assert reply["checked"] == evidence.MAX_PAPERS
    assert reply["not_checked"] == sent[evidence.MAX_PAPERS:]
    assert reply["not_understood"] == ["PMC10666931", "Smith 2019"]


@pytest.mark.parametrize("written, read", [
    ("37995198", {"pmid": "37995198"}), (37995198, {"pmid": "37995198"}),
    ("PMID: 37995198", {"pmid": "37995198"}),
    ("https://pubmed.ncbi.nlm.nih.gov/37995198/", {"pmid": "37995198"}),
    ("https://doi.org/10.7554/eLife.91645", {"doi": "10.7554/eLife.91645"}),
    ("PPR383438", {"pmid": "PPR383438"}), ("PMC10666931", None), ("", None),
])
def test_an_id_is_read_the_way_people_write_it(written, read):
    assert evidence._paper_id(written) == read


def test_either_id_reaches_the_other():
    data = citations.load()
    doi, slot = next(iter(data["by_doi"].items()))
    pmid = next(p for p, s in data["by_pmid"].items() if s == slot)
    assert citations.identifiers_for(doi=doi) == (doi, pmid)
    assert citations.identifiers_for(pmid=pmid) == (doi, pmid)
    assert citations.identifiers_for(pmid="1") == (None, "1")


# ── the wrong-protein reviews ───────────────────────────────────────────────

def _listed(verdict):
    for notice in target_confusions.load():
        for key, products in notice["papers"].items():
            if set(products.values()) == {verdict} and key.startswith("10."):
                return key
    raise AssertionError(f"no paper is listed only as {verdict}")


def test_a_paper_recorded_as_mistaken_is_flagged_apart_from_oga_results():
    paper = _listed(target_confusions.MISTAKEN)
    reply = evidence.check_papers([paper])
    block = reply["wrong_protein_reviews"]
    entry = block["papers"][0]
    assert entry["paper"] == paper and entry["review_says"] == "wrong_protein"
    assert entry["link"].startswith("https://")
    assert "strong reason to set that one result aside" in entry["reading"]
    assert "not from OGA" in block["source"]
    # Never a performance result.
    assert "supportive" not in json.dumps(block).lower()


def test_a_right_protein_paper_is_neither_cleared_nor_doubted():
    """The review says which protein the antibody is to, not how well it works."""
    reply = evidence.check_papers([_listed(target_confusions.AS_DECLARED)])
    assert "wrong_protein_reviews" not in reply
    entry = reply["right_protein_not_tested"]["papers"][0]
    assert "the protein it is sold to detect" in entry["reading"]
    assert "says nothing about how well it works" in entry["reading"]
    for word in ("concern", "correct", "wrong", "mistaken", "may have"):
        assert word not in entry["reading"].lower()


def test_an_unread_paper_is_not_called_wrong():
    reply = evidence.check_papers([_listed(target_confusions.NOT_CHECKED)])
    entry = reply["wrong_protein_reviews"]["papers"][0]
    assert entry["review_says"] == "could_not_check"
    assert "say only which protein the antibody is to" in entry["reading"]
    assert "as if it detected" not in entry["reading"]


def test_an_unlisted_paper_carries_neither():
    reply = evidence.check_papers(["10.9999/not-a-real-paper"])
    assert not {"wrong_protein_reviews", "right_protein_not_tested",
                "right_protein"} & set(reply)


def test_the_older_tools_say_the_same_about_a_wrong_protein():
    from mcp_servers.common import confusions
    for state, point in (("documented_as_mistaken", "mistaken"),
                         ("documented_not_checked", "unknown"),
                         ("not_on_the_list", "unknown"),
                         ("no_paper_identifier", "unknown")):
        assert content_pack.wrong_protein_point(point) in confusions._PAPER_NOTES[state]


def test_search_gives_the_same_wrong_protein_notice_as_validation(server):
    def ask(tool, **args):
        return json.loads(asyncio.run(server.call_tool(tool, args))[0].text)
    notices = 0
    for notice in target_confusions.load():
        for product in notice["antibodies"]:
            found = ask("search_antibodies", text=product["identifier"])
            checked = ask("antibody_validation", catalogue=product["identifier"])
            assert found.get("target_confusion") == checked.get("target_confusion")
            assert found.get("message") == (checked["message"] if found.get(
                "target_confusion") else None)
            notices += "target_confusion" in found
    assert notices          # …and the two agreed about something
    # An ordinary search is the reply it always was.
    assert set(ask("search_antibodies", text="SNCA")) == {"antibodies", "count",
                                                         "truncated"}


# ── what the guidance may not contain ───────────────────────────────────────

def test_nothing_prompts_for_missing_controls(server):
    """The guide weighs evidence by one principle (owner, 30 Dec 2026). A prompt to
    look for missing controls lowered confidence where OGA had no result at all."""
    tools = {t.name: t.description for t in asyncio.run(server.list_tools())}
    for text in (content_pack.evidence_guide().split("## Background")[0],
                 content_pack.evidence_rule(), tools["target_summary"],
                 tools["check_papers"], tools["antibody_evidence_guide"]):
        assert "control in the paper" not in text and "knockdown" not in text


def test_no_real_product_or_gene_is_used_as_an_example(server):
    """The owner tests on questions this repo has not seen (30 Dec 2026), so
    nothing the AI reads may hold an answer. These are the examples taken out."""
    text = " ".join([server._mcp_server.instructions, content_pack.evidence_guide(),
                     content_pack.reading_guidance() or "", portal._MAN_NOTE,
                     portal._CONTROLS_NOTE, controls_rubric.CONTROLS_RUBRIC]
                    + [t.description for t in asyncio.run(server.list_tools())])
    for name in ("AV35098", "2039791", "D6H2L", "KCa3.1", "KCNN4", "12041",
                 "060-1-AP", "ab74140", "ab212184", "SNCA", "SDC4", "SYT1", "p65",
                 "PINK1", "western-blot-results"):
        assert name not in text, name


# ── one source for the guidance ─────────────────────────────────────────────

def test_the_rule_reaches_every_door_in_the_skills_own_words(server):
    rule = content_pack.evidence_rule()
    raw = " ".join(open(content_pack.EVIDENCE_SKILL_PATH, encoding="utf-8").read()
                   .replace("`", "").split())
    principle = rule[rule.index("Weigh evidence about"):]
    assert principle in raw and rule.removesuffix(principle).strip() in raw
    tools = {t.name: t.description for t in asyncio.run(server.list_tools())}
    for name in ("target_summary", "check_papers"):
        assert rule in tools[name]
        assert "WITHOUT BEING ASKED" in tools[name]
        assert "Only Good Antibodies (OGA)" in tools[name]
    out = asyncio.run(server.call_tool("antibody_evidence_guide", {}))
    assert json.loads(out[0].text)["text"] == content_pack.evidence_guide()


def test_the_rule_survives_a_client_that_cuts_the_instructions_short():
    text = tutor_guidance.DATA_ONLY_INSTRUCTIONS
    assert content_pack.evidence_rule() in text[:2048]
    # The full scans still wait for the user, inside what Claude Code keeps.
    assert "never scan unasked" in text[:4096]


def test_every_result_has_its_line_in_the_guide():
    for label in (*evidence._LABELS.values(), "Not covered", "Wrong protein",
                  "Right protein, not tested"):
        assert content_pack.evidence_effect(label)
    assert "may still be usable" in content_pack.evidence_effect("Other bands present")


def test_claude_code_loads_the_file_the_server_serves():
    import os
    link = os.path.join(portal.__file__, "..", "..", "..", ".claude", "skills",
                        "antibody-evidence", "SKILL.md")
    link = os.path.normpath(link)
    if not os.path.exists(os.path.dirname(os.path.dirname(link))):
        pytest.skip("the public copy ships no .claude folder")
    assert os.path.realpath(link) == os.path.realpath(content_pack.EVIDENCE_SKILL_PATH)


# ── what is kept ────────────────────────────────────────────────────────────

def test_the_log_says_a_tool_was_called_and_never_what_about(server, monkeypatch):
    kept = []
    monkeypatch.setattr(audit, "record", lambda *a, **k: kept.append((a, k)))
    asyncio.run(server.call_tool("target_summary", {"gene": "SNCA"}))
    asyncio.run(server.call_tool("check_papers", {"papers": ["37995198"]}))
    asyncio.run(server.call_tool("antibody_validation", {"gene": "SNCA"}))
    asyncio.run(server.call_tool("search_antibodies", {"text": "SNCA"}))
    assert [a[1] for a, _ in kept] == ["target_summary", "check_papers",
                                       "antibody_validation", "search_antibodies"]
    assert "SNCA" not in repr(kept) and "37995198" not in repr(kept)
