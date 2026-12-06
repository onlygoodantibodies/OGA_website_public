"""Before re-sending articles that already carry marks: does the new build keep
every mark the live one has?

    python -I bin/europepmc/compare_live.py NEW_ROWS.json LIVE_ROWS.json

LIVE_ROWS is the same articles built on the code that made the live upload (a
worktree of origin/beta, its own copy of the cache). An upload replaces each
article it carries whole, so a live mark the new build lacks is a mark taken
down. A mark whose sentence and link are unchanged but whose chunk number moved
(a new mark now comes before it in its sentence) is the same mark."""
import json, sys

def load(f):
    return {(r["src"], r["id"]): r["anns"] for r in json.load(open(f))}

new, live = load(sys.argv[1]), load(sys.argv[2])
same = lambda x: (x["position"].split(".")[0], x["prefix"], x["exact"], x["postfix"], x["tags"][0]["uri"])
lost, moved = [], 0
for k, anns in live.items():
    have = {same(x) for x in new.get(k, [])}
    exact = {(x["position"], x["exact"], x["tags"][0]["uri"]) for x in new.get(k, [])}
    for x in anns:
        if same(x) not in have:
            lost.append((k, x["position"], x["exact"]))
        elif (x["position"], x["exact"], x["tags"][0]["uri"]) not in exact:
            moved += 1
total = sum(map(len, live.values()))
print(f"live marks {total}: kept {total - len(lost)} ({moved} renumbered within their sentence), lost {len(lost)}")
for item in lost[:20]:
    print("  LOST", item)
sys.exit(1 if lost else 0)
