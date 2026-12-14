from types import SimpleNamespace
from urllib.parse import urlsplit
from xml.etree import ElementTree

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import resolve, reverse
from django.utils.translation import override

from catalog.parent_guide_content import GUIDE_PAGES
from catalog.testcases.guide_paths import GUIDES, HUBS, guide_path


class GuideRoutingTests(SimpleTestCase):
    def test_translated_editorial_links_keep_independent_slugs_and_cover_type(self):
        from catalog.services.guide_urls import guide_paths
        from catalog.services.share_images import build_editorial_share_image

        guide = SimpleNamespace(slug_az='yeni-il', slug_ru='novyy-god', slug_en='new-year')
        urls = guide_paths(guide)
        self.assertEqual(urls, {
            'az': '/secmeler/yeni-il/', 'ru': '/ru/podborki/novyy-god/', 'en': '/en/collections/new-year/',
        })
        with override('ru'):
            match = resolve(urls['ru'])
            self.assertEqual(match.kwargs['slug'], 'novyy-god')
            cover = build_editorial_share_image(SimpleNamespace(LANGUAGE_CODE='ru'), match, {
                'url': 'https://example.test/illustration.jpg', 'caption': 'Зимняя прогулка',
            })
            self.assertEqual(cover['type'], 'image/jpeg')

    def test_localized_urls_reverse_and_resolve_without_queries(self):
        self.assertEqual(GUIDE_PAGES.keys(), GUIDES.keys())
        for prefix in HUBS:
            with self.subTest(prefix=prefix), override(prefix.lstrip('/') or 'az'):
                self.assertEqual(reverse('parent_guide_index'), guide_path(prefix))
                self.assertEqual(resolve(guide_path(prefix)).url_name, 'parent_guide_index')
                for slug in GUIDE_PAGES:
                    url = guide_path(prefix, slug)
                    self.assertEqual(reverse('parent_guide', kwargs={'slug': slug}), url)
                    self.assertEqual(resolve(url).kwargs['slug'], slug)
                preview = reverse('collection_preview', kwargs={'pk': 17})
                self.assertEqual(preview, prefix + '/admin/collections/17/preview/')
                self.assertEqual(resolve(preview).url_name, 'collection_preview')


