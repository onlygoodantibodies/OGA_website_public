"""The quick check: two small answers a model can fetch without being asked.

``portal`` answers about an antibody or a paper in full. ``target_report`` for
TARDBP is about 104,000 characters, which nobody should be made to pay for
because they asked where a protein is. This module answers the two questions a
model has while it is writing an answer to a biology question:

  * ``target_summary``: how have the antibodies to this protein done? Counts per
    application and result. No product, no supplier.
  * ``check_papers``: which OGA-tested antibodies are these papers recorded as
    using, for what, and what did OGA find for that use?

**The guidance is not written here.** What a result should do to an answer is
read out of the skill file (``content_pack.evidence_effect``), so this module and
the skill cannot come to say different things.

**Nothing here changes what another tool returns.** Results come from
``portal._assessment``, the same reader every other tool uses.
"""
from __future__ import annotations

import re

from core import citations, target_confusions

from . import content_pack, portal

#: The name in full, on every reply: a model once expanded the initials for itself.
SOURCE = "Only Good Antibodies (OGA)"

#: Papers one ``check_papers`` call reads. A cap on work, and on using the tool to
#: walk the table; anything past it is named in the reply.
MAX_PAPERS = 25

#: An application as a sentence opens with it.
_APP_NAMES = {
    "WB": "Western blot",
    "IP": "Immunoprecipitation",
    "IF": "Immunofluorescence (cultured cells)",
    "FC": "Flow cytometry",
    "IHC": "Immunohistochemistry (cell pellets, not tissue)",
}

#: A result as the guide labels it. The guide's label is the site's word for the
#: result, shortened for the western blot's middle one.
_LABELS = {
    "supportive": "Supportive",
    "other_bands_present": "Other bands present",
    "limited_support": "Limited support",
    "not_supportive": "Not supportive",
    "not_tested": "Not tested",
}


def _results(antibodies):
    """``{antibody pk: {application: result}}`` for a batch, in a fixed number of
    queries however many antibodies there are."""
    from core.recommendations import curated_gene_ids
    axes = portal._axes_for(antibodies)
    curated = curated_gene_ids({ab.target_id for ab in antibodies})
    out = {}
    for ab in antibodies:
        figures = {img.application_type for img in ab.publication_images.all()}
        per_app = {db: axes.get((ab.pk, db))
                   for db in portal._APP_FIELD_TO_DB.values()}
        assessed = portal._assessment(ab, figures, ab.target_id in curated, per_app)
        out[ab.pk] = {app: assessed[app]["support"] for app in portal._APPS}
    return out


def _legend(results):
    """The guide's own words for each result a reply holds, once per reply rather
    than once per row."""
    present = set(results)
    return {label: content_pack.evidence_effect(label)
            for rung, label in _LABELS.items() if rung in present}


def _gene_page(gene):
    return f"{portal._api().BASE_URL}/antibodies/{gene}/"


# ---------------------------------------------------------------------------
# target_summary
# ---------------------------------------------------------------------------

def _rungs_for(app):
    """The results one application can have, best first: the western blot's
    middle result is Other bands present, everybody else's is Limited support."""
    skip = ("limited_support" if app == "WB" and "other_bands_present"
            in portal.support_rungs() else "other_bands_present")
    return [r for r in portal.support_rungs() if r not in (skip, "not_tested")]


def _summary_sentence(app, counts, gene):
    """One application in words, naming the protein. **It opens by saying so when
    nothing is Supportive**, because a reader of four numbers has to notice a zero, and
    Other bands present is always said apart from Not supportive (owner, 30 Dec 2026)."""
    tested = counts["tested"]
    if not counts["supportive"]:
        first = f"no antibody is Supportive for {gene}, of {tested} tested"
    else:
        first = (f"{counts['supportive']} of {tested} tested "
                 f"{'is' if counts['supportive'] == 1 else 'are'} Supportive for {gene}")
    rest = [f"{counts[rung]} {'has' if counts[rung] == 1 else 'have'} {_LABELS[rung]}"
            if rung != "not_supportive" else
            f"{counts[rung]} {'is' if counts[rung] == 1 else 'are'} Not supportive"
            for rung in _rungs_for(app)[1:] if counts.get(rung)]
    return f"{_APP_NAMES[app]}: " + "; ".join([first, *rest]) + "."


