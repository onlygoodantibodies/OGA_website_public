"""Western blot results on the four-level rule, and the blind reads against it.

The owner's rule (4 Dec 2026, tightened 5 Dec after CTSB was checked on the
page): a published western blot is one of four results, decided by what the
knockout removes and what stays.

==========================  ===================================================
Supportive                  a distinct band is lost; everything that stays is
                            faint
Supportive, other bands     a distinct band is lost, nothing that stays is
present                     stronger than it, and something clear does stay
Limited support             a band is lost, but a band that stays is stronger
                            than it, or it is drowned among the others
Not supportive              no band is clearly lost: nothing changes, the
                            change is uncertain, or a band is only reduced on
                            a blot where that cannot be read as the target
==========================  ===================================================

**A gene is read whole** (owner, 5 Dec 2026): the readers see every blot of a
gene side by side before reading any one, because the antibodies that work
show where the target runs. ``gene_sizes`` is where they put it.

**A result is three stored values and nothing new** — the recommendation flag
and the two axes Judge outcomes already sets — so no public reader changes and
no table is added. ``LEVELS`` is the one place that says which three.

**The blind reads are a file, not a table** (``pipeline/data/
wb_blind_reads.json``). Two fresh readers who are not told the product look at
each blot and record what they see; ``bin/wb_rating/blind_read/`` turns that
into a result by code and writes the file. Nothing in it is applied by itself:
the page at ``/pipeline/outcomes/wb-check/`` draws each gene's blots beside
what the readers made of them, and a person presses the result.

**Checked is the judgement's own timestamp.** A blot counts as checked once a
person has set its result after it was read — ``AntibodyOutcome.assessed_at``
against the read's ``read_at`` — so agreeing with what is already published is
recorded too, and there is no second table saying who looked.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from pipeline.models import Antibody, AntibodyOutcome, PublicationImage
from pipeline.services import outcomes as outcome_svc

DB = "pipeline_db"
APP = "WB"

READS_PATH = Path(__file__).resolve().parent.parent / "data" / "wb_blind_reads.json"

#: The four, best-supported first. ``stores`` is (recommended, detects,
#: selective) — the same three ``apply_wb_judgements`` writes.
LEVELS = {
    "S": {
        "label": "Supportive",
        "tone": "supportive",
        "stores": (True, "yes", "yes"),
        "means": "A distinct band is lost in the knockout, and everything "
                 "that stays is faint.",
    },
    "SO": {
        "label": "Supportive, other bands present",
        "tone": "caveat",
        "stores": (True, "yes", "no"),
        "means": "A distinct band is lost and nothing that stays is stronger "
                 "than it, but something clear stays.",
    },
    "L": {
        "label": "Limited support",
        "tone": "limited",
        "stores": (False, "yes", "no"),
        "means": "A band is lost, but a band that stays is stronger than it, "
                 "or it is drowned among the others.",
    },
    "N": {
        "label": "Not supportive",
        "tone": "not-supportive",
        "stores": (False, "no", "no"),
        "means": "No band is clearly lost: nothing changes, the change is "
                 "uncertain, or a band is only reduced on a blot where that "
                 "cannot be read as the target.",
    },
}
ORDER = ("S", "SO", "L", "N")


def level_of(recommended, axes):
    """The level a blot reads as now, or ``None`` where it reads as none.

    Asked of the public reader, not of the stored values: a recommended
    antibody with no answer on *selective* is printed as plain Supportive, so
    that is what it is here, whatever a stricter reading of the three values
    would say.
    """
    from core import recommendations as recs
    verdict = recs.RECOMMENDED if recommended else recs.NOT_RECOMMENDED
    _, tempers = recs.qualified(APP, verdict, axes)
    rung = recs.support(verdict, tempers)
    if rung == recs.SUPPORTIVE:
        return "SO" if tempers else "S"
    return {recs.LIMITED_SUPPORT: "L", recs.NOT_SUPPORTIVE: "N"}.get(rung)


def set_level(ab, code, *, actor):
    """Store ``code`` on one antibody. Returns whether its level changed.

    Both axes go through ``outcomes.record`` and the flag through
    ``Antibody.save``, so the judgement history and the cross-site rule see it
    exactly as they see a press on Judge outcomes. The axes are recorded even
    where they already hold the value: that is what stamps the judgement as
    made now, which is how the page knows the blot has been checked.
    """
    if code not in LEVELS:
        raise ValueError(f"“{code}” is not one of the four results.")
    recommended, detects, selective = LEVELS[code]["stores"]
    axes = outcome_svc.for_gene(ab.target_id, APP).get(ab.pk)
    if axes is None:
        raise ValueError(f"{ab.catalogue_number} has no published western "
                         "blot figure, so there is nothing to judge.")
    before = level_of(getattr(ab, outcome_svc.REC_FIELD[APP]), axes)
    with transaction.atomic(using=DB):
        outcome_svc.record(ab.pk, APP, "detects", detects, actor=actor)
        outcome_svc.record(ab.pk, APP, "selective", selective, actor=actor)
        if getattr(ab, outcome_svc.REC_FIELD[APP]) != recommended:
            setattr(ab, outcome_svc.REC_FIELD[APP], recommended)
            ab.save(using=DB)
    return before != code


# --- the blind reads -------------------------------------------------------

_cache = {"mtime": None, "doc": None}


def _doc():
    """The readings file, re-read only when it changes. Missing is empty."""
    try:
        mtime = READS_PATH.stat().st_mtime
    except OSError:
        return {"reads": {}}
    if _cache["mtime"] != mtime:
        _cache["doc"] = json.loads(READS_PATH.read_text())
        _cache["mtime"] = mtime
    return _cache["doc"]


def reads():
    """``{antibody_id: read}`` — every blot the readers have been through."""
    return {int(k): v for k, v in (_doc().get("reads") or {}).items()}


def gene_sizes(gene):
    """Where the readers put this gene's protein, in kDa — the sizes at which
    most of them saw a band clearly lost on at least two of its blots. Empty
    for a gene read a blot at a time, or one with no size that recurs."""
    return list(((_doc().get("genes") or {}).get(gene) or {})
                .get("target_kda") or [])


def _read_at(read):
    """When the blot was read, as an aware datetime (or ``None``)."""
    raw = read.get("read_at") or read.get("read_on")
    if not raw:
        return None
    try:
        when = datetime.datetime.fromisoformat(raw)
    except ValueError:
        return None
    if timezone.is_naive(when):
        when = timezone.make_aware(when, datetime.timezone.utc)
    return when


def read_for(ab, gene, all_reads=None):
    """This antibody's read as the page draws it, or ``None``.

    The file is keyed on the antibody's id and **confirmed by gene and
    catalogue number**: an id that now names something else is a read of a
    different blot, and is left out rather than drawn under the wrong figure.
    """
    read = (all_reads if all_reads is not None else reads()).get(ab.pk)
    if read is None:
        return None
    if (read.get("catalogue"), read.get("gene")) != (ab.catalogue_number, gene):
        return None
    code = read.get("level")
    levels = list(read.get("levels") or [])
    return {
        "level": code,
        "label": LEVELS[code]["label"] if code in LEVELS else "",
        "tone": LEVELS[code]["tone"] if code in LEVELS else "",
        "levels": [LEVELS[c]["label"] for c in levels if c in LEVELS],
        # Two readers agreeing, a third deciding, or three different answers.
        "how": ("no_majority" if code not in LEVELS else
                "agreed" if len(set(levels)) == 1 else "third"),
        "seen": read.get("seen") or "",
        "seen_by_each": list(read.get("seen_by_each") or []),
        "unsure": int(read.get("unsure") or 0),
        "readers": len(levels),
        # "gene": read beside the gene's other blots. "alone": the first
        # reads, a blot at a time, which is how CTSB came out wrong.
        "context": read.get("context") or "alone",
    }


def _checked(review, read):
    """Has a person set this blot's result since it was read?"""
    when = _read_at(read) if read else None
    if review is None or when is None or not review.assessed_at:
        return False
    # A management command's own stamp is not a person looking at the blot.
    if (review.assessed_by or "").startswith(("script:", "command:")):
        return False
    return review.assessed_at >= when


