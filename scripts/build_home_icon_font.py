#!/usr/bin/env python3
"""Build local Material Symbols subsets with the original ligatures and variable axes.

Run with FontTools and Brotli installed after changing icon names. The default
build scans the homepage. Use --public for the shared subset on public routes.
"""

import argparse
import ast
import re
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "static/fonts"
SOURCE = FONTS / "MaterialSymbolsRounded.woff2"
TARGET = FONTS / "MaterialSymbolsRounded-Home.woff2"
PUBLIC_TARGET = FONTS / "MaterialSymbolsRounded-Public.woff2"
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


def home_templates():
    pending = ["pages/home.html"]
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


def used_tokens():
    templates = list(home_templates())
    assets = {asset for content in templates for asset in STATIC_REFERENCE.findall(content)}
    bundle_module = ast.parse((ROOT / "src/config/public_scripts.py").read_text(encoding="utf-8"))
    bundles = next(
        ast.literal_eval(statement.value)
        for statement in bundle_module.body
        if isinstance(statement, ast.Assign) and statement.targets[0].id == "BUNDLES"
    )
    for asset, sources in bundles.items():
        if asset in assets:
            assets.remove(asset)
            assets.update(f"js/{source}" for source in sources)
    tokens = {
        token for content in templates
        for label in MATERIAL_LABEL.findall(content)
        for token in TOKEN.findall(label)
    }
    for asset in assets:
        path = ROOT / "static" / asset
        source = path.read_text(encoding="utf-8")
        if path.suffix == ".css":
            tokens.update(CSS_LABEL.findall(source))
        elif "material-symbols-" in source:
            tokens.update(TOKEN.findall(source))
    return tokens

def public_symbols():
    """Use source tokens so labels chosen by Python or JavaScript are included."""
    tokens = set()
    codepoints = set(range(32, 127))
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
    font.save(target)
    print(f"{len(glyphs)} icon glyphs, {target.stat().st_size} bytes in {target.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", action="store_true", help="build the shared public subset")
    if parser.parse_args().public:
        names, codepoints = public_symbols()
        build(names, codepoints, PUBLIC_TARGET)
    else:
        build(used_tokens(), range(32, 127), TARGET)
