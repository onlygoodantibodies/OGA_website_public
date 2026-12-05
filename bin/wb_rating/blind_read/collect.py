"""Turn the readers' answers into results, and file them for the check page.

    python3 bin/wb_rating/blind_read/collect.py /path/to/work            # where things stand
    python3 bin/wb_rating/blind_read/collect.py /path/to/work --second   # batches for a second reader
    python3 bin/wb_rating/blind_read/collect.py /path/to/work --third    # batches for a third reader
    python3 bin/wb_rating/blind_read/collect.py /path/to/work --write pipeline/data/wb_blind_reads.json
    python3 bin/wb_rating/blind_read/collect.py --rederive pipeline/data/wb_blind_reads.json

Each reader's observations become a result through ``rule.level``. **One
reader who is sure settles a blot** (owner, 5 Dec 2026); where that reader
said ``conf`` "low", ``--second`` files the blot for a second fresh reader.
Two readers who agree settle it. Where they differ, ``--third`` files those blots for a
third fresh reader — with the whole gene's overview sheets, like the first two
— and the majority of three is the result; three different answers is no
result, and the page hands that blot to a person as it is.

``--write`` adds to the file and replaces a blot it already holds. **A blot
whose result is the one the file already held keeps its ``read_at``**: the
page counts a blot as checked when a person set it after it was read, and a
second read that says the same thing has given them nothing new to check.
``--leave-out`` names antibody ids to take out of the file (a read that
turned out not to be blind) or genes to skip (another work directory read
them whole; what the file holds for them is left as it is).

**What each reader recorded is kept beside the results**
(``wb_blind_observations.json``, one blot a line), because the result is
derived from it: when the rule changes, ``--rederive`` works every blot's
result out again from what was seen, with no reader looking twice. A blot
whose two readers no longer agree under the new rule is named and nothing is
written; read those again (``prepare.py --only``).

**Each read says why a person is asked to look at it** (``reasons``, from
``rule.reasons``): a third reader decided, a reader was unsure, a band lost
at a size no other antibody shows, a weak lost band, and so on. The page
prints them under the figure.

Nothing here touches the site: the page at /pipeline/outcomes/wb-check/ reads
the file, and a person presses the buttons.
"""
import argparse
import datetime
import glob
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rule  # noqa: E402
from prepare import PROMPT, lay_out  # noqa: E402

RULE = ("v4 + a stronger band that stays is Limited support (owner, 4 Dec 2026); "
        "an uncertain reduction, or a partial one that cannot be read as the "
        "target, is Not supportive (owner, 5 Dec 2026); faint signal left in "
        "the knockout lane is not another band (owner, 5 Dec 2026); three "
        "results: Supportive, other bands present, and Limited support are "
        "one, 'Other bands present, interpret data with care' (owner, 5 Dec "
        "2026); a band lost at a size where no other antibody for the gene "
        "loses one is not the target, a band replaced by a smaller one is a "
        "shortened protein only where other antibodies show the same, and a "
        "weak lost band is the middle result at best (owner, 5 Dec 2026); a "
        "thin band left directly beside the lost band is the middle result "
        "at best, and thin is not faint (owner, 5 Dec 2026); a thin band "
        "that stays anywhere in the knockout lane is another band (owner, "
        "5 Dec 2026); from brief 10, a band that stays counts only if it "
        "would still show at an exposure where the lost band is just "
        "clearly visible, a clearly stronger band directly beside the lost "
        "one is Not supportive, a reduction in a noisy region is Not "
        "supportive, and one reader who is sure settles a blot (owner, "
        "5 Dec 2026)")

#: What each reader recorded, kept beside the results file.
OBS_NAME = "wb_blind_observations.json"


def obs_path(reads_path):
    return Path(reads_path).parent / OBS_NAME


def read_obs(reads_path):
    """``{antibody id (str): [observations, in reader order]}``."""
    path = obs_path(reads_path)
    return json.loads(path.read_text())["observations"] if path.exists() else {}


def write_obs(reads_path, obs):
    """One blot a line, so a change to one blot is one line of a diff."""
    lines = [f' {json.dumps(k)}: {json.dumps(obs[k], sort_keys=True)}'
             for k in sorted(obs, key=int)]
    obs_path(reads_path).write_text(
        '{"observations": {\n' + ",\n".join(lines) + "\n}}\n")


def entry(figure, readings, before, now, context, brief):
    """One blot's entry in the results file, from every reader's observations
    in reader order. ``before`` is what the file held for it."""
    lvl, levels = settle(list(enumerate(readings)))
    # The sentence under the figure is from a reader whose observations
    # give the result — never from one the majority overruled.
    chosen = next((o for o in readings if rule.level(o) == lvl), readings[0])
    held = before.get("level")
    same = bool(before) and rule.EARLIER_CODES.get(held, held) == lvl
    return {
        **figure,
        "level": lvl,
        "levels": levels,
        "seen": rule.seen(chosen) if lvl else "",
        "seen_by_each": [rule.seen(o) for o in readings],
        "why": [str(o.get("why") or "") for o in readings],
        "reasons": rule.reasons(readings, lvl),
        "control": chosen.get("control") or "",
        "unsure": sum(1 for o in readings if o.get("conf") == "low"),
        # Read beside the gene's other blots, or on its own.
        "context": context,
        "read_at": before.get("read_at") if same else now,
        "brief": brief,
    }, same


