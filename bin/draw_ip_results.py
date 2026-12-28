"""Name the three immunoprecipitation results on the Using the Data picture.

core/static/core/Edu-table.png is adapted from Table 3 of the YCharOS reports
(Ayoubi et al., eLife 2023). Its immunoprecipitation panel was headed
"Successful antibody / Successful antibody / Unsuccessful antibody"; the site
prints Supportive / Limited support / Not supportive, and words them as the
target enriched, captured, or not captured (owner, 13 and 28 Dec 2026;
core/recommendations.py::IP_RESULT_MEANINGS). This rewrites the three headings
and the three captions, and draws the Limited support blot's IP band thinner
than its starting material (it was drawn equal, which is Supportive), by
copying the thin band already drawn in the first blot. Running it again
draws the same picture.
Run: python3 bin/draw_ip_results.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PATH = Path(__file__).resolve().parent.parent / "core/static/core/Edu-table.png"
# Liberation Sans, squeezed to the width of the condensed face the picture is
# lettered in (measured off the western blot column beside it).
FONT = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
SIZE, SQUEEZE, PITCH = 66, 0.82, 78
BLACK = (26, 21, 22)
PANEL = (1512, 3250)                    # inside the panel's two dividers
HEADINGS = (232, 478)                   # under the blue bar, above SM UB IP
CAPTIONS = (1308, 1660)                 # under the gels, above the border
COLUMNS = (
    (1844, "Supportive", "Target protein\nenriched"),
    (2420, "Limited support", "Target protein\ncaptured"),
    (2990, "Not supportive", "Target protein\nnot captured"),
)

source = Image.open(PATH)               # a palette image; keep its palette
im = source.convert("RGB")
draw = ImageDraw.Draw(im)
font = ImageFont.truetype(FONT, SIZE)


def line(cx, top, words):
    """One line, centred on cx, its capitals' top edge at `top`."""
    left, _, right, _ = font.getbbox(words)
    width, height = right - left + 8, SIZE + 24
    layer = Image.new("L", (width, height), 0)
    # anchor "ls": the baseline sits one cap-height below `top`.
    cap = font.getbbox("T", anchor="ls")
    ImageDraw.Draw(layer).text((4 - left, -cap[1] + 2), words, font=font,
                               fill=255, anchor="ls")
    layer = layer.resize((round(width * SQUEEZE), height), Image.LANCZOS)
    im.paste(BLACK, (round(cx - layer.width / 2), top - 2), layer)


for band in (HEADINGS, CAPTIONS):
    draw.rectangle([PANEL[0], band[0], PANEL[1], band[1]], fill="white")
for cx, heading, caption in COLUMNS:
    line(cx, 347, heading)
    for i, words in enumerate(caption.split("\n")):
        line(cx, 1333 + i * PITCH, words)

# Only the two bands go back, on the picture's own palette, so no pixel
# outside them moves.
for band in (HEADINGS, CAPTIONS):
    box = (PANEL[0], band[0], PANEL[1] + 1, band[1] + 1)
    source.paste(im.crop(box).quantize(palette=source,
                                       dither=Image.Dither.NONE), box)
THIN, WEAKER = (1808, 706, 1888, 736), (2483, 706)
source.paste(source.crop(THIN), WEAKER)
source.save(PATH, optimize=True)
print("wrote", PATH)
