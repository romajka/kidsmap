"""Public regressions for locale fallback, place type and free guide selection."""
import json
import re
from datetime import time

from catalog.testcases.guide_paths import guide_path
from django.test import TestCase, override_settings
from django.utils import timezone
from django.utils.translation import override, pgettext

from catalog.models import Place, PlaceScheduleDay, PlaceScheduleInterval, PricingPlan
from catalog.testcases.utils import create_quality_place


@override_settings(PUBLIC_BASE_URL='', LOCAL_ANALYTICS_STORAGE_ENABLED=False)
class PublicTemplateBugTests(TestCase):
    def test_moderation_time_uses_the_page_language(self):
        for prefix, value in (('/ru', '24 часа'), ('/en', '24 hours'), ('', '24 saat')):
            with self.subTest(prefix=prefix):
                response = self.client.get(prefix + '/add-place/')
                self.assertContains(response, f'<span class="add-place-stat-value">{value}</span>', html=True)

    def test_russian_about_does_not_fall_back_to_az_favorites(self):
        response = self.client.get('/ru/about/')
        chip = re.search(r'<span class="about-feature-chip"><span class="material-symbols-rounded">favorite</span>\s*([^<]+)</span>', response.content.decode())
        self.assertIsNotNone(chip)
        self.assertEqual(chip.group(1), 'Избранное')

    def test_empty_review_heading_is_translated(self):
        for prefix, heading in (('/en', 'No reviews with text yet.'), ('', 'Hələ mətnli rəy yoxdur.')):
            with self.subTest(prefix=prefix):
                response = self.client.get(prefix + '/reviews/')
                self.assertContains(response, heading)
                self.assertNotContains(response, 'Пока нет отзывов с текстом')

    def test_place_type_is_visible_beside_name_and_absent_from_facts(self):
        place = create_quality_place(name='Synthetic athletics', name_az='Atletika', name_ru='Атлетика',
                                     name_en='Athletics', lesson_format='individual', lesson_duration_minutes=60)
        for lang, kind, label in (
            ('az', 'Daimi məkan', 'Məkan növü'),
            ('ru', 'Постоянное место', 'Тип места'),
            ('en', 'Permanent place', 'Place type'),
        ):
            with self.subTest(lang=lang), override(lang):
                response = self.client.get(place.get_absolute_url())
                html = response.content.decode()
                intro = html.split('class="place-poster__intro"', 1)[1].split('</h1>', 1)[0] + '</h1>'
                facts = html.split('class="detail-facts"', 1)[1].split('</section>', 1)[0]
                self.assertInHTML(f'<span class="place-poster__kind">{kind}</span>', '<div' + intro + '</div>')
                self.assertIn(place.name_i18n(lang), intro.split('<h1', 1)[1])
                self.assertNotIn(kind, facts)
                self.assertNotIn(label, facts)
                for section in (intro, facts):
                    self.assertNotIn('Individual', section)
                if lang == 'en':
                    self.assertContains(response, '60 min')
                    self.assertNotContains(response, '60 мин')

    def test_weekday_name_is_visible_in_full_in_each_language(self):
        place = create_quality_place(with_schedule_days=True)
        for lang, full in (('ru', 'Суббота'), ('az', 'Şənbə'), ('en', 'Saturday')):
            with self.subTest(lang=lang), override(lang):
                response = self.client.get(place.get_absolute_url())
                self.assertContains(response, f'<span>{full}</span>', html=True, count=1)
                self.assertContains(response, '10:00–16:00')

    def test_english_detail_duration_does_not_fall_back_to_russian(self):
        place = create_quality_place(name='Synthetic duration', lesson_duration_minutes=60)
        with override('en'):
            response = self.client.get(place.get_absolute_url())
        self.assertContains(response, '60 min')
        self.assertNotContains(response, '60 мин')

    def test_english_tariff_format_badges_are_translated(self):
        for lesson_format, label in (('group', 'Group'), ('individual', 'Individual'), ('open_visit', 'Open visit')):
            with self.subTest(lesson_format=lesson_format):
                place = create_quality_place(name='Synthetic tariff format')
                PricingPlan.objects.create(place=place, product_type='lesson', lesson_format=lesson_format, price_kind='exact', price=80)
                with override('en'):
                    response = self.client.get(place.get_absolute_url())
                badges = re.findall(r'<span class="detail-plans__badge">(.*?)</span>', response.content.decode(), re.S)
                self.assertEqual([badge.strip() for badge in badges], [label])

    def test_free_guide_includes_all_four_legacy_zero_price_venues(self):
        places = [create_quality_place(name=f'Zero price venue {i}', category='parks-playgrounds',
                  price_from=0, price_to=0) for i in range(4)]
        eligible = {p.pk for p in places}
        for prefix in ('/ru', '/en', ''):
            response = self.client.get(guide_path(prefix, 'baku-with-kids'))
            answer = next(item for item in response.context['guide_faq'] if item.get('key') == 'free')
            shown = {p['id'] for p in answer['places']}
            self.assertEqual(len(shown), 3)
            self.assertTrue(shown <= eligible)
            self.assertEqual({p['id'] for p in response.context['guide_places']}, eligible)

    def test_free_guide_uses_active_primary_tariffs_and_never_missing_prices(self):
        free = create_quality_place(name='Free primary museum', category='museums-culture')
        PricingPlan.objects.create(place=free, product_type='admission', price_kind='free')
        trial = create_quality_place(name='Trial only museum', category='museums-culture')
        PricingPlan.objects.create(place=trial, product_type='lesson', price_kind='free', is_trial=True)
        unknown = create_quality_place(name='Unknown price museum', category='museums-culture', price_from=None, price_to=None)
        inactive = create_quality_place(name='Inactive free price', category='museums-culture')
        PricingPlan.objects.create(place=inactive, product_type='admission', price_kind='free', is_active=False)
        mixed = create_quality_place(name='Mixed prices', category='museums-culture')
        PricingPlan.objects.create(place=mixed, product_type='admission', price_kind='free')
        PricingPlan.objects.create(place=mixed, product_type='admission', price_kind='exact', price=10)
        self.assert_free_places({free.pk})

    def test_free_guide_preserves_visibility_location_and_category(self):
        eligible = create_quality_place(name='Eligible free park', category='parks-playgrounds', price_mode='free')
        create_quality_place(name='Private free park', category='parks-playgrounds', price_mode='free', status=Place.STATUS_DRAFT)
        other_town = create_quality_place(name='Other town free park', category='parks-playgrounds', price_mode='free')
        # Historical stored location; this test exercises filtering, not coordinate assignment.
        Place.objects.filter(pk=other_town.pk).update(district='sumgait')
        create_quality_place(name='Free sport', category='SPRT', price_mode='free')
        create_quality_place(name='Paid services park', category='parks-playgrounds', price_mode='free_entry_paid_services')
        self.assert_free_places({eligible.pk})

    def assert_free_places(self, expected):
        for prefix in ('/ru', '/en', ''):
            with self.subTest(prefix=prefix):
                response = self.client.get(guide_path(prefix, 'baku-with-kids'))
                answer = next(item for item in response.context['guide_faq'] if item.get('key') == 'free')
                self.assertEqual({p['id'] for p in answer['places']}, expected)
                if expected:
                    self.assertNotContains(response, answer['empty_text'])

    def test_server_carousel_contains_each_card_once(self):
        places = [create_quality_place(name=f'Rail fixture {i}', is_home_recommended=True) for i in range(4)]
        response = self.client.get('/ru/')
        rail = response.content.decode().split('data-rail-track', 1)[1].split('</ul>', 1)[0]
        ids = re.findall(r'data-place-id="(\d+)"', rail)
        self.assertEqual(len(ids), 4)
        self.assertEqual(set(ids), {str(p.pk) for p in places})
        self.assertNotIn('data-rail-copy', rail)


    def test_variable_schedule_is_visible_in_the_poster_and_its_note_appears_once(self):
        note = 'Confirm museum admission hours before visiting.'
        place = create_quality_place(schedule='', schedule_mode='variable', schedule_note_en=note)
        with override('en'):
            response = self.client.get(place.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        poster = html.split('<header class="place-poster', 1)[1].split('</header>', 1)[0]
        schedule = html.split('<section id="schedule"', 1)[1].split('</section>', 1)[0]
        self.assertIn('Hours to be confirmed', poster)
        self.assertIn('href="#schedule"', poster)
        self.assertNotIn('place-ticket__open', poster)
        self.assertEqual(schedule.count(note), 1)
        schema = json.loads(response.context['place_schema_json'])
        self.assertNotIn('openingHoursSpecification', schema)

    def test_poster_shows_short_qualified_visiting_hours(self):
        headlines = {
            'az': 'Təxmini ziyarət saatları hər gün 09:00–18:00',
            'ru': 'Ориентировочные часы посещения — ежедневно 09:00–18:00',
            'en': 'Indicative visiting hours are 09:00–18:00 daily',
        }
        captions = {
            'az': 'Hər gün · təxmini',
            'ru': 'Ежедневно · ориентировочно',
            'en': 'Daily · approximate',
        }
        note = 'Confirm the last admission time before visiting.'
        place = create_quality_place(
            schedule='', schedule_mode='variable',
            **{f'schedule_note_{lang}': f'{headline}. {note}' for lang, headline in headlines.items()},
        )
        for lang, caption in captions.items():
            with self.subTest(lang=lang), override(lang):
                response = self.client.get(place.get_absolute_url())
                self.assertEqual(response.status_code, 200)
                html = response.content.decode()
                poster = html.split('<header class="place-poster', 1)[1].split('</header>', 1)[0]
                schedule = html.split('<section id="schedule"', 1)[1].split('</section>', 1)[0]
                self.assertInHTML('<strong>09:00–18:00</strong>', '<header>' + poster.split('>', 1)[1] + '</header>')
                self.assertIn(f'<small>{caption}</small>', poster)
                self.assertEqual(caption, pgettext('Approximate place hours', 'Ежедневно · ориентировочно'))
                self.assertNotIn(note, poster)
                self.assertIn('class="detail-schedule-247 detail-schedule-week-card"', schedule)
                self.assertEqual(schedule.count('class="detail-schedule-247__day"'), 7)
                self.assertIn('<strong class="detail-schedule-247__title">09:00–18:00</strong>', schedule)
                self.assertIn(caption, schedule)
                self.assertEqual(schedule.count(note), 1)
                self.assertNotIn('detail-schedule-247__day--today', schedule)
                self.assertNotIn('place-ticket__open', poster)
                self.assertNotIn('openingHoursSpecification', json.loads(response.context['place_schema_json']))

    def test_old_ticket_calendar_is_not_displayed_as_place_hours(self):
        note = "iTicket lists daily sessions from 09:00 to 17:30."
        place = create_quality_place(schedule="", schedule_mode="variable", schedule_note_en=note)
        with override("en"):
            response = self.client.get(place.get_absolute_url())
        self.assertNotContains(response, "Hours to be confirmed")
        self.assertNotContains(response, "09:00")
        self.assertNotContains(response, "17:30")
        self.assertNotContains(response, 'id="schedule"')
        self.assertNotContains(response, 'href="#schedule"')

    def test_empty_public_facts_do_not_leave_sections_or_links(self):
        place = create_quality_place(
            schedule="  ", schedule_note_en=" ", price_from=None, price_to=None,
            address=" ", district="", lat=None, lng=None, phone1="", age_from=None, age_to=None,
            extra_conditions_en=" ", additional_info_en="seed: internal workflow label",
        )
        with override("en"):
            response = self.client.get(place.get_absolute_url())
        self.assertContains(response, "Share with parents")
        for marker in (
            'id="schedule"', 'href="#schedule"', 'id="pricing"', 'href="#pricing"',
            'id="map"', '<a href="#map"', 'Hours to be confirmed', 'Price on request',
            'class="place-ticket"', 'class="detail-decision__title">Contacts',
            'class="detail-decision__cta-row"', 'internal workflow label',
        ):
            self.assertNotContains(response, marker)

    def test_schedule_only_and_photo_credits_do_not_invent_a_price(self):
        place = create_quality_place(
            schedule="Friday 11:00–16:00", price_from=None, price_to=None,
            additional_info_en="Photo: Synthetic photographer, CC BY 4.0.",
        )
        with override("en"):
            response = self.client.get(place.get_absolute_url())
        self.assertContains(response, 'id="schedule"')
        self.assertContains(response, 'href="#schedule"')
        self.assertContains(response, 'Synthetic photographer', count=1)
        self.assertNotContains(response, 'id="pricing"')
        self.assertNotContains(response, 'Price on request')

    def test_legacy_description_keeps_photo_sources_as_short_attribution_links(self):
        first = "https://commons.wikimedia.org/wiki/File:Castle_(2013).jpg"
        second = "https://commons.wikimedia.org/wiki/File:Main_gate.jpg"
        licence = "https://creativecommons.org/publicdomain/zero/1.0/"
        research = "https://example.org/report?internal=1"
        visit = "https://example.org/visit"
        place = create_quality_place(
            category="museums-culture",
            description_az=(
                "Qəsrin divarlarını və həyətdəki eksponatları görə bilərsiniz. "
                f"Ziyarət qaydaları {visit}.\n\n"
                f"Fotoşəkillər: En Merker, CC0 1.0. Qəsrin görünüşü: {first}\n"
                f"· Əsas qala qapısı:\n{second}\n"
                f"Lisenziya: {licence}\n\n"
                f"Mənbə: {research}"
            ),
            extra_conditions_az=f"Ekspozisiyaya giriş ödənişlidir. {research}",
            schedule_mode="by_appointment",
            schedule_note_az=f"Zənglə qeydiyyatdan keçin. {research}",
            public_links=[{"label": "Ziyarət qaydaları", "url": visit}],
        )
        with override("az"):
            response = self.client.get(place.get_absolute_url())
        html = response.content.decode()
        poster = html.split('<header class="place-poster', 1)[1].split("</header>", 1)[0]
        self.assertIn("həyətdəki eksponatları", poster)
        self.assertNotIn("En Merker", poster)
        self.assertNotIn(visit, poster)
        self.assertNotContains(response, research)
        self.assertContains(response, "Ekspozisiyaya giriş ödənişlidir")
        self.assertContains(response, "Zənglə qeydiyyatdan keçin")
        credits = html.split('<details class="detail-photo-credits">', 1)[1].split("</details>", 1)[0]
        self.assertIn("En Merker", credits)
        self.assertIn("Əsas qala qapısı", credits)
        for url, label in ((first, "Orijinal foto"), (second, "Orijinal foto"), (licence, "Lisenziya")):
            self.assertRegex(credits, rf'href="{re.escape(url)}"[^>]*>\s*{label}\s*</a>')
            self.assertNotIn(f">{url}</a>", credits)
        self.assertIn('href="' + visit + '"', html)
        schema = json.loads(response.context["place_schema_json"])
        self.assertNotIn("Wikimedia", schema["description"])
        self.assertNotIn(first, schema["description"])
        self.assertNotIn(visit, schema["description"])

    def test_incomplete_legacy_week_shows_only_valid_stored_days(self):
        place = create_quality_place(schedule="")
        for weekday in ("mon", "tue", "wed", "thu"):
            day = PlaceScheduleDay.objects.create(place=place, weekday=weekday, is_closed=False)
            if weekday != "tue":
                PlaceScheduleInterval.objects.create(
                    schedule_day=day, start_time=time(11), end_time=time(17 if weekday != "thu" else 11),
                )
        with override("en"):
            response = self.client.get(place.get_absolute_url())
        self.assertContains(response, '<span>Monday</span>', html=True)
        self.assertContains(response, '<span>Wednesday</span>', html=True)
        for label in ("Tuesday", "Thursday", "Friday", "Saturday", "Sunday"):
            self.assertNotContains(response, f'<span>{label}</span>', html=True)
        self.assertNotContains(response, 'Monday–Wednesday')
        self.assertEqual(
            [row["days"] for row in response.context["pricing_summary"]["schedule_rows"]],
            ["Monday", "Wednesday"],
        )
        schema = json.loads(response.context["place_schema_json"])
        self.assertEqual(
            [(row["dayOfWeek"][0].rsplit("/", 1)[1], row["opens"], row["closes"])
             for row in schema["openingHoursSpecification"]],
            [("Monday", "11:00", "17:00"), ("Wednesday", "11:00", "17:00")],
        )

    def test_confirmed_uniform_week_shows_all_days_and_keeps_opening_hours_schema(self):
        place = create_quality_place(schedule="", schedule_mode="regular")
        for weekday in ("mon", "tue", "wed", "thu", "fri", "sat", "sun"):
            day = PlaceScheduleDay.objects.create(place=place, weekday=weekday, is_closed=False)
            PlaceScheduleInterval.objects.create(schedule_day=day, start_time=time(9), end_time=time(18))

        with override("en"):
            response = self.client.get(place.get_absolute_url())

        self.assertContains(response, '<strong class="detail-schedule-247__title">09:00–18:00</strong>', html=True)
        self.assertContains(response, 'class="detail-schedule-247__day-name"', count=7)
        self.assertContains(response, 'aria-current="date"')
        schema = json.loads(response.context["place_schema_json"])
        self.assertEqual(len(schema["openingHoursSpecification"]), 7)

    def test_events_mode_without_public_sessions_omits_the_schedule(self):
        place = create_quality_place(schedule_mode="events")
        with override("en"):
            response = self.client.get(place.get_absolute_url())
        self.assertNotContains(response, 'id="schedule"')
        self.assertNotContains(response, 'href="#schedule"')
        self.assertNotContains(response, 'No upcoming events have been added yet.')

    def test_closed_place_omits_previous_schedule_and_prices(self):
        place = create_quality_place(with_schedule_days=True, with_pricing_plan=True)
        Place.objects.filter(pk=place.pk).update(
            operating_state="closed", operating_state_approved_at=timezone.now(),
        )
        with override("en"):
            response = self.client.get(place.get_absolute_url())
        self.assertContains(response, 'data-operating-state="closed"')
        for marker in ('id="schedule"', 'href="#schedule"', 'id="pricing"', 'href="#pricing"'):
            self.assertNotContains(response, marker)
        schema = json.loads(response.context["place_schema_json"])
        self.assertNotIn("openingHoursSpecification", schema)

    def test_legacy_schedule_does_not_duplicate_an_identical_note(self):
        note = 'Visit arrangements depend on the programme.'
        place = create_quality_place(schedule=note, schedule_note_en=note)
        with override('en'):
            response = self.client.get(place.get_absolute_url())
        html = response.content.decode()
        schedule = html.split('<section id="schedule"', 1)[1].split('</section>', 1)[0]
        self.assertEqual(schedule.count(note), 1)

    def test_legacy_text_schedule_has_a_link_in_the_poster(self):
        place = create_quality_place(schedule='Please check the venue timetable.')
        with override('en'):
            response = self.client.get(place.get_absolute_url())
        poster = response.content.decode().split('<header class="place-poster', 1)[1].split('</header>', 1)[0]
        self.assertIn('href="#schedule"', poster)
        self.assertNotIn('place-ticket__open', poster)

    def test_long_description_has_a_short_intro_and_full_text_below(self):
        intro = 'Explore the stone courtyard and a medieval watchtower.'
        detail = 'In the museum children can see finds from excavations and trace the route around the fortress. '
        place = create_quality_place(description_en=intro + '\n\n' + detail * 4)
        with override('en'):
            response = self.client.get(place.get_absolute_url())
        html = response.content.decode()
        poster = html.split('<header class="place-poster', 1)[1].split('</header>', 1)[0]
        self.assertIn(intro, poster)
        self.assertNotIn(detail.strip(), poster)
        about = html.split('<section id="about"', 1)[1].split('</section>', 1)[0]
        self.assertNotIn(intro, about)
        self.assertIn(detail.strip(), about)

    def test_ticket_operator_is_not_used_as_the_venue_website(self):
        ticket_url = 'https://iticket.az/en/events/tourism/demo-venue'
        duplicate_venue_url = 'https://iticket.az/en/venues/demo-venue'
        place = create_quality_place(
            website=duplicate_venue_url,
            public_links=[{'label': 'iTicket · Tickets', 'url': ticket_url}],
        )
        with override('en'):
            response = self.client.get(place.get_absolute_url())
        self.assertContains(response, f'href="{ticket_url}"', count=1)
        self.assertNotContains(response, duplicate_venue_url)
        place.website = ticket_url
        place.public_links = []
        place.save(update_fields=['website', 'public_links'])
        with override('en'):
            response = self.client.get(place.get_absolute_url())
        self.assertContains(response, f'href="{ticket_url}"', count=1)
        self.assertContains(response, 'data-place-public-link', count=1)
        place.website = 'https://museum.example/visit/'
        place.public_links = [{'label': 'iTicket · Tickets', 'url': ticket_url}]
        place.save(update_fields=['website', 'public_links'])
        with override('en'):
            response = self.client.get(place.get_absolute_url())
        html = response.content.decode()
        self.assertIn('href="https://museum.example/visit/"', html)
        self.assertLess(html.index('href="https://museum.example/visit/"'), html.index(f'href="{ticket_url}"'))


class PlaceDetailCleanupTests(TestCase):
    def test_sponsor_links_to_iseqebul_homepage_in_each_language(self):
        place = create_quality_place()
        for lang in ('az', 'ru', 'en'):
            with self.subTest(lang=lang), override(lang):
                response = self.client.get(place.get_absolute_url())
                self.assertContains(response, 'class="detail-sponsor-slot__link" href="https://iseqebul.az/"', count=1)

    def test_manat_has_a_screen_reader_code_and_keeps_the_offer_currency(self):
        place = create_quality_place(with_pricing_plan=True)
        for lang in ('az', 'ru', 'en'):
            with self.subTest(lang=lang), override(lang):
                response = self.client.get(place.get_absolute_url())
                offer = json.loads(response.context['place_schema_json'])['offers']
                self.assertEqual(offer['priceCurrency'], 'AZN')
                html = response.content.decode()
                for prefix in ('detail-decision__price-value', 'detail-plans__price'):
                    field = html.split(f'class="{prefix}">', 1)[1]
                    self.assertRegex(field, r'^80 <span aria-hidden="true">₼</span><span class="visually-hidden">AZN</span>')

    def test_uniform_week_collapses_only_identical_open_days(self):
        from catalog.templatetags.place_detail_extras import uniform_week
        same = [{'lines': ['10:00–22:30'], 'is_closed': False} for _ in range(7)]
        self.assertEqual(uniform_week(same), '10:00–22:30')
        self.assertEqual(uniform_week(same[:6] + [{'lines': ['10:00–18:00'], 'is_closed': False}]), '')
        self.assertEqual(uniform_week(same[:6] + [{'lines': [], 'is_closed': True}]), '')
        self.assertEqual(uniform_week([]), '')
