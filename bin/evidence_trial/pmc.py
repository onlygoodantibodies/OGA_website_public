"""Papers from PubMed and PubMed Central, as plain text. Standard library only.

One converter, used twice: to fetch the paper a question supplies, and behind the
search tool the web-on sessions get. So a paper reads the same either way.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import tempfile
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
IDCONV = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
AGENT = "evidence-trial/1.0"
#: NCBI allows three requests a second without a key. Shared across processes,
#: because several sessions run at once and each has its own server.
_LOCK = os.path.join(tempfile.gettempdir(), "evidence-trial-ncbi.lock")
GAP = 0.4


def get(url, params=None, tries=4):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for attempt in range(tries):
        with open(_LOCK, "a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            time.sleep(GAP)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(request, timeout=60) as reply:
                return reply.read()
        except Exception:
            if attempt == tries - 1:
                raise
            time.sleep(2 ** attempt)


def _tag(node):
    return node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else ""


def _inline(node):
    return re.sub(r"\s+", " ", "".join(node.itertext())).strip()


def _blocks(node, depth=2):
    """Paragraphs, headings, legends and tables, in the order they are printed."""
    for child in node:
        tag = _tag(child)
        if tag in ("title", "label"):
            text = _inline(child)
            if text:
                yield "#" * min(depth, 5) + " " + text if tag == "title" else text
        elif tag == "p":
            floats = [n for n in child.iter() if _tag(n) in ("fig", "table-wrap")]
            if floats:
                for inner in floats:
                    yield from _blocks([inner], depth + 1)
                for inner in floats:
                    inner.clear()
            text = _inline(child)
            if text:
                yield text
        elif tag in ("fig", "table-wrap", "boxed-text", "supplementary-material"):
            heading = " ".join(filter(None, (_inline(n) for n in child
                                             if _tag(n) == "label")))
            legend = " ".join(_inline(n) for n in child if _tag(n) == "caption")
            yield f"[{heading or tag}] {legend}".strip()
            for table in (n for n in child.iter() if _tag(n) == "table"):
                yield "\n".join(
                    " | ".join(_inline(cell) for cell in row
                               if _tag(cell) in ("td", "th"))
                    for row in table.iter() if _tag(row) == "tr")
            for foot in (n for n in child if _tag(n) == "table-wrap-foot"):
                yield _inline(foot)
        elif tag == "ref":
            yield re.sub(r"\s+", " ", " ".join(s.strip() for s in child.itertext()
                                               if s.strip()))
        elif tag in ("list", "def-list"):
            yield "\n".join("- " + _inline(n) for n in child
                            if _tag(n) in ("list-item", "def-item"))
        elif tag in ("disp-formula", "disp-quote"):
            yield _inline(child)
        elif tag:
            yield from _blocks(child, depth + 1)


def article(xml):
    """``(details, text)`` for one PubMed Central article.

    Refuses an article with no body: PMC answers some papers with the front matter
    alone, and an abstract supplied as "the paper" would be a different experiment.
    """
    root = ET.fromstring(xml)
    art = next((n for n in root.iter() if _tag(n) == "article"), None)
    if art is None:
        raise ValueError("PubMed Central returned no article")
    parts = {_tag(n): n for n in art}
    front, body, back = parts.get("front"), parts.get("body"), parts.get("back")
    if body is None or len(_inline(body)) < 2000:
        raise ValueError("PubMed Central holds no full text for this paper")
    find = lambda tag: next((n for n in front.iter() if _tag(n) == tag), None)
    ids = {n.get("pub-id-type"): _inline(n) for n in front.iter()
           if _tag(n) == "article-id"}
    pmc = ids.get("pmcid") or ids.get("pmc") or ids.get("pmcaid") or ""
    title, journal = find("article-title"), find("journal-title")
    years = [_inline(n) for n in front.iter() if _tag(n) == "year"]
    details = {
        "title": _inline(title) if title is not None else "",
        "journal": _inline(journal) if journal is not None else "",
        "year": years[0] if years else "",
        "doi": ids.get("doi", ""), "pmid": ids.get("pmid", ""),
        "pmcid": pmc if pmc.upper().startswith("PMC") else f"PMC{pmc}" if pmc else "",
        # Not put into the text; reported, so nobody is surprised by it later.
        "linked_corrections": [
            {"type": n.get("related-article-type"), "id": next(
                (v for k, v in n.attrib.items() if k.endswith("href")), "")}
            for n in front.iter() if _tag(n) == "related-article"
            and re.search("correct|retract|errat", n.get("related-article-type") or "")],
    }
    lines = [f"# {details['title']}",
             f"{details['journal']}, {details['year']}. DOI: {details['doi']}. "
             f"PMID: {details['pmid']}. {details['pmcid']}"]
    for abstract in (n for n in front.iter() if _tag(n) == "abstract"):
        lines += ["## Abstract", *(x for x in _blocks(abstract, 3) if x != "#### Abstract")]
    lines += _blocks(body, 1)
    # Some publishers' figures and tables sit after the article, not inside it.
    if parts.get("floats-group") is not None:
        lines += ["## Figures and tables", *_blocks(parts["floats-group"], 2)]
    if back is not None:
        lines += _blocks(back, 1)
    seen, out = set(), []
    for line in lines:
        if line and not (len(line) > 80 and line in seen):
            seen.add(line)
            out.append(line)
    details["sections"] = [x[3:] for x in out if x.startswith("## ")]
    return details, "\n\n".join(out)


def pmcid_for(paper):
    """The PMC number of a paper given by PMC number, PubMed ID or DOI."""
    text = re.sub(r"^https?://(dx\.)?doi\.org/", "", str(paper).strip(), flags=re.I)
    if re.fullmatch(r"PMC\d+", text, re.I):
        return text.upper()
    reply = json.loads(get(IDCONV, {"ids": text, "format": "json"}))
    for record in reply.get("records", []):
        if record.get("pmcid"):
            return record["pmcid"].split(".")[0]
    raise ValueError(f"{paper} is not in PubMed Central")


def full_text(paper):
    pmcid = pmcid_for(paper)
    details, text = article(get(EUTILS + "efetch.fcgi",
                                {"db": "pmc", "id": pmcid.removeprefix("PMC")}))
    details["pmcid"] = details["pmcid"] or pmcid
    return details, text


def search(query, limit=10):
    found = json.loads(get(EUTILS + "esearch.fcgi", {
        "db": "pubmed", "term": query, "retmode": "json", "sort": "relevance",
        "retmax": max(1, min(int(limit), 25))}))["esearchresult"]
    ids = found.get("idlist", [])
    if not ids:
        return {"total": int(found.get("count", 0)), "papers": []}
    records = json.loads(get(EUTILS + "esummary.fcgi", {
        "db": "pubmed", "id": ",".join(ids), "retmode": "json"}))["result"]
    papers = []
    for pmid in ids:
        r = records.get(pmid, {})
        other = {x["idtype"]: x["value"] for x in r.get("articleids", [])}
        papers.append({"pmid": pmid, "title": r.get("title"), "journal": r.get("source"),
                       "date": r.get("pubdate"), "doi": other.get("doi"),
                       "pmcid": other.get("pmc")})
    return {"total": int(found.get("count", 0)), "papers": papers}


def abstract(pmid):
    """The PubMed record as PubMed prints it, corrections and comments included."""
    return get(EUTILS + "efetch.fcgi", {
        "db": "pubmed", "id": str(pmid), "rettype": "abstract",
        "retmode": "text"}).decode("utf-8", "replace").strip()
