"""One annotation round, in pieces small enough to restart: search, then build.

    python -I bin/europepmc/round.py search  --index index.json --cache CACHE --out DIR
    python -I bin/europepmc/round.py build   --index index.json --cache CACHE \
        (--new DIR/new_papers.json | --citeab DIR/citeab_papers.json) --out ROWS.json [--screen]

`search` asks the annotations API and NCBI for every OGA antibody's RRID,
one-product catalogue number and Cell Signaling bare number, and writes
  new_papers.json     {pmid: [terms]} -- papers CiteAb does not list
  citeab_papers.json  [pmid]          -- papers CiteAb lists, printing an OGA
                                         antibody CiteAb does not credit to them
  no_pmid.json        [pmcid]         -- PMC articles with no PubMed id
`build` builds ONLY those papers, never the whole snapshot, so an upload
carries one round and nothing else (a resubmission replaces each article it
carries). A CiteAb paper's row is rebuilt whole -- its live marks and the new
ones -- because the upload replaces the article; compare it with a build on
the live code first (compare_live.py). --no-fetch never downloads, which is
what the live-code build wants (it reads the texts the first build cached).

Everything Europe PMC answers is cached in CACHE, so a run killed part-way
(a cloud session's background task dies at two hours) resumes where it was:
run it again. A full text Europe PMC refuses with a 500 is retried for ~2 min
each time; --skip-failed LOG... reads earlier logs and gives up on those at once."""
import argparse, collections, json, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core import europepmc_annotations as E  # noqa: E402
from core import europepmc_discovery as D  # noqa: E402

p = argparse.ArgumentParser()
p.add_argument("step", choices=("search", "build"))
p.add_argument("--index", required=True); p.add_argument("--cache", required=True)
p.add_argument("--out", required=True)
p.add_argument("--new"); p.add_argument("--citeab")
p.add_argument("--screen", action="store_true")
p.add_argument("--no-fetch", action="store_true")
p.add_argument("--skip-failed", nargs="*", default=[])
p.add_argument("--workers", type=int, default=4)
a = p.parse_args()
art = json.loads(E.ARTEFACT.read_text())
index = json.loads(Path(a.index).read_text())
snap = art["by_pmid"]

if a.step == "search":
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    found = D.discover(index, a.cache, snapshot=snap, bare_numbers=True)
    (out / "new_papers.json").write_text(json.dumps(found["by_pmid"]))
    (out / "no_pmid.json").write_text(json.dumps(found["no_pmid"]))
    # CiteAb papers the search found, kept only where the paper prints an OGA
    # antibody CiteAb does not credit to it (otherwise nothing would change).
    term_rrid = {}
    for key, (kind, r) in E.unattributed_keys(index, bare_numbers=True).items():
        if kind == "unattributed_rrid":
            term_rrid[r["rrid"]] = r["rrid"]
        elif kind == "unattributed" and key[0] == "id":
            term_rrid[r["catalogue"]] = r["rrid"]
        elif kind == "unattributed_bare" and key[0] == "id":
            term_rrid[D.BARE_TERM_PREFIX + r["catalogue"]] = term_rrid[r["catalogue"] + "S"] = r["rrid"]
    cached = json.loads((Path(a.cache) / "discovery.json").read_text())
    hits = collections.defaultdict(set)
    for k, ids in cached["answers"].items():
        src, term = k.split("|", 1)
        if src in D.SOURCES and term in term_rrid:
            for f in ids:
                pmid = f["pmid"] or cached["pmids_of"].get(f["pmcid"], "")
                if pmid in snap:
                    hits[pmid].add(term_rrid[term])
    citeab = sorted(pm for pm, rs in hits.items()
                    if rs - set(E.unpack(art["papers"][snap[pm]], art["rrids"], art.get("tokens") or [])))
    (out / "citeab_papers.json").write_text(json.dumps(citeab))
    print(f"new papers {len(found['by_pmid']):,}; CiteAb papers with an uncredited antibody "
          f"{len(citeab):,}; PMC articles with no PubMed id {len(found['no_pmid']):,}; "
          f"questions failed {len(found['failures'])} (run again to retry)")
    sys.exit(0)

failed = set()
for log in a.skip_failed:
    failed |= set(re.findall(r"(PMC\d+): full text failed", Path(log).read_text()))

def fetch(pmcid, email):
    if a.no_fetch:
        raise OSError("not fetched (--no-fetch)")
    if pmcid in failed:
        raise OSError("refused on an earlier run")
    return E.full_text(pmcid, email)

kw = dict(workers=a.workers, bare_numbers=True, fetch=fetch, sleep=lambda s: time.sleep(min(s, 2)))
if a.new:
    built = dict(art, by_pmid={}, by_doi={})
    kw["discovered"] = json.loads(Path(a.new).read_text())
    if a.screen:
        kw["screen"] = E.ncbi_full_texts
elif a.citeab:
    papers = json.loads(Path(a.citeab).read_text())
    built = dict(art, by_pmid={pm: snap[pm] for pm in papers if pm in snap}, by_doi={})
else:
    sys.exit("build needs --new or --citeab")
rows, report = E.build(built, index, "<provider>", E.Cache(a.cache), **kw)
E.print_report(report)
Path(a.out).write_text(json.dumps(rows, ensure_ascii=False))
Path(a.out).with_suffix(".report.json").write_text(json.dumps(report, default=str))
print("rows written:", len(rows), "| validation problems:", sum(len(E.validate_row(r)) for r in rows))
