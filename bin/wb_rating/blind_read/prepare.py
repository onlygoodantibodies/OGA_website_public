"""Lay out blind-read batches for two readers, a gene at a time.

    python3 bin/wb_rating/blind_read/prepare.py --genes CTSB,ATXN2 --out /path/to/work

For each published western blot of the genes named (or ``--all``): download
the figure, white out the catalogue number printed on it, and give it a random
code. **A gene is read whole** (owner, 5 Dec 2026): each reader is shown every
blot of the gene side by side on overview sheets before reading any one of
them, because that is how a person finds where the target runs — the
antibodies that work show it. A batch holds whole genes, up to twelve blots; a
gene with more is split across batches that each carry all its sheets. Reader
2 gets different codes in a different order. The key from code to antibody
stays in ``<out>/private/``, which no reader is pointed at.

Readers are fresh agents with nothing but ``BRIEF.md``, ``anchors/`` and their
batch directory; the prompt for each is printed at the end. Then
``collect.py``.

Needs Pillow, pytesseract and the tesseract binary (the cropper's own
dependency); figures come from ``bin/wb_rating/data/figures.json`` unless
``--figures`` names another snapshot.
"""
import argparse
import difflib
import json
import random
import re
import shutil
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BATCH = 12
PROMPT = (
    "You are a blind reader of western blot images. Read the brief at "
    "{work}/BRIEF.md and follow it exactly. The example images are in "
    "{work}/anchors/ . Your batch directory is {work}/{batch}/ . Open only the "
    "brief, the anchor images, and the files in your batch directory: read no "
    "other file or directory anywhere, and do not search the filesystem or the "
    "web. Look at the overview sheets of a group first, then at each image "
    "you are to read individually, with the Read tool. Write "
    "answers.json in your batch directory as the brief specifies, then reply "
    "with one line giving the counts of S, SO, L and N.")

#: What a lane is headed, as OCR reads it — used only to find the label row.
LANE_WORDS = {"wt", "ko", "kd", "ctrl", "control", "parental", "koa", "kob"}

_norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())