def gene_state(target):
    """Every published western blot on a gene, with its level and its read.

    ``[{"ab": Antibody, "axes": …, "image": PublicationImage, "now": code,
    "read": {...} or None, "agrees": bool or None, "checked": bool}]`` — the
    one list behind the cards, the gene's counts and the bulk press, so the
    number on the button and the rows it writes cannot disagree.
    """
    by_ab = outcome_svc.for_gene(target.pk, APP)
    if not by_ab:
        return []
    images = {img.antibody_id: img for img in PublicationImage.objects.using(DB)
              .filter(application_type=APP, antibody_id__in=list(by_ab))}
    reviews = {r.antibody_id: r for r in AntibodyOutcome.objects.using(DB)
               .filter(application_type=APP, antibody_id__in=list(by_ab))}
    all_reads = reads()
    rows = []
    for ab in (Antibody.objects.using(DB).select_related("company", "target")
               .filter(pk__in=list(by_ab)).order_by("catalogue_number", "pk")):
        axes = by_ab[ab.pk]
        now = level_of(getattr(ab, outcome_svc.REC_FIELD[APP]), axes)
        read = read_for(ab, target.gene_name, all_reads)
        rows.append({
            "ab": ab, "axes": axes, "image": images.get(ab.pk), "now": now,
            "read": read,
            "agrees": (None if read is None or not read["level"]
                       else read["level"] == now),
            "checked": _checked(reviews.get(ab.pk), all_reads.get(ab.pk)),
        })
    return rows


