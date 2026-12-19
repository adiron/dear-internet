#!/usr/bin/env python3
"""
Keep 100 units of air between capitals and lowercase.

pairs() shapes every capital/lowercase meeting the way it shows up in text:

  - a capital that doesn't connect, before a lowercase .init or .isol ("Von", "Vo")
  - a lowercase .fina or .isol before any capital ("netHand", "a H")

and measures the closest gap between their ink in pixels, row by row, accents
included. tests/test_capitals.py checks that every gap is 1 pixel (100 units).

Run as a script, it rewrites the capital/lowercase kerning in the source so
that every gap is 100, measured from a fresh build:

    python3 scripts/kern_capitals.py fonts/ttf/DialupScript-Regular.ttf sources/DialupScript.glyphs

Only capital/lowercase pairs change. Capitals get a right group per letter,
lowercase forms get groups by the kerning they need, accented forms share
their base letter's group, and anything that differs from its group (an
accent that bumps into a capital) becomes a pair exception. Connecting
capitals join the next letter, so they never come up.
"""

import collections
import os
import sys
import unicodedata

import uharfbuzz as hb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from render_tests import GRID, Renderer  # noqa: E402

AFTER_CAP = (".init", ".isol")
BEFORE_CAP = (".fina", ".isol")


def letters(r):
    caps, lower = [], []
    for cp in sorted(r.hbfont.face.unicodes):
        ch = chr(cp)
        if "LATIN" not in unicodedata.name(ch, "") or cp >= 0xFB00:
            continue
        cat = unicodedata.category(ch)
        if cat == "Lu":
            caps.append(ch)
        elif cat == "Ll":
            lower.append(ch)
    return caps, lower


def shape(r, text):
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(r.hbfont, buf)
    out, x = [], 0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        kern = pos.x_advance - r.hbfont.get_glyph_h_advance(info.codepoint)
        out.append((r.hbfont.glyph_to_string(info.codepoint), x + pos.x_offset, pos.y_offset, kern))
        x += pos.x_advance
    return out


