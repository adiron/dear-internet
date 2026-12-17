#!/usr/bin/env python3
"""
Accented capitals must space and kern exactly like their base letter.

For every capital with an accent (Á, Ğ, Ș...) this shapes it next to every
plain capital and lowercase letter and compares the advances with the same
string using the base letter. Words are wrapped in spaces so the positional
forms (C.fina and friends) come out the same way they do in real text.

    python3 tests/test_capitals.py fonts/ttf/DearInternet-Regular.ttf
"""

import string
import sys
import unicodedata

import uharfbuzz as hb

# ponytail: Ľ kerns differently from L on purpose until reviewed; drop it from
# here once its caron is settled.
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
    caps, lower = string.ascii_uppercase, string.ascii_lowercase
    failures = []
    for acc, base in pairs:
        contexts = [("", "")]
        contexts += [(x, "") for x in caps]          # X before the capital
        contexts += [("", x) for x in caps + lower]  # capital before X
        for left, right in contexts:
            want = advances(font, left + base + right)
            got = advances(font, left + acc + right)
            if got != want:
                failures.append("%s%s%s spaces %s, %s%s%s spaces %s" % (
                    left, acc, right, got, left, base, right, want))
    return len(pairs), failures


if __name__ == "__main__":
    count, failures = check(sys.argv[1] if len(sys.argv) > 1
                            else "fonts/ttf/DearInternet-Regular.ttf")
    for f in failures:
        print(f)
    print("%d accented capitals, %d mismatches" % (count, len(failures)))
    sys.exit(1 if failures else 0)
