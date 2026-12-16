#!/usr/bin/env python3
"""Build local Material Symbols subsets with their ligatures and used weight range.

Run in the project environment with FontTools and Brotli installed after changing
icon names. The default build scans the homepage. Use --public for the shared
subset on public routes, --guides for the collection shelf and articles,
or --events for the Afisha listings and event details.
"""

import argparse
import ast
import re
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "static/fonts"
SOURCE = FONTS / "MaterialSymbolsRounded.woff2"
TARGET = FONTS / "MaterialSymbolsRounded-Home.woff2"
PUBLIC_TARGET = FONTS / "MaterialSymbolsRounded-Public.woff2"
GUIDE_TARGET = FONTS / "MaterialSymbolsRounded-Guides.woff2"
EVENT_TARGET = FONTS / "MaterialSymbolsRounded-Events.woff2"
LEGACY_PUBLIC_ICONS = {"browse", "diamond", "dictionary", "glyphs", "living", "orbit", "radar", "recommend"}
LEGACY_PUBLIC_CODEPOINTS = {0xE9D2, 0xEAD5, 0xEB13, 0xF02B, 0xF04E, 0xF426, 0xF539, 0xF8A3}
TOKEN = re.compile(r"\b[a-z][a-z0-9_]{1,80}\b")
PUBLIC_TOKEN = re.compile(r"\b[a-z0-9][a-z0-9_]{1,80}\b")
PRIVATE_USE = re.compile(
    r"\\u([ef][0-9a-f]{3})\b|\\([ef][0-9a-f]{3})\b|&#x([ef][0-9a-f]{3});|([\ue000-\uf8ff])", re.I,
)


MATERIAL_LABEL = re.compile(r"""<[^>]*class=["'][^"']*material-symbols-(?:rounded|outlined)[^"']*["'][^>]*>([^<]*)""")
CSS_LABEL = re.compile(r"""\bcontent:\s*["']([a-z][a-z0-9_]+)["']""")
TEMPLATE_DIRS = (ROOT / "templates", ROOT / "src/catalog/templates")
TEMPLATE_REFERENCE = re.compile(r"""{%\s*(?:include|extends)\s+["']([^"']+)["']""")
STATIC_REFERENCE = re.compile(r"""{%\s*static\s+["']((?:js|css)/[^"']+)["']""")


def page_templates(names):
    pending = list(names)
    seen = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        path = next(directory / name for directory in TEMPLATE_DIRS if (directory / name).is_file())
        content = path.read_text(encoding="utf-8")
        pending.extend(TEMPLATE_REFERENCE.findall(content))
        yield content


def page_assets(templates):
    sys.path.insert(0, str(ROOT / "src"))
    try:
        from config.public_scripts import BUNDLES
        from config.static_styles import PublicStyleFinder
    finally:
        sys.path.pop(0)

    bundles_by_type = {"js": BUNDLES, "css": PublicStyleFinder.bundles}
    for asset in {asset for content in templates for asset in STATIC_REFERENCE.findall(content)}:
        kind, name = asset.split("/", 1)
        for source in bundles_by_type[kind].get(asset, (name,)):
            yield ROOT / "static" / kind / source


def used_tokens(*names):
    templates = list(page_templates(names))
    tokens = {
        token for content in templates
        for label in MATERIAL_LABEL.findall(content)
        for token in TOKEN.findall(label)
    }
    for path in page_assets(templates):
        source = path.read_text(encoding="utf-8")
        if path.suffix == ".css":
            tokens.update(CSS_LABEL.findall(source))
        elif "material-symbols-" in source:
            tokens.update(TOKEN.findall(source))
    return tokens


def guide_tokens():
    sys.path.insert(0, str(ROOT / "src"))
    try:
        from catalog.guide_icons import GUIDE_FOLDER_ICONS
    finally:
        sys.path.pop(0)
    return GUIDE_FOLDER_ICONS | used_tokens(
        "pages/parent_guide_index.html", "pages/parent_guide.html", "pages/collection_detail.html",
    )


