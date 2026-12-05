"""Western blot results on the owner's rule, and the blind reads against it.

A published western blot is one of three results, decided by what the
knockout removes and what stays (owner, 4 and 5 Dec 2026):

==========================  ===================================================
Supportive                  a distinct band is lost; everything that stays is
                            faint
Other bands present,        a distinct band is lost, and something clear
interpret data with care    stays, whatever its strength
Not supportive              no band is clearly lost: nothing changes, the
                            change is uncertain, a band is only reduced on a
                            blot where that cannot be read as the target, or
                            the lost band cannot be picked out among the others
==========================  ===================================================

**The middle result was two until the evening of 5 Dec 2026** — *Supportive,
other bands present* and *Limited support*, split on whether a band that
stays was weaker or stronger than the lost one. The owner merged them: the
line separated blots that are the same picture, and "we don't recommend
anyway". **The public pages still print the two old wordings**, because they
are derived from the recommendation flag, so a blot is in the middle result
here whichever of the two it prints as, and a press on the middle result
records the two axes and **leaves the flag as it is**. One public wording
for the middle result is a change to ``core/recommendations.py`` and every
surface that reads it, and has not been made.

**A press on the check page is held, not written** (owner, 5 Dec 2026): the
owner reviews every blot the readers read differently and then makes all of
it public in one go, so ``hold`` stores a decision in ``WbHeldDecision``,
which no public reader looks at, and ``apply_held`` is the one place a held
decision becomes the antibody's stored result (through ``set_level``, so the
judgement history sees it). Until then the page compares the readers with
*the decision, where there is one, else the public page*.

**Faint signal left in the knockout lane is not another band** (owner, 5 Dec
2026, after checking ARID1A): how much of it shows depends on the exposure,
so "other bands present" needs a band that is clear in its own right.

**A gene is read whole** (owner, 5 Dec 2026): the readers see every blot of a
gene side by side before reading any one, because the antibodies that work
show where the target runs. ``gene_sizes`` is where they put it.

**A result is three stored values and nothing new** — the recommendation flag
and the two axes Judge outcomes already sets — so no public reader changes.
``LEVELS`` is the one place that says which three.

**The blind reads are a file, not a table** (``pipeline/data/
wb_blind_reads.json``). Two fresh readers who are not told the product look at
each blot and record what they see; ``bin/wb_rating/blind_read/`` turns that
into a result by code and writes the file. Nothing in it is applied by itself:
the page at ``/pipeline/outcomes/wb-check/`` draws each gene's blots beside
what the readers made of them, and a person presses the result.

**Checked is a decision made after the read.** A blot counts as checked once
a person has decided its result after it was read: a held decision's
``decided_at``, or, for the presses made before decisions were held,
``AntibodyOutcome.assessed_at``, against the read's ``read_at``. Agreeing
with what is already published is a decision too.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from pipeline.models import (Antibody, AntibodyOutcome, PublicationImage,
                             WbHeldDecision)
from pipeline.services import outcomes as outcome_svc
from pipeline.services import wb_consistency

DB = "pipeline_db"
APP = "WB"

READS_PATH = Path(__file__).resolve().parent.parent / "data" / "wb_blind_reads.json"

#: What "interpret data with care" asks of a person using the antibody, in
#: the owner's words (5 Dec 2026). Kept as one sentence of its own so the
#: public wording, when the middle result gets one, can say the same thing.
CARE = ("Interpreting with care means any or all of: making sure the band "
        "you are reading is the right one; using a meaningful control such "
        "as a knockout or knockdown; and, when quantifying, allowing for the "
        "other proteins the antibody detects, which can confound the "
        "semi-quantitative methods often used.")

#: The three, best-supported first. ``stores`` is (recommended, detects,
#: selective) — the same three ``apply_wb_judgements`` writes. The middle
#: result stores the flag off (owner, 5 Dec 2026: it is its own category and
#: nothing is recommended), and is told apart from *Not supportive* by its
#: axes; ``recommendations.support`` reads it as ``OTHER_BANDS`` once the
#: switch is on. Until 5 Dec this was ``None``, "leave the flag".
LEVELS = {
    "S": {
        "label": "Supportive",
        "tone": "supportive",
        "stores": (True, "yes", "yes"),
        "means": "A distinct band is lost in the knockout, and everything "
                 "that stays is faint. Faint signal is ignored: how much of "
                 "it a blot shows depends on the exposure.",
    },
    "O": {
        "label": "Other bands present, interpret data with care",
        "tone": "caveat",
        "stores": (False, "yes", "no"),
        "means": "A distinct band is lost in the knockout, and something "
                 "clear stays, whatever its strength. The antibody detects "
                 "the target. " + CARE,
    },
    "N": {
        "label": "Not supportive",
        "tone": "not-supportive",
        "stores": (False, "no", "no"),
        "means": "No band is clearly lost: nothing changes, the change is "
                 "uncertain, a band is only reduced on a blot where that "
                 "cannot be read as the target, or the lost band cannot be "
                 "picked out among the others.",
    },
}
ORDER = ("S", "O", "N")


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
    # "Supportive, but not selective" and "Limited support" are one result.
    if rung == recs.SUPPORTIVE:
        return "O" if tempers else "S"
    return {recs.LIMITED_SUPPORT: "O", recs.NOT_SUPPORTIVE: "N"}.get(rung)


def set_level(ab, code, *, actor):
    """Store ``code`` on one antibody. Returns whether its level changed.

    Both axes go through ``outcomes.record`` and the flag through
    ``Antibody.save``, so the judgement history and the cross-site rule see it
    exactly as they see a press on Judge outcomes. The axes are recorded even
    where they already hold the value: that is what stamps the judgement as
    made now, which is how the page knows the blot has been checked.
    """
    if code not in LEVELS:
        raise ValueError(f"“{code}” is not one of the three results.")
    recommended, detects, selective = LEVELS[code]["stores"]
    if recommended is None:
        recommended = getattr(ab, outcome_svc.REC_FIELD[APP])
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


# --- decisions held until go-live -------------------------------------------

def held(ids=None):
    """``{antibody_id: WbHeldDecision}`` — decided here, not yet made public."""
    qs = WbHeldDecision.objects.using(DB).filter(applied_at__isnull=True)
    if ids is not None:
        qs = qs.filter(antibody_id__in=list(ids))
    return {h.antibody_id: h for h in qs}


def _held_for(ab, gene, holding):
    """This antibody's held decision, or ``None``. Confirmed by gene and
    catalogue number like a read: a number that now names another antibody
    is not a decision about this blot."""
    h = holding.get(ab.pk)
    if h is None or h.level not in LEVELS:
        return None
    if (h.catalogue_number, h.gene) != (ab.catalogue_number, gene):
        return None
    return h


def hold(ab, code, *, actor):
    """Record a person's decision on one blot. **Nothing public changes.**

    Returns whether the decision differs from what the public page says now,
    which is whether go-live will change a published result. Asks the
    cross-site rule the eventual write will ask, so a decision that could not
    be applied is refused when it is made.
    """
    if code not in LEVELS:
        raise ValueError(f"“{code}” is not one of the three results.")
    axes = outcome_svc.for_gene(ab.target_id, APP).get(ab.pk)
    if axes is None:
        raise ValueError(f"{ab.catalogue_number} has no published western "
                         "blot figure, so there is nothing to judge.")
    from pipeline.services import ownership
    refused = ownership.refusal_now({ab.site_id}, action="judge",
                                    su_verb="judge")
    if refused:
        raise ValueError(refused)
    gene = ab.target.gene_name if ab.target_id else ""
    WbHeldDecision.objects.using(DB).update_or_create(
        antibody_id=ab.pk,
        defaults={"catalogue_number": ab.catalogue_number or "", "gene": gene,
                  "level": code, "decided_by": actor or "",
                  "decided_at": timezone.now(), "applied_at": None})
    return level_of(getattr(ab, outcome_svc.REC_FIELD[APP]), axes) != code


def held_manifest():
    """Every held decision against what is public now — what go-live writes.

    ``[{"held": row, "ab": Antibody or None, "now": code, "to": code,
    "changes": bool, "problem": sentence or ""}]``. A decision whose antibody
    has gone, now names something else, or has no published western blot is
    listed with the reason and is not written.
    """
    holding = held()
    if not holding:
        return []
    axes_by_ab, gene_of = {}, {}
    for gene, by_ab in outcome_svc.by_gene(APP).items():
        for ab_id, axes in by_ab.items():
            axes_by_ab[ab_id], gene_of[ab_id] = axes, gene
    abs_ = {a.pk: a for a in Antibody.objects.using(DB)
            .select_related("target").filter(pk__in=list(holding))}
    out = []
    for h in sorted(holding.values(),
                    key=lambda h: (h.gene.upper(), h.catalogue_number.upper())):
        ab, now, problem = abs_.get(h.antibody_id), None, ""
        name = f"{h.gene} {h.catalogue_number}".strip()
        if ab is None:
            problem = f"{name} is no longer on file."
        elif h.antibody_id not in axes_by_ab:
            problem = f"{name} has no published western blot now."
        elif (h.catalogue_number, h.gene) != (ab.catalogue_number,
                                             gene_of[h.antibody_id]):
            problem = (f"{name} was decided as that antibody, and its record "
                       f"now reads {gene_of[h.antibody_id]} "
                       f"{ab.catalogue_number}.")
        elif h.level not in LEVELS:
            problem = f"{name} holds “{h.level}”, which is not a result."
        else:
            now = level_of(getattr(ab, outcome_svc.REC_FIELD[APP]),
                           axes_by_ab[h.antibody_id])
        out.append({"held": h, "ab": ab, "now": now, "to": h.level,
                    "changes": not problem and now != h.level,
                    "problem": problem})
    return out


def middle_flags():
    """Published western blots in the middle result that still carry the
    recommended flag — what go-live clears beside the held decisions.

    ``[Antibody]``, ordered by gene. These are the blots the public page
    prints as *Supportive — detects the target, but is not selective*; under
    the three results they are *Other bands present*, and a flag left on them
    would keep western blot on the gene page's "supports" list.
    """
    holding = held()
    field = outcome_svc.REC_FIELD[APP]
    ids = [i for by_ab in outcome_svc.by_gene(APP).values()
           for i, axes in by_ab.items()
           if i not in holding and outcome_svc.binary_of(
               (axes.get("selective") or {}).get("value")) == outcome_svc.NO]
    out = Antibody.objects.using(DB).select_related("target").filter(
        pk__in=ids, **{field: True})
    return sorted(out, key=lambda a: (str(a.target), a.catalogue_number))


def clear_middle_flags(*, actor, consented=None):
    """Take the flag off every blot ``middle_flags`` lists, in one go.

    ``consented`` is the count the caller was shown; a different count
    refuses the whole set. Through ``set_level(…, "O")``, so the judgement
    history records each one and its two axes are stored as an outcome row —
    which is what ``recommendations.curated_q`` reads to keep the gene's other
    figures from reading *Not tested* once no flag is left. Returns the
    number cleared.
    """
    rows = middle_flags()
    if consented is not None and consented != len(rows):
        raise ValueError(
            f"There are now {len(rows)} middle-result blots carrying the "
            f"flag, not {consented}. Nothing was written.")
    with transaction.atomic(using=DB):
        for ab in rows:
            set_level(ab, "O", actor=actor)
    return len(rows)


def review_counts():
    """``(read, changed)`` — published western blots the readers read, and
    how many of those the final result differs from the readers' on: the
    person overriding the readers (86 of 1,777 at go-live, 5 Dec 2026). Read
    from the live results, for the manufacturers' announcement."""
    rds = reads()
    axes = {i: a for g in outcome_svc.by_gene(APP).values() for i, a in g.items()}
    flags = dict(Antibody.objects.using(DB).filter(pk__in=list(rds))
                 .values_list("pk", outcome_svc.REC_FIELD[APP]))
    read = [i for i in rds if i in axes and rds[i].get("level")]
    changed = [i for i in read if level_of(flags.get(i), axes[i]) != rds[i]["level"]]
    return len(read), len(changed)


