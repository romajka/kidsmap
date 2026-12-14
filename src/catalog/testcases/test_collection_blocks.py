"""Visibility and per-session facts for editor-curated collections."""
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from catalog.models import Category, Event, Place, SiteSettings
from catalog.services.collection_blocks import build_blocks, collection_detail_context
from catalog.services.event_queries import query_public_events
from catalog.testcases.utils import create_quality_place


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
