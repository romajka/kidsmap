from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.test import TestCase

from catalog.models import Category, Event, Place, SiteSettings

BAKU = ZoneInfo('Asia/Baku')


class AfishaSessionDisplayTests(TestCase):
    start = datetime(2032, 2, 2, 11, tzinfo=BAKU)

    def setUp(self):
        settings = SiteSettings.get_solo()
        settings.events_section_enabled = True
        settings.save()
        self.category = Category.objects.create(code='session-display', name_az='Science')

    def event(self, name='QA Science', offset=0, **fields):
        start = self.start + timedelta(minutes=offset)
        return Event.objects.create(
            name=name, name_az=name, name_ru=name, name_en=name, category=self.category,
            start_datetime=start, end_datetime=start + timedelta(hours=2),
            venue_label='QA Lab', address='QA Lab, Bakı', status=Event.STATUS_PUBLISHED, **fields,
        )

    def test_same_day_showtimes_stay_on_one_page(self):
        for minute in range(11):
            self.event(f'QA Workshop {minute}', offset=minute - 60)
        slots = [self.event(offset=minute) for minute in (0, 180, 360)]
        self.event('QA Other show', offset=420)

        page_one = self.client.get('/ru/afisha/', {'month': '2032-02'})
        page_two = self.client.get('/ru/afisha/', {'month': '2032-02', 'page': 2})

        group = page_one.context['event_groups'][-1]
        self.assertEqual([slot['event'].pk for slot in group['sessions']], [slot.pk for slot in slots])
        self.assertEqual([group['event'].name for group in page_two.context['event_groups']], ['QA Other show'])
        self.assertEqual(page_one.context['results_total'], 15)

    def test_list_shows_the_age_and_language_of_each_time(self):
        self.event(age_from=5, age_to=9, languages='ru')
        self.event(offset=180, age_from=10, age_to=14, languages='en')

        response = self.client.get('/ru/afisha/', {'month': '2032-02'})
        self.assertContains(response, '10-14 лет')
        self.assertContains(response, 'Английский')
        self.assertContains(response, '5-9 лет')

    def test_calendar_groups_the_showtimes_on_a_selected_day(self):
        first = self.event(age_from=5, age_to=9, languages='ru')
        second = self.event(offset=180, age_from=10, age_to=14, languages='en')

        response = self.client.get('/ru/afisha/', {'view': 'calendar', 'month': '2032-02', 'date': '2032-02-02'})
        self.assertContains(response, 'data-event-card', count=1)
        self.assertContains(response, first.get_absolute_url())
        self.assertContains(response, second.get_absolute_url())
        self.assertContains(response, '10-14 лет')

    def test_event_page_shows_the_other_showtimes_age_and_language(self):
        first = self.event(age_from=5, age_to=9, languages='ru')
        second = self.event(offset=180, age_from=10, age_to=14, languages='en')

        response = self.client.get(first.get_absolute_url())
        self.assertContains(response, second.get_absolute_url())
        self.assertContains(response, '10-14')
        self.assertContains(response, '<span aria-hidden="true">EN</span>', html=True)

    def test_venue_groups_same_day_times_without_repeating_the_program(self):
        venue = Place.objects.create(
            name='QA Lab', name_az='QA Lab', category=self.category,
            address='QA Lab, Bakı', status='published', is_active=True,
        )
        first = self.event(related_place=venue, age_from=5, age_to=9, languages='ru')
        second = self.event(offset=180, related_place=venue, age_from=10, age_to=14, languages='en')

        response = self.client.get(venue.get_absolute_url())
        self.assertContains(response, 'detail-entity-card--event', count=1)
        self.assertContains(response, first.get_absolute_url())
        self.assertContains(response, second.get_absolute_url())
        self.assertContains(response, '10-14')
