"""Move usage rows already counted as outside reach over to our own use.

    python manage.py reclassify_own_usage                         # dry run
    python manage.py reclassify_own_usage --apply
    python manage.py reclassify_own_usage --move 2026-12-16 antibodies_feed 50
    python manage.py reclassify_own_usage --move 2026-12-16 antibodies_feed 50 --apply

From 21 Dec 2026 the counters mark our own scripts as they count them
(`core/internal_callers.py`). This is the half that cannot happen by itself:
the rows written before.

**MCP rows are reclassified by name.** A row's client is stored, so every row
whose client is one of ours and is not yet marked internal is marked, merged
into its internal twin where one exists (the unique key includes `internal`).

**A keyless API row cannot be reclassified by name**, because it never stored
one: it is the day's total for every keyless caller of that endpoint. How many
of those requests were ours is known only from somewhere else — Render's access
log — so `--move DATE ENDPOINT COUNT` takes a number a person read off that log
and moves exactly that many from the day's keyless row to an internal one. It
refuses a count larger than the row holds, and never touches a keyed row.

Dry run by default, both halves in one transaction on ``academy_db``.
"""
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import router, transaction
from django.db.models import F

from core import internal_callers
from core.models import ApiUsageDay, McpUsageDay


class Command(BaseCommand):
    help = ("Move usage already counted as outside reach to our own use: MCP "
            "rows from our own scripts by name, and a stated number of keyless "
            "API requests per --move. Dry run unless --apply.")

    def add_arguments(self, parser):
        parser.add_argument(
            '--move', nargs=3, action='append', default=[],
            metavar=('DATE', 'ENDPOINT', 'COUNT'),
            help="Move COUNT keyless requests to ENDPOINT on DATE (YYYY-MM-DD) "
                 "to our own use. Repeatable.")
        parser.add_argument('--apply', action='store_true',
                            help="Write the changes. Without it, nothing is.")

    def handle(self, *args, move, apply, **options):
        moves = [self._parse_move(*m) for m in move]
        using = router.db_for_write(ApiUsageDay)
        with transaction.atomic(using=using):
            self._mcp(apply)
            for day, endpoint, count in moves:
                self._move_keyless(day, endpoint, count, apply)
            if not apply:
                transaction.set_rollback(True, using=using)
        self.stdout.write(
            "Applied." if apply else "Dry run — nothing written. Add --apply.")

    # ── MCP ────────────────────────────────────────────────────────────────

    def _mcp(self, apply):
        rows = [r for r in McpUsageDay.objects.filter(internal=False)
                if internal_callers.is_ours(r.client)]
        if not rows:
            self.stdout.write("MCP: no rows from our own scripts left to mark.")
            return
        total = sum(r.count for r in rows)
        self.stdout.write(f"MCP: {len(rows)} row(s), {total} call(s), to mark "
                          "as ours:")
        for r in rows:
            self.stdout.write(f"  {r.date} {r.tool} — {r.client}: {r.count}")
            if not apply:
                continue
            twin = McpUsageDay.objects.filter(
                date=r.date, tool=r.tool, client=r.client, internal=True)
            if twin.update(count=F('count') + r.count):
                r.delete()
            else:
                r.internal = True
                r.save(update_fields=['internal'])

    # ── API, keyless ───────────────────────────────────────────────────────

    def _parse_move(self, day, endpoint, count):
        try:
            day = date.fromisoformat(day)
        except ValueError:
            raise CommandError(f"--move: {day!r} is not a date, e.g. 2026-12-16.")
        try:
            count = int(count)
        except ValueError:
            raise CommandError(f"--move: {count!r} is not a whole number, e.g. 50.")
        if count < 1:
            raise CommandError("--move: COUNT must be at least 1.")
        return day, endpoint, count

    def _move_keyless(self, day, endpoint, count, apply):
        # A script is never the portal (the portal always sends a key), so the
        # requests sit on the row the counter wrote for a non-portal keyless
        # request: `via_portal` False, or blank on a row older than that column.
        source = (ApiUsageDay.objects
                  .filter(consumer__isnull=True, date=day, endpoint=endpoint,
                          internal=False)
                  .exclude(via_portal=True)
                  .order_by('via_portal').first())
        if source is None:
            raise CommandError(
                f"--move: no keyless row for {endpoint} on {day}. Check the "
                "endpoint is the URL name the usage download prints, e.g. "
                "antibodies_feed.")
        if source.count < count:
            raise CommandError(
                f"--move: the keyless {endpoint} row on {day} holds "
                f"{source.count} request(s); cannot move {count}.")
        self.stdout.write(
            f"API: move {count} of {source.count} keyless {endpoint} request(s) "
            f"on {day} to our own use (leaving {source.count - count}).")
        if not apply:
            return
        key = dict(consumer=None, date=day, endpoint=endpoint,
                   via_portal=source.via_portal, internal=True)
        if not ApiUsageDay.objects.filter(**key).update(
                count=F('count') + count):
            ApiUsageDay.objects.create(count=count, **key)
        if source.count == count:
            source.delete()
        else:
            ApiUsageDay.objects.filter(pk=source.pk).update(
                count=F('count') - count)