def rederive(path):
    """Work every result in the file out again from what the readers saw."""
    doc = json.loads(Path(path).read_text())
    obs = read_obs(path)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    missing = sorted(set(doc["reads"]) - set(obs), key=int)
    moved, split, out = Counter(), [], {}
    for ab_id, before in doc["reads"].items():
        if ab_id not in obs:
            out[ab_id] = before
            continue
        figure = {k: before[k] for k in ("gene", "catalogue") if k in before}
        new, same = entry(figure, obs[ab_id], before, now,
                          before.get("context") or "alone", before.get("brief"))
        was = rule.EARLIER_CODES.get(before.get("level"), before.get("level"))
        if new["level"] is None and len(obs[ab_id]) < 3:
            split.append(f"{ab_id} {before.get('gene')} {before.get('catalogue')}")
        if not same:
            moved[f"{was} -> {new['level']}"] += 1
        out[ab_id] = new
    if missing:
        print(f"{len(missing)} blot(s) have no observations on file and are "
              "left as they are: " + ", ".join(missing[:20])
              + (" …" if len(missing) > 20 else ""))
    if split:
        raise SystemExit(
            f"Not written: under the rule as it is now the two readers of "
            f"{len(split)} blot(s) give different results. Read these again "
            "(prepare.py --only): " + "; ".join(split))
    doc["reads"], doc["rule"] = out, RULE
    Path(path).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(f"{len(out)} blot(s) worked out again; {sum(moved.values())} changed "
          f"result and are dated now: {dict(moved)}")


def brief_of(work):
    """The brief a work directory's first two readers were given: stamped by
    prepare.py from brief 5 on; a directory with no stamp read genes whole
    under brief 4, or each blot alone under brief 3."""
    stamp = work / "private" / "brief"
    if stamp.exists():
        return int(stamp.read_text().strip())
    return 4 if (work / "private" / "groups.json").exists() else 3


def readings(work):
    """Every answers.json under ``work``.

    Returns ``(by_ab, key, declared)``: ``{antibody_id: [(reader,
    observations)]}``, the code key, and ``{gene: [[kDa, …], …]}`` — where
    each reader put the gene's protein, one list per reader per batch.
    """
    key = json.loads((work / "private" / "key.json").read_text())
    groups_path = work / "private" / "groups.json"
    groups = json.loads(groups_path.read_text()) if groups_path.exists() else {}
    by_ab, declared = {}, {}
    for path in sorted(glob.glob(str(work / "r*b*" / "answers.json"))):
        batch = Path(path).parent.name
        reader = int(batch[1:].split("b")[0])
        doc = json.loads(Path(path).read_text())
        blots = doc.get("blots", doc) if isinstance(doc.get("blots"), dict) else doc
        for letter, said in (doc.get("genes") or {}).items() if "blots" in doc else ():
            gene = groups.get(batch, {}).get(letter)
            sizes = [float(v) for v in (said or {}).get("target_kda") or []
                     if isinstance(v, (int, float))]
            if gene:
                declared.setdefault(gene, []).append(sizes)
        for code, obs in blots.items():
            if code not in key:
                print(f"{path}: {code} is not a code that was handed out — ignored")
                continue
            by_ab.setdefault(key[code], []).append((reader, obs))
    return by_ab, key, declared


def gene_sizes(lists):
    """The sizes most of a gene's readers put its protein at.

    Values within 15% of each other are one size; a size is kept when most
    of the readers named it. Sorted, rounded to a whole kDa.
    """
    clusters = []
    for n, sizes in enumerate(lists):
        for v in sizes:
            home = next((c for c in clusters
                         if abs(v - statistics.mean(x for _, x in c))
                         <= 0.15 * statistics.mean(x for _, x in c)), None)
            if home is None:
                clusters.append(home := [])
            home.append((n, v))
    need = len(lists) // 2 + 1              # most of the readers, not half
    return sorted(round(statistics.median(x for _, x in c)) for c in clusters
                  if len({n for n, _ in c}) >= need)


def settle(reads):
    """``(level or None, levels)`` for one blot's readings, in reader order.

    One reader settles a blot they were sure of; an unsure single reading
    waits for a second reader. From two readings on, the majority.
    """
    ordered = [obs for _, obs in sorted(reads, key=lambda r: r[0])]
    levels = [rule.level(obs) for obs in ordered]
    if len(levels) == 1:
        return (None if ordered[0].get("conf") == "low" else levels[0]), levels
    top, n = Counter(levels).most_common(1)[0]
    return (top if n >= 2 else None), levels


