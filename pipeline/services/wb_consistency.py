"""Where a person's western blot decisions on one gene may not agree.

The owner reviewed every blot the blind readers read differently from the
public page (5 Dec 2026) and said consistency within a gene is what matters.
A fresh reviewer per gene was then shown every blot of the gene with the
results as they stood, and asked only for blots that look alike in what
matters and were given different results. What it found is
``pipeline/data/wb_consistency_reviews.json``; this module is its one reader,
and the western blot check page puts each point to a person before go-live
(owner: "put the consistency reviews to me on the live site").

**A point decides nothing.** It names blots and says what the reviewer
would change; a result only moves when a person presses it on the check
page, and that press is held like any other (``wb_levels.hold``).

A point is *looked at* once a person has pressed a result on any blot in it
after the review was made, the same result included: the reviewer may be
wrong, and keeping every result is an answer.
"""
import datetime
import json
from pathlib import Path

from django.utils import timezone

PATH = Path(__file__).resolve().parent.parent / "data" / "wb_consistency_reviews.json"

_cache = {"mtime": None, "doc": None}


def _doc():
    """The file, re-read only when it changes. Missing is empty."""
    try:
        mtime = PATH.stat().st_mtime
    except OSError:
        return {"points": []}
    if _cache["mtime"] != mtime:
        _cache["doc"] = json.loads(PATH.read_text())
        _cache["mtime"] = mtime
    return _cache["doc"]


def _when(text):
    try:
        when = datetime.datetime.fromisoformat(str(text))
    except ValueError:
        return None
    if timezone.is_naive(when):
        when = timezone.make_aware(when, datetime.timezone.utc)
    return when


def points(gene=None):
    """Every point, or one gene's. Each is ``{"gene", "made_at", "blots":
    [{"id", "catalogue", "result"}], "alike", "difference", "odd_one_out",
    "would_expect", "confidence"}``; ``result`` is what stood when the
    reviewer looked. A point with a ``lead`` is not a reviewer's: it is
    something the owner said in words about one blot, put on the page so
    that the press is still theirs."""
    found = _doc().get("points") or []
    if gene is None:
        return list(found)
    return [p for p in found if p.get("gene", "").upper() == gene.upper()]


def ids(gene):
    """The antibodies in a gene's points: kept on screen while the points
    are, so a person can compare them."""
    return {b["id"] for p in points(gene) for b in p.get("blots") or []}


def looked_at(point, holding):
    """Has a person pressed a result on any blot of this point since the
    review was made? ``holding`` is ``wb_levels.held()``."""
    made = _when(point.get("made_at"))
    if made is None:
        return False
    for blot in point.get("blots") or []:
        h = holding.get(blot["id"])
        if h is not None and h.catalogue_number == blot.get("catalogue") \
                and h.decided_at >= made:
            return True
    return False


def open_count(gene, holding):
    """How many of a gene's points nobody has looked at yet."""
    return sum(1 for p in points(gene) if not looked_at(p, holding))


def for_page(gene, standing, holding):
    """A gene's points as the check page draws them. ``standing`` is
    ``{antibody_id: result code}`` as it stands now (held, else published).
    A blot no longer among the gene's published figures is left out and
    counted, so a point never names a blot the page cannot show."""
    out = []
    for p in points(gene):
        blots, gone = [], 0
        for b in p.get("blots") or []:
            if b["id"] not in standing:
                gone += 1
                continue
            blots.append({"id": b["id"], "catalogue": b.get("catalogue") or "",
                          "then": b.get("result") or "",
                          "stands": standing[b["id"]]})
        out.append({
            "blots": blots, "gone": gone,
            "lead": p.get("lead") or "",
            "alike": p.get("alike") or "",
            "difference": p.get("difference") or "",
            "odd_one_out": p.get("odd_one_out"),
            "would_expect": p.get("would_expect") or "",
            "confidence": p.get("confidence") or "",
            "looked_at": looked_at(p, holding),
        })
    return out
