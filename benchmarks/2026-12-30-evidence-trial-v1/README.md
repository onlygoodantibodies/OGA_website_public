# evidence-trial-v1

The Only Good Antibodies (OGA) connector, its guide, the trial script and the data, frozen
on 30 December 2026 for the owner's own test. The git tag has the same name. **Never edit
anything here or in the tagged commit**; a change is a new version.

| What | Where |
|---|---|
| The guide the AI reads | `mcp_servers/skills/antibody-evidence/SKILL.md` (copy: `guide.md`) |
| The server's instructions and all 13 tool descriptions | `tools.json` |
| 351 tool replies from the frozen data | `replies.json.gz` |
| The tools and the trial script | `mcp_servers/`, `bin/evidence_trial/` at the tag |
| OGA's published results, saved 30 Dec 2026 15:29 UTC | `data/` (`oga.sqlite3.gz` is the database every practice run used) |
| Which papers used which antibody, 5 May 2026 record, rebuilt 28 Dec 2026 | `core/data/citeab_papers_2026_05.json` |
| The published wrong-protein reviews | `core/data/target_confusions/` |
| Checksums of every file above, and the rest of the code | `SHA256SUMS` |
| Python packages; Claude Code was 2.1.358 | `python-packages.txt` |

The models and the open web cannot be frozen. Papers are fetched when a list is run, and
kept with that run.

## Set up (once)

    git fetch origin tag evidence-trial-v1
    git worktree add ../trial evidence-trial-v1
    cd ../trial
    sha256sum --quiet -c benchmarks/2026-12-30-evidence-trial-v1/SHA256SUMS && echo unchanged
    python3 -m venv ../trial-venv
    ../trial-venv/bin/pip install -q -r benchmarks/2026-12-30-evidence-trial-v1/python-packages.txt
    gunzip -kc benchmarks/2026-12-30-evidence-trial-v1/data/oga.sqlite3.gz > ../oga.sqlite3
    ../trial-venv/bin/python benchmarks/2026-12-30-evidence-trial-v1/replies.py check ../oga.sqlite3
    claude --version

Stop and tell the owner if a file or a reply is not the same. Say so if Claude Code is not
2.1.358, and use one version for the whole test. Work only from this folder: never from
`beta` or another branch.

## The question files

Each list is a JSON file outside the repo, with the owner's words copied exactly:

    [{"id": "Q1", "question": "Does ...?", "paper": "PMC1234567"}]

`paper` is a PMC ID, PubMed ID or DOI. Never put the questions or answers in the repo.

## List 1: paper supplied, no web, five runs per arm

Run this for Opus 5 (the main model), then again with `claude-sonnet-5-5` and
`--out ../list1-sonnet55` (the second model, reported separately):

    PY=../trial-venv/bin/python; RUN=bin/evidence_trial/run.py
    $PY $RUN check  --out ../list1-opus5 --database ../oga.sqlite3 --model claude-opus-5
    $PY $RUN ask    --out ../list1-opus5 --database ../oga.sqlite3 --model claude-opus-5 \
                    --questions ../list1.json --conditions a --runs 5 --parallel 7
    $PY $RUN report --out ../list1-opus5 --questions ../list1.json

## List 2: no paper supplied, web on, ten runs per arm

The same two models, in `../list2-opus5` and `../list2-sonnet55`:

    $PY $RUN check  --out ../list2-opus5 --database ../oga.sqlite3 --model claude-opus-5
    $PY $RUN papers --out ../list2-opus5 --questions ../list2.json
    $PY $RUN ask    --out ../list2-opus5 --database ../oga.sqlite3 --model claude-opus-5 \
                    --questions ../list2.json --conditions d --runs 10 --parallel 7
    $PY $RUN report --out ../list2-opus5 --questions ../list2.json

Here `paper` is never shown to the AI. It only lets the report say whether a session found
the source paper. If a question has none, leave `paper` out, skip `papers` for it, and save
`../list2-opus5/papers/ID.json` holding `{"doi": null, "pmid": null, "pmcid": null,
"title": ""}` before `report`; its source-paper counts then mean nothing.

## Rules for the session running it

- `check` must say `True` for the condition before `ask` is run.
- With and without OGA are both asked by default. Do not use `--arms`.
- `ask` can be stopped and run again: finished sessions are kept. At a usage limit it
  stops, says when the limit resets and exits with 75; run the same command again then.
- A session that is refused or switches model is left out, kept in `left_out/`, and asked
  again up to three times. Report the count, and any slot still empty after that.
- A paper that cannot be fetched stops the run. Tell the owner; do not swap in another.
- Do not change the guide, tools, script, data, questions or models. Do not mark the
  answers. If something fails, stop and say so.
- Send the owner the report and a zip of each `--out` folder as soon as each is done. The
  session's storage is temporary.
