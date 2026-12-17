"""Public discovery paths for translated collections, including without JavaScript."""
import re

from django.test import TestCase

from catalog import parent_guide_hub
from catalog.models import GuideCollection, GuideFolder, Place
from catalog.services.place_urls import place_path_for_language
from catalog.testcases.guide_paths import guide_path
from catalog.testcases.utils import create_quality_place

TOPICS = {
    'sport': ('usaqlar-ucun-uzguculuk', 'batut-lazertaq-kartinq'),
    'parks': ('pulsuz-parklar', 'heyvanlar-ve-quslar'),
    'museums': ('pulsuz-muzeyler', 'iceriseher'),
    'play-centers': ('usaqlar-ucun-ticaret-merkezleri', 'yagisli-gunde-usaqla'),
    'baku-with-kids': ('ilk-tamasa', 'yeni-il'),
}
LANGUAGES = (('az', ''), ('ru', '/ru'), ('en', '/en'))


class CollectionLinksTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Unrelated rubric and newer neighbours make accidental matches by date unlikely.
        folder = GuideFolder.objects.get(key='outings')
        cls.guides = {}
        keys = [key for pair in TOPICS.values() for key in pair]
        for n, key in enumerate([*keys, 'extra', 'draft']):
            cls.guides[key] = GuideCollection.objects.create(
                folder=folder, slug_az=key, slug_ru=f'tema-{n}', slug_en=f'topic-{n}',
                title_az=f'Mövzu {n}', title_ru=f'Тема {n}', title_en=f'Topic {n}',
                intro_az='Məkanlar', intro_ru='Места', intro_en='Places',
                featured=key in {'yeni-il', 'draft'}, is_published=key != 'draft',
            )

    def section(self, url, marker):
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        return page.content.decode().split(marker, 1)[1].split('</section>', 1)[0]

    def test_home_and_topic_pages_link_to_each_collection_in_the_current_language(self):
        for lang, prefix in LANGUAGES:
            home = self.section(prefix + '/', 'data-guide-track').split('</div>', 1)[0]
            urls = re.findall(r'href="([^"]+)"', home)
            self.assertEqual(urls[0], guide_path(prefix) + getattr(self.guides['yeni-il'], f'slug_{lang}') + '/')
            self.assertEqual(len(urls), len(set(urls)))
            self.assertNotIn(getattr(self.guides['draft'], f'title_{lang}'), home)
            for topic, keys in TOPICS.items():
                related = self.section(guide_path(prefix, topic), 'id="guide-related-title"')
                for key in keys:
                    obj = self.guides[key]
                    link = f'href="{guide_path(prefix)}{getattr(obj, f"slug_{lang}")}/"'
                    with self.subTest(topic=topic, lang=lang, key=key):
                        for html in (home, related):
                            self.assertEqual(html.count(link), 1, link)
                            self.assertIn(getattr(obj, f'title_{lang}'), html)

    def test_featured_play_guide_stays_first_and_all_ten_other_guides_share_one_query(self):
        play = GuideCollection.objects.get(slug_az='oyun-merkezleri')
        play.featured = True
        play.save()
        with self.assertNumQueries(1):
            featured, cards = parent_guide_hub.home_collections('ru')
        self.assertEqual(featured['slug'], 'play-centers')
        self.assertEqual(len(cards), 10)
        home = self.section('/ru/', 'data-guide-track').split('</div>', 1)[0]
        self.assertEqual(home.count('data-featured-collection'), 1)
        self.assertEqual(home.count(guide_path('/ru', 'play-centers')), 1)
        self.assertNotIn('/ru/podborki/tema-10/', home)

    def test_siblings_are_related_even_across_folders_and_unpublication_removes_links(self):
        guide = self.guides['pulsuz-muzeyler']
        guide.folder = GuideFolder.objects.get(key='sport')
        guide.title_ru = 'Бесплатные музеи для семей'
        guide.save()
        sources = (('/ru/', 'data-guide-track'), ('/ru/podborki/muzei/', 'id="guide-related-title"'),
                   ('/ru/podborki/tema-5/', 'class="km-story__more"'))
        for source, marker in sources:
            self.assertIn(guide.title_ru, self.section(source, marker))
        guide.is_published = False
        guide.save()
        for source, marker in sources:
            self.assertNotIn('/ru/podborki/tema-4/', self.section(source, marker))

    def test_place_only_links_back_to_distinct_published_collections_that_show_it(self):
        place = create_quality_place()
        guide = self.guides['pulsuz-parklar']
        guide.blocks.create(place=place)
        guide.blocks.create(place=place)
        self.guides['draft'].blocks.create(place=place)
        for lang, prefix in LANGUAGES:
            html = self.client.get(place_path_for_language(place, lang)).content.decode()
            self.assertIn('aria-labelledby="place-collections-title"', html)
            link = guide_path(prefix) + getattr(guide, f'slug_{lang}') + '/'
            self.assertEqual(html.count(f'href="{link}"'), 1)
            self.assertIn(getattr(guide, f'title_{lang}'), html)
            self.assertNotIn(getattr(self.guides['draft'], f'title_{lang}'), html)
        url = place_path_for_language(place, 'az')
        guide.is_published = False
        guide.save()
        self.assertNotContains(self.client.get(url), '/secmeler/pulsuz-parklar/')
        guide.is_published = True
        guide.save()
        Place.objects.filter(pk=place.pk).update(description_az='', description_en='', description_ru='')
        self.assertNotContains(self.client.get(url), '/secmeler/pulsuz-parklar/')
