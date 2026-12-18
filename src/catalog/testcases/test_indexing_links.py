from unittest.mock import patch

from django.test import TestCase
from django.utils.translation import override

from catalog.models import Place
from catalog.testcases.utils import create_quality_place, main_photo_upload


class CollectionLinkTests(TestCase):
    path = '/catalog/kruzhki-v-baku/'

    @classmethod
    def setUpTestData(cls):
        def venue(i, **overrides):
            return create_quality_place(
                name=f'Example studio {i}', name_az=f'Sınaq studiyası {i}',
                name_en=f'Studio {i}', name_ru=f'Мастерская {i}',
                description_ru='Занятия по театральному искусству в детской студии.',
                description_en='A supervised theatre workshop for children.',
                photo=main_photo_upload() if i <= 3 else "", **overrides,
            )
        cls.first = venue(1)
        for i in range(2, 28):
            venue(i)
        cls.deep = venue(28)
        cls.outside = venue(29, district='ganja', address='Gəncə', lat=None, lng=None)
        cls.draft = venue(30, status=Place.STATUS_DRAFT)
        cls.control = venue(31)

    def test_editorial_links_reach_deep_public_translations_without_changing_photo_cards(self):
        # Use a real reserved URL also for the unpublished row, as after moderation.
        self.draft.status = Place.STATUS_PUBLISHED
        self.draft.save()
        Place.objects.filter(pk=self.draft.pk).update(status=Place.STATUS_DRAFT)
        slugs = [p.public_slug_az for p in (self.deep, self.first, self.outside, self.draft)]
        with patch('catalog.controllers.seo_controller.COLLECTION_PICKS', {'kruzhki-v-baku': slugs}):
            for lang, prefix in [('az', ''), ('ru', '/ru'), ('en', '/en')]:
                with self.subTest(lang=lang), override(lang):
                    response = self.client.get(prefix + self.path)
                    self.assertContains(response, f'href="{self.deep.get_absolute_url()}"', count=1)
                    self.assertContains(response, f'href="{self.first.get_absolute_url()}"', count=1)
                    for item in (self.draft, self.outside, self.control):
                        self.assertNotContains(response, f'href="{item.get_absolute_url()}"')
                    self.assertContains(response, 'class="seo-featured-places__item"', count=3)

    def test_missing_translation_or_unpublished_pick_has_no_link_or_empty_list(self):
        with patch('catalog.controllers.seo_controller.COLLECTION_PICKS',
                        {'kruzhki-v-baku': [self.deep.public_slug_az]}):
            Place.objects.filter(pk=self.deep.pk).update(description_en='')
            self.assertNotContains(self.client.get('/en' + self.path), 'seo-more-places')
            self.assertContains(self.client.get(self.path), 'seo-more-places')
            Place.objects.filter(pk=self.deep.pk).update(is_active=False)
            self.assertNotContains(self.client.get(self.path), 'seo-more-places')

    def test_thematic_page_applies_its_own_category_to_city_picks(self):
        with patch('catalog.controllers.seo_controller.COLLECTION_PICKS',
                   {'kruzhki-v-baku': [self.deep.public_slug_az]}):
            courses = self.client.get('/catalog/kursy-dlya-detey-v-baku/')
            sport = self.client.get('/catalog/sportivnye-sekcii-v-baku/')
            self.assertContains(courses, 'seo-more-places')
            self.assertNotContains(sport, 'seo-more-places')

    def test_dynamic_landing_does_not_claim_the_settings_timestamp(self):
        import xml.etree.ElementTree as ET

        entries = ET.fromstring(self.client.get('/sitemap.xml').content)
        landings = [item for item in entries if item.findtext('{*}loc').endswith(self.path)]
        self.assertEqual(len(landings), 3)
        for entry in landings:
            self.assertIsNone(entry.find('{*}lastmod'))

    def test_landing_skips_missing_images_and_only_resolves_three_visible_images(self):
        from catalog.services.responsive_images import responsive_image

        Place.objects.filter(pk=self.first.pk).update(photo='places/missing-on-disk.jpg')
        for i in range(4, 10):
            create_quality_place(name=f'Photo {i}', photo=main_photo_upload())
        with patch('catalog.controllers.seo_controller.responsive_image', wraps=responsive_image) as image:
            response = self.client.get(self.path)
        cards = response.context['seo_featured_places']
        self.assertEqual(len(cards), 3)
        self.assertNotIn(self.first.pk, [card['id'] for card in cards])
        self.assertEqual(image.call_count, 4)

    def test_one_language_check_per_venue_and_fresh_for_next_generation(self):
        from types import SimpleNamespace

        from catalog.services.public_languages import available_languages
        from catalog.sitemaps import PlaceSitemap

        sitemap = PlaceSitemap()
        site = SimpleNamespace(domain="testserver")
        with patch("catalog.sitemaps.available_languages", wraps=available_languages) as reader:
            urls = sitemap.get_urls(site=site, protocol="http")
        self.assertEqual(reader.call_count, sitemap.items().count())
        self.assertTrue(any("/en/place/" + self.deep.public_slug_en + "/" in row["location"] for row in urls))
        Place.objects.filter(pk=self.deep.pk).update(description_en='')
        next_urls = sitemap.get_urls(site=site, protocol="http")
        self.assertEqual(len(next_urls), len(urls) - 1)
        self.assertFalse(any("/en/place/" + self.deep.public_slug_en + "/" in row["location"] for row in next_urls))
