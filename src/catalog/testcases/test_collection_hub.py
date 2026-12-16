"""The public collection shelf and private editorial previews."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils.translation import override


class CollectionHubTests(TestCase):
    def test_desktop_and_drawer_reach_the_same_translated_hub(self):
        for url, label in [('/secmeler/', 'Seçmələr'), ('/ru/podborki/', 'Подборки'), ('/en/collections/', 'Collections')]:
            with self.subTest(url=url):
                page = self.client.get(url)
                self.assertContains(page, 'data-collections-nav', count=2)
                self.assertContains(page, f'<h1 id="hub-title">{label}</h1>')
                self.assertContains(page, 'data-guide-shelf')
                self.assertContains(page, 'data-topic="all"')

    @staticmethod
    def make_guide():
        from catalog.models import GuideCollection, GuideFolder, GuideBlock
        folder = GuideFolder.objects.create(key='science', order=1, icon='science',
            title_ru='Наука', title_az='Elm', title_en='Science')
        guide = GuideCollection.objects.create(
            folder=folder, featured=True, slug_az='tecrube', slug_ru='opyty', slug_en='experiments',
            title_az='Təcrübələr', title_ru='Опыты', title_en='Experiments',
            intro_az='Elm klubları', intro_ru='Клубы науки', intro_en='Science clubs')
        GuideBlock.objects.create(collection=guide, order=1, text_ru='Как выбрать клуб <script>x</script>',
            text_az='Klubu necə seçmək olar', text_en='How to choose a club')
        return guide

    def test_branded_titles_preserve_editorial_text_and_fallbacks(self):
        guide = self.make_guide()
        guide.seo_title_ru = 'Опыты — для всей семьи'
        guide.seo_title_en = 'Science clubs — KidsMap'
        guide.is_published = True
        guide.save()
        for path, title in (
            ('/secmeler/tecrube/', 'Təcrübələr'),
            ('/ru/podborki/opyty/', 'Опыты — для всей семьи'),
            ('/en/collections/experiments/', 'Science clubs'),
            ('/ru/podborki/', 'Подборки для родителей — куда сходить с детьми в Баку'),
            ('/ru/podborki/parki/', 'Парки Баку с детьми: площадки, прогулки и районы'),
        ):
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertEqual(page.context['seo_title'], title + ' | KidsMap')
                self.assertContains(page, f'<title>{title} | KidsMap</title>', count=1)
                self.assertContains(page, f'property="og:title" content="{title} | KidsMap"')

    def test_ordered_public_cards_and_cross_language_detail(self):
        obj = self.make_guide()
        self.assertNotContains(self.client.get('/ru/podborki/'), 'data-topic="science"')
        self.assertEqual(self.client.get('/ru/podborki/opyty/').status_code, 404)
        obj.is_published = True
        obj.save()
        page = self.client.get('/ru/podborki/')
        self.assertContains(page, 'data-topic="science"')
        self.assertContains(page, 'href="/ru/podborki/opyty/"')
        self.assertEqual(page.context['spotlight']['title'], 'Опыты')
        links = ('/secmeler/tecrube/', '/ru/podborki/opyty/', '/en/collections/experiments/')
        for link in links:
            response = self.client.get(link)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context['canonical_url'].split('testserver')[-1], link)
            for alternate in links:
                self.assertContains(response, alternate)
            self.assertNotContains(response, '<script>x</script>')
            self.assertContains(response, '"Article"')
            self.assertContains(response, '"BreadcrumbList"')
        self.assertContains(self.client.get(links[1]), '&lt;script&gt;')
        self.assertEqual(self.client.get('/ru/podborki/experiments/').status_code, 404)
        obj.is_published = False
        obj.save()
        self.assertEqual(self.client.get(links[1]).status_code, 404)
        self.assertNotContains(self.client.get('/ru/podborki/'), links[1])

    def test_draft_preview_requires_guide_permission_and_is_private(self):
        obj = self.make_guide()
        with override('ru'):
            link = reverse('collection_preview', kwargs={'pk': obj.pk})
        self.assertNotEqual(self.client.get(link).status_code, 200)
        staff = get_user_model().objects.create_user(username='previewer', is_staff=True)
        self.client.force_login(staff)
        self.assertNotEqual(self.client.get(link).status_code, 200)
        staff.is_superuser = True
        staff.save()
        page = self.client.get(link)
        self.assertContains(page, 'Опыты')
        self.assertIn('noindex', page['X-Robots-Tag'])
        self.assertIn('no-store', page['Cache-Control'])

    def test_publication_date_and_permanent_links_survive_a_return_to_draft(self):
        from django.core.exceptions import ValidationError
        guide = self.make_guide()
        guide.is_published = True
        guide.save()
        self.assertContains(self.client.get('/ru/podborki/opyty/'), '"datePublished"')
        guide.is_published = False
        guide.save()
        guide.slug_ru = 'new-address'
        with self.assertRaises(ValidationError):
            guide.save()

    def test_built_in_guides_prioritize_opening_a_place_before_long_advice(self):
        from catalog.testcases.utils import create_quality_place
        create_quality_place(category='parks-playgrounds')
        for path in ('/ru/podborki/parki/', '/secmeler/parklar/', '/en/collections/parks/'):
            with self.subTest(path=path):
                page = self.client.get(path)
                self.assertContains(page, 'class="pg-places__grid"')
                self.assertContains(page, 'id="guide-planning"')
                body = page.content.decode()
                self.assertLess(body.index('class="pg-places__grid"'), body.index('id="guide-planning"'))
                self.assertIn('href="#guide-planning"', body)

    def test_reading_layout_escapes_text_and_preserves_lists_and_editorial_tips(self):
        obj = self.make_guide()
        block = obj.blocks.get()
        block.title_ru = 'С чего начать'
        block.text_ru = ('Первый абзац.\r\n\r\nВторой абзац.\n- Спросите ребёнка\n'
                         '- Выберите день\n\n> Запишите вопрос <script>unsafe()</script>')
        block.save()
        obj.is_published = True
        obj.save()
        page = self.client.get('/ru/podborki/opyty/')
        self.assertContains(page, '<p>Первый абзац.</p>', html=True)
        self.assertContains(page, '<p>Второй абзац.</p>', html=True)
        self.assertContains(page, '<ul><li>Спросите ребёнка</li><li>Выберите день</li></ul>', html=True)
        self.assertContains(page, 'class="km-story__tip"')
        self.assertContains(page, 'Редакция KidsMap')
        self.assertContains(page, 'Запишите вопрос &lt;script&gt;unsafe()&lt;/script&gt;')
        self.assertNotContains(page, '<script>unsafe()')
        self.assertNotContains(page, 'data-reading-index')

    def test_long_articles_link_to_translated_chapters_without_js(self):
        obj = self.make_guide()
        for order in (2, 3, 4, 5):
            obj.blocks.create(order=order, title_az=f'Fəsil {order}', title_ru=f'Раздел {order}',
                              title_en=f'Chapter {order}', text_ru='Текст', text_en='Text', text_az='Mətn')
        obj.is_published = True
        obj.save()
        for link, label in (('/ru/podborki/opyty/', 'Раздел 3'), ('/secmeler/tecrube/', 'Fəsil 3'),
                            ('/en/collections/experiments/', 'Chapter 3')):
            with self.subTest(link=link):
                page = self.client.get(link)
                self.assertContains(page, 'data-reading-index')
                self.assertContains(page, 'href="#chapter-3"')
                self.assertContains(page, 'id="chapter-3"', count=1)
                self.assertContains(page, label, count=2)
                self.assertNotContains(page, 'href="#chapter-1"')