def gap(r, a, b):
    """Closest gap in pixels between placed glyphs a and b.

    Pixels count as neighbours on the same row and on the rows just above
    and below, so an o tucked under P's bowl is as close as the bowl, not
    the stem. A gap of 1 means no pixels touch, even diagonally.
    """
    def cells(p):
        name, x, y, _ = p
        return {(cx + x // GRID, cy + y // GRID) for cx, cy in r.pixels(name)}
    A, B = cells(a), cells(b)
    right = {}
    for x, y in A:
        for row in (y - 1, y, y + 1):
            right[row] = max(right.get(row, x), x)
    gaps = [x - right[y] - 1 for x, y in B if y in right]
    return min(gaps) if gaps else None


def pairs(r):
    """{(left glyph, right glyph): (gap in pixels, current kern, sample text)}"""
    caps, lower = letters(r)
    found = {}

    def take(text, i, ok):
        placed = shape(r, text)
        a, b = placed[i], placed[i + 1]
        if ok(a[0], b[0]) and (a[0], b[0]) not in found:
            g = gap(r, a, b)
            if g is not None:
                found[(a[0], b[0])] = (g, a[3], text.strip())

    for c in caps:
        for l in lower:
            take(" %s%s " % (c, l), 1, lambda a, b: b.endswith(AFTER_CAP))
            take(" %s%sn " % (c, l), 1, lambda a, b: b.endswith(AFTER_CAP))
            take(" n%s%s " % (l, c), 2, lambda a, b: a.endswith(BEFORE_CAP))
            take(" %s%s " % (l, c), 1, lambda a, b: a.endswith(BEFORE_CAP))
    return found


# --- Rewriting the source -------------------------------------------------

def main(ttf, source):
    import glyphsLib

    r = Renderer(ttf)
    found = pairs(r)
    target = {k: kern + (1 - g) * GRID for k, (g, kern, _) in found.items()}

    font = glyphsLib.GSFont(source)
    glyphs = {g.name: g for g in font.glyphs}
    cmap = {}
    for g in font.glyphs:
        for u in (g.unicodes or []):
            cmap[int(u, 16)] = g.name
    rcmap = {name: chr(cp) for cp, name in cmap.items()}
    names = set(glyphs)

    # The build uses production names (uni0136.fina); the source doesn't.
    built = {r.hbfont.glyph_to_string(r.hbfont.get_nominal_glyph(cp)): cp
             for cp in r.hbfont.face.unicodes}

    def source_name(name):
        if name in names:
            return name
        stem, dot, suffix = name.partition(".")
        src = cmap.get(built.get(stem))
        if src and src + dot + suffix in names:
            return src + dot + suffix
        raise SystemExit("can't find %s in the source" % name)

    target = {(source_name(a), source_name(b)): v for (a, b), v in target.items()}

    def base(name):
        stem, dot, suffix = name.partition(".")
        ch = rcmap.get(stem)
        if ch is None:
            return name
        b = cmap.get(ord(unicodedata.normalize("NFD", ch)[0]))
        cand = b + dot + suffix if b else name
        return cand if cand in names else name

    caps_left = {a for a, b in target if b.endswith(AFTER_CAP)}    # capital, then lowercase
    lower_left = {a for a, b in target if a.endswith(BEFORE_CAP)}  # lowercase, then capital
    lower_right = {b for a, b in target if b.endswith(AFTER_CAP)}
    caps_right = {b for a, b in target if a.endswith(BEFORE_CAP)}

    # Old capital/lowercase kerning goes; everything else stays.
    def members(key, side):
        if key.startswith("@MMK_"):
            grp = key[7:]
            attr = "rightKerningGroup" if side == "L" else "leftKerningGroup"
            return {n for n, g in glyphs.items() if getattr(g, attr) == grp}
        return {key}

    master = font.masters[0].id
    kerning = font.kerning[master]
    removed = []
    for lk in list(kerning):
        lm = members(lk, "L")
        for rk in list(kerning[lk]):
            rm = members(rk, "R")
            if (lm & caps_left and rm & lower_right) or (lm & lower_left and rm & caps_right):
                removed.append((lk, rk, kerning[lk].pop(rk)))
        if not kerning[lk]:
            del kerning[lk]

    # Groups that point at forms we regroup below would dangle: pin their
    # remaining pairs to the glyphs they meant.
    regroup_left = lower_right
    for lk in list(kerning):
        for rk in list(kerning[lk]):
            if rk.startswith("@MMK_R_"):
                rm = members(rk, "R")
                if rm & regroup_left and not (rm - regroup_left):
                    v = kerning[lk].pop(rk)
                    for n in sorted(rm):
                        kerning[lk].setdefault(n, v)

    # Capitals: a right group per base letter, unless the base has one.
    for n in sorted(caps_left):
        g = glyphs[n]
        if not g.rightKerningGroup:
            b = glyphs[base(n)]
            if not b.rightKerningGroup:
                b.rightKerningGroup = "capital-" + b.name
            g.rightKerningGroup = b.rightKerningGroup
    for n in sorted(caps_right):
        g = glyphs[n]
        if not g.leftKerningGroup:
            b = glyphs[base(n)]
            if not b.leftKerningGroup:
                b.leftKerningGroup = "capital-" + b.name
            g.leftKerningGroup = b.leftKerningGroup

    # Lowercase: forms that need the same kerning against every capital
    # share a group, named after its simplest member. Capital groups stay as
    # they are; capital-to-capital kerning depends on them.
    def cluster(side_glyphs, vec, attr):
        by_vec = collections.defaultdict(list)
        for n in side_glyphs:
            by_vec[vec(n)].append(n)
        for ms in by_vec.values():
            name = "lc-" + min(ms, key=lambda m: (base(m) != m, len(m), m))
            for m in ms:
                setattr(glyphs[m], attr, name)

    cl, cr = sorted(caps_left), sorted(caps_right)
    cluster(lower_right, lambda n: tuple(target.get((c, n)) for c in cl), "leftKerningGroup")
    cluster(lower_left, lambda n: tuple(target.get((n, c)) for c in cr), "rightKerningGroup")

    # A capital group's base letter sets the group pair; capitals that need
    # something else (Ţ's cedilla) get an exception against the lowercase group.
    added = exceptions = 0

    def write(caps, lower, cap_attr, lc_attr, pair):
        nonlocal added, exceptions
        groups = collections.defaultdict(list)
        for c in caps:
            groups[getattr(glyphs[c], cap_attr)].append(c)
        lc_groups = collections.defaultdict(list)
        for l in lower:
            lc_groups[getattr(glyphs[l], lc_attr)].append(l)
        for cg, cms in groups.items():
            rep = min(cms, key=lambda m: (base(m) != m, m))
            for lg, lms in lc_groups.items():
                vals = {c: target.get(pair(c, lms[0])) for c in cms}
                common = vals[rep]
                if common is None:
                    continue
                if common:
                    k = pair("@MMK_%s_%s" % ("L" if cap_attr == "rightKerningGroup" else "R", cg),
                             "@MMK_%s_%s" % ("R" if cap_attr == "rightKerningGroup" else "L", lg))
                    kerning.setdefault(k[0], {})[k[1]] = common
                    added += 1
                for c, v in vals.items():
                    if v is not None and v != common:
                        k = pair(c, "@MMK_%s_%s" % ("R" if cap_attr == "rightKerningGroup" else "L", lg))
                        kerning.setdefault(k[0], {})[k[1]] = v
                        exceptions += 1

    write(cl, lower_right, "rightKerningGroup", "leftKerningGroup", lambda c, l: (c, l))
    write(cr, lower_left, "leftKerningGroup", "rightKerningGroup", lambda c, l: (l, c))

    font.save(source)
    print("removed %d old pairs, wrote %d group pairs and %d exceptions" % (len(removed), added, exceptions))


if __name__ == "__main__":
    main(*sys.argv[1:3])
