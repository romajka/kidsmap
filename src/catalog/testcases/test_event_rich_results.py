import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import Client, SimpleTestCase, TestCase
from django.utils import timezone
from django.utils.translation import override

from catalog.models import Category, Event, SiteSettings
from catalog.services.event_search import ticket_offer
from catalog.testcases import admin as legacy_admin


class EventOfferAvailabilityTests(SimpleTestCase):
    def test_offer_emits_only_recognized_recent_availability(self):
        now = timezone.now()
        event = Event(end_datetime=now + timedelta(days=4), price_mode='from', price_amount=5,
                      registration_method='link', registration_url='https://tickets.example/show/1')
        for state, checked_at, expected in (
            ('InStock', now, 'https://schema.org/InStock'),
            ('SoldOut', now, 'https://schema.org/SoldOut'),
            ('PreOrder', now, 'https://schema.org/PreOrder'),
            ('unknown', now, None),
            ('InStock', None, None),
            ('InStock', now - timedelta(days=2), None),
            ('InStock', now + timedelta(hours=1), None),
        ):
            with self.subTest(state=state, checked_at=checked_at):
                event.ticket_availability = state
                event.ticket_availability_checked_at = checked_at
                self.assertEqual(ticket_offer(event).get('availability'), expected)

    def test_sold_out_ticket_link_invites_a_status_check(self):
        now = timezone.now()
        event = Event(end_datetime=now + timedelta(days=4), registration_method='link',
                      registration_url='https://iticket.az/events/theatre/synthetic/1',
                      ticket_availability='SoldOut', ticket_availability_checked_at=now)
        with override('ru'):
            markup = render_to_string('catalog/includes/event_registration.html', {
                'event': event, 'event_detail_cta': True, 'language': 'ru',
            })
        self.assertIn('Проверить наличие', markup)
        self.assertNotIn('Билеты на iTicket', markup)


class EventRichResultsTests(TestCase):
    def setUp(self):
        settings = SiteSettings.get_solo()
        settings.events_section_enabled = True
        settings.save()
        self.actor = get_user_model().objects.create_superuser('event-editor', password='synthetic')
        self.category, _ = Category.objects.get_or_create(code='EDU', defaults={'name_az': 'Synthetic category'})
        self.now = timezone.now()
        start = self.now + timedelta(days=4)
        self.event = Event.objects.create(
            name_az='Sintetik tamaşa', name_ru='Тестовый спектакль', name_en='Synthetic performance',
            description_az='Sintetik təsvir', category=self.category, address='Bakı şəhəri, Test ünvanı 1',
            start_datetime=start, end_datetime=start + timedelta(hours=1), languages='az', status='published',
            price_mode='from', price_amount=5, registration_method='link',
            registration_url='https://tickets.example/show/1', photo='events/synthetic.jpg',
        )
        self.admin_url = f'/admin/catalog/event/{self.event.pk}/change/'
        self.client.force_login(self.actor)

    def save_facts(self, **changes):
        values = {
            'external_organizer_name': 'Synthetic Puppet Theatre',
            'external_organizer_url': 'https://theatre.example/',
            'ticket_availability': 'InStock',
            'ticket_availability_checked_at': timezone.localtime(self.now).strftime('%Y-%m-%dT%H:%M'),
        }
        values.update(changes)
        data = legacy_admin.TestAdminOwnershipModerationUX._admin_event_change_payload(self, self.event, **values)
        return self.client.post(self.admin_url, data)

    def page(self, language='az'):
        with override(language):
            response = Client().get(self.event.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        return response, json.loads(response.context['event_schema_json'])

    def test_editorial_facts_are_saved_and_rendered_in_all_languages(self):
        with override('ru'):
            response = self.save_facts()
            self.assertEqual(response.status_code, 302, response.context['adminform'].form.errors if response.context else '')
            reopened = self.client.get(self.admin_url)
            self.assertIn('external_organizer_name', reopened.context['adminform'].form.fields)
            self.assertIn('ticket_availability_checked_at', reopened.context['adminform'].form.fields)
            self.assertContains(reopened, 'id="id_external_organizer_name"')
            self.assertContains(reopened, 'id="id_ticket_availability_checked_at"')
        self.event.refresh_from_db()
        self.assertIsNone(self.event.organizer_organization_id)
        self.assertIsNone(self.event.organizer_specialist_id)
        self.assertEqual(self.event.organizer_resolution, Event.ORGANIZER_LEGACY_UNRESOLVED)
        for language, label in [('az', 'Biletlər satışdadır'), ('ru', 'Билеты в наличии'), ('en', 'Tickets available')]:
            with self.subTest(language=language):
                response, schema = self.page(language)
                self.assertContains(response, '<a href="https://theatre.example/">Synthetic Puppet Theatre</a>', html=True)
                self.assertContains(response, label)
                self.assertEqual(schema.get('organizer'), {
                    '@type': 'Organization', 'name': 'Synthetic Puppet Theatre', 'url': 'https://theatre.example/',
                })
                self.assertEqual(schema['offers'].get('availability'), 'https://schema.org/InStock')
                self.assertNotIn('validFrom', schema['offers'])
                self.assertNotIn('performer', schema)

    def test_availability_requires_a_check_and_a_public_booking_link(self):
        response = self.save_facts(ticket_availability_checked_at='')
        self.assertEqual(response.status_code, 200)
        self.assertIn('ticket_availability_checked_at', response.context['adminform'].form.errors)
        response = self.save_facts(registration_method='phone')
        self.assertEqual(response.status_code, 200)
        self.assertIn('ticket_availability', response.context['adminform'].form.errors)

    def test_old_availability_is_omitted_and_changed_link_invalidates_a_check(self):
        response = self.save_facts()
        self.assertEqual(response.status_code, 302)
        self.event.refresh_from_db()
        self.event.registration_url = 'https://tickets.example/show/2'
        self.event.save(update_fields=['registration_url'])
        self.event.refresh_from_db()
        self.assertEqual(self.event.ticket_availability, '')
        self.assertIsNone(self.event.ticket_availability_checked_at)
        _, schema = self.page()
        self.assertNotIn('availability', schema['offers'])

        old = timezone.localtime(self.now - timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')
        response = self.save_facts(ticket_availability_checked_at=old)
        self.assertEqual(response.status_code, 302)
        _, schema = self.page()
        self.assertNotIn('availability', schema['offers'])
