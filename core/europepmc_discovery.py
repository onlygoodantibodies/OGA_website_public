"""Papers CiteAb does not list, found by asking three indexes for identifiers
that name one product on their own.

The annotation build (``core/europepmc_annotations.py``) started from the
citation snapshot alone, so a paper CiteAb never listed -- most of them simply
newer than the last CiteAb pull -- was never read. This asks, for every
antibody the extension index holds:

* **Europe PMC's search** for its catalogue number and its RRID, quoted (off by
  default -- see ``SOURCES``);
* **Europe PMC's annotations API** for papers another provider (SciCrunch, in
  practice) has already marked with its RRID;
* **NCBI's PMC search** (E-utilities) for its catalogue number and its RRID.

**Only identifiers ``unattributed_keys`` accepts are asked for** -- every RRID,
and every catalogue number that is not all digits and not under
``MIN_COLLAPSED`` characters -- because those are the only ones the build will
mark in a paper the snapshot does not vouch for. A bare ``9532`` is anybody's
number (the 105011 SYT1/BioLegend-CD86 lesson, 29 Nov 2026) and is not asked --
unless ``bare_numbers`` is on, when a Cell Signaling number is asked beside its
supplier's name and marked only under ``bare_number_refusal``.

**A hit is a reason to read the paper, never a mark.** The paper found goes
into the build with no attributed reagents, so it is annotated only where its
own text prints one of those identifiers and ``unattributed_refusal`` lets it
through -- the same checks a CiteAb paper's unattributed spans meet. A search
index matching ``A0595`` in a bacterial gene table therefore costs one download
and draws nothing. Measured on a trial of 60 catalogue numbers (4 Dec 2026):
60 papers read, 30 marked, 292 marks, none wrong on reading every context.

Like the builder, this needs nothing but Python 3 and never touches the
database. Every answer is cached (``discovery.json`` beside the build's
cache), so a run that stops part-way asks nothing twice.
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode

from core import europepmc_annotations as E

ANNOTATIONS_ENDPOINT = "https://www.ebi.ac.uk/europepmc/annotations_api/annotationsByEntity"
NCBI_ESEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
NCBI_TOOL = "oga_europepmc_annotations"

#: The most ids taken from one source for one term. The most-cited antibody in
#: the trial had 59 hits; a term returning thousands is not one product's
#: identifier and is better read about than downloaded.
MAX_PER_TERM = 2000
EPMC_PAGE = 1000
ANNOTATIONS_PAGE = 8          # the API's largest page
NCBI_PAGE = MAX_PER_TERM

ALL_SOURCES = ("epmc", "annotations", "ncbi")
#: What ``discover`` asks unless told otherwise. Europe PMC's own search is
#: left out: on the first full run (4 Dec 2026) 402 of the 403 papers it found
#: were also found by NCBI or the annotations API, and it was the slowest of the
#: three by far (50 s a question while Europe PMC was degraded). Still callable
#: with ``sources=ALL_SOURCES``.
SOURCES = ("annotations", "ncbi")
RETRY_WAITS = (0, 5, 20, 60)


#: How a bare number is asked for (``bare_numbers=True``): the number beside
#: any spelling of its supplier, which found 60-100% of CiteAb's papers for
#: twenty Cell Signaling antibodies on 4 Dec 2026, where the number alone is
#: every page and figure value in PMC. The pack-size form (``9532S``) is asked
#: on its own as well. Neither the gene (papers write "PARP" and "Beclin 1")
#: nor the clone (the bare-number rule needs the number printed) is asked.
BARE_TERM_PREFIX = "bare:"
BARE_SUPPLIER_QUERY = '("Cell Signaling" OR "Cell Signalling" OR "CST")'


def search_terms(index, sources=SOURCES, bare_numbers=False):
    """``[(source, term)]`` -- what to ask each index, derived from the keys the
    build will accept without CiteAb's word, so a term asked is always a term
    that can be marked. The annotations API is asked for RRIDs only: it is
    keyed on the entity a provider tagged, and SciCrunch tags RRIDs.

    ``bare_numbers`` adds, for NCBI only, each Cell Signaling number the build
    accepts under ``bare_number_refusal`` -- as ``bare:<number>`` (the number
    AND the supplier's name) and its ``S`` pack size."""
    rrids, catalogues, bare = set(), set(), set()
    for key, (kind, reagent) in E.unattributed_keys(index, bare_numbers=bare_numbers).items():
        if kind == "unattributed_rrid":
            rrids.add(reagent["rrid"])
        elif kind == "unattributed" and key[0] == "id":
            catalogues.add(reagent["catalogue"])
        elif kind == "unattributed_bare" and key[0] == "id":
            bare.add(reagent["catalogue"])
    terms = []
    for rrid in sorted(rrids):
        terms += [("epmc", rrid), ("annotations", rrid), ("ncbi", rrid)]
    for catalogue in sorted(catalogues):
        terms += [("epmc", catalogue), ("ncbi", catalogue)]
    for number in sorted(bare):
        terms += [("ncbi", BARE_TERM_PREFIX + number), ("ncbi", number + "S")]
    return [(source, term) for source, term in terms if source in sources]


def _quoted(term):
    return '"' + term.replace('"', "") + '"'


def ncbi_query(term):
    """The NCBI query for a term: quoted, or for ``bare:<number>`` the quoted
    number AND its supplier's spellings."""
    if term.startswith(BARE_TERM_PREFIX):
        return _quoted(term[len(BARE_TERM_PREFIX):]) + " AND " + BARE_SUPPLIER_QUERY
    return _quoted(term)


def epmc_ids(term, email, fetch=E.fetch_json):
    """``[{"pmid", "pmcid"}]`` for Europe PMC's search of the quoted term."""
    out, cursor = [], "*"
    while len(out) < MAX_PER_TERM:
        url = E.SEARCH_ENDPOINT + "?" + urlencode({
            "query": _quoted(term), "format": "json", "resultType": "idlist",
            "pageSize": EPMC_PAGE, "cursorMark": cursor})
        payload = fetch(url, email)
        rows = (payload.get("resultList") or {}).get("result") or []
        out += [{"pmid": (r.get("pmid") or "").strip(), "pmcid": (r.get("pmcid") or "").strip()}
                for r in rows]
        following = payload.get("nextCursorMark")
        if not rows or not following or following == cursor:
            break
        cursor = following
    return [r for r in out if r["pmid"] or r["pmcid"]][:MAX_PER_TERM]


def annotation_ids(rrid, email, fetch=E.fetch_json):
    """``[{"pmid", "pmcid"}]`` for articles any provider has tagged with the RRID."""
    out, cursor = [], "0"
    while len(out) < MAX_PER_TERM:
        url = ANNOTATIONS_ENDPOINT + "?" + urlencode({
            "entity": f"RRID:{rrid}", "format": "JSON", "pageSize": ANNOTATIONS_PAGE,
            "cursorMark": cursor})
        payload = fetch(url, email)
        articles = payload.get("articles") or []
        for article in articles:
            source, ext = article.get("source"), str(article.get("extId") or "").strip()
            if source == "MED" and ext:
                out.append({"pmid": ext, "pmcid": ""})
            elif source == "PMC" and ext:
                out.append({"pmid": "", "pmcid": ext if ext.startswith("PMC") else f"PMC{ext}"})
        following = str(payload.get("nextCursorMark"))
        if not articles or following in ("-1", "-1.0", "None", cursor):
            break
        cursor = following
    return out[:MAX_PER_TERM]


def ncbi_ids(term, email, fetch=E.fetch_json):
    """``[{"pmid": "", "pmcid"}]`` for NCBI's PMC search of the quoted term.
    Quoting keeps ``AB_615042`` one token; unquoted, NCBI reads it as "ab"."""
    params = {"db": "pmc", "term": ncbi_query(term), "retmode": "json",
              "retmax": NCBI_PAGE, "tool": NCBI_TOOL}
    if email:
        params["email"] = email
    payload = fetch(NCBI_ESEARCH + "?" + urlencode(params), email)
    result = payload.get("esearchresult") or {}
    warnings = result.get("warninglist") or {}
    if warnings.get("quotedphrasesnotfound") or warnings.get("phrasesignored"):
        # A quoted phrase NCBI has never indexed is not answered "none": the
        # quotes are dropped and it searches the pieces, so "AB_3760205" came
        # back as every paper containing "ab" -- 2.4 million, 655 of 3,405
        # terms on the first full run (4 Dec 2026). Not found is not found.
        return []
    found = result.get("idlist") or []
    return [{"pmid": "", "pmcid": f"PMC{i}"} for i in found if str(i).isdigit()]


FINDERS = {"epmc": epmc_ids, "annotations": annotation_ids, "ncbi": ncbi_ids}


class DiscoveryCache:
    """``{"<source>|<term>": [ids]}`` and ``{pmcid: pmid}``, in one JSON file."""

    def __init__(self, directory):
        self.path = Path(directory) / "discovery.json"
        data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        self.answers = data.get("answers", {})
        self.pmids_of = data.get("pmids_of", {})
        self._lock = threading.Lock()

    def save(self):
        with self._lock:
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps({"answers": self.answers, "pmids_of": self.pmids_of}),
                                 encoding="utf-8")
            temporary.replace(self.path)


