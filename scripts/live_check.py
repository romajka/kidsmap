#!/usr/bin/env python3
"""Check public KidsMap pages with anonymous GETs and save a daily JSON report."""

import argparse
import json
from datetime import UTC, datetime
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from statistics import median
from time import perf_counter
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from xml.etree import ElementTree

if __package__:
    from .measure_pages import NoRedirect, TimingHandler, durations
else:
    from measure_pages import NoRedirect, TimingHandler, durations


LIVE_BASE = "https://kidsmap.az"
PREFIXES = {"az": "", "ru": "/ru", "en": "/en"}
EVENTS = {"az": "/tedbirler/", "ru": "/afisha/", "en": "/events/"}
COLLECTIONS = {"az": "/secmeler/", "ru": "/podborki/", "en": "/collections/"}
PAGE_PATHS = ("/", "/catalog/", "/specialists/", "/faq/", "/about/", "/add-place/")
SAMPLES = 3
MAX_TTFB_MS = 1500
MAX_BODY_BYTES = 5 * 1024 * 1024


class PageHead(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_head = False
        self.seo = {"robots": None, "canonical": None, "hreflang": {}}

    def handle_starttag(self, tag, attrs):
        if tag == "head":
            self.in_head = True
        if not self.in_head:
            return
        attributes = dict(attrs)
        if tag == "meta" and (attributes.get("name") or "").lower() == "robots":
            self.seo["robots"] = attributes.get("content")
        if tag == "link":
            rel = (attributes.get("rel") or "").lower().split()
            if "canonical" in rel:
                self.seo["canonical"] = attributes.get("href")
            if "alternate" in rel and attributes.get("hreflang"):
                self.seo["hreflang"][attributes["hreflang"]] = attributes.get("href")

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False


def fetch(opener, url):
    started_at_utc = datetime.now(UTC).isoformat()
    started = perf_counter()
    request = Request(url, headers={"Accept-Encoding": "identity", "User-Agent": "KidsMap-Live-Check/1.0"})
    try:
        response = opener.open(request, timeout=15)
    except HTTPError as error:
        response = error
    except (OSError, HTTPException) as error:
        return {
            "started_at_utc": started_at_utc,
            "status": None,
            "ttfb_ms": None,
            "bytes": None,
            "error": str(error),
        }, b""
    with response:
        timed = response.fp if isinstance(response, HTTPError) else response
        expected_bytes = timed.length
        row = {
            "started_at_utc": started_at_utc,
            "status": response.code,
            "ttfb_ms": round((timed.first_byte_at - started) * 1000, 2),
            "bytes": None,
            "cache": response.headers.get("X-KidsMap-Cache"),
            "content_type": response.headers.get_content_type(),
            "x_robots_tag": response.headers.get("X-Robots-Tag"),
            "server_timing_ms": durations(response.headers.get("Server-Timing", "")),
        }
        try:
            body = response.read(MAX_BODY_BYTES + 1)
            if len(body) > MAX_BODY_BYTES:
                raise ValueError(f"response exceeds {MAX_BODY_BYTES} bytes")
            if expected_bytes is not None and len(body) != expected_bytes:
                raise ValueError(f"incomplete response body: received {len(body)} of {expected_bytes} bytes")
        except (OSError, HTTPException, ValueError) as error:
            row["error"] = str(error)
            return row, b""
        row["bytes"] = len(body)
        return row, body


def page_failures(statuses, timings):
    failures = []
    unexpected = sorted({str(status) for status in statuses if status != 200})
    if unexpected:
        failures.append(f"unexpected HTTP status: {', '.join(unexpected)}")
    if timings and median(timings) > MAX_TTFB_MS:
        failures.append(f"median TTFB exceeds {MAX_TTFB_MS} ms")
    return failures


def check_page(opener, base, language, path):
    samples = []
    for _ in range(SAMPLES):
        sample, body = fetch(opener, base + path)
        samples.append(sample)
        if sample["status"] == 200 and "error" not in sample:
            if sample["content_type"] not in ("text/html", "application/xhtml+xml"):
                sample["error"] = f"unexpected content type: {sample['content_type']}"
            else:
                head = PageHead()
                head.feed(body.decode("utf-8", errors="replace").partition("</head>")[0])
                sample["seo"] = {**head.seo, "x_robots_tag": sample["x_robots_tag"]}
    statuses = [sample["status"] for sample in samples]
    timings = [sample["ttfb_ms"] for sample in samples if sample["ttfb_ms"] is not None]
    sizes = [sample["bytes"] for sample in samples if sample["bytes"] is not None]
    heads = [sample["seo"] for sample in samples if "seo" in sample]
    seo = heads[0] if heads else None
    return {
        "language": language,
        "path": path,
        "statuses": statuses,
        "ttfb_median_ms": median(timings) if timings else None,
        "body_median_bytes": median(sizes) if sizes else None,
        "cache": [sample.get("cache") for sample in samples],
        "seo": seo,
        "seo_varies": any(head != seo for head in heads[1:]),
        "samples": samples,
        "failures": page_failures(statuses, timings) + [
            sample["error"] for sample in samples if "error" in sample
        ],
    }


def check_index_documents(opener, base):
    robots, robots_body = fetch(opener, base + "/robots.txt")
    sitemap, sitemap_body = fetch(opener, base + "/sitemap.xml")
    robots["sitemaps"] = [
        value.strip() for line in robots_body.decode("utf-8", errors="replace").splitlines()
        for key, _, value in (line.partition(":"),)
        if key.strip().lower() == "sitemap" and value.strip()
    ]
    if sitemap["status"] == 200 and "error" not in sitemap:
        try:
            root = ElementTree.fromstring(sitemap_body)
            kind = root.tag.rsplit("}", 1)[-1]
            if kind not in ("urlset", "sitemapindex"):
                raise ValueError(f"unexpected sitemap root: {kind}")
            child = "url" if kind == "urlset" else "sitemap"
            sitemap.update(kind=kind, entries=len(root.findall(f"{{*}}{child}")))
        except (ElementTree.ParseError, ValueError) as error:
            sitemap["error"] = str(error)
    return robots, sitemap


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=LIVE_BASE, help="Live site or an HTTP loopback test server")
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    args = parser.parse_args()
    base = args.base.rstrip("/")
    host = urlsplit(base)
    if base != LIVE_BASE and not (
        host.scheme == "http" and host.hostname in ("localhost", "127.0.0.1", "::1")
        and not (host.username or host.password or host.path or host.query or host.fragment)
    ):
        parser.error("--base must be https://kidsmap.az or an HTTP loopback origin")

    started = datetime.now(UTC)
    opener = build_opener(TimingHandler(), NoRedirect())
    pages = []
    print("PATH\tSTATUS\tMEDIAN TTFB MS\tMEDIAN BYTES\tCACHE\tCANONICAL\tHREFLANG\tROBOTS", flush=True)
    for language, prefix in PREFIXES.items():
        for relative_path in (*PAGE_PATHS, COLLECTIONS[language], EVENTS[language]):
            page = check_page(opener, base, language, prefix + relative_path)
            pages.append(page)
            seo = page["seo"] or {}
            print(
                page["path"], ",".join(str(status) for status in page["statuses"]),
                page["ttfb_median_ms"], page["body_median_bytes"],
                ",".join(value or "-" for value in page["cache"]), seo.get("canonical") or "-",
                ",".join(seo.get("hreflang", {})) or "-",
                " | ".join(value for value in (seo.get("robots"), seo.get("x_robots_tag")) if value) or "-",
                sep="\t", flush=True,
            )
    robots, sitemap = check_index_documents(opener, base)
    failures = [f"{page['path']}: {failure}" for page in pages for failure in page["failures"]]
    for name, document in (("robots.txt", robots), ("sitemap.xml", sitemap)):
        print(f"/{name}\t{document['status']}\t{document['ttfb_ms']}\t{document['bytes']}")
        if document["status"] != 200:
            failures.append(f"/{name}: unexpected HTTP status {document['status']}")
        if document.get("error"):
            failures.append(f"/{name}: {document['error']}")

    report = {
        "started_at_utc": started.isoformat(),
        "base": base,
        "threshold_ms": MAX_TTFB_MS,
        "pages": pages,
        "robots": robots,
        "sitemap": sitemap,
        "failures": failures,
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    report_path = args.output_dir / f"live-check-{started.date().isoformat()}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Report: {report_path}")
    for failure in failures:
        print(f"FAIL {failure}")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