def target_summary(gene):
    """Counts per application and result for one gene. No products, no suppliers:
    ``antibodies_by_support`` names antibodies when somebody asks which."""
    target, how = portal._resolve_target_how(gene)
    if target is None:
        reply = {"source": SOURCE, "found": False, "gene": gene,
                 "meaning": content_pack.no_result_means()}
        candidates = portal.AMBIGUOUS_ALIASES.get((gene or "").strip().lower())
        if how == "ambiguous_alias" and candidates:
            reply["ambiguous_name"] = list(candidates)
            reply["summary"] = (
                f"\"{gene}\" is a name shared by {' and '.join(candidates)}, so it "
                "was matched to neither. Ask again with the gene symbol.")
        else:
            reply["summary"] = f"{SOURCE} has no published results for antibodies to {gene}."
        return reply

    antibodies = list(portal._published_antibodies().filter(target=target))
    results = _results(antibodies)
    counts, sentences, untested = {}, [], []
    for app in portal._APPS:
        seen = [r[app] for r in results.values() if r[app] != "not_tested"]
        if not seen:
            untested.append(app)
            continue
        counts[app] = {"tested": len(seen),
                       **{rung: seen.count(rung) for rung in _rungs_for(app)}}
        sentences.append(_summary_sentence(app, counts[app], target.gene_name))

    reply = {
        "source": SOURCE,
        "found": True,
        "gene": target.gene_name,
        "antibodies_with_published_data": len(antibodies),
        "summary": " ".join(sentences) or (
            "OGA has published figures for this gene and no results yet."),
        "results": counts,
        "not_tested_in": untested,
        "gene_page_url": _gene_page(target.gene_name),
        "report_dois": portal._report_dois(portal._reports(target)),
    }
    if (gene or "").strip().lower() != target.gene_name.lower():
        reply["matched_on"] = gene
        if how == "alias":
            reply["matched_via_alias"] = (
                f"\"{gene}\" is on file as another name for {target.gene_name}. "
                "Short names are shared between proteins, so check this is the "
                "one meant.")
    if counts:
        reply["what_the_results_mean"] = _legend(
            rung for app in counts.values() for rung, n in app.items() if n)
    reply["about"] = (
        "These counts are for the antibodies OGA tested. Which one a paper used is a "
        "separate question.")
    return reply


# ---------------------------------------------------------------------------
# check_papers
# ---------------------------------------------------------------------------

_DOI = re.compile(r"(10\.\d{4,9}/\S+)", re.I)
_PMID = re.compile(
    r"^(?:pmid:?\s*|https?://(?:www\.)?pubmed\.ncbi\.nlm\.nih\.gov/)?(\d{4,9})/?$", re.I)
_PREPRINT = re.compile(r"^(PPR\d+)$", re.I)


def _paper_id(value):
    """``{"doi": …}`` or ``{"pmid": …}`` for one paper as a person would write
    it, or ``None`` when it is neither."""
    text = str(value or "").strip()
    doi = _DOI.search(text)
    if doi:
        return {"doi": doi.group(1).rstrip(".,;)")}
    pmid = _PMID.match(text)
    if pmid:
        return {"pmid": pmid.group(1)}
    preprint = _PREPRINT.match(text)
    return {"pmid": preprint.group(1).upper()} if preprint else None


def _names(apps):
    return " and ".join(_APP_NAMES[a].split(" (")[0].lower() for a in apps)


def _use_reading(result, app, gene):
    """One recorded use and OGA's result for it, naming the protein and the use: a
    result is about those two and nothing else (owner, 30 Dec 2026). What the result
    means is in the reply's legend, once."""
    return (f"Not tested for {gene} in {_names([app])}." if result == "not_tested"
            else f"{_LABELS[result]} for {gene} in {_names([app])}.")


def _no_application(results, gene):
    """An antibody whose use in the paper nobody recorded.

    Paper 1's rule (owner, 30 Dec 2026): it counts as Not supportive only if it
    was Not supportive in every application OGA tested. Anything else, Other
    bands present and Limited support included, leaves the answer open until
    somebody reads what the paper did with it.
    """
    opening = "The table does not record what this paper used the antibody for"
    tested = {a: r for a, r in results.items() if r != "not_tested"}
    if tested and set(tested.values()) == {"not_supportive"}:
        return {"counts_as": "not_supportive", "reading": (
            f"{opening}. It was Not supportive for {gene} in every use OGA tested "
            f"({', '.join(tested)}), so it counts as Not supportive.")}
    return {"counts_as": "unknown", "reading": (
        f"{opening}, so no single result applies.")}


