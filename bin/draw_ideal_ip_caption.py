"""Re-letter the caption under the gene page's example IP figure.

core/static/core/Ideal-IP.png is the drawn "ideal" immunoprecipitation shown
at the top of every gene page's IP column (`core/views.py::_EXAMPLE_IMAGE`).
Its caption read "Target protein captured in the IP"; an IP that only captures
its target is Limited support, and the figure shows an IP band stronger than
the starting material, which is Supportive. So the caption names enrichment,
and what decides it (owner, 13 and 28 Dec 2026).
This rewrites the caption band only and leaves the drawn lanes alone. Running
it again draws the same picture.
Run: python3 bin/draw_ideal_ip_caption.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PATH = Path(__file__).resolve().parent.parent / "core/static/core/Ideal-IP.png"
# Liberation Sans, squeezed to the condensed face the picture is lettered in
# (the same squeeze `draw_ip_results.py` measured on the Using the Data table).
FONT = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
SIZE, SQUEEZE, PITCH = 23, 0.82, 26
BLACK = (26, 21, 22)
BAND = (414, 500)            # under the blot box, to the foot of the picture
CENTRE = 252                 # the blot box's centre line (verticals at 187, 318)
LINES = ("Target protein enriched:",
         "IP band at least as strong",
         "as the starting material")

im = Image.open(PATH).convert("RGBA")
draw = ImageDraw.Draw(im)
font = ImageFont.truetype(FONT, SIZE)
draw.rectangle([0, BAND[0], im.width - 1, BAND[1] - 1], fill=(255, 255, 255, 255))


def line(cx, top, words):
    """One line, centred on cx, its capitals' top edge at `top`."""
    left, _, right, _ = font.getbbox(words)
    width, height = right - left + 8, SIZE + 12
    layer = Image.new("L", (width, height), 0)
    cap = font.getbbox("T", anchor="ls")
    ImageDraw.Draw(layer).text((4 - left, -cap[1] + 2), words, font=font,
                               fill=255, anchor="ls")
    layer = layer.resize((round(width * SQUEEZE), height), Image.LANCZOS)
    im.paste(BLACK + (255,), (round(cx - layer.width / 2), top - 2), layer)


for i, words in enumerate(LINES):
    line(CENTRE, BAND[0] + 6 + i * PITCH, words)
im.save(PATH, optimize=True)
print("wrote", PATH)
