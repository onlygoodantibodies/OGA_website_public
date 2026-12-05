"""Check a gene's western blots against the owner's three-result rule.

One gene per screen: every published western blot, what it reads as on the
public site now, and what two blind readers made of it under the owner's rule
(``services/wb_levels.py``). A person agrees or presses another result.

**It opens on the blots the readers read differently from the public page**
(owner, 5 Dec 2026): those are the ones worth a person's time, and the rest
are one tick away. With them, since that afternoon, are the blots the readers
**disagreed with each other** on while their majority matches the page
(``wb_levels.split``): hard calls the owner asked to see. A blot the readers
agreed on and were only unsure of is not one of them.

Why a page of its own rather than more of Judge outcomes: that page asks two
questions per figure and this one asks one — *which of three* — and the work is
going through 170 genes quickly.

**A press is a decision held, not a result written** (owner, 5 Dec 2026).
Until that day a press went onto the antibody at once, so it reached the API
immediately and the gene page at the next cache clear, one blot at a time. The
owner wants to review everything and then make it public in one go, so a press
is stored by ``wb_levels.hold`` and nothing public reads it; the page counts
what is held and how many of those change a published result.
``wb_levels.apply_held`` is the go-live, and no page presses it yet.
"""
from __future__ import annotations

import json

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from pipeline.decorators import pipeline_member_required
from pipeline.models import Antibody, Target
from pipeline.services import outcomes as outcome_svc
from pipeline.services import wb_blind_store, wb_consistency, wb_levels

DB = "pipeline_db"
APP = wb_levels.APP


def _level_chip(code):
    """A level as the page draws it, or the gap where a blot reads as none."""
    if code in wb_levels.LEVELS:
        lvl = wb_levels.LEVELS[code]
        return {"code": code, "label": lvl["label"], "tone": lvl["tone"]}
    return {"code": "", "label": "No result on file", "tone": ""}


def _card(row, gene, curated):
    """One blot. Built on Judge outcomes' card, so the figure, the predicted
    size and the public sentence are that page's and cannot drift from it."""
    from pipeline.views.outcomes import _card as outcome_card
    ab = row["ab"]
    card = outcome_card(ab, row["axes"], row["image"], APP, gene,
                        curated=curated)
    return {
        "id": ab.pk,
        "name": card["name"],
        "image_url": card["image_url"],
        "predicted_kda": card["predicted_kda"],
        "control": card["control"],
        "public_sentence": card["public_sentence"],
        "now": _level_chip(row["now"]),
        # The decision held for go-live, where a person has made one.
        "held": _level_chip(row["held"]) if row["held"] else None,
        "read": row["read"],
        "agrees": row["agrees"],
        "checked": row["checked"],
        # Why this blot is in front of a person (wb_levels.why_review).
        "why": row["why"],
        # The readers disagreed with each other, and nobody has decided it.
        "split": wb_levels.split(row),
    }


def _reference(row, gene, curated):
    """One of the gene's clearest blots, as the comparison strip draws it."""
    card = _card(row, gene, curated)
    return {"id": card["id"], "name": card["name"],
            "image_url": card["image_url"],
            "stands": _level_chip(row["held"] or row["now"])}


def _consistency(gene, every):
    """The gene's consistency points (``wb_consistency``), each blot with the
    result that stands now."""
    standing = {r["ab"].pk: (r["held"] or r["now"]) for r in every}
    found = wb_consistency.for_page(
        gene, standing, wb_levels.held(list(standing)))
    for point in found:
        for blot in point["blots"]:
            blot["then"] = _level_chip(blot["then"])
            blot["stands"] = _level_chip(blot["stands"])
        point["would_expect"] = _level_chip(point["would_expect"])
    return found


def _work_first(row):
    """The order the cards are drawn in: what needs a person first.

    Read differently, then no majority, then not read, then read the same as
    published, then checked — so the next blot to look at is always the first
    card, and a blot just set drops to the end.
    """
    read = row["read"]
    if row["checked"]:
        group = 4
    elif read is None:
        group = 2
    elif not read["level"]:
        group = 1
    elif row["agrees"] is False:
        group = 0
    else:
        # The readers disagreed with each other: before the ones they agreed on.
        group = 1 if wb_levels.split(row) else 3
    return (group, (row["ab"].catalogue_number or "").upper())