def mask(src, dst, catalogue):
    """Copy ``src`` to ``dst`` with the catalogue number whited out.

    Canvas labels only — the legend the cropper drew — found by OCR and
    matched loosely, since tesseract misreads a character or two. Returns the
    words it covered, so a figure where nothing was found can be looked at.
    """
    import pytesseract
    from PIL import Image, ImageDraw
    im = Image.open(src).convert("RGB")
    cat = _norm(catalogue)
    w, h = im.size
    big = im.resize((w * 3, h * 3), Image.LANCZOS)
    hits, lanes = [], []
    for psm in (11, 6):
        o = pytesseract.image_to_data(big, config=f"--psm {psm}",
                                      output_type=pytesseract.Output.DICT)
        for i, text in enumerate(o["text"]):
            n = _norm(text)
            if n in LANE_WORDS:
                lanes.append(o["top"][i] // 3)
            if len(n) < 3:
                continue
            close = difflib.SequenceMatcher(None, n, cat).ratio() >= 0.6
            part = (n in cat and len(n) >= 4) or (cat in n)
            if close or part:
                hits.append((o["left"][i] // 3 - 3, o["top"][i] // 3 - 3,
                             (o["left"][i] + o["width"][i]) // 3 + 4,
                             (o["top"][i] + o["height"][i]) // 3 + 4, text))
    draw = ImageDraw.Draw(im)
    for x0, y0, x1, y1, _ in hits:
        draw.rectangle([x0, y0, x1, y1], fill="white")
    # A label printed at an angle (GRN A12440, beside lane labels turned on
    # their side) reads as nothing upright. Only where nothing was found: turn
    # the figure and read again, and cover the box where it sits.
    if not hits:
        found = {}
        for angle in (45, 315, 90, 270):
            turned = big.rotate(angle, expand=True, fillcolor="white")
            o = pytesseract.image_to_data(turned, config="--psm 11",
                                          output_type=pytesseract.Output.DICT)
            for i, text in enumerate(o["text"]):
                n = _norm(text)
                if len(n) < 3:
                    continue
                close = difflib.SequenceMatcher(None, n, cat).ratio() >= 0.6
                if not (close or (n in cat and len(n) >= 4) or cat in n):
                    continue
                box = (o["left"][i] - 6, o["top"][i] - 6,
                       o["left"][i] + o["width"][i] + 6,
                       o["top"][i] + o["height"][i] + 6)
                found.setdefault(angle, []).append((box, turned.size, text))
        # Read at the wrong angle, a slanted word's box is a square that
        # takes the lane labels with it. The angle it is written at gives
        # the smallest box: cover at that one only.
        if found:
            area = lambda b: (b[2] - b[0]) * (b[3] - b[1])
            angle = min(found, key=lambda a: min(area(b) for b, _, _ in found[a]))
            for box, size, text in found[angle]:
                draw.polygon(_unturned(box, angle, size, big.size, 3),
                             fill="white")
                hits.append((0, 0, 0, 0, f"{text} (turned {angle})"))
    # A label the crop cut through is half a line of text, which OCR cannot
    # read and a person still can (every CTSB figure, 4 Dec 2026). Whatever is
    # printed above the lane labels is canvas, never blot, so cover all of it.
    grey = im.convert("L")
    if lanes:
        top = min(lanes) - 4
        if top > 0 and min(grey.crop((0, 0, w, top)).getdata()) < 128:
            draw.rectangle([0, 0, w, top], fill="white")
            hits.append((0, 0, w, top, "(text above the lane labels)"))
    # Where the lane labels were not read either, the cut label is still
    # there. It is the first band of ink from the top and it is shallow: half
    # a line of text, with the lane labels and then the blot under it. A deep
    # first band is left alone (lane labels written on their side, C9orf72),
    # and so is a first band with only the blot under it (the lane labels).
    grey = im.convert("L")
    rows = [min(grey.crop((0, y, w, y + 1)).getdata()) < 128
            for y in range(min(h, 220))]
    runs, start = [], None
    for y, ink in enumerate(rows + [False]):
        if ink and start is None:
            start = y
        elif not ink and start is not None:
            runs.append((start, y - 1))
            start = None
    if len(runs) >= 3:
        (a0, a1), (b0, b1) = runs[0], runs[1]
        if a1 - a0 + 1 <= CUT_LABEL and a1 - a0 < b1 - b0 and b0 - a1 >= 8:
            draw.rectangle([0, 0, w, a1 + 2], fill="white")
            hits.append((0, 0, w, a1 + 2, "(a label cut by the crop)"))
    im.save(dst)
    return [t for *_, t in hits]


#: The deepest first band of ink taken for a label the crop cut through, in
#: pixels: half a line of the cropper's label text.
CUT_LABEL = 14


def _unturned(box, angle, turned_size, size, scale):
    """The corners of ``box`` (in a figure turned by ``angle`` with
    ``Image.rotate(expand=True)``) in the figure as it was, shrunk by
    ``scale``."""
    import math
    t = math.radians(angle)
    cx, cy = turned_size[0] / 2, turned_size[1] / 2
    ox, oy = size[0] / 2, size[1] / 2
    x0, y0, x1, y1 = box
    out = []
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        dx, dy = x - cx, y - cy
        out.append(((ox + math.cos(t) * dx - math.sin(t) * dy) / scale,
                    (oy + math.sin(t) * dx + math.cos(t) * dy) / scale))
    return out


SHEET = 8          # blots on one overview sheet: enough to compare, still legible


def _trimmed(path, height):
    """A masked figure with its white margins cut, scaled to ``height``."""
    from PIL import Image, ImageChops
    im = Image.open(path).convert("RGB")
    box = ImageChops.difference(im, Image.new("RGB", im.size, "white")).getbbox()
    if box:
        im = im.crop(box)
    return im.resize((max(1, round(im.width * height / im.height)), height),
                     Image.LANCZOS)


def make_sheets(work, coded, dest, stem):
    """Overview sheets of one gene: every blot beside the others, under its
    code. ``coded`` is ``[(code, antibody_id)]``. Returns the file names."""
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    names = []
    for n in range(0, len(coded), SHEET):
        part = coded[n:n + SHEET]
        tiles = [(code, _trimmed(work / "private" / "masked" / f"{ab_id}.png", 520))
                 for code, ab_id in part]
        gap, cap = 28, 34
        sheet = Image.new("RGB", (sum(t.width for _, t in tiles) + gap * (len(tiles) + 1),
                                  520 + cap + gap), "white")
        draw, x = ImageDraw.Draw(sheet), gap
        for code, tile in tiles:
            draw.text((x, 6), code, fill="black", font=font)
            sheet.paste(tile, (x, cap))
            x += tile.width + gap
        name = f"{stem}_sheet{n // SHEET + 1}.png"
        sheet.save(dest / name)
        names.append(name)
    return names


def pack(by_gene, rnd):
    """Whole genes into batches of at most ``BATCH`` blots. A gene with more
    is split evenly into batches of its own. ``[[(gene, [ids]), …], …]``."""
    batches, small = [], []
    for gene in sorted(by_gene):
        ids = list(by_gene[gene])
        rnd.shuffle(ids)
        if len(ids) > BATCH:
            parts = -(-len(ids) // BATCH)
            size = -(-len(ids) // parts)
            batches += [[(gene, ids[n:n + size])] for n in range(0, len(ids), size)]
        else:
            small.append((gene, ids))
    small.sort(key=lambda g: -len(g[1]))
    bins = []
    for gene, ids in small:                 # first fit, largest first
        home = next((b for b in bins if sum(len(i) for _, i in b) + len(ids) <= BATCH), None)
        if home is None:
            bins.append(home := [])
        home.append((gene, ids))
    return batches + bins


def lay_out(work, by_gene, reader, seed, prefix, first=1, read_only=None):
    """File whole genes in batches for one reader.

    Returns ``(key, batches, groups)``: ``{code: id}`` for every blot shown,
    the batch names, and ``{batch: {letter: gene}}``. ``read_only`` narrows
    what is to be READ (a third reader's split blots); the sheets still show
    the whole gene.
    """
    rnd = random.Random(seed)
    every = [i for ids in by_gene.values() for i in ids]
    codes = iter(rnd.sample(range(1000, 10000), len(every)))
    code_of = {ab_id: f"{prefix}{next(codes)}" for ab_id in every}
    wanted = {g: [i for i in ids if read_only is None or i in read_only]
              for g, ids in by_gene.items()}
    wanted = {g: ids for g, ids in wanted.items() if ids}
    key, names, groups = {}, [], {}
    for n, batch in enumerate(pack(wanted, rnd)):
        name = f"r{reader}b{first + n}"
        d = work / name
        d.mkdir(parents=True, exist_ok=True)
        manifest, groups[name] = [], {}
        for g, (gene, ids) in enumerate(batch):
            letter = chr(ord("A") + g)
            shown = list(by_gene[gene])
            rnd.shuffle(shown)
            sheets = make_sheets(work, [(code_of[i], i) for i in shown], d,
                                 f"group{letter}")
            for ab_id in ids:
                shutil.copy(work / "private" / "masked" / f"{ab_id}.png",
                            d / f"{code_of[ab_id]}.png")
                key[code_of[ab_id]] = ab_id
            manifest.append({"group": letter, "overview_sheets": sheets,
                             "blots_of_this_gene": len(shown),
                             "read": sorted(code_of[i] for i in ids)})
            groups[name][letter] = gene
        (d / "manifest.json").write_text(json.dumps({"groups": manifest}, indent=1))
        names.append(name)
    return key, names, groups


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--genes", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--out", required=True)
    ap.add_argument("--figures", default=str(HERE.parent / "data" / "figures.json"))
    ap.add_argument("--seed", type=int, default=20261204)
    a = ap.parse_args()

    figures = json.loads(Path(a.figures).read_text())
    if isinstance(figures, dict):          # the snapshot wraps its list
        figures = figures["figures"]
    genes = {g.strip().upper() for g in a.genes.split(",") if g.strip()}
    if not genes and not a.all:
        ap.error("name --genes or pass --all")
    chosen = [f for f in figures if a.all or f["gene"].upper() in genes]
    missing = genes - {f["gene"].upper() for f in figures}
    if missing:
        print("No published western blot in the snapshot for:", ", ".join(sorted(missing)))
    if not chosen:
        raise SystemExit("Nothing to read.")

    work = Path(a.out).resolve()
    for sub in ("private/raw", "private/masked"):
        (work / sub).mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "BRIEF.md", work / "BRIEF.md")
    if not (work / "anchors").exists():
        shutil.copytree(HERE / "anchors", work / "anchors")

    unmasked, slanted = [], []
    for f in chosen:
        raw = work / "private" / "raw" / f"{f['id']}.png"
        if not raw.exists():
            req = urllib.request.Request(f["img"], headers={"User-Agent": "oga-wb-rating"})
            raw.write_bytes(urllib.request.urlopen(req, timeout=60).read())
        covered = mask(raw, work / "private" / "masked" / f"{f['id']}.png", f["cat"])
        if not covered:
            unmasked.append(f"{f['gene']} {f['cat']}")
        elif any("(turned" in c for c in covered):
            slanted.append(f"{f['gene']} {f['cat']}")

    by_gene = {}
    for f in chosen:
        by_gene.setdefault(f["gene"], []).append(f["id"])
    key, prompts, groups = {}, [], {}
    for reader, prefix in ((1, "G"), (2, "H")):
        k, batches, g = lay_out(work, by_gene, reader, a.seed + reader, prefix)
        key.update(k)
        groups.update(g)
        prompts += batches
    (work / "private" / "key.json").write_text(json.dumps(key))
    (work / "private" / "groups.json").write_text(json.dumps(groups))
    (work / "private" / "figures.json").write_text(json.dumps(
        {str(f["id"]): {"gene": f["gene"], "catalogue": f["cat"]} for f in chosen}))

    print(f"{len(chosen)} blot(s), {len(prompts)} batch(es) in {work}")
    if unmasked:
        print(f"No catalogue number found to cover on {len(unmasked)}: "
              + ", ".join(unmasked) + " — look at these before sending them.")
    if slanted:
        print(f"A label written at an angle was covered on {len(slanted)}: "
              + ", ".join(slanted) + " — check the lane labels beside it "
              "can still be read.")
    print("\nOne fresh agent per batch, with this prompt:\n")
    for b in prompts:
        print(f"[{b}] " + PROMPT.format(work=work, batch=b) + "\n")


if __name__ == "__main__":
    main()
