"""Judge outcomes — the two-axis verdict for a gene's published figures.

Set recommendations asks one question of each figure: should the field buy this
antibody. That is one bit, and the reviewers' feedback is that the bench
recorded two — *does it detect the target* and *is it selective for it* — with
the middle case (detects, not selective) carrying a third of the published WB
dataset and no way to say so.

This page is that question, in the shape Set recommendations already proved:
pick a gene, see its figures side by side, judge them quickly. The differences
are deliberate.

* **Clicking a figure enlarges it, it does not judge it.** With two axes there
  is no single toggle a click could mean, and selectivity is exactly the call
  nobody should be making from a 120px thumbnail — the complaint CLAUDE.md
  already records about this family of page.
* **What a session recorded is shown and cannot be typed over here.** The bench
  record wins; this page fills its blanks. ``services/outcomes.py`` is the one
  reader that reconciles the two.
* **Gaps first.** The point is the 227 published WB antibodies with nothing
  recorded, so the gene picker is ordered by how many are outstanding and the
  grid opens filtered to them.

Nothing here touches ``Antibody.wb_recommended`` — the current recommendations
stay in play until the browser extension, the MCP and the public pages are built
and approved to carry the nuance (owner, 28 Aug 2026).
"""
from __future__ import annotations

import json
import logging

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods, require_POST

from pipeline.decorators import pipeline_member_required
from pipeline.models import Antibody, PublicationImage, Target
from pipeline.services import clonality as clonality_svc
from pipeline.services import outcomes as outcome_svc
from pipeline.services import review as review_svc
from pipeline.services import targets as target_svc

logger = logging.getLogger(__name__)

DB = "pipeline_db"

#: The applications this page judges, in the order it offers them. FC joined on
#: 25 Sep 2026 with its one caveat — non-specific background, on a recommended
#: antibody — which is also why Set recommendations could retire: this page now
#: sets every recommendation there is. `services/outcomes.py` is the one reader
#: for which axes each of these answers — a column the page calls judgeable must
#: be one the reader reads, so widen both or neither. IHC joined on 26 Sep 2026,
#: judged by eye from the HAP1 pellet figure on the ICC-IF bands.
APPLICATIONS = ("WB", "ICC-IF", "IP", "FC", "IHC")
DEFAULT_APPLICATION = "WB"

#: How each is written where a person reads it. `ICC-IF` is the database's exact
#: value and must stay that in a URL or a payload; this is only the wording.
APPLICATION_LABELS = {"WB": "Western blot", "ICC-IF": "Immunofluorescence",
                      "IP": "Immunoprecipitation", "FC": "Flow cytometry",
                      "IHC": "Immunohistochemistry"}


def _application(request, body=None):
    """Which application is being judged. Unknown falls back, never 500s.

    A write says so in its **body**, a read in its query string. Reading only
    the query string was a live defect the browser test caught: the page posted
    a save with no application at all, so an immunofluorescence judgement was
    checked against the antibody's *western blot* figures, refused because there
    were none, and the card silently kept the old answer. Nothing on the screen
    named the application, so the refusal read as the click not registering.
    """
    if body is not None:
        asked = str(body.get("application") or "").strip()
        if asked in APPLICATIONS:
            return asked
    asked = (request.GET.get("app") or "").strip()
    return asked if asked in APPLICATIONS else DEFAULT_APPLICATION


@pipeline_member_required
def outcomes(request):
    """The page: gene picker, then that gene's figures with both axes."""
    application = _application(request)
    gene, note = target_svc.published_gene_request(
        request.GET.get("gene"), application=application)
    return render(request, "pipeline/outcomes.html", {
        "requested_gene": gene,
        "gene_note": note,
        "application": application,
        "applications": [{"code": a, "label": APPLICATION_LABELS[a]}
                         for a in APPLICATIONS],
    })


#: Rows per page on the history — a long table pages, and says its total.
HISTORY_PER_PAGE = 100


