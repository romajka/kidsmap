"""Permanent, editor-managed play guide and its search entry points."""
from xml.etree import ElementTree

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils.translation import override

from catalog.models import GuideCollection, Place, Subcategory
from catalog.testcases.utils import create_quality_place


class PlayCenterEditorTests(TestCase):
    url = '/secmeler/oyun-merkezleri/'

    def guide(self):
        return GuideCollection.objects.get(slug_az='oyun-merkezleri')

    def center(self, pk, **kwargs):
        return create_quality_place(pk=pk, name_az=f'Mərkəz {pk}', category='FUN',
            subcategory=Subcategory.active.get(code='kids-play-centers'), district='baku_sabail',
            price_from=10, price_to=20, **kwargs)

    def test_search_intent_and_links(self):
        guide = self.guide()
        for order, pk in enumerate((78, 506, 555), 1):
            guide.blocks.create(order=order, place=self.center(pk))
        page = self.client.get(self.url)
        self.assertContains(page, 'Bakıda uşaqlar üçün əyləncə və oyun mərkəzləri')
        self.assertContains(page, 'Bakıda uşaq əyləncə mərkəzləri – qiymətlər və ünvanlar | KidsMap')
        self.assertContains(page, 'data-guide-facts')
        self.assertContains(page, 'id="play-compare"')
        self.assertContains(page, 'Mərkəz 506')
        self.assertContains(page, 'Mərkəz 555')
        self.assertContains(self.client.get('/'), 'Bakıda uşaq əyləncə mərkəzləri')
        family = self.client.get('/secmeler/usaqla-bakida/')
        shortcut = next(c for c in family.context['guide_quick_choices'] if c['key'] == 'play-centers')
        self.assertEqual(shortcut['url'], self.url)
        catalog = next(c for c in family.context['guide_quick_choices'] if c['key'] == 'play-catalog')
        self.assertIn('subcategory=', catalog['url'])
        self.assertContains(family, 'Bütün oyun mərkəzlərinə bax')

    def test_editor_can_update_one_permanent_guide_in_place(self):
        obj = self.guide()
        self.assertTrue(obj.is_published)
        self.assertGreaterEqual(obj.blocks.count(), 6)
        user = get_user_model().objects.create_superuser('play-editor', 'fixture@example.invalid', 'test')
        self.client.force_login(user)
        editor = reverse('admin:catalog_guidecollection_change', args=[obj.pk])
        self.assertContains(self.client.get(reverse('admin:catalog_guidecollection_changelist')), editor)
        form = self.client.get(editor)
        self.assertContains(form, 'id="guidecollection_form"')
        self.assertTrue(form.context['adminform'].form.fields['slug_az'].disabled)
        self.assertNotContains(form, 'name="blocks-0-event"')
        post = {**form.context['adminform'].form.initial, 'slug_az': 'different', 'is_published': 'on',
                'title_az': 'Yeni başlıq', 'seo_title_az': 'AZ Search', 'intro_az': 'Sınaq mətni',
                'seo_description_az': 'Qısa məlumat'}
        post = {k: v for k, v in post.items() if v}
        blocks = list(obj.blocks.all())
        post.update({'blocks-INITIAL_FORMS': len(blocks), 'blocks-TOTAL_FORMS': len(blocks) + 1})
        for index, block in enumerate(blocks):
            fields = ('id', 'order', 'title_az', 'title_en', 'title_ru', 'text_az', 'text_en', 'text_ru')
            post.update({f'blocks-{index}-{key}': getattr(block, key) for key in fields})
        post['blocks-0-text_az'] = 'Redaktə edilmiş cavab'
        place = self.center(815)
        post[f'blocks-{len(blocks)}-place'] = place.pk
        post[f'blocks-{len(blocks)}-order'] = 1
        saved = self.client.post(editor, post)
        self.assertEqual(saved.status_code, 302)
        self.assertEqual(self.guide().title_az, 'Yeni başlıq')
        self.assertContains(self.client.get(editor), 'Yeni başlıq')
        self.assertContains(self.client.get('/secmeler/'), 'Yeni başlıq')
        page = self.client.get(self.url)
        for text in ('Yeni başlıq', 'Qısa məlumat', 'AZ Search | KidsMap', 'Redaktə edilmiş cavab', 'Mərkəz 815'):
            self.assertContains(page, text)
        self.assertNotContains(self.client.get('/ru/podborki/igrovye-centry/'), 'Yeni başlıq')
        self.assertEqual([p['id'] for p in page.context['guide_places']], [815])
        Place.objects.filter(pk=815).update(status=Place.STATUS_DRAFT)
        self.assertNotContains(self.client.get(self.url), 'Mərkəz 815')
        sitemap = ElementTree.fromstring(self.client.get('/sitemap.xml').content)
        urls = [node.text for node in sitemap.findall('.//{*}loc')]
        self.assertEqual(sum(u.endswith(self.url) for u in urls), 1)
        obj.refresh_from_db()
        obj.slug_az = 'fake-slug'
        with self.assertRaises(ValidationError):
            obj.save()

    def test_draft_hidden_from_links_but_preview_uses_same_layout(self):
        obj = self.guide()
        obj.title_en = 'Private editing'
        obj.is_published = False
        obj.save()
        for path in ('/', '/secmeler/', '/secmeler/usaqla-bakida/', '/sitemap.xml'):
            self.assertNotContains(self.client.get(path), self.url)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        with override('en'):
            preview = reverse('collection_preview', kwargs={'pk': obj.pk})
        self.assertNotEqual(self.client.get(preview).status_code, 200)
        self.client.force_login(get_user_model().objects.create_superuser('staff', 'staff@example.invalid', 'test'))
        response = self.client.get(preview)
        self.assertContains(response, 'Private editing')
        self.assertContains(response, 'parent-guide--play-centers')
        self.assertIn('noindex', response['X-Robots-Tag'])
        self.assertIn('no-store', response['Cache-Control'])
        self.assertNotContains(response, '"@type": "Article"')

    def test_alias_cannot_be_claimed_by_other_collection(self):
        obj = self.guide()
        obj.pk = None
        obj.slug_ru = 'test-alias-ru'
        with self.assertRaises(ValidationError):
            obj.save()

    def test_editable_advice_and_stable_identifiers_for_questions(self):
        obj = self.guide()
        question = obj.blocks.get(section_key='faq-tickets')
        question.title_az = 'Giriş neçəyədir?'
        question.order = 1
        question.save()
        tip = obj.blocks.get(section_key='planning-0')
        tip.text_az = 'İlk addım\nHazırlıq\nNövbəti addım'
        tip.save()
        response = self.client.get(self.url)
        self.assertContains(response, 'href="#guide-faq-tickets"')
        self.assertContains(response, 'id="guide-faq-tickets"')
        self.assertContains(response, 'Giriş neçəyədir?')
        self.assertContains(response, '<li>Hazırlıq</li>')
        self.assertNotContains(self.client.get('/en/collections/play-centers/'), 'İlk addım')

    def test_filtered_picker_cannot_link_unrelated_places_or_delete_the_page(self):
        from catalog.domain_admin.guides import GuideBlockForm

        valid = self.center(901)
        outside = self.center(902)
        Place.objects.filter(pk=outside.pk).update(district='ganja')
        other = create_quality_place(pk=903, category='EDU')
        for pk in (outside.pk, other.pk):
            form = GuideBlockForm(data={'place': pk, 'order': 10}, play=True)
            self.assertFalse(form.is_valid())
            self.assertIn('place', form.errors)
        self.client.force_login(get_user_model().objects.create_superuser('editor', 'play@example.invalid', 'test'))
        picker = reverse('admin:catalog_guidecollection_choices')
        result = self.client.get(picker, {'play': '1', 'field_name': 'place'}).json()
        self.assertEqual([item['id'] for item in result['results']], [valid.pk])
        url = reverse('admin:catalog_guidecollection_delete', args=[self.guide().pk])
        self.assertEqual(self.client.post(url, {'post': 'yes'}).status_code, 403)
        self.assertTrue(self.guide().is_published)

    def test_editor_cover_overrides_default_share_image_and_preserves_language_links(self):
        obj = self.guide()
        obj.cover = 'collections/demo.webp'
        obj.save()
        page = self.client.get(self.url)
        self.assertContains(page, 'src="/media/collections/demo.webp"')
        self.assertContains(page, 'property="og:image" content="http://testserver/media/collections/demo.webp"')
        self.assertNotContains(page, 'img/share/guide-play-centers.webp')
        self.assertContains(page, 'hreflang="en" href="http://testserver/en/collections/play-centers/"')