def _ask(finder, term, email, sleep):
    error = None
    for wait in RETRY_WAITS:
        if wait:
            sleep(wait)
        try:
            return finder(term, email)
        except E.NETWORK_ERRORS as exc:
            error = exc
    raise error


#: NCBI's ID converter. Europe PMC's search was asked first, as one query of
#: fifty ``PMCID:`` terms joined by OR, and it answers only some of them -- one
#: hit for two ids, every time -- so 1,484 of 1,705 PMC articles the search found
#: were filed as having no PubMed id and never read (5 Dec 2026). Asked one at a
#: time each one has its PubMed id; the converter answers a batch correctly.
NCBI_IDCONV = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"


def pmids_for_pmcids(pmcids, email, fetch=E.fetch_json):
    """``{pmcid: pmid or ""}`` from NCBI's ID converter, fifty at a time; a PMC
    id it gives no PubMed id for maps to ``""``."""
    url = NCBI_IDCONV + "?" + urlencode({"ids": ",".join(pmcids), "format": "json",
                                         "tool": NCBI_TOOL})
    rows = fetch(url, email).get("records") or []
    out = {p: "" for p in pmcids}
    for row in rows:
        pmcid = str(row.get("pmcid") or row.get("requested-id") or "").strip()
        if pmcid in out:
            out[pmcid] = str(row.get("pmid") or "").strip()
    return out


