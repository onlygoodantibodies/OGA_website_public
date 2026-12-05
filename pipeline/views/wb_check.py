"""Check a gene's western blots against the four-level rule.

One gene per screen: every published western blot, what it reads as on the
public site now, and what two blind readers made of it under the owner's rule
(``services/wb_levels.py``). A person agrees or presses another result.

**It opens on the blots the readers read differently from the public page**
(owner, 5 Dec 2026): those are the ones worth a person's time, and the rest
are one tick away.

Why a page of its own rather than more of Judge outcomes: that page asks two
questions per figure and this one asks one — *which of four* — and the work is
going through 160 genes quickly, so a press here writes the recommendation and
both axes together. The write is still Judge outcomes' write
(``outcomes.record`` and ``Antibody.save``), so the judgement history, the
cross-site rule and every public reader see it the same way.

**A press is live in the database at once and on the public pages after the
edge cache is cleared.** Clearing it per press would purge the whole zone a
hundred times in a sitting, so the page counts the changes made this visit and
offers one button.
"""
from __future__ import annotations

import json

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from pipeline.decorators import pipeline_member_required
from pipeline.models import Antibody, Target
from pipeline.services import outcomes as outcome_svc
from pipeline.services import wb_levels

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
        "read": row["read"],
        "agrees": row["agrees"],
        "checked": row["checked"],
    }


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
    else:
        group = 0 if row["agrees"] is False else 3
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
    rows = wb_levels.in_scope(every, *view)
    curated = target.pk in recs.curated_gene_ids([target.pk])
    accept = wb_levels.to_accept(rows)
    return {
        "gene": target.gene_name,
        "sizes": wb_levels.gene_sizes(target.gene_name),
        "cards": [_card(r, target.gene_name, curated)
                  for r in sorted(rows, key=_work_first)],
        # Counted over every blot on the gene, whatever is drawn.
        "counts": wb_levels.counts(every),
        # The bulk press, counted from the rows it will write.
        "accept": {"count": len(accept),
                   "changes": sum(1 for r in accept if r["agrees"] is False)},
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
        "total_read": sum(g["read"] for g in genes),
        "total_to_check": sum(g["to_check"] for g in genes),
        "total_differ": sum(g["differ"] for g in genes),
    })


@pipeline_member_required
def wb_check_gene(request):
    """One gene's blots."""
    target = _target(request.GET.get("gene"))
    if target is None:
        return JsonResponse(
            {"error": "That gene is not in the pipeline."}, status=404)
    return JsonResponse(_gene_payload(target, _view(request.GET)))


def _body(request):
    try:
        return json.loads(request.body), None
    except (json.JSONDecodeError, ValueError):
        return None, JsonResponse({"error": "Invalid JSON"}, status=400)


@require_POST
@pipeline_member_required
def wb_check_set(request):
    """Set one blot's result."""
    data, bad = _body(request)
    if bad:
        return bad
    code = str(data.get("level") or "")
    if code not in wb_levels.LEVELS:
        return JsonResponse(
            {"error": "Pick one of the four results."}, status=400)
    try:
        ab = Antibody.objects.using(DB).select_related("target").get(
            pk=data.get("antibody_id"))
    except (Antibody.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"error": "That antibody is not on file."},
                            status=404)
    try:
        changed = wb_levels.set_level(ab, code, actor=request.user.username)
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
    """Agree with the readers on every unchecked blot of one gene.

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
    changes = sum(1 for r in rows if r["agrees"] is False)
    if (data.get("count"), data.get("changes")) != (len(rows), changes):
        payload = _gene_payload(target, (scope, keep))
        payload["error"] = (
            f"{target.gene_name} has changed since this page was drawn: the "
            f"press would now set {len(rows)} blot(s) and change {changes}. "
            "Nothing was written — the numbers on the button are now right.")
        return JsonResponse(payload, status=409)
    with transaction.atomic(using=DB):
        for r in rows:
            wb_levels.set_level(r["ab"], r["read"]["level"],
                                actor=request.user.username)
    written = {r["ab"].pk for r in rows}
    payload = _gene_payload(target, (scope, keep | written))
    payload.update(changed=changes, accepted=len(rows), kept=sorted(written))
    return JsonResponse(payload)


@require_POST
@pipeline_member_required
def wb_check_publish(request):
    """Clear the edge cache, so the public pages show this visit's changes."""
    from OGA_website import edge_cache
    purged, note = edge_cache.purge_public_pages()
    return JsonResponse({"purged": purged, "note": note})