def held_counts(manifest=None):
    """``{"held", "changes", "problems"}`` — the numbers a go-live prints."""
    rows = held_manifest() if manifest is None else manifest
    return {"held": sum(1 for r in rows if not r["problem"]),
            "changes": sum(1 for r in rows if r["changes"]),
            "problems": sum(1 for r in rows if r["problem"])}


def apply_held(*, actor, consented=None):
    """Go-live: write every held decision onto its antibody, in one go.

    ``consented`` is ``(held, changes)`` as the caller was shown them; a set
    that moved since is refused whole. Each decision is written as its
    decider's (``set_level``), stamped applied, and one that cannot be
    written is named and left held. Returns ``{"applied", "changed",
    "left": [sentences]}``. **This is the act that changes public results**:
    the caller clears the edge cache afterwards.
    """
    rows = held_manifest()
    n = held_counts(rows)
    if consented is not None and tuple(consented) != (n["held"], n["changes"]):
        raise ValueError(
            f"The held decisions have changed since they were counted: there "
            f"are now {n['held']}, of which {n['changes']} change a published "
            "result. Nothing was written.")
    applied = changed = 0
    with transaction.atomic(using=DB):
        for r in rows:
            if r["problem"]:
                continue
            h = r["held"]
            if set_level(r["ab"], h.level, actor=h.decided_by or actor):
                changed += 1
            h.applied_at = timezone.now()
            h.save(using=DB, update_fields=["applied_at"])
            applied += 1
    return {"applied": applied, "changed": changed,
            "left": [r["problem"] for r in rows if r["problem"]]}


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
        # One reader who was sure, two readers agreeing, a third deciding,
        # or three different answers.
        "how": ("no_majority" if code not in LEVELS else
                "one" if len(levels) == 1 else
                "agreed" if len(set(levels)) == 1 else "third"),
        "seen": read.get("seen") or "",
        "seen_by_each": list(read.get("seen_by_each") or []),
        "unsure": int(read.get("unsure") or 0),
        "readers": len(levels),
        # Why a person is asked to look, from what the readers recorded
        # (``rule.reasons``, written into the file by collect.py).
        "reasons": list(read.get("reasons") or []),
        # "gene": read beside the gene's other blots. "alone": the first
        # reads, a blot at a time, which is how CTSB came out wrong.
        "context": read.get("context") or "alone",
    }


