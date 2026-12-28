"""Apply a reviewed list of ratings that move because a rating's definition changed.

    python manage.py apply_definition_ratings bin/ip_rerating/OGA_IP_FC_rating_changes_final.csv
    python manage.py apply_definition_ratings <file> --apply --changes 184

Written for the owner's immunoprecipitation and flow cytometry rules of
28 Dec 2026 (`core/recommendations.py::IP_RESULT_MEANINGS` and
``FC_RESULT_MEANINGS``). The file is the CSV the owner settled: one row per
result, with ``application``, ``antibody_id``, ``gene``, ``catalogue_number``,
``rating_today`` and ``new_rating``.

**A row is applied only where the result still reads what the file says it
read.** A live value that differs was changed by somebody since the review, so
it is refused by name and left alone. A row already at its new rating is
counted, not rewritten, so a second run changes nothing.

**Manufacturers are not emailed about these** (owner, 28 Dec 2026). Every write
is logged inside ``judgement_log.definition_change``, which is what
``core/supplier_digest.py`` reads to leave them out of the weekly update.

A figure still in the review queue keeps its rating on the queued row, which is
what release will write to the antibody; a queued re-crop of a published
figure is moved with it, or releasing it would put the old rating back.

Dry-run by default. ``--apply`` needs ``--changes``, the count the dry run
printed, and writes everything in one transaction after reading each result
back.
"""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import recommendations as R
from pipeline import saved_by
from pipeline.models import Antibody, PendingPublicationImage, PublicationImage
from pipeline.services import judgement_log, review
from pipeline.services import outcomes as outcome_svc

DB = "pipeline_db"
BACKGROUND = "Supportive, with non-specific background"
COLUMNS = ("application", "antibody_id", "gene", "catalogue_number",
           "rating_today", "new_rating")

#: What each rating stores: the supportive flag, and the axis beside it.
STORES = {
    "IP": {"Supportive": (True, {"enriches": "yes"}),
           R.LIMITED_WORDS: (False, {"enriches": "yes"}),
           "Not supportive": (False, {"enriches": "no"})},
    "FC": {"Supportive": (True, {"background": "no"}),
           BACKGROUND: (True, {"background": "yes"}),
           R.LIMITED_WORDS: (False, {"detects": "yes"}),
           "Not supportive": (False, {"detects": "no"})},
}


def rating(application, flag, axes):
    """The rating a result has now, in the file's words."""
    if flag:
        background = ((axes or {}).get("background") or {}).get("value")
        return (BACKGROUND if application == "FC" and background == "yes"
                else "Supportive")
    if outcome_svc.capability(axes, application) == outcome_svc.YES:
        return R.LIMITED_WORDS
    return "Not supportive"