def _other_uses(results, said, gene):
    """OGA's results in the uses the table does not record for this paper, in one line.

    Without it the reply showed only the recorded uses, and a model read the gap as
    "OGA has no result" for a use OGA had tested (owner, 30 Dec 2026).
    """
    other = [f"{_APP_NAMES[a][0].lower()}{_APP_NAMES[a][1:]}: {_LABELS[r]}"
             for a, r in results.items() if r != "not_tested" and a not in said]
    return other and (
        "The table doesn't record these uses for this paper, but OGA also has results "
        f"for {gene} in {'; '.join(other)}.")


def _antibody_entry(ab, results, record):
    """One antibody one paper is recorded as using, with OGA's result for that use."""
    gene = ab.target.gene_name
    entry = {
        "antibody": ab.catalogue_number,
        "supplier": (ab.company.display_name or ab.company.name)
        if ab.company else None,
        "rrid": ab.rrid,
        "gene": gene,
        "gene_page_url": _gene_page(gene),
    }
    used = [a for a in portal._PAPER_APPS if a in record["applications"]]
    terms = record["untested_terms"]
    if used:
        entry["used_for"] = used
        entry["oga_results"] = {a: results[a] for a in used}
        entry["reading"] = " ".join(_use_reading(results[a], a, gene) for a in used)
    if terms:
        # Named, never scored: tissue staining, ChIP and the rest are different
        # experiments from anything OGA ran.
        entry["used_for_without_an_oga_result"] = terms
        entry["reading"] = " ".join(filter(None, (
            entry.get("reading"),
            f"Recorded for {', '.join(terms)}, which OGA has no result for.")))
    if record["ambiguous"] and "IF" not in used:
        entry["immunofluorescence_type_not_recorded"] = {
            "oga_result_in_cultured_cells": results["IF"]}
        entry["reading"] = " ".join(filter(None, (
            entry.get("reading"),
            "Recorded for immunofluorescence without saying whether in cells or "
            "tissue. OGA's result is for cultured cells.")))
    elif not (used or terms):
        entry["used_for"] = None
        entry["application_recorded"] = False
        entry["oga_results"] = {a: r for a, r in results.items() if r != "not_tested"}
        entry.update(_no_application(results, gene))
        return entry
    also = _other_uses(results, {*used, *(("IF",) if record["ambiguous"] else ())}, gene)
    if also:
        entry["oga_results_in_other_uses"] = also
    return entry


def _reviewed(paper, doi, pmid):
    """``(concerns, right)``: what published reviews say of one paper's use of an
    antibody that shares a name with a different protein.

    **A use recorded as correct is reported apart and says one thing**, that the
    antibody was used for the protein it is sold to detect (owner, 30 Dec 2026). That
    is about which protein, not how well it works, so the antibody is untested unless
    OGA has a result, and the reply neither clears it nor casts doubt on it.
    """
    concerns, right = [], []
    for record in target_confusions.for_paper(doi, pmid=pmid):
        notice = record["notice"]
        declared, meant = notice["declared_target"], notice["mistaken_for"]
        antibody = record["identifier"]
        entry = {
            "paper": paper, "antibody": antibody, "supplier": record.get("supplier"),
            "antibody_is_to": f"{declared['gene']} ({declared['protein']})",
            "documented_in": target_confusions.source_sentence(notice),
            "link": notice["source"]["url"],
        }
        if record["verdict"] == target_confusions.AS_DECLARED:
            tested = portal._published_antibodies().filter(
                catalogue_number__iexact=antibody).exists()
            right.append({**entry, "oga_has_a_result": tested, "reading": (
                f"A published review recorded this paper as using {antibody} for "
                f"{declared['protein']} ({declared['gene']}), the protein it is sold to "
                "detect. This says nothing about how well it works.")})
        elif record["verdict"] == target_confusions.MISTAKEN:
            concerns.append({**entry, "review_says": "wrong_protein", "reading": (
                f"A published review recorded this paper as using {antibody}, an "
                f"antibody to {declared['protein']}, as if it detected "
                f"{meant['protein']}. {notice['short']} "
                + content_pack.wrong_protein_point("mistaken"))})
        else:
            concerns.append({**entry, "review_says": "could_not_check", "reading": (
                f"{antibody} is an antibody to {declared['protein']} "
                f"({declared['gene']}). A published review lists this paper and could "
                "not check how it used the antibody. "
                + content_pack.wrong_protein_point("unknown"))})
    return concerns, right


