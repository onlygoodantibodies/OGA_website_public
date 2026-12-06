"""Europe PMC annotations, built from the two files the browser extension reads.

Runnable two ways, and the second is the point:

    python manage.py build_europepmc_annotations --check --email you@example.org
    python3 core/europepmc_annotations.py       --check --email you@example.org

**The second needs nothing but Python 3** — the same bargain as
``core/citations_doi.py``, and for the same reason: this reads two JSON files,
calls one public API, and writes files. The person who runs it is a scientist
with a laptop, or a GitHub Actions runner (``.github/workflows/
europepmc-annotations.yml``), and neither should need the Django stack.

WHAT AN ANNOTATION IS HERE
--------------------------
Europe PMC's annotations platform (https://europepmc.org/AnnotationsSubmission)
highlights a span of an article and links it to a resource. The browser
extension does the same thing on a publisher's page: it finds a catalogue
number, looks it up, and colours it with OGA's per-application characterisation
result. This module produces the same marks for Europe PMC's reader — one row
per article, one ``ann`` per printed identifier, one tag per ``ann`` naming the
antibody and linking to its page on onlygoodantibodies.co.uk, which is public
and needs no login (a ground rule of the platform).

**It uses exactly the extension's inputs and never the database.** Which paper
used which reagent comes from the citation snapshot
(``core/data/citeab_papers_*.json``, read through ``core/citations.py``'s
encoding); what OGA found comes from the extension index
(``/extension/index.json`` or the copy under ``browser-extension/data/``). So an
annotation here and a mark in the extension agree by construction, and the
snapshot — not the page text — decides which reagents a paper used. The text is
only searched for the reagents CiteAb already attributed to that paper, which is
what lets this skip every proximity gate the extension needs when it is guessing
from a blind page.

NAMED ENTITIES ONLY, AND THE NAME IS THE NAME (Europe PMC's review, 28 Sep 2026)
------------------------------------------------------------------------------
The first sample carried a sentence-based annotation on every paper's title,
so that the abstract-only majority got one, with the verdicts written into the
tag. Europe PMC's annotations team reviewed it and asked for two changes, both
now the rule here:

* **Named-entity annotations only.** Each annotation refers to an antibody, a
  named entity, not to a sentence. So an annotation exists only where an
  identifier of the antibody is printed — catalogue number, RRID or clone —
  and it is anchored on those characters with a ``position`` and its
  neighbours in the sentence.
* **The tag's ``name`` is the canonical name of the antibody and nothing
  else.** No applications, no verdicts, no comments: their schema has nowhere
  for them, and everything else belongs on the page the tag links to. The
  canonical spelling used here is the RRID citation form the literature
  already uses — ``Proteintech Cat# 10782-2-AP, RRID:AB_2303286``.

Where the identifiers are looked for is everything Europe PMC shows for the
paper: the **title and abstract** for every paper (a ``src: "MED"`` row on the
PubMed record), and the **full text** for an open-access paper as well (a
``src: "PMC"`` row on the PMC record). A paper CiteAb says used the antibody
but whose text prints no identifier anywhere Europe PMC holds — which is most
of the abstract-only papers, since catalogue numbers live in Methods — gets
nothing, and the report counts and lists it as such. That is the cost of the
named-entity rule and it is stated rather than worked around.

**Europe PMC's answers (the annotations team, 6 Oct 2026) settle the rest.** A
title link on an abstract-only paper that does not name the antibody was
proposed and **declined**, so it is not built. **Preprints are taken** as
``src: "PPR"`` with the PPR id, for a preprint with a record in Europe PMC --
annotated here on the preprint's own title and abstract, and also through the
journal article it became (``Preprint of`` on its record), whose reagents it
joins. ``src: "PMC"`` for full text and ``src: "MED"`` for title and abstract
are confirmed; so is the RRID citation form as the tag's ``name``, which need
not equal ``exact``. ``exact`` with its ``prefix`` and ``postfix`` must match
the text of the record they sit on, which is why inline markup is removed
without a space (``abstract_blocks``). Files are ``.json``, under 10,000
articles each, in ``.tar.gz`` bundles of at most ten. A resubmission replaces
the annotations for each (article, provider, type) it carries and leaves every
other article's alone -- so an update is a rebuild of the articles that
changed, and an article dropped from a build keeps its old annotations until
something replaces them.

What the verdicts lose by leaving the tag, the link keeps: the gene page
focused on the antibody is drawn from the live database, so the reader who
clicks sees the current result, whatever the annotation's date.

The platform's own validator settles most of what was assumed (29 Sep 2026).
It is a Python program, not a page -- github.com/EuropePMC/EuropePMC-Annotation-
Validator -- and **it validates against the schema it downloads at run time from
europepmc.org/docs/ne_annotation_schema.json, not the copy in its repository.
The two differ** (read from the owner's browser, 29 Sep 2026; the cloud session
is challenged by Cloudflare there): the live one requires ``position``,
``exact`` and ``tags`` on every annotation and has no ``type`` field, while the
repository's requires ``exact``, ``type`` and ``tags``. Both are vendored --
``core/data/europepmc_ne_annotation_schema.json`` (live, the authority) and
``..._github.json`` -- and a row must satisfy both, which it does by carrying
``position`` *and* ``type``: neither schema forbids a key it does not name. A row
is exactly ``src``, ``id``, ``provider`` and ``anns``; ``src`` is one of nine
codes and ``PPR`` is not among them -- accepted all the same, on Europe PMC's
instruction above, and the one place this mirror is wider than the schema; ``position`` is a free
string whose example is ``1.2``, so ``<sentence>.<chunk>`` -- sentences numbered
from 1 across the article in reading order, chunks within the sentence -- is a
reading it allows rather than one it prescribes; a row that is not full text
takes only the sections Title and Abstract; a prefix or a postfix is mandatory
(both keys present, since the validator's code reads both); and every row's
``provider`` must equal the name the validator is run with. ``validate_row``
mirrors all of that, so a build refuses to write what the validator would refuse.

Nothing here is a verdict on a product. The tag is the antibody's name and the
linked page carries the result and its caveats; an annotation is a pointer to
characterisation data, which is all the extension's mark ever was.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import sys
import tarfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

# Importable as `core.europepmc_annotations` and runnable as
# `core/europepmc_annotations.py`, where sys.path[0] is `core/`.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.citations import ARTEFACT, unpack  # noqa: E402

SEARCH_ENDPOINT = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
FULLTEXT_ENDPOINT = "https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"

#: Where the extension index is served, and the copy in the repository that a
#: run with no network (or a test) can read instead.
INDEX_URL = "https://onlygoodantibodies.co.uk/extension/index.json"
BUNDLED_INDEX = Path(__file__).resolve().parent.parent / "browser-extension" / "data" / "index.json"

USER_AGENT = "OGA-europepmc-annotations/1.0"

#: Same pacing as the DOI pass: Europe PMC asks for considerate use.
BATCH = 50
PAGE_SIZE = 100
DELAY_SECONDS = 0.34

#: The platform's own limits and vocabularies, from the submission page.
MAX_ROWS_PER_FILE = 9999          # "every file must have less than 10000 rows"
MAX_FILES_PER_BUNDLE = 10         # their email of 6 Oct 2026: ".tar.gz bundles, max 10 JSON files"
#: The schema's nine, plus ``PPR``: the schema's ``src`` pattern omits it, but
#: Europe PMC's annotations team told us to submit a preprint with a record in
#: Europe PMC as ``src: "PPR"`` and its PPR id (email, 6 Oct 2026). Their word
#: is the authority over a pattern written before preprints were indexed; the
#: test provider's first load is where that is proved.
SCHEMA_SOURCES = frozenset({"MED", "PMC", "PAT", "AGR", "CBA", "HIR", "CTX", "ETH", "CIT"})
SOURCES = SCHEMA_SOURCES | {"PPR"}
FULL_TEXT_SECTIONS = (
    "Title", "Abstract", "Introduction", "Methods", "Results", "Discussion",
    "Acknowledgments", "References", "Table", "Figure", "Case study",
    "Supplementary material", "Conclusion", "Abbreviations",
    "Competing Interests", "Article",
)
DEFAULT_SECTION = "Article"
#: Every source but full text takes only these two (the submission page:
#: "For any other article source the possible values are: Title, Abstract").
ABSTRACT_SECTIONS = ("Title", "Abstract")

#: Characters of the sentence kept either side of the span. The submission
#: page's examples carry about this much; it is context for a reader, not a
#: locator, and the sentence position plus the exact text do the locating.
CONTEXT_CHARS = 40

# The extension index's four keys, which this reads — not
# `core/recommendations.py::APPLICATIONS`: the index carries no IHC yet, so an
# annotation has no IHC result to state.
APPLICATIONS = ("WB", "IP", "IF", "FC")

#: A submission row is exactly these four keys — the platform's schema says
#: ``minProperties: 4, maxProperties: 4`` — so a fifth, however helpful, fails
#: every row in the file.
SUBMISSION_KEYS = ("src", "id", "provider", "anns")

#: The ``type`` every named-entity annotation carries. The schema in the
#: validator's GitHub repository requires it
#: (``core/data/europepmc_ne_annotation_schema_github.json``); the one the
#: validator downloads at run time has no such field and no
#: ``additionalProperties`` rule, so it is allowed there and required here. It is the annotation type
#: registered with the platform for this provider, so this word and the word in
#: the email to annotations@europepmc.org are one word.
ANNOTATION_TYPE = "antibody"

# ---------------------------------------------------------------------------
# The identifier rules — MIRRORS of browser-extension/src/matcher.js.
#
# A catalogue number is typeset differently by every publisher, and both tools
# already carry the same rules for it (`matcher.js::normaliseIdentifier` and
# `mcp_servers/common/manuscript.py::normalise_identifier`). This is a third copy
# only because the module must run with a bare python3; it adds no rule of its
# own. Widen one and widen the others.
# ---------------------------------------------------------------------------

_DASH_CLASS = "\\-\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
_DASH_RE = re.compile(f"[{_DASH_CLASS}]")
_ZERO_WIDTH = "\u200b\u200c\u200d\ufeff\u00ad"
_ZERO_WIDTH_RE = re.compile(f"[{_ZERO_WIDTH}]")
_GROUP_SEP = ",\u0020\u00a0\u2009\u200a\u202f"
_GROUP_SEP_LOOKAROUND = f"(?<=\\d)[{_GROUP_SEP}](?=\\d{{3}}(?!\\d))"
_GROUP_SEP_RE = re.compile(_GROUP_SEP_LOOKAROUND)
_NON_ALNUM = re.compile(r"[^A-Za-z0-9]")

TOKEN_RE = re.compile(
    "[A-Za-z0-9]"
    f"(?:[A-Za-z0-9{_DASH_CLASS}_.]|[{_ZERO_WIDTH}]|{_GROUP_SEP_LOOKAROUND}){{2,}}"
)
RRID_RE = re.compile(
    f"\\bRRID\\s*:?\\s*(AB[_{_DASH_CLASS}]\\d{{3,}})\\b"
    f"|\\b(AB[_{_DASH_CLASS}]\\d{{4,}})\\b",
    re.I,
)

#: Below this many alphanumerics a collapsed key is not compared at all —
#: catalogue numbers are not unique across suppliers. `matcher.js::MIN_COLLAPSED`.
MIN_COLLAPSED = 5


def normalise_identifier(token):
    text = _ZERO_WIDTH_RE.sub("", str(token or ""))
    text = _GROUP_SEP_RE.sub("", text)
    return _DASH_RE.sub("-", text)


def identifier_key(token):
    """The index key for an identifier as a page happened to typeset it."""
    return normalise_identifier(token).strip().lower()


def collapse_identifier(token):
    """Alphanumerics only, or ``""`` when too short to be safe."""
    collapsed = _NON_ALNUM.sub("", str(token or ""))
    return collapsed.lower() if len(collapsed) >= MIN_COLLAPSED else ""


def rrid_key(token):
    text = normalise_identifier(token).strip().upper()
    text = re.sub(r"^RRID:?\s*", "", text)
    return text.replace("-", "_")


def is_weak_identifier(identifier):
    """Too short to stand on its own: all digits, or under ``MIN_COLLAPSED``
    alphanumerics. Cell Signaling's ``#3872`` is the common case. Mirrors
    ``matcher.js::isWeakIdentifier``: such a token is a catalogue number only
    where the sentence says so, and never where it is a dilution or a unit."""
    text = str(identifier or "")
    return text.isdigit() or len(_NON_ALNUM.sub("", text)) < MIN_COLLAPSED


#: Words that make a short number a reagent rather than a number: the sentence
#: names an antibody, a catalogue, a clone, an RRID or the supplier.
_ANTIBODY_CONTEXT_RE = re.compile(
    r"antibod|\banti[-\s]|\bcat(?:alog(?:ue)?)?\b|#|\bclone\b|\bRRID\b|"
    r"\bmAb\b|\bpAb\b|Cell Signaling|\bCST\b|Santa Cruz|Abcam|Sigma|Millipore|"
    r"Thermo|Proteintech|Bio-?Techne|R&D Systems|Novus|BioLegend|Invitrogen",
    re.I)
#: A dilution's denominator or a number carrying a unit is a measurement.
_DILUTION_BEFORE_RE = re.compile(r"1\s*:\s*$")
_UNIT_AFTER_RE = re.compile(
    r"^\s*(?:ng|µg|ug|mg|kg|g|mL|ml|µL|uL|ul|L|nM|µM|mM|nm|mm|cm|µm|um|%|min|hr?s?|"
    r"sec|s|°\s*C|kDa|bp|kb|rpm|U|IU|mmol|mol|M|x\s*g|×\s*g|days?|weeks?)\b")


def looks_like_measurement(sentence, start, end):
    """``1:3872`` or ``3872 rpm``: a number that happens to equal a catalogue
    number and is plainly not one. Mirrors ``matcher.js::looksLikeMeasurement``."""
    return bool(_DILUTION_BEFORE_RE.search(sentence[max(0, start - 6):start])
                or _UNIT_AFTER_RE.match(sentence[end:end + 12]))


def is_distinctive_clone(clone):
    """A clone id worth matching on. The live data holds clones called ``5``
    and ``200``; a bare short number would match every volume in Methods."""
    text = (clone or "").strip()
    if len(text) < 4:
        return False
    if text.isdigit():
        return len(text) >= 6
    return True


# ---------------------------------------------------------------------------
# A number two suppliers share.
#
# The snapshot joins CiteAb to OGA on catalogue number, and an all-digit number
# belongs to nobody by its shape: Synaptic Systems' SYT1 antibody and
# BioLegend's anti-mouse CD86 are both ``105011``. The join took the CD86
# papers for SYT1, and the test bundle of 5 Nov 2026 carried 108 marks in 92
# articles linking a macrophage stain to SYT1's results — every one of them
# printing "BioLegend" beside the number or nowhere naming Synaptic Systems or
# SYT1 at all. A prefixed code (``ab166610``, ``10374-2-AP``, ``sc-126``)
# belongs to one supplier by its shape, so only the all-digit kind is asked.
# Two questions, because each catches what the other cannot:
#
# * **the reagent's own clause names another supplier, and not its own** —
#   ``CD86 (BioLegend, 105011)``;
# * **the article never names the supplier, the gene or the clone** —
#   ``CD86 (Clone: GL-1, Catalog: 105011)``, with BioLegend two sentences away.
#
# A refused span is counted and listed in the report, never dropped in silence.
# ---------------------------------------------------------------------------

#: Supplier -> the spellings a methods section uses for it, brands included,
#: so Invitrogen is Thermo Fisher and R&D Systems is Bio-Techne. Suppliers OGA
#: holds nothing from are listed too: their name can only ever contradict.
SUPPLIER_SPELLINGS = {
    "Thermo Fisher Scientific": ("thermo fisher", "thermofisher", "thermo scientific", "thermo",
                                 "invitrogen", "life technologies", "ebioscience",
                                 "molecular probes", "fisher scientific", "pierce"),
    "Abcam": ("abcam",),
    "Bio-Techne": ("bio-techne", "biotechne", "r&d systems", "r & d systems", "novus"),
    "GeneTex": ("genetex",),
    "Proteintech": ("proteintech", "ptglab"),
    "Cell Signaling Technology": ("cell signaling", "cell signalling", "cell signal technology",
                                  "cellsignal", "cst"),
    "New England Biolabs": ("new england biolabs",),
    "Aviva Systems Biology": ("aviva",),
    "ABclonal": ("abclonal",),
    "DSHB": ("dshb", "developmental studies hybridoma"),
    "MilliporeSigma": ("milliporesigma", "millipore", "sigma-aldrich", "sigma aldrich", "sigma",
                       "merck", "chemicon", "upstate"),
    "ABCD Antibodies": ("abcd antibodies",),
    "Abnova": ("abnova",),
    "Synaptic Systems": ("synaptic systems", "sysy"),
    "Institute for Protein Innovation": ("institute for protein innovation",),
    "Abbexa": ("abbexa",),
    "BioLegend": ("biolegend",),
    "Santa Cruz Biotechnology": ("santa cruz",),
    "Atlas Antibodies": ("atlas antibodies",),
    "BD Biosciences": ("bd biosciences", "bd pharmingen", "pharmingen", "becton dickinson", "bd"),
    "Miltenyi": ("miltenyi",),
    "Jackson ImmunoResearch": ("jackson immunoresearch", "jackson"),
    "Agilent": ("agilent", "dako"),
    "Bethyl": ("bethyl",),
    "Enzo": ("enzo",),
    "Rockland": ("rockland",),
    "Vector Laboratories": ("vector laboratories",),
    "Bio-Rad": ("bio-rad", "biorad", "abd serotec"),
    "Sino Biological": ("sino biological",),
    "Boster": ("boster",),
    "Affinity Biosciences": ("affinity biosciences",),
    "Elabscience": ("elabscience",),
    "HUABIO": ("huabio",),
    "Zen-Bioscience": ("zen-bio", "zenbio"),
    "Bioss": ("bioss",),
    "Beyotime": ("beyotime",),
    "Wanleibio": ("wanleibio",),
    "Servicebio": ("servicebio",),
    "Biorbyt": ("biorbyt",),
    "Leica": ("leica", "novocastra"),
    "Roche": ("roche", "ventana"),
    "Tonbo": ("tonbo",),
}
#: Spellings that are also ordinary words or acronyms: a supplier only when
#: capitalised (``BD`` and ``CST`` in capitals), so "sigma receptor" is not Sigma.
_SPELLINGS_CAPITALISED = frozenset({
    "bd", "cst", "sigma", "pierce", "enzo", "jackson", "roche", "leica", "merck", "thermo",
    "bioss", "aviva", "upstate", "novus"})
_SPELLINGS_UPPER = frozenset({"bd", "cst"})
#: "Pierce IP Lysis Buffer" is a buffer, not an antibody's supplier.
_PIERCE_REAGENT_RE = re.compile(r"\s+(?:IP|RIPA|BCA|ECL|protease|phosphatase|lysis)\b", re.I)
#: One company selling another's catalogue under its own name: Sigma sells
#: Atlas Antibodies' HPA codes as Prestige Antibodies, and New England Biolabs
#: is Cell Signaling's distributor in Europe ("PLCγ2 (#3872, New England
#: Biolabs, Frankfurt)"). Proteintech bought Bethyl, whose A300-/A301- codes
#: it now sells and the index files under Proteintech (owner, 5 Dec 2026): 15
#: "A300-591A (Bethyl)" spans were refused as another supplier's.
SOLD_BY = {"Atlas Antibodies": frozenset({"MilliporeSigma"}),
           "Cell Signaling Technology": frozenset({"New England Biolabs"}),
           "Proteintech": frozenset({"Bethyl"})}

_SPELLING_TO_SUPPLIER = {spelling: supplier for supplier, spellings in SUPPLIER_SPELLINGS.items()
                         for spelling in spellings}


def _spelling_pattern(spelling):
    """A spelling as a pattern. A table's cells arrive run together
    (``RAB7ACell SignalingCat# 9367``) and authors drop the space
    (``CellSignaling``), so a long spelling needs no word break around it and
    none inside it; a short or ordinary-word one keeps both edges, or ``cst``
    would be found inside a word."""
    body = r"\s*".join(re.escape(word) for word in spelling.split(" "))
    if len(spelling) > 6 and spelling not in _SPELLINGS_CAPITALISED:
        return body
    return r"(?<![A-Za-z0-9])" + body + r"(?![A-Za-z0-9])"


_SUPPLIER_RE = re.compile("|".join(
    _spelling_pattern(spelling)
    for spelling in sorted(_SPELLING_TO_SUPPLIER, key=len, reverse=True)), re.I)


def supplier_payload():
    """The spellings, shipped to the browser extension in ``index.json`` as
    ``supplier_spellings`` so ``matcher.js`` applies the same rule from the same
    list (a JavaScript copy would be a second list that drifts). Plain JSON."""
    return {
        "spellings": {supplier: list(spellings)
                      for supplier, spellings in SUPPLIER_SPELLINGS.items()},
        "capitalised": sorted(_SPELLINGS_CAPITALISED),
        "upper": sorted(_SPELLINGS_UPPER),
        "sold_by": {supplier: sorted(by) for supplier, by in SOLD_BY.items()},
        "pierce_reagent": _PIERCE_REAGENT_RE.pattern,
    }


def suppliers_named(text):
    """The suppliers ``text`` names, by ``SUPPLIER_SPELLINGS``."""
    return {supplier for _, _, supplier in supplier_mentions(text)}


def supplier_mentions(text):
    """``[(start, end, supplier)]`` for each supplier ``text`` names, in order."""
    out = []
    text = text or ""
    for match in _SUPPLIER_RE.finditer(text):
        printed = match.group(0)
        spelling = re.sub(r"\s+", " ", printed.lower())
        if spelling not in _SPELLING_TO_SUPPLIER:  # a space the author dropped
            spelling = next(k for k in _SPELLING_TO_SUPPLIER if k.replace(" ", "") == spelling.replace(" ", ""))
        if spelling in _SPELLINGS_UPPER and printed != printed.upper():
            continue
        if spelling in _SPELLINGS_CAPITALISED and not printed[0].isupper():
            continue
        if spelling == "pierce" and _PIERCE_REAGENT_RE.match(text, match.end()):
            continue
        out.append((match.start(), match.end(), _SPELLING_TO_SUPPLIER[spelling]))
    return out


#: ``MAB`` and digits is two suppliers' numbering, not one's: R&D Systems
#: (Bio-Techne) and Chemicon (MilliporeSigma) both write it, and ``MAB3418`` is
#: Bio-Techne's SOD1 antibody and Millipore's anti-MAP2 (clone AP20). Every one of
#: 230 MAB3418 spans in 4,020 search-found papers was the MAP2 antibody (owner,
#: 5 Dec 2026), so it is read like a bare number. ``MABN``/``MABT`` are
#: Millipore's alone and keep the prefixed rule.
_SHARED_PREFIX = re.compile(r"MAB\d+", re.I)


def is_shared_shape(token):
    """An identifier any supplier's numbering could produce: all digits, or
    the ``MAB`` and digits two suppliers both use."""
    flat = _NON_ALNUM.sub("", normalise_identifier(token))
    return flat.isdigit() or bool(_SHARED_PREFIX.fullmatch(flat))


#: A semicolon, or a full stop that is not a methods section's abbreviation
#: (``cat. no. 9532``, ``Co. Ltd.``, ``e.g.``).
_CLAUSE_END = re.compile(
    r";|(?<![A-Za-z]\.[A-Za-z])(?<!\bcat)(?<!\bCat)(?<!\bno)(?<!\bNo)(?<!\bnos)(?<!\bNos)"
    r"(?<!\bInc)(?<!\bLtd)(?<!\bCo)(?<!\bco)(?<!\bref)(?<!\bcf)(?<!\bvs)(?<!\bapprox)"
    r"\.\s")


def _last_stop(text, stops):
    found = [text.rfind(c) for c in stops] + [m.start() for m in _CLAUSE_END.finditer(text)][-1:]
    return max(found + [-1])


def _first_stop(text, stops):
    found = [i for i in (text.find(c) for c in stops) if i != -1]
    match = _CLAUSE_END.search(text)
    if match:
        found.append(match.start())
    return min(found + [len(text)])


def reagent_clause(sentence, start, end):
    """The text that describes the reagent at ``sentence[start:end]``.

    Inside brackets — ``CD86 (BioLegend, Cat# 105011)``, ``PARP (cat. 9532)
    from Cell Signaling Technology`` — it is the whole bracket, the reagent's
    name before it and what follows it up to the next comma. Outside brackets
    it runs back to the previous ``)`` and forward to the next ``(``. Never
    past a ``;`` or a full stop. In a list, a neighbour's supplier is outside
    the reagent's own brackets, which is the whole point."""
    depth, opened = 0, -1
    for i in range(start - 1, -1, -1):
        if sentence[i] == ")":
            depth += 1
        elif sentence[i] == "(":
            if depth == 0:
                opened = i
                break
            depth -= 1
    if opened == -1:
        head = sentence[:start]
        back = _last_stop(head, (")",))
        tail = sentence[end:]
        tail = tail[:_first_stop(tail, ("(",))]
        joined = re.search(r"\s(?:and|or|as well as|while)\s", tail)
        return head[back + 1:] + " " + (tail[:joined.start()] if joined else tail)
    head = sentence[:opened]
    inner_head = sentence[opened:start]
    tail = sentence[end:]
    close = tail.find(")")
    inner_tail = tail[:close] if close != -1 else tail
    after = tail[close + 1:] if close != -1 else ""
    if _CLAUSE_END.search(inner_head) or ";" in inner_head:
        inner_head = inner_head[_last_stop(inner_head, ()) + 1:]
    joined = re.search(r"\s(?:and|or|as well as|while)\s", after)
    after = after[:joined.start()] if joined else after
    return (head[_last_stop(head, (")", ",")) + 1:] + inner_head + " " + inner_tail + " "
            + after[:_first_stop(after, (",", "("))])


def owns(reagent, named):
    """Whether a set of supplier names includes the reagent's supplier."""
    supplier = reagent["supplier"]
    return supplier in named or bool(SOLD_BY.get(supplier, frozenset()) & named)


def article_names(reagent, text):
    """Whether the article names the reagent's supplier, its gene (or an alias
    the index holds) or its clone anywhere: the least a paper using it says.

    A clone that *is* the catalogue number is no evidence: DSHB's ``HERMES-1``
    is both, so the span named itself and passed -- a melanocyte cell line
    called HERMES-1 and a table of CD44's aliases were marked as the antibody
    (5 Dec 2026). Such a reagent needs its supplier or its gene."""
    if owns(reagent, suppliers_named(text)):
        return True
    lowered = text.lower()
    names = [reagent["gene"]] + list(reagent.get("gene_names") or [])
    if (is_distinctive_clone(reagent["clone"])
            and _NON_ALNUM.sub("", reagent["clone"]).lower()
            != _NON_ALNUM.sub("", reagent.get("catalogue") or "").lower()):
        names.append(reagent["clone"])
    return any(name and re.search(r"(?<![a-z0-9])" + re.escape(name.lower()) + r"(?![a-z0-9])",
                                  lowered) for name in names)


#: Why a span was not annotated, in the report's words.
REFUSALS = {
    "another_supplier": "an all-digit number whose own clause names another supplier, not its own",
    "article_never_names_it": ("an all-digit number in an article that never names the "
                               "antibody's supplier, gene or clone"),
}


def shared_number_refusal(reagent, sentence, start, end, article_text):
    """``None``, or the ``REFUSALS`` key for a span that is another supplier's
    product carrying the same number."""
    if not is_shared_shape(sentence[start:end]):
        return None
    named = suppliers_named(reagent_clause(sentence, start, end))
    if named and not owns(reagent, named):
        return "another_supplier"
    if not article_names(reagent, article_text):
        return "article_never_names_it"
    return None


REFUSALS["unattributed_another_supplier"] = (
    "an identifier CiteAb does not credit to the paper, whose own clause names another supplier")
REFUSALS["unattributed_article_never_names_it"] = (
    "an identifier CiteAb does not credit to the paper, in an article that never names the "
    "antibody's supplier, gene or clone")


def following_bracket(sentence, end):
    """The bracket that directly follows the span's own phrase, or ``""``:
    ``IIH6C4 antibody (Millipore, 05-593-I)`` -- where the supplier is given
    when the code is printed outside brackets. ``reagent_clause`` stops at that
    ``(`` on purpose, and the extension's shared-number rule mirrors it, so this
    is asked only of a span the snapshot did not attribute (4 Dec 2026: the
    first search-found papers marked a Millipore product as DSHB's). A comma,
    a semicolon, a full stop or a joining word before the bracket means it is
    the next reagent's, and is not read; so does a ``)``, which closes a bracket
    the span was already inside -- "Nrf2 (Cell Signaling Technology, 12721S)
    Rabbit IgG-HRP (Abclonal, AS030)" is two reagents, not one."""
    tail = sentence[end:]
    opened = tail.find("(")
    if opened == -1 or opened > 40:
        return ""
    between = tail[:opened]
    if re.search(r"[,;.)]|\s(?:and|or|as well as|while)\s", between):
        return ""
    close = tail.find(")", opened)
    return tail[opened + 1:close if close != -1 else len(tail)]


def unattributed_refusal(reagent, sentence, start, end, article_text):
    """``None``, or the ``REFUSALS`` key for a span the snapshot did not
    attribute to the paper. The snapshot's word is missing, so the text has to
    carry it: the span's own clause may not name another supplier, and the
    article must name the antibody's supplier, gene or clone somewhere. Two
    suppliers can print the same prefixed code (R&D's and Millipore's ``MAB``
    numbering), which is what the supplier half is for."""
    named = suppliers_named(reagent_clause(sentence, start, end)
                            + " " + following_bracket(sentence, end))
    if named and not owns(reagent, named):
        return "unattributed_another_supplier"
    if not article_names(reagent, article_text):
        return "unattributed_article_never_names_it"
    return None


# ---------------------------------------------------------------------------
# A supplier whose catalogue numbers are bare digits.
#
# Cell Signaling's numbers are ``9532`` and ``12721``: all digits, so
# ``unattributed_keys`` never accepts one, and a CST paper was marked only where
# CiteAb vouched for it -- the identifier search found 8% of CiteAb's
# open-access papers for such antibodies against 90% for searchable ones (4 Dec
# 2026). A bare number is safe without CiteAb's word only where the text itself
# ties it to its supplier and its target, so ``bare_number_refusal`` asks more
# than ``unattributed_refusal`` does. Trialled on twenty CST antibodies over
# 9,721 NCBI full texts (4 Dec 2026): the traps it refuses are real -- Tocris
# "#2725", Addgene "14558", a Zenodo record "61994", a lab value "± 2,527",
# a range "1.20–41" -- and the 458 distinct new contexts it allowed read right.
# ---------------------------------------------------------------------------

#: Suppliers whose bare numbers ``unattributed_keys(bare_numbers=True)`` offers.
BARE_NUMBER_SUPPLIERS = frozenset({"Cell Signaling Technology"})
#: Cell Signaling's pack-size letters: ``9532S`` is 100 µl of 9532.
BARE_NUMBER_SUFFIXES = ("S", "T", "P", "L", "F", "BF", "SF")
#: Below this many digits a bare number is not offered at all.
BARE_NUMBER_MIN_DIGITS = 4

REFUSALS["bare_another_supplier"] = (
    "a bare supplier number CiteAb does not credit to the paper, whose own clause names "
    "another supplier")
REFUSALS["bare_not_tied_to_supplier_and_target"] = (
    "a bare supplier number CiteAb does not credit to the paper, which the text does not tie "
    "to both its supplier and its target")


def _target_names(reagent):
    """The gene, its aliases and a distinctive clone, each also as a page
    spells a trailing number: ``Beclin1``, ``beclin-1`` and ``beclin 1`` are one
    name, and so are ``PARP1`` and ``PARP-1``."""
    names = set()
    for name in [reagent["gene"]] + list(reagent.get("gene_names") or []):
        name = (name or "").strip().lower()
        if not name:
            continue
        names.add(name)
        split = re.match(r"^(.*?[a-z])[\s\-]?(\d+[a-z]?)$", name)
        if split:
            names |= {split.group(1) + sep + split.group(2) for sep in ("", "-", " ")}
    if is_distinctive_clone(reagent["clone"]):
        names.add(reagent["clone"].strip().lower())
    return names


def names_target(reagent, text):
    """Whether ``text`` names the reagent's target (gene or alias, spelled as
    ``_target_names`` allows) or its clone. The supplier does not count."""
    lowered = (text or "").lower()
    return any(re.search(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", lowered)
               for name in _target_names(reagent))


def nearest_supplier(sentence, start, end):
    """The supplier named nearest to ``sentence[start:end]``, either side, or
    ``None``. In "PARP (#9532), Bax (#5023) ... were from Cell Signaling" the
    supplier is named once for the whole list."""
    best = None
    for s_start, s_end, supplier in supplier_mentions(sentence):
        distance = start - s_end if s_end <= start else s_start - end
        if distance >= 0 and (best is None or distance < best[0]):
            best = (distance, supplier)
    return best[1] if best else None


def bare_number_refusal(reagent, sentence, start, end, article_text):
    """``None``, or the ``REFUSALS`` key for a bare number (``9532``, ``9532S``)
    the snapshot did not attribute to the paper.

    Refused where the number's own clause names any supplier but its own (or
    a company that sells it). Otherwise marked only where the text ties it to
    both its supplier and its target, one of three ways:

    * the clause names its supplier, and the article names its target or clone;
    * the clause names its target or clone, and the supplier named nearest to
      it in the sentence is its own ("PARP (#9532), ... from Cell Signaling");
    * it is printed in a pack-size form (``9532S``), which is the supplier's
      own shape, and the clause names its target or clone.
    """
    supplier = reagent["supplier"]
    own = {supplier} | SOLD_BY.get(supplier, frozenset())
    clause = reagent_clause(sentence, start, end)
    named = suppliers_named(clause)
    if (named | suppliers_named(following_bracket(sentence, end))) - own:
        return "bare_another_supplier"
    if named and names_target(reagent, article_text):
        return None
    if names_target(reagent, clause):
        if nearest_supplier(sentence, start, end) in own:
            return None
        if sentence[end - 1:end].isalpha():
            return None
    return "bare_not_tied_to_supplier_and_target"


def bare_number_keys(index):
    """``{key: ("unattributed_bare", reagent)}`` for the bare numbers of
    ``BARE_NUMBER_SUPPLIERS``, with their pack-size forms. Exact keys only:
    the collapsed form read a range "1.20–41" as 12041. A number any other
    antibody in the index carries, of any supplier, is left out: the clause
    would have to decide between them and it is not asked to."""
    record = {rrid: {} for rrid in (index.get("antibodies") or {})}
    reagents = reagents_for(record, index)
    holders = {}
    for reagent in reagents:
        for key in (("id", identifier_key(reagent["catalogue"])),
                    ("collapsed", collapse_identifier(reagent["catalogue"]))):
            if key[1]:
                holders.setdefault(key[1], set()).add(reagent["rrid"])
    keys = {}
    for reagent in reagents:
        number = reagent["catalogue"]
        if (reagent["supplier"] not in BARE_NUMBER_SUPPLIERS or not number.isdigit()
                or len(number) < BARE_NUMBER_MIN_DIGITS
                or holders.get(identifier_key(number)) != {reagent["rrid"]}):
            continue
        for form in (number,) + tuple(number + s for s in BARE_NUMBER_SUFFIXES):
            key = ("id", identifier_key(form))
            if holders.get(key[1], {reagent["rrid"]}) == {reagent["rrid"]}:
                keys.setdefault(key, ("unattributed_bare", reagent))
    return keys


def unattributed_keys(index, bare_numbers=False):
    """``{key: (kind, reagent)}`` for identifiers that name one product on
    their own, whatever paper prints them: every RRID, and every catalogue
    number that is neither all digits nor under ``MIN_COLLAPSED`` characters.

    CiteAb's paper list misses antibodies a paper plainly prints (Satoh 2012,
    PMC3506947, names HPA023873 and is credited only with sc-138763), and the
    build only looks for what the list names. These keys let it find the rest
    -- but only the forms that cannot be another product's number: a bare
    ``9532`` and a clone name stay behind the snapshot's word. A key two index
    records share is dropped, as ``lookup_keys`` drops one two reagents share.
    """
    record = {rrid: {} for rrid in (index.get("antibodies") or {})}
    keys, clashes = {}, set()

    def put(key, kind, reagent):
        if not key or not key[-1]:
            return
        if key in keys and keys[key][1]["rrid"] != reagent["rrid"]:
            clashes.add(key)
        keys.setdefault(key, (kind, reagent))

    for reagent in reagents_for(record, index):
        put(rrid_key(reagent["rrid"]), "unattributed_rrid", reagent)
        catalogue = reagent["catalogue"]
        # Searched for as before: a span found this way still passes
        # ``unattributed_refusal``, and a ``MAB`` code is read like a bare
        # number only once CiteAb has credited it (``is_shared_shape``).
        if (catalogue and not is_weak_identifier(catalogue)
                and not _NON_ALNUM.sub("", normalise_identifier(catalogue)).isdigit()):
            put(("id", identifier_key(catalogue)), "unattributed", reagent)
            put(("collapsed", collapse_identifier(catalogue)), "unattributed", reagent)
    for key in clashes:
        keys.pop(key, None)
    if bare_numbers:
        for key, hit in bare_number_keys(index).items():
            keys.setdefault(key, hit)
    return keys


# ---------------------------------------------------------------------------
# Reagents: what the snapshot says a paper used, joined to what the index knows.
# ---------------------------------------------------------------------------

def reagents_for(paper_record, index):
    """``[reagent, ...]`` for one paper — only the RRIDs the index holds.

    ``paper_record`` is ``citations.unpack``'s ``{rrid: {applications,
    ambiguous, untested_terms}}``. An RRID the index lacks has no public record
    to point at, so it is left out; the caller counts those papers.
    """
    antibodies = index.get("antibodies") or {}
    aliases_of = {}
    for alias, gene in (index.get("aliases") or {}).items():
        aliases_of.setdefault(gene, []).append(alias)
    out = []
    for rrid, use in sorted(paper_record.items()):
        record = antibodies.get(rrid)
        if not record:
            continue
        out.append({
            "rrid": rrid,
            "catalogue": (record.get("n") or "").strip(),
            "gene": record.get("g") or "",
            "gene_names": sorted(aliases_of.get(record.get("g") or "", [])),
            "supplier": record.get("s") or "",
            "clone": (record.get("cl") or "").strip(),
            "codes": record.get("a") or {},
            "qualifiers": record.get("q") or {},
            "discontinued": bool(record.get("d")),
            "used_for": list(use.get("applications") or []),
            "untested_terms": list(use.get("untested_terms") or []),
            "ambiguous": bool(use.get("ambiguous")),
        })
    return out


def lookup_keys(reagents):
    """``{key: (kind, reagent)}`` — every printed form that resolves to one of
    this paper's reagents. Keys two reagents share are dropped: a span that
    could be either is a question, not a coin toss."""
    keys, clashes = {}, set()

    def put(key, kind, reagent):
        # A key whose value half is empty would match every token that also
        # normalises to nothing -- which, for the collapsed form, is every word
        # under MIN_COLLAPSED characters. That put "and" and "the" under a
        # Cell Signaling antibody 2,500 times in one paper.
        if not key or not key[-1]:
            return
        if key in keys and keys[key][1] is not reagent:
            clashes.add(key)
        keys.setdefault(key, (kind, reagent))

    for reagent in reagents:
        put(rrid_key(reagent["rrid"]), "rrid", reagent)
        if reagent["catalogue"]:
            put(("id", identifier_key(reagent["catalogue"])), "catalogue", reagent)
            put(("collapsed", collapse_identifier(reagent["catalogue"])), "catalogue", reagent)
        if is_distinctive_clone(reagent["clone"]):
            put(("id", identifier_key(reagent["clone"])), "clone", reagent)
    for key in clashes:
        keys.pop(key, None)
    return keys


def canonical_name(reagent):
    """The antibody's name and nothing else — Europe PMC's rule for the tag.

    The RRID citation form is the one canonical spelling the literature already
    uses (``Proteintech Cat# 10782-2-AP, RRID:AB_2303286``), and it is what a
    reader can paste into a search box. Every other fact — what the paper used
    it for, what OGA found — belongs on the linked page, by the platform's
    review of 28 Sep 2026; their schema has nowhere for it in ``name``.
    """
    head = " ".join(part for part in (
        reagent["supplier"],
        f"Cat# {reagent['catalogue']}" if reagent["catalogue"] else "",
    ) if part)
    return f"{head}, RRID:{reagent['rrid']}" if head else f"RRID:{reagent['rrid']}"


def tag_for(reagent, base_url):
    """One tag: the canonical name, and the page that carries everything else.
    The URI is the gene page focused on this antibody (``?ab=``), which is
    where the home page search sends a reader who types the same number, and
    which is drawn from the live database on every visit."""
    focus = reagent["catalogue"] or reagent["rrid"]
    uri = f"{base_url.rstrip('/')}/antibodies/{quote(reagent['gene'], safe='')}/?{urlencode({'ab': focus})}"
    return {"name": canonical_name(reagent), "uri": uri}


# ---------------------------------------------------------------------------
# The article: JATS full text -> (section, text) in reading order -> sentences.
# ---------------------------------------------------------------------------

_SECTION_CUES = (
    ("supplement", "Supplementary material"),
    ("abbreviation", "Abbreviations"),
    ("competing", "Competing Interests"),
    ("conflict", "Competing Interests"),
    ("acknowledg", "Acknowledgments"),
    ("method", "Methods"),
    ("material", "Methods"),
    ("experimental procedure", "Methods"),
    ("result", "Results"),
    ("discussion", "Discussion"),
    ("conclusion", "Conclusion"),
    ("introduction", "Introduction"),
    ("background", "Introduction"),
    ("case", "Case study"),
)


def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _text_of(element):
    return re.sub(r"\s+", " ", "".join(element.itertext())).strip()


def section_name(sec_type, title):
    """Europe PMC's section word for a JATS ``<sec>``, from its ``sec-type`` and
    then its title; ``Article`` when neither says. *Results and discussion* is
    Results, because the first cue wins and the list is ordered for it."""
    for source in (sec_type or "", title or ""):
        lowered = source.lower()
        for cue, name in _SECTION_CUES:
            if cue in lowered:
                return name
    return DEFAULT_SECTION


def _walk(element, section, out):
    """Depth-first over a body, emitting ``(section, text)`` per paragraph-like
    block. Tables and figures are their own sections whatever they sit in;
    the reference list is skipped, since a catalogue number there is somebody
    else's paper."""
    name = _local(element.tag)
    if name == "ref-list":
        return
    if name == "sec":
        title = element.find("title")
        derived = section_name(element.get("sec-type"), _text_of(title) if title is not None else "")
        # A subsection that names no section of its own ("Antibodies" under
        # "Materials and methods") is still in its parent's.
        if derived != DEFAULT_SECTION:
            section = derived
    elif name == "table-wrap":
        section = "Table"
    elif name == "fig":
        section = "Figure"
    if name == "tr":
        # A row is the unit, cells joined by a space: `itertext` over a row runs
        # `MAB7778` into `Bio-Techne` as one token, and a cell on its own has no
        # neighbour to be the context the platform requires.
        text = " ".join(t for t in (_text_of(cell) for cell in element) if t)
        if text:
            out.append((section, text))
        return
    if name in ("p", "title", "caption", "label", "list-item"):
        # Leaves. `caption` may itself hold <p>; take the whole block once,
        # here, and do not descend.
        text = _text_of(element)
        if text:
            out.append((section, text))
        return
    for child in element:
        _walk(child, section, out)


def sections_from_jats(xml_text):
    """``[(section, text), ...]`` in reading order from a Europe PMC full-text
    XML document. Title first, then the abstract(s), then the body and the
    back matter."""
    root = ElementTree.fromstring(xml_text)
    article = root if _local(root.tag) == "article" else next(
        (el for el in root.iter() if _local(el.tag) == "article"), root)
    out = []
    front = article.find("front")
    if front is not None:
        for title in front.iter():
            if _local(title.tag) == "article-title":
                text = _text_of(title)
                if text:
                    out.append(("Title", text))
                break
        for abstract in front.iter():
            if _local(abstract.tag) == "abstract":
                for block in abstract.iter():
                    if _local(block.tag) == "p":
                        text = _text_of(block)
                        if text:
                            out.append(("Abstract", text))
    body = article.find("body")
    if body is not None:
        _walk(body, DEFAULT_SECTION, out)
    back = article.find("back")
    if back is not None:
        _walk(back, DEFAULT_SECTION, out)
    return out


#: A full stop that does not end a sentence: after a label a methods section
#: uses in front of a catalogue number, or after a single letter (an initial,
#: a figure panel). Not after a digit -- "at 1:1000. Blots were" is a boundary,
#: and a decimal point is never followed by the space `_BOUNDARY` requires.
_NO_BREAK_BEFORE = re.compile(
    r"(?:\b(?:cat|no|nos|fig|figs|ref|refs|et al|e\.g|i\.e|vs|approx|ca|inc|co|ltd|"
    r"corp|dr|prof|mr|mrs|ms|st|sp|spp|[A-Za-z])\.)$", re.I)
_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[\"“])")


def sentences(text):
    """Split one block into sentences, conservatively: a wrong split only
    shortens the context either side of a span, never loses one."""
    out, start = [], 0
    for match in _BOUNDARY.finditer(text):
        candidate = text[start:match.start()]
        if _NO_BREAK_BEFORE.search(candidate):
            continue
        out.append(candidate)
        start = match.end()
    tail = text[start:]
    if tail.strip():
        out.append(tail)
    return out


# ---------------------------------------------------------------------------
# Matching a sentence against a paper's reagents.
# ---------------------------------------------------------------------------

def spans_in(sentence, keys):
    """``[(start, end, kind, reagent)]`` for every identifier of this paper's
    printed in the sentence. RRIDs first, so ``RRID:AB_2881555`` is one span and
    not an RRID inside a catalogue-shaped token."""
    found = []
    for match in RRID_RE.finditer(sentence):
        hit = keys.get(rrid_key(match.group(1) or match.group(2)))
        if hit:
            found.append((match.start(), match.end(), hit[0], hit[1]))
    has_context = None
    for match in TOKEN_RE.finditer(sentence):
        token = match.group(0)
        hit = keys.get(("id", identifier_key(token)))
        if not hit:
            collapsed = collapse_identifier(token)
            hit = keys.get(("collapsed", collapsed)) if collapsed else None
        if not hit:
            continue
        if any(s < match.end() and match.start() < e for s, e, _, _ in found):
            continue
        if is_weak_identifier(token):
            # A short number is a catalogue number only where the sentence
            # says antibody, and never where it is a dilution or carries a
            # unit. The snapshot says the paper used the reagent; it does not
            # say that every "3872" in the paper is it.
            if looks_like_measurement(sentence, match.start(), match.end()):
                continue
            if has_context is None:
                has_context = bool(_ANTIBODY_CONTEXT_RE.search(sentence))
            if not has_context:
                continue
        # The tokeniser admits a full stop inside an identifier (`p38.MAPK`),
        # so one ending a sentence rides along: `IIH6C4.` was highlighted with
        # its full stop. The mark lands on the identifier alone.
        end = match.end()
        while end > match.start() + 1 and sentence[end - 1] == ".":
            end -= 1
        found.append((match.start(), end, hit[0], hit[1]))
    found.sort()
    return found


def annotate(blocks, reagents, base_url, refused=None, extra=None, added=None):
    """``(anns, dropped)`` for one article, in reading order.

    ``refused``, when given, is a list that receives one dict per span not
    annotated because it is another supplier's product carrying the same
    all-digit number (``shared_number_refusal``) — the report lists them.

    ``blocks`` is ``sections_from_jats``'s output. Sentences are numbered from 1
    across the article, chunks within the sentence, and every annotation quotes
    what the article printed: ``exact`` is the identifier as typeset, so a mark
    can land on it, and the tag is where the normalised lookup shows.

    ``dropped`` counts spans with no text either side — an identifier that is
    the whole of its sentence, which the platform will not take (at least one
    of prefix and postfix is mandatory). Counted rather than silently skipped.
    """
    keys = lookup_keys(reagents)
    if extra:
        # The paper's own reagents win every key they hold; an identifier the
        # snapshot did not credit only fills a key nothing else claims.
        for key, hit in extra.items():
            keys.setdefault(key, hit)
    if not keys:
        return [], 0
    anns, dropped, sentence_no = [], 0, 0
    article_text = " ".join(text for _, text in blocks)
    for section, text in blocks:
        for sentence in sentences(text):
            sentence_no += 1
            chunk = 0
            for start, end, kind, reagent in spans_in(sentence, keys):
                prefix = sentence[max(0, start - CONTEXT_CHARS):start]
                postfix = sentence[end:end + CONTEXT_CHARS]
                if kind == "unattributed":
                    reason = unattributed_refusal(reagent, sentence, start, end, article_text)
                elif kind == "unattributed_bare":
                    reason = bare_number_refusal(reagent, sentence, start, end, article_text)
                elif kind in ("rrid", "unattributed_rrid"):
                    reason = None
                else:
                    reason = shared_number_refusal(reagent, sentence, start, end, article_text)
                if reason:
                    if refused is not None:
                        refused.append({"reason": reason, "rrid": reagent["rrid"],
                                        "catalogue": reagent["catalogue"],
                                        "context": prefix + "[" + sentence[start:end] + "]" + postfix})
                    continue
                if not (prefix or postfix):
                    dropped += 1
                    continue
                if added is not None and kind.startswith("unattributed"):
                    added.append({"rrid": reagent["rrid"], "catalogue": reagent["catalogue"],
                                  "section": section, "kind": kind,
                                  "context": prefix + "[" + sentence[start:end] + "]" + postfix})
                chunk += 1
                anns.append({
                    "position": f"{sentence_no}.{chunk}",
                    "prefix": prefix,
                    "exact": sentence[start:end],
                    "postfix": postfix,
                    "section": section if section in FULL_TEXT_SECTIONS else DEFAULT_SECTION,
                    "type": ANNOTATION_TYPE,
                    "tags": [tag_for(reagent, base_url)],
                })
    return anns, dropped


_MARKUP_RE = re.compile(r"<[^>]+>")
#: Inline formatting, removed with nothing in its place, so the text matches the
#: record Europe PMC displays: ``Ca<sup>2+</sup>`` is ``Ca2+``, not ``Ca 2+``.
#: Europe PMC requires ``exact`` with its ``prefix`` and ``postfix`` to match the
#: record's text (email, 6 Oct 2026), and a gene name in italics sits inside
#: the context of most spans. Every other tag (a structured abstract's
#: headings, a paragraph break) still stands for a space.
_INLINE_MARKUP_RE = re.compile(
    r"</?(?:i|b|em|strong|sup|sub|u|span|a|sc|small|font|mml:[a-z]+)(?:\s[^>]*)?/?>", re.I)


def abstract_blocks(record):
    """``[(section, text)]`` for a PubMed record: the title and the abstract,
    which is all Europe PMC shows for a paper it holds without full text.
    A structured abstract arrives with HTML headings; the tags go, the words
    stay. Same shape as ``sections_from_jats``'s output, so ``annotate``
    reads both."""
    out = []
    for section, key in (("Title", "title"), ("Abstract", "abstract")):
        raw = _INLINE_MARKUP_RE.sub("", record.get(key) or "")
        text = re.sub(r"\s+", " ", _MARKUP_RE.sub(" ", raw)).strip()
        if text:
            out.append((section, text))
    return out


def row_for(src, article_id, provider, anns):
    return {"src": src, "id": str(article_id), "provider": provider, "anns": anns}


def validate_row(row, provider=None):
    """Every rule Europe PMC's own validator applies to a named-entity row, as a
    list of problems; empty means submittable. ``provider`` is the name the
    validator is run with; left ``None`` (a dry run, which has no id yet) the
    row's own is only required to be there.

    The validator (github.com/EuropePMC/EuropePMC-Annotation-Validator) is a
    Python 2 program that checks each line against ``ne_annotation_schema.json``
    — vendored at ``core/data/europepmc_ne_annotation_schema.json`` (the live
    copy it downloads) beside its repository's ``..._github.json``, and the
    test derives the required keys from that file rather than retyping them —
    plus two rules in its code: the ``provider`` on every row must be the one
    supplied, and an annotation must carry a ``prefix`` or a ``postfix``. Run
    over every row before writing, because the platform's own answer comes an
    hour later by email. The first sample lacked ``type`` and passed the
    earlier version of this function; every row would have been refused.
    """
    problems = []
    extra = sorted(set(row) - set(SUBMISSION_KEYS))
    if extra:
        problems.append(f"unexpected key(s) {extra}: a row is exactly {list(SUBMISSION_KEYS)}")
    if row.get("src") not in SOURCES:
        problems.append(f"src {row.get('src')!r} is not one of {sorted(SOURCES)}")
    if not str(row.get("id") or "").strip():
        problems.append("id is empty")
    if not str(row.get("provider") or "").strip():
        problems.append("provider is empty")
    elif provider is not None and row.get("provider") != provider:
        # The validator's first rule in code: every row names the provider it
        # is run with, character for character.
        problems.append(f"provider {row.get('provider')!r} is not the supplied {provider!r}")
    anns = row.get("anns")
    if not anns:
        problems.append("anns is empty")
        return problems
    for i, ann in enumerate(anns):
        where = f"anns[{i}]"
        if not ann.get("exact"):
            problems.append(f"{where}.exact is empty")
        if not str(ann.get("type") or "").strip():
            problems.append(f"{where}.type is empty (every annotation carries {ANNOTATION_TYPE!r})")
        # The validator reads `annotation['prefix'] or annotation['postfix']`,
        # so a missing key is a KeyError there, not a pass: both keys are
        # present on every annotation, and at least one is not empty.
        missing = [k for k in ("prefix", "postfix") if k not in ann]
        if missing:
            problems.append(f"{where} lacks {missing}: the validator reads both keys")
        if not (ann.get("prefix") or ann.get("postfix")):
            problems.append(f"{where} has neither prefix nor postfix")
        # Required by the schema the validator downloads (not by its GitHub copy).
        if "position" not in ann:
            problems.append(f"{where}.position is missing (the live schema requires it)")
        elif not re.fullmatch(r"\d+\.\d+", str(ann.get("position") or "")):
            problems.append(f"{where}.position {ann.get('position')!r} is not <sentence>.<chunk>")
        allowed = FULL_TEXT_SECTIONS if row.get("src") == "PMC" else ABSTRACT_SECTIONS
        if ann.get("section") and ann["section"] not in allowed:
            problems.append(f"{where}.section {ann['section']!r} is not one of {list(allowed)} "
                            f"for src {row.get('src')!r}")
        tags = ann.get("tags")
        if not tags:
            problems.append(f"{where}.tags is empty")
            continue
        for j, tag in enumerate(tags):
            if not str(tag.get("name") or "").strip():
                problems.append(f"{where}.tags[{j}].name is empty")
            if not str(tag.get("uri") or "").startswith("http"):
                problems.append(f"{where}.tags[{j}].uri is not absolute")
    return problems


# ---------------------------------------------------------------------------
# Europe PMC: which of our papers it holds as open-access full text, and the text.
# ---------------------------------------------------------------------------

def _agent(email):
    return USER_AGENT + (f" (mailto:{email})" if email else "")


#: Every way a request to Europe PMC fails on the wire. ``OSError`` covers
#: URLError, HTTPError, timeouts and resets; ``HTTPException`` a reply cut off
#: part-way (``IncompleteRead``), which stopped the 4 Dec new-papers run;
#: ``ValueError`` a body that is not the JSON it should be.
NETWORK_ERRORS = (OSError, ValueError, http.client.HTTPException)

#: How long to wait before each further try of a request Europe PMC refused or
#: dropped. It answered 503 to most of a run for stretches of 4 Dec 2026, and a
#: batch given up on is a gap the next run has to fill.
RETRY_WAITS = (0, 10, 30, 90)


def _retrying(call, sleep, waits=RETRY_WAITS):
    """``call()``, tried again after each wait in ``waits`` on a network error;
    the last error is raised."""
    error = None
    for wait in waits:
        if wait:
            sleep(wait)
        try:
            return call()
        except NETWORK_ERRORS as exc:
            error = exc
    raise error


def fetch_json(url, email):
    # A caller catches OSError, not URLError: a connection Europe PMC resets
    # mid-reply is a ConnectionResetError, which URLError does not cover, and it
    # stopped the first full run at the preprint step (4 Dec 2026).
    request = Request(url, headers={"User-Agent": _agent(email), "Accept": "application/json"})
    with urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_text(url, email):
    request = Request(url, headers={"User-Agent": _agent(email)})
    with urlopen(request, timeout=120) as response:
        return response.read().decode("utf-8")


def records_from(payload):
    """``{pmid: {pmcid, open_access, title, abstract}}`` out of one search response — keyed on
    the id we asked with, as ``citations_doi.dois_from`` is. THIS IS THE
    FUNCTION TO CHANGE if ``--check`` shows a different shape."""
    out = {}
    for row in (payload.get("resultList") or {}).get("result") or []:
        pmid = (row.get("pmid") or "").strip()
        if not pmid:
            continue
        out[pmid] = {
            "pmcid": (row.get("pmcid") or "").strip(),
            "open_access": str(row.get("isOpenAccess") or "").upper() == "Y",
            "title": (row.get("title") or "").strip(),
            "abstract": (row.get("abstractText") or "").strip(),
        }
    return out


def search_records(pmids, email):
    query = "(" + " OR ".join(f"EXT_ID:{i}" for i in pmids) + ") AND SRC:MED"
    url = SEARCH_ENDPOINT + "?" + urlencode({"query": query, "format": "json",
                                             "resultType": "core", "pageSize": PAGE_SIZE})
    return records_from(fetch_json(url, email))


def full_text(pmcid, email):
    return fetch_text(FULLTEXT_ENDPOINT.format(pmcid=pmcid), email)


def preprints_from(payload):
    """``{preprint id: {journal, title, abstract}}`` out of one search response.

    ``journal`` is the PubMed id of the article the preprint became, from a
    ``commentCorrection`` of type ``Preprint of`` whose source is ``MED``, or
    ``""``. ``title`` and ``abstract`` are the preprint's own, which its own
    record (``src: "PPR"``) is annotated on."""
    out = {}
    for row in (payload.get("resultList") or {}).get("result") or []:
        ppr = (row.get("id") or "").strip()
        if not ppr:
            continue
        links = ((row.get("commentCorrectionList") or {}).get("commentCorrection") or [])
        pmids = [str(c.get("id") or "").strip() for c in links
                 if c.get("type") == "Preprint of" and c.get("source") == "MED"]
        out[ppr] = {"journal": next((p for p in pmids if p.isdigit()), ""),
                    "title": (row.get("title") or "").strip(),
                    "abstract": (row.get("abstractText") or "").strip()}
    return out


def search_preprints(ids, email):
    query = "(" + " OR ".join(f"EXT_ID:{i}" for i in ids) + ") AND SRC:PPR"
    url = SEARCH_ENDPOINT + "?" + urlencode({"query": query, "format": "json",
                                             "resultType": "core", "pageSize": PAGE_SIZE})
    return preprints_from(fetch_json(url, email))


class Cache:
    """What Europe PMC has already answered, on disk, so a run that stops
    part-way does not ask again. One JSON of records; one XML file per PMC id."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.records_path = self.directory / "records.json"
        self.texts = self.directory / "fulltext"
        self.texts.mkdir(exist_ok=True)
        self.records = {}
        if self.records_path.exists():
            self.records = json.loads(self.records_path.read_text(encoding="utf-8"))
        self.preprints_path = self.directory / "preprints.json"
        self.preprints = {}
        if self.preprints_path.exists():
            self.preprints = json.loads(self.preprints_path.read_text(encoding="utf-8"))

    def save_preprints(self):
        temporary = self.preprints_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.preprints), encoding="utf-8")
        temporary.replace(self.preprints_path)

    def save_records(self):
        temporary = self.records_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.records), encoding="utf-8")
        temporary.replace(self.records_path)

    def text_path(self, pmcid):
        return self.texts / f"{pmcid}.xml"

    def get_text(self, pmcid):
        path = self.text_path(pmcid)
        return path.read_text(encoding="utf-8") if path.exists() else None

    def put_text(self, pmcid, xml_text):
        self.text_path(pmcid).write_text(xml_text, encoding="utf-8")

    def _ncbi_path(self, pmcid):
        directory = self.directory / "ncbi_fulltext"
        directory.mkdir(exist_ok=True)
        return directory / f"{pmcid}.xml"

    def get_ncbi(self, pmcid):
        """NCBI's copy, ``""`` when NCBI returned no body, ``None`` if never asked."""
        path = self._ncbi_path(pmcid)
        return path.read_text(encoding="utf-8") if path.exists() else None

    def put_ncbi(self, pmcid, xml_text):
        self._ncbi_path(pmcid).write_text(xml_text or "", encoding="utf-8")


def _say(*args, **kwargs):
    kwargs.setdefault("flush", True)
    print(*args, **kwargs)


def _batches(items, size):
    for start in range(0, len(items), size):
        yield items[start:start + size]


def papers_with_reagents(artefact, index):
    """``[(identifier, reagents)]`` for every paper in the snapshot that used
    at least one antibody the index holds. Preprints are returned too; the
    caller decides what to do with them."""
    out = []
    for identifier, slot in (artefact.get("by_pmid") or {}).items():
        record = unpack(artefact["papers"][slot], artefact["rrids"], artefact.get("tokens") or [])
        reagents = reagents_for(record, index)
        out.append((identifier, reagents))
    return out


# ---------------------------------------------------------------------------
# Screening on NCBI's copy before downloading Europe PMC's.
#
# Europe PMC's full text is the slow download of a build (30-60 s a request and
# a 500 in five on 4 Dec 2026), and most papers found by a search mark nothing
# (392 of 5,842 in the Cell Signaling trial). NCBI's copy of the same article
# is a batch request away, so with ``screen`` the build reads NCBI's text first
# and downloads Europe PMC's only where NCBI's yields a mark. **Every row is
# still built from Europe PMC's text**: NCBI's differs in structure (keywords,
# section titles, figures kept apart, TeX copies of formulas), so its
# sentence numbers and sometimes its context do not match the record Europe
# PMC displays (160 papers compared, 4 Dec 2026: of 147 with marks, 143 had the
# same words either side and 74 the same rows). The screen only decides
# whether to download; a paper it drops is listed in the report with why.
# ---------------------------------------------------------------------------

NCBI_EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
NCBI_TOOL = "oga_europepmc_annotations"
NCBI_BATCH = 40
NCBI_DELAY = 0.34                 # NCBI asks for at most 3 requests a second without a key
_NCBI_ARTICLE_RE = re.compile(r"<article[\s>].*?</article>", re.S)
_NCBI_PMCID_RE = re.compile(r'<article-id pub-id-type="(?:pmcid|pmc)"[^>]*>(?:PMC)?(\d+)</article-id>')

SCREEN_REASONS = {
    "no_mark_in_ncbi_text": ("NCBI's copy of the full text prints nothing this build would mark, "
                             "so Europe PMC's was not downloaded"),
    "ncbi_has_no_full_text": "NCBI returned no body for it; Europe PMC's was downloaded unscreened",
    "ncbi_text_unreadable": "NCBI's copy could not be parsed; Europe PMC's was downloaded unscreened",
    "ncbi_fetch_failed": "NCBI could not be asked; Europe PMC's was downloaded unscreened",
}


def ncbi_full_texts(pmcids):
    """``{pmcid: article XML}`` for the PMC ids NCBI's efetch returns with a
    body. Up to ``NCBI_BATCH`` at a time. No email or other personal detail is
    sent; the tool name is."""
    data = urlencode({"db": "pmc", "tool": NCBI_TOOL,
                      "id": ",".join(p.replace("PMC", "") for p in pmcids)}).encode()
    request = Request(NCBI_EFETCH, data=data, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=180) as response:
        text = response.read().decode("utf-8")
    out = {}
    for article in _NCBI_ARTICLE_RE.findall(text):
        found = _NCBI_PMCID_RE.search(article)
        if found and "<body" in article:
            out["PMC" + found.group(1)] = article
    return out


def screen_blocks(xml_text):
    """``sections_from_jats`` plus what NCBI's copy keeps where that walk does
    not read it as Europe PMC's does: its ``<floats-group>`` of figures and
    tables, and every table row on its own, since NCBI nests some tables
    inside a paragraph and the cells then run together ("MilliporeMAB3420").
    A mark in a table is still a reason to download; for a yes-or-no screen,
    a row read twice costs nothing."""
    blocks = sections_from_jats(xml_text)
    root = ElementTree.fromstring(xml_text)
    for element in root.iter():
        if _local(element.tag) == "floats-group":
            _walk(element, DEFAULT_SECTION, blocks)
        elif _local(element.tag) == "tr":
            _walk(element, "Table", blocks)
    return blocks


def _screen(candidates, cache, extra, base_url, screen, sleep, delay, say):
    """``{pmcid: reason}`` for every open-access full text the candidates need
    and Europe PMC's cache lacks; ``"kept"`` where NCBI's copy yields a mark."""
    need = {}
    for pmid, reagents in candidates:
        record = cache.records.get(pmid) or {}
        pmcid = record.get("pmcid")
        if pmcid and record.get("open_access") and not cache.text_path(pmcid).exists():
            need.setdefault(pmcid, []).extend(reagents)
    if not need:
        return {}
    ask = [p for p in sorted(need) if cache.get_ncbi(p) is None]
    if ask:
        say(f"Screening {len(need):,} full texts on NCBI's copy first "
            f"({len(ask):,} to fetch, {NCBI_BATCH} a request)...")
    failed = set()
    for batch in _batches(ask, NCBI_BATCH):
        try:
            found = _retrying(lambda: screen(batch), sleep)
        except NETWORK_ERRORS as exc:
            failed.update(batch)
            say(f"  NCBI batch failed ({exc}); those are downloaded unscreened")
            continue
        for pmcid in batch:
            cache.put_ncbi(pmcid, found.get(pmcid, ""))
        sleep(max(delay, NCBI_DELAY))
    verdicts = {}
    for pmcid, reagents in need.items():
        if pmcid in failed:
            verdicts[pmcid] = "ncbi_fetch_failed"
            continue
        xml_text = cache.get_ncbi(pmcid)
        if not xml_text:
            verdicts[pmcid] = "ncbi_has_no_full_text"
            continue
        try:
            blocks = screen_blocks(xml_text)
        except ElementTree.ParseError:
            verdicts[pmcid] = "ncbi_text_unreadable"
            continue
        anns, _ = annotate(blocks, reagents, base_url, extra=extra)
        verdicts[pmcid] = "kept" if anns else "no_mark_in_ncbi_text"
    return verdicts


def _prefetch(candidates, cache, email, fetch, workers, say, skip=frozenset()):
    """Download, ``workers`` at a time, every open-access full text the
    candidates need and the cache lacks. A failure is left for the reading
    loop, which asks once more and reports it."""
    from concurrent.futures import ThreadPoolExecutor
    wanted = sorted({(cache.records.get(pmid) or {}).get("pmcid") for pmid, _ in candidates
                     if (cache.records.get(pmid) or {}).get("open_access")} - {None, ""})
    wanted = [p for p in wanted if not cache.text_path(p).exists() and p not in skip]
    if not wanted:
        return
    say(f"Downloading {len(wanted):,} open-access full texts, {workers} at a time...")
    done = [0]

    def one(pmcid):
        for wait in (0, 5, 20):
            time.sleep(wait)
            try:
                cache.put_text(pmcid, fetch(pmcid, email))
                break
            except NETWORK_ERRORS:
                continue
        done[0] += 1
        if done[0] % 250 == 0:
            say(f"  {done[0]:,} of {len(wanted):,}")
        time.sleep(DELAY_SECONDS)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, wanted))


class _RefusalSink(list):
    """A list ``annotate`` appends to, which files each refusal under the
    article it came from, in the build's one list."""

    def __init__(self, into, article_id):
        super().__init__()
        self._into, self._id = into, article_id

    def append(self, item):
        self._into.append({"id": self._id, **item})


def build(artefact, index, provider, cache, email=None, limit=0, delay=DELAY_SECONDS,
          base_url=None, say=_say, search=search_records, fetch=full_text, sleep=time.sleep,
          preprint_search=search_preprints, unattributed_ids=True, discovered=None, workers=1,
          bare_numbers=False, screen=None):
    """Every submittable row, and a report that names what was left out.

    Returns ``(rows, report)``. ``report["left_out"]`` is a dict of reason ->
    list of identifiers, printed by the caller: a count with no list under it
    invents the noun, and here several different nouns share one count.

    **Abstract-only papers are annotated only where their title or abstract
    prints an identifier.** A link on the title of a paper that does not name
    the antibody was proposed and declined by Europe PMC (6 Oct 2026); it is not
    built.

    **A preprint is annotated twice over, and only where an identifier is
    printed.** On its own record (``src: "PPR"``, its title and abstract --
    Europe PMC's instruction of 6 Oct 2026), and through the journal article it
    became (``Preprint of`` on its record), whose reagents it joins, so the
    preprint's attribution never draws a mark on text that does not name the
    reagent.

    **A paper found by searching for an identifier** (``discovered``,
    ``{pmid: [what found it]}`` from ``core/europepmc_discovery.py``) is read
    with no attributed reagents, so it is marked only where its own text prints
    an identifier ``unattributed_keys`` accepts and ``unattributed_refusal``
    lets through: the search is a reason to read the paper, never a mark.

    ``workers`` above 1 downloads the open-access full texts that are not yet
    cached that many at a time before the papers are read; the reading itself
    is unchanged and still in order.

    ``screen`` (``ncbi_full_texts``, or a stand-in) reads NCBI's copy of each
    full text not yet cached and downloads Europe PMC's only where NCBI's
    yields a mark. Rows always come from Europe PMC's text. The report's
    ``screen`` names every paper screened out and every one downloaded
    unscreened, with why, and lists apart a paper kept on NCBI's word whose
    Europe PMC text then marked nothing.
    """
    base_url = base_url or index.get("source") or "https://onlygoodantibodies.co.uk"
    left_out = {"preprint_not_printed": [], "preprint_not_in_europe_pmc": [],
                "no_public_record": [],
                "not_in_europe_pmc": [], "text_fetch_failed": [],
                "identifier_not_printed": []}
    where = {"abstract": [], "full_text": [], "no_open_access_full_text": [],
             "open_access_not_printed": []}
    preprints = {"own_record": [], "via_journal_version": [], "journal_version_added": [],
                 "journal_version_already_in_snapshot": [], "lookup_failed": []}
    # Identifiers that name one product on their own, found in a paper whether
    # or not CiteAb credits it (``unattributed_keys``); off, the build looks
    # only for what the snapshot names, as it did until 4 Dec 2026.
    extra = unattributed_keys(index, bare_numbers=bare_numbers) if unattributed_ids else None
    unattributed = []
    candidates, pending = {}, []
    for identifier, reagents in papers_with_reagents(artefact, index):
        if not reagents:
            left_out["no_public_record"].append(identifier)
        elif not identifier.isdigit():
            pending.append((identifier, reagents))
        else:
            candidates[identifier] = list(reagents)
    failures = 0

    # Preprints: which journal article each became, asked once and cached.
    # A preprint cached before its title and abstract were kept (a bare string)
    # is asked for again.
    unknown = [i for i, _ in pending
               if i not in cache.preprints or isinstance(cache.preprints[i], str)]
    if unknown:
        say(f"Asking Europe PMC which journal article {len(unknown):,} preprints became...")
    for batch in _batches(unknown, BATCH):
        try:
            found = _retrying(lambda: preprint_search(batch, email), sleep)
        except NETWORK_ERRORS as exc:
            failures += 1
            say(f"  preprint batch failed ({exc}); continuing")
            continue
        for ppr in batch:
            # None: Europe PMC holds no such preprint -- listed apart from one
            # it holds that prints nothing, since those are two facts.
            cache.preprints[ppr] = found.get(ppr)
        cache.save_preprints()
        sleep(delay)
    rows, contextless, refused = [], 0, []
    for ppr, reagents in pending:
        record = cache.preprints.get(ppr, "missing")
        if record == "missing" or isinstance(record, str):
            preprints["lookup_failed"].append(ppr)
            continue
        if record is None:
            left_out["preprint_not_in_europe_pmc"].append(ppr)
            continue
        # The preprint's own record: its title and abstract.
        anns, dropped = annotate(abstract_blocks(record), reagents, base_url,
                                 refused=_RefusalSink(refused, ppr),
                                 extra=extra, added=_RefusalSink(unattributed, ppr))
        contextless += dropped
        if anns:
            rows.append(row_for("PPR", ppr, provider, anns))
            preprints["own_record"].append(ppr)
        pmid = record.get("journal") or ""
        if not pmid:
            if not anns:
                left_out["preprint_not_printed"].append(ppr)
            continue
        preprints["via_journal_version"].append(ppr)
        if pmid in candidates:
            preprints["journal_version_already_in_snapshot"].append(pmid)
            have = {r["rrid"] for r in candidates[pmid]}
            candidates[pmid] += [r for r in reagents if r["rrid"] not in have]
        else:
            preprints["journal_version_added"].append(pmid)
            candidates[pmid] = list(reagents)
    found_by_search = {"papers": [], "annotated": [], "not_printed": []}
    if discovered:
        if extra is None:
            extra = unattributed_keys(index, bare_numbers=bare_numbers)
        for pmid in discovered:
            if pmid not in candidates:
                candidates[pmid] = []
                found_by_search["papers"].append(pmid)
    searched = set(found_by_search["papers"])
    candidates = list(candidates.items())
    if limit:
        candidates = candidates[:limit]

    # A record cached before abstracts were kept is asked for again.
    unknown = [pmid for pmid, _ in candidates
               if "abstract" not in (cache.records.get(pmid) or {})]
    if unknown:
        say(f"Asking Europe PMC about {len(unknown):,} papers "
            f"({len(cache.records):,} already cached)...")
    for batch in _batches(unknown, BATCH):
        try:
            found = _retrying(lambda: search(batch, email), sleep)
        except NETWORK_ERRORS as exc:
            failures += 1
            say(f"  batch failed ({exc}); continuing")
            continue
        # Europe PMC drops some ids from an OR-joined query that it answers one
        # at a time: five PubMed ids asked together returned none, and each
        # alone returned its record (5 Dec 2026, 451 of 750 papers "not in
        # Europe PMC"). So an id a batch leaves out is asked once on its own.
        if len(batch) > 1:
            for pmid in [p for p in batch if p not in found]:
                try:
                    found.update(_retrying(lambda: search([pmid], email), sleep))
                except NETWORK_ERRORS:
                    pass
                sleep(delay)
        for pmid in batch:
            # A paper Europe PMC did not return at all is recorded as such, so
            # the next run does not ask again; there is nothing to anchor to.
            cache.records[pmid] = found.get(
                pmid, {"pmcid": "", "open_access": False, "title": "", "abstract": ""})
        cache.save_records()
        sleep(delay)

    verdicts = _screen(candidates, cache, extra, base_url, screen, sleep, delay, say) if screen else {}
    screened = {"screened_out": [], "downloaded_unscreened": [], "kept": [],
                "kept_but_europe_pmc_marked_nothing": []}
    skip = {p for p, v in verdicts.items() if v == "no_mark_in_ncbi_text"}
    if workers > 1:
        _prefetch(candidates, cache, email, fetch, workers, say, skip=skip)

    for pmid, reagents in candidates:
        record = cache.records.get(pmid)
        if not record:
            left_out["text_fetch_failed"].append(pmid)
            continue
        if not (record.get("title") or record.get("abstract")):
            left_out["not_in_europe_pmc"].append(pmid)
            continue
        pmcid = record.get("pmcid")
        has_full_text = bool(pmcid and record.get("open_access"))
        annotated = False
        # Every paper: the identifiers printed in the title or abstract, on
        # the PubMed record, which is all Europe PMC shows without full text.
        anns, dropped = annotate(abstract_blocks(record), reagents, base_url,
                                 refused=_RefusalSink(refused, pmid),
                                 extra=extra, added=_RefusalSink(unattributed, pmid))
        contextless += dropped
        if anns:
            rows.append(row_for("MED", pmid, provider, anns))
            where["abstract"].append(pmid)
            annotated = True
        # Open-access full text: the identifiers printed anywhere in it, on
        # the PMC record, which is the view a reader of the full text is on.
        verdict = verdicts.get(pmcid) if has_full_text else None
        if verdict == "no_mark_in_ncbi_text":
            screened["screened_out"].append({"pmid": pmid, "pmcid": pmcid, "reason": verdict})
        elif verdict and verdict != "kept":
            screened["downloaded_unscreened"].append({"pmid": pmid, "pmcid": pmcid,
                                                      "reason": verdict})
        elif verdict == "kept":
            screened["kept"].append(pmcid)
        if has_full_text and verdict != "no_mark_in_ncbi_text":
            xml_text = cache.get_text(pmcid)
            if xml_text is None:
                try:
                    xml_text = _retrying(lambda: fetch(pmcid, email), sleep)
                except NETWORK_ERRORS as exc:
                    failures += 1
                    say(f"  {pmcid}: full text failed ({exc}); continuing")
                    xml_text = None
                else:
                    cache.put_text(pmcid, xml_text)
                    sleep(delay)
            blocks = None
            if xml_text is not None:
                try:
                    blocks = sections_from_jats(xml_text)
                except ElementTree.ParseError:
                    blocks = None
            if blocks is None:
                left_out["text_fetch_failed"].append(pmid)
            else:
                anns, dropped = annotate(blocks, reagents, base_url,
                                         refused=_RefusalSink(refused, pmcid),
                                         extra=extra, added=_RefusalSink(unattributed, pmcid))
                contextless += dropped
                if anns:
                    rows.append(row_for("PMC", pmcid, provider, anns))
                    where["full_text"].append(pmid)
                    annotated = True
                else:
                    where["open_access_not_printed"].append(pmid)
                    if verdict == "kept":
                        screened["kept_but_europe_pmc_marked_nothing"].append(pmcid)
        elif not has_full_text:
            where["no_open_access_full_text"].append(pmid)
        if verdict == "no_mark_in_ncbi_text" and not annotated:
            # Not read on Europe PMC, so neither "the text did not bear it
            # out" nor a CiteAb gap: it is listed under the screen.
            continue
        if pmid in searched:
            # Found by a search, so CiteAb says nothing about it: a paper the
            # text then does not bear out is the search's noise, not a gap.
            if annotated:
                found_by_search["annotated"].append(pmid)
            elif pmid not in left_out["text_fetch_failed"]:
                found_by_search["not_printed"].append(pmid)
        elif not annotated and pmid not in left_out["text_fetch_failed"]:
            # CiteAb says the paper used it; nothing Europe PMC holds prints
            # an identifier of it. Named-entity annotations need the characters.
            left_out["identifier_not_printed"].append(pmid)

    busiest = max(((len(r["anns"]), r["id"]) for r in rows), default=(0, ""))
    report = {
        "papers_in_snapshot": len(artefact.get("by_pmid") or {}),
        "candidates": len(candidates),
        "papers_annotated": len(set(where["abstract"]) | set(where["full_text"])),
        "rows": len(rows),
        "annotations": sum(len(r["anns"]) for r in rows),
        # Named, because a total cannot show one paper carrying thousands: the
        # first run put 2,519 on one article and the total read as plausible.
        "most_annotated": {"id": busiest[1], "annotations": busiest[0]},
        "contextless_spans": contextless,
        "refused_spans": refused,
        "unattributed_spans": unattributed,
        "found_by_search": found_by_search,
        "screen": screened if screen else None,
        "where": where,
        "preprints": preprints,
        "left_out": left_out,
        "failures": failures,
    }
    return rows, report


def print_report(report, say=_say):
    say()
    say(f"  papers in the snapshot        {report['papers_in_snapshot']:>7,}")
    say(f"  with a public OGA record      {report['candidates']:>7,}  (PubMed ids only)")
    where = report["where"]
    say(f"  papers annotated              {report['papers_annotated']:>7,}  (an identifier printed somewhere Europe PMC shows)")
    say(f"    in the title or abstract    {len(where['abstract']):>7,}  (src MED)")
    say(f"    in open-access full text    {len(where['full_text']):>7,}  (src PMC)")
    say(f"  rows                          {report['rows']:>7,}")
    say(f"  annotations                   {report['annotations']:>7,}")
    pre = report.get("preprints") or {}
    if pre.get("own_record"):
        say(f"  preprints on their own record {len(pre['own_record']):>7,}  (src PPR, an "
            f"identifier in the preprint's title or abstract)")
    if pre.get("via_journal_version"):
        say(f"  preprints via journal version {len(pre['via_journal_version']):>7,}  "
            f"({len(pre['journal_version_added']):,} journal articles added, "
            f"{len(pre['journal_version_already_in_snapshot']):,} already in the snapshot)")
    if pre.get("lookup_failed"):
        say(f"  preprints not looked up       {len(pre['lookup_failed']):>7,}  (Europe PMC "
            f"could not be asked -- rerun)")
    most = report.get("most_annotated") or {}
    if most.get("id"):
        say(f"  most on one article           {most['annotations']:>7,}  ({most['id']} — more "
            f"than a few dozen means something matched that is not a reagent)")
    if report.get("contextless_spans"):
        say(f"  spans not annotated           {report['contextless_spans']:>7,}  "
            f"(an identifier alone in its sentence, e.g. a table cell — the "
            f"platform needs text on one side)")
    refused = report.get("refused_spans") or []
    if refused:
        by_reason = {}
        for item in refused:
            by_reason.setdefault(item["reason"], []).append(item)
        say(f"  spans refused                 {len(refused):>7,}  (another supplier's product "
            f"carrying the same number, or a span the text does not tie to the antibody)")
        for reason, items in by_reason.items():
            per = {}
            for item in items:
                per[item["catalogue"]] = per.get(item["catalogue"], 0) + 1
            top = ", ".join(f"{cat} ×{n}" for cat, n in sorted(per.items(), key=lambda kv: -kv[1])[:5])
            say(f"    {len(items):>7,}  {REFUSALS[reason]}  [{top}]")
            say(f"             e.g. {items[0]['id']}: {items[0]['context']}")
    added = report.get("unattributed_spans") or []
    if added:
        per = {}
        for item in added:
            per[item["catalogue"] or item["rrid"]] = per.get(item["catalogue"] or item["rrid"], 0) + 1
        top = ", ".join(f"{cat} ×{n}" for cat, n in sorted(per.items(), key=lambda kv: -kv[1])[:8])
        say(f"  found without CiteAb's word   {len(added):>7,}  (an RRID, or a catalogue number "
            f"only one product carries, printed in a paper CiteAb lists for other antibodies)  [{top}]")
        say(f"             e.g. {added[0]['id']}: {added[0]['context']}")
    found = report.get("found_by_search") or {}
    if found.get("papers"):
        say(f"  found by searching            {len(found['papers']):>7,}  (papers CiteAb does not "
            f"list, found by an RRID or a one-product catalogue number)")
        say(f"    annotated                   {len(found['annotated']):>7,}")
        sample = ", ".join(found["not_printed"][:5]) + (" …" if len(found["not_printed"]) > 5 else "")
        say(f"    text did not bear it out    {len(found['not_printed']):>7,}  (the search matched; "
            f"nothing in the text the build may mark)" + (f"  [{sample}]" if sample else ""))
    screened = report.get("screen")
    if screened:
        out = screened["screened_out"]
        say(f"  screened on NCBI's copy       {len(out) + len(screened['kept']) + len(screened['downloaded_unscreened']):>7,}  "
            f"(full texts not yet cached)")
        say(f"    kept, Europe PMC downloaded {len(screened['kept']):>7,}")
        sample = ", ".join(x["pmcid"] for x in out[:5]) + (" …" if len(out) > 5 else "")
        say(f"    screened out                {len(out):>7,}  ({SCREEN_REASONS['no_mark_in_ncbi_text']})"
            + (f"  [{sample}]" if sample else ""))
        by = {}
        for item in screened["downloaded_unscreened"]:
            by.setdefault(item["reason"], []).append(item["pmcid"])
        for reason, ids in by.items():
            say(f"    {len(ids):>7,}  {SCREEN_REASONS[reason]}  [{', '.join(ids[:5])}{' …' if len(ids) > 5 else ''}]")
        empty = screened["kept_but_europe_pmc_marked_nothing"]
        if empty:
            say(f"    kept, but Europe PMC's text marked nothing {len(empty):,}  "
                f"[{', '.join(empty[:5])}{' …' if len(empty) > 5 else ''}]  (NCBI's copy differs; worth a look)")
    say("  left out:")
    words = {
        "preprint_not_printed": ("preprints with no journal version whose own title and "
                                 "abstract print no identifier"),
        "no_public_record": "no antibody with a published OGA figure",
        "not_in_europe_pmc": "Europe PMC returned no record or no title for the PubMed id",
        "text_fetch_failed": "Europe PMC could not be asked, or the text could not be read — rerun",
        "identifier_not_printed": ("CiteAb says the paper used it, but no identifier is printed in "
                                   "any text Europe PMC holds — a named entity needs the characters"),
        "preprint_not_in_europe_pmc": "preprint ids Europe PMC returned no record for",
    }
    for reason, ids in report["left_out"].items():
        sample = ", ".join(ids[:5]) + (" …" if len(ids) > 5 else "")
        say(f"    {len(ids):>7,}  {words[reason]}" + (f"  [{sample}]" if ids else ""))
        if reason == "identifier_not_printed" and ids:
            no_full = len(set(ids) & set(where["no_open_access_full_text"]))
            say(f"             of which {no_full:,} have no open-access full text, so only their "
                f"title and abstract could be read; {len(ids) - no_full:,} are open access "
                f"and still print none")
    if report["failures"]:
        say(f"  {report['failures']} request(s) failed; rerun to retry them")


def write_files(rows, out_dir, stem):
    """Europe PMC's format (email, 6 Oct 2026): ``.json`` files, one JSON
    object per line and under 10,000 articles each, packed into ``.tar.gz``
    bundles of at most ten files. Every submission is a bundle, even a small
    one. Returns the parts and then the bundles; ``submission_files`` picks the
    bundles out."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    parts = []
    for n, chunk in enumerate(_batches(rows, MAX_ROWS_PER_FILE), 1):
        path = out_dir / f"{stem}.part{n:03d}.json"
        with path.open("w", encoding="utf-8") as handle:
            for row in chunk:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        parts.append(path)
    bundles = []
    for k, group in enumerate(_batches(parts, MAX_FILES_PER_BUNDLE), 1):
        archive = out_dir / f"{stem}.bundle{k:02d}.tar.gz"
        # USTAR, never Python's default PAX: PAX adds a hidden header member
        # (``28 mtime=...``) for the sub-second timestamp, and the platform's
        # loader reads every member as a JSON file, so the 18 Oct sample was
        # refused at "File: @PaxHeader, Line: 1" (DECISIONS.md, 5 Nov 2026).
        with tarfile.open(archive, "w:gz", format=tarfile.USTAR_FORMAT) as tar:
            for path in group:
                tar.add(path, arcname=path.name)
        bundles.append(archive)
    return parts + bundles


# ---------------------------------------------------------------------------
# Submission: the private storage Europe PMC provides.
#
# It is MinIO, an S3-compatible object store. A submission is one object put
# into the `submissions` bucket; the platform polls it hourly, emails twice
# (loading started; succeeded or failed with the reason), and writes the same
# text to `Log_<file>.txt` beside the upload and `Result_<file>.txt` in
# `results`. Uploading is the act that publishes -- every annotation on the
# platform is public domain by its ground rules -- so nothing here uploads
# unless told to, and credentials come from the environment, never the command
# line, where they would land in shell history and Actions logs.
#
# The `minio` driver is imported only inside these functions, so the build
# half stays standard-library and a laptop with a bare python3 can still run it.
# ---------------------------------------------------------------------------

#: The programmatic endpoint from the submission page. NOT the URL for the
#: browser, which Europe PMC gives out with the credentials.
STORAGE_ENDPOINT = "annotations.europepmc.org"
SUBMISSIONS_BUCKET = "submissions"
STORAGE_REGION = "us-east-1"
RESULTS_BUCKET = "results"
CREDENTIAL_VARS = ("EUROPEPMC_STORAGE_USER", "EUROPEPMC_STORAGE_PASSWORD")
ENDPOINT_VAR = "EUROPEPMC_STORAGE_ENDPOINT"


class SubmissionRefused(Exception):
    """Nothing was sent, and the message says what was missing."""


def submission_files(written):
    """The files the platform takes: the bundles, in order. ``write_files``
    returns the parts as well, for inspection."""
    return [p for p in written if str(p).endswith(".tar.gz")]


def storage_client(environ=None, driver=None):
    """A client for the storage, or ``SubmissionRefused`` naming what is missing.

    ``driver`` is the ``Minio`` class; left ``None`` it is imported here, so a
    checkout without the package can still build files and is told exactly
    what to install when it tries to send one.
    """
    environ = os.environ if environ is None else environ
    user, password = (environ.get(v) for v in CREDENTIAL_VARS)
    if not (user and password):
        raise SubmissionRefused(
            f"no storage credentials: set {CREDENTIAL_VARS[0]} and "
            f"{CREDENTIAL_VARS[1]} in the environment (the username and password "
            f"Europe PMC sent with the provider id). Nothing was sent.")
    if driver is None:
        try:
            from minio import Minio as driver  # noqa: N813
        except ImportError:
            raise SubmissionRefused(
                "the storage driver is not installed: pip install minio. "
                "Nothing was sent.") from None
    endpoint, secure = storage_endpoint(environ.get(ENDPOINT_VAR) or STORAGE_ENDPOINT)
    # The region is named so the driver never asks the bucket for it: that
    # query is a GET the edge sometimes answers with a Cloudflare challenge,
    # where the upload itself is let through (5 Dec 2026). MinIO's default.
    return driver(endpoint, access_key=user, secret_key=password, secure=secure,
                  region=STORAGE_REGION)


def storage_endpoint(value):
    """``(host[:port], secure)`` from the endpoint as Europe PMC may write it.

    The client takes a bare ``host[:port]`` and raises "path in endpoint is not
    allowed" on ``https://annotations.europepmc.org`` -- the form an email
    naturally gives it in. A scheme decides ``secure``; anything carrying a
    path is refused by name, since guessing which part is the host is how an
    upload goes somewhere nobody chose.
    """
    text = (value or "").strip()
    secure = True
    for scheme, is_secure in (("https://", True), ("http://", False)):
        if text.lower().startswith(scheme):
            text, secure = text[len(scheme):], is_secure
            break
    text = text.rstrip("/")
    if not text or "/" in text or "://" in text:
        raise SubmissionRefused(
            f"{ENDPOINT_VAR} is {value!r}; it must be a host, optionally with a port "
            f"(e.g. {STORAGE_ENDPOINT} or https://{STORAGE_ENDPOINT}:9000). Nothing was sent.")
    return text, secure


def submit(path, client, say=_say):
    """Put one file into ``submissions`` and read it back.

    Returns the object name, which is what the emails and the result files
    will carry. The read-back is the point: an upload that raised nothing is
    not the same as the file being there at the size it left here.
    """
    path = Path(path)
    if not path.exists():
        raise SubmissionRefused(f"{path} does not exist; nothing was sent.")
    name = path.name
    say(f"Uploading {name} ({path.stat().st_size:,} bytes) to {SUBMISSIONS_BUCKET}/ ...")
    client.fput_object(SUBMISSIONS_BUCKET, name, str(path),
                       content_type="application/octet-stream")
    stored = client.stat_object(SUBMISSIONS_BUCKET, name)
    size = getattr(stored, "size", None)
    if size != path.stat().st_size:
        raise SubmissionRefused(
            f"{name} was sent but reads back at {size} bytes against "
            f"{path.stat().st_size:,} here. Do not trust this upload; send it again.")
    say(f"Stored: {SUBMISSIONS_BUCKET}/{name}, {size:,} bytes, read back.")
    say("Europe PMC polls the folder about hourly and emails twice: 'Loading ... "
        "starting', then 'performed successfully' or 'failed' with the reason. "
        f"The same text lands as Log_{name}.txt beside the upload and "
        f"Result_{name}.txt in {RESULTS_BUCKET}/; --results {name} fetches both.")
    return name


def _object_text(client, bucket, name):
    """The object's text, or ``None`` when it is not there."""
    try:
        response = client.get_object(bucket, name)
    except Exception as exc:  # the driver's S3Error, or a fake's KeyError
        if isinstance(exc, KeyError) or getattr(exc, "code", None) in ("NoSuchKey", "NoSuchBucket"):
            return None
        raise
    try:
        return response.read().decode("utf-8", "replace")
    finally:
        for closer in ("close", "release_conn"):
            method = getattr(response, closer, None)
            if callable(method):
                method()


def results(client, name="", say=_say):
    """What the platform said. With a submission name, its Result_ and Log_
    text; without one, every result on file, newest last."""
    if name:
        found = False
        for bucket, prefix in ((RESULTS_BUCKET, "Result_"), (SUBMISSIONS_BUCKET, "Log_")):
            text = _object_text(client, bucket, f"{prefix}{name}.txt")
            say(f"--- {bucket}/{prefix}{name}.txt ---")
            if text is None:
                say("(not there yet -- the platform runs about hourly)")
            else:
                found = True
                say(text.rstrip())
        return found
    names = sorted(getattr(o, "object_name", str(o)) for o in client.list_objects(RESULTS_BUCKET))
    if not names:
        say(f"Nothing in {RESULTS_BUCKET}/ yet.")
    for n in names:
        say(f"  {n}")
    return bool(names)


def load_index(path=None, email=None, say=_say):
    """The extension index: a local file if given, else the served one, else
    the bundled copy — saying which, since the bundled copy is a fixture-sized
    stand-in and a run over it annotates almost nothing."""
    if path:
        return json.loads(Path(path).read_text(encoding="utf-8")), str(path)
    try:
        return fetch_json(INDEX_URL, email), INDEX_URL
    except NETWORK_ERRORS as exc:
        say(f"Could not fetch {INDEX_URL} ({exc}); using the bundled copy, which "
            f"holds {len(json.loads(BUNDLED_INDEX.read_text())['antibodies'])} antibodies.")
        return json.loads(BUNDLED_INDEX.read_text(encoding="utf-8")), str(BUNDLED_INDEX)


def check(artefact, index, email, say=_say):
    """One paper end to end, printed, so the API shape and the annotation can
    be judged before a full run. Picks the first PubMed paper with a public
    record; prints the raw search row, then every annotation it would emit."""
    candidate = next(((i, r) for i, r in papers_with_reagents(artefact, index)
                      if r and i.isdigit()), None)
    if candidate is None:
        say("No paper in the snapshot uses an antibody this index holds. Is this "
            "the bundled index rather than the served one?")
        return False
    pmid, reagents = candidate
    say(f"Asking Europe PMC about PubMed id {pmid} "
        f"({', '.join(r['catalogue'] or r['rrid'] for r in reagents)})...\n")
    records = search_records([pmid], email)
    say(json.dumps(records, indent=2))
    record = records.get(pmid)
    if not record:
        say(f"\nNo record came back keyed on {pmid}. Compare against records_from().")
        return False
    base_url = index.get("source") or "https://onlygoodantibodies.co.uk"
    anns, dropped = annotate(abstract_blocks(record), reagents, base_url)
    if anns:
        say("\nThe PubMed-record row (identifiers printed in the title or abstract):")
        say(json.dumps(row_for("MED", pmid, "<provider>", anns), indent=2, ensure_ascii=False))
    else:
        say("\nNo identifier of the reagent is printed in the title or abstract, so no "
            "row on the PubMed record; that is the usual case.")
    if not (record["pmcid"] and record["open_access"]):
        say("\nThat paper has no open-access full text, so no in-text spans; the "
            "shape parsed. Run with --limit 20 to see a paper that has.")
        return True
    xml_text = full_text(record["pmcid"], email)
    blocks = sections_from_jats(xml_text)
    say(f"\n{record['pmcid']}: {len(blocks)} blocks, sections "
        f"{sorted(set(s for s, _ in blocks))}")
    refused = []
    anns, dropped = annotate(blocks, reagents, base_url, refused=refused)
    say("\nThe PMC-record row (identifiers printed in the open-access full text):")
    say(json.dumps(row_for("PMC", record["pmcid"], "<provider>", anns), indent=2, ensure_ascii=False)[:6000])
    if dropped:
        say(f"\n{dropped} span(s) not annotated: an identifier alone in its sentence.")
    for item in refused:
        say(f"Refused ({REFUSALS[item['reason']]}): {item['context']}")
    if not anns:
        say("\nThe text was read but none of the reagent's identifiers were printed "
            "in it. That is a real outcome (CiteAb's join is on catalogue number, "
            "and the number may be in a supplementary table), not a shape problem.")
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build Europe PMC annotation files from the citation snapshot and the extension index.")
    parser.add_argument("--artefact", default=None, help=f"Citation snapshot. Default: {ARTEFACT}")
    parser.add_argument("--index", default=None,
                        help=f"Extension index JSON. Default: fetch {INDEX_URL}")
    parser.add_argument("--provider", default=None,
                        help="The provider id Europe PMC assigned. Required to write files.")
    parser.add_argument("--email", default=None,
                        help="Contact address, sent in the User-Agent. Europe PMC asks for one.")
    parser.add_argument("--check", action="store_true",
                        help="Annotate ONE paper, print everything, and stop.")
    parser.add_argument("--limit", type=int, default=0, help="Only this many papers. For a trial.")
    parser.add_argument("--cache", default=None, help="Cache directory. Default: <out>/cache")
    parser.add_argument("--out", default="europepmc_annotations", help="Output directory.")
    parser.add_argument("--delay", type=float, default=DELAY_SECONDS)
    parser.add_argument("--search", action="store_true",
                        help=("Also read papers CiteAb does not list, found by searching Europe "
                              "PMC, its annotations API and NCBI's PMC for each antibody's RRID "
                              "and one-product catalogue number (core/europepmc_discovery.py)."))
    parser.add_argument("--bare-numbers", action="store_true",
                        help=("Also mark Cell Signaling's bare numbers (9532) in papers CiteAb "
                              "does not credit with them, where the number's own clause names "
                              "Cell Signaling and the article names the target or clone "
                              "(bare_number_refusal); with --search, also search NCBI for them. "
                              "Off by default: trialled 4 Dec 2026, not yet decided."))
    parser.add_argument("--screen", action="store_true",
                        help=("Read NCBI's copy of each full text first and download Europe PMC's "
                              "only where NCBI's yields a mark. Rows still come from Europe PMC's "
                              "text; the report lists every paper screened out."))
    parser.add_argument("--workers", type=int, default=1,
                        help="Download full texts this many at a time. 4 is polite.")
    parser.add_argument("--apply", action="store_true",
                        help="Write the files. Without it, fetch, report, and write nothing.")
    parser.add_argument("--submit", action="store_true",
                        help=(f"After --apply, upload the bundles to Europe PMC's storage. Needs "
                              f"{CREDENTIAL_VARS[0]} and {CREDENTIAL_VARS[1]} in the environment "
                              f"and the minio package. This is the act that publishes."))
    parser.add_argument("--submit-file", default=None, metavar="PATH",
                        help="Upload an already-built file and stop.")
    parser.add_argument("--results", nargs="?", const="", default=None, metavar="NAME",
                        help="Print what the platform said about NAME (or list every result) and stop.")
    args = parser.parse_args(argv)

    if args.submit_file is not None or args.results is not None:
        try:
            client = storage_client()
            if args.results is not None:
                return 0 if results(client, args.results) else 1
            submit(args.submit_file, client)
            return 0
        except SubmissionRefused as exc:
            print(exc, file=sys.stderr)
            return 2

    if args.submit and not args.apply:
        print("--submit needs --apply: there is no file to send from a dry run. "
              "Nothing was sent.", file=sys.stderr)
        return 2

    path = Path(args.artefact) if args.artefact else ARTEFACT
    if not path.exists():
        print(f"No citation snapshot at {path}. Run build_citation_index first.", file=sys.stderr)
        return 2
    artefact = json.loads(path.read_text(encoding="utf-8"))
    if not args.email:
        _say("No --email given. Europe PMC asks for a contact address so they can "
             "reach whoever is making the requests; please supply one.\n")
    index, index_from = load_index(args.index, args.email)
    _say(f"Index: {index_from} ({len(index.get('antibodies') or {}):,} antibodies with public records)")

    if args.check:
        try:
            return 0 if check(artefact, index, args.email) else 1
        except NETWORK_ERRORS as exc:
            print(f"Could not reach Europe PMC: {exc}", file=sys.stderr)
            return 2

    if args.apply and not args.provider:
        print("--apply needs --provider: the id Europe PMC assigned when you emailed "
              "annotations@europepmc.org. Nothing is written without it.", file=sys.stderr)
        return 2
    out_dir = Path(args.out)
    cache = Cache(args.cache or out_dir / "cache")
    discovered = None
    if args.search:
        from core.europepmc_discovery import discover
        found = discover(index, cache.directory, email=args.email,
                         snapshot=artefact.get("by_pmid") or {}, delay=args.delay,
                         bare_numbers=args.bare_numbers)
        discovered = found["by_pmid"]
        _say(f"Search: {found['terms']:,} questions; {len(discovered):,} papers CiteAb does not "
             f"list; {found['already_in_snapshot']:,} it already does; {len(found['no_pmid']):,} "
             f"PMC articles with no PubMed id, not read; {len(found['failures']):,} questions failed"
             + (" (rerun to retry them)" if found["failures"] else ""))
    rows, report = build(artefact, index, args.provider or "<provider>", cache,
                         email=args.email, limit=args.limit, delay=args.delay,
                         discovered=discovered, workers=args.workers,
                         bare_numbers=args.bare_numbers,
                         screen=ncbi_full_texts if args.screen else None)
    print_report(report)

    checked = args.provider if args.apply else None
    problems = [(row["id"], p) for row in rows for p in validate_row(row, checked)]
    if problems:
        _say(f"\n{len(problems)} row(s) would fail the platform's rules; nothing written:")
        for article_id, problem in problems[:20]:
            _say(f"  {article_id}: {problem}")
        return 1
    if not args.apply:
        _say(f"\nDry run: nothing written. Re-run with --apply --provider <id> to write "
             f"into {out_dir}/. Europe PMC's answers are cached in {cache.directory}/, "
             f"so that costs no more requests.")
        return 0
    stamp = time.strftime('%Y_%m_%d_%H%M')
    written = write_files(rows, out_dir, f"oga_annotations.{stamp}")
    for w in written:
        _say(f"Wrote {w} ({w.stat().st_size:,} bytes)")
    to_send = submission_files(written)
    if not args.submit:
        _say(f"Not sent. Upload {', '.join(p.name for p in to_send)} to the 'submissions' "
             f"folder of the private storage Europe PMC provided, or re-run with "
             f"--submit-file <bundle> for each, with the credentials in the environment.")
        return 0
    try:
        client = storage_client()
        for bundle in to_send:
            submit(bundle, client)
    except SubmissionRefused as exc:
        print(f"{exc}\nThe files above are written and can be uploaded by hand "
              f"or with --submit-file.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
