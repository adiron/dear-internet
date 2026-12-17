#!/usr/bin/env python3
"""
Set up Latin positional forms in a Glyphs 2 .glyphs file.

1. Creates or refreshes .init / .fina / .isol glyphs.
   Plain letters get the base as a single component. Accented letters get
   the proper recipe: aacute.init is a.init plus acutecomb, with the mark
   offset corrected for however far a.init was shifted.
2. Writes the OpenType feature code: a self-contained 'positional' prefix
   holding the glyph classes and both lookups, plus manual calt and rclt.
   Also refreshes the automatic init, medi, fina and isol features. They
   don't fire on their own for Latin, but they let users force a form.

The cmap glyph is treated as the MEDIAL form, so the lookups strip
connectors at word edges rather than adding them. Only the apostrophes get .medi glyphs.

SAFE TO RE-RUN. Any glyph you have actually drawn is left untouched: a glyph
is protected if it contains paths, or if it directly references a primitive
(a glyph made of paths, here `dot`). That covers decomposed placeholders too,
since decomposing leaves dot components behind. Only untouched placeholders
get refreshed.

    python3 scripts/make_positional.py sources/DearInternet.glyphs
    python3 scripts/make_positional.py sources/DearInternet.glyphs --dry-run
    python3 scripts/make_positional.py sources/DearInternet.glyphs -o out.glyphs --no-colour
"""

import argparse
import os
import re
import string
import sys
import unicodedata

SUFFIXES = ("init", "fina", "isol")
QUOTES = ("quotesingle", "quoteright")  # quoteright: smart-quoted apostrophe
LOWERCASE = list(string.ascii_lowercase) + list(QUOTES)
MARK_COLOUR = 6          # light blue; --no-colour to skip
PREFIX_NAME = "positional"
POSITIONAL_FEATURES = ("init", "medi", "fina", "isol")
EXIT_GROUP = "con-"   # right kern group prefix marking connecting capitals (con-cap, con-K)
GRID = 100               # pixel grid, for exit detection and shift search
MAX_SHIFT = 3            # search +/- this many grid units when matching shapes


# ---------------------------------------------------------------- plist utils

def scan(txt, start, opener, closer):
    """Index just past the closer matching the opener at `start`, ignoring
    anything inside quoted strings."""
    depth, i, inq = 0, start, False
    while i < len(txt):
        c = txt[i]
        if inq:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                inq = False
        elif c == '"':
            inq = True
        elif c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unbalanced %s%s from offset %d" % (opener, closer, start))


def find_array(txt, key, frm=0):
    """Locate a `key = ( ... );` array. Returns (start, content_start,
    content_end, end) or None."""
    m = re.compile(r"\n%s = \(" % re.escape(key)).search(txt, frm)
    if not m:
        return None
    op = txt.index("(", m.start())
    end = scan(txt, op, "(", ")")
    return m.start() + 1, op + 1, end - 1, end


def split_items(body):
    """Top-level `{...}` items of a plist array."""
    items, depth, start, i, inq = [], 0, None, 0, False
    while i < len(body):
        c = body[i]
        if inq:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                inq = False
        elif c == '"':
            inq = True
        elif c == "{":
            if depth == 0:
                start = i
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                items.append(body[start:i + 1])
        i += 1
    return items


def item_name(item):
    m = re.search(r"\nname = ([^;\n]+);", item)
    return m.group(1).strip().strip('"') if m else None


def quote_code(code):
    out = code.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\012")
    return '"%s"' % out


def unquote_code(s):
    s = s.strip()
    if s.startswith('"') and s.endswith('"'):
        s = s[1:-1]
    return s.replace("\\012", "\n").replace('\\"', '"').replace("\\\\", "\\")


# --------------------------------------------------------------- glyph parsing

def master_ids(txt):
    arr = find_array(txt, "fontMaster")
    if not arr:
        sys.exit("Could not find fontMaster block.")
    ids = re.findall(r'\bid = "([^"]+)"', txt[arr[1]:arr[2]])
    if not ids:
        sys.exit("Could not find any master ids.")
    return ids


