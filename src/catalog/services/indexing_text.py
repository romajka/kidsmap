"""Editorial review of public descriptions. Flags never affect publication or robots."""
import re
import unicodedata
from collections import Counter, defaultdict


def review_texts(rows):
    """Inspect (public path, locale, main text) without retaining prose in the report."""
    counts = Counter()
    copies = defaultdict(list)
    missing, script, similar = [], [], []
    grams = {}
    postings = defaultdict(list)
    for path, locale, text in rows:
        counts[locale] += 1
        normalized = unicodedata.normalize("NFKC", text or "").casefold().replace("\u0307", "")
        words = tuple(re.findall(r"[^\W_]+", normalized))
        if not words:
            missing.append(path)
            continue
        copies[words].append(path)
        letters = sum(c.isalpha() for c in normalized)
        cyrillic = len(re.findall("[а-яё]", normalized))
        if letters >= 20 and ((locale == "ru" and not cyrillic)
                              or (locale in ("az", "en") and cyrillic * 2 > letters)):
            script.append(path)

        # Use one representative per identical text. Match same-language passages
        # by Jaccard similarity of word triples, ignoring isolated date/price changes.
        if len(words) < 15 or len(copies[words]) > 1:
            continue
        tokens = ["#" if word.isdecimal() else word for word in words]
        current = set(zip(tokens, tokens[1:], tokens[2:], strict=False))
        matches = Counter()
        for gram in current:
            paths = postings[locale, gram]
            matches.update(paths)
            paths.append(path)
        for other, overlap in matches.items():
            if overlap / (len(current) + grams[other] - overlap) >= 0.8:
                similar.append(sorted((other, path)))
        grams[path] = len(current)

    return {
        "counts": dict(counts),
        "missing": sorted(missing),
        "script": sorted(script),
        "copies": sorted(sorted(group) for group in copies.values() if len(group) > 1),
        "similar": sorted(similar),
    }
