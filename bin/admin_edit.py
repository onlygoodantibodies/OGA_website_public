"""Change a field or two on a few live records through Django admin, as the
session's superuser.

For the small fixes that have no loader and no board cell, the owner has
approved this route, and only for those (6 Dec 2026). The first use ticked
``never_released`` on two antibodies. Signs in with
``OGA_TEST_USERNAME`` / ``OGA_TEST_PASSWORD`` (the cloud environment's settings,
never the chat) and drives the live admin change form, so ``Model.save`` runs
exactly as it does for a person: ownership, saved-by stamps and the judgement
log all apply.

Four things hold it:
  * **Dry run by default.** It reads every record and prints what it would
    change; ``--apply`` saves.
  * **``--expect`` is required, per field set.** The record must still hold the
    value you read before the decision, or it is skipped and named. Same
    rule as the loaders: never overwrite an edit made since. Check an
    identifying field too (``catalogue_number=…``), so a mistyped pk refuses.
  * **Publishing tables are refused.** Only ``review.release`` may write a
    public figure (CLAUDE.md), so the admin pages for them are not driven.
  * **The edge cache is purged after a save**, since an admin save, unlike the
    loaders, does not purge it. Skip that with ``--no-purge`` for a field no
    public page reads.

Record what was changed in DUPLICATE_ANTIBODY_FINDINGS.md, as for any live
write (the ``production-data`` skill).

    python bin/admin_edit.py pipeline.antibody 4560 4561 \\
        --expect "4560:catalogue_number=100 000m" \\
        --expect "4561:catalogue_number=100 000p" \\
        --expect out_of_market=false --expect never_released=false \\
        --set never_released=true            # then the same with --apply

``--expect`` and ``--set`` take ``field=value``; a checkbox's value is
``true``/``false``. With several pks, an ``--expect`` on an identifying field
can be given per record as ``pk:field=value``.
"""
import argparse
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SITE = "https://onlygoodantibodies.co.uk"
#: Admin pages this script will not drive (app_label.model).
REFUSED = {
    "pipeline.publicationimage": "only review.release writes a public figure",
    "pipeline.pendingpublicationimage": "staged by the cropper, released on the review queue",
    "pipeline.ihcfigure": "only ihc_figures.release writes a public IHC figure",
    "pipeline.pendingihcfigure": "staged by the cropper, released on the review queue",
}
BOOL = {"true": True, "false": False}


def _pairs(items, pks):
    """``[pk:]field=value`` → {pk: {field: value}}; no pk means every pk."""
    out = {pk: {} for pk in pks}
    for item in items or []:
        key, sep, value = item.partition("=")
        if not sep:
            sys.exit(f"{item!r}: expected field=value")
        pk, colon, field = key.rpartition(":")
        targets = [int(pk)] if colon else pks
        for p in targets:
            if p not in out:
                sys.exit(f"{item!r}: {p} is not one of the pks given")
            out[p][field] = value
    return out


def _read(page, field):
    el = page.locator(f"#id_{field}")
    if el.count() != 1:
        raise LookupError(f"no editable field {field!r} on this admin page")
    if el.get_attribute("type") == "checkbox":
        return "true" if el.is_checked() else "false"
    return el.input_value()


def _write(page, field, value):
    el = page.locator(f"#id_{field}")
    if el.get_attribute("type") == "checkbox":
        if value.lower() not in BOOL:
            raise ValueError(f"{field} is a tick box: true or false, not {value!r}")
        el.set_checked(BOOL[value.lower()])
    elif el.evaluate("e => e.tagName") == "SELECT":
        el.select_option(value)
    else:
        el.fill(value)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("model", help="app_label.model, e.g. pipeline.antibody")
    ap.add_argument("pks", nargs="+", type=int)
    ap.add_argument("--expect", action="append", required=True,
                    help="[pk:]field=value the record must hold now")
    ap.add_argument("--set", action="append", required=True, dest="sets",
                    help="field=value to write")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--no-purge", action="store_true")
    args = ap.parse_args()

    model = args.model.lower()
    if model in REFUSED:
        sys.exit(f"{model}: refused — {REFUSED[model]}")
    if "." not in model:
        sys.exit("model must be app_label.model")
    expects = _pairs(args.expect, args.pks)
    sets = _pairs(args.sets, args.pks)

    from playwright.sync_api import sync_playwright
    from live_check import launch, sign_in

    app, name = model.split(".", 1)
    saved = 0
    with sync_playwright() as pw:
        browser = launch(pw)
        page = browser.new_page()
        sign_in(page, SITE, os.environ["OGA_TEST_USERNAME"],
                os.environ["OGA_TEST_PASSWORD"])
        for pk in args.pks:
            page.goto(f"{SITE}/admin/{app}/{name}/{pk}/change/", timeout=60000)
            if "/admin/login" in page.url:
                sys.exit("admin refused the account (is it still staff?)")
            if page.locator("#id_" + next(iter(sets[pk]))).count() == 0:
                print(f"{model} {pk}: no such record, or the field is not "
                      f"editable in admin — skipped")
                continue
            now = {f: _read(page, f) for f in {**expects[pk], **sets[pk]}}
            wrong = {f: (v, now[f]) for f, v in expects[pk].items()
                     if now[f] != v}
            print(f"{model} {pk}: now " + ", ".join(f"{f}={v!r}" for f, v in now.items()))
            if wrong:
                for f, (want, got) in wrong.items():
                    print(f"  skipped: {f} is {got!r}, expected {want!r}")
                continue
            change = {f: v for f, v in sets[pk].items() if now[f] != v}
            if not change:
                print("  already as asked")
                continue
            print("  will set " + ", ".join(f"{f}={v!r}" for f, v in change.items()))
            if not args.apply:
                continue
            for f, v in change.items():
                _write(page, f, v)
            page.click("input[name=_continue]")
            page.wait_for_load_state()
            errors = [t.strip() for t in page.locator(".errornote, .errorlist").all_text_contents()]
            if errors:
                print("  NOT saved: " + " | ".join(errors))
                continue
            after = {f: _read(page, f) for f in change}
            print("  saved: " + ", ".join(f"{f}={v!r}" for f, v in after.items()))
            saved += 1
        browser.close()

    if not args.apply:
        print("DRY RUN — nothing saved. Re-run with --apply.")
    elif saved and not args.no_purge:
        subprocess.run([sys.executable, os.path.join(os.path.dirname(
            os.path.abspath(__file__)), "cloudflare_purge.py")], check=False)


if __name__ == "__main__":
    main()