def parse_layer(item):
    """{'width': float, 'paths': bool, 'components': [(name, dx, dy)]}"""
    w = re.search(r"\nwidth = ([-\d.]+);", item)
    comps = []
    arr = find_array(item, "components")
    if arr:
        cur = None
        for t in re.finditer(
                r'(?:^|\W)name = ([A-Za-z0-9_.]+);|transform = "\{([^}]*)\}";',
                item[arr[1]:arr[2]]):
            if t.group(1):
                cur = [t.group(1), 0.0, 0.0]
                comps.append(cur)
            elif cur:
                p = [float(x) for x in t.group(2).split(",")]
                cur[1], cur[2] = p[4], p[5]
    return {
        "width": float(w.group(1)) if w else 0.0,
        "paths": bool(re.search(r"\npaths = \(", item)),
        "components": [tuple(c) for c in comps],
    }


def parse_glyphs(txt, mids):
    arr = find_array(txt, "glyphs")
    if not arr:
        sys.exit("Could not find glyphs block.")
    items = split_items(txt[arr[1]:arr[2]])
    glyphs, order = {}, []
    for item in items:
        m = re.search(r"\nglyphname = ([^;\n]+);", item)
        if not m:
            continue
        name = m.group(1).strip().strip('"')
        layers = {}
        larr = find_array(item, "layers")
        if larr:
            for li in split_items(item[larr[1]:larr[2]]):
                lid = re.search(r'layerId = "([^"]+)";', li)
                if lid:
                    layers[lid.group(1)] = parse_layer(li)
        if not layers:
            layers = {mids[0]: parse_layer(item)}
        uni = re.search(r"\nunicode = ([0-9A-Fa-f]+);", item)
        col = re.search(r"\ncolor = (\d+);", item)
        grp = re.search(r'\nrightKerningGroup = "?([^";\n]+)"?;', item)
        glyphs[name] = {
            "layers": layers,
            "unicode": uni.group(1) if uni else None,
            "color": int(col.group(1)) if col else None,
            "kerngroup": grp.group(1) if grp else None,
            "raw": item,
        }
        order.append(name)
    return glyphs, order, items, arr


def layer_of(glyphs, name, mid):
    L = glyphs[name]["layers"]
    return L.get(mid) or next(iter(L.values()), None)


def resolve_dots(glyphs, primitives, name, mid, ox=0.0, oy=0.0, depth=0):
    if depth > 8 or name not in glyphs:
        return []
    lay = layer_of(glyphs, name, mid)
    if lay is None:
        return []
    if name in primitives:
        return [(ox, oy)]
    out = []
    for cname, cx, cy in lay["components"]:
        out += resolve_dots(glyphs, primitives, cname, mid,
                            ox + cx, oy + cy, depth + 1)
    return out


# ------------------------------------------------------------------ discovery

def category(glyphs, name):
    info = glyphs.get(name)
    if info is None:
        return None
    uni = info["unicode"]
    if uni is None and "." in name:
        info = glyphs.get(name.split(".")[0])
        uni = info["unicode"] if info else None
    if uni is None:
        return None
    try:
        return unicodedata.category(chr(int(uni, 16)))
    except (ValueError, OverflowError):
        return None


def discover_primitives(glyphs):
    """Glyphs that contain paths. Everything else is built from these."""
    return {n for n, g in glyphs.items()
            if any(l["paths"] for l in g["layers"].values())}


def discover_bases(glyphs):
    plain = [g for g in LOWERCASE if g in glyphs]
    seen, extra = set(plain), []
    for name in sorted(glyphs):
        if name in seen or "." in name:
            continue
        if category(glyphs, name) == "Ll":
            extra.append(name)
    return plain + extra


def discover_uc_exit(glyphs, bases, group, mid):
    """Connecting capitals, taken from the right kern group. The group is the
    only source of truth: outline geometry is not consulted, so adding or
    removing a capital is a matter of editing the group in Glyphs.

    Membership is inherited, so A.ss01 and Aacute follow A without needing
    the group set on them individually. A suffixed glyph inherits from its
    base name; a composite inherits from its last letter component, which is
    the one that owns the right-hand side.

    A capital's .fina form has no exit by definition, so it never joins."""
    members = {n for n, g in glyphs.items()
               if (g["kerngroup"] or "").startswith(group) and not n.endswith(".fina")}
    inherited = {}
    excluded = set(bases) | {"%s.%s" % (b, s) for b in bases for s in SUFFIXES}

    changed = True
    while changed:
        changed = False
        for name in sorted(glyphs):
            if name in members or name in excluded or name.endswith(".fina"):
                continue
            src_glyph = None
            stem = name.split(".")[0]
            if "." in name and stem in members:
                src_glyph = stem
            else:
                lay = layer_of(glyphs, name, mid)
                if lay:
                    letters = [c for c, _, _ in lay["components"]
                               if category(glyphs, c) in ("Ll", "Lu")]
                    if letters and letters[-1] in members:
                        src_glyph = letters[-1]
            if src_glyph:
                members.add(name)
                inherited[name] = src_glyph
                changed = True

    return sorted(members), inherited