@pipeline_member_required
def outcome_history(request):
    """Every change to a judgement, newest first — for one gene or for all.

    The record ``JudgementChange`` keeps: who moved a recommendation or an
    axis, from what, to what, when, and through which page. A changed mind
    used to overwrite the previous one with nothing left to say it happened.
    """
    from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
    from pipeline.models import AntibodyOutcome
    from pipeline.saved_by import who
    from pipeline.services import judgement_log

    verdicts = dict(AntibodyOutcome.Verdict.choices)

    gene = (request.GET.get("gene") or "").strip()
    qs = judgement_log.for_gene(gene)
    paginator = Paginator(qs, HISTORY_PER_PAGE)
    try:
        page = paginator.page(int(request.GET.get("page", 1)))
    except (EmptyPage, PageNotAnInteger, TypeError, ValueError):
        page = paginator.page(1)
    rows = [{
        "at": c.changed_at,
        "gene": c.gene,
        "catalogue": c.catalogue_number,
        "application": APPLICATION_LABELS.get(c.application_type,
                                              c.application_type),
        "what": ("Recommendation" if c.field == "recommended" else
                 "Note" if c.field == "note" else
                 outcome_svc.AXIS_LABELS.get(c.field, c.field)),
        "old": c.old_value if c.field == "note" else
               verdicts.get(c.old_value, c.old_value),
        "new": c.new_value if c.field == "note" else
               verdicts.get(c.new_value, c.new_value),
        "queued": c.queued,
        "by": who(c.changed_by),
        "door": judgement_log.door(c.source),
    } for c in page.object_list]
    return render(request, "pipeline/outcome_history.html", {
        "gene": gene,
        "rows": rows,
        "page": page,
        "total": paginator.count,
    })


@pipeline_member_required
def outcome_genes(request):
    """Genes with at least one published WB figure, most outstanding first.

    The count that orders the list is what is *left to do*, not what exists —
    the page is for closing gaps, and a picker ordered alphabetically over 154
    genes makes the reader find the work by hand.
    """
    # Three queries for the whole picker, not three per gene: `by_gene` batches
    # the figures, the session rows and the stored judgements in one pass each.
    application = _application(request)
    genes = []
    total_figures = total_gaps = 0
    for gene, by_ab in outcome_svc.by_gene(application).items():
        stats = outcome_svc.summarise(by_ab, application)
        total_figures += stats["total"]
        total_gaps += stats["gaps"]
        genes.append({
            "name": gene,
            "antibody_count": stats["total"],
            "gap_count": stats["gaps"],
            "conflict_count": stats["conflicts"],
        })

    genes.sort(key=lambda g: (-g["gap_count"], g["name"]))
    # A worklist of its own. The conflicts span every gene, so working them one
    # gene at a time means opening 154 pages to find 113 rows.
    conflict_total = len(outcome_svc.conflicts(application))
    # The second worklist: not recommended, and it did the thing anyway. Every
    # row is drawing the amber it should — this is for confirming the negative
    # is still the one somebody would make in front of the figure, which is a
    # different question from a disagreement and so a different list.
    review_total = len(outcome_svc.unrecommended_but_capable(application))
    # The third: a session measured a ratio no band is derived from, and what
    # the record says is not what that number says. A disagreement like the
    # first list's, but between two pieces of *evidence* rather than between
    # evidence and a verdict — so it is counted and offered apart, and it is
    # ICC-IF's alone because it is the only application whose answer is a
    # number.
    unused_total = len(outcome_svc.ratio_not_used(application))
    # Flow's fast pass: every recommended figure, where the background caveat
    # is the one thing left to decide.
    fc_total = (len(outcome_svc.fc_recommended())
                if application == "FC" else 0)
    return JsonResponse({
        "genes": genes,
        "total_antibodies": total_figures,
        "total_gaps": total_gaps,
        "conflict_total": conflict_total,
        "review_total": review_total,
        "unused_total": unused_total,
        "fc_total": fc_total,
        "application": application,
    })


#: Which boolean carries each application, from the one reader — the map was
#: written out here, in `views/recommendations.py` and in the service, and three
#: copies of one mapping is three chances to disagree about `ICC-IF`.
_REC_FIELD = outcome_svc.REC_FIELD


def _supplier_name(ab):
    """OGA canonical supplier name for an antibody, or None."""
    if ab.company_id and ab.company:
        return ab.company.display_name or ab.company.name
    return None


