"""Check production sitemap sections. Optional read-only Google URL Inspection sample."""
import argparse
import json
import os
from collections import Counter, defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from time import sleep
from urllib.parse import urlsplit
from urllib.request import build_opener
from xml.etree import ElementTree

from scripts.live_check import LIVE_BASE, NoRedirect, TimingHandler, fetch

SECTIONS = ("places", "collections", "events", "directory")
INSPECT = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"


def language(url):
    part = urlsplit(url).path.split("/")[1]
    return part if part in ("ru", "en") else "az"


def entries(body):
    root = ElementTree.fromstring(body)
    if root.tag.rsplit("}", 1)[-1] != "urlset":
        raise ValueError("Expected a sitemap urlset")
    rows = {}
    for node in root.findall("{*}url"):
        url = node.findtext("{*}loc") or ""
        if not url.startswith(LIVE_BASE + "/") or url in rows:
            raise ValueError("Invalid or duplicate sitemap URL")
        links = node.findall("{*}link")
        alternate = {link.get("hreflang"): link.get("href") for link in links
                     if link.get("rel") == "alternate"}
        if (len(alternate) != len(links) or alternate.get(language(url)) != url
                or not alternate.get("az") or alternate.get("x-default") != alternate["az"]):
            raise ValueError("Invalid self or default hreflang")
        rows[url] = alternate
    for alternate in rows.values():
        if any(rows.get(target) != alternate for target in alternate.values()):
            raise ValueError("Non-reciprocal hreflang")
    return rows


def discrepancies(main, sections):
    totals = Counter(url for section in sections.values() for url in section)
    problems = []
    if not main or set(totals) != set(main):
        problems.append("Section union differs from main sitemap or is empty")
    if any(count != 1 for count in totals.values()):
        problems.append("Overlapping sections")
    if any(main.get(url) != links for part in sections.values() for url, links in part.items()):
        problems.append("Section alternates differ from main sitemap")
    return problems


def sample(urls):
    # Deterministic ordering avoids dependence on lastmod or database order.
    groups = defaultdict(list)
    for url in urls:
        groups[language(url)].append(url)
    return [url for lang in sorted(groups)
            for url in sorted(groups[lang], key=lambda u: sha256(u.encode()).digest())[:10]]


def inspect_urls(api, urls, *, observations=None):
    counts = defaultdict(lambda: {"verdict": Counter(), "last_crawl_utc": Counter(),
                                  "coverage": Counter(), "canonical_mismatch": 0})
    for url in urls:
        if not url.startswith(LIVE_BASE + "/"):
            raise ValueError("Unexpected inspection target")
        response = api.post(INSPECT, json={"siteUrl": "sc-domain:kidsmap.az",
                            "inspectionUrl": url, "languageCode": "en-US"},
                            timeout=15, allow_redirects=False)
        if response.status_code != 200:
            raise RuntimeError(f"URL Inspection HTTP {response.status_code}")
        status = response.json().get("inspectionResult", {}).get("indexStatusResult", {})
        group = counts[language(url)]
        group["verdict"][status.get("verdict") or "UNKNOWN"] += 1
        group["coverage"][status.get("coverageState") or "UNKNOWN"] += 1
        if timestamp := status.get("lastCrawlTime"):
            group["last_crawl_utc"][timestamp[:10]] += 1
        if status.get("googleCanonical") and status["googleCanonical"] != url:
            group["canonical_mismatch"] += 1
        if observations is not None:
            observations.append({
                "language": language(url),
                "verdict": status.get("verdict") or "UNKNOWN",
                "coverage": status.get("coverageState") or "UNKNOWN",
                "last_crawl_utc": status.get("lastCrawlTime"),
                "canonical_mismatch": bool(status.get("googleCanonical") and status["googleCanonical"] != url),
            })
        sleep(0.25)
    return dict(counts)


def session(secret):
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2.service_account import Credentials

    info = json.loads(secret)
    if info.get("token_uri") != "https://oauth2.googleapis.com/token":
        raise ValueError("Unexpected Google token endpoint")
    return AuthorizedSession(Credentials.from_service_account_info(info, scopes=[SCOPE]))


def measure(report, inspect, pilot=None):
    opener = build_opener(TimingHandler(), NoRedirect())
    sections = {}
    for name in ("main", *SECTIONS):
        filename = "sitemap.xml" if name == "main" else f"sitemap-{name}.xml"
        stats, body = fetch(opener, f"{LIVE_BASE}/{filename}")
        report["sitemaps"][name] = {"status": stats["status"], "ttfb_ms": stats["ttfb_ms"]}
        if stats["status"] != 200 or stats.get("error"):
            raise RuntimeError(f"Cannot load {filename}")
        rows = entries(body)
        report["sitemaps"][name]["entries"] = Counter(map(language, rows))
        sections[name] = rows
    main = sections.pop("main")
    if problems := discrepancies(main, sections):
        raise RuntimeError(", ".join(problems))
    if not inspect:
        return
    secret = os.environ.get("GSC_CREDENTIALS_JSON")
    if not secret:
        report["inspection"] = "NOT_CONFIGURED"
        return
    cohorts = {name: sample(rows) for name, rows in sections.items()}
    if pilot:
        pairs = json.loads(pilot.read_text(encoding="utf-8"))
        if len(pairs) != 30 or [pair.get("pair") for pair in pairs] != list(range(1, 31)):
            raise ValueError("Expected 30 pairs")
        cohorts = {arm: [pair[arm][lang] for pair in pairs for lang in ("az", "ru", "en")]
                   for arm in ("linked", "control")}
        urls = set(cohorts["linked"] + cohorts["control"])
        if len(urls) != 180 or not urls.issubset(sections["places"]):
            raise ValueError("Pilot changed or includes absent URLs. Revalidate before comparing.")
    report["inspection"] = {}
    try:
        with session(secret) as api:
            for name, urls in cohorts.items():
                observations = [] if pilot else None
                report["inspection"][name] = inspect_urls(api, urls, observations=observations)
                if pilot:
                    report.setdefault("pilot", {})[name] = [
                        {"pair": i // 3 + 1, **row} for i, row in enumerate(observations)
                    ]
    except Exception as exc:
        # Never print the credential or the content of a Google API response.
        raise RuntimeError(f"URL Inspection failed ({type(exc).__name__})") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect", action="store_true", help="Use GSC_CREDENTIALS_JSON when configured")
    parser.add_argument("--pilot", type=Path, help="Use a local 30-pair manifest instead of section sampling")
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    args = parser.parse_args()
    now = datetime.now(UTC)
    report = {"started_utc": now.isoformat(), "sitemaps": {}, "inspection": "NOT_RUN"}
    try:
        measure(report, args.inspect or bool(args.pilot), args.pilot)
    except (RuntimeError, ValueError, ElementTree.ParseError) as exc:
        report["failure"] = str(exc)
    except Exception as exc:
        # OAuth exceptions can include request details.
        report["failure"] = type(exc).__name__
    args.output_dir.mkdir(parents=True, exist_ok=True)
    path = args.output_dir / f"live-check-indexing-{now:%Y%m%dT%H%M%SZ}.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(path, report.get("failure", "XML OK"), "GSC", (
        "see report" if isinstance(report["inspection"], dict) else report["inspection"]))
    return int("failure" in report or (bool(args.pilot) and report["inspection"] == "NOT_CONFIGURED"))


if __name__ == "__main__":
    raise SystemExit(main())
