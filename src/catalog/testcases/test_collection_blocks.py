"""Visibility and per-session facts for editor-curated collections."""
from datetime import timedelta

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from catalog.models import Category, Event, Place, SiteSettings
from catalog.services.collection_blocks import _session_venues, build_blocks, collection_detail_context
from catalog.services.event_queries import query_public_events
from catalog.testcases.utils import create_quality_place


class SessionVenueTests(SimpleTestCase):
    def test_a_short_named_venue_matches_a_longer_address_in_either_order(self):
        cinema = 'Nizami Kino Mərkəzi'
        short = Event(venue_label=cinema + ' — Bakı')
        full = Event(venue_snapshot={'address': 'Bakı, Bülbül prospekti 20, ' + cinema})
        for language, city in (('ru', 'Bakı'), ('az', 'Bakı'), ('en', 'Baku')):
            for events in ([short, full], [full, short]):
                with self.subTest(language=language, short_first=events[0] is short):
                    _, header = _session_venues(events, language)
                    self.assertEqual(header, f'{cinema}, {city}, Bülbül prospekti 20')

    def test_venue_name_in_an_address_is_not_translated_as_a_district(self):
        cinema = 'Nizami Kino Mərkəzi'
        events = [Event(address=cinema + ' — Bakı'), Event(address='Bakı, Bülbül 20, ' + cinema)]
        _, header = _session_venues(events, 'en')
        self.assertEqual(header, cinema + ', Baku, Bülbül 20')

    def test_incomplete_linked_snapshot_never_picks_up_an_unapproved_change(self):
        event = Event(related_place_id=17, venue_snapshot={'label': 'Theatre'}, address='Unapproved street')
        self.assertEqual(_session_venues([event], 'en'), (['Theatre'], 'Theatre'))


