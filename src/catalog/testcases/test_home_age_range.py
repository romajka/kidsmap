"""Homepage controls keep the existing public range-filter contract."""
from types import SimpleNamespace
from html.parser import HTMLParser
from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase
from django.utils import timezone
from django.utils.translation import override
from catalog.controllers.home_controller import HomeController
from catalog.testcases.utils import create_ready_place


class HomeAgeRangeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        create_ready_place(age_from=6, age_to=12, last_verified_at=timezone.now())

    def context(self, params):
        request = RequestFactory().get('/ru/', params)
        request.user = AnonymousUser()
        request.session = {}
        request.LANGUAGE_CODE = 'ru'
        request.resolver_match = SimpleNamespace(url_name='home')
        with override('ru'):
            return request, HomeController.build_default().build_context(request=request, google_maps_api_key='')

    def test_range_values_reuse_existing_zero_legacy_and_reversal_contract(self):
        for params, expected in [({'age': '6'}, ('6', '6')), ({'age_from': '0'}, ('0', '')),
                                 ({'age_from': '12', 'age_to': '6'}, ('6', '12'))]:
            with self.subTest(params=params):
                _, context = self.context(params)
                self.assertEqual((context['home_age_from'], context['home_age_to']), expected)

    def test_range_form_has_native_named_bounds_and_no_exact_age_chips(self):
        request, context = self.context({'age_from': '6', 'age_to': '12'})
        with override('ru'):
            html = render_to_string('pages/home.html', context, request=request)
        self.assertIn('name="age_from" type="number"', html)
        self.assertIn('name="age_to" type="number"', html)
        class Controls(HTMLParser):
            chips = 0
            def handle_starttag(self, tag, attrs):
                if 'data-home-age-chip' in dict(attrs):
                    self.chips += 1
        parser = Controls()
        parser.feed(html)
        self.assertEqual(parser.chips, 0)
        self.assertEqual(html.count('id="home-hero-search-input"'), 1)
        self.assertIn('aria-controls="home-map-extra-filters"', html)
        self.assertIn('id="home-map-extra-filters" hidden', html)

    def test_map_search_is_one_form_inside_explorer_without_duplicate_controls(self):
        request, context = self.context({})
        with override('ru'):
            html = render_to_string('pages/home.html', context, request=request)
        class Structure(HTMLParser):
            def __init__(self):
                super().__init__()
                self.in_map = False
                self.in_footer = False
                self.forms = []
                self.counts = {}
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'footer':
                    self.in_footer = True
                if tag == 'section' and attrs.get('id') == 'home-map-section':
                    self.in_map = True
                if 'data-home-map-filter-form' in attrs:
                    self.forms.append(self.in_map)
                # Footer shortcuts are separate native forms, not duplicate
                # controls in the homepage search/map interface.
                if not self.in_footer and tag in ('input', 'select') and attrs.get('name') in ('q', 'district', 'category', 'age_from', 'age_to'):
                    name = attrs['name']
                    self.counts[name] = self.counts.get(name, 0) + 1
            def handle_endtag(self, tag):
                if tag == 'footer':
                    self.in_footer = False
                if tag == 'section':
                    self.in_map = False
        parser = Structure()
        parser.feed(html)
        self.assertEqual(parser.forms, [True])
        self.assertLess(html.index("data-home-map-filter-form"), html.index('class="home-explorer-workspace"'))
        self.assertEqual(html.count('data-home-map-query'), 1)
        self.assertEqual(html.count('data-home-map-categories'), 1)
        self.assertEqual(parser.counts, dict.fromkeys(('q', 'district', 'category', 'age_from', 'age_to'), 1))
        self.assertNotIn('id="home-map-toolbar-category"', html)
        self.assertNotIn('data-home-map-filter-from', html)
