"""One real paper, end to end: Prekovic et al. 2021, Nat Commun 12:4360
(PMID 34272384, PMC8285479, doi 10.1038/s41467-021-24537-3).

Recording the paper's video, an assistant using the connector on it said three
things the paper does not (owner's review, 17 Dec 2026):

  * that 12041 was used for immunofluorescence — the Methods say only
    "antibodies against GR (1:50), p57 (1:50)", with no catalogue number;
  * that the NR3C1 knockout (Supplementary Fig. 6a) was read out with 12041,
    and `scan_controls` answered `demonstrated` — the text names no antibody;
  * that D6H2L, used for ChIP, is not in the dataset — it is 12041's clone.

The uses below are the paper's, as a careful reader would send them: ONE
reagent per use, an identifier only where the paper prints one.

    12041, WB (Fig 1a)                -> supportive
    D6H2L, ChIP (Figs 4a, 5b)         -> 12041 by clone; no OGA result for ChIP
    12041, IP (RIME, Figs 5d-f)       -> not tested
    sc-126, WB (Supplementary Fig 1c) -> other bands present
    GR and p57 antibodies, IF         -> not identified in the paper

The two antibodies are added to the seeded database for this module only, and
taken out again, so no other module's counts move.
"""
from __future__ import annotations

import pytest
from django.test import override_settings

from mcp_servers.common import portal

DB = "pipeline_db"


@pytest.fixture(scope="module", autouse=True)
def _prekovic_antibodies():
    from pipeline.models import (Antibody, AntibodyOutcome, Company,
                                 PublicationImage, Target)
    # The seed's bench and author, copied off a seeded row by id: `created_by`
    # read as an object goes to the other database.
    seeded = Antibody.objects.using(DB).get(catalogue_number="ab212184")
    cst, _ = Company.resolve("Cell Signaling Technology", db=DB)
    scbt, _ = Company.resolve("Santa Cruz Biotechnology", db=DB)
    nr3c1 = Target.objects.using(DB).create(
        gene_name="NR3C1", protein_name="Glucocorticoid receptor",
        uniprot_id="P04150", aliases="GR, GCR")
    tp53 = Target.objects.using(DB).create(
        gene_name="TP53", protein_name="Cellular tumor antigen p53",
        uniprot_id="P04637", aliases="p53")
    kw = {"site_id": seeded.site_id, "created_by_id": seeded.created_by_id}
    gr = Antibody.objects.using(DB).create(
        target=nr3c1, company=cst, catalogue_number="12041", clone_id="D6H2L",
        clonality=Antibody.Clonality.RECOMBINANT, is_recombinant=True,
        wb_recommended=True, fc_recommended=True, rrid="AB_2631286",
        host_species="Rabbit", **kw)
    p53 = Antibody.objects.using(DB).create(
        target=tp53, company=scbt, catalogue_number="sc-126", clone_id="DO-1",
        clonality=Antibody.Clonality.MONOCLONAL, is_recombinant=False,
        ip_recommended=True, rrid="AB_628082", host_species="Mouse", **kw)
    for ab, apps in ((gr, ("WB", "FC")), (p53, ("WB", "IP", "ICC-IF"))):
        for app in apps:
            PublicationImage.objects.using(DB).create(
                antibody=ab, application_type=app,
                image=f"publication_images/2026/{ab.catalogue_number}_{app}.png")
    # sc-126's two middle results: the western blot detects the target and is
    # not selective (other bands present, once the three results are live), and
    # the immunofluorescence shows some selective signal (limited support).
    AntibodyOutcome.objects.using(DB).create(
        antibody=p53, application_type="WB", detects="yes", selective="no")
    AntibodyOutcome.objects.using(DB).create(
        antibody=p53, application_type="ICC-IF", selective="selective")
    yield
    for ab in (gr, p53):
        AntibodyOutcome.objects.using(DB).filter(antibody=ab).delete()
        PublicationImage.objects.using(DB).filter(antibody=ab).delete()
        ab.delete(using=DB)
    nr3c1.delete(using=DB)
    tp53.delete(using=DB)


#: The paper's uses, one reagent each.
USES = [
    {"identifier": "12041", "target": "GR", "role": "primary",
     "applications": ["WB"], "figures": ["1a"]},
    {"identifier": "D6H2L", "target": "GR", "role": "primary",
     "applications": ["ChIP"], "figures": ["4a", "5b"]},
    {"identifier": "12041", "target": "GR", "role": "primary",
     "applications": ["IP"], "figures": ["5d", "5e", "5f"]},
    {"identifier": "sc-126", "target": "p53", "role": "primary",
     "applications": ["WB"], "figures": ["S1c"]},
    # "antibodies against GR (1:50), p57 (1:50)": the paper names neither.
    {"target": "GR", "role": "primary", "applications": ["IF"],
     "figures": ["3g", "5a"]},
    {"identifier": "not stated", "target": "p57", "role": "primary",
     "applications": ["IF"], "figures": ["3g", "5a"]},
]


