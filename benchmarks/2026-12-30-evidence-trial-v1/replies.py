"""The exact text a model is given, and the exact replies, from the frozen database.

    python replies.py save  DATABASE     # writes tools.json and replies.json.gz
    python replies.py check DATABASE     # compares with them; exits 1 on any difference

Asked through the server itself, so a reply here is what a session receives.
"""
import asyncio
import gzip
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
os.environ.update(PIPELINE_DATABASE_URL=f"sqlite:///{Path(sys.argv[2]).resolve()}",
                  OGA_WB_THREE_RESULTS="1", DEBUG="True", MCP_AUDIT_LOG=os.devnull,
                  DJANGO_ALLOW_ASYNC_UNSAFE="1")

from mcp_servers import server_a_readonly  # noqa: E402

PRACTICE = ["10.7554/eLife.65910", "30853299", "29290944", "40715936", "40867642",
            "10.1111/acel.13279", "10.1038/s41467-022-30391-8", "10.18632/oncotarget.27923",
            "10.1038/s41531-024-00760-9", "10.14814/phy2.13596", "10.1111/acel.13521"]


async def everything():
    from core import citations, target_confusions  # noqa: F401
    server = server_a_readonly.build_server()
    tools = {"instructions": server._mcp_server.instructions,
             "tools": [{"name": t.name, "description": t.description, "input": t.inputSchema}
                       for t in sorted(await server.list_tools(), key=lambda t: t.name)]}

    async def ask(name, **given):
        reply = await server.call_tool(name, given)
        content = reply[0] if isinstance(reply, tuple) else reply
        return [c.text for c in content]
    index = json.loads(gzip.open(HERE / "data" / "antibodies.json.gz").read())["antibodies"]
    genes = sorted({r["gene"] for r in index})
    pmids = sorted(p for p in citations.load()["by_pmid"] if p.isdigit())[::80]
    batches = [PRACTICE] + [pmids[i:i + 25] for i in range(0, len(pmids), 25)]
    replies = {"antibody_evidence_guide": await ask("antibody_evidence_guide"),
               "target_summary": {g: await ask("target_summary", gene=g) for g in genes},
               "check_papers": {",".join(b): await ask("check_papers", papers=b)
                                for b in batches},
               "antibody_validation": {
                   r["antibody_name"]: await ask("antibody_validation",
                                                 catalogue=r["antibody_name"], gene=r["gene"])
                   for r in index[::12]}}
    return tools, replies


def main():
    tools, replies = asyncio.run(everything())
    text = lambda x: json.dumps(x, indent=1, ensure_ascii=False, sort_keys=True).encode()
    if sys.argv[1] == "save":
        (HERE / "tools.json").write_bytes(text(tools))
        (HERE / "replies.json.gz").write_bytes(gzip.compress(text(replies), mtime=0))
    same = ((HERE / "tools.json").read_bytes() == text(tools)
            and gzip.decompress((HERE / "replies.json.gz").read_bytes()) == text(replies))
    n = 1 + sum(len(v) for k, v in replies.items() if isinstance(v, dict))
    print(f"{len(tools['tools'])} tool descriptions and {n} replies: "
          + ("the same as the frozen ones" if same else "DIFFERENT from the frozen ones"))
    sys.exit(not same)


if __name__ == "__main__":
    main()
