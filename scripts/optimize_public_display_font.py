#!/usr/bin/env python3
"""Optimize the existing KidsMap public Chiron subset (FontTools 4.61.1 and Brotli)."""

import argparse
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont


def optimize(source: Path, destination: Path, *, extended_cyrillic: bool | None = None) -> None:
    with TTFont(source, recalcTimestamp=False) as font:
        options = subset.Options()
        options.name_IDs = ["*"]
        # Keep normal browser shaping and the tabular numerals requested by the site.
        options.layout_features.append("tnum")
        optimizer = subset.Subsetter(options=options)
        codepoints = font.getBestCmap()
        if extended_cyrillic is not None:
            codepoints = [cp for cp in codepoints if (0x0460 <= cp <= 0x052F) == extended_cyrillic]
            if extended_cyrillic:
                # FreeType needs the basic Cyrillic alphabet for its glyph hinting.
                # The extended face's CSS range keeps these reference glyphs out of normal text.
                codepoints.extend(range(0x0410, 0x0450))
        optimizer.populate(unicodes=codepoints)
        optimizer.subset(font)
        font.flavor = "woff2"
        font.save(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="existing public Chiron subset")
    parser.add_argument("destination", type=Path, help="optimized WOFF2 output")
    parser.add_argument(
        "--extended-cyrillic-output", type=Path,
        help="save U+0460–052F separately and omit that range from the primary font",
    )
    args = parser.parse_args()
    if args.extended_cyrillic_output:
        optimize(args.source, args.destination, extended_cyrillic=False)
        optimize(args.source, args.extended_cyrillic_output, extended_cyrillic=True)
    else:
        optimize(args.source, args.destination)


if __name__ == "__main__":
    main()