def _hits(reply):
    return {h["antibody_name"]: (group, h)
            for group, bucket in reply["antibody_hits"].items() for h in bucket}


def _use(hit, identifier, app):
    return next(u for u in hit["uses"]
                if u["identifier"] == identifier and app in u["applications"])


@pytest.fixture(scope="module")
def reply():
    with override_settings(OGA_WB_THREE_RESULTS=True):
        yield portal.check_manuscript(reagents=USES, paper_pmid="34272384")


def test_12041_western_blot_is_supportive(reply):
    _group, hit = _hits(reply)["12041"]
    assert _use(hit, "12041", "WB")["oga_results"] == {"WB": "supportive"}


def test_d6h2l_is_12041_by_clone_with_no_result_for_chip(reply):
    hits = _hits(reply)
    _group, hit = hits["12041"]
    use = _use(hit, "D6H2L", "ChIP")
    assert use["matched_as"] == "clone"
    # No OGA result for ChIP, said as that — not scored as IP, not dropped,
    # not called an unrecognised term.
    assert use["oga_results"] == {}
    assert use["applications_without_oga_verdict"] == ["ChIP"]
    assert "no result for chromatin work" in " ".join(use["application_notes"])
    assert "not application terms this connector recognises" not in " ".join(
        use["application_notes"])
    assert hit["matched_by_clone"]["clone_given"] == "D6H2L"
    assert "Matched by CLONE" in hit["matched_by_clone"]["note"]
    # …and it is one antibody, never a second entry or an absence.
    assert len([h for h in hits if h == "12041"]) == 1
    assert "D6H2L" not in {e["identifier"] for e in reply["not_in_dataset"]}


def test_12041_rime_ip_is_not_tested(reply):
    _group, hit = _hits(reply)["12041"]
    assert _use(hit, "12041", "IP")["oga_results"] == {"IP": "not_tested"}
    # Both uses of one identifier are kept; the second used to be dropped.
    assert len([u for u in hit["uses"] if u["identifier"] == "12041"]) == 2
    # Supportive for the blot, untested for the IP: mixed, read per use.
    assert hit["applications_in_paper"] == ["IP", "WB"]
    assert _group == "mixed_results"


def test_sc_126_western_blot_is_other_bands_present(reply):
    group, hit = _hits(reply)["sc-126"]
    assert _use(hit, "sc-126", "WB")["oga_results"] == {"WB": "other_bands_present"}
    assert group == "other_bands_present"


def test_the_gr_and_p57_stains_are_not_identified_in_the_paper(reply):
    unidentified = reply["not_identified_in_paper"]
    assert [e["target"] for e in unidentified] == ["GR", "p57"]
    for e in unidentified:
        assert e["applications"] == ["IF"]
        assert e["figures"] == ["3g", "5a"]
    # The placeholder is kept verbatim, and nowhere filed as an antibody.
    assert unidentified[1]["identifier_given"] == "not stated"
    assert not reply["not_in_dataset"], reply["not_in_dataset"]
    assert reply["counts"]["not_identified_in_paper"] == 2
    assert reply["counts"]["not_in_dataset"] == 0
    # Never borrowed from the blot: 12041 carries no IF use.
    _group, hit = _hits(reply)["12041"]
    assert all("IF" not in u["applications"] for u in hit["uses"])
    assert "Never attach a catalogue number" in reply["not_identified_note"]
    # GR is characterised, so the reader is told where to look — as context.
    assert unidentified[0]["gene"] == "NR3C1"
    assert unidentified[0]["gene_page_url"].endswith("/antibodies/NR3C1/")


def test_a_reagent_with_no_identifier_field_at_all_is_never_dropped():
    reply = portal.check_manuscript(reagents=[
        {"target": "GR", "role": "primary", "applications": ["IF"]},
        {"identifier": "", "target": "p57", "role": "primary"},
        {"identifier": "  ", "target": "p57", "role": "primary"},
        {"identifier": "N/A", "catalogue": "unknown", "role": "primary"}])
    assert len(reply["not_identified_in_paper"]) == 4
    assert reply["not_in_dataset"] == []


