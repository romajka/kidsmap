from datetime import timedelta

from django.template.loader import render_to_string
from django.test import TestCase
from django.utils import timezone

from catalog.models import Place, PricingPlan
from catalog.services.public_presentation import prepare_cards
from catalog.testcases.utils import create_quality_place


class PlayCenterComparisonTests(TestCase):
    def compare(self, *places, language='az'):
        from catalog.services.play_center_comparison import comparison_context

        cards = prepare_cards(places, language)
        with self.assertNumQueries(0):
            context = comparison_context(cards, language)
        return context, render_to_string('pages/includes/play_center_comparison.html', context)

    def test_ages_preserve_order_boundaries_and_unknowns_without_javascript(self):
        child = create_quality_place(age_from=3, age_to=6, age_varies_by_program=True)
        older = create_quality_place(age_from=7, age_to=None, age_open_ended=True)
        unknown = create_quality_place(age_from=None, age_to=None, price_from=None, price_to=None)
        infant = create_quality_place(age_from=0, age_to=0)
        data, html = self.compare(older, child, unknown, infant)
        rows = data['play_rows']
        self.assertEqual([row['id'] for row in rows], [older.pk, child.pk, unknown.pk, infant.pk])
        self.assertEqual([row['bands'] for row in rows], ['7', '1 4', '', ''])
        self.assertEqual(rows[0]['age'], '7+')
        self.assertTrue(rows[1]['age_hint'])
        self.assertIn(rows[1]['age_hint'], html)
        self.assertEqual(rows[2]['price_kind'], 'on_request')
        self.assertIn('Yaş göstərilməyib', html)
        self.assertIn('<table', html)
        self.assertEqual(html.count('scope="row"'), 4)
        self.assertNotIn('hidden', html.split('<tbody>')[1].split('</tbody>')[0].replace('aria-hidden', ''))

    def test_verified_visit_examples_only_use_their_own_terms(self):
        place = create_quality_place()
        PricingPlan.objects.create(place=place, product_type='visit', price=9, title_en='Labyrinth',
            quantity=2, quantity_unit='hour', day_type='weekday',
            source_url='https://example.test/admission', verified_at=timezone.now())
        PricingPlan.objects.create(place=place, product_type='visit', price=1, quantity=15, quantity_unit='minute',
            valid_until=timezone.localdate() - timedelta(days=1))
        data, html = self.compare(place, language='en')
        row, = data['play_examples']
        self.assertIn('Labyrinth', row['terms'])
        self.assertIn('2 hours', row['terms'])
        self.assertIn('9 ₼', html)
        self.assertNotIn('example.test/admission', html)
        PricingPlan.objects.create(place=place, product_type='visit', price=12, quantity=4, quantity_unit='hour')
        data, html = self.compare(place, language='en')
        self.assertFalse(data['play_examples'])
        self.assertNotIn('Labyrinth', html)
        self.assertFalse(data['play_rows'][0]['terms'])

    def test_no_unverified_or_misleading_terms_and_no_claim_of_free_visit(self):
        place = create_quality_place()
        PricingPlan.objects.create(place=place, product_type='visit', price=8,
                                   quantity=3, quantity_unit='hour', title_ru='Без проверки')
        free_entry = create_quality_place(price_mode=Place.PRICE_MODE_FREE_ENTRY, price_from=2, price_to=10)
        custom = create_quality_place(custom_price_badge_ru='<script>Спросите</script>')
        data, html = self.compare(place, free_entry, custom, language='ru')
        self.assertFalse(data['play_examples'])
        self.assertNotIn('Без проверки', html)
        self.assertIn('2–10 ₼', html)
        self.assertTrue(data['play_rows'][1]['admission'])
        self.assertIn(data['play_rows'][1]['admission'], html)
        self.assertIn('&lt;script&gt;', html)
        self.assertNotIn('<script>', html)

    def test_venue_link_district_and_admission_conditions_follow_public_locale_and_verification(self):
        place = create_quality_place(district='baku_nasimi', lat=None, lng=None)
        plan = PricingPlan.objects.create(
            place=place, product_type='admission', price=7, audience_type='child',
            source_url='https://example.test/tickets', verified_at=timezone.now(),
            conditions_az='Böyüklə giriş', conditions_ru='Вход со взрослым',
        )
        data, html = self.compare(place, language='ru')
        row, = data['play_examples']
        self.assertIn(f'href="{row["url"]}"', html)
        self.assertIn('Баку, Насиминский район', html)
        self.assertIn('Вход со взрослым', row['terms'])
        self.assertNotIn('Böyüklə giriş', html)
        plan.verified_at = timezone.now() + timedelta(days=1)
        plan.save(update_fields=['verified_at'])
        data, html = self.compare(place, language='ru')
        self.assertFalse(data['play_examples'])
        self.assertNotIn('Вход со взрослым', html)

    def test_empty_comparison_omits_table_and_controls(self):
        data, html = self.compare()
        self.assertFalse(data['play_rows'])
        self.assertFalse(data['play_examples'])
        self.assertFalse(html.strip())

    def test_single_sourced_undated_visit_is_attributed_only_in_faq(self):
        place = create_quality_place()
        plan = PricingPlan.objects.create(
            place=place, product_type='visit', price=8, title_ru='Лабиринт — будни, до 3 часов',
            day_type='weekday', audience_type='child', age_to=10, quantity=3, quantity_unit='hour',
            source_url='https://example.test/price-list',
        )
        data, table = self.compare(place, language='ru')
        self.assertNotIn('Лабиринт', table)
        self.assertFalse(data['play_rows'][0]['terms'])
        example, = data['play_examples']
        self.assertIn('По данным карточки', example['terms'])
        self.assertIn('Лабиринт — будни, до 3 часов', example['terms'])
        self.assertIn('10', example['terms'])
        self.assertIn('8 ₼', example['price'])
        self.assertNotIn('example.test', example['terms'])
        self.assertFalse(self.compare(place, language='az')[0]['play_examples'])
        plan.source_url = ''
        plan.save()
        self.assertFalse(self.compare(place, language='ru')[0]['play_examples'])
