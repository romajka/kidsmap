#!/usr/bin/env python3
"""Build the homepage icon font with the original ligatures and variable axes.

Run with FontTools and Brotli installed after changing public icon names.
The scan includes the homepage templates, styles and JavaScript bundles.
"""

import ast
import re
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
FONTS = ROOT / "static/fonts"
SOURCE = FONTS / "MaterialSymbolsRounded.woff2"
TARGET = FONTS / "MaterialSymbolsRounded-Home.woff2"
TOKEN = re.compile(r"\b[a-z][a-z0-9_]{1,80}\b")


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

def build():
    font = TTFont(SOURCE, recalcTimestamp=False)
    alphabet = {
        glyph: chr(code)
        for code, glyph in font.getBestCmap().items()
        if chr(code) in "abcdefghijklmnopqrstuvwxyz_0123456789"
    }
    tokens = used_tokens()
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
    operation.populate(unicodes=range(32, 127), glyphs=glyphs)
    operation.subset(font)
    font.save(TARGET)
    print(f"{len(glyphs)} icon glyphs, {TARGET.stat().st_size} bytes")


if __name__ == "__main__":
    build()
