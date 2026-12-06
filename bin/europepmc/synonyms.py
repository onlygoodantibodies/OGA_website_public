"""Every gene's other names, from UniProt, for reading marks by hand.

    python -I bin/europepmc/synonyms.py <index.json> <out synonyms.json>

The tiering in triage.py asks whether a mark's own sentence names the
antibody's target; "Nrf2" for NFE2L2 or "p62" for SQSTM1 only count if the
reader knows the other names. Reviewed human entries only."""
import json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

index = json.loads(Path(sys.argv[1]).read_text())
genes = sorted({a["g"] for a in index["antibodies"].values() if a.get("g")})
out = {}
for i in range(0, len(genes), 40):
    batch = genes[i:i + 40]
    q = "(" + " OR ".join(f"gene_exact:{g}" for g in batch) + ") AND organism_id:9606 AND reviewed:true"
    url = "https://rest.uniprot.org/uniprotkb/search?" + urllib.parse.urlencode(
        {"query": q, "fields": "gene_names,protein_name", "format": "tsv", "size": 500})
    text = ""
    for attempt in range(4):
        try:
            text = urllib.request.urlopen(url, timeout=60).read().decode()
            break
        except OSError:
            time.sleep(10 * (attempt + 1))
    for line in text.splitlines()[1:]:
        names, prot = line.split("\t")
        syms = names.split()
        g = next((s for s in syms if s in batch), None)
        if g:
            out.setdefault(g, set()).update(
                syms + [p.strip() for p in re.split(r"\s*\(|\)\s*", prot) if p.strip()])
    time.sleep(1)
for alias, g in (index.get("aliases") or {}).items():
    out.setdefault(g, set()).add(alias)
Path(sys.argv[2]).write_text(json.dumps({g: sorted(v) for g, v in out.items()}))
print(len(genes), "genes,", len(out), "with names")
