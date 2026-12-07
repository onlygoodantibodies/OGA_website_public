# How OGA's Europe PMC annotations are built

Only Good Antibodies marks antibodies in papers on Europe PMC: where a paper
prints the catalogue number, clone name or RRID of an antibody OGA has
characterised, the identifier is annotated and linked to OGA's published results for it
(provider *Only Good Antibodies*, type *antibody*, through Europe PMC's
Annotations API). The builder is `core/europepmc_annotations.py`; the search
is `core/europepmc_discovery.py`; the scripts here run one round.

## What gets marked

1. **Which antibodies** — those with a published OGA figure, from the public
   extension index (`/extension/index.json`).
2. **Which papers** — two sources:
   - **CiteAb's citation data**: papers CiteAb links to the antibody
     (`core/data/citeab_papers_*.json`).
   - **Searching**: Europe PMC's annotations API and NCBI's PMC full-text
     search, for each antibody's RRID, its catalogue number where only one
     product carries it, and Cell Signaling Technology's bare numbers. This
     finds papers CiteAb does not list, and CiteAb papers that print an OGA
     antibody CiteAb did not credit to them.
3. **Where** — only where the identifier is printed in text Europe PMC holds:
   the title and abstract, and the open-access full text. A paper whose text
   prints no identifier gets no mark. The identifier is the catalogue number,
   the RRID or the clone name — about one mark in ten of the 3 Dec load is on
   a clone (`D6H2L`, `DO-1`). A clone name is matched only for an antibody
   already linked to the paper, by CiteAb's list or by the search that found
   it; searching never finds a paper by clone name alone. A clone under four
   characters, or all digits and under six, is never matched
   (`is_distinctive_clone`).
4. **Checks on every identifier the citation data did not supply** — refused
   where its own clause names another supplier, or where the article never
   names the antibody's supplier, gene or clone. Numbers any supplier's
   numbering could produce (all-digit codes, and `MAB` codes, which R&D Systems
   and Millipore both use) need the supplier or the target named; a clone that
   is the catalogue number vouches for nothing.
5. **Read in context** — every mark whose sentence does not name the
   antibody's target nearby, plus a random sample of the rest, is read with its
   surrounding text by an AI model (Claude, one reader per batch, briefed with
   `HAND_CHECK.md`); marks judged wrong or unsure are dropped. On the 5 Dec
   2026 rounds 7.5% of
   the first group and 1.1% of the sampled rest were dropped. An RRID mark is
   kept as the author printed it.

A mark therefore means *this paper names this product here*, not necessarily
that the paper used it; CiteAb's links are meant as uses.

## The numbers (6 Dec 2026)

| Load | Papers | Marks | Source |
|---|---|---|---|
| 3 Dec 2026 | ~22,260 | 35,882 | CiteAb's citation data |
| 5 Dec 2026, round 1 | 3,952 new | 6,341 | searching, papers CiteAb does not list |
| | 50 new, 1,053 already marked | 653 new | searching, CiteAb papers missing an OGA antibody |
| 5 Dec 2026, round 2 | 510 new | 817 | searching, papers a lookup fault had left unread |
| **Total** | **about 26,800** | **about 43,700** | |

- The searches found about 31,000 candidate papers CiteAb does not list; most
  print no markable identifier in text Europe PMC holds (about 8,500 of the
  first round have no open-access full text there).
- Reading (5 Dec rounds): all 1,063 marks with no target named nearby were
  read, 80 dropped (7.5%); 560 of the rest were sampled, 6 dropped (1.1%). So
  1,623 of the 7,897 marks those rounds built were read (21%), and about 1,540
  of the ~43,700 live marks (3.5%) have been read. The 3 Dec load was not read
  systematically; it rests on CiteAb's links and the checks in point 4.
- Screening on NCBI's copy skipped 15,726 of 16,427 downloads; 30 of the
  skipped, built in full from Europe PMC's text, gave no mark.

## One round

```
python -I bin/europepmc/synonyms.py index.json synonyms.json
python -I bin/europepmc/round.py search --index index.json --cache cache --out found
python -I bin/europepmc/round.py build  --index index.json --cache cache --new found/new_papers.json --screen --out new.json
python -I bin/europepmc/round.py build  --index index.json --cache cache --citeab found/citeab_papers.json --out citeab.json
python -I bin/europepmc/compare_live.py citeab.json citeab_on_live_code.json   # must report lost 0
python -I bin/europepmc/triage.py new.json checked_new --index index.json --synonyms synonyms.json --cache cache
#   ... one reader per checked_new/chunkN.json, briefed with HAND_CHECK.md ...
python -I bin/europepmc/finalize.py out/oga_annotations.<date> new.json citeab.json --checked checked_new --checked checked_citeab
python -m core.europepmc_annotations --submit-file out/oga_annotations.<date>.bundle01.tar.gz
```

An upload replaces each article it carries, so a round carries only its own
papers, and a paper that already has marks is sent with all of them —
`compare_live.py` checks that against a build on the code that made the live
marks. `--screen` reads NCBI's copy of a paper first and downloads Europe PMC's
only where it would yield a mark. Everything either service answers is cached,
so an interrupted step resumes when run again.

## Two things Europe PMC does

- A query that joins several ids with `OR` can return only some of them,
  silently. PMC → PubMed ids come from NCBI's ID converter, and the build asks
  again, one at a time, for any id a batched lookup left out.
- Some full texts answer `500` or `503` for days; the build lists them for a
  later run rather than retrying in a loop.
