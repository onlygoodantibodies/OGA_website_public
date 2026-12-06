"""Drop what the readers judged wrong or unsure, set the provider, validate,
and write the submission bundle. Uploads nothing.

    python -I bin/europepmc/finalize.py OUT_STEM ROWS.json [ROWS2.json ...] \
        --checked DIR [--checked DIR2 ...] [--provider "Only Good Antibodies"]

Each --checked DIR is a triage.py output with verdicts*.json beside it. Then
send the bundle with `python -m core.europepmc_annotations --submit-file`."""
import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core import europepmc_annotations as E  # noqa: E402

p = argparse.ArgumentParser()
p.add_argument("stem"); p.add_argument("rows", nargs="+")
p.add_argument("--checked", action="append", default=[])
p.add_argument("--provider", default="Only Good Antibodies")
a = p.parse_args()
drop = set()
for d in map(Path, a.checked):
    marks = json.loads((d / "marks.json").read_text())
    verdicts = {}
    for f in sorted(d.glob("verdicts*.json")):
        verdicts.update(json.loads(f.read_text()))
    groups = json.loads((d / "groups.json").read_text())
    unread = [k for k in groups["residue"] + groups["sample"] if str(k) not in verdicts]
    if unread:
        sys.exit(f"{d}: {len(unread)} marks were never read (keys {unread[:5]} ...); nothing written")
    for k, v in verdicts.items():
        if v["v"] != "right":
            m = marks[int(k)]
            drop.add((m["src"], m["id"], m["position"], m["exact"], m["uri"]))
rows, seen = [], set()
for f in a.rows:
    for r in json.loads(Path(f).read_text()):
        if (r["src"], r["id"]) in seen:
            sys.exit(f"{r['src']} {r['id']} is in two files; an upload replaces an article whole")
        seen.add((r["src"], r["id"]))
        keep = [x for x in r["anns"] if (r["src"], r["id"], x["position"], x["exact"], x["tags"][0]["uri"]) not in drop]
        if keep:  # an article left with nothing is left out: a file cannot empty one
            rows.append(dict(r, provider=a.provider, anns=keep))
problems = [(r["id"], q) for r in rows for q in E.validate_row(r, a.provider)]
if problems:
    sys.exit(f"{len(problems)} problems, e.g. {problems[:3]}; nothing written")
for w in E.write_files(rows, Path(a.stem).parent, Path(a.stem).name):
    print(w, w.stat().st_size)
print(len(rows), "articles,", sum(len(r["anns"]) for r in rows), "marks;", len(drop), "dropped by the readers")
