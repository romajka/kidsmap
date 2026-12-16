"""Afisha redesign: shared counters, card phases, compact calendar split, home block."""
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from django.contrib.staticfiles import finders
from django.db import connection
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import trans_real

from catalog.models import Category, Event, SiteSettings
from catalog.services.event_afisha import (
    build_event_quick_stats, card_facts, is_long_event, ru_events_label, upcoming_events_for_home,
)
from catalog.services.event_calendar import build_event_calendar
from catalog.templatetags.event_editorial import sessions_label
from catalog.testcases.utils import create_quality_place

BAKU = ZoneInfo('Asia/Baku')


class AfishaPresentationTests(SimpleTestCase):
    now = datetime(2032, 2, 4, 12, tzinfo=BAKU)  # Wednesday

    def ev(self, start_h, hours=2, **extra):
        start = self.now + timedelta(hours=start_h)
        values = dict(start_datetime=start, end_datetime=start + timedelta(hours=hours), occurrence_state='scheduled')
        values.update(extra)
        return SimpleNamespace(**values)

    def test_russian_plural_forms(self):
        self.assertEqual(ru_events_label(1), '1 мероприятие')
        self.assertEqual(ru_events_label(3), '3 мероприятия')
        self.assertEqual(ru_events_label(11), '11 мероприятий')
        self.assertEqual(ru_events_label(21), '21 мероприятие')
        self.assertEqual(ru_events_label(43), '43 мероприятия')

    def test_russian_countdown_reads_translated_labels_and_duration(self):
        event = self.ev(50)
        facts = card_facts(event, now=self.now)
        catalog = trans_real.translation('ru')
        gettext, ngettext = catalog.gettext, catalog.ngettext

        def label(message):
            if message == 'Event timing labels\x04До начала:':
                return 'Test start label:'
            return gettext(message)

        def units(singular, plural, count):
            if singular == 'Event countdown duration\x04%(count)s день':
                return '%(count)s test days'
            return ngettext(singular, plural, count)

        with patch.object(catalog, 'gettext', side_effect=label), patch.object(catalog, 'ngettext', side_effect=units):
            html = render_to_string('catalog/includes/event_timer.html', {
                'event': event, 'language': 'ru', 'facts': facts,
            })

        self.assertIn('data-l-upcoming="Test start label:"', html)
        self.assertIn('data-km-timer-label>Test start label:</span>', html)
        self.assertIn('data-km-timer-duration>2 test days 2 часа</span>', html)

    def test_session_count_uses_the_catalog_for_the_explicit_language(self):
        catalog = trans_real.translation('en')
        ngettext = catalog.ngettext

        def sessions(singular, plural, count):
            if singular == 'Event session count\x04%(count)s сеанс':
                return '%(count)s test performances'
            return ngettext(singular, plural, count)

        with translation.override('ru'), patch.object(catalog, 'ngettext', side_effect=sessions):
            self.assertEqual(sessions_label(3, 'en'), '3 test performances')
            self.assertEqual(sessions_label(3, 'ru'), '3 сеанса')

    def test_event_language_labels_follow_the_requested_locale(self):
        from catalog.services.event_languages import choices, present

        with translation.override('en'):
            expected = translation.pgettext('Event language names', 'Турецкий')
        self.assertEqual(expected, 'Turkish')
        with translation.override('ru'):
            self.assertEqual(dict(choices('en-GB'))['tr'], expected)
            self.assertEqual(present('tr,az', 'unknown')[0]['name'], 'Azərbaycan dili')

    def test_suggestion_form_exposes_the_localized_client_validation_message(self):
        for language, expected in (
            ('az', 'Sahələri yoxlayın.'),
            ('ru', 'Проверьте поля формы.'),
            ('en', 'Please check the fields.'),
        ):
            with self.subTest(language=language), translation.override(language):
                html = render_to_string('catalog/includes/event_suggest_form.html')
                self.assertIn(f'data-check-fields="{expected}"', html)

    def test_phases_and_remaining_time(self):
        facts = card_facts(self.ev(50), now=self.now)
        self.assertEqual((facts['phase'], facts['when']), ('upcoming', 'later'))
        self.assertEqual(facts['remaining'], {'d': 2, 'h': 2, 'm': 0, 's': 0})
        self.assertEqual(card_facts(self.ev(3), now=self.now)['phase'], 'soon')
        self.assertEqual(card_facts(self.ev(3), now=self.now)['when'], 'today')
        running = card_facts(self.ev(-1, hours=3), now=self.now)
        self.assertEqual(running['phase'], 'running')
        self.assertEqual(running['remaining']['h'], 2)  # counts to the end, not the start
        self.assertEqual(card_facts(self.ev(-5), now=self.now)['phase'], 'ended')
        cancelled = card_facts(self.ev(5, occurrence_state='cancelled'), now=self.now)
        self.assertEqual(cancelled['phase'], 'cancelled')
        self.assertFalse(cancelled['timer'])

    def test_weekend_and_tomorrow_labels(self):
        self.assertEqual(card_facts(self.ev(24), now=self.now)['when'], 'tomorrow')
        self.assertEqual(card_facts(self.ev(72), now=self.now)['when'], 'weekend')  # Saturday

    def test_long_events_are_running_periods(self):
        self.assertTrue(is_long_event(self.ev(-24 * 10, hours=24 * 30)))
        self.assertFalse(is_long_event(self.ev(1, hours=8)))
        self.assertTrue(card_facts(self.ev(-24 * 10, hours=24 * 30), now=self.now)['long'])


