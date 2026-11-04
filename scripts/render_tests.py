#!/usr/bin/env python3
"""
Render the test strings in tests/strings.txt with a built font.

Each section of the strings file becomes a PNG and a .txt in the output
directory. The .txt lists every test string followed by the glyphs HarfBuzz
picked for it, so shaping changes show up in a plain diff. coverage.txt lists
the glyphs no test string reached.

Strings file format:

    # comment
    ## Section title
    @lang nl              optional, sets the language for the section
    @features +dlig -calt optional, turns features on or off
    a test string
    another test string

    python3 scripts/render_tests.py fonts/ttf/DearInternet-Regular.ttf tests/strings.txt tests/renders
"""

import argparse
import os
import re

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.pointInsidePen import PointInsidePen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

GRID = 100            # font units per pixel
PX = 4                # image pixels per font pixel
TOP, BOTTOM = 1200, -400
PAD = 16
GAP = 12              # space between lines
INK = (5, 11, 36)
BASELINE = (230, 231, 233)
LABEL = (130, 133, 146)
IGNORE = {".notdef"}  # never expected to show up in text


def parse(path):
    sections = []
    for raw in open(path, encoding="utf-8"):
        line = raw.rstrip("\n")
        if line.startswith("## "):
            sections.append({"title": line[3:].strip(), "lang": None,
                             "features": {}, "lines": []})
        elif not line.strip() or line.startswith("#"):
            continue
        elif not sections:
            raise SystemExit("%s: text before the first '## ' section" % path)
        elif line.startswith("@lang "):
            sections[-1]["lang"] = line.split(None, 1)[1].strip()
        elif line.startswith("@features "):
            for tok in line.split()[1:]:
                sections[-1]["features"][tok[1:]] = tok[0] == "+"
        else:
            sections[-1]["lines"].append(line)
    return sections


class Renderer:
    def __init__(self, path):
        self.hbfont = hb.Font(hb.Face(open(path, "rb").read()))
        self.glyphs = TTFont(path).getGlyphSet()
        self.cache = {}

    def shape(self, text, lang, features):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        if lang:
            buf.language = lang
        hb.shape(self.hbfont, buf, features)
        placed, x = [], 0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            name = self.hbfont.glyph_to_string(info.codepoint)
            placed.append((name, x + pos.x_offset, pos.y_offset))
            x += pos.x_advance
        return placed, x

    def pixels(self, name):
        """The glyph's pixels as (column, row) cells, sampled on the grid."""
        if name not in self.cache:
            pen = BoundsPen(self.glyphs)
            self.glyphs[name].draw(pen)
            cells = []
            if pen.bounds:
                x0, y0, x1, y1 = (int(v // GRID) for v in pen.bounds)
                for cx in range(x0, x1 + 1):
                    for cy in range(y0, y1 + 1):
                        inside = PointInsidePen(self.glyphs, ((cx + .5) * GRID, (cy + .5) * GRID))
                        self.glyphs[name].draw(inside)
                        if inside.getResult():
                            cells.append((cx, cy))
            self.cache[name] = cells
        return self.cache[name]


def render_section(r, section, png):
    shaped = [r.shape(t, section["lang"], section["features"]) for t in section["lines"]]
    rows = (TOP - BOTTOM) // GRID
    line_h = rows * PX + GAP
    width = max([w for _, w in shaped] + [GRID]) // GRID * PX + 2 * PAD + 24
    img = Image.new("RGB", (width, len(shaped) * line_h + 2 * PAD), "white")
    draw = ImageDraw.Draw(img)
    for i, (placed, w) in enumerate(shaped):
        top = PAD + i * line_h
        left = PAD + 24
        base = top + TOP // GRID * PX
        draw.text((PAD, base - 10), str(i + 1), fill=LABEL)
        draw.line([(left, base), (left + w // GRID * PX, base)], fill=BASELINE)
        for name, ox, oy in placed:
            for cx, cy in r.pixels(name):
                x = left + (cx + ox // GRID) * PX
                y = base - (cy + 1 + oy // GRID) * PX
                draw.rectangle([x, y, x + PX - 1, y + PX - 1], fill=INK)
    img.save(png)
    return shaped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("font")
    ap.add_argument("strings")
    ap.add_argument("outdir")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    for old in os.listdir(args.outdir):
        if old.endswith((".png", ".txt")):
            os.remove(os.path.join(args.outdir, old))

    r = Renderer(args.font)
    seen = set()
    for n, section in enumerate(parse(args.strings), 1):
        slug = "%02d-%s" % (n, re.sub(r"[^a-z0-9]+", "-", section["title"].lower()).strip("-"))
        shaped = render_section(r, section, os.path.join(args.outdir, slug + ".png"))
        with open(os.path.join(args.outdir, slug + ".txt"), "w", encoding="utf-8") as out:
            out.write("# %s\n" % section["title"])
            if section["lang"]:
                out.write("# lang: %s\n" % section["lang"])
            if section["features"]:
                out.write("# features: %s\n" % " ".join(
                    ("+" if on else "-") + tag for tag, on in section["features"].items()))
            for i, (text, (placed, _)) in enumerate(zip(section["lines"], shaped), 1):
                names = [p[0] for p in placed]
                seen.update(names)
                if ".notdef" in names:
                    print("missing characters: %s line %d: %s" % (slug, i, text))
                out.write("\n%d: %s\n   %s\n" % (i, text, " ".join(names)))

    font = TTFont(args.font)
    order = [g for g in font.getGlyphOrder() if g not in IGNORE]
    # Glyphs that only live inside other glyphs (caroncomb.alt in ď) never
    # come out of shaping, so they count as reached when a user is reached.
    inside = {}
    if "glyf" in font:
        for g in order:
            if g in seen and font["glyf"][g].isComposite():
                for c in font["glyf"][g].components:
                    inside.setdefault(c.glyphName, g)
    via = {g: inside[g] for g in order if g not in seen and g in inside}
    missed = [g for g in order if g not in seen and g not in via]
    hit = len(order) - len(missed)
    summary = "%d of %d glyphs reached (%.1f%%)" % (hit, len(order), 100.0 * hit / len(order))
    with open(os.path.join(args.outdir, "coverage.txt"), "w", encoding="utf-8") as out:
        out.write(summary + "\n")
        if via:
            out.write("\nOnly reached as a component of another glyph:\n")
            out.write("".join("  %s (in %s)\n" % kv for kv in sorted(via.items())))
        if missed:
            out.write("\nNot reached by any test string:\n")
            out.write("".join("  %s\n" % g for g in missed))
    print(summary)
    if missed:
        print("not reached:", " ".join(missed))


if __name__ == "__main__":
    main()