def _payload(rows, summary, application, **extra):
    """The shape both lists return, built once so they cannot drift into two
    card layouts — which is how a reader comes to trust one screen and not the
    other."""
    return JsonResponse(dict({
        "antibodies": rows,
        "summary": summary,
        "axes": outcome_svc.axes_for(application),
        "axis_labels": outcome_svc.AXIS_LABELS,
        "verdict_labels": outcome_svc.VERDICT_LABELS,
        # The buttons, from the writer's own value sets. A page keeping its own
        # list would offer a control the save refuses.
        "axis_values": {
            axis: [{"value": v,
                    "label": outcome_svc.VERDICT_LABELS.get(v, v.title()),
                    "tone": outcome_svc.tone_of(axis, v)}
                   for v in outcome_svc.values_for(application, axis)]
            for axis in outcome_svc.axes_for(application)},
        "application": application,
        # Axes that are a caveat on a recommendation: drawn as buttons only on
        # a recommended card, a sentence otherwise — the save refuses the rest.
        "caveat_axes": sorted(outcome_svc.CAVEAT_AXES),
        # Axes a blank on which is still to judge; empty for flow.
        "gap_axes": outcome_svc.gap_axes(application),
        # Printed on the page beside the bands, because a band with no cut-off
        # under it is a verdict the reader cannot check.
        "thresholds": {"floor": str(outcome_svc.SELECTIVE_FLOOR),
                       "strong": str(outcome_svc.STRONGLY_SELECTIVE)},
    }, **extra))


def _public(ab, axes, application, curated):
    """What the public gene page prints for this cell, from the reader every
    public surface asks — the same line the review queue's card and the
    cropper show, so the three screens a judgement is made on agree."""
    from core import recommendations as recs
    d = recs.describe(ab, application, {application}, curated, axes)
    return {"public_sentence": d["sentence"], "public_tone": d["tone"]}


def _predicted_size(target):
    """The target's predicted molecular weight, for reading a blot against.

    UniProt's figure for the full-length sequence (``theoretical_mass_kda``),
    with the accession so the card can link to the entry's processing section:
    a protein that is cleaved, glycosylated or secreted runs somewhere else —
    cathepsin B is 38 kDa as a precursor and about 31 and 25 kDa mature — and a
    reviewer needs both to call a band the right size. Blank stays blank; the
    card says no weight is on file rather than leaving the row out.
    """
    if target is None:
        return {"predicted_kda": None, "uniprot_id": None}
    mass = target.theoretical_mass_kda
    return {"predicted_kda": float(mass) if mass is not None else None,
            "uniprot_id": target.uniprot_id or None}


def _card(ab, axes, img, application, gene, curated=True, **extra):
    """One antibody's card."""
    return dict({
        "id": ab.pk,
        "name": ab.catalogue_number,
        "gene": gene,
        "rrid": ab.rrid or None,
        "supplier": _supplier_name(ab),
        "clonality": clonality_svc.label(ab),
        **_predicted_size(ab.target),
        "image_url": img.image.url if (img and img.image) else None,
        # A control, not context. Both halves of the answer are set from the
        # screen that has the figure on it: the judgement and the
        # recommendation disagreeing is the thing this page is for, and
        # settling it somewhere else means holding two screens in your head
        # (owner, 29 Aug 2026).
        "recommended": getattr(ab, _REC_FIELD[application]),
        "axes": axes,
        "verdict": outcome_svc.label(axes, application),
        "is_gap": outcome_svc.is_gap(axes, application),
        # Drawn on every card, not only in the conflicts list: a note that
        # vanishes the moment somebody opens the gene it belongs to is a note
        # nobody reads twice.
        "conflict_direction": outcome_svc.conflict_direction(
            axes, getattr(ab, _REC_FIELD[application]), application),
        **_public(ab, axes, application, curated),
        # Which genetic control the published figure used, as stored: "KO",
        # "KD", or "" for a figure released before the column existed, which
        # every public surface reads as knockout (`pipeline/public.py::
        # control_kinds`). Set on this page (`outcome_control`), because the
        # figure is what says which it was.
        "control": ((img.control_genotype or "").strip().upper()
                    if img is not None else ""),
    }, **extra)


