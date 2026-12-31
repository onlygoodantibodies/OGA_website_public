# Connector change log

What an AI receives from the OGA AI Connector, version by version: the server's
instructions, the tools and their descriptions, the guide, the controls rubric and the
replies. Newly published antibody results are data and need no new version.

The number is kept here and in `served_version.json`. It is never sent to an AI, because a
number in the text would make it a different text from the one that was tested.

**How to add a version:** make the change, add a `## <number> (<date>)` entry below that
says how it differs **from the tested version, 1.0.0**, then run
`python mcp_servers/served_version.py record <number>`. CI fails until both are done. The
first number goes up when a tool is removed or renamed, the second when tools, guidance or
wording change, and the third for a correction or a refreshed citation table.

## 1.0.0 (31 December 2026): the tested version

**This is the version tested for the paper: evidence-trial-v1, commit
`428e1f5066d87d6c723bfcd8c69abc558b191b54`.** Its tag, its commit and its folder
(`benchmarks/2026-12-30-evidence-trial-v1/`) are kept for good and never changed.
Released as `connector-v1.0.0`.

The first numbered version. Compared with the connector that was live before it
(`3c55e005`, 28 December 2026):

- Three new tools, 13 instead of 10: `target_summary`, `check_papers` and
  `antibody_evidence_guide`.
- The AI makes a brief check without being asked when an answer probably rests on antibody
  data, or when the user supplies a paper whose methods list antibodies. Full scans are
  still offered and wait for a yes.
- One guide, built on one principle, in the instructions and the tool descriptions.
- *Other bands present* is worded as an antibody that also detects other proteins.
- Wrong-protein notices also appear in `search_antibodies`, and no longer say a paper may
  have used the wrong antibody.
- The citation table covers 41,175 papers and 1,158 antibodies.
- The controls rubric is still v12, with placeholder names in its examples.

**One difference from the trial, in blank space only.** The trial ran on Python 3.13 and
the live service runs on 3.12, which keeps the indentation in tool descriptions. Every
word, input and reply is the same.