def discover(index, cache_dir, email=None, snapshot=(), finders=None, sleep=time.sleep,
             delay=E.DELAY_SECONDS, say=E._say, limit_terms=0, resolve=pmids_for_pmcids,
             sources=SOURCES, bare_numbers=False):
    """``{"by_pmid": {pmid: [terms]}, "no_pmid": [pmcid], "already_in_snapshot": n,
    "terms": n, "failures": [(source, term)], "hits": {source: n}}``.

    One thread per source, each asking in turn with ``delay`` between requests,
    so no index is asked more than one question at a time. ``snapshot`` is the
    set of PubMed ids the citation snapshot already holds; those papers are read
    by the build anyway and are counted, not returned."""
    finders = finders or FINDERS
    cache = DiscoveryCache(cache_dir)
    terms = search_terms(index, sources, bare_numbers=bare_numbers)
    if limit_terms:
        terms = terms[:limit_terms]
    todo = {source: [t for s, t in terms if s == source and f"{s}|{t}" not in cache.answers]
            for source in sources}
    failures = []
    if any(todo.values()):
        say("Searching for papers CiteAb does not list: "
            + ", ".join(f"{len(v):,} {k}" for k, v in todo.items()) + " questions to ask...")

    def run(source):
        for n, term in enumerate(todo[source], 1):
            try:
                ids = _ask(finders[source], term, email, sleep)
            except E.NETWORK_ERRORS as exc:
                failures.append((source, term))
                say(f"  {source} {term}: failed ({exc}); continuing")
                continue
            with cache._lock:
                cache.answers[f"{source}|{term}"] = ids
            if n % 100 == 0:
                cache.save()
                say(f"  {source}: {n:,} of {len(todo[source]):,}")
            sleep(delay)

    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        list(pool.map(run, sources))
    cache.save()

    by_pmid, by_pmcid, hits = {}, {}, {s: 0 for s in sources}
    for source, term in terms:
        for found in cache.answers.get(f"{source}|{term}", []):
            hits[source] += 1
            label = f"{source}:{term}"
            if found["pmid"]:
                by_pmid.setdefault(found["pmid"], set()).add(label)
                if found["pmcid"]:
                    cache.pmids_of.setdefault(found["pmcid"], found["pmid"])
            elif found["pmcid"]:
                by_pmcid.setdefault(found["pmcid"], set()).add(label)

    # A blank answer is asked again: the lookup before the converter left
    # blanks that were never true (``pmids_for_pmcids``).
    unknown = [p for p in by_pmcid if not cache.pmids_of.get(p)]
    if unknown:
        say(f"Asking NCBI for the PubMed ids of {len(unknown):,} PMC articles...")
    for start in range(0, len(unknown), E.BATCH):
        batch = unknown[start:start + E.BATCH]
        try:
            cache.pmids_of.update(_ask(resolve, batch, email, sleep))
        except E.NETWORK_ERRORS as exc:
            failures.append(("resolve", batch[0]))
            say(f"  PMC id lookup failed ({exc}); continuing")
            continue
        if (start // E.BATCH) % 20 == 19:
            cache.save()
            say(f"  {start + len(batch):,} of {len(unknown):,} PMC ids looked up")
        sleep(delay)
    cache.save()

    no_pmid = []
    for pmcid, labels in by_pmcid.items():
        pmid = cache.pmids_of.get(pmcid, "")
        if pmid:
            by_pmid.setdefault(pmid, set()).update(labels)
        else:
            no_pmid.append(pmcid)

    snapshot = set(snapshot)
    in_snapshot = [p for p in by_pmid if p in snapshot]
    return {
        "by_pmid": {p: sorted(labels) for p, labels in sorted(by_pmid.items()) if p not in snapshot},
        "no_pmid": sorted(no_pmid),
        "already_in_snapshot": len(in_snapshot),
        "terms": len(terms),
        "failures": failures,
        "hits": hits,
    }