def plan_uc_fina(glyphs, uc_exit, mid):
    """Accented .fina capitals to create: Cacute.fina is a copy of Cacute with
    its C component swapped for C.fina. Existing ones are left alone."""
    plans = {}
    for name in uc_exit:
        if "." in name or "%s.fina" % name in glyphs:
            continue
        lay = layer_of(glyphs, name, mid)
        letters = [c for c, _, _ in lay["components"]] if lay else []
        letters = [c for c in letters if category(glyphs, c) == "Lu"]
        if len(letters) == 1 and "%s.fina" % letters[0] in glyphs:
            plans[name] = letters[0]
    return plans


def build_uc_fina_block(glyphs, name, letter, colour):
    raw = glyphs[name]["raw"]
    raw = re.sub(r"\nglyphname = [^;\n]+;", "\nglyphname = %s.fina;" % name, raw, count=1)
    raw = re.sub(r"\nname = %s;" % re.escape(letter), "\nname = %s.fina;" % letter, raw)
    raw = re.sub(r"\n(unicode|rightKerningGroup|lastChange) = [^;\n]+;", "", raw)
    raw = re.sub(r"^\{\n(?:color = \d+;\n)?", "{\n", raw)
    if colour is not None:
        raw = "{\ncolor = %d;\n" % colour + raw[2:]
    return raw


def is_protected(glyphs, primitives, name):
    """True if the glyph looks hand-made: it has paths, or references a
    primitive directly, which is what a decomposed placeholder looks like."""
    g = glyphs.get(name)
    if g is None:
        return False
    for lay in g["layers"].values():
        if lay["paths"]:
            return True
        if any(c in primitives for c, _, _ in lay["components"]):
            return True
    return False


def best_shift(glyphs, primitives, base, variant, mid):
    """How far `variant` sits from `base` horizontally, in grid units.
    Found by overlapping the two dot fields, so it works whether the variant
    was shifted, trimmed, or is still an unshifted placeholder."""
    if variant not in glyphs:
        return 0.0
    a = set(resolve_dots(glyphs, primitives, base, mid))
    b = set(resolve_dots(glyphs, primitives, variant, mid))
    if not a or not b:
        return 0.0
    best, score = 0.0, -1
    for k in range(-MAX_SHIFT, MAX_SHIFT + 1):
        s = k * GRID
        n = len({(x + s, y) for x, y in a} & b)
        if n > score or (n == score and abs(s) < abs(best)):
            best, score = float(s), n
    return best


# ------------------------------------------------------------------- recipes

def letter_components(glyphs, name, mid):
    """How many of a glyph's direct components are themselves letters."""
    lay = layer_of(glyphs, name, mid)
    if lay is None:
        return 0
    return sum(1 for c, _, _ in lay["components"]
               if category(glyphs, c) in ("Ll", "Lu"))


def plan_recipe(glyphs, primitives, base, suffix, mid):
    """(components, width, note) for base.suffix, or None to skip."""
    lay = layer_of(glyphs, base, mid)
    comps = lay["components"]

    letters = [c for c in comps if category(glyphs, c[0]) in ("Ll", "Lu")]
    marks = [c for c in comps if category(glyphs, c[0]) == "Mn"]

    # letter + combining marks: rebuild on the letter's own variant
    if len(letters) == 1 and marks and len(letters) + len(marks) == len(comps):
        stem = letters[0][0]
        variant = "%s.%s" % (stem, suffix)
        if stem in glyphs:
            shift = best_shift(glyphs, primitives, stem, variant, mid)
            stem_lay = (layer_of(glyphs, variant, mid) if variant in glyphs
                        else layer_of(glyphs, stem, mid))
            delta = stem_lay["width"] - layer_of(glyphs, stem, mid)["width"]
            out = [(variant, letters[0][1] + 0.0, letters[0][2])]
            for name, dx, dy in marks:
                out.append((name, dx + shift, dy))
            return out, lay["width"] + delta, "accent"

    # anything else (plain letter, or a ligature of two letters): flat placeholder
    return [(base, 0.0, 0.0)], lay["width"], "plain"


# ------------------------------------------------------------- feature writing

