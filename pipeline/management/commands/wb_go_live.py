"""Go-live for the western blot's three results — the data half, in one act.

Dry-run by default: prints how many held decisions there are, how many of
those change a published result, how many middle-result blots still carry
the recommended flag, and the problems that would be left held. With
``--apply`` it writes both, refusing if the numbers it was given are not the
numbers it finds now:

    manage.py wb_go_live
    manage.py wb_go_live --apply --held 202 --changes 109 --flags 312 --actor <your name>

What it does not do, because each is its own step in the `wb-rating` skill's
go-live list: the backup before it (`production-data` skill), setting
``OGA_WB_THREE_RESULTS=1`` on the services after it, the Academy module
reload, and purging the edge cache once the new instance is live.

Owner, 5 Dec 2026: review everything, then make it public in one go; the
middle result is its own category and nothing is recommended.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from pipeline.services import wb_levels


class Command(BaseCommand):
    help = "Write the held western blot decisions and clear the middle-result flags."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true",
                            help="Write. Without it, nothing is written.")
        parser.add_argument("--held", type=int,
                            help="The held count the dry run printed.")
        parser.add_argument("--changes", type=int,
                            help="How many of those change a result, as printed.")
        parser.add_argument("--flags", type=int,
                            help="The middle-result flag count, as printed.")
        parser.add_argument("--actor", default="",
                            help="Who is pressing it, for decisions with no decider.")

    def handle(self, *args, apply=False, held=None, changes=None, flags=None,
               actor="", **options):
        manifest = wb_levels.held_manifest()
        n = wb_levels.held_counts(manifest)
        middle = wb_levels.middle_flags()
        out = self.stdout.write
        out(f"Held decisions to write: {n['held']}, of which {n['changes']} "
            "change a published result.")
        for r in manifest:
            if r["problem"]:
                out(f"  left held: {r['problem']}")
        out(f"Middle-result blots still carrying the recommended flag: "
            f"{len(middle)} (not counting held ones).")
        for ab in middle[:20]:
            out(f"  {ab.target} {ab.catalogue_number}")
        if len(middle) > 20:
            out(f"  … and {len(middle) - 20} more")
        if not apply:
            out(self.style.WARNING(
                "Dry run — nothing written. To write: --apply "
                f"--held {n['held']} --changes {n['changes']} "
                f"--flags {len(middle)} --actor <you>"))
            return
        if None in (held, changes, flags):
            raise CommandError("--apply needs --held, --changes and --flags, "
                               "as the dry run printed them.")
        if not actor:
            raise CommandError("--apply needs --actor, the person pressing it.")
        with transaction.atomic(using=wb_levels.DB):
            done = wb_levels.apply_held(actor=actor, consented=(held, changes))
            cleared = wb_levels.clear_middle_flags(actor=actor, consented=flags)
        out(self.style.SUCCESS(
            f"Written: {done['applied']} held decisions ({done['changed']} "
            f"changed a result) and {cleared} middle-result flags cleared. "
            f"{len(done['left'])} left held."))
        out("Next: set OGA_WB_THREE_RESULTS=1 on OGA_website and OGA_MCP, "
            "reload Academy module 3, then purge the edge cache.")
