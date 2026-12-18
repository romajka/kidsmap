from unittest import TestCase
from unittest.mock import Mock, patch

from scripts import indexing_monitor as monitor


class IndexingMonitorTests(TestCase):
    base = 'https://kidsmap.az'
    url = base + '/place/example/'

    def xml(self, urls):
        return ('<urlset xmlns:x="http://www.w3.org/1999/xhtml">' + ''.join(
            f'<url><loc>{url}</loc><x:link rel="alternate" hreflang="az" href="{url}"/>'
            f'<x:link rel="alternate" hreflang="x-default" href="{url}"/></url>'
            for url in urls) + '</urlset>').encode()

    def test_rejects_foreign_origins_duplicates_and_broken_hreflang(self):
        self.assertEqual(set(monitor.entries(self.xml([self.url]))), {self.url})
        for xml in (self.xml(['https://other.example.org/']), self.xml([self.url] * 2),
                    self.xml([self.url]).replace(b'/example/"', b'/other/"'), b'<html/>'):
            with self.subTest(xml=xml), self.assertRaises(ValueError):
                monitor.entries(xml)

    def test_different_or_overlapping_sections_fail_and_empty_events_are_allowed(self):
        main = monitor.entries(self.xml([self.url]))
        self.assertFalse(monitor.discrepancies(main, {'places': main, 'events': {}}))
        self.assertTrue(monitor.discrepancies(main, {'places': {}}))
        self.assertTrue(monitor.discrepancies(main, {'places': main, 'events': main}))

    def test_sampling_is_stable_and_balanced(self):
        urls = [f'{self.base}{prefix}/place/{i}/' for i in range(35) for prefix in ('', '/ru', '/en')]
        sample = monitor.sample(urls)
        self.assertEqual(sample, monitor.sample(reversed(urls)))
        self.assertEqual(len(sample), 30)
        self.assertEqual(sum('/ru/' in url for url in sample), 10)

    @patch('scripts.indexing_monitor.sleep')
    def test_crawl_is_not_counted_as_indexing(self, _):
        api = Mock()
        reply = api.post.return_value
        reply.status_code = 200
        reply.json.side_effect = [
            {'inspectionResult': {'indexStatusResult': {'verdict': 'NEUTRAL',
             'lastCrawlTime': '2026-12-15T08:00:00Z', 'coverageState': 'Crawled - currently not indexed'}}},
            {'inspectionResult': {'indexStatusResult': {'verdict': 'PASS'}}},
            {'inspectionResult': {}},
        ]
        result = monitor.inspect_urls(api, [self.url, self.base + '/place/b/', self.base + '/place/c/'])
        self.assertEqual(result['az']['verdict'], {'NEUTRAL': 1, 'PASS': 1, 'UNKNOWN': 1})
        self.assertEqual(result['az']['last_crawl_utc'], {'2026-12-15': 1})
        self.assertEqual(api.post.call_args.kwargs['json']['siteUrl'], 'sc-domain:kidsmap.az')
        self.assertFalse(api.post.call_args.kwargs['allow_redirects'])
        self.assertNotIn('/place/', str(result))

    def test_stops_on_quota_or_access_error(self):
        api = Mock()
        api.post.return_value.status_code = 429
        with self.assertRaisesRegex(RuntimeError, '429'):
            monitor.inspect_urls(api, [self.url] * 3)
        self.assertEqual(api.post.call_count, 1)

    def fixture(self, opener, url):
        data = self.xml([self.url] if url.endswith(('/sitemap.xml', '/sitemap-places.xml')) else [])
        return {"status": 200, "ttfb_ms": 80}, data

    def test_without_credentials_only_checks_public_xml(self):
        with patch('scripts.indexing_monitor.fetch', self.fixture), patch.dict('os.environ', clear=True):
            report = {"sitemaps": {}}
            monitor.measure(report, True)
        self.assertEqual(len(report["sitemaps"]), 5)
        self.assertEqual(report["inspection"], "NOT_CONFIGURED")

    def test_pilot_rejects_stale_manifest_before_inspection(self):
        pilot = Mock()
        import json
        pilot.read_text.return_value = json.dumps([{
            'pair': i, **{arm: {lang: self.url for lang in ('az', 'ru', 'en')}
                         for arm in ('control', 'linked')}
        } for i in range(1, 31)])
        with patch('scripts.indexing_monitor.fetch', self.fixture), patch.dict(
                'os.environ', GSC_CREDENTIALS_JSON='stub'), patch('scripts.indexing_monitor.session') as api:
            with self.assertRaisesRegex(ValueError, "Pilot changed"):
                monitor.measure({"sitemaps": {}}, True, pilot)
            api.assert_not_called()

    def test_session_failure_does_not_print_credential_material(self):
        with patch('scripts.indexing_monitor.fetch', self.fixture), patch.dict(
                'os.environ', GSC_CREDENTIALS_JSON='stub'), patch('scripts.indexing_monitor.session',
                side_effect=ValueError("private material")):
            with self.assertRaises(RuntimeError) as raised:
                monitor.measure({"sitemaps": {}}, True)
        self.assertNotIn("private material", str(raised.exception))

    @patch('scripts.indexing_monitor.sleep')
    def test_pilot_keeps_anonymous_pair_status_for_before_after_comparison(self, _):
        api = Mock()
        reply = api.post.return_value
        reply.status_code = 200
        reply.json.return_value = {'inspectionResult': {'indexStatusResult': {
            'verdict': 'NEUTRAL', 'coverageState': 'Discovered - currently not indexed'}}}
        observations = []
        monitor.inspect_urls(api, [self.url], observations=observations)
        self.assertEqual(observations[0]['verdict'], 'NEUTRAL')
        self.assertIsNone(observations[0]['last_crawl_utc'])
        self.assertNotIn(self.url, str(observations))