def _worklist_cards(application, found, note, keep_order=False,
                    control_why_not=""):
    """One card per antibody in a worklist, ordered by gene.

    Both lists come through here — where the recommendation and the data
    disagree, and where a negative did the thing anyway — because they are the
    same job on the same figures and two builders would drift into two card
    layouts, which is how a reader comes to trust one screen and not the other.

    A worklist spans every gene, which is the whole reason it exists: 113
    ICC-IF rows spread over the gene list means opening 154 pages to find them
    one or two at a time. Ordered by gene, so somebody working down it stays in
    one gene's figures while there are any.
    """
    if not found:
        return _payload([], {"total": 0, "judged": 0, "gaps": 0,
                             "conflicts": 0}, application,
                        conflicts_view=True, worklist_note=note,
                        control_why_not=control_why_not)

    ab_ids = list(found)
    images = {
        img.antibody_id: img
        for img in PublicationImage.objects.using(DB)
        .filter(application_type=application, antibody_id__in=ab_ids)
    }
    rank = {ab_id: i for i, ab_id in enumerate(ab_ids)}
    antibodies = sorted(
        Antibody.objects.using(DB).select_related("company", "target")
        .filter(pk__in=ab_ids),
        key=(lambda a: rank[a.pk]) if keep_order
        else (lambda a: (found[a.pk]["gene"], a.catalogue_number or "")))

    from core import recommendations as recs
    curated = recs.curated_gene_ids({a.target_id for a in antibodies})
    rows = [
        _card(ab, found[ab.pk]["axes"], images.get(ab.pk), application,
              found[ab.pk]["gene"], curated=ab.target_id in curated)
        for ab in antibodies
    ]
    # The header sentence comes from the server, because the two worklists
    # count different things and a page picking the words itself said "where
    # the recommendation and the recorded data disagree" over a list of rows
    # that agree with theirs perfectly well.
    return _payload(rows, {"total": len(rows), "judged": 0, "gaps": 0,
                           "conflicts": len(rows)}, application,
                    conflicts_view=True, worklist_note=note,
                    control_why_not=control_why_not)


@pipeline_member_required
def outcome_antibodies(request):
    """One gene's published WB figures, with both axes and where each came from."""
    application = _application(request)
    from pipeline.views.review import _asker
    member, is_superuser = _asker(request)
    control_why_not = control_refusal(is_superuser)
    if request.GET.get("conflicts"):
        return _worklist_cards(
            application, outcome_svc.conflicts(application),
            "where the recommendation and the recorded data disagree",
            control_why_not=control_why_not)
    if request.GET.get("review"):
        return _worklist_cards(
            application, outcome_svc.unrecommended_but_capable(application),
            "not recommended, and the data records on-target signal",
            control_why_not=control_why_not)
    if request.GET.get("fcreview"):
        found = outcome_svc.fc_recommended()
        # Unanswered first: the pass is for setting the caveat, and a row
        # somebody has already answered is there to be checked, not done.
        ordered = dict(sorted(
            found.items(),
            key=lambda kv: kv[1]["axes"]["background"]["value"] is not None))
        return _worklist_cards(
            "FC", ordered,
            "recommended for flow cytometry — set the background caveat",
            keep_order=True, control_why_not=control_why_not)
    if request.GET.get("unused"):
        return _worklist_cards(
            application, outcome_svc.ratio_not_used(application),
            "where a ratio on file disagrees with what is recorded",
            control_why_not=control_why_not)

    gene_name = (request.GET.get("gene") or "").strip()
    if not gene_name:
        return JsonResponse({"error": "Missing gene parameter"}, status=400)

    # `.filter().first()`, not `.get()`: `gene_name` is UNIQUE but on PostgreSQL
    # case-sensitively, so `iexact` could match two rows and reach the page as a
    # 500 rather than as a missing gene. Same question, same way, as
    # `targets.published_gene_request`.
    target = Target.objects.using(DB).filter(gene_name__iexact=gene_name).first()
    if target is None:
        return JsonResponse({"error": f"Gene not found: {gene_name}"}, status=404)

    by_ab = outcome_svc.for_gene(target.pk, application)
    images = {
        img.antibody_id: img
        for img in PublicationImage.objects.using(DB)
        .filter(application_type=application, antibody__target_id=target.pk)
    }
    antibodies = (
        Antibody.objects.using(DB)
        .select_related("company", "target")
        .filter(pk__in=list(by_ab))
    )

    from core import recommendations as recs
    curated = target.pk in recs.curated_gene_ids([target.pk])
    rows = [_card(ab, by_ab[ab.pk], images.get(ab.pk), application,
                  target.gene_name, curated=curated)
            for ab in antibodies]
    # Outstanding first, so the work is at the top of the grid as well as the
    # picker; then by catalogue number, which is how people refer to them.
    rows.sort(key=lambda r: (not r["is_gap"], r["name"] or ""))

    from pipeline import public as public_svc
    return _payload(rows, outcome_svc.summarise(by_ab, application),
                    application,
                    control_why_not=control_why_not,
                    # What the gene page's heading says about its controls,
                    # over every application — the phrase a change here moves.
                    gene_control_phrase=public_svc.control_phrase(
                        public_svc.control_kinds(target)),
                    # Drawn with the cards rather than fetched separately: a
                    # button whose count arrives after the grid is a button
                    # that is briefly wrong.
                    withdraw=dict(
                        review_svc.withdraw_manifest(target.pk),
                        gene=target.gene_name,
                        why_not=review_svc.withdraw_refusal(member,
                                                            is_superuser)))


