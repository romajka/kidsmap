"""Bounded map transport keeps every public business reachable without huge HTML."""

from unittest.mock import patch

from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override, trans_real

from catalog.models import Location, Place
from catalog.services import catalog_aggregate_scope, public_map_page
from catalog.services.public_cache import cached
from catalog.testcases.utils import create_ready_place


class PublicMapCopyTests(SimpleTestCase):
    def test_missing_coordinates_use_localized_plural_forms(self):
        cases = (
            ("az", 5, "5 məkan yalnız siyahıda göstərilir: xəritə koordinatları yoxdur."),
            ("en", 1, "1 place remains in the list without map coordinates."),
            ("en", 2, "2 places remain in the list without map coordinates."),
            ("ru", 1, "1 карточка остаётся в списке без координат карты."),
            ("ru", 2, "2 карточки остаются в списке без координат карты."),
            ("ru", 5, "5 карточек остаётся в списке без координат карты."),
            ("ru", 11, "11 карточек остаётся в списке без координат карты."),
            ("ru", 21, "21 карточка остаётся в списке без координат карты."),
        )
        for language, count, expected in cases:
            with self.subTest(language=language, count=count), override(language):
                html = render_to_string(
                    "catalog/includes/list_map_panel.html",
                    {"language": language, "catalog_map_missing_count": count},
                )
                self.assertIn(expected, html)


class PublicMapPagingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        base=create_ready_place(name_az='Paging0',name_ru='Paging0',name_en='Paging0')
        attrs={f.attname:getattr(base,f.attname) for f in Place._meta.concrete_fields if not f.primary_key}
        # Bulk synthetic rows represent the legacy cohort; do not clone the
        # base place's unique public URL reservations onto different records.
        attrs.update(uses_slug_only_urls=False, public_slug_az=None, public_slug_ru=None, public_slug_en=None)
        rows=[]
        for i in range(1,105):
            d=dict(attrs);d.update(name=f'Paging{i}',name_az=f'Paging{i}',name_ru=f'Paging{i}',name_en=f'Paging{i}',slug=f'paging-{i}',slug_az=f'paging-{i}',slug_ru=f'paging-{i}',slug_en=f'paging-{i}')
            rows.append(Place(**d))
        Place.objects.bulk_create(rows)
        cls.ids=[base.pk,*[p.pk for p in rows]]
        cls.private=create_ready_place(name_az='Private paging',status='draft').pk

    def points(self,**params):
        response=self.client.get(reverse('public_map'),params)
        self.assertEqual(response.status_code,200)
        return response.json()

    def test_home_sends_all_pins_together_and_prioritizes_recent_publication(self):
        from datetime import timedelta
        now = timezone.now()
        Place.objects.filter(pk__in=self.ids).update(published_at=now - timedelta(days=1))
        Place.objects.filter(pk=self.ids[0]).update(published_at=now)
        first = self.points(map_order='newest')
        ids = [m['id'] for point in first['points'] for m in point['members']]
        self.assertEqual(len(ids), 105)
        self.assertEqual(ids[0], self.ids[0])
        self.assertFalse(first['has_more'])
        self.assertIsNone(first['next_cursor'])
        all_ids = ids[:]
        page = first
        while page['has_more']:
            page = self.points(map_order='newest', after=page['next_cursor'])
            all_ids.extend(m['id'] for point in page['points'] for m in point['members'])
        self.assertEqual(len(all_ids), 105)
        self.assertEqual(set(all_ids), set(self.ids))

    def test_map_points_use_requested_language_for_translation_notice(self):
        place = create_ready_place(name_az="Yalnız Azərbaycanca")
        cases = (
            ("az", ""),
            ("ru", "Текст на азербайджанском"),
            ("en", "Text in Azerbaijani"),
        )
        for language, label in cases:
            with self.subTest(language=language), override(language):
                result = self.points(q=place.name_az)
                members = [member for point in result["points"] for member in point["members"]]
                self.assertEqual([member["id"] for member in members], [place.pk])
                self.assertEqual(members[0]["content_language"], "az")
                self.assertEqual(members[0]["translation_fallback"], bool(label))
                self.assertEqual(members[0]["translation_label"], label)

    def test_bounded_page_and_cursor_reach_all_public_businesses_once(self):
        first=self.points()
        ids=[m['id'] for p in first['points'] for m in p['members']]
        self.assertEqual(len(ids),100)
        self.assertEqual(first['count'],105)
        self.assertTrue(first['has_more'])
        second=self.points(after=first['next_cursor'])
        tail=[m['id'] for p in second['points'] for m in p['members']]
        self.assertEqual(len(tail),5)
        self.assertFalse(second['has_more'])
        self.assertIsNone(second['next_cursor'])
        self.assertEqual(len(set(ids+tail)),105)
        self.assertEqual(set(ids),set(self.ids[:100]))
        self.assertEqual(set(tail),set(self.ids[100:]))
        self.assertNotIn(self.private,ids+tail)

    def test_home_newest_window_starts_with_recent_records_and_reaches_every_record_once(self):
        first = self.points(map_order='newest')
        ids = [m['id'] for p in first['points'] for m in p['members']]
        expected = sorted(self.ids, reverse=True)
        self.assertEqual(ids, expected)
        self.assertNotIn(self.private, ids)
        second = first
        tail = []
        while second['has_more']:
            second = self.points(map_order='newest', after=second['next_cursor'])
            tail.extend(m['id'] for p in second['points'] for m in p['members'])
        self.assertEqual(tail, [])
        self.assertEqual(ids + tail, expected)
        self.assertFalse(second['has_more'])
        self.assertIsNone(second['next_cursor'])

    def test_home_newest_order_survives_filters_and_initial_html(self):
        data = self.points(map_order='newest', q='Paging10')
        ids = [m['id'] for p in data['points'] for m in p['members']]
        self.assertEqual(ids, sorted(ids, reverse=True))
        self.assertIn(self.ids[-1], ids)
        Place.objects.exclude(pk__in=ids).update(status=Place.STATUS_DRAFT)
        response = self.client.get('/en/')
        self.assertEqual(response.status_code, 200)
        points = response.context['map_places']
        initial_ids = [m['id'] for p in points for m in p['members']]
        self.assertEqual(initial_ids, ids)
        self.assertFalse(response.context['home_map_page']['has_more'])
        self.assertContains(response, 'name="map_order" value="newest"')

    def test_home_icon_transport_preserves_points_and_page_metadata(self):
        compact = self.points(map_order='newest', compact='1', q='Paging10')
        packed = self.points(map_order='newest', compact='icons', q='Paging10')
        icons = packed.pop('icons')
        self.assertTrue(icons)
        for point in packed['points']:
            for row in (point, *point.get('members', [])):
                if isinstance(row.get('category_icon_svg'), int):
                    row['category_icon_svg'] = icons[row['category_icon_svg']]
        self.assertEqual(packed, compact)

    def test_compact_point_count_reads_copy_from_the_requested_language_catalog(self):
        english = trans_real.translation("en")
        original_ngettext = english.ngettext

        def translate(singular, plural, number):
            if singular == "catalog map response\x04%(total)s точка на карте":
                return "%(total)s translated map points"
            return original_ngettext(singular, plural, number)

        with override("az"), patch.object(english, "ngettext", side_effect=translate):
            payload = self.points(lang="en", compact="1", q="Paging104")
        self.assertEqual(len(payload["points"]), 1)
        self.assertEqual(payload["points_label"], "1 translated map points")

    def test_compact_point_count_keeps_existing_localized_copy(self):
        cases = (
            ("az", "", 100, "100 xəritə nöqtəsi"),
            ("az", "Paging104", 1, "1 xəritə nöqtəsi"),
            ("en", "", 100, "100 map points"),
            ("en", "Paging104", 1, "1 map points"),
            ("en", "No results for compact map count", 0, "0 map points"),
            ("ru", "", 100, "100 точек на карте"),
            ("ru", "Paging104", 1, "1 точка на карте"),
            ("ru", "Paging10", 6, "6 точек на карте"),
            ("ru", "No results for compact map count", 0, "0 точек на карте"),
        )
        for language, query, count, expected in cases:
            with self.subTest(language=language, count=count):
                page = self.points(lang=language, q=query, compact="icons")
                self.assertEqual(len(page["points"]), count)
                self.assertEqual(page["points_label"], expected)

    def test_initial_html_is_bounded_and_counts_do_not_call_unloaded_places_missing(self):
        for url in ['/en/','/en/catalog/']:
            with self.subTest(url=url):
                response=self.client.get(url)
                self.assertEqual(response.status_code,200)
                context=response.context
                self.assertLess(len(response.content),1_000_000)
                if url=='/en/':
                    self.assertEqual(context['map_business_count'],105)
                    self.assertEqual(context['map_places'],[])
                    self.assertContains(response,'data-home-map-deferred')
                    self.assertNotContains(response,'id="home-map-data"')
                    self.assertContains(response,'name="map_order" value="newest"')
                else:
                    self.assertEqual(sum(len(p['members']) for p in self.points()['points']),100)
                    self.assertEqual(context['results_total'],105)
                    self.assertEqual(context['catalog_map_places_count'],105)
                    self.assertEqual(context['catalog_map_missing_count'],0)
                self.assertContains(response,'data-map-pagination')

    def test_bbox_uses_confirmed_venue_coordinates_not_stale_place_coordinates(self):
        venue=Location.objects.create(address='Shared exact venue',lat=41,lng=50,confirmed_at=timezone.now())
        Place.objects.filter(pk__in=self.ids[:2]).update(confirmed_location=venue,venue_confirmed_at=timezone.now(),lat=20,lng=30)
        data=self.points(south='40.9',west='49.9',north='41.1',east='50.1')
        self.assertEqual(data['count'],2)
        self.assertEqual(len(data['points']),1)
        self.assertEqual(data['points'][0]['key'],f'venue:{venue.pk}')
        self.assertEqual({m['id'] for m in data['points'][0]['members']},set(self.ids[:2]))
        Location.objects.filter(pk=venue.pk).update(lat=None,lng=None)
        self.assertEqual(self.points(south='40.9',west='49.9',north='41.1',east='50.1')['count'],0)

    def test_filtered_catalog_reuses_cold_map_scope_and_counts_fresh_on_cache_hit(self):
        now = timezone.now()
        venue = Location.objects.create(address="Address-only venue", confirmed_at=now)
        Place.objects.filter(pk=self.ids[100]).update(confirmed_location=venue, venue_confirmed_at=now)
        Place.objects.filter(pk=self.ids[104]).update(lat=0.0002, lng=-0.0002)
        path = "/en/catalog/"
        query = {"q": "Paging10"}
        with patch.object(public_map_page, "coordinate_queryset", wraps=public_map_page.coordinate_queryset) as pins:
            cold = self.client.get(path, query)
        self.assertEqual(cold.status_code, 200)
        self.assertEqual(cold.context["page_obj"].paginator.count, 6)
        self.assertEqual(cold.context["catalog_map_places_count"], 4)
        self.assertEqual(cold.context["catalog_map_missing_count"], 2)
        pins.assert_not_called()

        Place.objects.filter(pk=self.ids[101]).update(status=Place.STATUS_DRAFT)

        def cached_pin_count(name, parts, build):
            if name == "catalog_map_count":
                return 4
            return cached(name, parts, build)

        with patch("catalog.controllers.place_controller.cached", side_effect=cached_pin_count):
            warm = self.client.get(path, query)
        self.assertEqual(warm.status_code, 200)
        self.assertEqual(warm.context["page_obj"].paginator.count, 5)
        self.assertEqual(warm.context["catalog_map_places_count"], 4)

    def test_deferred_home_counts_public_places_and_pins_from_one_membership(self):
        now = timezone.now()
        mapped = Location.objects.create(address="Confirmed coordinates", lat=41, lng=50, confirmed_at=now)
        address_only = Location.objects.create(address="Address without coordinates", confirmed_at=now)
        Place.objects.filter(pk=self.ids[0]).update(
            confirmed_location=mapped, venue_confirmed_at=now, lat=None, lng=None,
        )
        Place.objects.filter(pk=self.ids[1]).update(confirmed_location=address_only, venue_confirmed_at=now)
        Place.objects.filter(pk=self.ids[2]).update(lat=0.0002, lng=-0.0002)

        for cap in (2000, 100):
            with self.subTest(cap=cap), patch.object(catalog_aggregate_scope, "_MAX_IDS", cap):
                with patch.object(
                    catalog_aggregate_scope, "_public_ids", wraps=catalog_aggregate_scope._public_ids,
                ) as read_ids:
                    response = self.client.get("/en/?utm_source=map-test")
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["home_map_deferred"])
                self.assertEqual(response.context["map_business_count"], 103)
                self.assertEqual(response.context["home_categories"][0]["count"], 105)
                read_ids.assert_not_called()

    def test_cold_home_reuses_visibility_for_ranking_and_rechecks_the_selected_cards(self):
        from django.db import connection

        # A missing pin does not disqualify a public venue from recommendations.
        Place.objects.filter(pk=self.private).update(is_home_recommended=True, likes_count=500)
        Place.objects.filter(pk=self.ids[0]).update(is_temporary=True, is_home_recommended=True)
        Place.objects.filter(pk=self.ids[1]).update(lat=None, lng=None, likes_count=300)
        Place.objects.filter(pk=self.ids[2]).update(likes_count=200)
        queries = []
        scans = []

        def capture(execute, sql, params, many, context):
            if '"catalog_placescheduleday"' in sql:
                if "km_map_pin_count" in sql:
                    scans.append(sql)
                elif '"home_recommended_order"' in sql:
                    queries.append(sql)
            return execute(sql, params, many, context)

        for editorial in (False, True):
            Place.objects.filter(pk=self.ids[1]).update(is_home_recommended=editorial)
            scans.clear()
            queries.clear()
            with self.subTest(editorial=editorial), connection.execute_wrapper(capture):
                response = self.client.get("/ru/?utm_source=rank")
                self.assertTrue(response.context["home_map_deferred"])
                featured = [place.pk for place in response.context["popular_places"]]
                if editorial:
                    self.assertEqual(featured, [self.ids[1]])
                else:
                    self.assertEqual(featured[:2], self.ids[1:3])
                self.assertEqual(len(scans), 1)
                self.assertIn('"is_home_recommended"', scans[0])
                self.assertEqual(len(queries), 1)
                # One fresh public check on the selected IDs, no second visibility
                # subquery to find out whether editorial recommendations exist.
                self.assertEqual(queries[0].count('FROM "catalog_placescheduleday"'), 1)
                self.assertIn('LIMIT 4', queries[0])

    def test_cold_home_uses_the_whole_catalog_for_editorial_order_and_rail_limit(self):
        from catalog.models import SiteSettings

        SiteSettings.objects.filter(pk=SiteSettings.get_solo().pk).update(home_recommendations_limit=6)
        chosen = self.ids[:8]
        Place.objects.filter(pk__in=chosen).update(
            updated_at=timezone.now(), is_home_recommended=True, home_recommended_order=2,
        )
        Place.objects.filter(pk=chosen[0]).update(home_recommended_order=1)
        expected = [chosen[0], *reversed(chosen[-5:])]
        for cap in (3, 100, 2000):
            with self.subTest(cap=cap), patch.object(catalog_aggregate_scope, "_MAX_IDS", cap):
                with patch.object(
                    public_map_page, "coordinate_queryset", wraps=public_map_page.coordinate_queryset,
                ) as pins:
                    response = self.client.get("/en/")
                pins.assert_not_called()
                self.assertTrue(response.context["home_map_deferred"])
                self.assertEqual(response.context["map_business_count"], len(self.ids))
                self.assertEqual([p.pk for p in response.context["home_rail_places"]], expected)
                self.assertEqual([p.pk for p in response.context["popular_places"]], expected[:4])

    def test_deferred_home_all_temporary_has_no_recommendations(self):
        Place.objects.filter(pk__in=self.ids).update(is_temporary=True, is_home_recommended=True)
        response = self.client.get("/en/")
        self.assertTrue(response.context["home_map_deferred"])
        self.assertEqual(response.context["home_rail_places"], [])
        self.assertEqual(response.context["popular_places"], [])

    def test_deferred_home_drops_a_place_unpublished_between_ranking_and_rendering(self):
        from catalog.repositories.django_repositories import DjangoPlaceRepository

        removed = self.ids[0]
        Place.objects.filter(pk__in=self.ids[:2]).update(is_home_recommended=True)
        select = DjangoPlaceRepository.top_popular

        def unpublish(repository, *args, **kwargs):
            Place.objects.filter(pk=removed).update(is_active=False)
            return select(repository, *args, **kwargs)

        with patch.object(DjangoPlaceRepository, "top_popular", unpublish):
            response = self.client.get("/en/")
        self.assertTrue(response.context["home_map_deferred"])
        for key in ("popular_places", "home_rail_places"):
            self.assertEqual([place.pk for place in response.context[key]], [self.ids[1]])

    def test_pagination_preserves_same_shared_point_key_across_member_pages(self):
        venue=Location.objects.create(address='Large shared venue',lat=41,lng=50,confirmed_at=timezone.now())
        Place.objects.filter(pk__in=self.ids).update(confirmed_location=venue,venue_confirmed_at=timezone.now())
        first=self.points();self.assertEqual(len(first['points']),1)
        self.assertEqual(len(first['points'][0]['members']),100)
        second=self.points(after=first['next_cursor'])
        self.assertEqual(first['points'][0]['key'],second['points'][0]['key'])
        self.assertEqual(len(second['points'][0]['members']),5)

    def test_invalid_cursor_or_incomplete_nonfinite_out_of_range_bounds_are_rejected(self):
        for params in [{'after':'-1'},{'after':'x'},{'after':'999999999999999999999999'}, {'south':'40'}, {'south':'nan','west':'0','north':'50','east':'1'}, {'south':'91','west':'0','north':'92','east':'1'}, {'south':'50','west':'0','north':'40','east':'1'}]:
            with self.subTest(params=params):
                self.assertEqual(self.client.get(reverse('public_map'),params).status_code,400)

    def test_antimeridian_and_exact_search_have_no_private_or_contact_leak(self):
        Place.objects.filter(pk=self.ids[0]).update(lng=179)
        Place.objects.filter(pk=self.ids[1]).update(lng=-179)
        data=self.points(south='-80',north='80',west='170',east='-170')
        self.assertEqual({m['id'] for p in data['points'] for m in p['members']},set(self.ids[:2]))
        data=self.points(q='Paging104')
        self.assertEqual([m['id'] for p in data['points'] for m in p['members']],[self.ids[-1]])
        import json
        self.assertNotIn('+994501112233',json.dumps(data))

    def test_optimized_junk_predicate_matches_shared_python_rule(self):
        from catalog.services.content_quality import (PLACE_JUNK_FIELDS,TEST_CONTENT_TOKENS,TEST_TOKEN_SEPARATORS,contains_test_content,_normalized_junk_expression,place_junk_q)
        rows=[];expected=set()
        # Every affected field, every junk token, punctuation, case and near words.
        for field in PLACE_JUNK_FIELDS:
            for token in TEST_CONTENT_TOKENS:
                for text in [token,token.upper(),*[f'word{s}{token}{s}word' for s in TEST_TOKEN_SEPARATORS],f'pre{token}post',f'{token} suffix',f'prefix {token}',f'{token}\n',f'{token}\t',f'prefix\t{token}\tsuffix',f'prefix\u00a0{token}\u00a0suffix']:
                    place=Place(**{f:'' for f in PLACE_JUNK_FIELDS},category_id='EDU',slug=f'junk-candidate-{len(rows)}')
                    setattr(place,field,text);rows.append((place,contains_test_content(text)))
        Place.objects.bulk_create([p for p,_ in rows],batch_size=100)
        ids=[p.pk for p,_ in rows];expected={p.pk for p,match in rows if match}
        from django.db import connection
        from django.db.models import Q
        base=Place.objects.filter(pk__in=ids).alias(**{f'km_junk_{field}':_normalized_junk_expression(field) for field in PLACE_JUNK_FIELDS})
        legacy=Q()
        for field in PLACE_JUNK_FIELDS:
            for token in TEST_CONTENT_TOKENS:legacy|=Q(**{f'km_junk_{field}__contains':f' {token} '})
        actual=set(base.filter(place_junk_q()).values_list('pk',flat=True))
        self.assertEqual(actual,set(base.filter(legacy).values_list('pk',flat=True)))
        # SQLite's native LOWER keeps non-ASCII case unchanged. Preserve that
        # pre-existing DB rule; PostgreSQL also agrees with the Python check.
        if connection.vendor=='postgresql':self.assertEqual(actual,expected)

    def test_public_visibility_query_stays_within_expression_size_budget(self):
        from catalog.services.content_quality import public_place_queryset
        sql,params=public_place_queryset(Place.objects.all()).query.sql_with_params()
        query_bytes=len(sql.encode())+sum(len(str(value).encode()) for value in params)
        self.assertLess(query_bytes,25_000,'Public visibility checks must not expand to hundreds of repeated text transforms')

    def test_catalog_loads_filtered_map_separately_in_the_requested_language(self):
        for lang, prefix in (("az", "/"), ("ru", "/ru/"), ("en", "/en/")):
            with self.subTest(lang=lang):
                params = {"q": "Paging10"}
                listing = self.client.get(prefix + "catalog/", params)
                self.assertNotContains(listing, 'id="catalog-map-data"')
                actual = self.client.get("/api/catalog/map/", {**params, "lang": lang})
                self.assertEqual(actual.status_code, 200)
                self.assertEqual(actual.headers["Cache-Control"], "public, max-age=300")
                self.assertEqual(actual.headers["Content-Language"], lang)
                members = [m for point in actual.json()["points"] for m in point["members"]]
                self.assertEqual({m["id"] for m in members}, {p.pk for p in listing.context["places"]})
                self.assertNotIn(self.private, [m["id"] for m in members])
                self.assertTrue(all(m["url"].startswith(prefix + "place/") for m in members))