def wrap(names, indent):
    lines, cur = [], []
    for n in names:
        if cur and sum(len(x) + 1 for x in cur) + len(n) > 72:
            lines.append(" ".join(cur))
            cur = []
        cur.append(n)
    if cur:
        lines.append(" ".join(cur))
    return ("\n" + " " * indent).join(lines)


def build_prefix_code(bases, uc_exit, uc_fina=()):
    # Quotes are special: they can be a target (isolated or medial), but
    # they must never act as the left/right joining trigger for Latin letters.
    letters = [b for b in bases if b not in QUOTES]
    quotes = [q for q in QUOTES if q in bases]
    quotes_medi = ["%s.medi" % q for q in quotes]

    def cls(name, suffix=None):
        names = [b if suffix is None else "%s.%s" % (b, suffix) for b in letters]
        return "@%s = [%s];" % (name, wrap(names, len(name) + 6))

    return "\n".join([
        "# Latin positional forms. Generated: edit the script, not this.",
        "#",
        "# The cmap glyph is the MEDIAL form, carrying both an entry column",
        "# and an exit column. These lookups STRIP connectors at word edges,",
        "# so no .medi glyphs are needed. init/medi/fina/isol as OpenType",
        "# features never fire on Latin (every Latin letter is",
        "# Joining_Type=U), which is why this lives in calt, with rclt as the",
        "# fallback for when calt is switched off.",
        "",
        cls("lc"), "",
        cls("lc_init", "init"), "",
        cls("lc_fina", "fina"), "",
        cls("lc_isol", "isol"), "",
        "# Connecting capitals, from the right kern groups starting with %s." % EXIT_GROUP,
        ("@uc_exit = [%s];" % wrap(uc_exit, 12)) if uc_exit
        else "# (no members, so no @uc_exit class)",
        "",
        "# Quotes are isolated by default; they become medial only when",
        "# sandwiched between a connecting letter (lowercase or connecting",
        "# capital) and a lowercase letter. They never act as a joining trigger.",
        "@qs = [%s];" % " ".join(quotes),
        "@qs_medi = [%s];" % " ".join(quotes_medi),
        "",
        "lookup quoteMedi {",
        "    lookupflag IgnoreMarks;",
        "    sub [@lc%s] @qs' @lc by @qs_medi;" % (" @uc_exit" if uc_exit else ""),
        "} quoteMedi;",
        "",
        "# Offers a connection rightwards: the next letter keeps its entry.",
        "@hasExit = [@lc @lc_init @qs_medi%s];" % (" @uc_exit" if uc_exit else ""),
        "",
        "# Accepts a connection leftwards: the previous letter keeps its exit.",
        "@hasEntry = [@lc @lc_fina @qs_medi];",
        "",
        "lookup stripEntry {",
        "    lookupflag IgnoreMarks;",
        "    ignore sub @hasExit @lc';",
        "    sub @lc' by @lc_init;",
        "} stripEntry;",
        "",
        "lookup stripExit {",
        "    lookupflag IgnoreMarks;",
        "    ignore sub @lc' @hasEntry;",
        "    ignore sub @lc_init' @hasEntry;",
        "    sub @lc' by @lc_fina;",
        "    sub @lc_init' by @lc_isol;",
        "} stripExit;",
    ] + ([
        "",
        "# A connecting capital with a .fina form drops its exit unless the",
        "# next letter accepts a connection.",
        "@uc_noexit = [%s];" % wrap(uc_fina, 15),
        "@uc_noexit_fina = [%s];" % wrap(["%s.fina" % n for n in uc_fina], 20),
        "",
        "lookup capNoExit {",
        "    lookupflag IgnoreMarks;",
        "    ignore sub @uc_noexit' @hasEntry;",
        "    sub @uc_noexit' by @uc_noexit_fina;",
        "} capNoExit;",
    ] if uc_fina else []))


def feature_body(uc_fina):
    lookups = ["quoteMedi", "stripEntry", "stripExit"] + (["capNoExit"] if uc_fina else [])
    return "\n".join("lookup %s;" % l for l in lookups)


def make_item(name, code, automatic=False):
    lines = ["{"]
    if automatic:
        lines.append("automatic = 1;")
    lines += ["code = %s;" % quote_code(code), "name = %s;" % name, "}"]
    return "\n".join(lines)


def rebuild_array(txt, key, items, insert_before="\nfontMaster = ("):
    body = "\n" + ",\n".join(items) + "\n" if items else "\n"
    arr = find_array(txt, key)
    if arr:
        return txt[:arr[1]] + body + txt[arr[2]:]
    at = txt.index(insert_before)
    return txt[:at] + "\n%s = (%s);" % (key, body) + txt[at:]


