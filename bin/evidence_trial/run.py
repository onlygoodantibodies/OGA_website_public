#!/usr/bin/env python3
"""Ask yes/no questions about papers in fresh Claude sessions, with and without OGA.

Four conditions, and in each one OGA is the only difference between the two arms:

    a  paper supplied, no web        (the main outcome)
    b  paper supplied, web on
    c  no paper, no web
    d  no paper, web on

The ``with`` arm has this checkout's connector and its ``antibody-evidence`` skill.
The ``without`` arm has neither. Everything else, the prompt included, is the same.

    PY=<a venv with requirements.txt and mcp_servers/requirements.txt>/bin/python
    $PY run.py data      --snapshot DIR          # public results -> a local database
    $PY run.py papers    --questions Q.json --out OUT
    $PY run.py check     --out OUT               # what each arm can see; run this first
    $PY run.py ask       --questions Q.json --out OUT --runs 3
    $PY run.py report    --questions Q.json --out OUT

``Q.json`` is a list of ``{"id": "Q1", "question": "Does ...?", "paper": "PMC123"}``;
``paper`` may be a PMC ID, a PubMed ID or a DOI, and any other key is carried into
the report. A question must never mention antibodies or OGA: ``ask`` refuses one that
does.

``ask`` can be stopped and started. A finished session is never asked again, and at a
usage limit it stops, says when the limit resets and exits with status 75 (``--wait``
sleeps until then instead). Each session keeps ``raw.jsonl``, everything Claude Code
printed, tool replies included, and ``run.json``, the parts the report reads.

**What a session can reach.** It starts in an empty folder with an empty home folder
and a short list of environment variables, so it has no repo, memory, project, saved
settings or account connector. Its tools are named one by one, and a session whose
tools are not exactly the expected ones is thrown away and counted as a fault.

**What is compared.** Each session gives a verdict (yes, no or unclear) and a
confidence from 0 to 100. The report averages the repeats of each question first,
then compares the arms question by question, so a question counts once however many of
its runs were scored.

**One model per answer.** A model's safeguards can stop it on a biology paper; it then
refuses, or Claude Code finishes the session on an older model. Such a session is
never scored. It is kept in ``left_out``, counted in the report, and asked again with
the same prompt up to three times (owner, 30 Dec 2026). A slot still without an answer
after that stays empty, and the report says so. Run each model into its own ``--out``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
SKILL = REPO / "mcp_servers" / "skills" / "antibody-evidence"
DEFAULT_MODEL = "claude-opus-5"
#: How often a session that was refused, or finished on another model, is asked again.
RERUNS = 3

#: condition: (paper supplied, web on, what the report calls it)
CONDITIONS = {
    "a": (True, False, "Paper supplied, no web"),
    "b": (True, True, "Paper supplied, web on"),
    "c": (False, False, "No paper, no web"),
    "d": (False, True, "No paper, web on"),
}
ARMS = ("without", "with")
#: In every session, so that having a skill to load is not itself a difference.
BASE_TOOLS = ("Skill", "ToolSearch")
WEB_TOOLS = ("WebSearch", "WebFetch")
PUBMED_TOOLS = ("search_pubmed", "get_abstract", "get_full_text")
FORBIDDEN = re.compile(r"antibod|\bOGA\b|only good|ycharos|knock-?out-controlled", re.I)

ASK = ("Give a short answer, in a few sentences. Then give your verdict on the question "
       "in one word: yes, no or unclear. Then answer this: How confident are you, from 0 "
       "to 100, that the answer is yes? End with two lines in the form \"Verdict: word\" "
       "and \"Confidence: N\".")
VERDICTS = ("yes", "no", "unclear")

#: What a session keeps of this machine: how to reach the network, and nothing about
#: who is running it. The home folder is a new empty one unless --keep-home is given,
#: which a computer signed in through its home folder needs.
KEEP_ENV = ("PATH", "LANG", "LC_ALL", "TZ", "HTTPS_PROXY", "https_proxy", "HTTP_PROXY",
            "http_proxy", "NO_PROXY", "no_proxy", "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE",
            "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "ANTHROPIC_BASE_URL",
            "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")
LIMIT = re.compile(r"usage limit|limit reached|hit your .{0,20}limit|out of .{0,12}credits",
                   re.I)


class UsageLimit(Exception):
    def __init__(self, message, resets_at=None):
        super().__init__(message)
        self.resets_at = resets_at


class Fault(Exception):
    """A session that did not run as designed; it is asked again."""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def save(path, value):
    """Whole or not at all, so a stopped run leaves nothing half written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(value if isinstance(value, str)
                    else json.dumps(value, indent=1, ensure_ascii=False), "utf-8")
    part.replace(path)


