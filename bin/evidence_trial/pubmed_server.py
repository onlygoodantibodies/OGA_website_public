"""PubMed search and PubMed Central full text, for the web-on sessions in both arms."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pmc  # noqa: E402
from mcp.server.fastmcp import FastMCP  # noqa: E402

server = FastMCP("pubmed")


@server.tool()
def search_pubmed(query: str, max_results: int = 10) -> dict:
    """Search PubMed. Returns each paper's PubMed ID, title, journal, date, DOI and,
    where the full text is free, its PubMed Central ID."""
    return pmc.search(query, max_results)


@server.tool()
def get_abstract(pmid: str) -> str:
    """The PubMed record for one paper: title, authors, abstract and any linked
    notices, as PubMed prints them."""
    return pmc.abstract(pmid)


@server.tool()
def get_full_text(paper: str) -> str:
    """The full text of one paper from PubMed Central. Give its PMC ID, PubMed ID or
    DOI. Not every paper is there."""
    return pmc.full_text(paper)[1]


if __name__ == "__main__":
    server.run()
