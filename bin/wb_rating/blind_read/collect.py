"""Turn the readers' answers into results, and file them for the check page.

    python3 bin/wb_rating/blind_read/collect.py /path/to/work            # where things stand
    python3 bin/wb_rating/blind_read/collect.py /path/to/work --third    # batches for a third reader
    python3 bin/wb_rating/blind_read/collect.py /path/to/work --write pipeline/data/wb_blind_reads.json

Each reader's observations become a result through ``rule.level``. Two readers
who agree settle it. Where they differ, ``--third`` files those blots for a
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

#: 4 = read a gene at a time, with the 5 Dec 2026 rule. 3 = each blot alone.
BRIEF_VERSION = 4
RULE = ("v4 + a stronger band that stays is Limited support (owner, 4 Dec 2026); "
        "an uncertain reduction, or a partial one that cannot be read as the "
        "target, is Not supportive (owner, 5 Dec 2026)")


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
    """``(level or None, levels)`` for one blot's readings, in reader order."""
    levels = [rule.level(obs) for _, obs in sorted(reads, key=lambda r: r[0])]
    top, n = Counter(levels).most_common(1)[0]
    if len(levels) >= 2 and n >= 2:
        return top, levels
    return None, levels


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("work")
    ap.add_argument("--third", action="store_true")
    ap.add_argument("--write", default="")
    ap.add_argument("--leave-out", default="",
                    help="antibody ids or gene names, comma-separated")
    a = ap.parse_args()
    work = Path(a.work).resolve()
    by_ab, key, declared = readings(work)
    figures = json.loads((work / "private" / "figures.json").read_text())
    whole_genes = (work / "private" / "groups.json").exists()

    out = {v.strip() for v in a.leave_out.split(",") if v.strip()}
    left_out = {int(i) for i, f in figures.items()
                if i in out or f["gene"] in out}
    expected = {int(i) for i in figures} - left_out
    by_ab = {i: r for i, r in by_ab.items() if i in expected}

    unread = sorted(i for i in expected if len(by_ab.get(i, [])) < 2)
    settled = {i: settle(r) for i, r in by_ab.items() if len(r) >= 2}
    split = sorted(i for i, (lvl, levels) in settled.items()
                   if lvl is None and len(levels) == 2)
    no_majority = sorted(i for i, (lvl, levels) in settled.items()
                         if lvl is None and len(levels) >= 3)
    print(f"{len(expected)} blot(s): {len(settled) - len(split) - len(no_majority)} settled, "
          f"{len(split)} waiting for a third reader, {len(no_majority)} with three "
          f"different answers, {len(unread)} not read by two readers yet"
          + (f"; {len(left_out)} left out" if left_out else ""))
    print("results:", dict(Counter(lvl for lvl, _ in settled.values() if lvl)))

    if a.third:
        if not split:
            print("Nothing needs a third reader.")
            return
        if not whole_genes:
            raise SystemExit("This work directory was laid out before genes were "
                             "read whole; lay its genes out again with prepare.py.")
        by_gene = {}
        for i, f in figures.items():
            by_gene.setdefault(f["gene"], []).append(int(i))
        first = 1 + len(glob.glob(str(work / "r3b*")))
        k, names, groups = lay_out(work, by_gene, 3, len(key), "J", first=first,
                                   read_only=set(split))
        key.update(k)
        (work / "private" / "key.json").write_text(json.dumps(key))
        gpath = work / "private" / "groups.json"
        gpath.write_text(json.dumps({**json.loads(gpath.read_text()), **groups}))
        for name in names:
            print(f"\n[{name}] " + PROMPT.format(work=work, batch=name))
        return

    if not a.write:
        return
    if unread or split:
        raise SystemExit("Not written: some blots are not read by two readers, or "
                         "are waiting for a third. Finish those first.")
    path = Path(a.write)
    doc = json.loads(path.read_text()) if path.exists() else {
        "application": "WB", "reads": {}}
    doc["rule"] = RULE
    doc.setdefault("genes", {})
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    kept = 0
    for ab_id, (lvl, levels) in sorted(settled.items()):
        reads = sorted(by_ab[ab_id], key=lambda r: r[0])
        # The sentence under the figure is from a reader whose observations
        # give the result — never from one the majority overruled.
        chosen = next((obs for _, obs in reads if rule.level(obs) == lvl), reads[0][1])
        before = doc["reads"].get(str(ab_id)) or {}
        same = bool(before) and before.get("level") == lvl
        kept += same
        doc["reads"][str(ab_id)] = {
            **figures[str(ab_id)],
            "level": lvl,
            "levels": levels,
            "seen": rule.seen(chosen) if lvl else "",
            "seen_by_each": [rule.seen(obs) for _, obs in reads],
            "why": [str(obs.get("why") or "") for _, obs in reads],
            "control": chosen.get("control") or "",
            "unsure": sum(1 for _, obs in reads if obs.get("conf") == "low"),
            # Read beside the gene's other blots, or on its own.
            "context": "gene" if whole_genes else "alone",
            "read_at": before.get("read_at") if same else now,
            "brief": BRIEF_VERSION if whole_genes else 3,
        }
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
    path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(f"{len(settled)} blot(s) written to {path} ({len(doc['reads'])} in the "
          f"file); {kept} read the same as before and keep their date.")


if __name__ == "__main__":
    main()