@require_POST
@pipeline_member_required
def outcome_save(request):
    """Record one axis of one antibody's judgement.

    Refuses to write over what a session recorded. The bench record is the
    record; this page fills its blanks, and a page that silently overrode a
    reading typed at the bench would be the worst kind of write this app makes —
    invisible, and wrong in the direction of confidence.
    """
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    application = _application(request, data)
    axis = (data.get("axis") or "").strip()
    value = (data.get("value") or "").strip()
    if axis not in outcome_svc.axes_for(application):
        return JsonResponse(
            {"error": f"{APPLICATION_LABELS[application]} does not answer "
                      f"“{axis}”."}, status=400)
    # The values this axis accepts, from the one reader — not the model's full
    # enum, which holds every application's vocabulary at once.
    allowed = set(outcome_svc.values_for(application, axis)) | {""}
    if value not in allowed:
        return JsonResponse({
            "error": f"“{value}” is not one of the answers "
                     f"{outcome_svc.AXIS_LABELS[axis].lower()} takes for "
                     f"{APPLICATION_LABELS[application]}."}, status=400)

    try:
        ab = Antibody.objects.using(DB).select_related("target").get(
            pk=data.get("antibody_id"))
    except (Antibody.DoesNotExist, ValueError, TypeError):
        return JsonResponse(
            {"error": f"Antibody not found: {data.get('antibody_id')}"}, status=404)

    current = outcome_svc.for_gene(ab.target_id, application).get(ab.pk)
    if current is None:
        return JsonResponse({
            "error": f"{ab.catalogue_number} has no published "
                     f"{APPLICATION_LABELS[application].lower()} figure, so "
                     "there is nothing to judge here."}, status=400)
    # No refusal past this point. Every judgement is makeable here, including
    # one that overrides a reading or a measured ratio (owner, 29 Aug 2026) —
    # the card keeps printing what was overridden, and no session row moves.
    why_not = outcome_svc.caveat_refusal(
        axis, getattr(ab, _REC_FIELD[application]), application)
    if why_not and value:
        return JsonResponse({"error": why_not}, status=400)
    # The one writer, shared with the review queue's cards.
    outcome_svc.record(ab.pk, application, axis, value,
                       actor=request.user.username, note=data.get("note"))

    axes = outcome_svc.for_gene(ab.target_id, application)[ab.pk]
    return JsonResponse(_saved(ab, axes, application))


def _saved(ab, axes, application):
    """What either write hands back, so the card redraws the same way from both.

    The conflict note is part of it: a judgement and a recommendation can each
    create or settle a disagreement with the other, so a reply that carried only
    the half that was written would leave the note on screen saying something
    that was true a moment ago.
    """
    from core import recommendations as recs
    flag = getattr(ab, _REC_FIELD[application])
    curated = ab.target_id in recs.curated_gene_ids([ab.target_id])
    return {
        **_public(ab, axes, application, curated),
        "status": "ok",
        "antibody_id": ab.pk,
        "antibody_name": ab.catalogue_number,
        "axes": axes,
        "verdict": outcome_svc.label(axes, application),
        "is_gap": outcome_svc.is_gap(axes, application),
        "recommended": flag,
        "conflict_direction": outcome_svc.conflict_direction(
            axes, flag, application),
    }


