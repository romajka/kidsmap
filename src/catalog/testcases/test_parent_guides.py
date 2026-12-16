import json
import re
from unittest.mock import patch
from xml.etree import ElementTree

from django.db import connection
from catalog.testcases.guide_paths import guide_path
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils.translation import override, pgettext
from catalog.models import Activity, OfferingGroup, Place, Subcategory
from catalog.parent_guide_content import GUIDE_PAGES
from catalog.testcases.utils import create_quality_place


@override_settings(PUBLIC_BASE_URL='', LOCAL_ANALYTICS_STORAGE_ENABLED=False)
class ParentGuideTests(TestCase):
    def test_guide_uses_translated_navigation_and_retains_editorial_labels(self):
        for language, prefix, empty, catalog_label in (
            ('az', '', 'Hələ məkan əlavə edilməyib', 'Əyləncə kataloqu'),
            ('ru', '/ru', 'Здесь пока нет мест', 'Каталог развлечений'),
            ('en', '/en', 'No places added yet', 'Browse entertainment'),
        ):
            with self.subTest(language=language), override(language):
                response = self.client.get(guide_path(prefix, 'sport'))
                self.assertContains(response, empty)
                self.assertEqual(
                    response.context['guide']['empty_title'],
                    pgettext('Parent guide navigation', 'Здесь пока нет мест'),
                )
                family_guide = self.client.get(guide_path(prefix, 'baku-with-kids'))
                self.assertContains(family_guide, catalog_label)

    def test_unpublished_guide_does_not_invent_a_publication_date(self):
        with patch.dict(GUIDE_PAGES['baku-with-kids'], published=None, updated='2026-10-26'):
            response = self.client.get('/ru/podborki/baku-s-detmi/')
        self.assertEqual(response.status_code, 200)
        schemas = [json.loads(value) for value in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', response.content.decode(), re.S)]
        article = next(value for value in schemas if value.get('@type') == 'Article')
        self.assertNotIn('datePublished', article)
        self.assertEqual(article['dateModified'], '2026-10-26')

    def test_first_publication_date_survives_later_edits_and_sitemap_tracks_update(self):
        for updated in ('2026-10-22', '2026-10-23'):
            with self.subTest(updated=updated), patch.dict(
                GUIDE_PAGES['baku-with-kids'], published='2026-10-21', updated=updated
            ):
                response = self.client.get('/ru/podborki/baku-s-detmi/')
                self.assertEqual(response.status_code, 200)
                schemas = [json.loads(value) for value in re.findall(
                    r'<script type="application/ld\+json">(.*?)</script>', response.content.decode(), re.S)]
                article = next(value for value in schemas if value.get('@type') == 'Article')
                self.assertEqual(article['datePublished'], '2026-10-21')
                self.assertEqual(article['dateModified'], updated)
                self.assertEqual(response.context['guide']['updated'].isoformat(), updated)
                sitemap = ElementTree.fromstring(self.client.get('/sitemap.xml').content)
                namespace = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
                entry = next(item for item in sitemap.findall('s:url', namespace)
                    if item.find('s:loc', namespace).text == 'http://testserver/ru/podborki/baku-s-detmi/')
                self.assertEqual(entry.find('s:lastmod', namespace).text[:10], updated)

    def test_homepages_link_to_both_parent_guides(self):
        for prefix in ('', '/ru', '/en'):
            response = self.client.get(prefix + '/')
            for slug in ('sport', 'baku-with-kids'):
                with self.subTest(prefix=prefix, slug=slug):
                    self.assertContains(response, f'href="{guide_path(prefix, slug)}"')

    def test_empty_topic_preserves_copy_and_only_links_after_publication(self):
        from django.utils.html import escape
        subcategory = Subcategory.active.get(code='football')
        place = create_quality_place(category='SPRT', subcategory=subcategory, status=Place.STATUS_DRAFT)
        for status, has_matches in ((Place.STATUS_DRAFT, False), (Place.STATUS_PUBLISHED, True)):
            Place.objects.filter(pk=place.pk).update(status=status)
            for prefix in ('', '/ru', '/en'):
                with self.subTest(prefix=prefix, status=status):
                    response = self.client.get(guide_path(prefix, 'sport'))
                    topic = next(t for t in response.context['guide_topics'] if t['key'] == 'football')
                    self.assertContains(response, topic['title'])
                    url = f'{prefix}/catalog/?category=SPRT&district=baku&subcategory={subcategory.pk}'
                    self.assertEqual(topic['url'], url if has_matches else None)
                    self.assertEqual(f'href="{escape(url)}"' in response.content.decode(), has_matches)

    def test_empty_shortcuts_remain_absent_until_places_are_public(self):
        park = create_quality_place(category='parks-playgrounds', status=Place.STATUS_DRAFT)
        for status, show_park in ((Place.STATUS_DRAFT, False), (Place.STATUS_PUBLISHED, True)):
            Place.objects.filter(pk=park.pk).update(status=status)
            choices = self.client.get('/ru/podborki/baku-s-detmi/').context['guide_quick_choices']
            self.assertEqual('parks' in [choice['key'] for choice in choices], show_park)
            self.assertIn('rain', [choice['key'] for choice in choices])

    def test_topic_examples_use_current_public_localized_cards_and_disappear_if_ineligible(self):
        from django.utils.html import escape
        from catalog.services.place_urls import place_path_for_language
        gymnastics = create_quality_place(pk=31, category='SPRT', name_ru='Детская гимнастика',
            name_en='Children’s gymnastics', name_az='Uşaq gimnastikası')
        swimming = create_quality_place(pk=398, category='water-leisure', name_ru='Бассейн для детей')
        examples = [('sport', 'gymnastics', gymnastics), ('sport', 'swimming', swimming),
            ('museums', 'history', create_quality_place(pk=377, category='museums-culture')),
            ('play-centers', 'centres', create_quality_place(pk=361, category='FUN',
                subcategory=Subcategory.active.get(code='kids-play-centers')))]
        for guide, key, place in examples:
            for language, prefix in [('az', ''), ('ru', '/ru'), ('en', '/en')]:
                with self.subTest(guide=guide, key=key, language=language):
                    response = self.client.get(guide_path(prefix, guide))
                    topic = next(t for t in response.context['guide_topics'] if t['key'] == key)
                    example = topic.get('example') or {}
                    self.assertEqual(example.get('url'), place_path_for_language(place, language))
                    sections = re.findall(
                        r'<section [^>]*aria-labelledby="guide-topic-[0-9]+"[^>]*>(.*?)</section>',
                        response.content.decode(), re.S)
                    section = next(html for html in sections if f">{escape(topic['title'])}</h" in html)
                    self.assertIn(f'href="{example["url"]}"', section)
                    self.assertIn(escape(example['name']), section)
                    if key == 'gymnastics':
                        self.assertIsNone(topic['url'])
        Place.objects.filter(pk=gymnastics.pk).update(status=Place.STATUS_DRAFT)
        Place.objects.filter(pk=swimming.pk).update(district='ganja')
        response = self.client.get('/ru/podborki/sport/')
        for topic in response.context['guide_topics']:
            self.assertFalse(topic.get('example'))
        self.assertNotContains(response, place_path_for_language(gymnastics, 'ru'))
        self.assertNotContains(response, place_path_for_language(swimming, 'ru'))

    def test_day_out_shortcuts_preserve_format_and_never_open_all_baku(self):
        from urllib.parse import parse_qs, urlsplit
        create_quality_place(category='parks-playgrounds')
        create_quality_place(category='museums-culture')
        response = self.client.get('/ru/podborki/baku-s-detmi/')
        params = parse_qs(urlsplit(response.context['guide_catalog_url']).query)
        self.assertEqual(params.get('category'), ['FUN'])
        self.assertEqual(params.get('district'), ['baku'])
        choices = {item['key']: item for item in response.context['guide_quick_choices']}
        self.assertEqual(parse_qs(urlsplit(choices['parks']['url']).query)['category'], ['parks-playgrounds'])
        self.assertEqual(parse_qs(urlsplit(choices['museums']['url']).query)['category'], ['museums-culture'])
        self.assertEqual(choices['rain']['url'], '#guide-faq-rain')
        self.assertContains(response, 'id="guide-faq-rain" open')

    @override_settings(PAGE_CACHE_ENABLED=False)
    def test_family_topic_reuses_matching_ids_for_count_and_recommendations(self):
        parks = [create_quality_place(name=f'Synthetic park {index}', category='parks-playgrounds')
                 for index in range(7)]
        create_quality_place(category='parks-playgrounds', status=Place.STATUS_DRAFT)

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get('/ru/podborki/baku-s-detmi/')

        self.assertEqual(response.status_code, 200)
        topic = next(topic for topic in response.context['guide_topics'] if topic['key'] == 'parks')
        self.assertEqual(topic['count'], 7)
        self.assertEqual(topic['place_ids'], [park.pk for park in parks[:0:-1]])
        self.assertEqual(topic['choice_ids'], [park.pk for park in parks])
        repeated_lookups = [
            query['sql'] for query in queries
            if query['sql'].startswith('SELECT DISTINCT "catalog_place"."id"')
            and 'ORDER BY "catalog_place"."updated_at" DESC' in query['sql']
            and query['sql'].endswith('LIMIT 6')
        ]
        self.assertEqual(len(repeated_lookups), 0, 'Family topics already need all matching IDs')

    @override_settings(PAGE_CACHE_ENABLED=False)
    def test_family_topics_share_visibility_and_keep_offer_membership(self):
        place = create_quality_place(name='Interactive museum fixture', category='ART')
        science = Subcategory.active.get(code='science-interactive-museums')
        for category, subcategory in (('museums-culture', science), ('parks-playgrounds', None)):
            activity = Activity.objects.create(
                place=place, name_az='Synthetic visit', category_id=category,
                subcategory=subcategory, status='published',
            )
            OfferingGroup.objects.create(activity=activity, name_az='Synthetic group')
        create_quality_place(category='museums-culture', subcategory=science, city='ganja',
                             district='ganja', address='Synthetic Ganja', lat=None, lng=None)
        create_quality_place(category='museums-culture', subcategory=science, status=Place.STATUS_DRAFT)

        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(guide_path('/ru', 'baku-with-kids'))

        self.assertEqual(response.status_code, 200)
        topics = {topic['key']: topic for topic in response.context['guide_topics']}
        for key in ('parks', 'museums', 'science'):
            self.assertEqual(topics[key]['count'], 1)
            self.assertEqual(topics[key]['choice_ids'], [place.pk])
            self.assertEqual(topics[key]['place_ids'], [place.pk])
        self.assertIsNone(topics['play-centers']['url'])
        visibility_scans = [
            query for query in queries
            if 'FROM "catalog_place"' in query['sql'] and 'FROM "catalog_placescheduleday"' in query['sql']
        ]
        self.assertLessEqual(len(visibility_scans), 2, 'At most one visibility scan for topics and one for cards')

    @override_settings(PAGE_CACHE_ENABLED=False)
    def test_family_topics_match_catalog_when_venue_and_group_categories_differ(self):
        from catalog.services.content_quality import public_place_queryset
        from catalog.services.filtering import PlaceListFilters

        science = Subcategory.active.get(code='science-interactive-museums')
        play = Subcategory.active.get(code='kids-play-centers')
        venue = create_quality_place(category='museums-culture', subcategory=science)
        activity = Activity.objects.create(
            place=venue, status='published', name_az='Synthetic play',
            program_snapshot={'category_id': 'FUN', 'subcategory_id': str(play.pk)},
        )
        OfferingGroup.objects.create(activity=activity, name_az='Synthetic group')
        for direct in (False, True):
            with self.subTest(direct=direct):
                Place.objects.filter(pk=venue.pk).update(age_varies_by_program=direct)
                topics = self.client.get(guide_path('/ru', 'baku-with-kids')).context['guide_topics']
                for topic in topics:
                    subcategory = Subcategory.active.filter(code=topic.get('subcategory')).first()
                    filters = PlaceListFilters(
                        category=topic['category'], district='baku',
                        subcategory=str(subcategory.pk) if subcategory else '',
                    )
                    matches = filters.apply(public_place_queryset(Place.objects.all()))
                    self.assertEqual(topic['choice_ids'], list(matches.values_list('pk', flat=True)), topic['key'])
                expected = {'play-centers', 'science', 'museums'} if direct else {'play-centers'}
                self.assertEqual({topic['key'] for topic in topics if topic['count']}, expected)

    def test_rain_answer_links_only_to_current_public_indoor_places(self):
        museum = create_quality_place(name='Indoor museum fixture', category='museums-culture')
        play = create_quality_place(name='Indoor play fixture', category='FUN',
            subcategory=Subcategory.active.get(code='kids-play-centers'))
        create_quality_place(name='Outdoor park fixture', category='parks-playgrounds')
        create_quality_place(name='Private indoor fixture', category='museums-culture', status=Place.STATUS_DRAFT)
        response = self.client.get('/ru/podborki/baku-s-detmi/')
        self.assertTrue(any('guide_faq' in context for context in response.context))
        answer = next(item for item in response.context['guide_faq'] if item.get('key') == 'rain')
        self.assertEqual({item['id'] for item in answer['places']}, {museum.pk, play.pk})
        Place.objects.filter(pk=museum.pk).update(status=Place.STATUS_DRAFT)
        answer = next(item for item in self.client.get('/ru/podborki/baku-s-detmi/').context['guide_faq'] if item.get('key') == 'rain')
        self.assertEqual([item['id'] for item in answer['places']], [play.pk])

    def test_free_answer_does_not_invent_free_admission_from_missing_prices(self):
        free = create_quality_place(name='Free park fixture', category='parks-playgrounds', price_mode=Place.PRICE_MODE_FREE)
        create_quality_place(name='Unknown museum fixture', category='museums-culture')
        create_quality_place(name='Paid services fixture', category='FUN', price_mode=Place.PRICE_MODE_FREE_ENTRY)
        create_quality_place(name='Free sport fixture', category='SPRT', price_mode=Place.PRICE_MODE_FREE)
        response = self.client.get('/ru/podborki/baku-s-detmi/')
        self.assertTrue(any('guide_faq' in context for context in response.context))
        answer = next(item for item in response.context['guide_faq'] if item.get('key') == 'free')
        self.assertEqual([item['id'] for item in answer['places']], [free.pk])
        Place.objects.filter(pk=free.pk).update(price_mode=Place.PRICE_MODE_TARIFFS)
        response = self.client.get('/ru/podborki/baku-s-detmi/')
        answer = next(item for item in response.context['guide_faq'] if item.get('key') == 'free')
        self.assertEqual(answer['places'], [])
        self.assertContains(response, answer['empty_text'])

    def test_inactive_leisure_taxonomy_does_not_broaden_catalog_shortcut(self):
        from catalog.models import Category
        create_quality_place(category='museums-culture')
        Category.objects.filter(code='FUN').update(is_active=False)
        response = self.client.get('/ru/podborki/baku-s-detmi/')
        self.assertNotEqual(response.context['guide_catalog_url'], '/ru/catalog/?district=baku')
        self.assertIn('category=', response.context['guide_catalog_url'])
        self.assertFalse(any(item['key'] == 'play-centers' for item in response.context['guide_quick_choices']))

    def test_duplicate_venue_records_do_not_take_two_card_or_rain_answer_slots(self):
        for i in range(5):
            create_quality_place(name=f'Other museum {i}', name_az=f'Digər muzey {i}',
                category='museums-culture')
        museum = create_quality_place(name='', name_az='Synthetic Art Museum',
            name_ru='Тестовый музей искусств', category='museums-culture',
            website='https://museum.example/', address='Niyazi küçəsi 11/9, Bakı',
            lat=40.363203, lng=49.831753)
        duplicate = create_quality_place(name='', name_az='Synthetic Art Museum',
            name_ru='Тестовый музей искусств', category='museums-culture',
            website='https://museum.example/', address='Niyazi küçəsi 11/9, Bakı, Azərbaycan',
            lat=40.363859, lng=49.831218)
        for prefix in ('', '/ru', '/en'):
            with self.subTest(prefix=prefix):
                response = self.client.get(guide_path(prefix, 'baku-with-kids'))
                cards = response.context['guide_places']
                self.assertEqual(len(cards), 6)
                self.assertEqual(len({museum.pk, duplicate.pk} & {p['id'] for p in cards}), 1)
                rain = next(item for item in response.context['guide_faq'] if item.get('key') == 'rain')
                self.assertEqual(len(rain['places']), 3)
                self.assertEqual(len({museum.pk, duplicate.pk} & {p['id'] for p in rain['places']}), 1)

    def test_separate_branches_with_the_same_name_and_website_remain_in_guide(self):
        branches = [create_quality_place(name='', name_az='Synthetic Museum',
            category='museums-culture', website='https://museum.example/',
            address=address, lat=lat, lng=49.83) for address, lat in
            (('Bakı, Birinci küçə 1', 40.36), ('Bakı, İkinci küçə 2', 40.40))]
        cards = self.client.get('/ru/podborki/baku-s-detmi/').context['guide_places']
        self.assertEqual({p['id'] for p in cards}, {p.pk for p in branches})

    def test_free_answer_uses_public_tariffs_and_keeps_three_current_local_options(self):
        from catalog.models import PricingPlan
        free_places = []
        for i in range(4):
            park = create_quality_place(name=f'Free tariff park {i}', name_az=f'Pulsuz park {i}',
                category='parks-playgrounds', price_mode=Place.PRICE_MODE_TARIFFS)
            PricingPlan.objects.create(place=park, product_type='admission', charge_role='primary',
                price_kind='free', price=0, is_active=True)
            free_places.append(park)
        mixed = create_quality_place(name='Mixed museum', category='museums-culture',
            with_pricing_plan=True)
        PricingPlan.objects.create(place=mixed, product_type='admission', charge_role='primary',
            price_kind='free', price=0, is_active=True)
        create_quality_place(name='Missing price', category='museums-culture',
            price_from=None, price_to=None)
        create_quality_place(name='Paid services', category='FUN', price_mode=Place.PRICE_MODE_FREE_ENTRY)
        create_quality_place(name='Private free park', category='parks-playgrounds',
            price_mode=Place.PRICE_MODE_FREE, status=Place.STATUS_DRAFT)
        other_city = create_quality_place(name='Other city free park', category='parks-playgrounds',
            price_mode=Place.PRICE_MODE_FREE)
        Place.objects.filter(pk=other_city.pk).update(district='ganja',
            address='Gəncə şəhəri, park', lat=40.6828, lng=46.3606)
        for prefix in ('', '/ru', '/en'):
            with self.subTest(prefix=prefix):
                response = self.client.get(guide_path(prefix, 'baku-with-kids'))
                answer = next(item for item in response.context['guide_faq'] if item.get('key') == 'free')
                self.assertEqual([p['id'] for p in answer['places']], [p.pk for p in reversed(free_places[1:])])
                self.assertNotContains(response, answer['empty_text'])

    def test_place_selection_represents_directions_before_filling_with_newer_museums(self):
        park = create_quality_place(name='Park fixture', category='parks-playgrounds')
        play = create_quality_place(name='Play fixture', category='FUN',
            subcategory=Subcategory.active.get(code='kids-play-centers'))
        zoo = create_quality_place(name='Zoo fixture', category='ZOO')
        for i in range(8):
            create_quality_place(name=f'Museum fixture {i}', category='museums-culture')
        response = self.client.get('/ru/podborki/baku-s-detmi/')
        cards = response.context['guide_places']
        ids = [p['id'] for p in cards]
        self.assertEqual(len(ids), 6)
        self.assertEqual(len(set(ids)), 6)
        self.assertTrue({park.pk, play.pk, zoo.pk}.issubset(ids))
        self.assertEqual(ids, [p['id'] for p in self.client.get('/ru/podborki/baku-s-detmi/').context['guide_places']])
        self.assertLess(response.content.index(b'id="guide-places"'), response.content.index(b'id="guide-topics"'))

    def test_matching_live_offer_labels_do_not_claim_the_legacy_activity(self):
        place = create_quality_place(name='Mixed fixture', name_ru='Центр с бассейном', category='ART',
            description_ru='<p>Общественный бассейн для семей.</p>', address='Bakı, Sınaq küçəsi 8')
        swimming = Subcategory.active.get(code='swimming')
        activity = Activity.objects.create(place=place, status='published', name_az='Synthetic swim',
            program_snapshot={'category_id': 'SPRT', 'subcategory_id': swimming.pk})
        OfferingGroup.objects.create(activity=activity, name_az='Synthetic group', age_from=4, age_to=10)
        response = self.client.get('/ru/podborki/sport/')
        card = next(p for p in response.context['guide_places'] if p['id'] == place.pk)
        self.assertIn('topics', card)
        self.assertEqual(card['topics'], ['Плавание'])
        self.assertEqual(card['description'], 'Общественный бассейн для семей.')
        self.assertNotIn('age', card)
        self.assertNotIn('price', card)
        self.assertContains(response, 'Центр с бассейном')
        self.assertContains(response, 'Sınaq')
        with override('ru'):
            self.assertContains(response, place.get_absolute_url())
        activity.status = 'draft'
        activity.save(update_fields=['status'])
        self.assertNotIn(place.pk, [p['id'] for p in self.client.get('/ru/podborki/sport/').context['guide_places']])

    def test_unpublished_selection_is_replaced_without_hardcoded_ids(self):
        places = [create_quality_place(name=f'Judo fixture {i}', category='SPRT',
            subcategory=Subcategory.active.get(code='judo')) for i in range(8)]
        first = self.client.get('/ru/podborki/sport/').context['guide_places']
        self.assertEqual(len(first), 6)
        removed = first[0]['id']
        Place.objects.filter(pk=removed).update(status=Place.STATUS_DRAFT)
        second = self.client.get('/ru/podborki/sport/').context['guide_places']
        self.assertEqual(len(second), 6)
        self.assertNotIn(removed, [p['id'] for p in second])

    def test_smartphone_crawler_can_read_all_editorial_content_without_javascript(self):
        smartphone = 'Mozilla/5.0 (Linux; Android 6.0.1; Nexus 5X) AppleWebKit/537.36 Mobile Safari/537.36 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)'
        for language, prefix in (('az', ''), ('ru', '/ru'), ('en', '/en')):
            for slug in ('sport', 'baku-with-kids'):
                with self.subTest(language=language, slug=slug):
                    path = guide_path(prefix, slug)
                    desktop = self.client.get(path, HTTP_USER_AGENT='Mozilla/5.0 Desktop')
                    mobile = self.client.get(path, HTTP_USER_AGENT=smartphone)
                    self.assertEqual(mobile.status_code, 200)
                    self.assertEqual(mobile.context['guide'], desktop.context['guide'])
                    self.assertNotIn('noindex', mobile.content.decode())
                    from django.utils.html import escape
                    guide = mobile.context['guide']
                    for text in [guide['title'], guide['lead'], *guide['checklist'],
                                 *(topic['text'] for topic in guide['topics']),
                                 *(item['answer'] for item in guide['faq'])]:
                        self.assertContains(mobile, escape(text))

    def test_complete_guides_are_indexable_even_without_places(self):
        # A mistaken dependency on catalog counts would hide useful editorial content.
        titles = {
            'az': ('Uşaq üçün idman', 'Bakıda uşaqlarla hara getmək olar'),
            'ru': ('Спорт для ребёнка', 'Куда сходить с ребёнком в Баку'),
            'en': ('Sports for your child', 'Baku with kids'),
        }
        for lang, headings in titles.items():
            prefix = '' if lang == 'az' else f'/{lang}'
            for slug, heading in zip(('sport', 'baku-with-kids'), headings):
                with self.subTest(lang=lang, slug=slug):
                    path = guide_path(prefix, slug)
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 200)
                    html = response.content.decode()
                    self.assertIn(heading, html)
                    self.assertNotIn('noindex', html)
                    self.assertEqual(len(re.findall(r'<h1\b', html)), 1)
                    self.assertContains(response, f'href="http://testserver{path}"')
                    self.assertContains(response, f'hreflang="ru" href="http://testserver{guide_path("/ru", slug)}"')
                    self.assertContains(response, f'hreflang="az" href="http://testserver{guide_path("", slug)}"')
                    self.assertContains(response, f'hreflang="en" href="http://testserver{guide_path("/en", slug)}"')

    def test_guides_expose_only_public_matching_places(self):
        eligible = create_quality_place(name='Visible Sports Fixture', name_ru='Видимая секция', category='SPRT')
        private = create_quality_place(name='Private Sports Fixture', category='SPRT', status=Place.STATUS_DRAFT)
        inactive = create_quality_place(name='Inactive Sports Fixture', category='SPRT', is_active=False)
        different = create_quality_place(name='Wrong Category Fixture', category='ART')
        html = self.client.get('/ru/podborki/sport/').content.decode()
        with override('ru'):
            self.assertIn(eligible.get_absolute_url(), html)
        self.assertIn(f'data-guide-place-id="{eligible.pk}"', html)
        for excluded in (private, inactive, different):
            self.assertNotIn(f'data-guide-place-id="{excluded.pk}"', html)

    def test_query_variants_have_clean_editorial_canonical(self):
        response = self.client.get('/ru/podborki/sport/?age=5&utm_source=qa')
        self.assertRedirects(response, '/ru/podborki/sport/', status_code=301)
        response = self.client.get('/ru/podborki/sport/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<link rel="canonical" href="http://testserver/ru/podborki/sport/" />')
        schemas = [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', response.content.decode(), re.S)]
        article = next(x for x in schemas if x.get('@type') == 'Article')
        self.assertEqual(article['mainEntityOfPage'], 'http://testserver/ru/podborki/sport/')
        self.assertNotIn('aggregateRating', article)

    def test_baku_guides_include_city_districts_and_exclude_other_cities(self):
        local = create_quality_place(name='Local Sports Fixture', category='SPRT',
            city='baku', district='baku_nasimi', lat=None, lng=None)
        other_city = create_quality_place(name='Other City Fixture', category='SPRT', district='ganja',
            city='ganja', address='Synthetic Ganja fixture', lat=None, lng=None)
        self.assertEqual(local.district, 'baku_nasimi')
        self.assertEqual(other_city.city, 'ganja')
        self.assertFalse(other_city.district.startswith('baku'))
        html = self.client.get('/ru/podborki/sport/').content.decode()
        self.assertIn(f'data-guide-place-id="{local.pk}"', html)
        self.assertNotIn(f'data-guide-place-id="{other_city.pk}"', html)
        self.assertIn('district=baku', html)

    def test_live_offer_taxonomy_matches_the_linked_catalog(self):
        swimming = Subcategory.active.get(code='swimming')
        sports_offer = create_quality_place(name='Mixed Sports Fixture', category='ART')
        art_offer = create_quality_place(name='Mixed Art Fixture', category='SPRT')
        for place, category, subcategory in ((sports_offer, 'SPRT', swimming.pk), (art_offer, 'ART', None)):
            activity = Activity.objects.create(place=place, status='published', name_az='Synthetic activity',
                program_snapshot={'category_id': category, 'subcategory_id': subcategory})
            OfferingGroup.objects.create(activity=activity, name_az='Synthetic group', age_from=4, age_to=10)
        response = self.client.get('/ru/podborki/sport/')
        html = response.content.decode()
        self.assertIn(f'data-guide-place-id="{sports_offer.pk}"', html)
        self.assertNotIn(f'data-guide-place-id="{art_offer.pk}"', html)
        topic = next(x for x in response.context['guide_topics'] if x['key'] == 'swimming')
        self.assertEqual(topic['count'], 1)
        self.assertIn(f'subcategory={swimming.pk}', topic['url'])

    def test_disabled_taxonomy_keeps_editorial_answer_without_a_broad_topic_link(self):
        Subcategory.objects.filter(code='swimming').update(is_active=False)
        response = self.client.get('/ru/podborki/sport/')
        topic = next(x for x in response.context['guide_topics'] if x['key'] == 'swimming')
        self.assertIsNone(topic['url'])
        self.assertEqual(topic['count'], 0)
        self.assertContains(response, 'Плавание')
        self.assertNotContains(response, 'noindex')

    def test_editorial_json_cannot_break_out_of_its_script(self):
        text = '</script><script>alert("synthetic")</script>'
        with patch.dict(GUIDE_PAGES['sport']['translations']['ru'], title=text):
            response = self.client.get('/ru/podborki/sport/')
        html = response.content.decode()
        self.assertNotIn(text, html)
        article = next(json.loads(x) for x in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
            if json.loads(x).get('@type') == 'Article')
        self.assertEqual(article['headline'], text)

    @override_settings(PUBLIC_BASE_URL='https://kidsmap.az', ALLOWED_HOSTS=['kidsmap.az'])
    def test_public_origin_applies_to_metadata_images_and_sitemap(self):
        response = self.client.get('/ru/podborki/sport/', HTTP_HOST='kidsmap.az', secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="https://kidsmap.az/ru/podborki/sport/"')
        self.assertContains(response, 'hreflang="x-default" href="https://kidsmap.az/secmeler/idman/"')
        cover = 'https://kidsmap.az/static/img/share/guide-sport'
        self.assertContains(response, f'property="og:image" content="{cover}.webp"')
        self.assertContains(response, f'property="og:image" content="{cover}.jpg"')
        self.assertContains(response, f'name="twitter:image" content="{cover}.webp"')
        sitemap = self.client.get('/sitemap.xml', HTTP_HOST='kidsmap.az', secure=True)
        self.assertContains(sitemap, '<loc>https://kidsmap.az/en/collections/sport/</loc>')

    def test_sitemap_includes_editorial_guides_without_catalog_threshold(self):
        response = self.client.get('/sitemap.xml')
        self.assertEqual(response.status_code, 200)
        root = ElementTree.fromstring(response.content)
        urls = {x.text for x in root.findall('.//{http://www.sitemaps.org/schemas/sitemap/0.9}loc')}
        for prefix in ('', '/ru', '/en'):
            for slug in ('sport', 'baku-with-kids'):
                self.assertIn(f'http://testserver{guide_path(prefix, slug)}', urls)

    def test_unknown_guide_is_404_and_post_is_not_allowed(self):
        self.assertEqual(self.client.get('/secmeler/not-a-guide/').status_code, 404)
        self.assertEqual(self.client.post('/secmeler/idman/', {}).status_code, 405)
        response = self.client.head('/secmeler/idman/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b'')

    def test_parent_guides_root_is_the_guides_hub(self):
        for prefix in ('', '/ru', '/en'):
            path = guide_path(prefix)
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, 'pages/parent_guide_index.html')
                self.assertContains(response, f'href="{guide_path(prefix, "baku-with-kids")}"')

    def test_parent_guides_root_with_foreign_query_canonicalizes(self):
        response = self.client.get('/ru/podborki/?ref=search', follow=True)
        self.assertEqual(response.redirect_chain, [('/ru/podborki/', 301)])
        self.assertEqual(response.status_code, 200)

    def test_parent_guides_root_post_is_not_allowed(self):
        self.assertEqual(self.client.post('/secmeler/', {}).status_code, 405)