class GuideBlockPresentationTests(TestCase):
    def setUp(self):
        from catalog.models import GuideCollection, GuideFolder

        cache.clear()
        self.settings = SiteSettings.get_solo()
        self.settings.events_section_enabled = True
        self.settings.save()
        self.start = timezone.now() + timedelta(days=7)
        folder = GuideFolder.objects.create(
            key='test-days', title_az='Günlər', title_ru='Дни', title_en='Days',
        )
        self.collection = GuideCollection.objects.create(
            folder=folder, slug_az='aile', slug_ru='semya', slug_en='family-days',
            title_az='Ailə', title_ru='Семья', title_en='Family',
        )

    def event(self, **changes):
        data = dict(
            category=Category.objects.get(code='EDU'), name='Test show',
            name_az='Tamaşa', name_ru='Спектакль', name_en='Test show',
            address='Bakı', languages='az,ru', price_mode='fixed', price_amount=20,
            start_datetime=self.start, end_datetime=self.start + timedelta(hours=1),
            status=Event.STATUS_PUBLISHED, age_from=3,
        )
        data.update(changes)
        return Event.objects.create(**data)

    def published_page(self, path='/ru/podborki/semya/'):
        for lang in ('az', 'ru', 'en'):
            setattr(self.collection, 'intro_' + lang, 'Family days')
        self.collection.is_published = True
        self.collection.save()
        return self.client.get(path)

    def test_common_venue_uses_the_complete_address_once_even_when_it_is_not_first(self):
        cinema = 'Nizami Kino Mərkəzi'
        show = self.collection.blocks.create(event=self.event(
            venue_label=cinema + ' — Bakı', address='Bakı'))
        show.events.add(
            self.event(address='Bakı, Bülbül prospekti 20, ' + cinema),
            self.event(venue_label=cinema, address='Bakı, Bülbül prospekti 20'),
        )
        page = self.published_page()
        self.assertContains(page, 'class="km-story__location"', count=1)
        self.assertContains(page, cinema, count=1)
        self.assertContains(page, 'Bülbül prospekti 20', count=1)
        heading, tickets = page.content.decode().split('class="km-story__details"', 1)
        self.assertIn(cinema + ', Bakı, Bülbül prospekti 20', heading)
        self.assertNotIn(cinema, tickets)
        self.assertNotIn('Bülbül prospekti', tickets)

    def test_unlinked_venue_label_and_street_survive_an_address_only_snapshot(self):
        self.collection.blocks.create(event=self.event(
            venue_label='Театр фей', address='Лесная 7', venue_snapshot={'address': 'Лесная 7'}))
        self.assertContains(self.published_page(), 'Театр фей, Лесная 7', count=1)

    def test_linked_address_only_uses_the_same_public_venue_name_as_the_event(self):
        address = 'Bakı, Abbas Səhhət küçəsi 2'
        place = create_quality_place(address=address, name_az='İdman kompleksi — Bakı',
                                     name_ru='Спорткомплекс — Баку', name_en='Sports complex — Baku')
        self.collection.blocks.create(event=self.event(
            related_place=place, venue_label='Private draft', venue_snapshot={'address': address}))
        for path, expected in (
            ('/ru/podborki/semya/', 'Спорткомплекс, Bakı'),
            ('/secmeler/aile/', 'İdman kompleksi, Bakı'),
            ('/en/collections/family-days/', 'Sports complex, Baku'),
        ):
            with self.subTest(path=path):
                page = self.published_page(path)
                self.assertContains(page, expected + ', Abbas Səhhət küçəsi 2', count=1)
                self.assertNotContains(page, 'Private draft')

    def test_hidden_or_relocated_place_cannot_supply_the_missing_name(self):
        for place in (create_quality_place(status=Place.STATUS_DRAFT, address='Park 7'),
                      create_quality_place(address='Park 70')):
            self.collection.blocks.create(event=self.event(
                related_place=place, venue_snapshot={'address': 'Park 7'}))
        blocks = build_blocks(self.collection, 'ru')
        self.assertEqual([block['shared_venue'] for block in blocks], ['Park 7', 'Park 7'])

    def test_linked_name_already_in_address_is_not_repeated_in_another_language(self):
        address = 'Bakı, Təbriz küçəsi, Bakı Konqres Mərkəzi'
        place = create_quality_place(address=address, name_az='Bakı Konqres Mərkəzi',
                                     name_ru='Бакинский конгресс-центр')
        self.collection.blocks.create(event=self.event(
            related_place=place, venue_snapshot={'address': address}))
        self.assertEqual(build_blocks(self.collection, 'ru')[0]['shared_venue'],
                         'Bakı Konqres Mərkəzi, Bakı, Təbriz küçəsi')

    def test_different_addresses_under_one_name_stay_on_their_own_tickets(self):
        place = create_quality_place()

        def session(address):
            return self.event(related_place=place, venue_label='Raw label', address='Raw street',
                              venue_snapshot={'label': 'Театр', 'address': address})

        show = self.collection.blocks.create(event=session('Улица 1'))
        show.events.add(session('Улица 10'))
        page = self.published_page()
        self.assertNotContains(page, 'class="km-story__location"')
        self.assertNotContains(page, 'Raw ')
        tickets = page.content.decode().split('class="km-story__ticket"')[1:]
        self.assertEqual(len(tickets), 2)
        for ticket, address in zip(tickets, ('Улица 1', 'Улица 10'), strict=True):
            self.assertIn(f'<small>Театр, {address}</small>', ticket)

    def test_distinct_venues_and_online_sessions_do_not_share_a_header(self):
        show = self.collection.blocks.create(event=self.event(venue_label='Hall A', address='Park 5'))
        show.events.add(self.event(venue_label='Hall B', address='Park 5'),
                        self.event(event_format=Event.FORMAT_ONLINE))
        block = build_blocks(self.collection, 'en')[0]
        self.assertEqual([slot['venue'] for slot in block['sessions']],
                         ['Hall A, Park 5', 'Hall B, Park 5', 'Online'])
        self.assertNotContains(self.published_page(), 'class="km-story__location"')

    def test_a_city_alone_does_not_identify_the_other_sessions_venue(self):
        show = self.collection.blocks.create(event=self.event(address='Bakı'))
        show.events.add(self.event(venue_label='Hall A', address='Bakı, Park 5'))
        page = self.published_page()
        self.assertNotContains(page, 'class="km-story__location"')
        self.assertContains(page, '<small>Bakı</small>')

    def test_language_labels_and_each_sessions_own_price_are_in_the_ticket(self):
        show = self.collection.blocks.create(event=self.event(
            languages='az,ru', price_mode='from', price_amount=8))
        show.events.add(self.event(languages='en', price_mode='range', price_amount=8, price_amount_max=45))
        slots = build_blocks(self.collection, 'ru')[0]['sessions']
        self.assertEqual([slot['price'] for slot in slots], ['от 8 ₼', '8–45 ₼'])
        first, second = self.published_page().content.decode().split('class="km-story__ticket"')[1:]
        self.assertIn('от 8 ₼', first)
        self.assertIn('8–45 ₼', second)
        self.assertIn('<span class="visually-hidden">Язык программы: Азербайджанский, Русский</span>', first)
        self.assertIn('<span class="visually-hidden">Язык программы: Английский</span>', second)
        self.assertIn('AZ/RU', first)
        self.assertIn('EN', second)

    def test_only_current_public_sessions_survive_even_when_first_has_ended(self):
        ended = self.event(
            start_datetime=self.start - timedelta(days=10),
            end_datetime=self.start - timedelta(days=9),
        )
        show = self.collection.blocks.create(event=ended)
        live = self.event()
        show.events.add(
            live, self.event(status=Event.STATUS_DRAFT), self.event(deleted_at=timezone.now()),
            self.event(occurrence_state='cancelled'),
        )
        context = collection_detail_context(self.collection, 'en')
        self.assertEqual(context['event_count'], 1)
        self.assertEqual(context['blocks'][0]['sessions'][0]['id'], live.pk)
        self.assertEqual(context['blocks'][0]['title'], 'Test show')
        self.settings.events_section_enabled = False
        self.settings.save()
        self.assertEqual(build_blocks(self.collection, 'en'), [])

    def test_session_age_language_price_and_link_cannot_be_inherited_from_sibling(self):
        first = self.event(age_from=0, age_to=4, languages='ru')
        second = self.event(
            age_from=7, languages='az,en', price_amount=10,
            start_datetime=self.start + timedelta(hours=2), end_datetime=self.start + timedelta(hours=3),
        )
        show = self.collection.blocks.create(event=second)
        show.events.add(first, second)
        block = build_blocks(self.collection, 'ru')[0]
        early, late = block['sessions']
        self.assertEqual([early['id'], late['id']], [first.pk, second.pk])
        self.assertIn(first.slug, early['url'])
        self.assertIn(second.slug, late['url'])
        self.assertEqual(early['language_codes'], 'ru')
        self.assertEqual(late['language_codes'], 'az en')
        self.assertEqual(early['age_options'], '0 1 2 3 4')
        self.assertIn('17', late['age_options'].split())
        self.assertNotIn('6', late['age_options'].split())
        self.assertEqual([early['price'], late['price']], ['20 ₼', '10 ₼'])

    def test_unknown_age_and_language_are_not_positive_matches(self):
        self.collection.blocks.create(event=self.event(age_from=None, age_to=None, languages=''))
        show = build_blocks(self.collection, 'ru')[0]['sessions'][0]
        self.assertEqual(show['age_options'], '')
        self.assertEqual(show['language_codes'], '')

    def test_age_choices_agree_with_the_public_afisha_on_each_boundary(self):
        block = self.collection.blocks.create(event=self.event(age_from=None, age_to=4))
        block.events.add(self.event(age_from=5), self.event(age_from=None, age_to=None))
        sessions = build_blocks(self.collection, 'az')[0]['sessions']
        for age in ('0', '4', '5', '17'):
            with self.subTest(age=age):
                shown = {slot['id'] for slot in sessions if age in slot['age_options'].split()}
                actual = set(query_public_events({'age': age}).values_list('pk', flat=True))
                self.assertEqual(shown, actual)

    def test_hidden_places_and_linked_copy_do_not_leak_into_standalone_text(self):
        place = create_quality_place(name_en='Maritime Museum')
        # Published status alone is insufficient. The public reader filters test content.
        junk = create_quality_place(name_en='Test Museum')
        self.collection.blocks.create(place=junk, order=0, text_en='Do not disclose.')
        self.collection.blocks.create(place=place, order=1, text_en='Visit on Saturdays.')
        self.collection.blocks.create(order=2, title_en='An idea', text_en='Look for the clock.')
        blocks = build_blocks(self.collection, 'en')
        self.assertEqual(blocks[0]['place']['name'], 'Maritime Museum')
        self.assertEqual(blocks[1]['title'], 'An idea')
        Place.objects.filter(pk=place.pk).update(is_active=False)
        remaining = build_blocks(self.collection, 'en')
        self.assertEqual([block['title'] for block in remaining], ['An idea'])

    def test_featured_guide_on_home_and_only_active_sessions_on_afisha(self):
        guide = self.collection
        for lang in ('ru', 'az', 'en'):
            setattr(guide, f'intro_{lang}', 'Family days')
        guide.featured = True
        guide.is_published = True
        guide.save()
        show = self.event()
        block = guide.blocks.create(event=show)
        url = '/ru/podborki/semya/'
        self.assertContains(self.client.get('/ru/'), f'href="{url}"')
        self.assertContains(self.client.get('/ru/afisha/'), f'href="{url}"')
        Event.objects.filter(pk=show.pk).update(status=Event.STATUS_DRAFT)
        self.assertNotContains(self.client.get('/ru/afisha/'), url)
        block.events.add(self.event())
        self.assertContains(self.client.get('/ru/afisha/'), url)
        guide.is_published = False
        guide.save()
        for path in ('/ru/', '/ru/afisha/'):
            self.assertNotContains(self.client.get(path), url)

    def test_date_filter_uses_unique_active_baku_dates_not_utc_days(self):
        from datetime import datetime, timezone as dt_timezone

        next_evening = datetime(2038, 1, 1, 21, tzinfo=dt_timezone.utc)
        later = next_evening + timedelta(days=3)
        first = self.event(start_datetime=next_evening, end_datetime=next_evening + timedelta(hours=1))
        block = self.collection.blocks.create(event=self.event(
            start_datetime=later, end_datetime=later + timedelta(hours=1)))
        block.events.add(first, self.event(
            start_datetime=next_evening + timedelta(hours=2), end_datetime=next_evening + timedelta(hours=3)),
            self.event(status=Event.STATUS_DRAFT))
        for lang in ('az', 'ru', 'en'):
            setattr(self.collection, 'intro_' + lang, 'A day out')
        self.collection.is_published = True
        self.collection.save()
        for path in ('/ru/podborki/semya/', '/secmeler/aile/', '/en/collections/family-days/'):
            response = self.client.get(path)
            self.assertContains(response, 'data-select-date', count=1)
            self.assertContains(response, 'value="2038-01-02"', count=1)
            self.assertContains(response, 'data-date="2038-01-02"', count=2)
            self.assertContains(response, 'data-date="2038-01-05"', count=1)
            body = response.content.decode()
            self.assertLess(body.index('value="2038-01-02"'), body.index('value="2038-01-05"'))
            self.assertNotContains(response, 'data-date="2038-01-01"')
        block.events.clear()
        response = self.client.get('/ru/podborki/semya/')
        self.assertNotContains(response, 'data-select-date')
        self.assertContains(response, 'data-date="2038-01-05"')

    def test_currency_symbol_is_independent_of_the_position_of_the_translated_from_affix(self):
        show = self.collection.blocks.create(event=self.event(price_mode='from', price_amount=8))
        show.events.add(self.event(price_mode='range', price_amount=8, price_amount_max=45),
                        self.event(price_mode='fixed', price_currency='USD', price_amount=15),
                        self.event(price_mode='legacy', price_text='15 AZN'))
        for lang, minimum in (('az', '8 ₼-dan'), ('ru', 'от 8 ₼'), ('en', 'from 8 ₼')):
            with self.subTest(lang=lang):
                slots = build_blocks(self.collection, lang)[0]['sessions']
                self.assertEqual([slot['price'] for slot in slots], [minimum, '8–45 ₼', '15 USD', '15 AZN'])

    def test_different_linked_places_with_the_same_label_are_not_merged(self):
        def session(place):
            return self.event(related_place=place, venue_snapshot={'label': 'Studio', 'address': 'Bakı'})

        show = self.collection.blocks.create(event=session(create_quality_place()))
        show.events.add(session(create_quality_place()))
        page = self.published_page()
        self.assertNotContains(page, 'class="km-story__location"')
        self.assertContains(page, '<small>Studio, Bakı</small>', count=2)
