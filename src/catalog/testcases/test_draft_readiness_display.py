import json
import re

from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils.translation import override
from catalog.models import ServerDraft
from catalog.services import publication
from catalog.services.place_working_drafts import working_drafts_overview


class DraftReadinessDisplayTest(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(
            username='draft_test_owner',
            email='draft_test@example.com',
            password='TestPassword123!',
        )
        self.draft = ServerDraft.objects.create(
            actor=self.user,
            target_type='place',
            schema_version=publication.SCHEMA_VERSION,
            fields={'name_ru': 'Тестовый черновик робототехники', 'name_az': 'Robototexnika qaralaması'},
        )

    def test_working_drafts_overview_includes_readiness(self):
        overview = working_drafts_overview(user=self.user)
        self.assertEqual(overview['working_drafts_overview_count'], 1)
        card = overview['working_drafts_overview'][0]
        self.assertEqual(card['id'], str(self.draft.pk))
        self.assertIn('readiness', card)
        readiness = card['readiness']
        self.assertIn('percentage', readiness)
        self.assertIn('missing_labels', readiness)
        self.assertGreater(readiness['required_count'], 0)
        self.assertTrue(len(readiness['missing_labels']) > 0)

    def test_account_overview_page_renders_draft_progress_and_chips(self):
        self.client.force_login(self.user)
        response = self.client.get('/ru/account/')
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')
        self.assertIn('account-draft-row', html)
        self.assertIn('account-draft-missing', html)
        self.assertIn(f'data-working-draft-id="{self.draft.pk}"', html)

    def test_owner_places_dashboard_renders_draft_progress_and_chips(self):
        self.client.force_login(self.user)
        for language, discard_label in (
            ('az', 'Qaralamanı sil'),
            ('ru', 'Удалить черновик'),
            ('en', 'Discard draft'),
        ):
            with self.subTest(language=language), override(language):
                response = self.client.get(reverse('owner_places_dashboard'))
                self.assertContains(response, 'account-owner-card--draft')
                self.assertContains(response, 'account-draft-missing')
                self.assertContains(response, 'account-draft-chip')
                self.assertContains(response, f'data-working-draft-id="{self.draft.pk}"')
                self.assertContains(response, 'data-working-draft-delete')
                self.assertContains(response, f'>{discard_label}</button>')

    def test_owner_dashboard_supplies_localized_draft_dialog(self):
        self.client.force_login(self.user)
        for language, title, action, conflict in (
            ('az', 'Bu qaralama silinsin?', 'Qaralamanı sil', 'Qaralama dəyişib.'),
            ('ru', 'Удалить этот черновик?', 'Удалить черновик', 'Черновик изменился.'),
            ('en', 'Discard this draft?', 'Discard draft', 'The draft changed.'),
        ):
            with self.subTest(language=language), override(language):
                response = self.client.get(reverse('owner_places_dashboard'))
                self.assertContains(response, 'id="km-working-draft-copy"', count=1)
                copy = json.loads(re.search(
                    r'<script id="km-working-draft-copy" type="application/json">(.*?)</script>',
                    response.content.decode(),
                ).group(1))
                self.assertEqual(copy['title'], title)
                self.assertEqual(copy['confirmText'], action)
                self.assertTrue(copy['conflict'].startswith(conflict))