def _checked(review, read, held_row=None):
    """Has a person decided this blot's result since it was read? Either a
    decision held here, or (before decisions were held) one written straight
    onto the antibody."""
    when = _read_at(read) if read else None
    if when is not None and held_row is not None \
            and held_row.decided_at >= when:
        return True
    if review is None or when is None or not review.assessed_at:
        return False
    # A management command's own stamp is not a person looking at the blot.
    if _by_script(review):
        return False
    return review.assessed_at >= when


def _by_script(review):
    """Was the published judgement written by a script or a command, with no
    person looking at the blot?"""
    return bool(review) and (review.assessed_by or "").startswith(
        ("script:", "command:"))


def why_review(now, read, review=None):
    """Why this blot is in front of a person, as sentences the page prints.

    First what only the page knows — how the readers' result compares with
    the published one, and whether a person ever set the published one — then
    what the readers recorded (``read["reasons"]``). Empty for a blot read the
    same as published with nothing remarked on.
    """
    if not read:
        return []
    out, code = [], read["level"]
    if code in ORDER and now in ORDER and code != now:
        steps = ORDER.index(now) - ORDER.index(code)
        way = "better" if steps > 0 else "worse"
        if abs(steps) == 1:
            out.append(f"The readers' result is one step {way} than the "
                       "published one.")
        else:
            out.append(f"The readers' result is two steps {way} than the "
                       f"published one ({LEVELS[now]['label']} to "
                       f"{LEVELS[code]['label']}). A jump that size is "
                       "yours to decide by eye.")
    elif code in ORDER and now not in ORDER:
        out.append("The public page gives this blot no result of the three.")
    if out and _by_script(review):
        out.append("The published result was set by a script, not by a "
                   "person looking at the blot.")
    if read.get("how") == "third":
        out.append("The readers disagreed with each other on the result ("
                   + "; ".join(read.get("levels") or []) + "). The "
                   "majority's is shown; a blot they split on is yours to "
                   "call.")
    return out + list(read.get("reasons") or [])