# ── scan_controls: demonstrated needs the paper to name the antibody ─────────

_KO_UNNAMED = {"type": "knockout", "target": "NR3C1", "figures": ["S6a"],
               "performed_in_paper": True,
               "evidence": "GR knockout was confirmed by western blot "
                           "(Supplementary Fig. 6a)."}


def test_an_unnamed_knockout_readout_is_present_unlinked_not_demonstrated():
    with override_settings(OGA_WB_THREE_RESULTS=True):
        res = portal.scan_controls(reagents=USES, controls=[_KO_UNNAMED],
                                   paper_pmid="34272384")
    row = next(r for r in res["table"] if r["antibody"] == "12041")
    assert row["control_status"] == "present_unlinked"
    assert "stated_readout" in row["controls"][0]["linkage_basis"]
    assert "does not name the antibody that read it out" in row["control_note"]
    # Both of the antibody's names reach its row: the ChIP use is D6H2L's.
    assert row["also_named_as"] == ["D6H2L"]
    # The unidentified stains get rows of their own, never demonstrated.
    gr_stain = next(r for r in res["table"]
                    if r.get("antibody_identified_in_paper") is False
                    and r["target"] == "NR3C1")
    assert gr_stain["control_status"] == "present_unlinked"
    assert res["counts"]["controls_demonstrated"] == 0


def test_the_same_knockout_is_demonstrated_where_the_paper_names_the_antibody():
    named = dict(_KO_UNNAMED, detected_with="12041")
    res = portal.scan_controls(reagents=USES, controls=[named])
    row = next(r for r in res["table"] if r["antibody"] == "12041")
    assert row["control_status"] == "demonstrated"
    # And naming it by its clone names the same antibody.
    by_clone = dict(_KO_UNNAMED, detected_with="D6H2L")
    res = portal.scan_controls(reagents=USES, controls=[by_clone])
    row = next(r for r in res["table"] if r["antibody"] == "12041")
    assert row["control_status"] == "demonstrated"


# ── clones: matched by the Europe PMC rules, never chosen between ─────────────

def test_a_clone_two_products_share_lists_both_and_chooses_neither():
    from pipeline.models import Antibody, Company, PublicationImage, Target
    other, _ = Company.resolve("Thermo Fisher Scientific", db=DB)
    nr3c1 = Target.objects.using(DB).get(gene_name="NR3C1")
    twin = Antibody.objects.using(DB).create(
        target=nr3c1, company=other, catalogue_number="MA5-99999",
        clone_id="D6H2L", clonality=Antibody.Clonality.RECOMBINANT,
        is_recombinant=True, rrid="AB_TWIN",
        site_id=Antibody.objects.using(DB).get(catalogue_number="12041").site_id,
        created_by_id=Antibody.objects.using(DB).get(catalogue_number="12041").created_by_id)
    PublicationImage.objects.using(DB).create(
        antibody=twin, application_type="WB",
        image="publication_images/2026/MA5-99999_WB.png")
    try:
        reply = portal.check_manuscript(reagents=[
            {"identifier": "D6H2L", "target": "GR", "role": "primary",
             "applications": ["ChIP"]}])
    finally:
        PublicationImage.objects.using(DB).filter(antibody=twin).delete()
        twin.delete(using=DB)
    several = reply["clone_matches_several"]
    assert len(several) == 1
    assert {c["antibody_name"] for c in several[0]["candidates"]} == {"12041", "MA5-99999"}
    assert not any(reply["antibody_hits"].values())
    assert reply["not_in_dataset"] == []
    assert "chosen NONE of them" in reply["clone_note"]


def test_a_clone_is_not_matched_onto_an_antibody_against_another_protein():
    reply = portal.check_manuscript(reagents=[
        {"identifier": "D6H2L", "target": "p53", "role": "primary"}])
    assert not any(reply["antibody_hits"].values())
    assert [e["identifier"] for e in reply["not_in_dataset"]] == ["D6H2L"]


def test_a_short_clone_is_not_distinctive_enough_to_match():
    # The Europe PMC rule: four characters, six for an all-digit clone.
    from pipeline.models import Antibody
    gr = Antibody.objects.using(DB).get(catalogue_number="12041")
    gr.clone_id = "D6H"
    gr.save(using=DB, update_fields=["clone_id"])
    try:
        reply = portal.check_manuscript(reagents=[
            {"identifier": "D6H", "role": "primary"}])
    finally:
        gr.clone_id = "D6H2L"
        gr.save(using=DB, update_fields=["clone_id"])
    assert not any(reply["antibody_hits"].values())
