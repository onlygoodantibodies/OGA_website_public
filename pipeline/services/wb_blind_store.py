"""The blind readers' western blot readings, copied into the database.

The readers' work is two files in the repository: the settled results
(``pipeline/data/wb_blind_reads.json``) and what each reader recorded
(``wb_blind_observations.json``). The check page reads the first, and that
stays so: the files travel with the brief and the rule that made them.

The owner asked for the readings in PostgreSQL as well, each reader's own
description and everything they recorded as fields (5 Dec 2026), so they can
be searched and counted and are in the nightly backup. ``WbBlindRead`` is one
row a blot and ``WbBlindReading`` one row a reader. **This module is the one
writer, and the rows are a copy**: ``plan`` says how far the copy is behind
the files and ``apply`` brings it level. Nothing public reads either table,
and nothing here touches an antibody, an outcome or a held decision.

``plan → apply``, like the bulk paths. A deploy brings new files; the copy is
brought level by a superuser's press on the check page or by
``manage.py store_wb_blind_reads --apply``.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

from django.db import transaction
from django.utils import timezone

from pipeline.models import WbBlindRead, WbBlindReading
from pipeline.services import wb_levels

DB = "pipeline_db"

#: The observations file's name; it sits beside the results file.
OBS_NAME = "wb_blind_observations.json"

#: The reader's recorded answers that have a column of their own, as
#: ``(key in the file, field on WbBlindReading)``. Anything else a later brief
#: asks is still kept whole in ``observations``.
TEXT_FIELDS = (
    ("control", "control"), ("lost", "lost"), ("at_target", "at_target"),
    ("lost_strength", "lost_strength"), ("neighbour", "neighbour"),
    ("thin_beside", "thin_beside"), ("thin_elsewhere", "thin_elsewhere"),
    ("remaining", "remaining"),
    ("strongest_staying", "strongest_staying"), ("conf", "confidence"),
    ("r", "own_result"),
)
NUMBER_FIELDS = (("lost_kda", "lost_kda"),
                 ("thin_elsewhere_kda", "thin_elsewhere_kda"),
                 ("strongest_staying_kda", "strongest_staying_kda"))
YES_NO_FIELDS = (("shift_shared", "shift_shared"), ("distinct", "lost_band_distinct"),
                 ("faint_beside", "faint_beside"),
                 ("interpretable", "interpretable"))


def _files(reads_path=None, obs_path=None):
    """``{antibody id: (read entry, [each reader's observations])}``."""
    reads_path = reads_path or wb_levels.READS_PATH
    obs_path = obs_path or reads_path.parent / OBS_NAME
    if not reads_path.exists():
        # The public copy of the repository carries no readings.
        return {}
    reads = json.loads(reads_path.read_text())["reads"]
    obs = (json.loads(obs_path.read_text())["observations"]
           if obs_path.exists() else {})
    return {int(k): (entry, obs.get(k, [])) for k, entry in reads.items()}


def _fingerprint(entry, readings):
    blob = json.dumps([entry, readings], sort_keys=True).encode()
    return hashlib.sha1(blob).hexdigest()


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _when(text):
    try:
        return datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


def _reading_rows(read, entry, readings):
    """One ``WbBlindReading`` per reader, in reader order.

    The result, the composed sentence and the reader's own words come from
    the results file, where they were worked out; this module does not apply
    the rule a second time.
    """
    levels = entry.get("levels") or []
    seen = entry.get("seen_by_each") or []
    words = entry.get("why") or []
    rows = []
    for i in range(max(len(levels), len(readings))):
        obs = readings[i] if i < len(readings) else {}
        row = WbBlindReading(
            read=read, reader=i + 1,
            level=levels[i] if i < len(levels) else "",
            seen=seen[i] if i < len(seen) else "",
            description=(words[i] if i < len(words) else "")
            or str(obs.get("why") or ""),
            observations=obs)
        for key, field in TEXT_FIELDS:
            setattr(row, field, str(obs.get(key) or ""))
        for key, field in NUMBER_FIELDS:
            setattr(row, field, _number(obs.get(key)))
        for key, field in YES_NO_FIELDS:
            value = obs.get(key)
            setattr(row, field, value if isinstance(value, bool) else None)
        rows.append(row)
    return rows


def plan(reads_path=None, obs_path=None):
    """How the database copy stands against the files. Writes nothing.

    ``new`` are blots on file and not stored, ``changed`` blots whose stored
    copy is not what the files hold now, ``gone`` stored blots the files no
    longer hold. ``stamp`` names exactly that set, for ``apply`` to refuse a
    press whose preview has moved.
    """
    files = _files(reads_path, obs_path)
    prints = {k: _fingerprint(*v) for k, v in files.items()}
    stored = dict(WbBlindRead.objects.using(DB).values_list(
        "antibody_id", "fingerprint"))
    new = sorted(k for k in prints if k not in stored)
    changed = sorted(k for k in prints
                     if k in stored and stored[k] != prints[k])
    gone = sorted(k for k in stored if k not in prints)
    stamp = hashlib.sha1(json.dumps(
        [[k, prints[k]] for k in new + changed] + gone).encode()).hexdigest()
    return {
        "on_file": len(files),
        "readings_on_file": sum(
            max(len(e.get("levels") or []), len(r)) for e, r in files.values()),
        "stored": len(stored),
        "new": new, "changed": changed, "gone": gone,
        "to_write": len(new) + len(changed),
        "current": not (new or changed or gone),
        "stamp": stamp,
        "_files": files, "_prints": prints,
    }


def summary(found):
    """``plan``'s answer without the files themselves: what a page is sent."""
    return {k: (len(v) if k in ("new", "changed", "gone") else v)
            for k, v in found.items() if not k.startswith("_")}


class Moved(Exception):
    """The files or the stored copy changed between the preview and the
    press."""


def apply(stamp=None, reads_path=None, obs_path=None):
    """Bring the database copy level with the files.

    Only the two tables this module owns are written. A blot the files no
    longer hold has its copy removed, counted like the rest. ``stamp`` is the
    one ``plan`` gave the preview; a different set raises ``Moved``.
    """
    found = plan(reads_path, obs_path)
    if stamp is not None and stamp != found["stamp"]:
        raise Moved("The readings changed since this was counted.")
    files, prints = found["_files"], found["_prints"]
    now = timezone.now()
    written = readings = 0
    with transaction.atomic(using=DB):
        for ab_id in found["new"] + found["changed"]:
            entry, each = files[ab_id]
            read, _ = WbBlindRead.objects.using(DB).update_or_create(
                antibody_id=ab_id,
                defaults={
                    "catalogue_number": entry.get("catalogue") or "",
                    "gene": entry.get("gene") or "",
                    "level": entry.get("level") or "",
                    "seen": entry.get("seen") or "",
                    "reasons": entry.get("reasons") or [],
                    "control": entry.get("control") or "",
                    "context": entry.get("context") or "",
                    "brief": entry.get("brief"),
                    "unsure": entry.get("unsure") or 0,
                    "read_at": _when(entry.get("read_at")),
                    "stored_at": now,
                    "fingerprint": prints[ab_id],
                })
            WbBlindReading.objects.using(DB).filter(read=read).delete()
            rows = _reading_rows(read, entry, each)
            WbBlindReading.objects.using(DB).bulk_create(rows)
            written += 1
            readings += len(rows)
        removed = 0
        if found["gone"]:
            removed = len(found["gone"])
            WbBlindRead.objects.using(DB).filter(
                antibody_id__in=found["gone"]).delete()
    return {"written": written, "readings": readings, "removed": removed,
            "stored": WbBlindRead.objects.using(DB).count(),
            "on_file": found["on_file"]}