@pipeline_member_required
@require_POST
def outcome_recommend(request):
    """Set the recommendation for one antibody in one application.

    The same write `views/recommendations.py::rec_toggle` makes, reachable from
    the screen that has the figure on it. Two doors to one field, deliberately
    — the judgement and the recommendation are set together or the disagreement
    between them cannot be settled in one place — and one field map behind both,
    so they cannot disagree about which column `ICC-IF` means.

    The stamp comes from ``Antibody.save``, which is why this saves the row
    rather than the field: `update_fields` is exactly what stopped
    `recommendations_set_at` being written when `rec_toggle` moved a flag.
    """
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    application = _application(request, data)
    value = data.get("value")
    if not isinstance(value, bool):
        return JsonResponse(
            {"error": "A recommendation is yes or no."}, status=400)

    try:
        ab = Antibody.objects.using(DB).select_related("target").get(
            pk=data.get("antibody_id"))
    except (Antibody.DoesNotExist, ValueError, TypeError):
        return JsonResponse(
            {"error": f"Antibody not found: {data.get('antibody_id')}"},
            status=404)

    axes_by_ab = outcome_svc.for_gene(ab.target_id, application)
    if ab.pk not in axes_by_ab:
        return JsonResponse({
            "error": f"{ab.catalogue_number} has no published "
                     f"{APPLICATION_LABELS[application].lower()} figure, so "
                     "there is nothing to recommend here."}, status=400)

    setattr(ab, _REC_FIELD[application], value)
    ab.save(using=DB)
    return JsonResponse(_saved(ab, axes_by_ab[ab.pk], application))


@pipeline_member_required
@require_http_methods(["GET", "POST"])
def outcome_withdraw(request):
    """Take this gene's published figures off the public site, into the queue —
    or **one** of them, when the request names an antibody and an application
    (owner, 22 Dec 2026: an early release is out so it can be used now, so a
    single figure somebody spots a problem with has to come back on its own
    without taking the gene's page down).

    ``GET`` answers what the press would do for that one figure, asked when the
    panel opens rather than carried on every card.

    Moved here from Set recommendations when that page retired (25 Sep 2026):
    this is the screen where a gene's figures are judged, and "none of this
    should be public yet" belongs beside the judgement.

    Not a delete — ``review.withdraw`` re-stages the crops into
    ``/pipeline/review/`` first, so releasing them again is one press. ``count``
    is the number the panel printed, and a set that has grown since is refused.
    The edge cache is purged after the commit, because a withdrawn gene page
    held for a week is the one stale copy that says something false.
    """
    from OGA_website import edge_cache
    from pipeline.views.review import _asker

    if request.method == "GET":
        payload = request.GET
    else:
        try:
            payload = json.loads(request.body or "{}")
        except (json.JSONDecodeError, ValueError):
            return JsonResponse({"ok": False, "error": "Invalid JSON"}, status=400)

    member, is_superuser = _asker(request)
    why_not = review_svc.withdraw_refusal(member, is_superuser)
    if why_not:
        return JsonResponse({"ok": False, "error": why_not}, status=403)

    gene = (payload.get("gene") or "").strip()
    target = Target.objects.using(DB).filter(gene_name__iexact=gene).first()
    if target is None:
        return JsonResponse(
            {"ok": False, "error": f"There is no gene called {gene}."}, status=404)

    # One figure needs both halves named. Half of it must be a refusal: read as
    # "no figure named", it would withdraw the whole gene.
    one = {}
    if "antibody_id" in payload or "application" in payload:
        application = (payload.get("application") or "").strip()
        try:
            antibody_id = int(payload.get("antibody_id"))
        except (TypeError, ValueError):
            antibody_id = None
        if antibody_id is None or application not in APPLICATION_LABELS:
            return JsonResponse(
                {"ok": False, "error": "Say which antibody and which "
                 "application the figure is for. Nothing was changed."},
                status=400)
        one = {"antibody_id": antibody_id, "application": application}

    images = review_svc.published_figures_of(target.pk, **one)
    if not images:
        return JsonResponse(
            {"ok": False,
             "error": ("That figure is not on the public site any more, so "
                       "there is nothing to pull back. Load the gene again."
                       if one else
                       f"{target.gene_name} has no published figures, so there "
                       f"is nothing to withdraw.")}, status=409)

    if request.method == "GET":
        return JsonResponse(dict(
            review_svc.withdraw_manifest(target.pk, **one),
            ok=True, gene=target.gene_name, why_not="", **one))

    try:
        result = review_svc.withdraw(images, actor=request.user.username,
                                     consented_count=payload.get("count"))
    except review_svc.Refused as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=409)
    except Exception:
        # Never `alert(str(e))` — detail to the log, a sentence to the page.
        logger.exception("withdraw failed for %s", target.gene_name)
        return JsonResponse(
            {"ok": False,
             "error": "Something went wrong withdrawing those figures and "
                      "nothing was changed. The gene is still on the public "
                      "site."}, status=500)

    purged, purge_note = edge_cache.purge_public_pages()
    return JsonResponse({
        "ok": True,
        "gene": target.gene_name,
        "withdrawn": len(result.withdrawn),
        "restaged": result.restaged,
        "already_queued": result.already_queued,
        "recommendations_cleared": result.recommendations_cleared,
        "genes_leaving_public": result.genes_leaving_public,
        "whole_figures_withdrawn": len(result.whole_figures_withdrawn),
        "purged": purged,
        "purge_note": purge_note,
        "review_url": "/pipeline/review/",
    })