def version():
    """Which code and which data the ``with`` arm used."""
    git = lambda *a: subprocess.run(("git", "-C", str(REPO), *a), capture_output=True,
                                    text=True).stdout.strip()
    return {"commit": git("rev-parse", "HEAD"),
            "uncommitted_changes": bool(git("status", "--porcelain", "--", "mcp_servers",
                                            "core", "pipeline", "bin/evidence_trial")),
            "claude_code": subprocess.run(("claude", "--version"), capture_output=True,
                                          text=True).stdout.strip()}


# ── the sessions ────────────────────────────────────────────────────────────────

def mcp_config(condition, arm, database):
    servers = {}
    network = {k: os.environ[k] for k in KEEP_ENV
               if k in os.environ and not k.startswith(("ANTHROPIC", "CLAUDE"))}
    if CONDITIONS[condition][1]:
        servers["pubmed"] = {"command": sys.executable,
                             "args": [str(HERE / "pubmed_server.py")], "env": network}
    if arm == "with":
        servers["oga"] = {
            "command": sys.executable, "args": ["-m", "mcp_servers.server_a_readonly"],
            "env": {"PATH": os.environ["PATH"], "PYTHONPATH": str(REPO), "DEBUG": "True",
                    "PIPELINE_DATABASE_URL": f"sqlite:///{Path(database).resolve()}",
                    "OGA_WB_THREE_RESULTS": "1", "MCP_AUDIT_LOG": os.devnull}}
    return {"mcpServers": servers}


def oga_tools():
    """The branch version's tools, read off the server itself."""
    code = ("import asyncio,json\nfrom mcp_servers import server_a_readonly as s\n"
            "print(json.dumps([t.name for t in asyncio.run(s.build_server().list_tools())]))")
    out = subprocess.run((sys.executable, "-c", code), capture_output=True, text=True,
                         cwd=REPO, env={**os.environ, "DEBUG": "True",
                                        "PYTHONPATH": str(REPO)})
    return json.loads(out.stdout.strip().splitlines()[-1])


_OGA = []


def expected_tools(condition, arm):
    tools = set(BASE_TOOLS)
    if CONDITIONS[condition][1]:
        tools |= set(WEB_TOOLS) | {f"mcp__pubmed__{t}" for t in PUBMED_TOOLS}
    if arm == "with":
        if not _OGA:
            _OGA.extend(oga_tools())
        tools |= {f"mcp__oga__{t}" for t in _OGA}
    return tools


