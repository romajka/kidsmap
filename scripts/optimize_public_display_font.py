#!/usr/bin/env python3
"""Optimize the existing KidsMap public Chiron subset (FontTools 4.61.1 and Brotli)."""

import argparse
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont


def optimize(source: Path, destination: Path) -> None:
    with TTFont(source, recalcTimestamp=False) as font:
        options = subset.Options()
        options.name_IDs = ["*"]
        # Keep normal browser shaping and the tabular numerals requested by the site.
        options.layout_features.append("tnum")
        optimizer = subset.Subsetter(options=options)
        optimizer.populate(unicodes=font.getBestCmap())
        optimizer.subset(font)
        font.flavor = "woff2"
        font.save(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="existing public Chiron subset")
    parser.add_argument("destination", type=Path, help="optimized WOFF2 output")
    args = parser.parse_args()
    optimize(args.source, args.destination)


if __name__ == "__main__":
    main()