class AfishaDataTests(TestCase):
    def setUp(self):
        settings = SiteSettings.get_solo()
        settings.events_section_enabled = True
        settings.save()
        self.category = Category.objects.create(code='afisha', name_az='Afisha')
        self.now = timezone.now()

    def event(self, start, hours=2, **values):
        return Event.objects.create(name='Afisha QA', name_az='Afisha QA', category=self.category,
            start_datetime=start, end_datetime=start + timedelta(hours=hours),
            status=Event.STATUS_PUBLISHED, **values)

    def test_poster_background_is_applied_by_the_poster_stylesheet(self):
        poster = {
            "orientation": "landscape", "fx": 50, "fy": 50,
            "thumb": "/media/afisha-thumbnail.webp", "src": "/media/afisha-cover.webp",
            "width": 640, "height": 400,
        }
        html = render_to_string("catalog/includes/event_poster_media.html", {"poster": poster, "alt": "QA poster"})
        self.assertIn("--poster-background:url('/media/afisha-thumbnail.webp')", html)
        self.assertNotIn("background-image:url", html)
        self.assertIn('src="/media/afisha-cover.webp"', html)
        self.assertIn('loading="lazy"', html)

    def test_home_uses_public_reader_and_skips_cancelled(self):
        soon = self.event(self.now + timedelta(hours=5))
        self.event(self.now + timedelta(hours=2), occurrence_state='cancelled')
        running = self.event(self.now - timedelta(days=3), hours=24 * 10)
        ids = [event.pk for event in upcoming_events_for_home(now=self.now)]
        self.assertEqual(ids, [soon.pk, running.pk])

    def test_home_event_cards_use_the_approved_venue_without_loading_linked_records(self):
        place = create_quality_place(name_az="Synthetic place", lat=40.4, lng=49.8)
        event = self.event(
            self.now + timedelta(hours=5),
            related_place=place,
            venue_snapshot={"address": "Synthetic approved address", "lat": 40.4, "lng": 49.8},
            registration_method="link",
            registration_url="https://example.invalid/tickets",
        )
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get("/ru/")
        self.assertContains(response, "Synthetic approved address")
        self.assertContains(response, 'href="https://example.invalid/tickets"')
        self.assertEqual(response.context["upcoming_events"][0].pk, event.pk)
        self.assertEqual(response.context["home_map_event_count"], 1)
        event_rows = [
            query["sql"] for query in queries
            if query["sql"].startswith('SELECT "catalog_event"."id"')
        ]
        self.assertEqual(len(event_rows), 1)
        for table in ("catalog_place", "catalog_organization", "catalog_specialist"):
            with self.subTest(table=table):
                self.assertNotIn(f'JOIN "{table}"', event_rows[0])

    def test_afisha_shares_a_small_font_with_event_details_and_prioritizes_hub_art(self):
        item = self.event(self.now + timedelta(days=1))
        with translation.override('ru'):
            hub = self.client.get(reverse('events_landing'))
            detail = self.client.get(item.get_absolute_url())
        for page in (hub, detail):
            with self.subTest(page=page.wsgi_request.path):
                self.assertContains(page, '/static/fonts/MaterialSymbolsRounded-Events.woff2', count=1)
                self.assertContains(page, '/static/css/public_theme_events.css', count=1)
                self.assertNotContains(page, 'MaterialSymbolsRounded-Public.woff2')
        art = hub.content.decode().split('class="km-afisha-hero__art"', 1)[1].split('>', 1)[0]
        self.assertIn('fetchpriority="high"', art)
        self.assertNotIn('loading="lazy"', art)
        self.assertNotContains(detail, 'class="km-afisha-hero__art"')

    def test_quick_stats_match_afisha_feed(self):
        self.event(self.now + timedelta(minutes=30))
        self.event(self.now + timedelta(days=40))
        stats = build_event_quick_stats(now=self.now)
        response = self.client.get('/ru/afisha/')
        self.assertEqual(stats['total'], response.context['results_total'])
        self.assertEqual(response.context['events_quick_stats']['total'], 2)

    def test_calendar_separates_long_running_from_day_slots(self):
        month_start = datetime(2032, 3, 1, tzinfo=BAKU)
        short = self.event(month_start + timedelta(days=4, hours=12))
        long = self.event(month_start - timedelta(days=2), hours=24 * 20)
        calendar = build_event_calendar({'view': 'calendar', 'month': '2032-03', 'date': '2032-03-05'},
                                        [short, long], now=self.now, path='/ru/afisha/')
        self.assertEqual([e.pk for e in calendar['long_events']], [long.pk])
        day = next(item for item in calendar['days'] if item['iso'] == '2032-03-05')
        self.assertEqual([e.pk for e in day['short_events']], [short.pk])
        self.assertEqual(day['long_count'], 1)
        self.assertEqual(day['count'], 2)
        self.assertEqual([e.pk for e in calendar['selected_short_events']], [short.pk])
        self.assertEqual([e.pk for e in calendar['selected_long_events']], [long.pk])

    def test_cards_and_home_block_render_live_timers(self):
        self.event(self.now + timedelta(hours=30))
        home = self.client.get('/ru/')
        self.assertContains(home, 'id="home-afisha"')
        self.assertContains(home, 'data-km-timer')
        controls = '<link rel="stylesheet" href="/static/css/pages/afisha_home.css">'
        self.assertContains(home, f'<template id="home-afisha-card-styles">{controls}</template>')
        self.assertContains(home, f'<noscript>{controls}</noscript>')
        self.assertContains(home, '/static/css/pages/afisha_home.css', count=2)
        self.assertNotContains(home, 'id="home-event-controls-styles"')
        sections = '<link rel="stylesheet" href="/static/css/pages/home_sections_with_afisha.css">'
        self.assertContains(home, f'<template id="home-section-styles">{sections}</template>')
        self.assertContains(home, f'<noscript>{sections}</noscript>')
        self.assertContains(home, '/static/css/pages/home_sections_with_afisha.css', count=2)
        self.assertContains(home, 'data-scripts-near="#how-it-works, #add-place, #faq" '
                                  'data-section-styles="#home-section-styles, #home-scene-presentation-styles"')
        self.assertNotContains(home, '/static/css/pages/home_sections.css')
        self.assertNotContains(home, '/static/css/pages/afisha.css')
        html = home.content.decode(home.charset)
        _, group, modal = html.partition(
            '<template data-scripts-near="[data-event-suggest]" data-section-styles="#home-event-visual-styles">',
        )
        self.assertTrue(group)
        modal = modal.partition("</template>")[0]
        stylesheet = "/static/css/pages/event_suggest.css"
        self.assertIn(f'href="{stylesheet}"', modal)
        self.assertLess(modal.index(stylesheet), modal.index("/static/js/event_suggest.js"))
        self.assertContains(home, stylesheet, count=1)
        listing = self.client.get('/ru/afisha/')
        self.assertContains(listing, '/static/css/pages/afisha.css')
        self.assertContains(listing, 'data-km-timer')
        self.assertContains(listing, 'data-event-card')
        for asset, has_dialog in (("afisha_home.css", False), ("afisha.css", True), ("event_suggest.css", True)):
            with self.subTest(asset=asset):
                css = Path(finders.find(f"css/pages/{asset}")).read_text(encoding="utf-8")
                self.assertEqual("dialog.km-suggest[open]" in css, has_dialog)

    def test_home_event_heading_and_card_link_use_the_requested_language(self):
        event = self.event(self.now + timedelta(days=3))
        for language, url, heading in (
            ('az', '/', 'Uşaqlar üçün <mark>bu həftənin</mark> afişası'),
            ('ru', '/ru/', 'Детская афиша <mark>на этой неделе</mark>'),
            ('en', '/en/', 'Kids’ events <mark>this week</mark>'),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, f'<h2 id="home-afisha-title">{heading}</h2>')
                with translation.override(language):
                    self.assertContains(response, f'class="km-ev-card__media" href="{event.get_absolute_url()}"')

    def test_afisha_loads_native_fields_and_only_the_active_view_styles(self):
        listing = self.client.get('/ru/afisha/')
        calendar = self.client.get('/ru/afisha/', {'view': 'calendar'})

        for response in (listing, calendar):
            self.assertContains(response, '/static/css/components/km_native_fields.css', count=1)
            self.assertNotContains(response, '/static/css/components/km_controls.css')
        self.assertContains(listing, '/static/css/pages/afisha-collections.css', count=1)
        self.assertNotContains(listing, '/static/css/pages/afisha-calendar-bundle.css')
        self.assertContains(calendar, '/static/css/pages/afisha-calendar-bundle.css', count=1)
        self.assertNotContains(calendar, '/static/css/pages/afisha-collections.css')
        self.assertContains(calendar, 'data-km-calendar')

    def test_calendar_rules_are_not_loaded_in_the_shared_events_stylesheet(self):
        shared = Path(finders.find("css/events_landing.css")).read_text(encoding="utf-8")
        calendar = Path(finders.find("css/pages/afisha-calendar-bundle.css")).read_text(encoding="utf-8")
        for selector in (".events-calendar", ".events-day-list", ".km-cal__day"):
            with self.subTest(selector=selector):
                self.assertNotIn(selector, shared)
        self.assertIn(".km-cal__day", calendar)
        self.assertIn(".km-cal__agenda", calendar)

    def test_home_map_defers_the_below_fold_afisha_presentation(self):
        create_quality_place(name_az="Afisha with map", lat=40.4, lng=49.8)
        self.event(self.now + timedelta(hours=30))

        home = self.client.get("/ru/")
        html = home.content.decode(home.charset)
        href = "/static/css/pages/home_sections_with_afisha.css"
        link = f'<link rel="stylesheet" href="{href}">'
        self.assertContains(home, 'id="home-map-section"')
        self.assertContains(home, 'id="home-afisha"')
        self.assertContains(home, f'<template id="home-section-styles">{link}</template>')
        self.assertContains(home, f"<noscript>{link}</noscript>")
        self.assertContains(home, href, count=2)
        visuals = "/static/css/components/event_visuals.css"
        controls = "/static/css/components/event_controls.css"
        controls_link = f'<link rel="stylesheet" href="{controls}">'
        card_styles = "/static/css/pages/home_afisha_cards.css"
        card_link = f'<link rel="stylesheet" href="{card_styles}">'
        visuals_link = f'<link rel="stylesheet" href="{visuals}">'
        self.assertContains(home, f'<template id="home-event-visual-styles" data-section-optional>{visuals_link}</template>')
        self.assertContains(home, f"<noscript>{visuals_link}</noscript>")
        self.assertContains(home, visuals, count=2)
        self.assertContains(home, f'<template id="home-event-controls-styles">{controls_link}</template>')
        self.assertContains(home, f"<noscript>{controls_link}</noscript>")
        self.assertContains(home, controls, count=2)
        self.assertContains(home, f'<template id="home-afisha-card-styles">{card_link}</template>')
        self.assertContains(home, f"<noscript>{card_link}</noscript>")
        self.assertContains(home, card_styles, count=2)
        self.assertContains(home, 'id="home-event-timer-script"')
        self.assertContains(home, 'data-section-script="#home-event-timer-script"')
        self.assertContains(home, "/static/js/event_timer.js", count=1)
        self.assertNotContains(home, "/static/css/pages/afisha_home.css")
        self.assertContains(
            home,
            'data-scripts-near="[data-km-home-afisha]" '
            'data-section-styles="#home-event-visual-styles, #home-event-controls-styles, '
            '#home-afisha-card-styles, #home-section-styles"',
        )
        self.assertLess(html.index(visuals), html.index(controls))
        self.assertLess(html.index(controls), html.index(card_styles))
        self.assertLess(html.index(card_styles), html.index(href))
        self.assertLess(html.index(href), html.index('id="home-map-provider-styles"'))

    def test_home_with_only_map_events_does_not_load_event_card_styles(self):
        create_quality_place(name_az="Home map event QA", lat=40.4, lng=49.8)
        self.event(
            self.now + timedelta(hours=3),
            venue_snapshot={"lat": 40.41, "lng": 49.83, "label": "QA Venue"},
        )

        with patch("catalog.services.event_afisha.upcoming_events_for_home", return_value=[]):
            home = self.client.get("/ru/")

        self.assertContains(home, 'data-home-map-events-url="/ru/api/events/map/"')
        self.assertNotContains(home, 'id="home-map-events"')
        self.assertNotContains(home, 'id="home-afisha"')
        controls = "/static/css/components/event_controls.css"
        self.assertContains(home, '<template id="home-event-visual-styles" data-section-optional>'
                            '<link rel="stylesheet" href="/static/css/components/event_visuals.css"></template>')
        self.assertContains(home, "/static/css/components/event_visuals.css", count=1)
        self.assertContains(home, controls, count=1)
        self.assertContains(
            home, '<template id="home-event-controls-styles">'
            f'<link rel="stylesheet" href="{controls}"></template>',
        )
        self.assertContains(home, 'id="home-event-timer-script"')
        self.assertContains(home, "/static/js/event_timer.js", count=1)
        self.assertNotContains(home, 'data-section-script="#home-event-timer-script"')
        self.assertNotContains(home, "/static/css/pages/home_afisha_cards.css")
        self.assertNotContains(home, "/static/css/pages/afisha_home.css")

    def test_home_map_without_events_keeps_event_visuals_deferred(self):
        create_quality_place(name_az='Afisha map style QA', lat=40.4, lng=49.8)

        home = self.client.get('/ru/')

        self.assertContains(home, 'id="home-map-section"')
        self.assertContains(home, '<template id="home-event-visual-styles" data-section-optional>'
                            '<link rel="stylesheet" href="/static/css/components/event_visuals.css"></template>')
        self.assertContains(home, "/static/css/components/event_visuals.css", count=1)
        self.assertContains(home, '<template id="home-map-provider-styles"></template>')
        self.assertContains(
            home, '<template id="home-section-styles">'
            '<link rel="stylesheet" href="/static/css/pages/home_sections.css"></template>',
        )
        self.assertContains(home, "/static/css/pages/home_sections.css", count=2)
        self.assertNotContains(home, 'id="home-afisha"')
        self.assertNotContains(home, '/static/css/pages/home_sections_with_afisha.css')
        self.assertNotContains(home, '/static/css/pages/afisha_home.css')
        self.assertNotContains(home, '/static/css/components/event_controls.css')
        self.assertNotContains(home, '/static/css/pages/home_afisha_cards.css')
        self.assertNotContains(home, '/static/css/pages/afisha.css')

    def test_russian_public_event_countdown_has_one_label_and_full_words(self):
        event = self.event(self.now + timedelta(days=2, hours=19, minutes=30))
        with patch('django.utils.timezone.now', return_value=self.now):
            for path in ('/ru/', '/ru/afisha/', f'/ru/event/{event.slug}/'):
                with self.subTest(path=path):
                    response = self.client.get(path)
                    self.assertContains(response, 'data-km-timer-label>До начала:</span> <span data-km-timer-duration>2 дня 19 часов')
                    self.assertNotContains(response, 'data-km-timer-short')

    def test_russian_public_event_age_and_address(self):
        event = self.event(self.now + timedelta(days=2), age_from=3)
        raw_address = 'Баку город, Neftçilər prospekti 36'
        Event.objects.filter(pk=event.pk).update(venue_snapshot={'address': raw_address})
        for path in ('/ru/afisha/', f'/ru/event/{event.slug}/'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertContains(response, 'От 3 лет')
                self.assertContains(response, 'Баку, проспект Нефтяников, 36')
                self.assertNotContains(response, '3+ лет')
                self.assertNotContains(response, raw_address)
        event.refresh_from_db()
        self.assertEqual(event.venue_snapshot['address'], raw_address)

    def test_russian_home_copy_has_sentence_boundary_between_variants(self):
        from django.utils.html import strip_tags

        settings = SiteSettings.get_solo()
        settings.home_subtitle_ru = 'Кружки, секции, парки и развлечения — выбирайте по возрасту и району.'
        settings.save(update_fields=['home_subtitle_ru'])
        response = self.client.get('/ru/')
        copy = strip_tags(response.content.decode().split('<span class="home-hero-desktop-copy">', 2)[2].split('</p>', 1)[0])
        self.assertIn('по возрасту и району. Цены, возраст и отзывы', ' '.join(copy.split()))

    def test_active_filters_stay_collapsed_and_pagination_keeps_the_exact_age(self):
        from urllib.parse import parse_qs
        for hour in range(13):
            self.event(self.now + timedelta(hours=hour + 1), age_from=5, age_to=10)
        response = self.client.get('/ru/afisha/', {'q': 'Afisha QA', 'age': '8', 'page': '2'})
        self.assertNotRegex(response.content.decode(), r'<details[^>]*id="events-filters"[^>]*\bopen\b')
        self.assertEqual(parse_qs(response.context['query_without_page'])['age'], ['8'])
        self.assertContains(response, 'aria-current="page" aria-label="Страница 2"')
        self.assertContains(response, 'rel="prev"')
        self.assertNotContains(response, 'rel="next"')
        self.assertEqual(len(response.context['events']), 1)

    def test_cancelled_card_status_is_outside_the_decorative_image_link(self):
        start = self.now + timedelta(days=2)
        event = self.event(start, occurrence_state='cancelled')
        response = self.client.get('/ru/afisha/', {'date_from': start.astimezone(BAKU).date().isoformat()})
        html = response.content.decode()
        self.assertContains(response, f'id="event-card-{event.pk}"')
        card = html.split(f'id="event-card-{event.pk}"', 1)[1].split('</article>', 1)[0]
        media_link, body = card.split('</a>', 1)
        self.assertNotIn('Отменено', media_link)
        self.assertIn('Отменено', body)
        self.assertNotIn('data-km-timer', card)


class AfishaHistoryTests(TestCase):
    def setUp(self):
        settings = SiteSettings.get_solo()
        settings.events_section_enabled = True
        settings.save()
        self.category = Category.objects.create(code='history', name_az='History')
        self.now = timezone.now()

    def event(self, start, hours=2, **values):
        return Event.objects.create(name='History QA', name_az='History QA', name_ru='История QA',
            category=self.category, start_datetime=start, end_datetime=start + timedelta(hours=hours),
            status=Event.STATUS_PUBLISHED, **values)

    def test_history_lists_only_ended_events_of_last_year_newest_first(self):
        from catalog.services.event_afisha import query_past_events
        older = self.event(self.now - timedelta(days=30))
        newer = self.event(self.now - timedelta(days=2))
        self.event(self.now - timedelta(days=400))                       # outside the window
        self.event(self.now - timedelta(days=3), occurrence_state='cancelled')
        self.event(self.now - timedelta(hours=1), hours=5)               # still running
        self.event(self.now + timedelta(days=1))                         # upcoming
        self.assertEqual([e.pk for e in query_past_events({}, now=self.now)], [newer.pk, older.pk])

    def test_history_mode_on_afisha_page(self):
        past = self.event(self.now - timedelta(days=5))
        upcoming = self.event(self.now + timedelta(days=1))
        response = self.client.get('/ru/afisha/', {'when': 'past'})
        self.assertEqual(response.status_code, 200)
        ids = [event.pk for event in response.context['events']]
        self.assertEqual(ids, [past.pk])
        self.assertContains(response, 'name="when"')
        self.assertContains(response, 'noindex')
        self.assertNotIn(upcoming.pk, ids)
        live = self.client.get('/ru/afisha/')
        self.assertNotIn(past.pk, [event.pk for event in live.context['events']])
        self.assertEqual(live.context['events_quick_stats']['past'], 1)

    def test_ended_event_page_offers_upcoming_events(self):
        past = self.event(self.now - timedelta(days=5))
        upcoming = self.event(self.now + timedelta(days=1))
        response = self.client.get(past.get_absolute_url())
        self.assertContains(response, 'km-ev-more--after-end')
        self.assertContains(response, upcoming.get_absolute_url())
        self.assertNotContains(response, 'data-km-timer data-state="ended"')


class AfishaMapLayerTests(TestCase):
    def setUp(self):
        settings = SiteSettings.get_solo()
        settings.events_section_enabled = True
        settings.save()
        self.category = Category.objects.create(code='mapqa', name_az='Map QA')
        self.now = timezone.now()

    def event(self, start, venue=None, **values):
        event = Event.objects.create(name='Map QA', name_az='Map QA', name_ru='Карта QA', category=self.category,
            start_datetime=start, end_datetime=start + timedelta(hours=2), status=Event.STATUS_PUBLISHED, **values)
        if venue is not None:
            Event.objects.filter(pk=event.pk).update(venue_snapshot=venue)
            event.refresh_from_db()
        return event

    def test_points_use_only_the_approved_venue_snapshot(self):
        from catalog.services.event_afisha import event_map_points
        pinned = self.event(self.now + timedelta(hours=5), venue={'lat': '40.4093', 'lng': '49.8671', 'address': 'Baku'})
        self.event(self.now + timedelta(hours=6), event_format='online')                # online → no pin
        self.event(self.now + timedelta(hours=7), venue={'lat': '0', 'lng': '0'})
        self.event(self.now + timedelta(hours=8), venue={'lat': '40.4', 'lng': '49.8'}, occurrence_state='cancelled')
        self.event(self.now - timedelta(days=2), venue={'lat': '40.4', 'lng': '49.8'})
        points = event_map_points(language_code='ru', now=self.now)
        self.assertEqual([p['id'] for p in points], [pinned.pk])
        self.assertEqual((points[0]['lat'], points[0]['lng'], points[0]['phase']), (40.4093, 49.8671, 'soon'))
        self.assertTrue(points[0]['url'].startswith('/ru/event/'))

    def test_map_resolves_a_shared_event_photo_once_per_build(self):
        from catalog.services.event_afisha import event_map_points

        venue = {'lat': '40.4093', 'lng': '49.8671'}
        photos = ['events/shared.jpg', 'events/shared.jpg', '', 'events/other.jpg']
        events = [
            self.event(self.now + timedelta(hours=index + 1), venue=venue, photo=photo)
            for index, photo in enumerate(photos)
        ]
        version = 1

        def preview(photo):
            return {'preview': f'/media/v{version}/{photo.name}' if photo else ''}

        with patch('catalog.services.event_afisha.responsive_image', side_effect=preview) as resolve:
            for version in (1, 2):
                points = event_map_points(language_code='ru', now=self.now)
                self.assertEqual([point['id'] for point in points], [event.pk for event in events])
                self.assertEqual([point['image'] for point in points],
                                 [f'/media/v{version}/{name}' if name else '' for name in photos])
                self.assertEqual([call.args[0].name for call in resolve.call_args_list],
                                 ['events/shared.jpg', 'events/other.jpg'])
                resolve.reset_mock()

    def test_home_map_gets_layer_toggles_and_afisha_sits_before_the_parent_guide(self):
        self.event(self.now + timedelta(hours=30), venue={'lat': '40.4093', 'lng': '49.8671'})
        html = self.client.get('/ru/').content.decode()
        if 'id="home-map-section"' in html:  # the map renders only when places have pins
            self.assertIn('id="home-map-events"', html)
            self.assertIn('value="events" data-km-mode', html)
            self.assertIn('map_event_layer.js', html)
        self.assertLess(html.index('id="home-afisha"'), html.index('id="home-parent-guide-title"'))


class EventSuggestTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        settings = SiteSettings.get_solo()
        settings.events_section_enabled = True
        settings.save()

    def post(self, **overrides):
        import time
        data = {'title': 'Керамика для детей', 'name': 'Айгюн', 'contact': '+994501234567',
                'email': 'org@example.com', 'when': '28 ноября', 'started': str(int(time.time()) - 30)}
        data.update(overrides)
        return self.client.post('/ru/afisha/suggest/', data, HTTP_X_REQUESTED_WITH='fetch')

    def test_page_is_reachable_and_not_indexed(self):
        response = self.client.get('/ru/afisha/suggest/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-event-suggest-form')
        self.assertContains(response, 'noindex,follow')

    def test_suggestion_page_preserves_localized_copy_and_whatsapp_message(self):
        for language, label, action, whatsapp in (
            ('az', 'Tədbirin adı', 'Göndər', 'Salam! KidsMap afişasına tədbir əlavə etmək istəyirəm.'),
            ('ru', 'Название мероприятия', 'Отправить заявку',
             'Здравствуйте! Хочу добавить мероприятие в афишу KidsMap.'),
            ('en', 'Event name', 'Send', "Hello! I'd like to add an event to the KidsMap afisha."),
        ):
            with self.subTest(language=language), translation.override(language):
                response = self.client.get(reverse('event_suggest'))
                self.assertContains(response, f'<span>{label} <em', html=False)
                self.assertContains(response, f'<span>{action}</span>', html=True)
                self.assertIn(f'?text={whatsapp}"', unquote(response.content.decode()))
                self.assertContains(response, 'noindex,follow')

    def test_valid_request_becomes_one_email_with_reply_to(self):
        from django.core import mail
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['ok'])
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertIn('Керамика для детей', message.subject)
        self.assertEqual(message.reply_to, ['org@example.com'])
        self.assertIn('+994501234567', message.body)

    def test_contact_is_required_and_errors_come_back(self):
        from django.core import mail
        response = self.post(contact='', email='')
        self.assertEqual(response.status_code, 400)
        self.assertIn('__all__', response.json()['errors'])
        self.assertEqual(len(mail.outbox), 0)

    def test_bots_get_no_email(self):
        import time
        from django.core import mail
        self.assertTrue(self.post(website='http://spam').json()['ok'])
        self.assertTrue(self.post(started=str(int(time.time()))).json()['ok'])
        self.assertEqual(len(mail.outbox), 0)

    def test_hourly_limit_per_address(self):
        from django.core import mail
        codes = [self.post().status_code for _ in range(6)]
        self.assertEqual(codes[:5], [200] * 5)
        self.assertEqual(codes[5], 429)
        self.assertEqual(len(mail.outbox), 5)

    def test_without_js_the_page_posts_and_shows_success(self):
        import time
        from django.core import mail
        response = self.client.post('/ru/afisha/suggest/', {'title': 'Квест', 'name': 'Rauf', 'email': 'r@example.com',
                                                            'started': str(int(time.time()) - 10)})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Заявка отправлена')
        self.assertEqual(len(mail.outbox), 1)

    def test_invitations_on_afisha_pages(self):
        now = timezone.now()
        category = Category.objects.create(code='suggestqa', name_az='QA')
        event = Event.objects.create(name='QA', name_az='QA', category=category, status=Event.STATUS_PUBLISHED,
                                     start_datetime=now + timedelta(days=1), end_datetime=now + timedelta(days=1, hours=2))
        for url in ('/ru/afisha/', '/ru/afisha/?view=calendar', event.get_absolute_url()):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, 'data-event-suggest')
                self.assertContains(response, 'data-event-suggest-dialog')