def gene_state(target):
    """Every published western blot on a gene, with its level and its read.

    ``[{"ab": Antibody, "axes": …, "image": PublicationImage, "now": code,
    "held": code or None, "read": {...} or None, "agrees": bool or None,
    "checked": bool, "why": [sentence, …]}]`` — the one list behind the cards, the gene's counts
    and the bulk press, so the number on the button and the rows it writes
    cannot disagree. ``now`` is the public page; ``agrees`` compares the
    readers with the held decision where there is one, else with ``now``.
    """
    by_ab = outcome_svc.for_gene(target.pk, APP)
    if not by_ab:
        return []
    images = {img.antibody_id: img for img in PublicationImage.objects.using(DB)
              .filter(application_type=APP, antibody_id__in=list(by_ab))}
    reviews = {r.antibody_id: r for r in AntibodyOutcome.objects.using(DB)
               .filter(application_type=APP, antibody_id__in=list(by_ab))}
    all_reads = reads()
    holding = held(by_ab)
    rows = []
    for ab in (Antibody.objects.using(DB).select_related("company", "target")
               .filter(pk__in=list(by_ab)).order_by("catalogue_number", "pk")):
        axes = by_ab[ab.pk]
        now = level_of(getattr(ab, outcome_svc.REC_FIELD[APP]), axes)
        read = read_for(ab, target.gene_name, all_reads)
        h = _held_for(ab, target.gene_name, holding)
        stands = h.level if h else now
        rows.append({
            "ab": ab, "axes": axes, "image": images.get(ab.pk), "now": now,
            "held": h.level if h else None,
            "read": read,
            "agrees": (None if read is None or not read["level"]
                       else read["level"] == stands),
            "checked": _checked(reviews.get(ab.pk), all_reads.get(ab.pk), h),
            "why": why_review(now, read, reviews.get(ab.pk)),
        })
    return rows


