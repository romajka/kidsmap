"""Collections hub, guide-to-guide links and unique guide metadata (2026-11)."""
import json
import re
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from xml.etree import ElementTree

from catalog.testcases.guide_paths import guide_path
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.utils.translation import override, trans_real
from PIL import Image

from catalog import parent_guide_hub as hub
from catalog.models import GuideFolder, SiteSettings
from catalog.parent_guide_content import GUIDE_PAGES


def schemas(response):
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', response.content.decode(), re.S)
    return [json.loads(block) for block in blocks]


class ParentGuideHubTests(TestCase):
    def test_guide_pages_preload_only_their_small_icon_font(self):
        font = 'MaterialSymbolsRounded-Guides.woff2'
        for prefix in ('', '/ru', '/en'):
            for slug in (None, *GUIDE_PAGES):
                with self.subTest(prefix=prefix, slug=slug):
                    response = self.client.get(guide_path(prefix, slug))
                    self.assertContains(response, font, count=1)
                    self.assertContains(response, 'css/public_theme_guides.css', count=1)
                    self.assertNotContains(response, 'MaterialSymbolsRounded.woff2')
        path = finders.find(f'fonts/{font}')
        self.assertIsNotNone(path)
        self.assertLess(Path(path).stat().st_size, 100_000)

    def test_custom_folder_icon_keeps_the_complete_font_on_the_shelf(self):
        GuideFolder.objects.update_or_create(
            key='outings',
            defaults={'title_az': 'Sınaq', 'title_ru': 'Тест', 'title_en': 'Test', 'icon': 'skateboarding'},
        )
        response = self.client.get(guide_path('/ru'))
        self.assertContains(response, '>skateboarding</span>')
        self.assertContains(response, 'MaterialSymbolsRounded.woff2', count=1)
        self.assertContains(response, 'css/public_theme.css', count=1)
        self.assertNotContains(response, 'MaterialSymbolsRounded-Guides.woff2')

    def test_hub_renders_the_heading_and_guide_count_from_gettext(self):
        catalog = trans_real.translation('en')
        lookup = catalog.gettext

        def translated(message):
            if message == 'Parent guide hub\x04Подборки':
                self.assertEqual(trans_real.get_language(), 'en')
                return 'Test translated heading'
            return lookup(message)

        plural_lookup = catalog.ngettext

        def translated_plural(singular, plural, count):
            if singular == 'Parent guide count\x04%(count)s подборка':
                self.assertEqual(trans_real.get_language(), 'en')
                return '%(count)s test guide count'
            return plural_lookup(singular, plural, count)

        with (
            patch.object(catalog, 'gettext', side_effect=translated),
            patch.object(catalog, 'ngettext', side_effect=translated_plural),
        ):
            response = self.client.get('/en/collections/')

        self.assertContains(response, '<h1 id="hub-title">Test translated heading</h1>')
        self.assertContains(response, f'data-status>{len(GUIDE_PAGES)} test guide count</div>')
        collection = next(item for item in schemas(response) if item['@type'] == 'CollectionPage')
        self.assertEqual(collection['name'], 'Test translated heading')

    def test_hub_lists_every_guide_by_rubric_in_three_languages(self):
        cases = (
            ('', 'az', 'Seçmələr'),
            ('/ru', 'ru', 'Подборки'),
            ('/en', 'en', 'Collections'),
        )
        for prefix, language, title in cases:
            with self.subTest(language=language):
                response = self.client.get(guide_path(prefix))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'<h1 id="hub-title">{title}</h1>', html=False)
                expected_count = hub.guides_word(len(GUIDE_PAGES), language)
                self.assertContains(response, f'data-status>{expected_count}</div>')
                for slug in GUIDE_PAGES:
                    self.assertContains(response, f'href="{guide_path(prefix, slug)}"')
                shown = [rubric['key'] for rubric in response.context['hub_rubrics']]
                self.assertTrue(shown)
                self.assertNotIn('age', shown)  # no guide in this rubric yet: not rendered
                self.assertNotContains(response, 'id="rubric-age"')
                self.assertEqual(urlsplit(response.context['canonical_url']).path, guide_path(prefix))
                self.assertTrue(response.context['robots_content'].startswith('index'))

    def test_hub_structured_data_is_a_collection_with_an_item_list(self):
        response = self.client.get('/ru/podborki/')
        found = {item['@type']: item for item in schemas(response)}
        collection = found['CollectionPage']
        self.assertEqual(collection['mainEntity']['@type'], 'ItemList')
        self.assertEqual(collection['mainEntity']['numberOfItems'], len(GUIDE_PAGES))
        urls = {urlsplit(item['url']).path for item in collection['mainEntity']['itemListElement']}
        self.assertEqual(urls, {guide_path('/ru', slug) for slug in GUIDE_PAGES})
        crumbs = found['BreadcrumbList']['itemListElement']
        self.assertEqual([urlsplit(item['item']).path for item in crumbs], ['/ru/', '/ru/podborki/'])

    def test_guide_breadcrumbs_pass_through_the_hub(self):
        response = self.client.get('/ru/podborki/parki/')
        crumbs = next(item for item in schemas(response) if item['@type'] == 'BreadcrumbList')['itemListElement']
        self.assertEqual([urlsplit(item['item']).path for item in crumbs], ['/ru/', '/ru/podborki/', '/ru/podborki/parki/'])
        self.assertContains(response, '<li><a href="/ru/podborki/">', html=False)

    def test_each_guide_links_to_its_neighbours_not_to_itself(self):
        for slug in GUIDE_PAGES:
            with self.subTest(slug=slug):
                response = self.client.get(guide_path('/ru', slug))
                related = [card['slug'] for card in response.context['guide_related']]
                self.assertNotIn(slug, related)
                self.assertTrue(2 <= len(related) <= hub.RELATED_LIMIT)
                for other in related:
                    self.assertContains(response, f'class="pgh-mini" href="{guide_path("/ru", other)}"')
                self.assertContains(response, 'href="/ru/podborki/"')
        # The guide's own editorial pick comes first.
        parks = self.client.get('/ru/podborki/parki/').context['guide_related']
        self.assertEqual(parks[0]['slug'], GUIDE_PAGES['parks']['related_slug'])

    def test_afisha_link_follows_the_events_switch(self):
        settings = SiteSettings.get_solo()
        settings.events_section_enabled = False
        settings.save()
        self.assertIsNone(self.client.get('/ru/podborki/parki/').context['guide_afisha'])
        settings.events_section_enabled = True
        settings.save()
        afisha = self.client.get('/ru/podborki/parki/').context['guide_afisha']
        self.assertEqual(afisha['url'], '/ru/afisha/vyhodnye/')
        self.assertContains(self.client.get('/ru/podborki/'), 'href="/ru/afisha/vyhodnye/"')

    def test_footer_guide_images_have_thumbnail_dimensions_and_payload(self):
        page = self.client.get('/ru/podborki/')
        self.assertEqual(page.status_code, 200)
        sources = re.findall(r'<img src="/static/([^"]+)"[^>]*class="footer-guide-img"', page.content.decode())
        self.assertEqual(len(set(sources)), 5)
        thumbnails = []
        for source in sources:
            path = finders.find(source)
            self.assertIsNotNone(path, source)
            thumbnails.append(Path(path))
        self.assertLessEqual(sum(path.stat().st_size for path in thumbnails), 45_000)
        for thumbnail in thumbnails:
            with Image.open(thumbnail) as image:
                self.assertEqual(image.format, 'WEBP')
                self.assertGreaterEqual(min(image.size), 144)
                self.assertLessEqual(max(image.size), 192)

    def test_footer_marks_the_open_guide(self):
        for language, prefix in (('az', ''), ('ru', '/ru'), ('en', '/en')):
            with self.subTest(language=language):
                hub_url = guide_path(prefix)
                response = self.client.get(guide_path(prefix, 'museums'))
                self.assertContains(response, f'href="{guide_path(prefix, "museums")}" class="footer-guide-card" aria-current="page"')
                self.assertNotContains(response, f'href="{guide_path(prefix, "parks")}" class="footer-guide-card" aria-current="page"')
                self.assertContains(self.client.get(hub_url), f'class="footer-guides-all-link" href="{hub_url}" aria-current="page"')

    def test_sitemap_has_the_hub_in_every_language(self):
        sitemap = ElementTree.fromstring(self.client.get('/sitemap.xml').content)
        locs = {urlsplit(node.text).path for node in sitemap.findall('.//{*}loc')}
        for path in ('/secmeler/', '/ru/podborki/', '/en/collections/'):
            self.assertIn(path, locs)

    def test_guide_titles_and_descriptions_are_unique_per_language(self):
        # Two guides competing for one query split their ranking: keep metadata distinct.
        pages = [('__hub__', {lang: hub.hub_copy(lang) for lang in ('az', 'ru', 'en')})]
        pages.extend((slug, guide['translations']) for slug, guide in GUIDE_PAGES.items())
        for language in ('az', 'ru', 'en'):
            titles, descriptions = {}, {}
            for slug, translations in pages:
                copy = translations.get(language)
                if copy is None:
                    continue
                title = copy.get('seo_title', copy['title']).strip().lower()
                description = copy['meta_description'].strip().lower()
                self.assertNotIn(title, titles, f'{language}: {slug} repeats the title of {titles.get(title)}')
                self.assertNotIn(description, descriptions, f'{language}: {slug} repeats a description')
                self.assertLessEqual(len(copy['meta_description']), 170, f'{language}: {slug} description too long')
                titles[title] = slug
                descriptions[description] = slug

    def test_every_guide_belongs_to_a_known_rubric(self):
        keys = {rubric['key'] for rubric in hub.RUBRICS}
        for slug in GUIDE_PAGES:
            self.assertIn(hub.GUIDE_RUBRICS.get(slug, hub.DEFAULT_RUBRIC), keys, slug)