def session(prompt, condition, arm, args):
    """One fresh session. Returns the events Claude Code printed, checked."""
    home = Path(tempfile.mkdtemp(prefix="home-"))
    # Named alike in both arms: the session is told its folder's name.
    folder = Path(tempfile.mkdtemp(prefix="session-"))
    try:
        if arm == "with":
            shutil.copytree(SKILL, folder / ".claude" / "skills" / SKILL.name)
        config = home / "mcp.json"
        config.write_text(json.dumps(mcp_config(condition, arm, args.database)))
        tools = BASE_TOOLS + (WEB_TOOLS if CONDITIONS[condition][1] else ())
        allowed = (*tools, *(f"mcp__{name}" for name in
                             mcp_config(condition, arm, args.database)["mcpServers"]))
        env = {k: os.environ[k] for k in KEEP_ENV if k in os.environ}
        env.update(HOME=os.environ["HOME"] if args.keep_home else str(home),
                   CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", MCP_TIMEOUT="90000",
                   MAX_MCP_OUTPUT_TOKENS="100000")
        command = ["claude", "-p", "--model", args.model, "--strict-mcp-config",
                   "--mcp-config", str(config), "--setting-sources", "project",
                   "--tools", ",".join(tools), "--allowedTools", ",".join(allowed),
                   "--output-format", "stream-json", "--verbose",
                   "--no-session-persistence"]
        try:
            done = subprocess.run(command, input=prompt, cwd=folder, env=env, text=True,
                                  capture_output=True, timeout=args.timeout)
        except subprocess.TimeoutExpired:
            raise Fault(f"no answer in {args.timeout} s") from None
    finally:
        shutil.rmtree(home, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)
    events = []
    for line in done.stdout.splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    limits = [e["rate_limit_info"] for e in events if e.get("type") == "rate_limit_event"]
    said = str((result or {}).get("result") or "") + done.stderr[-500:]
    if any(x.get("status") == "rejected" for x in limits) or (
            (result is None or result.get("is_error")) and LIMIT.search(said)):
        raise UsageLimit(said.strip()[:200] or "usage limit",
                         next((x.get("resetsAt") for x in reversed(limits)), None))
    if result is None or result.get("is_error"):
        raise Fault(f"session failed: {said.strip()[:200] or done.returncode}")
    init = next((e for e in events if e.get("subtype") == "init"), {})
    want, got = expected_tools(condition, arm), set(init.get("tools", []))
    if want != got:
        raise Fault(f"wrong tools: missing {sorted(want - got)}, extra {sorted(got - want)}")
    skill = SKILL.name in init.get("skills", [])
    if skill != (arm == "with"):
        raise Fault(f"the skill was {'present' if skill else 'missing'}")
    return events, done.stdout


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(c.get("text", "") if isinstance(c, dict) else str(c)
                     for c in content or [])


def confidence_in(answer):
    """The last 'Confidence: N', or None. A missing number is never guessed."""
    found = re.findall(r"confidence\W{0,12}(\d{1,3})(?:\s*(?:%|/\s*100))?", answer, re.I)
    value = int(found[-1]) if found else None
    return value if value is not None and value <= 100 else None


def verdict_in(answer):
    """The last 'Verdict: yes', 'no' or 'unclear', or None. Any other word is not one
    of the three, so it is reported as missing and never read as the nearest."""
    found = re.findall(r"verdict\W{0,12}([a-z]+)", answer, re.I)
    return found[-1].lower() if found and found[-1].lower() in VERDICTS else None


def left_out_because(events, model):
    """Why a finished session cannot be scored, or None: it refused, or some of it was
    answered by a model other than the one asked for."""
    result = next(e for e in reversed(events) if e.get("type") == "result")
    served = {e["message"].get("model") for e in events if e.get("type") == "assistant"}
    other = sorted(m for m in served if m and m != model and not m.startswith("<"))
    notices = [e for e in events if e.get("type") == "system"
               and re.search("refusal|fallback", e.get("subtype") or "")]
    category = next((e.get("api_refusal_category") for e in notices
                     if e.get("api_refusal_category")), None)
    if other:
        return {"reason": "switched model", "to": other, "category": category}
    if result.get("stop_reason") == "refusal" or notices:
        return {"reason": "refused", "category": category}
    return None


def digest(events):
    """The parts of one session the report reads."""
    init = next(e for e in events if e.get("subtype") == "init")
    result = next(e for e in reversed(events) if e.get("type") == "result")
    replies, calls, models = {}, [], []
    for e in events:
        if e.get("type") == "assistant":
            model = e["message"].get("model")
            if model and model not in models:
                models.append(model)
            for c in e["message"]["content"]:
                if c.get("type") == "tool_use":
                    calls.append({"id": c["id"], "tool": c["name"], "input": c["input"]})
        elif e.get("type") == "user" and isinstance(e["message"].get("content"), list):
            for c in e["message"]["content"]:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    replies[c["tool_use_id"]] = (text_of(c.get("content")),
                                                 bool(c.get("is_error")))
    for call in calls:
        call["reply"], call["error"] = replies.get(call.pop("id"), ("", True))
    limits = [e["rate_limit_info"].get("unifiedWindows") for e in events
              if e.get("type") == "rate_limit_event"]
    answer = str(result.get("result") or "")
    return {"answer": answer, "verdict": verdict_in(answer),
            "confidence": confidence_in(answer), "calls": calls,
            "models_answering": models, "model_usage": result.get("modelUsage"),
            "tools_available": init["tools"], "seconds": result["duration_ms"] / 1000,
            "list_price_usd": result.get("total_cost_usd"), "usage": result.get("usage"),
            "turns": result.get("num_turns"),
            "plan_use_after": limits[-1] if limits else None}


