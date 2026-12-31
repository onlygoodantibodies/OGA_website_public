# Only Good Antibodies

The code behind [onlygoodantibodies.co.uk](https://onlygoodantibodies.co.uk) —
a public record of how commercial antibodies performed when tested against
knockout controls, and the lab platform that produces it.

Antibodies that do not do what their label says are a large, quiet source of
irreproducible biology. Only Good Antibodies publishes the results of testing
them properly: each reagent tried against a knockout cell line, in the
applications people actually use it for, with the figure that shows the result.
Only Good Antibodies and [YCharOS Inc.](https://ycharos.com) run this work
together.

Everything here is open — the code, and the characterisation data it
publishes.

## What is in this repository

A Django project with three applications:

| | |
|---|---|
| `core` | The public website, the data portal, and the public API |
| `academy` | Antibody validation e-learning and user accounts |
| `pipeline` | The lab platform: reagents, cell lines, experimental sessions, figure review and publication |

Plus two reader-facing tools that ship from the same repository:

| | |
|---|---|
| `browser-extension/` | Marks antibodies on a publisher's page with their per-application verdict |
| `mcp_servers/` | Answers the same questions for a model reading a paper, plus a controls assessment |

## Getting the data

You do not need this repository to use the data. It is served from the site:

- **Data portal** — browse, filter and download in a browser
- **Public API** — documented at [/data-access/api/](https://onlygoodantibodies.co.uk/data-access/api/)
- **Browser extension** and **MCP server**, for reading papers

Start at [/data-access/](https://onlygoodantibodies.co.uk/data-access/).

This repository holds the code and a few published data artefacts. It does not hold
the full characterisation database or the figure images — those are served from the
site and from object storage.

**The citation data come from [CiteAb](https://www.citeab.com).**
`core/data/citeab_papers_2026_05.json` is CiteAb's record, as of 5 May 2026, of which
papers used which antibody. It covers only antibodies we have tested and released
results for.

## The connector version tested for the paper

**Version 1.0.0 of the MCP server, evidence-trial-v1, is the version tested for the
paper. It is kept here for good, unchanged.** Later versions get their own number, and
[`mcp_servers/CHANGELOG.md`](mcp_servers/CHANGELOG.md) says how each differs from it.

Its folder,
[`benchmarks/2026-12-30-evidence-trial-v1/`](benchmarks/2026-12-30-evidence-trial-v1/),
holds the guide, the instructions and tool descriptions as an AI received them, 351 of
its replies, and OGA's published results as they stood on 30 December 2026.

Two files that the folder's own README mentions are left out:

- **`SHA256SUMS`** lists files that are not published. Use
  `mcp_servers/evidence-trial-v1.SHA256SUMS`, which covers every tested file that is
  here. Check it at the tagged commit; later versions will differ from it.
- **`data/oga.sqlite3.gz`**, the ready-made database, is rebuilt from the three public
  files beside it.

```bash
sha256sum --quiet -c mcp_servers/evidence-trial-v1.SHA256SUMS && echo unchanged
D=benchmarks/2026-12-30-evidence-trial-v1/data; mkdir ../results
for f in antibodies genes index; do gunzip -c $D/$f.json.gz > ../results/$f.json; done
cp $D/public_files_manifest.json ../results/manifest.json
python bin/evidence_trial/build_data.py ../results ../oga.sqlite3
```

The rebuilt database gives the same results. The folder's `replies.py check` will still
report a difference, for two harmless reasons: some replies carry `created_at`, the
moment a row was made, which is now the time you built it; and Python before 3.13 keeps
the indentation in tool descriptions.

## Licence

| What | Licence |
|---|---|
| Code | [Apache License 2.0](LICENSE) |
| Data | [CC BY 4.0](LICENSE-DATA) |

**Cite the DOI, not this website.** Every gene we have reported carries the DOI
of its report, shown on that gene's page and returned with the record. A DOI
takes your reader to the experiments themselves, and will not move. See
[LICENSE-DATA](LICENSE-DATA) for how to attribute a gene that has no report yet.

## Running it locally

Python is pinned in `.python-version` (3.11).

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install pytest            # deliberately not in requirements.txt
python manage.py migrate --database=pipeline_db
python manage.py migrate --database=academy_db
python manage.py runserver
```

**Migrate each database by name.** There are two, split by subject (see
`OGA_website/db_router.py`): `pipeline_db` holds the antibody and scientific
data, `academy_db` holds people and organisations. A bare `manage.py migrate`
targets `default`, which is deliberately empty — nothing is routed there, so an
alias with no engine makes an unrouted access raise instead of quietly reading
or writing somewhere plausible.

Locally the pipeline database falls back to SQLite unless
`PIPELINE_DATABASE_URL` is set, so a local checkout has no production data —
which is the intended behaviour, not a setup step you have missed. `academy_db`
falls back the same way without `ACADEMY_DATABASE_URL`.

Configuration is environment-driven; there are no secrets in this repository.
See `.env.example` for the variables the site reads.

### Tests

```bash
python manage.py test pipeline core academy credentials selector
python -m pytest pipeline/services/tests pipeline/services/cropper/tests -q
```

Two runners, deliberately. Django's runner collects only `unittest.TestCase`
subclasses, and every module under `pipeline/services/tests/` is pytest-style, so
neither runner sees all of the tests. Both commands are what CI runs; see
`.github/workflows/`.

The apps are named rather than left to discovery because a bare `manage.py test`
walks into `mcp_servers/tests/`, which is pytest-only and needs its own
dependencies, and reports four import errors on an otherwise-clean run. To run
that third suite:

```bash
pip install -r mcp_servers/requirements.txt
python -m pytest mcp_servers/tests -q
```

Browser tests need Playwright and Chromium, and skip without them.

## About this snapshot

This is a curated snapshot of a private working repository, published as its own
history. It is generated by an export that classifies every file explicitly, so
what is here is here on purpose.

It is a point-in-time copy rather than a live mirror, so it can trail the
deployed site. Where the two disagree, the live site is authoritative.

Development happens against internal working documents — `CLAUDE.md`,
`DECISIONS.md`, `PLATFORM_ROADMAP.md` and a few design notes — which are not
published. Code comments and the occasional README still cite them, so you will
see references here to files that are not in this repository. Nothing you need
in order to read, run or reuse the code lives in them; they are a project diary,
and they name people and unreleased work, which is why they stay behind.

## Contributing

Issues and pull requests are welcome, particularly corrections to the data and
to the methods described on the site. Because development happens in a private
repository and lands here by export, a merged change will appear in a later
snapshot rather than immediately.

If something here does not match what the API does, please tell us.