def more_readers(work, by_gene_ids, key, reader, prefix, read_only):
    """Lay out batches for a further reader over ``read_only``, and add them
    to the directory's key and groups. Returns the batch names."""
    first = 1 + len(glob.glob(str(work / f"r{reader}b*")))
    k, names, groups = lay_out(work, by_gene_ids, reader, len(key) + reader,
                               prefix, first=first, read_only=set(read_only))
    clash = sorted(c for c, i in k.items() if key.get(c, i) != i)
    if clash:
        raise SystemExit("Not laid out: these codes were already handed out "
                         "for other blots: " + ", ".join(clash)
                         + ". Run it again; the codes are drawn afresh.")
    key.update(k)
    (work / "private" / "key.json").write_text(json.dumps(key))
    gpath = work / "private" / "groups.json"
    gpath.write_text(json.dumps({**json.loads(gpath.read_text()), **groups}))
    return names


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("work", nargs="?")
    ap.add_argument("--second", action="store_true")
    ap.add_argument("--third", action="store_true")
    ap.add_argument("--rederive", default="",
                    help="the results file: work every result out again from "
                         "the observations kept beside it")
    ap.add_argument("--write", default="")
    ap.add_argument("--leave-out", default="",
                    help="antibody ids or gene names, comma-separated")
    a = ap.parse_args()
    if a.rederive:
        rederive(a.rederive)
        return
    if not a.work:
        ap.error("name the work directory")
    work = Path(a.work).resolve()
    by_ab, key, declared = readings(work)
    figures = json.loads((work / "private" / "figures.json").read_text())
    whole_genes = (work / "private" / "groups.json").exists()

    out = {v.strip() for v in a.leave_out.split(",") if v.strip()}
    left_out = {int(i) for i, f in figures.items()
                if i in out or f["gene"] in out}
    expected = {int(i) for i in figures} - left_out
    by_ab = {i: r for i, r in by_ab.items() if i in expected}

    unread = sorted(i for i in expected if not by_ab.get(i))
    settled = {i: settle(r) for i, r in by_ab.items()}
    unsure = sorted(i for i, (lvl, levels) in settled.items()
                    if lvl is None and len(levels) == 1)
    split = sorted(i for i, (lvl, levels) in settled.items()
                   if lvl is None and len(levels) == 2)
    no_majority = sorted(i for i, (lvl, levels) in settled.items()
                         if lvl is None and len(levels) >= 3)
    waiting = len(unsure) + len(split) + len(no_majority)
    print(f"{len(expected)} blot(s): {len(settled) - waiting} settled, "
          f"{len(unsure)} waiting for a second reader (the first was unsure), "
          f"{len(split)} waiting for a third reader, {len(no_majority)} with three "
          f"different answers, {len(unread)} not read yet"
          + (f"; {len(left_out)} left out" if left_out else ""))
    print("results:", dict(Counter(lvl for lvl, _ in settled.values() if lvl)))

    if a.second or a.third:
        todo, reader, prefix = ((unsure, 2, "H") if a.second
                                else (split, 3, "J"))
        if not todo:
            print(f"Nothing needs a {'second' if a.second else 'third'} reader.")
            return
        if not whole_genes:
            raise SystemExit("This work directory was laid out before genes were "
                             "read whole; lay its genes out again with prepare.py.")
        # Every blot of the gene goes on the sheets, read or not.
        shown = work / "private" / "shown.json"
        if shown.exists():
            by_gene = json.loads(shown.read_text())
        else:
            by_gene = {}
            for i, f in figures.items():
                by_gene.setdefault(f["gene"], []).append(int(i))
        for name in more_readers(work, by_gene, key, reader, prefix, todo):
            print(f"\n[{name}] " + PROMPT.format(work=work, batch=name))
        return

    if not a.write:
        return
    if unread or unsure or split:
        raise SystemExit("Not written: some blots are not read, or are waiting "
                         "for a second or third reader. Finish those first.")
    path = Path(a.write)
    doc = json.loads(path.read_text()) if path.exists() else {
        "application": "WB", "reads": {}}
    doc["rule"] = RULE
    doc.setdefault("genes", {})
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    kept, all_obs = 0, read_obs(path)
    for ab_id in sorted(i for i, (lvl, levels) in settled.items()
                        if lvl or len(levels) >= 3):
        seen_by = [obs for _, obs in sorted(by_ab[ab_id], key=lambda r: r[0])]
        doc["reads"][str(ab_id)], same = entry(
            figures[str(ab_id)], seen_by, doc["reads"].get(str(ab_id)) or {},
            now, "gene" if whole_genes else "alone", brief_of(work))
        all_obs[str(ab_id)] = seen_by
        kept += same
    for gene, lists in declared.items():
        if gene in out:
            continue
        doc["genes"][gene] = {"target_kda": gene_sizes(lists), "declared": lists}
    # A blot named by id comes out of the file (its read was not blind). A
    # gene left out is only skipped here: another work directory read it
    # whole, and its entries, with the dates people checked against, stay.
    for ab_id in left_out:
        if str(ab_id) in out:
            doc["reads"].pop(str(ab_id), None)
            all_obs.pop(str(ab_id), None)
    write_obs(path, all_obs)
    path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(f"{len(settled)} blot(s) written to {path} ({len(doc['reads'])} in the "
          f"file); {kept} read the same as before and keep their date.")


if __name__ == "__main__":
    main()