@override_settings(PUBLIC_BASE_URL='', LOCAL_ANALYTICS_STORAGE_ENABLED=False)
class GuideLocalizationTests(TestCase):
    def test_all_old_urls_redirect_to_the_same_language_in_one_step(self):
        for prefix in ('', '/az', '/ru', '/en'):
            for slug in (None, *GUIDE_PAGES):
                old = prefix + '/parents/' + (slug + '/' if slug else '')
                expected = guide_path('' if prefix == '/az' else prefix, slug)
                for suffix in ('', '?from=legacy&utm_source=shared'):
                    with self.subTest(url=old+suffix):
                        self.assertRedirects(self.client.get(old+suffix), expected, status_code=301,
                                             fetch_redirect_response=False)
        self.assertEqual(self.client.post('/ru/parents/sport/').status_code, 405)
        self.assertEqual(self.client.get('/ru/parents/unpublished/').status_code, 404)
        self.assertEqual(self.client.get('/ru/podborki/parks/').status_code, 404)
        self.assertEqual(self.client.get('/en/collections/parklar/').status_code, 404)

    def test_hub_and_detail_alternates_are_the_language_switch_targets(self):
        for prefix in HUBS:
            for slug in (None, 'baku-with-kids'):
                with self.subTest(prefix=prefix, slug=slug):
                    response = self.client.get(guide_path(prefix, slug))
                    self.assertEqual(response.status_code, 200)
                    expected = {key.lstrip('/') or 'az': 'http://testserver' + guide_path(key, slug) for key in HUBS}
                    self.assertEqual(response.context['alternate_urls'], expected)
                    self.assertEqual(response.context['language_urls'], expected)
                    self.assertEqual(response.context['x_default_url'], expected['az'])
                    self.assertEqual(response.context['canonical_url'], expected[prefix.lstrip('/') or 'az'])
                    self.assertNotContains(response, '/parents/')

    def test_every_builtin_sitemap_alternate_is_localized(self):
        sitemap = ElementTree.fromstring(self.client.get('/sitemap.xml').content)
        entries = {urlsplit(item.find('{*}loc').text).path: item for item in sitemap.findall('{*}url')}
        self.assertFalse(any('/parents/' in url for url in entries))
        for slug in (None, *GUIDE_PAGES):
            expected = {prefix.lstrip('/') or 'az': guide_path(prefix, slug) for prefix in HUBS}
            expected['x-default'] = expected['az']
            for url in expected.values():
                with self.subTest(url=url):
                    links = entries[url].findall('{*}link')
                    self.assertEqual({a.get('hreflang'): urlsplit(a.get('href')).path for a in links}, expected)

    def test_only_published_collections_have_alternate_urls_and_fresh_sitemap_entries(self):
        from django.utils.timezone import localdate
        from catalog.models import GuideCollection, GuideFolder

        folder = GuideFolder.objects.create(key='winter', title_az='Qış', title_ru='Зима', title_en='Winter')
        guide = GuideCollection.objects.create(
            folder=folder, slug_az='yeni-il', slug_ru='novyy-god', slug_en='new-year',
            title_az='Yeni il', title_ru='Новый год', title_en='New Year',
            intro_az='Bayram', intro_ru='Праздник', intro_en='Holiday',
        )
        expected = {'az': '/secmeler/yeni-il/', 'ru': '/ru/podborki/novyy-god/', 'en': '/en/collections/new-year/'}
        for published in (False, True, False):
            guide.is_published = published
            guide.save()
            sitemap = ElementTree.fromstring(self.client.get('/sitemap.xml').content)
            entries = {urlsplit(item.find('{*}loc').text).path: item for item in sitemap.findall('{*}url')}
            self.assertFalse(any('/preview/' in url for url in entries))
            for lang, url in expected.items():
                with self.subTest(lang=lang, published=published):
                    if not published:
                        self.assertNotIn(url, entries)
                        self.assertEqual(self.client.get(url).status_code, 404)
                        continue
                    self.assertIn(url, entries)
                    self.assertEqual(entries[url].find('{*}lastmod').text[:10], localdate(guide.updated_at).isoformat())
                    alternates = {link.get('hreflang'): urlsplit(link.get('href')).path
                                  for link in entries[url].findall('{*}link')}
                    self.assertEqual(alternates, {**expected, 'x-default': expected['az']})
                    page = self.client.get(url)
                    self.assertEqual(page.status_code, 200)
                    self.assertEqual(page.context['language_urls'],
                                     {code: 'http://testserver' + path for code, path in expected.items()})

    @override_settings(PAGE_CACHE_ENABLED=True, PAGE_CACHE_DEPLOY_SHA='a' * 40, CSRF_COOKIE_NAME='csrftoken')
    def test_only_builtin_guides_can_use_anonymous_html_cache(self):
        from unittest.mock import patch
        from django.contrib.auth.models import AnonymousUser
        from django.test import RequestFactory
        from catalog.services.anonymous_page_cache import page_key

        with override('ru'), patch('catalog.services.anonymous_page_cache.transaction.get_connection') as connection:
            connection.return_value.get_autocommit.return_value = True
            for url, cacheable in (('/ru/podborki/novyy-god/', False), ('/ru/podborki/parki/', True),
                                    ('/ru/admin/collections/17/preview/', False)):
                request = RequestFactory().get(url)
                request.resolver_match = resolve(url)
                request.LANGUAGE_CODE = 'ru'
                request.user = AnonymousUser()
                request.session = SimpleNamespace(modified=False, is_empty=lambda: True)
                self.assertEqual(bool(page_key(request)), cacheable, url)