#: The two kinds a published figure's control can be, in the order the buttons
#: are drawn. `pipeline/public.py` owns the words.
CONTROL_KINDS = ("KO", "KD")


def control_refusal(is_superuser) -> str:
    """Why this person cannot set a published figure's control type, or ``""``.

    Superusers only, the same gate as releasing and withdrawing: the word is
    printed on the public gene page, in its ``<title>``, its JSON-LD and the
    API the moment it is saved, and a figure on another bench's gene is not a
    member's to relabel."""
    if is_superuser:
        return ""
    return ("Only a superuser can change which control a published figure "
            "used, because the public gene page changes as soon as it is "
            "saved. Ask one to set it.")


@pipeline_member_required
@require_POST
def outcome_control(request):
    """Set knockout or knockdown on published figures, from the figures.

    Until this existed the only way to correct a figure the public site
    described with the wrong control was `backfill_control_genotype` in Render
    Shell (27 Nov 2026: RAB12, TMEFF2 and DDX1's western blots are labelled
    KD on the figure and were published knockout-controlled, because they were
    queued before the column existed and a blank reads as knockout).

    ``antibody_ids`` is one card, or every card the page shows — one press,
    one edge purge, rather than one per figure. ``count`` is the number the
    button printed, and a set that differs from it is refused.

    The released queue row for each figure is corrected too, so the record of
    what went public agrees with it; a crop still queued keeps its own value,
    which is the cropper session's and is copied over at release.
    """
    from django.db import transaction
    from OGA_website import edge_cache
    from pipeline import public as public_svc
    from pipeline.models import PendingPublicationImage
    from pipeline.views.review import _asker

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    _member, is_superuser = _asker(request)
    why_not = control_refusal(is_superuser)
    if why_not:
        return JsonResponse({"error": why_not}, status=403)

    application = _application(request, data)
    value = (data.get("value") or "").strip().upper()
    if value not in CONTROL_KINDS:
        return JsonResponse(
            {"error": "A control is knockout (KO) or knockdown (KD)."},
            status=400)
    ids = data.get("antibody_ids")
    if (not isinstance(ids, list) or not ids
            or not all(isinstance(i, int) for i in ids)):
        return JsonResponse({"error": "Say which figures to set."}, status=400)

    label = APPLICATION_LABELS[application].lower()
    figures = list(PublicationImage.objects.using(DB)
                   .filter(application_type=application, antibody_id__in=ids)
                   .select_related("antibody", "antibody__target"))
    count = data.get("count")
    if len(figures) != len(set(ids)) or (count is not None
                                         and count != len(figures)):
        return JsonResponse({
            "error": f"{len(set(ids))} {label} figure(s) were asked for and "
                     f"{len(figures)} are published, so nothing was changed. "
                     "Load the gene again and press it once more."},
            status=409)

    changed = [f for f in figures
               if (f.control_genotype or "").strip().upper() != value]
    with transaction.atomic(using=DB):
        for fig in changed:
            fig.control_genotype = value
            fig.save(using=DB, update_fields=["control_genotype"])
        (PendingPublicationImage.objects.using(DB)
         .filter(application_type=application,
                 antibody_id__in=[f.antibody_id for f in changed],
                 released_at__isnull=False)
         .update(control_genotype=value))

    purged, purge_note = (edge_cache.purge_public_pages() if changed
                          else (False, ""))
    targets = {f.antibody.target_id: f.antibody.target for f in figures
               if f.antibody.target_id}
    return JsonResponse({
        "ok": True,
        "value": value,
        "word": public_svc.control_word(value),
        "changed": len(changed),
        "unchanged": len(figures) - len(changed),
        "antibody_ids": [f.antibody_id for f in figures],
        # What each gene's heading now says, read back after the write.
        "gene_phrases": {t.gene_name: public_svc.control_phrase(
                             public_svc.control_kinds(t))
                         for t in targets.values()},
        "purged": purged,
        "purge_note": purge_note,
    })
