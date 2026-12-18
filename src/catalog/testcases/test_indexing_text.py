import json
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from catalog.models import Place
from catalog.templatetags.place_detail_extras import place_description_parts
from catalog.testcases.utils import create_quality_place


class DescriptionTests(SimpleTestCase):
    def test_complete_intro_is_not_repeated_and_body_keeps_formatting(self):
        first = "В этой студии   ребёнок учится работать с глиной и лепить фигурки."
        rest = "На занятиях помогают педагоги. " * 6 + "\n\n" + "Потребуются фартук и сменная обувь. " * 8
        parts = place_description_parts(first + "\n" + rest)
        self.assertEqual(parts, {"intro": " ".join(first.split()), "body": rest.strip()})

    def test_short_text_and_partial_excerpt_do_not_lose_information(self):
        self.assertEqual(place_description_parts("Qısa."), {"intro": "Qısa.", "body": ""})
        full = ("very long sentence " * 19).strip()
        self.assertEqual(place_description_parts(full)["body"], full)

    def test_review_finds_copies_similar_sessions_and_wrong_script(self):
        from catalog.services.indexing_text import review_texts

        story = " ".join(f"word{i}" for i in range(35))
        rows = [('/a', 'az', 'İdman klubu!'), ('/b', 'en', 'idman KLUBU'),
                ('/c', 'ru', story), ('/d', 'ru', story + ' extra'),
                ('/e', 'az', 'Детский театр в центре города'), ('/f', 'ru', '')]
        result = review_texts(rows)
        self.assertEqual(result['copies'], [['/a', '/b']])
        self.assertEqual(result['similar'], [['/c', '/d']])
        self.assertEqual(result['script'], ['/c', '/d', '/e'])
        self.assertEqual(result['missing'], ['/f'])


class IndexingTextCommandTests(TestCase):
    def test_read_only_report_covers_only_public_translations_and_omits_raw_text(self):
        values = dict(description_az='Bakı şəhərində oyun meydançası və istirahət mərkəzi.',
                      description_en='Bakı şəhərində oyun meydançası və istirahət mərkəzi.',
                      name_en='Example', description_ru='')
        venue = create_quality_place(**values)
        create_quality_place(status=Place.STATUS_DRAFT, **values)
        before = list(Place.objects.order_by('pk').values())
        out = StringIO()
        call_command('review_indexing_text', stdout=out)
        self.assertEqual(before, list(Place.objects.order_by('pk').values()))
        self.assertNotIn('meydançası', out.getvalue())
        result = json.loads(out.getvalue())
        self.assertEqual(result['counts'], {'az': 1, 'en': 1})
        self.assertEqual(len(result['copies']), 1)
        self.assertIn(venue.get_absolute_url(), result['copies'][0])

    def test_photo_credit_does_not_hide_a_duplicate(self):
        text = 'Uşaqlar üçün gil emalatxanası və yaradıcılıq dərsləri. ' * 3
        create_quality_place(name='Studio ABC', description_az=text + '\nFoto: A')
        create_quality_place(name='Studio DEF', description_az=text + '\nFoto: B')
        out = StringIO()
        call_command('review_indexing_text', stdout=out)
        self.assertEqual(len(json.loads(out.getvalue())['copies']), 1)