def write_features(txt, bases, uc_exit, glyph_order, log, uc_fina=()):
    arr = find_array(txt, "featurePrefixes")
    prefixes = split_items(txt[arr[1]:arr[2]]) if arr else []
    prefixes = [p for p in prefixes if item_name(p) != PREFIX_NAME]
    prefixes.append(make_item(PREFIX_NAME, build_prefix_code(bases, uc_exit, uc_fina)))
    txt = rebuild_array(txt, "featurePrefixes", prefixes)
    log.append("prefix '%s': %d bases, %d capitals drop their exit before a capital"
               % (PREFIX_NAME, len(bases), len(uc_fina)))

    # init/medi/fina/isol never fire on their own for Latin, but they let
    # users force a form, so keep them in sync with the glyphs, the way
    # Glyphs writes its automatic features.
    positional, names = {}, set(glyph_order)
    for suffix in POSITIONAL_FEATURES:
        subs = ["sub %s by %s.%s;" % (n, n, suffix) for n in glyph_order
                if "%s.%s" % (n, suffix) in names]
        if subs:
            positional[suffix] = make_item(suffix, "\n".join(subs) + "\n",
                                           automatic=True)

    arr = find_array(txt, "features")
    feats = split_items(txt[arr[1]:arr[2]]) if arr else []
    kept = []
    for f in feats:
        n = item_name(f)
        if n in ("calt", "rclt"):
            continue
        if n in POSITIONAL_FEATURES:
            if n in positional:
                kept.append(positional.pop(n))
            continue
        kept.append(f)
    kept += [positional[s] for s in POSITIONAL_FEATURES if s in positional]

    kept.append(make_item("calt", feature_body(uc_fina)))
    kept.append(make_item("rclt", feature_body(uc_fina)))
    txt = rebuild_array(txt, "features", kept)
    log.append("refreshed automatic init, medi, fina and isol")
    log.append("wrote manual calt and rclt at the end of the feature list")
    return txt


# ---------------------------------------------------------------- glyph blocks

def fmt(n):
    return str(int(n)) if float(n).is_integer() else str(n)


def build_layer(recipe, mid, width):
    parts = []
    for name, dx, dy in recipe:
        c = ["{", "alignment = -1;", "name = %s;" % name]
        if dx or dy:
            c.append('transform = "{1, 0, 0, 1, %s, %s}";' % (fmt(dx), fmt(dy)))
        c.append("}")
        parts.append("\n".join(c))
    return ("{\ncomponents = (\n%s\n);\nlayerId = \"%s\";\nwidth = %s;\n}"
            % (",\n".join(parts), mid, fmt(width)))


def build_glyph_block(name, per_master, mids, colour):
    head = ["{"]
    if colour is not None:
        head.append("color = %d;" % colour)
    head += ["glyphname = %s;" % name, "layers = ("]
    head.append(",\n".join(build_layer(per_master[m][0], m, per_master[m][1])
                           for m in mids))
    head += [");", "}"]
    return "\n".join(head)


def same_as_existing(glyphs, name, per_master, mids):
    g = glyphs.get(name)
    if g is None:
        return False
    for m in mids:
        lay = layer_of(glyphs, name, m)
        if lay is None:
            return False
        recipe, width = per_master[m]
        if abs(lay["width"] - width) > 0.01:
            return False
        if len(lay["components"]) != len(recipe):
            return False
        for (an, ax, ay), (bn, bx, by) in zip(lay["components"], recipe):
            if an != bn or abs(ax - bx) > 0.01 or abs(ay - by) > 0.01:
                return False
    return True