#: What the page draws: only the blots the readers read differently from the
#: public page (the owner's request, 5 Dec 2026 — that is the work), or all.
DIFFER, ALL = "differ", "all"


def differs(row):
    """Did the readers make this blot something other than what is published?
    Three readers giving three answers counts: that one is a person's call."""
    return bool(row["read"]) and row["agrees"] is not True


def in_scope(rows, scope, keep=()):
    """The rows a view of the page holds. ``keep`` is the antibodies set this
    visit: agreeing with the readers ends the difference, and a card that
    left the screen at the press could not be corrected."""
    if scope != DIFFER:
        return rows
    keep = set(keep)
    return [r for r in rows if differs(r) or r["ab"].pk in keep]


def to_accept(rows):
    """The rows one "agree with the readers" press writes: read, with a
    result, and not yet checked. Whether each *changes* is ``not agrees``."""
    return [r for r in rows
            if r["read"] and r["read"]["level"] and not r["checked"]]


def counts(rows):
    """What a gene's header prints — every number from the one list."""
    read = [r for r in rows if r["read"]]
    return {
        "figures": len(rows),
        "read": len(read),
        "not_read": len(rows) - len(read),
        "differ": sum(1 for r in read if r["agrees"] is False),
        "no_majority": sum(1 for r in read if not r["read"]["level"]),
        "checked": sum(1 for r in read if r["checked"]),
        "to_check": sum(1 for r in read if not r["checked"]),
    }


def gene_list():
    """Every gene with a blot the readers have been through, for the picker.

    ``[{"gene", "figures", "read", "differ", "differ_any", "to_check"}]``,
    most left to check first. ``differ`` is the blots read differently from
    the public page that nobody has checked yet; ``differ_any`` counts the
    checked ones too, so a gene stays listed once its differences are looked
    at. Batched: the query count does not grow with the genes.
    """
    all_reads = reads()
    if not all_reads:
        return []
    by_gene = outcome_svc.by_gene(APP)
    wanted = {gene: axes for gene, axes in by_gene.items()
              if any(ab_id in all_reads for ab_id in axes)}
    ids = [ab_id for axes in wanted.values() for ab_id in axes]
    abs_ = {a.pk: a for a in Antibody.objects.using(DB).filter(pk__in=ids)}
    reviews = {r.antibody_id: r for r in AntibodyOutcome.objects.using(DB)
               .filter(application_type=APP, antibody_id__in=ids)}
    out = []
    for gene, axes_by_ab in wanted.items():
        n_read = differ = differ_any = to_check = 0
        for ab_id, axes in axes_by_ab.items():
            ab = abs_.get(ab_id)
            read = read_for(ab, gene, all_reads) if ab else None
            if read is None:
                continue
            n_read += 1
            now = level_of(getattr(ab, outcome_svc.REC_FIELD[APP]), axes)
            checked = _checked(reviews.get(ab_id), all_reads.get(ab_id))
            if read["level"] != now:
                differ_any += 1
            if not checked:
                to_check += 1
                if read["level"] != now:
                    differ += 1
        out.append({"gene": gene, "figures": len(axes_by_ab), "read": n_read,
                    "differ": differ, "differ_any": differ_any,
                    "to_check": to_check})
    out.sort(key=lambda g: (g["to_check"] == 0, -g["differ"], g["gene"].upper()))
    return out
