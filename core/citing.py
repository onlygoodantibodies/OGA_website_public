"""How to cite the resource itself: OGA's and YCharOS's RRIDs.

**One reader for both identifiers**, read by every surface that prints them —
the footer, `/data-access/#licence`, the gene page's JSON-LD, the *Copy
methods* text (`pipeline/services/methods_text.py`), the draft report and Data
Note (`report_generator`), the bulk archive's README and the portal's zip.

Both are SciCrunch Registry records (an ``SCR_`` RRID names a resource — a
database or a portal — where an ``AB_`` one names an antibody):

* ``RRID:SCR_029103`` — *Only Good Antibodies Project*, landing page
  onlygoodantibodies.co.uk; the registry's own citation form is
  ``OGA_CITATION``.
* ``RRID:SCR_021331`` — *YCharOS*, which generated the characterisation data;
  the registry records OGA as working with it.

Checked on the resolver on 18 Dec 2026. **This does not replace the DOI**: the
DOI of each gene's report is what a reuser of the data cites, and these are for
citing the resource a reader found it in, beside it.

Django-free, like `recommendations`, because the strings travel into the
methods text, the API and a zip README.
"""
from __future__ import annotations

OGA_RRID = "RRID:SCR_029103"
YCHAROS_RRID = "RRID:SCR_021331"

OGA_NAME = "Only Good Antibodies Project"
YCHAROS_NAME = "YCharOS"

#: The registry's ``properCitation`` for each, word for word.
OGA_CITATION = f"{OGA_NAME} ({OGA_RRID})"
YCHAROS_CITATION = f"{YCHAROS_NAME} ({YCHAROS_RRID})"

#: The last line of every *Copy methods* paragraph, and the sentence the
#: archive README and the portal zip carry. "Characterisation", never
#: "validation": OGA characterises antibodies and does not validate them.
CITATION_LINE = (f"Antibody characterisation by {YCHAROS_CITATION}; data from "
                 f"the {OGA_CITATION}.")

RESOLVER = "https://scicrunch.org/resolver/"


def resolver_url(rrid: str) -> str:
    """The SciCrunch page for an RRID: ``RRID:SCR_029103`` → its record."""
    return RESOLVER + rrid


def bare(rrid: str) -> str:
    """``SCR_029103`` — the identifier without its ``RRID:`` prefix."""
    return rrid.split(":", 1)[-1]


def schema_identifier(rrid: str) -> dict:
    """A schema.org ``PropertyValue`` naming the RRID, for JSON-LD."""
    return {"@type": "PropertyValue", "propertyID": "RRID",
            "value": bare(rrid), "url": resolver_url(rrid)}
