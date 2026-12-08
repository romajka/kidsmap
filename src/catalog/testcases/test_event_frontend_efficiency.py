"""Public event facts and registration remain usable without reading long content."""
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.template import Context, Engine
from django.test import SimpleTestCase
from django.utils import timezone
from django.utils.translation import override, trans_real


class EventFrontendEfficiencyTests(SimpleTestCase):
    def setUp(self):
        self.engine = Engine(dirs=[str(Path(__file__).parents[1] / 'templates')], loaders=[
            ('django.template.loaders.locmem.Loader', {'base.html': '{% block extra_head %}{% endblock %}{% block content %}{% endblock %}'}),
            'django.template.loaders.filesystem.Loader'], libraries={
                'i18n': 'django.templatetags.i18n', 'static': 'django.templatetags.static',
                'tz': 'django.templatetags.tz', 'catalog_i18n': 'catalog.templatetags.catalog_i18n',
                'event_editorial': 'catalog.templatetags.event_editorial',
                'catalog_pagination': 'catalog.templatetags.catalog_pagination'})
        now = timezone.now()
        self.event = SimpleNamespace(pk=123, name_i18n='Event title', name_az='Event title', name_ru='Event title',
            description_az='Long event description', start_datetime=now+timedelta(days=1),
            end_datetime=now+timedelta(days=1,hours=1), age_public_label='6–12 лет', price_display='15 AZN',
            photo=None, gallery=SimpleNamespace(all=[]), occurrence_state='scheduled', has_ended=False,
            get_category_display='Art', get_absolute_url='/ru/event/123-event/',
            registration={'url':'https://example.com/book', 'label':'Записаться', 'kind':'link'},
            public_venue={'address':'Venue address'}, event_format='physical')

    def render(self, path):
        return self.engine.get_template(path).render(Context({'event':self.event, 'language':'ru',
            'event_venue': {'address':'Venue address'}, 'event_schema_json':'{}'}))

    def test_detail_shows_facts_and_registration_before_description_and_photo(self):
        html = self.render('catalog/event_detail.html')
        for fact in ['15 AZN', '6–12', 'Venue address', 'https://example.com/book']:
            self.assertLess(html.index(fact), html.index('Long event description'))
            self.assertLess(html.index(fact), html.index('event-detail-media'))
        self.assertNotIn('data-temporary-event-timer', html)
        self.assertNotIn('Временное мероприятие', html)

    def test_listing_uses_chosen_registration_without_guessing_whatsapp(self):
        self.event.phone = '+994501234567'
        html = self.render('catalog/includes/event_listing_card.html')
        self.assertIn('href="https://example.com/book"', html)
        self.assertNotIn('wa.me/', html)
        self.assertNotIn('data-temporary-event-timer', html)

    def test_detail_explains_a_missing_legacy_price(self):
        self.event.price_mode = 'legacy'
        self.event.price_display = ''
        self.assertIn('Цена не указана', self.render('catalog/event_detail.html'))

    def test_cancelled_and_ended_do_not_offer_booking(self):
        for ended, state in [(False, 'cancelled'), (True, 'scheduled')]:
            self.event.has_ended, self.event.occurrence_state = ended, state
            for path in ['catalog/event_detail.html', 'catalog/includes/event_listing_card.html']:
                html = self.render(path)
                self.assertNotIn('https://example.com/book', html)
                self.assertIn('Отменено' if state == 'cancelled' else 'Завершено', html)

    def test_listing_has_one_filter_form_and_child_age_input(self):
        html = self.render('catalog/events_landing.html')
        self.assertEqual(html.count('method="get"'), 1)
        self.assertEqual(html.count('name="date_from"'), 1)
        self.assertEqual(html.count('name="date_to"'), 1)
        self.assertIn('name="age"', html)

    def test_event_card_and_agenda_accept_a_complete_translated_age_phrase(self):
        self.event.age_public_label = "6-12"
        groups = [SimpleNamespace(event=self.event)]
        days = [SimpleNamespace(day=self.event.start_datetime.date(), groups=groups)]
        english = trans_real.translation("en")
        original_gettext = english.gettext

        def translate(message):
            if message == "Event listing age format\x04{age}":
                return "Ages {age}"
            return original_gettext(message)

        with override("en"), patch.object(english, "gettext", side_effect=translate):
            for template in ("event_listing_card.html", "event_day_agenda.html"):
                with self.subTest(template=template):
                    html = self.engine.get_template("catalog/includes/" + template).render(
                        Context({"event": self.event, "event_days": days, "language": "en"})
                    )
                    self.assertIn("Ages 6-12", html)