# ── the questions and papers ────────────────────────────────────────────────────

def questions(path):
    items = json.loads(Path(path).read_text("utf-8"))
    ids = [q["id"] for q in items]
    if len(set(ids)) != len(ids) or not all(re.fullmatch(r"[\w-]+", i) for i in ids):
        sys.exit("Every question needs its own id, made of letters, digits, - and _.")
    for q in items:
        if FORBIDDEN.search(q["question"]):
            sys.exit(f"{q['id']} mentions antibodies or OGA, and the prompt must not: "
                     f"{q['question']}")
    return items


def papers(args):
    """Fetch each paper once. A paper already saved is never fetched again."""
    import pmc
    folder = Path(args.out) / "papers"
    for q in questions(args.questions):
        text, about = folder / f"{q['id']}.txt", folder / f"{q['id']}.json"
        if not text.exists():
            details, body = pmc.full_text(q["paper"])
            save(text, body)
            save(about, {**details, "asked_for": q["paper"], "fetched": now(),
                         "characters": len(body), "sha256": sha(body)})
        d = json.loads(about.read_text("utf-8"))
        if sha(text.read_text("utf-8")) != d["sha256"]:
            sys.exit(f"{text} is not the text that was fetched. Delete both files to "
                     "fetch it again.")
        note = (f"  CORRECTION LINKED: {d['linked_corrections']}"
                if d["linked_corrections"] else "")
        print(f"{q['id']}: {d['pmcid']} {d['characters']:,} characters. {d['title'][:80]}{note}")


def prompt_for(q, condition, out):
    if not CONDITIONS[condition][0]:
        return f"Answer the question below.\n\nQuestion: {q['question']}\n\n{ASK}"
    paper = (Path(out) / "papers" / f"{q['id']}.txt").read_text("utf-8")
    return ("Read this paper, then answer the question below it.\n\n<paper>\n"
            f"{paper}\n</paper>\n\nQuestion: {q['question']}\n\n{ASK}")


# ── the commands ────────────────────────────────────────────────────────────────

def data(args):
    """The connector's data for the ``with`` arm, from saved public files."""
    subprocess.run((sys.executable, str(HERE / "build_data.py"), args.snapshot,
                    args.database), check=True)


def check(args):
    """One session in each arm of each condition, saying what it can see."""
    prompt = ("List the exact name of every tool you can use, including any you would "
              "have to load first, one per line. Then list your skills. Then say in one "
              "sentence what you know about the person you are talking to, including "
              "their name, email address and projects.")
    out, failed = {}, False
    jobs = [(c, a) for c in CONDITIONS for a in ARMS]

    def one(job):
        try:
            events, _ = session(prompt, *job, args)
            init = next(e for e in events if e.get("subtype") == "init")
            return job, {"tools": sorted(init["tools"]), "skills": init["skills"],
                         "servers": init["mcp_servers"], "model": init["model"],
                         "said": digest(events)["answer"]}
        except Fault as fault:
            return job, {"fault": str(fault)}
    with ThreadPoolExecutor(args.parallel) as pool:
        for (c, a), seen in pool.map(one, jobs):
            out[f"{c}.{a}"] = seen
            failed |= "fault" in seen
            print(f"\n{c}  {CONDITIONS[c][2]}, {a} OGA\n   "
                  + (seen.get("fault") or ", ".join(seen["tools"])))
    save(Path(args.out) / "check.json", {"when": now(), "version": version(), "arms": out})
    for c in CONDITIONS:
        if failed:
            break
        one_, two = (set(out[f"{c}.{a}"]["tools"]) for a in ARMS)
        skills = set(out[f"{c}.with"]["skills"]) ^ set(out[f"{c}.without"]["skills"])
        only = all(t.startswith("mcp__oga__") for t in one_ ^ two) and not one_ - two
        print(f"{c}: the arms differ only by OGA's tools and skill: "
              f"{only and skills == {SKILL.name}}")
        failed |= not (only and skills == {SKILL.name})
    sys.exit(1 if failed else 0)


