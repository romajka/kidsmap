"""Preview images describe public page content, never a fabricated venue photo."""

import json
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import urljoin

from PIL import Image
from catalog.testcases.guide_paths import guide_path
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from catalog.models import Category, Event, SiteSettings
from catalog.services.responsive_images import responsive_image
from catalog.testcases.test_parent_guide_images import ImageMarkup
from catalog.testcases.utils import create_quality_place


@override_settings(PUBLIC_BASE_URL='', LOCAL_ANALYTICS_STORAGE_ENABLED=False)
class SearchPreviewTests(TestCase):
    def setUp(self):
        media = TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(MEDIA_ROOT=media.name)
        override.enable()
        self.addCleanup(override.disable)

    def place(self, **kwargs):
        data = BytesIO()
        Image.new('RGB', (1280, 960), 'green').save(data, 'WEBP')
        return create_quality_place(photo=SimpleUploadedFile('venue.webp', data.getvalue(),
            content_type='image/webp'), **kwargs)

    def base(self, route, **context):
        request = RequestFactory().get('/ru/example/')
        request.LANGUAGE_CODE = 'ru'
        request.session = {}
        request.user = AnonymousUser()
        request.resolver_match = SimpleNamespace(url_name=route)
        return ImageMarkup(render_to_string('base.html', context, request=request))

    def assert_preview(self, markup, url):
        self.assertEqual(markup.meta.get('og:image'), url)
        self.assertEqual(markup.meta.get('twitter:image'), url)
        self.assertTrue(markup.meta.get('og:image:alt'))
        webpage = next(row for row in markup.schemas if row.get('@type') == 'WebPage')
        self.assertEqual(webpage['primaryImageOfPage']['url'], url)

    def test_place_without_a_photo_does_not_claim_the_site_logo_as_its_image(self):
        place = create_quality_place(photo='', cover_photo='')
        response = self.client.get(f'/ru/place/{place.pk}/', follow=True)
        self.assertEqual(response.status_code, 200)
        parsed = ImageMarkup(response.content.decode())
        self.assertNotIn('og:image', parsed.meta)
        self.assertNotIn('twitter:image', parsed.meta)
        business = next(row for row in parsed.schemas if row.get('@type') == 'LocalBusiness')
        self.assertNotIn('image', business)

    def test_place_photo_agrees_with_webpage_and_social_metadata(self):
        place = self.place(name_ru='Место "&" для семьи')
        for prefix in ('', '/ru', '/en'):
            with self.subTest(prefix=prefix):
                response = self.client.get(f'{prefix}/place/{place.pk}/', follow=True)
                self.assertEqual(response.status_code, 200)
                parsed = ImageMarkup(response.content.decode())
                self.assert_preview(parsed, 'http://testserver' + responsive_image(place.photo)['src'])

    def assert_social_cover(self, markup, asset, origin='http://testserver', *, jpeg_first=False):
        url = origin + '/static/' + asset
        jpeg_url = url.removesuffix('.webp') + '.jpg'
        image_urls = [jpeg_url, url] if jpeg_first else [url, jpeg_url]
        image_types = ['image/jpeg', 'image/webp'] if jpeg_first else ['image/webp', 'image/jpeg']
        self.assertEqual(markup.meta_values.get('og:image'), image_urls)
        self.assertEqual(markup.meta_values.get('twitter:image'), [url])
        self.assertEqual(markup.meta_values.get('og:image:type'), image_types)
        self.assertEqual(markup.meta_values.get('og:image:width'), ['1200', '1200'])
        self.assertEqual(markup.meta_values.get('og:image:height'), ['630', '630'])
        self.assertEqual(markup.meta.get('twitter:card'), 'summary_large_image')
        alt = markup.meta.get('og:image:alt')
        self.assertTrue(alt)
        self.assertEqual(markup.meta_values['og:image:alt'], [alt, alt])
        self.assertEqual(markup.meta_values['twitter:image:alt'], [alt])

    def test_catalog_keeps_its_own_cover_with_results_filters_and_no_results(self):
        place = self.place(name_ru='Фотография из подборки', category='FUN')
        for prefix in ('', '/ru', '/en'):
            for path, query in (
                ('catalog/', {}), ('catalog/', {'category': 'FUN'}),
                ('catalog/', {'q': 'nonexistent-preview-fixture'}),
                ('catalog/', {'sort': 'reviews_desc', 'page': 2}), ('catalog/new/', {}),
            ):
                with self.subTest(prefix=prefix, path=path, query=query):
                    response = self.client.get(f'{prefix}/{path}', query, follow=True)
                    self.assertEqual(response.status_code, 200)
                    self.assert_social_cover(ImageMarkup(response.content.decode()), 'img/share/catalog.webp')
                    if not query and path == 'catalog/':
                        self.assertContains(response, responsive_image(place.photo)['src'])

    @override_settings(PUBLIC_BASE_URL='https://kidsmap.az')
    def test_home_shares_the_family_cover_in_every_language(self):
        asset_path = 'img/home/share-family-map.webp'
        image_url = 'https://kidsmap.az/static/' + asset_path
        for path, alt in (
            ('/', 'Uşaqlar valideynləri ilə Bakı xəritəsində ailəvi gəzinti marşrutu seçirlər.'),
            ('/ru/', 'Дети с родителями выбирают маршрут для семейной прогулки на карте Баку.'),
            ('/en/', 'Children and their parents use a map of Baku to plan a family outing.'),
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                markup = ImageMarkup(response.content.decode())
                self.assert_preview(markup, image_url)
                self.assert_social_cover(markup, asset_path, origin='https://kidsmap.az')
                self.assertEqual(markup.meta.get('og:image:alt'), alt)

        cover_path = finders.find(asset_path)
        self.assertIsNotNone(cover_path)
        with Image.open(cover_path) as cover:
            self.assertEqual(cover.format, 'WEBP')
            self.assertEqual(cover.size, (1200, 630))

    def test_text_only_and_private_pages_do_not_advertise_a_generic_image(self):
        for url in ('/ru/privacy/', '/ru/auth/login/'):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                parsed = ImageMarkup(response.content.decode())
                self.assertNotIn('og:image', parsed.meta)
                self.assertEqual(parsed.meta.get('twitter:card'), 'summary')

    def test_shared_detail_contract_handles_absolute_cdn_urls_and_missing_photos(self):
        for route in ('event_detail', 'specialist_detail', 'organization_detail', 'activity_detail'):
            with self.subTest(route=route):
                parsed = self.base(route, seo_image_url='https://cdn.example.test/photo.webp',
                    seo_title='Название "&" </script>', meta_description='Описание')
                self.assert_preview(parsed, 'https://cdn.example.test/photo.webp')
                self.assertNotIn('og:image', self.base(route, seo_image_url='').meta)

    def test_directory_covers_ignore_result_photos(self):
        photo = SimpleNamespace(url='/media/visible.webp')
        cases = (
            ('organization_list', 'organizations', {'cards': [{'photos': [{'url': photo.url}]}]}),
            ('specialist_list', 'specialists', {'specialists': [
                SimpleNamespace(photo=photo, has_valid_photo=True, name='Visible educator')
            ]}),
        )
        for route, topic, context in cases:
            with self.subTest(route=route):
                self.assert_social_cover(self.base(route, **context), f'img/share/{topic}.webp')
                self.assert_social_cover(self.base(route), f'img/share/{topic}.webp')

    def test_public_sections_and_specialist_collections_have_covers_in_each_language(self):
        site = SiteSettings.get_solo()
        site.specialists_section_enabled = True
        site.organizations_section_enabled = True
        site.save(update_fields=['specialists_section_enabled', 'organizations_section_enabled'])
        collection_topics = {
            'tutors-baku': 'specialists', 'english-teachers-baku': 'specialists',
            'math-tutors-baku': 'specialists', 'online-tutors': 'online',
            'school-prep-baku': 'courses', 'primary-school-teachers-baku': 'courses',
            'speech-therapists-baku': 'support', 'child-psychologists-baku': 'support',
        }
        paths = {
            'about/': 'img/home/share-family-map.webp',
            'faq/': 'img/home/share-family-map.webp',
            'contacts/': 'img/home/share-family-map.webp',
            'add-place/': 'img/home/share-family-map.webp',
            'reviews/': 'img/home/share-family-map.webp',
            'place-reviews/': 'img/home/share-family-map.webp',
            'organizations/': 'img/share/organizations.webp',
            'specialists/': 'img/share/specialists.webp',
        }
        paths.update({
            f'specialists/collections/{slug}/': f'img/share/{topic}.webp'
            for slug, topic in collection_topics.items()
        })
        for prefix in ('', '/ru', '/en'):
            hub = guide_path(prefix).removeprefix(prefix + '/')
            for path, asset in {**paths, hub: 'img/share/guides.webp'}.items():
                with self.subTest(prefix=prefix, path=path):
                    response = self.client.get(f'{prefix}/{path}')
                    self.assertEqual(response.status_code, 200)
                    self.assert_social_cover(
                        ImageMarkup(response.content.decode()), asset,
                        jpeg_first=(prefix, path) == ('/ru', 'organizations/'),
                    )

    @override_settings(DEBUG=False)
    def test_a_missing_collection_has_no_share_cover(self):
        response = self.client.get('/ru/catalog/nonexistent-preview-fixture/')
        self.assertEqual(response.status_code, 404)
        self.assertNotIn('og:image', ImageMarkup(response.content.decode()).meta)

    def test_event_suggestion_links_use_the_localized_afisha_cover(self):
        for language, path in (
            ('az', '/tedbirler/suggest/'), ('ru', '/ru/afisha/suggest/'), ('en', '/en/events/suggest/'),
        ):
            with self.subTest(language=language):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assert_social_cover(ImageMarkup(response.content.decode()), f'img/events/share-{language}.webp')

    def test_catalog_landing_assets_match_all_builtin_topics(self):
        topics = {
            'kruzhki-v-baku': 'catalog',
            'kruzhki-v-azerbaydzhane': 'catalog',
            'kursy-dlya-detey-v-baku': 'courses',
            'sportivnye-sekcii-v-baku': 'sport',
            'dzudo-dlya-detey-v-baku': 'judo',
            'tvorcheskie-kruzhki-v-baku': 'art',
            'programmirovanie-dlya-detey-baku': 'tech',
        }
        for prefix in ('', '/ru', '/en'):
            for slug, topic in topics.items():
                with self.subTest(prefix=prefix, topic=topic):
                    response = self.client.get(f'{prefix}/catalog/{slug}/')
                    self.assertEqual(response.status_code, 200)
                    self.assert_social_cover(ImageMarkup(response.content.decode()), f'img/share/{topic}.webp')
                    if prefix == '/en':
                        with Image.open(finders.find(f'img/share/{topic}.webp')) as image:
                            self.assertEqual((image.format, image.size), ('WEBP', (1200, 630)))

    def test_afisha_hero_offers_a_lighter_candidate_for_high_density_phones(self):
        site = SiteSettings.get_solo()
        site.events_section_enabled = True
        site.save(update_fields=['events_section_enabled'])
        for path in ('/tedbirler/', '/ru/afisha/', '/en/events/'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                page = ImageMarkup(response.content.decode())
                hero, = [img for img in page.images if 'km-afisha-hero__art' in img.get('class', '').split()]
                variants = {}
                for candidate in hero['srcset'].split(','):
                    url, width = candidate.split()
                    asset = Path(finders.find(url.removeprefix('/static/')))
                    with Image.open(asset) as image:
                        self.assertEqual(image.format, 'WEBP')
                        self.assertEqual(width, f'{image.width}w')
                        variants[image.width] = asset.stat().st_size
                self.assertIn(480, variants)
                self.assertIn(1429, variants)
                # A 430px viewport at 3x needs 710 physical pixels for the 55vw slot.
                chosen = min(w for w in variants if w >= 710)
                self.assertLess(variants[chosen], variants[1429] * 0.6)
                self.assertEqual(hero['fetchpriority'], 'high')
                self.assertNotEqual(hero.get('loading'), 'lazy')
                self.assertContains(response, f'imagesrcset="{hero["srcset"]}"', count=1)
                self.assertContains(response, f'imagesizes="{hero["sizes"]}"', count=1)
                for query in ({'view': 'calendar'}, {'q': 'theatre'}):
                    self.assertNotContains(self.client.get(path, query), 'family-afisha')

    @override_settings(PUBLIC_BASE_URL='https://kidsmap.az')
    def test_events_landing_shares_one_branded_cover_in_every_language_and_view(self):
        site = SiteSettings.get_solo()
        site.events_section_enabled = True
        site.save(update_fields=['events_section_enabled'])
        category = Category.objects.create(code='share-preview', name_az='Share preview')
        start = timezone.now() + timedelta(days=1)
        event = Event.objects.create(
            name='Share preview fixture', category=category, status=Event.STATUS_PUBLISHED,
            start_datetime=start, end_datetime=start + timedelta(hours=1),
            photo='events/share-preview-fixture.jpg',
        )
        for language, prefix, alt in (
            ('az', '/tedbirler', 'KidsMap. Uşaqlar üçün afişa. Bakıda açıq havada ailəvi tədbirin illüstrasiyası.'),
            ('ru', '/ru/afisha', 'KidsMap. Афиша для детей. Иллюстрация семейного события под открытым небом в Баку.'),
            ('en', '/en/events', 'KidsMap. Kids’ events. Illustration of an outdoor family event in Baku.'),
        ):
            asset_path = f'img/events/share-{language}.webp'
            for query in ({}, {'view': 'calendar'}, {'q': 'missing-preview-fixture'}):
                with self.subTest(prefix=prefix, query=query):
                    response = self.client.get(f'{prefix}/', query)
                    self.assertEqual(response.status_code, 200)
                    parsed = ImageMarkup(response.content.decode())
                    self.assert_social_cover(parsed, asset_path, origin='https://kidsmap.az')
                    self.assertEqual(parsed.meta.get('og:image:alt'), alt)
                    if not query:
                        original_image = next(row for row in parsed.schemas
                                              if row.get('@type') == 'WebPage')['primaryImageOfPage']
                        illustration = next((img for img in parsed.images if 'km-afisha-hero__art' in img.get('class', '').split()), None)
                        self.assertIsNotNone(illustration, 'The hub needs a visible, stable editorial illustration.')
                        self.assertEqual(original_image['url'], urljoin('https://kidsmap.az', illustration['src']))
                        self.assertNotEqual(original_image['url'], 'https://kidsmap.az' + event.photo.url)
                        self.assertEqual(original_image['caption'], illustration['alt'])
                        self.assertTrue(finders.find(illustration['src'].removeprefix('/static/')))
                    self.assertFalse(any(img.get('src') == '/static/' + asset_path
                                         for img in parsed.images))
            with self.subTest(asset=asset_path):
                path = finders.find(asset_path)
                self.assertIsNotNone(path)
                with Image.open(path) as asset:
                    self.assertEqual(asset.format, 'WEBP')
                    self.assertEqual(asset.size, (1200, 630))

    def test_landing_photos_follow_public_category_filters_in_all_languages(self):
        from catalog.models import CatalogContentSettings
        from catalog.testcases.test_seo_landing_visibility import SeoLandingIndexabilityTests
        settings = CatalogContentSettings.get_solo()
        settings.seo_pages_json = {lang: {'photo-selection':
            SeoLandingIndexabilityTests._page(title='Family selection', catalog_query='?category=FUN')}
            for lang in ('az', 'ru', 'en')}
        settings.save(update_fields=['seo_pages_json', 'updated_at'])
        matching = self.place(category='FUN', name_ru='Подходящее место')
        other = self.place(category='EDU', name_ru='Другая категория')
        hidden = self.place(category='FUN', status='draft')
        for prefix in ('', '/ru', '/en'):
            response = self.client.get(f'{prefix}/catalog/photo-selection/')
            self.assertEqual(response.status_code, 200)
            markup = ImageMarkup(response.content.decode())
            self.assert_social_cover(markup, 'img/share/catalog.webp')
            webpage = next(row for row in markup.schemas if row.get('@type') == 'WebPage')
            self.assertEqual(webpage['primaryImageOfPage']['url'], 'http://testserver' + responsive_image(matching.photo)['src'])
            self.assertContains(response, responsive_image(matching.photo)['src'])
            self.assertNotContains(response, responsive_image(other.photo)['src'])
            self.assertNotContains(response, responsive_image(hidden.photo)['src'])
        matching.photo.delete(save=True)
        empty = self.client.get('/ru/catalog/photo-selection/')
        self.assert_social_cover(ImageMarkup(empty.content.decode()), 'img/share/catalog.webp')
        self.assertNotContains(empty, 'class="seo-featured-places"')