def reference(rows, limit=2):
    """The gene's clearest blots, shown beside the ones being judged (owner,
    5 Dec 2026: "review screens need to show example of best blot or 2").

    A blot that stands as Supportive, that both readers called Supportive
    without a third, and whose figure is on file; the ones the readers were
    sure of and had no reason to flag come first. A gene with none answers
    an empty list, and the page says so instead of showing a weaker blot as
    the example."""
    def clean(row):
        read = row["read"]
        return (row["image"] is not None and (row["held"] or row["now"]) == "S"
                and bool(read) and read["level"] == "S"
                and read["how"] in ("agreed", "one"))
    best = sorted(
        (r for r in rows if clean(r)),
        key=lambda r: (r["read"]["unsure"], len(r["read"]["reasons"]),
                       "Nothing clear stays" not in r["read"]["seen"],
                       (r["ab"].catalogue_number or "").upper(), r["ab"].pk))
    return best[:limit]


#: What the page draws: only the blots the readers read differently from the
#: public page (the owner's request, 5 Dec 2026 — that is the work), or all.
DIFFER, ALL = "differ", "all"


def would_change(row):
    """Would taking the readers' result change what the public page says?"""
    return bool(row["read"]) and bool(row["read"]["level"]) \
        and row["read"]["level"] != row["now"]


def split(row):
    """Did the readers disagree with each other on this blot, so that a third
    decided, while the majority's result is what stands? Nobody has decided
    it since. These are hard calls and the owner asked to be shown them
    (5 Dec 2026), though nothing about the public page would change. Not the
    blots the readers agreed on and were merely unsure of: "if they were all
    unsure but match my existing read, I don't need to look again"."""
    read = row["read"]
    return (bool(read) and read["how"] == "third" and row["agrees"] is True
            and not row["checked"])


def differs(row):
    """Is this blot in front of a person? Either the readers made it
    something other than what is published, or other than what a person has
    since decided; or the readers disagreed with each other (``split``).
    Three readers giving three answers counts: that one is a person's call.
    A blot decided the readers' way still differs from the public page until
    go-live, so it stays in the list, drawn as decided."""
    if not row["read"]:
        return False
    return (row["agrees"] is not True or row["read"]["level"] != row["now"]
            or split(row))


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
        "differ": sum(1 for r in read if would_change(r)),
        "no_majority": sum(1 for r in read if not r["read"]["level"]),
        # Same result as stands, and the readers disagreed on the way to it.
        "split": sum(1 for r in read if split(r)),
        "held": sum(1 for r in rows if r["held"]),
        "checked": sum(1 for r in read if r["checked"]),
        "to_check": sum(1 for r in read if not r["checked"]),
    }


def gene_list():
    """Every gene with a blot the readers have been through, for the picker.

    ``[{"gene", "figures", "read", "differ", "differ_any", "split",
    "to_check", "consistency"}]``, genes with a consistency point nobody has
    looked at first (``wb_consistency``), then most left to check. ``split`` is the blots the
    readers disagreed with each other on whose majority result is what
    stands, not yet decided by a person (``split`` above). ``differ`` is the blots read differently from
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
    holding = held(ids)
    out = []
    for gene, axes_by_ab in wanted.items():
        n_read = differ = differ_any = to_check = n_split = 0
        for ab_id, axes in axes_by_ab.items():
            ab = abs_.get(ab_id)
            read = read_for(ab, gene, all_reads) if ab else None
            if read is None:
                continue
            n_read += 1
            now = level_of(getattr(ab, outcome_svc.REC_FIELD[APP]), axes)
            h = _held_for(ab, gene, holding)
            stands = h.level if h else now
            checked = _checked(reviews.get(ab_id), all_reads.get(ab_id), h)
            # Read differently from the public page: a decision that agrees
            # with the readers keeps the gene listed, as "reviewed".
            if read["level"] != now or read["level"] != stands:
                differ_any += 1
            if not checked:
                to_check += 1
                if read["level"] != stands:
                    differ += 1
                elif read["how"] == "third":
                    n_split += 1
        out.append({"gene": gene, "figures": len(axes_by_ab), "read": n_read,
                    "differ": differ, "differ_any": differ_any,
                    "split": n_split, "to_check": to_check,
                    "consistency": wb_consistency.open_count(gene, holding)})
    out.sort(key=lambda g: (not g["consistency"], g["to_check"] == 0,
                            -(g["differ"] + g["split"]), g["gene"].upper()))
    return out