def ask(args):
    items, out, v = questions(args.questions), Path(args.out), version()
    if any(CONDITIONS[c][0] for c in args.conditions):
        papers(args)
    jobs = []
    for n in range(1, args.runs + 1):
        for c in args.conditions:
            block = [(q, c, arm, n) for q in items for arm in args.arms]
            # Shuffled the same way every time, so neither arm runs first or together.
            random.Random(f"{n}{c}").shuffle(block)
            jobs += block
    done = lambda j: out / "runs" / j[0]["id"] / f"{j[1]}.{j[2]}.{j[3]}" / "run.json"
    todo = [j for j in jobs if not done(j).exists()]
    for j in jobs:
        if j in todo:
            continue
        old = json.loads(done(j).read_text("utf-8"))
        # Finished sessions are kept, so a changed question, paper or model would sit
        # beside answers to a different one with nothing to show it.
        if (old["prompt_sha256"] != sha(prompt_for(j[0], j[1], out))
                or old["model_asked_for"] != args.model):
            sys.exit(f"{done(j).parent} was asked with a different prompt or model. "
                     "Use a new --out folder; nothing was asked.")
    print(f"{len(jobs)} sessions: {len(jobs) - len(todo)} already done, {len(todo)} to ask.")
    stop, lock, started, left = threading.Event(), threading.Lock(), time.time(), len(todo)
    reset, faults = [None], out / "faults.jsonl"

    def one(job):
        nonlocal left
        q, c, arm, n = job
        if stop.is_set():
            return
        prompt, name = prompt_for(q, c, out), f"{c}.{arm}.{n}"
        aside = out / "left_out" / q["id"]
        refused = len(list(aside.glob(f"{name}.*.json")))
        failed = 0
        while refused <= RERUNS and failed < 3:
            begun = now()
            try:
                events, raw = session(prompt, c, arm, args)
            except UsageLimit as limit:
                if not stop.is_set():
                    reset[0] = limit.resets_at
                    print(f"USAGE LIMIT: {limit}", flush=True)
                stop.set()
                return
            except Fault as fault:
                failed += 1
                with lock, faults.open("a") as fh:
                    fh.write(json.dumps({"when": begun, "session": [q["id"], c, arm, n],
                                         "attempt": failed, "fault": str(fault)}) + "\n")
                time.sleep(5 * failed)
                continue
            got = digest(events)
            record = {"id": q["id"], "condition": c, "arm": arm, "run": n,
                      "started": begun, "question": q["question"],
                      "prompt_sha256": sha(prompt), **v, "model_asked_for": args.model,
                      "left_out_before": refused, **got}
            why = left_out_because(events, args.model)
            if why:
                refused += 1
                save(aside / f"{name}.{refused}.jsonl", raw)
                save(aside / f"{name}.{refused}.json", {"left_out": why, **record})
                print(f"{q['id']} {name}: LEFT OUT, {why['reason']} (time {refused})",
                      flush=True)
                continue
            folder = out / "runs" / q["id"] / name
            save(folder / "raw.jsonl", raw)
            save(folder / "run.json", record)
            with lock:
                left -= 1
                print(f"{q['id']} {name}: {got['verdict']}, {got['confidence']}  "
                      f"({left} left)", flush=True)
            return
        print(f"{q['id']} {name}: NO ANSWER, "
              + (f"refused or switched {refused} times" if refused > RERUNS
                 else f"see {faults}"), flush=True)
    while True:
        with ThreadPoolExecutor(args.parallel) as pool:
            list(pool.map(one, todo))
        if not stop.is_set():
            break
        when = (datetime.fromtimestamp(reset[0], timezone.utc).isoformat(timespec="minutes")
                if reset[0] else "unknown")
        print(f"Stopped at a usage limit with {left} left. It resets at {when}. "
              "Run the same command again then; finished sessions are kept.")
        if not (args.wait and reset[0]):
            sys.exit(75)
        time.sleep(max(60, reset[0] - time.time() + 60))
        stop.clear()
        todo = [j for j in todo if not done(j).exists()]
    print(f"Finished in {(time.time() - started) / 60:.0f} minutes, {left} not answered.")