def check_papers(papers):
    """What the citation table records these papers as using, with OGA's result."""
    given, unread, seen = [], [], set()
    for value in papers or []:
        ident = _paper_id(value)
        if ident is None:
            unread.append(str(value))
            continue
        key = citations.normalise_doi(ident.get("doi")) or ident.get("pmid")
        if key not in seen:
            seen.add(key)
            given.append((str(value).strip(), ident))
    left_over = [paper for paper, _ in given[MAX_PAPERS:]]
    given = given[:MAX_PAPERS]

    wrong_protein, right_protein, found, not_covered = [], [], [], []
    available = citations.load() is not None
    for paper, ident in given:
        doi, pmid = citations.identifiers_for(**ident)
        concerns, right = _reviewed(paper, doi, pmid)
        wrong_protein += concerns
        right_protein += right
        if not available:
            continue
        status, records = citations.paper_for(**ident)
        if status == "covered":
            found.append((paper, records))
        else:
            not_covered.append(paper)

    rrids = {rrid for _, records in found for rrid in records}
    antibodies = list(portal._published_antibodies().filter(rrid__in=rrids)
                      .order_by("pk")) if rrids else []
    results = _results(antibodies)
    by_rrid = {}
    for ab in antibodies:
        by_rrid.setdefault(ab.rrid, ab)

    covered = []
    for paper, records in found:
        rows = [_antibody_entry(by_rrid[r], results[by_rrid[r].pk], records[r])
                for r in sorted(records) if r in by_rrid]
        if rows:
            covered.append({"paper": paper, "antibodies": rows})
        else:
            # In the table for an antibody the site no longer shows. Nothing can
            # be said about it, which is what not covered means to a reader.
            not_covered.append(paper)

    reply = {"source": SOURCE, "checked": len(given), "papers": covered,
             "not_covered": not_covered}
    legend = _legend(r for row in covered for ab in row["antibodies"]
                     for r in (*ab.get("oga_results", {}).values(),
                               *(k for k, label in _LABELS.items()
                                 if f": {label}" in ab.get("oga_results_in_other_uses", ""))))
    if not_covered:
        legend["Not covered"] = content_pack.evidence_effect("Not covered")
    if legend:
        reply["what_the_results_mean"] = legend
    if not available:
        reply["unavailable"] = (
            "The citation table could not be read on this server, so no paper was "
            "looked up in it. That is about the server, not the papers.")
    if left_over:
        reply["not_checked"] = left_over
        reply["not_checked_reason"] = (
            f"One call reads {MAX_PAPERS} papers. Send these again if they matter.")
    if unread:
        reply["not_understood"] = unread
        reply["not_understood_reason"] = (
            "Not a DOI or a PubMed ID, so not looked up. Give either, for example "
            "10.7554/eLife.91645 or 37995198. A PMC number is not a PubMed ID.")
    if wrong_protein:
        reply["wrong_protein_reviews"] = {
            "source": (
                "From published reviews by an outside reviewer, not from OGA's own "
                "testing. They are about which protein the antibody was made "
                "against, not how well it works. Name and link the review if you "
                "use this. The reviews do not record later corrections."),
            "papers": wrong_protein,
        }
    untested = [r for r in right_protein if not r["oga_has_a_result"]]
    if untested:
        reply["right_protein_not_tested"] = {
            "what_this_means": content_pack.evidence_effect("Right protein, not tested"),
            "papers": untested}
    if len(untested) < len(right_protein):
        reply["right_protein"] = [r for r in right_protein if r["oga_has_a_result"]]
    reply["about"] = (
        "An entry means CiteAb records the paper as using the antibody. It does not "
        "say which figure or claim rests on it, or list the antibodies OGA has not "
        "tested. " + (citations.snapshot_note() or ""))
    return reply
