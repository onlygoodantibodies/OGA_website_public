"""Sort a build's marks by how sure they are, and cut the hand-reading chunks.

    python -I bin/europepmc/triage.py ROWS.json OUT_DIR --index index.json \
        --synonyms synonyms.json --cache CACHE_DIR [--base LIVE_ROWS.json] \
        [--sample 80] [--chunks 2]

Writes OUT_DIR/marks.json (every new mark, with its full sentence and tier),
OUT_DIR/groups.json (which keys are read in full and which are the sample) and
OUT_DIR/chunk1.json ... for the readers (HAND_CHECK.md).

--base is a build of the same articles on the live code: a mark it already
holds (same prefix, exact, postfix and link) is not new, so it is not read
again. The tiers: an RRID; the target named within 80 characters; the supplier
named; neither. Everything with no target nearby is read in full, plus a random
sample of the rest -- 5 Dec 2026: 62 of about 1,070 marks with no target nearby
were wrong or unsure (6%), against 3 of 510 sampled confident ones (under 1%)."""
import argparse, json, random, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core import europepmc_annotations as E  # noqa: E402

p = argparse.ArgumentParser()
p.add_argument("rows"); p.add_argument("out")
p.add_argument("--index", required=True); p.add_argument("--synonyms", required=True)
p.add_argument("--cache", required=True); p.add_argument("--base")
p.add_argument("--sample", type=int, default=80); p.add_argument("--chunks", type=int, default=2)
a = p.parse_args()
out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
index = json.loads(Path(a.index).read_text())
syn = json.loads(Path(a.synonyms).read_text())
by_tag = {f"{x['s']} Cat# {x['n']}, RRID:{r}": (r, x) for r, x in index["antibodies"].items()}
cache = E.Cache(a.cache)
key = lambda x: (x["prefix"], x["exact"], x["postfix"], x["tags"][0]["uri"])
base = {}
if a.base:
    for r in json.loads(Path(a.base).read_text()):
        base[(r["src"], r["id"])] = {key(x) for x in r["anns"]}

_pat = {}
def names_gene(gene, text):
    if gene not in _pat:
        ws = {gene} | set(syn.get(gene, []))
        ws = sorted((w for w in ws if len(w) >= 3 or w.lower() in ("p53", "p62")), key=len, reverse=True)
        alts = [r"[\s\-]?".join(map(re.escape, re.sub(r"[\s\-]", "", w))) for w in ws]
        _pat[gene] = re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(alts) + r")(?![a-z0-9])", re.I)
    return bool(_pat[gene].search(text))

sentences = {}
def sentence_of(pmcid, position):
    if pmcid not in sentences:
        path = cache.text_path(pmcid)
        sentences[pmcid] = [s for _, t in E.sections_from_jats(path.read_text())
                            for s in E.sentences(t)] if path.exists() else []
    n = int(position.split(".")[0]); ss = sentences[pmcid]
    return ss[n - 1] if 0 < n <= len(ss) else None

marks = []
for row in json.loads(Path(a.rows).read_text()):
    for x in row["anns"]:
        if key(x) in base.get((row["src"], row["id"]), ()):
            continue
        rrid, ab = by_tag[x["tags"][0]["name"]]
        local = x["prefix"] + x["exact"] + x["postfix"]
        sent = sentence_of(row["id"], x["position"]) if row["src"] == "PMC" else None
        if not sent or x["exact"] not in sent:
            sent = local
        i = sent.find(x["exact"])
        near = names_gene(ab["g"], sent[max(0, i - 80): i + len(x["exact"]) + 80])
        is_rrid = bool(re.match(r"(?i)\s*(RRID:?\s*)?AB_\d+", x["exact"]))
        marks.append({"src": row["src"], "id": row["id"], "position": x["position"],
                      "exact": x["exact"], "uri": x["tags"][0]["uri"], "section": x["section"],
                      "rrid": rrid, "gene": ab["g"], "supplier": ab["s"], "catalogue": ab["n"],
                      "tier": "rrid" if is_rrid else ("target_near" if near else "residue"),
                      "sentence": sent[:600]})
residue = [i for i, m in enumerate(marks) if m["tier"] == "residue"]
confident = [i for i, m in enumerate(marks) if m["tier"] == "target_near"]
random.seed(len(marks))
sample = random.sample(confident, min(a.sample, len(confident)))
(out / "marks.json").write_text(json.dumps(marks, ensure_ascii=False))
(out / "groups.json").write_text(json.dumps({"residue": residue, "sample": sample}))
items = []
for i in residue + sample:
    m = marks[i]; s = m["sentence"]
    items.append({"key": i, "paper": m["id"], "section": m["section"],
                  "antibody": f"{m['supplier']} {m['catalogue']} (RRID {m['rrid']}), target gene {m['gene']}",
                  "target_names": sorted({m["gene"], *syn.get(m["gene"], [])}),
                  "context": s.replace(m["exact"], "[[" + m["exact"] + "]]", 1)})
items.sort(key=lambda x: (x["antibody"], x["paper"]))
per = -(-len(items) // max(a.chunks, 1)) or 1
for c in range(a.chunks):
    (out / f"chunk{c + 1}.json").write_text(json.dumps(items[c * per:(c + 1) * per], ensure_ascii=False, indent=0))
tiers = {t: sum(m["tier"] == t for m in marks) for t in ("rrid", "target_near", "residue")}
print(len(marks), "new marks", tiers, "| to read:", len(residue), "residue +", len(sample), "sampled")
