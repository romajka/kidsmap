from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from catalog.models import Event, GuideCollection, GuideFolder, SiteSettings
from catalog.testcases.utils import create_quality_place


class CollectionEditorTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser('guide-test', 'guides@example.invalid', 'fixture')
        self.client.force_login(self.user)
        self.url = reverse('admin:catalog_guidecollection_add')
        self.post = {'folder': GuideFolder.objects.get(key='parents').pk, 'art': 'family',
                     'blocks-TOTAL_FORMS': 1, 'blocks-INITIAL_FORMS': 0, 'blocks-0-order': 1,
                     'is_published': 'on'}
        for lang in ('az', 'ru', 'en'):
            self.post.update({f'title_{lang}': f'Parent guide {lang}', f'intro_{lang}': f'Intro {lang}',
                              f'slug_{lang}': f'demo-trip-{lang}', f'blocks-0-text_{lang}': f'Notes {lang}'})

    def test_editor_and_navigation(self):
        page = self.client.get(self.url)
        self.assertContains(page, 'id="guidecollection_form"')
        self.assertContains(page, 'blocks-0-events')
        self.assertContains(page, reverse('admin:catalog_guidecollection_changelist'))
        self.assertContains(page, reverse('admin:catalog_guidefolder_changelist'))

    def test_draft_save_and_preview(self):
        del self.post['is_published'], self.post['intro_ru'], self.post['blocks-0-text_en']
        saved = self.client.post(self.url, {**self.post, '_continue': '1'})
        guide = GuideCollection.objects.get(slug_en='demo-trip-en')
        self.assertRedirects(saved, reverse('admin:catalog_guidecollection_change', args=[guide.pk]))
        listing = self.client.get(reverse('admin:catalog_guidecollection_changelist'))
        self.assertContains(listing, reverse('admin:catalog_guidecollection_change', args=[guide.pk]))
        self.assertNotContains(listing, 'name="action"')
        self.assertFalse(guide.is_published)
        self.assertEqual(guide.blocks.get().text_az, 'Notes az')
        page = self.client.get(reverse('admin:catalog_guidecollection_change', args=[guide.pk]))
        self.assertContains(page, reverse('collection_preview', kwargs={'pk': guide.pk}))

    @override_settings(ADMIN_HOST='admin.example.test', ALLOWED_HOSTS=['admin.example.test'])
    def test_preview_links_select_the_requested_language_independently_of_admin_cookie(self):
        host = {'HTTP_HOST': 'admin.example.test', 'secure': True}
        del self.post['is_published']
        self.assertEqual(self.client.post(self.url, self.post, **host).status_code, 302)
        guide = GuideCollection.objects.get(slug_az='demo-trip-az')
        edit = reverse('admin:catalog_guidecollection_change', args=[guide.pk])
        for cookie in (None, 'ru', 'en', 'az'):
            if cookie:
                self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = cookie
            editor = self.client.get(edit, **host)
            self.assertEqual(editor.context['editor_language'], cookie or 'ru')
            for lang in ('az', 'ru', 'en'):
                with self.subTest(cookie=cookie, lang=lang):
                    url = editor.context['editor_previews'][lang]
                    self.assertContains(editor, f'href="{url}"')
                    preview = self.client.get(url, **host)
                    self.assertEqual(preview.status_code, 200)
                    self.assertEqual(preview.wsgi_request.LANGUAGE_CODE, lang)
                    self.assertContains(preview, f'<h1 id="story-title">Parent guide {lang}</h1>')
                    self.assertIn('no-store', preview['Cache-Control'])
                    self.assertIn('noindex', preview['X-Robots-Tag'])
        self.client.logout()
        self.assertEqual(self.client.get(editor.context['editor_previews']['az'], **host).status_code, 404)

    def test_publication_requires_blocks_and_translated_copy(self):
        for invalid in ({'blocks-TOTAL_FORMS': 0}, {'blocks-0-text_en': ''}, {'slug_ru': 'muzei'}):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.client.post(self.url, {**self.post, **invalid}).status_code, 200)
                self.assertFalse(GuideCollection.objects.filter(slug_en='demo-trip-en').exists())
        self.assertEqual(self.client.post(self.url, self.post).status_code, 302)
        self.assertTrue(GuideCollection.objects.get(slug_en='demo-trip-en').is_published)

    def test_editor_collection_uses_the_guide_icon_font(self):
        self.assertEqual(self.client.post(self.url, self.post).status_code, 302)
        self.client.logout()
        response = self.client.get('/en/collections/demo-trip-en/')
        self.assertContains(response, 'MaterialSymbolsRounded-Guides.woff2', count=1)
        self.assertContains(response, 'css/public_theme_guides.css', count=1)
        self.assertNotContains(response, 'MaterialSymbolsRounded.woff2')

    def test_unpublished_place_does_not_publish(self):
        place = create_quality_place(status='draft', is_active=False)
        self.post['blocks-0-place'] = place.pk
        self.assertEqual(self.client.post(self.url, self.post).status_code, 200)
        self.assertFalse(GuideCollection.objects.filter(slug_en='demo-trip-en').exists())

    def test_event_choices_and_additional_slots(self):
        site = SiteSettings.get_solo()
        site.events_section_enabled = True
        site.save()
        now = timezone.now()
        def event(hour, status):
            return Event.objects.create(name='Studio', name_az='Studio', category_id='EDU', status=status,
                start_datetime=now+timedelta(hours=hour), end_datetime=now+timedelta(hours=hour+1))
        first, second, draft = event(1, 'published'), event(3, 'published'), event(4, 'draft')
        endpoint = reverse('admin:catalog_guidecollection_choices')
        page = self.client.get(endpoint, {'field_name': 'event', 'term': 'Studio'})
        self.assertEqual({int(item['id']) for item in page.json()['results']}, {first.pk, second.pk})
        self.post.update({'blocks-0-event':first.pk})
        for invalid in (first, draft):
            self.post['blocks-0-events'] = [invalid.pk]
            self.assertEqual(self.client.post(self.url, self.post).status_code, 200)
        self.post['blocks-0-events'] = [second.pk]
        self.assertEqual(self.client.post(self.url, self.post).status_code, 302)
        block = GuideCollection.objects.get(slug_en='demo-trip-en').blocks.get()
        self.assertEqual(block.event, first)
        self.assertEqual(list(block.events.all()), [second])
        self.client.force_login(get_user_model().objects.create_user('no-editor', is_staff=True))
        self.assertEqual(self.client.get(endpoint, {'field_name': 'event'}).status_code, 403)

    def test_publish_requires_existing_blocks_and_unchanged_slug(self):
        incomplete = dict(self.post)
        del incomplete['is_published'], incomplete['blocks-0-text_en']
        self.assertEqual(self.client.post(self.url, incomplete).status_code, 302)
        guide = GuideCollection.objects.get(slug_en='demo-trip-en')
        url = reverse('admin:catalog_guidecollection_change', args=[guide.pk])
        # Forging the management count must not leave incomplete saved blocks behind.
        self.assertEqual(self.client.post(url, self.post).status_code, 200)
        edit = {**self.post, 'blocks-INITIAL_FORMS': 1, 'blocks-0-id': guide.blocks.get().pk}
        self.assertEqual(self.client.post(url, edit).status_code, 302)
        self.assertEqual(self.client.post(url, {**edit, 'slug_az': 'another'}).status_code, 302)
        guide.refresh_from_db()
        self.assertTrue(guide.is_published)
        self.assertEqual(guide.slug_az, 'demo-trip-az')
        self.assertEqual(guide.blocks.get().text_en, 'Notes en')

    def test_editor_can_create_without_superuser_and_volunteer_cannot(self):
        from django.contrib.auth.models import Group, Permission
        from catalog.services.staff_roles import VOLUNTEER_GROUP
        staff = get_user_model().objects.create_user('editor', is_staff=True)
        staff.user_permissions.set(Permission.objects.filter(content_type__app_label='catalog',
            content_type__model__in=['guidecollection', 'guidefolder', 'guideblock']))
        self.client.force_login(staff)
        self.assertContains(self.client.get(self.url), 'id="guidecollection_form"')
        self.assertEqual(self.client.post(self.url, self.post).status_code, 302)
        staff.groups.add(Group.objects.get_or_create(name=VOLUNTEER_GROUP)[0])
        page = self.client.get(self.url)
        self.assertIn(page.status_code, (302, 403))

    def test_localized_admin_stays_localized(self):
        listing = self.client.get('/ru/admin/catalog/guidecollection/')
        self.assertContains(listing, '/ru/admin/catalog/guidecollection/add/')
        saved = self.client.post('/ru/admin/catalog/guidecollection/add/', {**self.post, '_continue': '1'})
        guide = GuideCollection.objects.get(slug_ru='demo-trip-ru')
        url = f'/ru/admin/catalog/guidecollection/{guide.pk}/change/'
        self.assertRedirects(saved, url)
        self.assertContains(self.client.get('/ru/admin/catalog/guidecollection/'), url)
        payload = {**self.post, 'blocks-INITIAL_FORMS': 1, 'blocks-0-id': guide.blocks.get().pk}
        self.assertRedirects(self.client.post(url, payload), '/ru/admin/catalog/guidecollection/')
