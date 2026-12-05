"""Copy the blind readers' western blot readings into the database.

The readings live in two files in the repository; this brings the copy in
``WbBlindRead`` / ``WbBlindReading`` level with them
(``pipeline/services/wb_blind_store.py``). Dry-run by default.

    python manage.py store_wb_blind_reads            # say what would be written
    python manage.py store_wb_blind_reads --apply    # write it
"""
from django.core.management.base import BaseCommand

from pipeline.services import wb_blind_store


class Command(BaseCommand):
    help = ("Copy the blind readers' western blot readings from the "
            "repository's files into the database. Dry-run by default.")

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true",
                            help="write the rows (without it, nothing is "
                                 "written)")

    def handle(self, *args, **opts):
        found = wb_blind_store.plan()
        self.stdout.write(
            f"On file: {found['on_file']} blots, "
            f"{found['readings_on_file']} readings. "
            f"In the database: {found['stored']} blots.")
        self.stdout.write(
            f"To write: {len(found['new'])} new, "
            f"{len(found['changed'])} changed. "
            f"To remove (no longer on file): {len(found['gone'])}.")
        if found["current"]:
            self.stdout.write("The database copy is level with the files.")
            return
        if not opts["apply"]:
            self.stdout.write("Dry run: nothing written. Add --apply.")
            return
        done = wb_blind_store.apply(stamp=found["stamp"])
        self.stdout.write(self.style.SUCCESS(
            f"Wrote {done['written']} blots and {done['readings']} readings; "
            f"removed {done['removed']}. In the database now: "
            f"{done['stored']} of {done['on_file']} on file."))