def _view(source):
    """Which blots the page is showing, read off a request's own values:
    ``only=differ`` (those read differently from the public page) or
    everything, and the antibodies set this visit, which stay on screen."""
    scope = (wb_levels.DIFFER if str(source.get("only") or "") == wb_levels.DIFFER
             else wb_levels.ALL)
    raw = source.get("keep") or []
    if isinstance(raw, str):
        raw = raw.split(",")
    keep = {int(v) for v in raw if str(v).strip().isdigit()}
    return scope, keep


def _gene_payload(target, view=(wb_levels.ALL, ())):
    """One gene as a view of the page draws it. ``rows`` is the one list
    behind the cards, the bulk button's numbers and the rows that press
    writes."""
    from core import recommendations as recs
    every = wb_levels.gene_state(target)
    scope, keep = view
    # The bulk press holds what differs or was set this visit. The blots in
    # a consistency point are drawn as well, and are not part of that press:
    # they are there to be compared, each decided on its own.
    accept = wb_levels.to_accept(wb_levels.in_scope(every, scope, keep))
    points = _consistency(target.gene_name, every)
    in_point = {b["id"] for p in points for b in p["blots"]}
    rows = wb_levels.in_scope(every, scope, set(keep) | in_point)
    curated = target.pk in recs.curated_gene_ids([target.pk])
    cards = [_card(r, target.gene_name, curated)
             for r in sorted(rows, key=_work_first)]
    for c in cards:
        c["in_point"] = c["id"] in in_point
    return {
        "gene": target.gene_name,
        "sizes": wb_levels.gene_sizes(target.gene_name),
        "cards": cards,
        # The gene's clearest blots, to judge the rest against.
        "reference": [_reference(r, target.gene_name, curated)
                      for r in wb_levels.reference(every)],
        # Where a reviewer thought the results on this gene do not agree.
        "consistency": points,
        # Counted over every blot on the gene, whatever is drawn.
        "counts": wb_levels.counts(every),
        # The bulk press, counted from the rows it will hold.
        "accept": {"count": len(accept),
                   "changes": sum(1 for r in accept
                                  if wb_levels.would_change(r))},
        # Every decision held, on any gene, and how many change a result.
        "holding": wb_levels.held_counts(),
    }


def _target(gene_name):
    return Target.objects.using(DB).filter(
        gene_name__iexact=(gene_name or "").strip()).first()


@pipeline_member_required
def wb_check(request):
    """The page."""
    return render(request, "pipeline/wb_check.html", {
        "requested_gene": (request.GET.get("gene") or "").strip(),
        "show_all": request.GET.get("show") == "all",
        "levels": [{"code": c, **{k: v for k, v in wb_levels.LEVELS[c].items()
                                  if k != "stores"}}
                   for c in wb_levels.ORDER],
        "levels_json": json.dumps(
            [{"code": c, "label": wb_levels.LEVELS[c]["label"],
              "tone": wb_levels.LEVELS[c]["tone"]} for c in wb_levels.ORDER]),
    })


@pipeline_member_required
def wb_check_genes(request):
    """The picker: every gene the readers have been through."""
    genes = wb_levels.gene_list()
    return JsonResponse({
        "genes": genes,
        "holding": wb_levels.held_counts(),
        "stored": _stored(request),
        "total_read": sum(g["read"] for g in genes),
        "total_to_check": sum(g["to_check"] for g in genes),
        "total_differ": sum(g["differ"] for g in genes),
        "total_split": sum(g["split"] for g in genes),
        "total_consistency": sum(g["consistency"] for g in genes),
    })


@pipeline_member_required
def wb_check_gene(request):
    """One gene's blots."""
    target = _target(request.GET.get("gene"))
    if target is None:
        return JsonResponse(
            {"error": "That gene is not in the pipeline."}, status=404)
    return JsonResponse(_gene_payload(target, _view(request.GET)))