def event_tokens():
    # Collection links get their icon from Python. Read literals without importing Django models.
    source = ROOT / "src/catalog/services/event_collections.py"
    links = ast.parse(source.read_text(encoding="utf-8"))
    names = {node.value for node in ast.walk(links) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    return names | used_tokens("catalog/events_landing.html", "catalog/event_detail.html")


def public_symbols():
    """Use source tokens so labels chosen by Python or JavaScript are included."""
    # Preserve icons from the earlier public font for data that predates the current templates.
    tokens = set(LEGACY_PUBLIC_ICONS)
    codepoints = set(range(32, 127)) | LEGACY_PUBLIC_CODEPOINTS
    public_sources = {
        "src/catalog": {".html", ".py"}, "templates": {".html"},
        "static/css": {".css"}, "static/js": {".js"},
    }
    ignored = {"admin", "migrations", "testcases", "tests", "vendor"}
    for folder, suffixes in public_sources.items():
        for source in (ROOT / folder).rglob("*"):
            if source.suffix not in suffixes or ignored.intersection(source.relative_to(ROOT).parts):
                continue
            content = source.read_text(encoding="utf-8")
            tokens.update(PUBLIC_TOKEN.findall(content))
            codepoints.update(
                ord(char) if char else int(js or css or html, 16)
                for js, css, html, char in PRIVATE_USE.findall(content)
            )
    return tokens, codepoints


def restrict_weights(font):
    weight = next(axis for axis in font["fvar"].axes if axis.axisTag == "wght")
    if (weight.defaultValue, weight.maxValue) != (400, 700):
        raise ValueError("The rounded icon font must default to weight 400 and end at 700.")

    # Update the axis metadata separately so instancing cannot round the existing outline deltas.
    gvar = font["gvar"]
    del font["gvar"]
    instantiateVariableFont(font, {"wght": (400, 700)}, inplace=True)
    for glyph, variations in gvar.variations.items():
        kept = []
        for variation in variations:
            _, peak, end = variation.axes.get("wght", (0, 0, 0))
            if peak >= 0 or end > 0:
                kept.append(variation)
        gvar.variations[glyph] = kept
    font["gvar"] = gvar


def build(tokens, codepoints, target):
    font = TTFont(SOURCE, recalcTimestamp=False)
    alphabet = {
        glyph: chr(code)
        for code, glyph in font.getBestCmap().items()
        if chr(code) in "abcdefghijklmnopqrstuvwxyz_0123456789"
    }
    glyphs = set()
    for lookup in font["GSUB"].table.LookupList.Lookup:
        for table in lookup.SubTable:
            ligatures = getattr(getattr(table, "ExtSubTable", table), "ligatures", {})
            for initial, entries in ligatures.items():
                for entry in entries:
                    name = "".join(alphabet.get(glyph, "?") for glyph in [initial, *entry.Component])
                    if name in tokens:
                        glyphs.add(entry.LigGlyph)

    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = ["rlig", "rclt"]
    options.layout_closure = False
    operation = subset.Subsetter(options=options)
    operation.populate(unicodes=codepoints, glyphs=glyphs)
    operation.subset(font)
    restrict_weights(font)
    font.save(target)
    print(f"{len(glyphs)} icon glyphs, {target.stat().st_size} bytes in {target.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--public", action="store_true", help="build the shared public subset")
    target.add_argument("--guides", action="store_true", help="build the collection and guide subset")
    target.add_argument("--events", action="store_true", help="build the Afisha and event detail subset")
    args = parser.parse_args()
    if args.public:
        names, codepoints = public_symbols()
        build(names, codepoints, PUBLIC_TARGET)
    elif args.guides:
        build(guide_tokens(), range(32, 127), GUIDE_TARGET)
    elif args.events:
        build(event_tokens(), range(32, 127), EVENT_TARGET)
    else:
        build(used_tokens("pages/home.html"), range(32, 127), TARGET)
