"""OGA's published results, saved as public files, and a local database made from them.

    python build_data.py fetch DIR            # save today's public files, with a manifest
    python build_data.py DIR DATABASE         # build the connector's database from them

The files are the public API's own replies, so nothing here reads or needs the live
database. Building ends by asking the connector's own code for every antibody's
result and comparing it with what the API published: any difference stops it.
"""
from __future__ import annotations

import collections
import gzip
import hashlib
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SITE = "https://onlygoodantibodies.co.uk"
FILES = {"antibodies.json": "/api/v1/antibodies/", "genes.json": "/api/v1/genes/",
         "index.json": "/extension/index.json"}
FLAGS = {"WB": "wb_recommended", "IP": "ip_recommended", "ICC-IF": "if_recommended",
         "FC": "fc_recommended", "IHC": "ihc_recommended"}


def fetch(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"fetched": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "files": {}}
    for name, path in FILES.items():
        request = urllib.request.Request(SITE + path, headers={
            "User-Agent": "evidence-trial/1.0", "Accept-Encoding": "gzip"})
        with urllib.request.urlopen(request, timeout=120) as reply:
            body = reply.read()
            if reply.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
        json.loads(body)
        (folder / name).write_bytes(body)
        manifest["files"][name] = {"from": SITE + path, "bytes": len(body),
                                   "sha256": hashlib.sha256(body).hexdigest()}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(json.dumps(manifest, indent=1))


def judgement(app, result, qualifier):
    """The stored judgement that makes the site's own code print this result."""
    if app == "WB":
        return {"supportive": {"detects": "yes", "selective": "yes"},
                "other_bands_present": {"detects": "yes", "selective": "no"},
                "not_supportive": {"detects": "no"}}[result]
    if app == "IP":
        return {"enriches": "no" if result == "not_supportive" else "yes"}
    if app == "FC":
        return {"detects": "no" if result == "not_supportive" else "yes",
                "background": "yes" if "background" in qualifier else ""}
    return {"selective": "no_selective_signal" if result == "not_supportive" else
            "strongly_selective" if "strongly" in qualifier else "selective"}


def build(folder, database):
    folder, database = Path(folder), Path(database).resolve()
    read = lambda name: json.loads((folder / name).read_text("utf-8"))
    for name, was in read("manifest.json")["files"].items():
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != was["sha256"]:
            sys.exit(f"{folder / name} has changed since it was saved.")
    database.parent.mkdir(parents=True, exist_ok=True)
    database.unlink(missing_ok=True)
    os.environ.update(PIPELINE_DATABASE_URL=f"sqlite:///{database}", DEBUG="True",
                      OGA_WB_THREE_RESULTS="1")
    os.environ.pop("MCP_READONLY_DATABASE_URL", None)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

    from mcp_servers.common import evidence, portal
    portal.setup()
    from django.conf import settings
    from django.core.management import call_command
    from django.db import transaction
    if Path(str(settings.DATABASES["pipeline_db"]["NAME"])) != database:
        sys.exit("Refusing to write: the settings point at another database.")
    call_command("migrate", database="pipeline_db", run_syncdb=True, verbosity=0,
                 interactive=False)
    from pipeline.models import (Antibody, AntibodyOutcome, Company, PublicationImage,
                                 Report, Target)

    rows, genes = read("antibodies.json")["antibodies"], read("genes.json")["genes"]
    names, published = collections.defaultdict(list), {}
    for alias, gene in read("index.json")["aliases"].items():
        names[gene].append(alias)
    with transaction.atomic("pipeline_db"):
        targets, companies = {}, {}
        for g in genes:
            targets[g["gene"]] = target = Target.objects.create(
                gene_name=g["gene"], aliases=", ".join(names[g["gene"]]))
            if g["f1000_report"]:
                Report.objects.create(target=target, f1000_doi=g["f1000_report"])
        for number, row in enumerate(rows):
            about = row["metadata"]
            supplier = about["supplier"] or "Not recorded"
            if supplier not in companies:
                companies[supplier] = Company.objects.create(name=supplier,
                                                             display_name=supplier)
            antibody = Antibody.objects.create(
                target=targets[row["gene"]], company=companies[supplier],
                catalogue_number=row["antibody_name"], lot_number=str(number),
                rrid=about["rrid"] or "", clone_id=about["clone_id"] or "",
                **{FLAGS[a]: r == "supportive" for a, r in row["oga_support"].items()})
            published[antibody.pk] = row["oga_support"]
            for figure in row["experiments"]:
                PublicationImage.objects.create(
                    antibody=antibody, application_type=figure["experiment_type"],
                    image="published/" + figure["image_url"].rsplit("/", 1)[-1])
            for app, result in row["oga_support"].items():
                if result != "not_tested":
                    AntibodyOutcome.objects.create(
                        antibody=antibody, application_type=app,
                        **judgement(app, result, row["oga_qualifiers"].get(app, "")))
    given = evidence._results(list(portal._published_antibodies()))
    wrong = [(pk, app, result, given.get(pk, {}).get("IF" if app == "ICC-IF" else app))
             for pk, results in published.items() for app, result in results.items()
             if given.get(pk, {}).get("IF" if app == "ICC-IF" else app) != result]
    if wrong or len(given) != len(published):
        sys.exit(f"{len(wrong)} results differ from the published ones: {wrong[:5]}")
    print(f"{len(published)} antibodies, {sum(map(len, published.values()))} results, "
          f"all as published. {database}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    fetch(sys.argv[2]) if sys.argv[1] == "fetch" else build(*sys.argv[1:])