def _stored(request):
    """How the database copy of the readers' readings stands against the
    files, and whether this person may bring it level."""
    found = wb_blind_store.summary(wb_blind_store.plan())
    found["may_store"] = bool(request.user.is_superuser)
    return found


@require_POST
@pipeline_member_required
def wb_check_store(request):
    """Copy the readers' readings from the files into the database.

    Superusers only. It writes the two tables that hold the copy and nothing
    else: no antibody, no result, no held decision. ``stamp`` is the one the
    page was drawn with, so a press whose count has moved is refused.
    """
    if not request.user.is_superuser:
        return JsonResponse(
            {"error": "Only a superuser stores the readers' readings in the "
                      "database."}, status=403)
    data, bad = _body(request)
    if bad:
        return bad
    try:
        done = wb_blind_store.apply(stamp=str(data.get("stamp") or ""))
    except wb_blind_store.Moved:
        return JsonResponse(
            {"error": "The readings changed since this page counted them. "
                      "Nothing was stored. The count has been drawn again; "
                      "press once more.",
             "stored": _stored(request)}, status=409)
    done["stored_now"] = _stored(request)
    return JsonResponse(done)


def _body(request):
    try:
        return json.loads(request.body), None
    except (json.JSONDecodeError, ValueError):
        return None, JsonResponse({"error": "Invalid JSON"}, status=400)


@require_POST
@pipeline_member_required
def wb_check_set(request):
    """Decide one blot's result. Held: nothing public changes."""
    data, bad = _body(request)
    if bad:
        return bad
    code = str(data.get("level") or "")
    if code not in wb_levels.LEVELS:
        return JsonResponse(
            {"error": "Pick one of the three results."}, status=400)
    try:
        ab = Antibody.objects.using(DB).select_related("target").get(
            pk=data.get("antibody_id"))
    except (Antibody.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"error": "That antibody is not on file."},
                            status=404)
    try:
        changed = wb_levels.hold(ab, code, actor=request.user.username)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    scope, keep = _view(data)
    payload = _gene_payload(ab.target, (scope, keep | {ab.pk}))
    payload.update(changed=1 if changed else 0, set=ab.catalogue_number,
                   to=wb_levels.LEVELS[code]["label"])
    return JsonResponse(payload)


@require_POST
@pipeline_member_required
def wb_check_accept(request):
    """Agree with the readers on every unchecked blot of one gene. Held, like
    a single press: nothing public changes.

    ``count`` and ``changes`` are the numbers the button printed. A set that
    moved since the page was drawn — somebody judged one, a new read landed —
    is refused and redrawn rather than written under a number nobody saw.
    """
    from django.db import transaction
    data, bad = _body(request)
    if bad:
        return bad
    target = _target(data.get("gene"))
    if target is None:
        return JsonResponse(
            {"error": "That gene is not in the pipeline."}, status=404)
    scope, keep = _view(data)
    rows = wb_levels.to_accept(wb_levels.in_scope(
        wb_levels.gene_state(target), scope, keep))
    changes = sum(1 for r in rows if wb_levels.would_change(r))
    if (data.get("count"), data.get("changes")) != (len(rows), changes):
        payload = _gene_payload(target, (scope, keep))
        payload["error"] = (
            f"{target.gene_name} has changed since this page was drawn: the "
            f"press would now decide {len(rows)} blot(s), {changes} of them "
            "differently from the public page. "
            "Nothing was written — the numbers on the button are now right.")
        return JsonResponse(payload, status=409)
    try:
        with transaction.atomic(using=DB):
            for r in rows:
                wb_levels.hold(r["ab"], r["read"]["level"],
                               actor=request.user.username)
    except ValueError as exc:
        payload = _gene_payload(target, (scope, keep))
        payload["error"] = f"{exc} Nothing was decided."
        return JsonResponse(payload, status=400)
    written = {r["ab"].pk for r in rows}
    payload = _gene_payload(target, (scope, keep | written))
    payload.update(changed=changes, accepted=len(rows), kept=sorted(written))
    return JsonResponse(payload)