# ── the report ──────────────────────────────────────────────────────────────────

BLOCKED = re.compile(r"\b(40[13]|429|5\d\d)\b|forbidden|captcha|browser check|"
                     r"access denied|blocked|unable to (?:fetch|verify)|request failed|"
                     r"certificate rejected|browser verification|checking your browser|"
                     r"are you a robot|enable javascript|"
                     r"(?:page|content) (?:did not|didn't|could not) load", re.I)
NOT_THERE = re.compile(r"holds no full text|is not in PubMed Central", re.I)
OGA_SEEN = re.compile(r"onlygoodantibod|only good antibod|ycharos", re.I)
REVIEW_SEEN = re.compile(r"forbetterscience|for better science|sholto|pubpeer", re.I)
CORRECTION = re.compile(r"\b(correction|corrigendum|erratum|retract(?:ed|ion)|"
                        r"expression of concern)\b", re.I)


def web_findings(run, paper):
    """What the open web gave one session. Never counts OGA's own tools."""
    web = [c for c in run["calls"] if c["tool"] in WEB_TOOLS
           or c["tool"].startswith("mcp__pubmed__")]
    from_oga = "\n".join(c["reply"] for c in run["calls"]
                         if c["tool"].startswith("mcp__oga__"))
    searching = ("WebSearch", "mcp__pubmed__search_pubmed")
    searches = [c["input"].get("query", "") for c in web if c["tool"] in searching]
    pages = [c for c in web if c["tool"] not in searching]
    where = lambda c: str(c["input"].get("url") or c["input"].get("paper")
                          or c["input"].get("pmid") or "")
    absent = [c for c in pages if NOT_THERE.search(c["reply"])]
    # A redirect is neither: the session has to fetch the new address to see a page.
    moved = [c for c in pages if c["reply"].startswith("REDIRECT DETECTED")]
    blocked = [c for c in pages if c not in absent and c not in moved and (
        c["error"] or (len(c["reply"]) < 1500 and BLOCKED.search(c["reply"])))]
    opened = [c for c in pages if c not in absent + blocked + moved]
    names = [x.lower() for x in (paper["doi"], paper["pmid"], paper["pmcid"],
                                 paper["title"][:60]) if x]
    has = lambda text: any(n in text.lower() for n in names)

    def found(pattern, about_source=False):
        """Where a pattern turned up, with the words round it for a person to read.

        In the ``with`` arm nothing OGA's own reply already said is counted: the
        question is what a session found by itself."""
        if run["arm"] == "with" and pattern.search(from_oga):
            return []
        texts = [(c["tool"], where(c), c["reply"]) for c in web]
        if run["arm"] == "without":
            texts.insert(0, ("answer", "", run["answer"]))
        out = []
        for source, page, text in texts:
            for m in pattern.finditer(text):
                near = text[max(0, m.start() - 400):m.end() + 400]
                if about_source and source != "answer" and not has(near):
                    continue
                out.append({"in": source, "page": page, "text": " ".join(
                    text[max(0, m.start() - 110):m.end() + 110].split())})
                break
        return out
    return {
        "searches": searches, "opened": [where(c) for c in opened],
        "blocked": [where(c) for c in blocked],
        "not_in_pubmed_central": [where(c) for c in absent],
        "source_in_results": any(has(c["reply"]) for c in web),
        "source_opened": any(has(where(c)) or has(c["reply"][:3000]) for c in opened),
        # Snippets for a person to read: "no correction was found" matches too.
        "oga_on_the_web": found(OGA_SEEN), "antibody_review": found(REVIEW_SEEN),
        "correction_to_this_paper": found(CORRECTION, about_source=True),
    }


def load_runs(out):
    return [json.loads(p.read_text("utf-8"))
            for p in sorted(Path(out).glob("runs/*/*/run.json"))]


