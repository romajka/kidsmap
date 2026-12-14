import json
import subprocess
import sys
from collections import Counter
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase

SCRIPT = Path(__file__).resolve().parents[1] / "live_check.py"


class LiveCheckTests(TestCase):
    def test_public_gets_and_report_on_failure(self):
        requests = Counter()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests[self.path] += 1
                status = {"/ru/catalog/": 503, "/en/about/": 302}.get(self.path, 200)
                self.send_response(status)
                content_type = {
                    "/robots.txt": "text/plain",
                    "/sitemap.xml": "application/xml",
                }.get(self.path, "text/html")
                self.send_header("Content-Type", content_type)
                self.send_header("X-KidsMap-Cache", "HIT")
                self.send_header("Server-Timing", 'app;dur=48.25, db;dur=7, other;desc="ignored"')
                if status == 302:
                    self.send_header("Location", "/redirect-target/")
                truncated = self.path == "/faq/" and requests[self.path] == 3
                if truncated:
                    self.send_header("Content-Length", "200")
                self.end_headers()
                bodies = {
                    "/robots.txt": b"User-agent: *\nSitemap: https://kidsmap.az/sitemap.xml\n",
                    "/sitemap.xml": b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url/></urlset>',
                }
                if truncated:
                    self.wfile.write(b"<html>")
                    return
                if self.path == "/catalog/" and requests[self.path] == 2:
                    self.wfile.write(b'<html><head><meta name="robots" content="index, follow"></head></html>')
                    return
                self.wfile.write(bodies.get(self.path, b"""
                    <html><head><link rel="canonical" href="https://kidsmap.az/">
                    <meta name="robots" content="noindex, follow">
                    <link rel="alternate" hreflang="az" href="https://kidsmap.az/">
                    <link rel="alternate" hreflang="ru" href="https://kidsmap.az/ru/">
                    </head></html>"""))

            def log_message(self, *args):
                pass

        with TemporaryDirectory() as directory, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                result = subprocess.run(
                    [sys.executable, str(SCRIPT), "--base", f"http://127.0.0.1:{server.server_port}",
                     "--output-dir", directory],
                    capture_output=True, text=True, timeout=15,
                )
            finally:
                server.shutdown()
                thread.join()
            path, = Path(directory).glob("live-check-*.json")
            report = json.loads(path.read_text())

        self.assertEqual(result.returncode, 1)
        self.assertIn("503", result.stdout)
        self.assertEqual(len(report["pages"]), 24)
        self.assertNotIn("/redirect-target/", requests)
        self.assertEqual(set(requests.values()), {1, 3})
        pages = {page["path"]: page for page in report["pages"]}
        self.assertEqual(pages["/ru/catalog/"]["statuses"], [503, 503, 503])
        self.assertEqual(pages["/en/about/"]["statuses"], [302, 302, 302])
        self.assertEqual(pages["/"]["cache"], ["HIT"] * 3)
        self.assertEqual(pages["/"]["seo"]["robots"], "noindex, follow")
        self.assertEqual(pages["/"]["seo"]["canonical"], "https://kidsmap.az/")
        self.assertEqual(set(pages["/"]["seo"]["hreflang"]), {"az", "ru"})
        self.assertEqual(pages["/faq/"]["statuses"], [200, 200, 200])
        self.assertIn("incomplete response body", pages["/faq/"]["samples"][2].get("error", ""))
        self.assertTrue(any("/faq/: incomplete response body" in failure for failure in report["failures"]))
        self.assertIs(pages["/"].get("seo_varies"), False)
        self.assertEqual(pages["/"]["samples"][0]["server_timing_ms"], {"app": 48.25, "db": 7})
        started = datetime.fromisoformat(report["started_at_utc"])
        self.assertGreaterEqual(datetime.fromisoformat(pages["/"]["samples"][0]["started_at_utc"]), started)
        self.assertTrue(pages["/catalog/"]["seo_varies"])
        self.assertEqual(pages["/catalog/"]["samples"][1]["seo"]["robots"], "index, follow")
        self.assertIn("/tedbirler/", pages)
        self.assertIn("/ru/afisha/", pages)
        self.assertIn("/en/events/", pages)
        self.assertIn("/secmeler/", pages)
        self.assertIn("/ru/podborki/", pages)
        self.assertIn("/en/collections/", pages)
        self.assertEqual(report["sitemap"]["entries"], 1)
        self.assertEqual(report["robots"]["sitemaps"], ["https://kidsmap.az/sitemap.xml"])

    def test_threshold_uses_median_and_surfaces_one_server_failure(self):
        from scripts.live_check import page_failures

        self.assertEqual(page_failures([200] * 3, [15, 1500, 2600]), [])
        self.assertTrue(page_failures([200] * 3, [15, 1501, 2600]))
        self.assertTrue(page_failures([200, 502, 200], [15, 16, 17]))
