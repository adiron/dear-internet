#!/usr/bin/env python3
"""
Capital spacing checks.

1. Accented capitals must space and kern exactly like their base letter.

For every capital with an accent (Á, Ğ, Ș...) this shapes it next to every
plain capital and compares the advances with the same
string using the base letter. Words are wrapped in spaces so the positional
forms (C.fina and friends) come out the same way they do in real text.

2. A capital and a lowercase letter next to each other keep exactly 100 units
   between their ink, accents included and diagonals counted, both ways round ("Vo", "Von",
   "netHand"). Connecting capitals join the next letter, so they don't count.
   scripts/kern_capitals.py measures this and can rewrite the kerning to fix it.

    python3 tests/test_capitals.py fonts/ttf/DearInternet-Regular.ttf
"""

import string
import sys
import unicodedata

import os

import uharfbuzz as hb

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import kern_capitals  # noqa: E402

# ponytail: Ľ kerns differently from L on purpose until reviewed; drop it from
# here once its caron is settled. The gap check below still covers it.
SKIP = {"Ľ"}


def accented_capitals(font):
    """(accented, base) pairs for every encoded capital that decomposes to A-Z."""
    cmap = font.face.unicodes
    pairs = []
    for cp in sorted(cmap):
        ch = chr(cp)
        if not ch.isupper() or ch in string.ascii_uppercase or ch in SKIP:
            continue
        base = unicodedata.normalize("NFD", ch)[0]
        if base in string.ascii_uppercase:
            pairs.append((ch, base))
    return pairs


def advances(font, text):
    buf = hb.Buffer()
    buf.add_str(" %s " % text)
    buf.guess_segment_properties()
    hb.shape(font, buf)
    return [p.x_advance for p in buf.glyph_positions]


def check(path):
    font = hb.Font(hb.Face(open(path, "rb").read()))
    pairs = accented_capitals(font)
    assert pairs, "no accented capitals found in %s" % path
    caps = string.ascii_uppercase
    failures = []
    for acc, base in pairs:
        contexts = [("", "")]
        contexts += [(x, "") for x in caps]          # X before the capital
        contexts += [("", x) for x in caps]          # capital before X
        # Next to lowercase the gap check below rules: Ţ's cedilla needs more
        # room than T before g.
        for left, right in contexts:
            want = advances(font, left + base + right)
            got = advances(font, left + acc + right)
            if got != want:
                failures.append("%s%s%s spaces %s, %s%s%s spaces %s" % (
                    left, acc, right, got, left, base, right, want))
    return len(pairs), failures


def check_gaps(path):
    found = kern_capitals.pairs(kern_capitals.Renderer(path))
    bad = {k: v for k, v in found.items() if v[0] != 1}
    return len(found), ["%s: %s %s, gap %d" % (text, a, b, g * 100)
                        for (a, b), (g, _, text) in sorted(bad.items())]


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "fonts/ttf/DearInternet-Regular.ttf"
    count, failures = check(path)
    for f in failures:
        print(f)
    print("%d accented capitals, %d mismatches" % (count, len(failures)))
    pairs, gaps = check_gaps(path)
    for f in gaps:
        print(f)
    print("%d capital/lowercase pairs, %d not 100 apart" % (pairs, len(gaps)))
    sys.exit(1 if failures or gaps else 0)