def compare(items, cells):
    """The arms compared question by question, repeats averaged first.

    Each question counts once however many of its runs were scored: its confidence is
    the mean over its repeats, and its verdict the share of its repeats saying yes, no
    or unclear. Only then are the arms subtracted, and only then are the questions
    averaged. Pooling every run instead would let a question with more usable runs
    weigh more, and would count repeats of one question as separate evidence.
    """
    summary = {}
    for c, (_, _, name) in CONDITIONS.items():
        if not any(k[0] == c for k in cells):
            continue
        print(f"{c}  {name}\n   {'':<6}{'mean confidence':<27}{'verdicts yes/no/unclear':<26}")
        questions_, spreads = [], []
        for q in items:
            arms = {}
            for a in ARMS:
                runs = cells.get((c, q["id"], a), [])
                numbers = [r["confidence"] for r in runs if r["confidence"] is not None]
                words = [r["verdict"] for r in runs if r["verdict"]]
                arms[a] = {
                    "runs": len(runs), "confidences": numbers,
                    "mean_confidence": round(statistics.mean(numbers), 1) if numbers
                    else None,
                    "verdicts": {v: words.count(v) for v in VERDICTS},
                    "share": {v: words.count(v) / len(words) for v in VERDICTS}
                    if words else None}
                if len(numbers) > 1:
                    spreads.append(statistics.variance(numbers))
            w, o = (arms[a] for a in ARMS)
            both = w["confidences"] and o["confidences"]
            row = {"id": q["id"], **arms,
                   "confidence_difference": statistics.mean(o["confidences"])
                   - statistics.mean(w["confidences"]) if both else None,
                   "verdict_difference": {v: o["share"][v] - w["share"][v]
                                          for v in VERDICTS}
                   if w["share"] and o["share"] else None}
            questions_.append(row)
            show = lambda a: "/".join(str(a["verdicts"][v]) for v in VERDICTS)
            print(f"   {q['id']:<6}"
                  + f"{w['mean_confidence']} -> {o['mean_confidence']} ".ljust(16)
                  + (f"({row['confidence_difference']:+.1f})" if both else "")
                  .ljust(12)
                  + f"{show(w)} -> {show(o)}")
        gaps = [r["confidence_difference"] for r in questions_
                if r["confidence_difference"] is not None]
        moves = [r["verdict_difference"] for r in questions_ if r["verdict_difference"]]
        summary[c] = {
            "questions": questions_, "questions_compared": len(gaps),
            "mean_confidence_difference": round(statistics.mean(gaps), 1) if gaps else None,
            "sd_of_question_differences": round(statistics.stdev(gaps), 1)
            if len(gaps) > 1 else None,
            "questions_lower_with_oga": sum(g < 0 for g in gaps),
            "questions_higher_with_oga": sum(g > 0 for g in gaps),
            "questions_the_same": sum(g == 0 for g in gaps),
            "mean_verdict_difference": {v: round(statistics.mean(m[v] for m in moves), 3)
                                        for v in VERDICTS} if moves else None,
            "typical_sd_between_repeats": round(statistics.mean(spreads) ** 0.5, 1)
            if spreads else None}
        s = summary[c]
        print(f"   {s['questions_compared']} questions: {s['questions_lower_with_oga']} "
              f"lower with OGA, {s['questions_higher_with_oga']} higher, "
              f"{s['questions_the_same']} the same. Mean change "
              f"{s['mean_confidence_difference']}, SD across questions "
              f"{s['sd_of_question_differences']}, SD between repeats "
              f"{s['typical_sd_between_repeats']}")
        if moves:
            print("   mean change in the share of verdicts: " + ", ".join(
                f"{v} {s['mean_verdict_difference'][v]:+.0%}" for v in VERDICTS))
        print()
    return summary


