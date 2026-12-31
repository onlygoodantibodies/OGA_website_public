"""Which version of the connector this is, and whether what it serves has changed.

    python mcp_servers/served_version.py check            # against served_version.json
    python mcp_servers/served_version.py record 1.1.0     # after a change made on purpose

A version of the connector is what an AI receives from it: the server's instructions,
the prompts, each tool's name, description and inputs, the guide, the controls rubric,
and the replies. ``served_version.json`` holds the version's number and a fingerprint of
each of those. ``check`` rebuilds them from the frozen database of evidence-trial-v1, so
newly published results never count as a change, and fails on any difference.

**The number is never sent to an AI.** It lives in the JSON file and CHANGELOG.md.
Runs of blank space are read as one space: Python 3.13 strips the indentation from a
description and earlier versions keep it.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RECORD = HERE / "served_version.json"
CHANGELOG = HERE / "CHANGELOG.md"
FROZEN_DATABASE = (REPO / "benchmarks" / "2026-12-30-evidence-trial-v1" / "data"
                   / "oga.sqlite3.gz")


def _one_space(value):
    if isinstance(value, str):
        return re.sub(r"\s+", " ", value).strip()
    if isinstance(value, dict):
        return {k: _one_space(v) for k, v in value.items()}
    return [_one_space(v) for v in value] if isinstance(value, (list, tuple)) else value


def fingerprint(value):
    return hashlib.sha256(json.dumps(_one_space(value), sort_keys=True,
                                     ensure_ascii=False).encode()).hexdigest()


async def _served():
    from core import citations, target_confusions
    from mcp_servers import server_a_readonly
    from mcp_servers.common import portal

    server = server_a_readonly.build_server()
    parts = {"instructions": server._mcp_server.instructions}
    for prompt in await server.list_prompts():
        got = await server.get_prompt(prompt.name)
        parts[f"prompt {prompt.name}"] = [prompt.description, [
            m.content.text for m in got.messages]]
    for tool in await server.list_tools():
        parts[f"tool {tool.name}"] = [tool.description, tool.inputSchema]

    async def ask(tool, **given):
        reply = await server.call_tool(tool, given)
        reply = reply[0] if isinstance(reply, tuple) else reply
        return [given, [c.text for c in reply]]

    def rows():
        return list(portal._published_antibodies().order_by("pk").values_list(
            "catalogue_number", "target__gene_name"))[::25]

    antibodies = await asyncio.to_thread(rows)
    genes = sorted({gene for _, gene in antibodies})
    pmids = sorted(p for p in citations.load()["by_pmid"] if p.isdigit())[::400]
    listed = sorted({key for notice in target_confusions.load()
                     for key in notice["papers"] if str(key).startswith("10.")})[::20]
    products = sorted({a["identifier"] for notice in target_confusions.load()
                       for a in notice["antibodies"]})
    reagents = [{"catalogue": c, "target": g, "application": a}
                for (c, g), a in zip(antibodies, ("WB", "IP", "IF", "FC", "IHC") * 20)]
    uses = [{**r, "used_in": [{"figure": "Fig 1", "application": r["application"]}]}
            for r in reagents[:10]]
    calls = {
        "antibody_evidence_guide": [{}], "how_to_read_a_paper": [{}],
        "controls_rubric": [{}], "list_targets": [{}],
        "target_summary": [{"gene": g} for g in genes],
        "target_report": [{"gene": g} for g in genes[::6]],
        "antibodies_by_support": [{"gene": g, "application": a, "support": s}
                                  for g in genes[::15] for a in ("WB", "IF")
                                  for s in ("supportive", "not_supportive")],
        "antibody_validation": [{"catalogue": c, "gene": g} for c, g in antibodies]
        + [{"catalogue": p} for p in products],
        "antibody_methods": [{"catalogue": c, "gene": g} for c, g in antibodies],
        "search_antibodies": [{"text": t} for t in [c for c, _ in antibodies] + products],
        "check_papers": [{"papers": ids[i:i + 25]} for ids in (pmids, listed)
                         for i in range(0, len(ids), 25)],
        "check_manuscript": [{"reagents": reagents}, {"reagents": reagents[:5],
                                                      "paper_pmid": pmids[0]}],
        "scan_controls": [{"reagents": uses, "sections_read": ["methods"]}],
    }
    missing = {t.name for t in await server.list_tools()} - set(calls)
    if missing:
        sys.exit(f"served_version.py asks nothing of {sorted(missing)}: add a call for it.")
    for tool, asked in calls.items():
        parts[f"replies {tool}"] = [await ask(tool, **given) for given in asked]
    return {name: fingerprint(value) for name, value in parts.items()}


def served():
    """``{part: fingerprint}`` of what this checkout serves from the frozen database."""
    sys.path.insert(0, str(REPO))
    with tempfile.TemporaryDirectory() as folder:
        database = Path(folder) / "oga.sqlite3"
        database.write_bytes(gzip.decompress(FROZEN_DATABASE.read_bytes()))
        for name in [k for k in os.environ if k.startswith("MCP_")]:
            del os.environ[name]
        os.environ.update(PIPELINE_DATABASE_URL=f"sqlite:///{database}",
                          MCP_READONLY_DATABASE_URL=f"sqlite:///{database}",
                          OGA_WB_THREE_RESULTS="1", DEBUG="True",
                          MCP_AUDIT_LOG=os.devnull, DJANGO_ALLOW_ASYNC_UNSAFE="1")
        return asyncio.run(_served())


def main():
    now, record = served(), json.loads(RECORD.read_text()) if RECORD.exists() else {}
    if sys.argv[1] == "record":
        version = sys.argv[2]
        if version in record.get("earlier", []) + [record.get("version")]:
            sys.exit(f"{version} is taken. A change to what is served needs a new number.")
        if f"## {version} " not in CHANGELOG.read_text("utf-8"):
            sys.exit(f"Add a '## {version} ' entry to {CHANGELOG.name} first.")
        earlier = record.get("earlier", []) + ([record["version"]] if record else [])
        RECORD.write_text(json.dumps({"version": version, "earlier": earlier,
                                      "parts": now}, indent=1, sort_keys=True) + "\n")
        print(f"Recorded {version}: {len(now)} parts.")
        return
    changed = sorted(k for k in now.keys() | record["parts"].keys()
                     if now.get(k) != record["parts"].get(k))
    if changed:
        sys.exit(f"What the connector serves is no longer version {record['version']}. "
                 "Changed: " + ", ".join(changed) + ".\nIf that was not intended, undo it. "
                 "If it was, give it a new version number: add an entry to "
                 "mcp_servers/CHANGELOG.md saying how it differs from the tested version, "
                 "then run `python mcp_servers/served_version.py record <number>`.")
    print(f"Serves version {record['version']}: {len(now)} parts unchanged.")


if __name__ == "__main__":
    main()