# ----------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("infile")
    ap.add_argument("-o", "--outfile")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-colour", action="store_true")
    ap.add_argument("--no-glyphs", action="store_true")
    ap.add_argument("--no-features", action="store_true")
    ap.add_argument("--exit-group", default=EXIT_GROUP,
                    help="right kern group naming the connecting capitals "
                         "(default: %(default)s)")
    args = ap.parse_args()

    txt = open(args.infile, encoding="utf-8").read()
    mids = master_ids(txt)
    glyphs, order, items, garr = parse_glyphs(txt, mids)
    primitives = discover_primitives(glyphs)
    bases = discover_bases(glyphs)
    uc_exit, inherited = discover_uc_exit(glyphs, bases, args.exit_group, mids[0])

    print("masters:    %d" % len(mids))
    print("primitives: %s" % (" ".join(sorted(primitives)) or "none"))
    print("bases:      %d  (%s)" % (len(bases), " ".join(bases)))
    explicit = [n for n in uc_exit if n not in inherited]
    print("%-11s %s" % (args.exit_group + ":", " ".join(explicit) or "no members"))
    if inherited:
        print("inherited:  %s" % " ".join("%s<%s" % (n, inherited[n])
                                          for n in uc_exit if n in inherited))
    if not uc_exit:
        print("            nothing connects out of a capital; @uc_exit omitted")

    created, updated, unchanged, protected = [], [], [], []
    accents, plain_composites = [], []
    new_blocks, replacements = [], {}

    # plain bases first so accent recipes can see freshly planned variants
    for base in sorted(bases, key=lambda b: letter_components(glyphs, b, mids[0]) > 0):
        # Quotes are special: the unsuffixed glyph is the isolated form,
        # and only a .medi variant is generated for the between-letter case.
        suffixes = ("medi",) if base in QUOTES else SUFFIXES
        for suffix in suffixes:
            name = "%s.%s" % (base, suffix)

            if is_protected(glyphs, primitives, name):
                protected.append(name)
                continue

            per_master, kind = {}, None
            for m in mids:
                recipe, width, kind = plan_recipe(glyphs, primitives, base, suffix, m)
                per_master[m] = (recipe, width)

            if kind == "accent":
                accents.append(name)
            elif letter_components(glyphs, base, mids[0]) > 1:
                plain_composites.append(name)

            if name in glyphs:
                if same_as_existing(glyphs, name, per_master, mids):
                    unchanged.append(name)
                    continue
                colour = glyphs[name]["color"]
                if colour is None and not args.no_colour:
                    colour = MARK_COLOUR
                replacements[name] = build_glyph_block(name, per_master, mids, colour)
                updated.append(name)
            else:
                new_blocks.append(build_glyph_block(
                    name, per_master, mids,
                    None if args.no_colour else MARK_COLOUR))
                created.append(name)

    def report(label, names):
        if names:
            print("\n%s (%d):" % (label, len(names)))
            for i in range(0, len(names), 8):
                print("   " + "  ".join(names[i:i + 8]))

    if args.no_glyphs:
        print("\nskipping glyphs (--no-glyphs)")
    else:
        report("would create" if args.dry_run else "created", created)
        report("would refresh" if args.dry_run else "refreshed", updated)
        report("already correct, untouched", unchanged)
        report("drawn or decomposed, left alone", protected)
        if accents:
            print("\nbuilt from the letter variant plus the mark (%d): %s"
                  % (len(accents), " ".join(accents[:6]) + (" ..." if len(accents) > 6 else "")))
        if plain_composites:
            print("multi-letter composite, flat placeholder only: %s"
                  % " ".join(plain_composites))

    uc_plans = {} if args.no_glyphs else plan_uc_fina(glyphs, uc_exit, mids[0])
    for name, letter in uc_plans.items():
        new_blocks.append(build_uc_fina_block(
            glyphs, name, letter, None if args.no_colour else MARK_COLOUR))
    uc_created = ["%s.fina" % n for n in uc_plans]
    if uc_created:
        report("would create" if args.dry_run else "created", uc_created)
    uc_fina = [n for n in uc_exit if "%s.fina" % n in glyphs or n in uc_plans]

    log = []
    if not args.no_features:
        txt = write_features(txt, bases, uc_exit, order + created + uc_created, log,
                             uc_fina)
        print("\nfeatures:")
        for line in log:
            print("   " + line)

    if not args.no_glyphs and (new_blocks or replacements):
        garr = find_array(txt, "glyphs")
        items = split_items(txt[garr[1]:garr[2]])
        out_items = []
        for item in items:
            m = re.search(r"\nglyphname = ([^;\n]+);", item)
            n = m.group(1).strip().strip('"') if m else None
            out_items.append(replacements.get(n, item))
        out_items += new_blocks
        txt = txt[:garr[1]] + "\n" + ",\n".join(out_items) + "\n" + txt[garr[2]:]

    if args.dry_run:
        print("\ndry run, nothing written")
        return

    out = args.outfile
    if not out:
        root, ext = os.path.splitext(args.infile)
        out = root + "-positional" + ext
    open(out, "w", encoding="utf-8").write(txt)
    print("\nwrote %s" % out)


if __name__ == "__main__":
    main()