def read(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise CommandError(f"Could not read {path}: {exc}")
    if not rows:
        raise CommandError(f"{path} lists no ratings.")
    missing = [c for c in COLUMNS if c not in rows[0]]
    if missing:
        raise CommandError(f"{path} has no column called {', '.join(missing)}.")
    return rows


def _live(pairs):
    """``{(application, antibody_id): (flag, axes, queued rows)}`` for the
    results that have a figure, published or waiting for review."""
    ids = defaultdict(set)
    for application, pk in pairs:
        ids[application].add(pk)
    out = {}
    for application, pks in ids.items():
        flags = dict(Antibody.objects.using(DB).filter(pk__in=pks)
                     .values_list("pk", outcome_svc.REC_FIELD[application]))
        axes = outcome_svc.for_antibodies(pks, application)
        published = set(PublicationImage.objects.using(DB)
                        .filter(application_type=application, antibody_id__in=pks)
                        .values_list("antibody_id", flat=True))
        queued = defaultdict(list)
        for item in PendingPublicationImage.objects.using(DB).filter(
                application_type=application, antibody_id__in=pks,
                status=review.PENDING):
            queued[item.antibody_id].append(item)
        for pk in published | set(queued):
            flag = (flags.get(pk) if pk in published
                    else any(i.recommended for i in queued[pk]))
            out[application, pk] = (pk in published, bool(flag),
                                    axes.get(pk) or {}, queued.get(pk, []))
    return out


def plan(rows):
    """``(changes, already, refused)`` — reads only."""
    parsed, refused, seen = [], [], set()
    for r in rows:
        application = (r["application"] or "").strip()
        # The export puts an apostrophe before a value a spreadsheet would run.
        catalogue = r["catalogue_number"] or ""
        if catalogue[:1] == "'" and catalogue[1:2] in tuple("=+-@"):
            catalogue = catalogue[1:]
        label = f"{r['gene']} {catalogue} {application}"
        raw = (r["antibody_id"] or "").strip()
        if application not in STORES:
            refused.append((label, f"“{application}” is not "
                                   f"{' or '.join(STORES)}"))
        elif not raw.isdigit():
            refused.append((label, f"“{raw}” is not an antibody id"))
        elif r["new_rating"] not in STORES[application]:
            refused.append((label, f"“{r['new_rating']}” is not a rating for "
                                   f"{application}"))
        elif (application, int(raw)) in seen:
            refused.append((label, "listed twice in the file"))
        else:
            seen.add((application, int(raw)))
            parsed.append((application, int(raw), r["gene"], catalogue,
                           r["rating_today"], r["new_rating"], label))

    antibodies = {a.pk: a for a in Antibody.objects.using(DB)
                  .select_related("target").filter(pk__in=[p[1] for p in parsed])}
    live = _live([(p[0], p[1]) for p in parsed])
    changes, already = [], []
    for application, pk, gene, catalogue, today, new, label in parsed:
        ab = antibodies.get(pk)
        if ab is None:
            refused.append((label, f"no antibody with id {pk}"))
            continue
        on_file = (ab.target.gene_name if ab.target_id else "") or ""
        if (on_file, ab.catalogue_number or "") != (gene, catalogue):
            refused.append((label, f"id {pk} is {on_file} {ab.catalogue_number} "
                                   "on file, not what the file names"))
            continue
        if (application, pk) not in live:
            refused.append((label, f"has no {application} figure, published or "
                                   "waiting for review"))
            continue
        published, flag, axes, queued = live[application, pk]
        now = rating(application, flag, axes)
        want_flag, want_axes = STORES[application][new]
        stale = [i for i in queued if bool(i.recommended) != want_flag]
        if now == new and not stale:
            already.append(label)
        elif now not in (today, new):
            refused.append((label, f"changed since the review: the file says "
                                   f"{today}, it now reads {now}"))
        else:
            changes.append({"ab": ab, "application": application, "label": label,
                            "published": published, "flag": flag, "axes": axes,
                            "queued": queued, "now": now, "new": new,
                            "want_flag": want_flag, "want_axes": want_axes})
    return changes, already, refused


def write(changes, *, name, actor):
    """Write the plan in one transaction, then read every result back."""
    with transaction.atomic(using=DB), judgement_log.definition_change(name):
        for c in changes:
            ab, application = c["ab"], c["application"]
            for axis, value in c["want_axes"].items():
                if ((c["axes"].get(axis) or {}).get("value") or "") != value:
                    outcome_svc.record(ab.pk, application, axis, value, actor=actor)
            if c["queued"]:
                review.set_recommended(c["queued"], c["want_flag"], actor=actor)
            if c["published"] and c["flag"] != c["want_flag"]:
                # Read again: one antibody can be here for IP and for flow, and
                # a stale copy would save the other flag back.
                fresh = Antibody.objects.using(DB).get(pk=ab.pk)
                setattr(fresh, outcome_svc.REC_FIELD[application], c["want_flag"])
                fresh.save(using=DB)
        after = _live([(c["application"], c["ab"].pk) for c in changes])
        wrong = [c["label"] for c in changes
                 if rating(c["application"],
                           *after[c["application"], c["ab"].pk][1:3]) != c["new"]]
        if wrong:
            raise CommandError("Nothing was written: these did not read back as "
                               f"the file says: {', '.join(wrong)}")


class Command(BaseCommand):
    help = ("Apply a reviewed list of ratings that move because a rating's "
            "definition changed. Dry-run unless --apply.")

    def add_arguments(self, parser):
        parser.add_argument("path", help="The CSV of settled ratings.")
        parser.add_argument("--apply", action="store_true",
                            help="Write. Without it, nothing is written.")
        parser.add_argument("--changes", type=int,
                            help="The number of changes the dry run printed.")

    def handle(self, *args, **options):
        path = Path(options["path"])
        rows = read(path)
        changes, already, refused = plan(rows)
        out = self.stdout.write
        out(f"{len(rows)} rating(s) in {path.name}:")
        for c in changes:
            where = "" if c["published"] else "  (waiting for review)"
            out(f"  {c['label']:<40} {c['now']} -> {c['new']}{where}")
        out(f"\n  will change               {len(changes)}")
        for (application, now, new), n in sorted(Counter(
                (c["application"], c["now"], c["new"]) for c in changes).items()):
            out(f"    {application}: {now} -> {new}: {n}")
        out(f"  already as the file says  {len(already)}")
        if refused:
            out(self.style.WARNING(f"  refused, left as they are {len(refused)}"))
            for label, why in refused:
                out(self.style.WARNING(f"    {label}: {why}"))

        if not options["apply"]:
            out(self.style.WARNING(
                "\nDry run: nothing was changed. To write: --apply "
                f"--changes {len(changes)}"))
            return
        if options["changes"] is None:
            raise CommandError("--apply needs --changes, the number the dry run "
                               f"printed (now {len(changes)}).")
        if options["changes"] != len(changes):
            raise CommandError(
                f"Nothing was written: there are now {len(changes)} changes, not "
                f"{options['changes']}. Read the dry run again.")
        if not changes:
            out("\nNothing to change.")
            return
        write(changes, name=path.stem,
              actor=saved_by.current() or "command:apply_definition_ratings")
        out(self.style.SUCCESS(f"\nChanged {len(changes)} rating(s). "
                               "Manufacturers are not emailed about these."))

        from OGA_website import edge_cache
        purged, note = edge_cache.purge_public_pages()
        out((self.style.SUCCESS if purged else self.style.WARNING)("\n" + note))
