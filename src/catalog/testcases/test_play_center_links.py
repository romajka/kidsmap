"""Contextual links use the visible venue's taxonomy, independently of the site footer."""
from django.test import TestCase

from catalog.models import GuideCollection, GuideFolder, Place, Subcategory
from catalog.services.collection_blocks import is_baku_play_center
from catalog.services.place_urls import place_path_for_language
from catalog.services.play_center_guide import play_venues
from catalog.services.public_presentation import prepare_cards
from catalog.testcases.guide_paths import guide_path
from catalog.testcases.utils import create_quality_place


class PlayCenterLinkTests(TestCase):
    def setUp(self):
        self.play = Subcategory.active.get(code='kids-play-centers')
        self.collection = GuideCollection.objects.create(
            folder=GuideFolder.objects.get(key='outings'), is_published=True,
            slug_az='seher', slug_ru='gorod', slug_en='city',
            title_az='Şəhər', title_ru='Город', title_en='City',
            intro_az='Gəzinti', intro_ru='Прогулка', intro_en='A walk',
        )

    def add_center(self, **overrides):
        place = create_quality_place(**{
            'category': 'FUN', 'subcategory': self.play, 'district': 'baku_sabail', **overrides,
        })
        self.collection.blocks.create(place=place)
        return place

    def test_venue_and_collection_each_link_once_to_the_localized_comparison(self):
        place = self.add_center()
        self.add_center(district='baku')
        for lang, prefix, slug, label in (
            ('az', '', 'seher', 'Bakıda uşaq əyləncə mərkəzləri'),
            ('ru', '/ru', 'gorod', 'Детские развлекательные центры Баку'),
            ('en', '/en', 'city', 'Children’s entertainment centres in Baku'),
        ):
            for url in (place_path_for_language(place, lang), guide_path(prefix) + slug + '/'):
                with self.subTest(url=url):
                    page = self.client.get(url)
                    self.assertContains(page, 'data-play-centers-link', count=1)
                    main = page.content.decode().split('<main ', 1)[1].split('</main>', 1)[0]
                    self.assertEqual(main.count(f'href="{guide_path(prefix, "play-centers")}"'), 1)
                    self.assertIn(f'data-play-centers-link href="{guide_path(prefix, "play-centers")}"', main)
                    self.assertIn(label, main)
                    if url == guide_path(prefix) + slug + '/':
                        related = [card['url'] for card in page.context['related_guides']]
                        self.assertEqual(len(related), 3)
                        self.assertNotIn(guide_path(prefix, 'play-centers'), related)

    def test_links_match_editor_choices_without_extra_queries_on_public_cards(self):
        center, district = self.add_center(district='baku'), self.add_center()
        cards = prepare_cards([
            center, district, self.add_center(is_temporary=True), self.add_center(subcategory=None),
            self.add_center(city='ganja', district='ganja', address='Ganja', lat=None, lng=None),
        ], 'az')
        choices = play_venues(Place.objects.filter(pk__in=[card.pk for card in cards]))
        eligible = set(choices.values_list('pk', flat=True))
        self.assertEqual(eligible, {center.pk, district.pk})
        with self.assertNumQueries(0):
            self.assertEqual({card.pk for card in cards if is_baku_play_center(card)}, eligible)

    def test_other_cities_unrelated_categories_and_hidden_places_do_not_trigger_link(self):
        other = self.add_center(city='ganja', district='ganja', address='Ganja', lat=None, lng=None)
        wrong = self.add_center(subcategory=None)
        self.add_center(status=Place.STATUS_DRAFT)
        self.add_center(is_temporary=True)
        for url in ('/secmeler/seher/', place_path_for_language(other, 'az'), place_path_for_language(wrong, 'az')):
            with self.subTest(url=url):
                self.assertNotContains(self.client.get(url), 'data-play-centers-link')

    def test_retired_subcategory_drops_the_link(self):
        place = self.add_center()
        Subcategory.objects.filter(pk=self.play.pk).update(is_active=False)
        for url in ('/secmeler/seher/', place_path_for_language(place, 'az')):
            self.assertNotContains(self.client.get(url), 'data-play-centers-link')

    def test_unpublished_guide_cannot_be_reached_from_public_details_or_collections(self):
        place = self.add_center()
        guide = GuideCollection.objects.get(slug_az='oyun-merkezleri')
        guide.is_published = False
        guide.save()
        for url in ('/secmeler/seher/', place_path_for_language(place, 'az')):
            page = self.client.get(url)
            self.assertNotContains(page, 'data-play-centers-link')
            self.assertNotContains(page, guide_path('', 'play-centers'))
