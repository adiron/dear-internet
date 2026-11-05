# Dear Internet,

![The words "Dear Internet," written in the font "Dear
Internet"](documentation/images/title.png)

This is a *pixelated*, *cursive* font created by Adi Ron. It is based roughly on
my own handwriting (not because I think it's great, but because it's available),
and is meant for jest, a fun title here and there, or an indie RPG should you be
working on one. The latter being the real use case for this font, if I should
say so myself.

## Features

The main thing about this font is *contextual alternates*, aka `calt`. The font
has four forms per lowercase letter: initial, medial, final and isolated (quite
like in Arabic). These are composed by the `calc` OpenType feature to create
cursive-like interactions:

![Positional forms tested in Dear Internet. Top line shows the letter n
(insular) followed by 'none'. Bottom line shows the letter s (insular) followed
by 'sessions'.](documentation/images/positional.png)

> [!TIP]
> Tip: there are `isol`/`fina`/`init` features to force those forms
> specifically if desired, for example to break a join by hand.

The *standard ligatures* feature (`liga`) includes various ligatures that are
quite standard *in handwriting*, such as combining `o` with `f`. Namely:
- o + f
- o + f + f
- f + i
- f + f
- o + l

These are (for me) standard in handwriting which is why I've included them. Some
other combinations I ruled out because they do not translate very well to this
restrictive raster grid.

![Ligatures tested in the font. The text reads Café Orloff, followed by Whole
milk](documentation/images/liga.png)

There is also a *localized alternates* (`locl`) feature that specifically
targets the Dutch language and offers an IJ/ij digraph. It also offers an
accented version (for specifying lexical stress).

![Tests of the Dutch digraph ij tested. Top line: Brouwerij 't IJ. Bottom line:
Voer de bij bij](documentation/images/ij.png)

In addition, this font also includes the
[krul](https://en.wikipedia.org/wiki/Flourish_of_approval). It has no Unicode
character of its own, so type `:krul:` with discretionary ligatures (`dlig`)
turned on. On the web that's `font-variant-ligatures: discretionary-ligatures;`.
Anywhere the feature is off, it just reads `:krul:`.

![The words 'Goed gedaan!' followed by a Dutch flourish of
approval](documentation/images/krul.png)

## Specimen

I haven't made it yet.

Pretty clearly this font works with everything:

![The Dutch-language Wikipedia page for Hannah
Arendt](documentation/images/hannah-arendt.png)

## License

Dear Internet is licensed under the [SIL Open Font License 1.1](OFL.txt).
