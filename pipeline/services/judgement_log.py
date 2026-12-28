"""The history of a judgement — the one writer and the one reader.

``models.JudgementChange`` says why the table exists. This module is where a
change is written (``log``, called from ``outcomes.record``, ``Antibody.save``
and ``review.set_recommended``) and read back (``for_gene``, the history page).

A change that changes nothing is not logged: pressing *Selective* on an
antibody already marked selective is a click, not a decision, and a history
full of them hides the ones that were.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

from pipeline import saved_by

DB = "pipeline_db"

#: How a change says it was made because **what a rating means changed**, and
#: not because of new data or a second look. Manufacturers are not emailed
#: about those (owner, 28 Dec 2026; ``definition_only``).
DEFINITION_PREFIX = "definition:"
_definition: ContextVar = ContextVar("judgement_definition", default="")


@contextmanager
def definition_change(name: str):
    """Mark every judgement logged inside as a change of definition."""
    token = _definition.set(f"{DEFINITION_PREFIX}{name}"[:200])
    try:
        yield
    finally:
        _definition.reset(token)


def flag_application(field: str) -> str:
    """A recommendation flag's application, `PublicationImage` spelling —
    read off `outcomes.REC_FIELD` rather than kept as a second map."""
    from pipeline.services.outcomes import REC_FIELD
    return {flag: app for app, flag in REC_FIELD.items()}[field]

#: Which door a path is, most specific first. A path matching none is shown
#: as it is, which is still an answer.
_DOORS = (
    ("/review/release", "Released from the review queue"),
    ("/review/withdraw", "Withdrawn (review queue)"),
    ("/outcomes/withdraw", "Withdrawn (Judge outcomes)"),
    ("/review/", "Review queue"),
    ("/outcomes/", "Judge outcomes"),
    ("/cropper/", "Figure cropper"),
    ("/sessions/", "Sessions"),
    ("/data/", "Downloads & uploads"),
)


def yes_no(value) -> str:
    """A recommendation flag as the history prints it."""
    return "yes" if value else "no"


def _source() -> str:
    if _definition.get():
        return _definition.get()
    request = saved_by._request.get()
    if request is not None:
        return (getattr(request, "path", "") or "")[:200]
    name = saved_by.current()
    return name if name.startswith(saved_by.SCRIPT_PREFIX) else ""


def log(antibody, application, field, old, new, *, queued=False, actor=None):
    """Record one change, or nothing when ``old`` and ``new`` are the same.

    ``antibody`` is an ``Antibody`` (its catalogue and gene are copied onto the
    row) or a bare pk, which is looked up. ``actor`` defaults to whoever
    ``saved_by`` says is saving now.
    """
    from pipeline.models import Antibody, JudgementChange

    old, new = old or "", new or ""
    if old == new:
        return None
    if not isinstance(antibody, Antibody):
        antibody = (Antibody.objects.using(DB).select_related("target")
                    .filter(pk=antibody).first())
        if antibody is None:
            return None
    target = antibody.target if antibody.target_id else None
    return JudgementChange.objects.using(DB).create(
        antibody_id=antibody.pk,
        catalogue_number=(antibody.catalogue_number or "")[:255],
        gene=((target.gene_name if target else "") or "")[:100],
        application_type=application,
        field=field,
        queued=queued,
        old_value=old,
        new_value=new,
        changed_by=(actor if actor is not None else saved_by.current())[:150],
        source=_source(),
    )


def door(source: str) -> str:
    """Where a change came from, in words."""
    if source.startswith(DEFINITION_PREFIX):
        return "Re-rated when the rating rules changed"
    if source.startswith(saved_by.SCRIPT_PREFIX):
        return saved_by.who(source)
    for prefix, label in _DOORS:
        if prefix in source:
            return label
    return source


def for_gene(gene):
    """Every change on a gene's antibodies, newest first (a queryset)."""
    from pipeline.models import JudgementChange

    qs = JudgementChange.objects.using(DB).all()
    if gene:
        qs = qs.filter(gene__iexact=gene)
    return qs


# ── When a published result last changed (API 3.2.0) ───────────────────────

#: The day this table began recording (owner's request, 30 Sep 2026). A
#: result changed before it has no row, so "no recorded change" is all an
#: absent entry can mean — never "unchanged since publication".
RECORDED_SINCE = "2026-09-30"


def last_changed(antibody_ids):
    """``{(antibody_id, application): datetime}`` — the latest recorded change
    to each result's judgement, for the API's ``oga_result_changed_at``.

    Counts a change to the recommendation or to an axis it is read from; not a
    note, which moves no result, and not a change to a figure still in the
    review queue (``queued``), which reaches readers only at release — and a
    release is the figure's own ``added_at``. One query for the whole set.

    Still a record, not a source of the verdict: it says *when*, and the
    result itself is read where it always was.
    """
    from django.db.models import Max
    from pipeline.models import JudgementChange

    ids = [i for i in set(antibody_ids) if i is not None]
    if not ids:
        return {}
    rows = (JudgementChange.objects.using(DB)
            .filter(antibody_id__in=ids, queued=False)
            .exclude(field="note")
            .values("antibody_id", "application_type")
            .annotate(last=Max("changed_at")))
    return {(r["antibody_id"], r["application_type"]): r["last"] for r in rows}


def definition_only(keys, since):
    """Which of ``keys`` (``"<antibody pk>:<application>"``) moved since
    ``since`` only because a rating's definition changed.

    One ordinary change in the same stretch is enough to leave a key out: that
    is news whatever else happened to it. So is a key with no recorded change.
    """
    from pipeline.models import JudgementChange

    keys = set(keys)
    ids = {int(k.split(":", 1)[0]) for k in keys if k.split(":", 1)[0].isdigit()}
    if not ids:
        return set()
    redefined, ordinary = set(), set()
    for pk, app, source in (
            JudgementChange.objects.using(DB)
            .filter(antibody_id__in=ids, queued=False, changed_at__gt=since)
            .exclude(field="note")
            .values_list("antibody_id", "application_type", "source")):
        (redefined if source.startswith(DEFINITION_PREFIX) else ordinary).add(
            f"{pk}:{app}")
    return (redefined - ordinary) & keys


def since_published(changes, antibody_id, application, published_at):
    """The change from ``last_changed`` that readers saw, or ``None``.

    A change at or before the figure's publication was made before anybody
    outside the lab could see the result — the result they first saw already
    carried it — so it is not a change to report.
    """
    when = changes.get((antibody_id, application))
    if when is None or (published_at is not None and when <= published_at):
        return None
    return when


def stamp():
    """A cheap fingerprint of the table, for an ETag: rows are only ever
    added, so the newest id and the count move with every change."""
    from django.db.models import Count, Max
    from pipeline.models import JudgementChange

    agg = JudgementChange.objects.using(DB).aggregate(n=Count("id"), top=Max("id"))
    return f"{agg['n']}:{agg['top'] or 0}"