class EventLanguageTests(TestCase):
    def setUp(self):
        settings = SiteSettings.get_solo()
        settings.events_section_enabled = True
        settings.save()
        self.category = Category.objects.create(code='langqa', name_az='Lang QA')
        self.now = timezone.now()

    def event(self, languages, **values):
        start = self.now + timedelta(days=1)
        return Event.objects.create(name='Lang QA', name_az='Lang QA', category=self.category, languages=languages,
            start_datetime=start, end_datetime=start + timedelta(hours=2), status=Event.STATUS_PUBLISHED, **values)

    def test_codes_are_normalised_and_matched_as_whole_codes(self):
        from catalog.services.event_languages import normalize, split, present
        self.assertEqual(normalize('ru, AZ, xx'), 'az,ru')
        self.assertEqual(normalize(['en', 'az', 'en']), 'az,en')
        self.assertEqual(split('ru,az'), ['az', 'ru'])
        self.assertEqual([item['short'] for item in present('ru,en', 'ru')], ['RU', 'EN'])

    def test_afisha_filter_by_language(self):
        ru = self.event('az,ru')
        en = self.event('en')
        self.event('')
        # A language-only filter is a collection page now (/ru/afisha/na-russkom/).
        ids = lambda lang: [e.pk for e in self.client.get('/ru/afisha/', {'lang': lang}, follow=True).context['events']]
        self.assertEqual(ids('ru'), [ru.pk])
        self.assertEqual(ids('en'), [en.pk])
        self.assertEqual(ids('xx'), [])
        response = self.client.get('/ru/afisha/', {'lang': 'ru'}, follow=True)
        self.assertEqual(response.redirect_chain, [('/ru/afisha/na-russkom/', 301)])
        self.assertContains(response, 'name="lang"')
        self.assertContains(response, 'km-ev-card__langs')
        calendar = self.client.get('/ru/afisha/', {'view': 'calendar', 'lang': 'ru'})
        self.assertIn('lang=ru', calendar.context['event_calendar']['list_url'])

    def test_language_is_shown_on_the_event_page_and_in_map_points(self):
        from catalog.services.event_afisha import event_map_points
        event = self.event('ru,en')
        Event.objects.filter(pk=event.pk).update(venue_snapshot={'lat': '40.41', 'lng': '49.86'})
        self.assertContains(self.client.get(event.get_absolute_url()), 'event-langs')
        point = event_map_points(language_code='ru', now=self.now)[0]
        self.assertEqual(point['languages'], ['RU', 'EN'])

    def test_owner_form_requires_a_language_on_submit_but_not_for_drafts(self):
        from catalog.forms import OwnerEventForm
        form = OwnerEventForm(data={})
        self.assertTrue(form.fields['languages'].required)
        self.assertFalse(form.is_valid())
        self.assertIn('languages', form.errors)
        self.assertEqual(form.fields['languages'].clean(['ru', 'az']), 'az,ru')

    def test_owner_cannot_send_for_review_without_a_language(self):
        from types import SimpleNamespace
        from catalog.controllers import owner_events_controller as controller
        from catalog.services import event_readiness
        event = SimpleNamespace(languages='')
        original = event_readiness.required_missing
        event_readiness.required_missing = lambda e: []
        try:
            self.assertEqual(len(controller._event_required_missing(event)), 1)
            event.languages = 'ru'
            self.assertEqual(controller._event_required_missing(event), [])
        finally:
            event_readiness.required_missing = original