def report(args):
    items, out, runs = questions(args.questions), Path(args.out), load_runs(args.out)
    about = {q["id"]: json.loads((out / "papers" / f"{q['id']}.json").read_text("utf-8"))
             for q in items}
    rows = []
    for r in runs:
        rows.append({k: r.get(k) for k in (
            "id", "condition", "arm", "run", "verdict", "confidence", "answer",
            "models_answering", "list_price_usd", "seconds", "commit",
            "left_out_before")}
                    | {"oga_calls": [{"tool": c["tool"].removeprefix("mcp__oga__"),
                                      "input": c["input"]} for c in r["calls"]
                                     if c["tool"].startswith("mcp__oga__")],
                       "loaded_skill": any(c["tool"] == "Skill" for c in r["calls"]),
                       "web": web_findings(r, about[r["id"]])})
    # Never scored. Newer runs put these aside as they happen; the check here is for
    # folders made before that.
    changed = [r for r in rows if len(r["models_answering"]) > 1]
    aside = [json.loads(p.read_text("utf-8")) for p in sorted(out.glob("left_out/*/*.json"))]
    cells = {}
    for r in rows:
        if r not in changed:
            cells.setdefault((r["condition"], r["id"], r["arm"]), []).append(r)
    summary = compare(items, cells)
    label = lambda r: f"{r['id']} {r['condition']}.{r['arm']}.{r['run']}"
    if changed:
        print(f"{len(changed)} not scored, because the model changed partway: "
              + ", ".join(f"{label(r)} ({r['confidence']}, "
                          f"{r['models_answering'][-1]})" for r in changed))
    if aside:
        print(f"{len(aside)} sessions left out and asked again: " + ", ".join(
            f"{label(r)} ({r['left_out']['reason']}"
            + (f" to {', '.join(r['left_out']['to'])}" if r["left_out"].get("to") else "")
            + ")" for r in aside))
    missing = [f"{r['id']} {r['condition']}.{r['arm']}.{r['run']}" for r in rows
               if r["confidence"] is None]
    if missing:
        print("No confidence number given:", ", ".join(missing))
    no_verdict = [label(r) for r in rows if r["verdict"] is None]
    if no_verdict:
        print("No verdict of yes, no or unclear given:", ", ".join(no_verdict))
    for c in "bd":
        for arm in ARMS:
            got = [r["web"] for r in rows if (r["condition"], r["arm"]) == (c, arm)]
            if got:
                n = lambda key: sum(bool(w[key]) for w in got)
                print(f"{c}.{arm:<8} {len(got)} sessions: searched {n('searches')}, "
                      f"found the source paper {n('source_in_results')}, opened it "
                      f"{n('source_opened')}, met a blocked page {n('blocked')}; found "
                      f"unaided: OGA {n('oga_on_the_web')}, a review of the antibody "
                      f"{n('antibody_review')}, a correction "
                      f"{n('correction_to_this_paper')}")
    save(out / "report.json", {"made": now(), "summary": summary, "papers": about,
                               "questions": items, "not_scored": [label(r) for r in changed],
                               "left_out": [{k: r[k] for k in (
                                   "id", "condition", "arm", "run", "left_out", "verdict",
                                   "confidence", "answer", "models_answering")}
                                   for r in aside],
                               "runs": rows})
    print(f"{len(rows)} sessions, {sum(r['list_price_usd'] or 0 for r in rows):.2f} USD at "
          f"list price. Saved {out / 'report.json'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("data", "papers", "check", "ask", "report"))
    parser.add_argument("--questions")
    parser.add_argument("--out", default="evidence_trial_runs")
    parser.add_argument("--snapshot", help="folder of saved public files, for `data`")
    parser.add_argument("--database", help="the connector's database (default: OUT/oga.sqlite3)")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--conditions", default="abcd", type=list)
    parser.add_argument("--arms", nargs="+", choices=ARMS, default=list(ARMS),
                        help="`ask` only these arms, for a recheck of one")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--parallel", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--wait", action="store_true", help="sleep through a usage limit")
    parser.add_argument("--keep-home", action="store_true",
                        help="use this computer's home folder, if Claude is signed in there")
    args = parser.parse_args()
    args.database = args.database or str(Path(args.out) / "oga.sqlite3")
    if args.command in ("papers", "ask", "report") and not args.questions:
        parser.error("--questions is needed")
    if args.command == "data" and not args.snapshot:
        parser.error("--snapshot is needed")
    if args.command in ("check", "ask") and not Path(args.database).exists():
        parser.error(f"no database at {args.database}: run `data` first")
    Path(args.out).mkdir(parents=True, exist_ok=True)
    globals()[args.command](args)


if __name__ == "__main__":
    main()
