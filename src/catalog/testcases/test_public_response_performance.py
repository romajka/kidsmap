"""Performance contracts for initial public page rendering."""
import json
import re
from datetime import time, timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.messages import SUCCESS, WARNING
from django.contrib.messages.storage.cookie import CookieStorage
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.db import connection
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override

from catalog.models import (
    Event, Place, PlaceLike, PlaceReview, PlaceScheduleDay, PlaceScheduleInterval, SiteSettings, Specialist,
)
from catalog.repositories.django_repositories import DjangoPlaceRepository
from catalog.services.place_schedule import serialize_place_schedule
from catalog.services.public_presentation import prepare_cards
from catalog.testcases.utils import create_ready_place


SHARED_FILTER_STYLES = "/static/css/components/km_controls.css"
NATIVE_FIELD_STYLES = "/static/css/components/km_native_fields.css"
RANGE_FILTER_STYLES = "/static/css/components/km_controls_ranges_bundle.css"
CATALOG_FILTER_STYLES = "/static/css/components/km_controls_catalog_bundle.css"
FILLED_CATALOG_STYLES = "/static/css/pages/catalog_filled.css"
EVENT_BADGE_STYLES = "/static/css/components/temporary_event_badge.css"
CATALOG_EVENT_BADGE_STYLES = "/static/css/pages/catalog_event_badges.css"


class PublicResponsePerformanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.cfg = SiteSettings.get_solo()
        cls.place = create_ready_place(name_ru="Детский парк", name_az="Uşaq parkı")

    def test_settings_are_read_once_per_public_page_and_refreshed_next_request(self):
        for url in ("/ru/", "/ru/catalog/"):
            with self.subTest(url=url), CaptureQueriesContext(connection) as queries:
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                selects = [q for q in queries if 'FROM "catalog_sitesettings"' in q["sql"]]
                self.assertEqual(len(selects), 1)
        SiteSettings.objects.filter(pk=self.cfg.pk).update(home_title_ru="Новая главная")
        self.assertContains(self.client.get("/ru/"), "Новая главная")

    def test_guest_pages_skip_the_favorites_query_and_keep_account_favorites(self):
        parent = get_user_model().objects.create_user(username="synthetic-favorites-reader")
        PlaceLike.objects.create(place=self.place, user=parent)
        pages = (
            ("/ru/", lambda context: context["popular_places"][0]),
            ("/ru/catalog/", lambda context: context["places"][0]),
            (self.place.get_absolute_url(), lambda context: context["place"]),
        )
        for url, place_from in pages:
            with self.subTest(url=url, authenticated=False):
                with CaptureQueriesContext(connection) as queries:
                    response = self.client.get(url, follow=True)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(place_from(response.context).is_liked)
                self.assertFalse(any('FROM "catalog_placelike"' in query["sql"] for query in queries))

        self.client.force_login(parent)
        for url, place_from in pages:
            with self.subTest(url=url, authenticated=True):
                response = self.client.get(url, follow=True)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(place_from(response.context).is_liked)

    def test_catalog_renders_only_the_result_count_used_by_the_interface(self):
        for language, prefix in (("az", ""), ("ru", "/ru"), ("en", "/en")):
            with self.subTest(language=language):
                response = self.client.get(f"{prefix}/catalog/")
                self.assertContains(response, 'class="results-count-text"', count=1)
                self.assertNotContains(response, 'class="catalog-hero-stats"')

    def test_filtered_catalog_shares_sign_in_notice_for_guest_favorites(self):
        create_ready_place(name_ru="Детский парк 2", name_az="İkinci uşaq parkı")
        response = self.client.get("/ru/catalog/", {"q": "Детский парк"})
        self.assertContains(response, "data-auth-required-trigger", count=2)
        self.assertContains(response, '<section class="grid" data-auth-required-message=')
        self.assertContains(response, "data-auth-required-message=", count=1)
        self.assertContains(response, "data-auth-required-url=", count=1)

    def test_server_feedback_styles_load_with_the_message(self):
        path = reverse("place_list")
        stylesheet = '/static/css/components/flash_messages.css'
        self.assertNotContains(self.client.get(path), stylesheet)
        storage = CookieStorage(RequestFactory().get(path))
        storage.add(WARNING, "Synthetic feedback")
        cookie_response = HttpResponse()
        storage.update(cookie_response)
        self.client.cookies.update(cookie_response.cookies)
        response = self.client.get(path)
        self.assertContains(response, stylesheet, count=1)
        self.assertContains(response, "Synthetic feedback", count=1)
        self.assertContains(response, "flash-message flash-warning")
        self.assertContains(
            response,
            '<template data-catalog-empty-styles>'
            '<link rel="stylesheet" href="/static/css/components/mappy.css" /></template>',
            count=1,
        )
        self.assertContains(response, "/static/css/components/mappy.css", count=1)
        self.assertNotContains(self.client.get(path), stylesheet)

    def test_pending_owner_confirmation_uses_mappy_only_in_the_owner_workspace(self):
        catalog_path = reverse("place_list")
        storage = CookieStorage(RequestFactory().get(catalog_path))
        storage.add(SUCCESS, "Sent for review", extra_tags="mappy-submitted")
        cookie_response = HttpResponse()
        storage.update(cookie_response)

        self.client.cookies.update(cookie_response.cookies)
        catalog = self.client.get(catalog_path)
        self.assertContains(catalog, "Sent for review", count=1)
        self.assertContains(catalog, 'class="flash-message flash-success"')
        self.assertNotContains(catalog, "mappy-submission")
        self.assertContains(catalog, "data-catalog-empty-styles", count=1)

        self.client.force_login(get_user_model().objects.create_user(username="moderation-message-owner"))
        self.client.cookies.update(cookie_response.cookies)
        dashboard = self.client.get(reverse("owner_places_dashboard"))
        self.assertContains(dashboard, "/static/css/components/mappy.css", count=1)
        self.assertContains(dashboard, "flash-success mappy-submission")
        self.assertContains(dashboard, "Sent for review", count=1)
        self.assertContains(dashboard, 'href="#owner-places-list"')
        self.assertContains(dashboard, 'id="owner-places-list"')

    def test_favorite_feedback_uses_the_request_language(self):
        self.client.force_login(get_user_model().objects.create_user(username="synthetic-favorite-owner"))
        expected = {
            "az": ("Seçilmişlərə əlavə edildi", "Seçilmişlərdən silindi"),
            "ru": ("Добавлено в избранное", "Удалено из избранного"),
            "en": ("Added to favorites", "Removed from favorites"),
        }
        for language, messages in expected.items():
            with self.subTest(language=language), override(language):
                path = reverse("toggle_place_like", args=[self.place.pk])
                for liked, message in zip((True, False), messages, strict=True):
                    response = self.client.post(path, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()["liked"], liked)
                    self.assertEqual(response.json()["message"], message)

    def test_catalog_renders_the_localized_open_price_pattern(self):
        for language, pattern in (
            ("az", "Qiymət: {price}-dən"),
            ("ru", "от {price}"),
            ("en", "from {price}"),
        ):
            with self.subTest(language=language), override(language):
                response = self.client.get(reverse("place_list"))
                self.assertContains(response, f'data-open-price-caption="{pattern}"', count=1)

    def test_catalog_and_place_use_the_same_shared_stylesheet(self):
        shared = "/static/css/public_base.css"
        for name, url, page_styles in (
            ("catalog", reverse("place_list"), None),
            ("newest", reverse("place_new"), '/static/css/pages/catalog_newest_site.css'),
            ("place", self.place.get_absolute_url(), '/static/css/pages/detail.css'),
        ):
            with self.subTest(page=name):
                response = self.client.get(url, follow=True)
                self.assertContains(response, shared, count=1)
                self.assertNotContains(response, "/static/css/core.css")
                self.assertNotContains(response, "/static/css/site.css")
                if page_styles:
                    self.assertContains(response, page_styles, count=1)
                    shared_position = response.content.index(shared.encode())
                    self.assertLess(shared_position, response.content.index(page_styles.encode()))
                self.assertNotContains(response, '/static/css/site_page_styles.css')
                self.assertNotContains(response, '/static/css/site_form_styles.css')

    def test_public_page_styles_load_with_their_page(self):
        for name, stylesheet in (
            ("home", "home_layout_map_bundle.css"),
            ("faq_page", "faq_bundle.css"),
            ("site_reviews", "public_review_lists.css"),
        ):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, f'/static/css/pages/{stylesheet}', count=1)
                self.assertNotContains(response, '/static/css/site_page_styles.css')
                self.assertNotContains(response, '/static/css/site_form_styles.css')
                self.assertNotContains(response, '/static/css/components/auth_navigation.css')
                self.assertNotContains(response, '/static/css/bg_admin_background.css')
        self.assertContains(self.client.get(reverse("account_login")), '/static/css/site_form_styles.css', count=1)

    def test_footer_styles_and_controls_are_deferred_on_pages_with_a_footer(self):
        stylesheet = '/static/css/components/site_footer.css'
        script = '/static/js/site_footer.js'
        for name in ("home", "place_list", "account_login"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, f'<template id="site-footer-styles"><link rel="stylesheet" href="{stylesheet}">')
                self.assertContains(response, f'<noscript><link rel="stylesheet" href="{stylesheet}"></noscript>')
                self.assertContains(response, stylesheet, count=2)
                self.assertContains(response, 'data-section-styles="#site-footer-styles"', count=1)
                self.assertContains(response, script, count=1)
                self.assertContains(response, 'aria-expanded="true" disabled')
                html = response.content.decode(response.charset)
                self.assertLess(html.index('/static/css/public_base.css'), html.index(stylesheet))
                self.assertLess(html.index(stylesheet), html.index('/static/css/components/foundation.css'))

        self.client.force_login(get_user_model().objects.create_user(username="footer-assets"))
        editor = self.client.get(reverse("owner_place_create"), {"type": "permanent", "fresh": "1"})
        self.assertEqual(editor.status_code, 200)
        self.assertNotContains(editor, stylesheet)
        self.assertNotContains(editor, script)

    def test_featured_places_and_rail_share_one_ordered_selection(self):
        for i in range(4):
            create_ready_place(name_ru=f"Кружок {i}", name_az=f"Dərnək {i}")
        select = DjangoPlaceRepository.top_popular
        for limit in (2, 5):
            SiteSettings.objects.filter(pk=self.cfg.pk).update(home_recommendations_limit=limit)
            with self.subTest(limit=limit), patch.object(
                DjangoPlaceRepository, "top_popular", autospec=True, side_effect=select
            ) as reads:
                response = self.client.get("/ru/")
                self.assertEqual(reads.call_count, 1)
                featured = [p.pk for p in response.context["popular_places"]]
                rail = [p.pk for p in response.context["home_rail_places"]]
                self.assertEqual(len(featured), 4)
                self.assertEqual(len(rail), limit)
                self.assertEqual(featured[:limit], rail[:4])

    def test_catalog_map_transfers_single_member_only_once(self):
        with self.settings(GOOGLE_MAPS_API_KEY="catalog-test-key"):
            catalog = self.client.get("/ru/catalog/")
        self.assertNotContains(catalog, 'id="catalog-map-data"')
        map_styles = (
            b'<template data-catalog-map-styles><link rel="stylesheet" href="/static/css/pages/catalog_map.css">'
            b'</template>'
        )
        self.assertContains(catalog, map_styles.decode(), count=1)
        self.assertLess(catalog.content.index(FILLED_CATALOG_STYLES.encode()), catalog.content.index(map_styles))
        self.assertLess(catalog.content.index(map_styles), catalog.content.index(b"css/components/phone_reveal_compact.css"))
        response = self.client.get("/api/catalog/map/", {"lang": "ru", "compact": "1"})
        point = next(item for item in response.json()["points"] if item["id"] == self.place.pk)
        self.assertEqual(point["name"], "Детский парк")
        self.assertNotIn("members", point)
        self.assertContains(response, "Детский парк")

    def test_catalog_only_bootstraps_map_assets_on_demand(self):
        catalog = self.client.get(reverse("place_list"))
        self.assertContains(catalog, '<script defer src="/static/js/catalog_map_boot.js"></script>', count=1)
        self.assertContains(catalog, 'data-catalog-map-bundle="/static/js/catalog_map_bundle.js"', count=1)
        for asset in (
            "kidsmap_map_pins.js", "google_maps_motion.js", "google_maps_markers.js",
            "map_paging.js", "catalog_map.js", "catalog_map_bundle.js",
        ):
            self.assertNotContains(catalog, f'src="/static/js/{asset}"')
        newest = self.client.get(reverse("place_new"))
        self.assertNotContains(newest, "js/catalog_map_boot.js")
        self.assertNotContains(newest, "data-catalog-map-bundle")

    def test_catalog_map_defers_styles_for_the_configured_provider(self):
        interactive = "/static/css/pages/catalog_map.css"
        unavailable = "/static/css/pages/catalog_map_panel.css"
        for api_key, provider, expected, unused in (
            ("", "fallback", unavailable, interactive),
            ("catalog-test-key", "google", interactive, unavailable),
        ):
            with self.subTest(provider=provider), self.settings(GOOGLE_MAPS_API_KEY=api_key):
                response = self.client.get(reverse("place_list"))
                self.assertContains(response, f'data-map-provider="{provider}"')
                self.assertContains(
                    response,
                    f'<template data-catalog-map-styles><link rel="stylesheet" href="{expected}">',
                )
                self.assertContains(response, expected, count=1)
                self.assertNotContains(response, unused)
                chooser = (
                    '<template data-catalog-map-chooser-styles><link rel="stylesheet" '
                    'href="/static/css/components/google_map_chooser.css"></template>'
                )
                if api_key:
                    self.assertContains(response, chooser, count=1)
                else:
                    self.assertNotContains(response, "data-catalog-map-chooser-styles")

    def test_catalog_map_styles_follow_the_panel_and_the_selected_card(self):
        initial_css = "\n".join(
            Path(finders.find(source)).read_text(encoding="utf-8")
            for source in (
                "css/public_base.css", FILLED_CATALOG_STYLES.removeprefix("/static/"),
            )
        )
        bundle = finders.find("css/pages/catalog_map.css")
        self.assertIsNotNone(bundle)
        map_css = Path(bundle).read_text(encoding="utf-8")
        cards_css = Path(finders.find("css/pages/catalog_map_cards.css")).read_text(encoding="utf-8")
        panel_css = Path(finders.find("css/pages/catalog_map_panel.css")).read_text(encoding="utf-8")
        for selector in (
            ".catalog-map-card-shell", ".catalog-map-members", ".catalog-map-venue",
            ".catalog-map-desktop-card", ".catalog-map-mobile-sheet",
        ):
            with self.subTest(selector=selector):
                self.assertNotIn(f"{selector} {{", initial_css)
                self.assertNotIn(f"{selector} {{", panel_css)
                self.assertNotIn(f"{selector} {{", map_css)
                self.assertIn(f"{selector} {{", cards_css)
        for selector in (
            ".catalog-map-panel", ".catalog-map-head", ".catalog-map-loading",
            ".catalog-map-fullscreen", ".catalog-map-feedback", ".catalog-results-map",
        ):
            with self.subTest(selector=selector):
                self.assertNotIn(f"{selector} {{", initial_css)
                self.assertIn(f"{selector} {{", panel_css)
                self.assertIn(f"{selector} {{", map_css)
        self.assertNotIn(".custom-map-pin {", map_css)

    def test_mobile_drawer_defers_the_styles_for_the_rendered_account_panel(self):
        route = reverse("place_list")
        user = get_user_model().objects.create_user(username="mobile-drawer")
        for variant, unused_variant, card, unused_card in (
            ("guest", "account", "km-drawer-guest-card", "km-drawer-user-card"),
            ("account", "guest", "km-drawer-user-card", "km-drawer-guest-card"),
        ):
            with self.subTest(variant=variant):
                if variant == "account":
                    self.client.force_login(user)
                response = self.client.get(route)
                href = f"/static/css/components/header_drawer_{variant}.css"
                self.assertContains(
                    response,
                    f'<template data-mobile-drawer-styles><link rel="stylesheet" href="{href}"></template>',
                    count=1,
                    html=True,
                )
                self.assertNotContains(response, f"/static/css/components/header_drawer_{unused_variant}.css")
                self.assertContains(response, f'class="{card}"', count=1)
                styles = Path(finders.find(href.removeprefix("/static/"))).read_text(encoding="utf-8")
                self.assertIn(f".{card} {{", styles)
                self.assertNotIn(f".{unused_card} {{", styles)

    def test_catalog_filter_sheet_styles_are_loaded_on_intent(self):
        stylesheet = "/static/css/pages/catalog_filter_sheet.css"
        link = f'<link rel="stylesheet" href="{stylesheet}">'
        response = self.client.get(reverse("place_list"))
        self.assertContains(response, f'<template data-catalog-filter-sheet-styles>{link}</template>')
        self.assertContains(response, f'<noscript>{link}</noscript>')
        self.assertContains(response, stylesheet, count=2)
        self.assertNotContains(self.client.get(reverse("place_new")), stylesheet)

        bundle = Path(finders.find(FILLED_CATALOG_STYLES.removeprefix("/static/"))).read_text(encoding="utf-8")
        self.assertNotIn("@keyframes kmc-sheet-in", bundle)
        sheet = Path(finders.find(stylesheet.removeprefix("/static/"))).read_text(encoding="utf-8")
        self.assertIn("@keyframes kmc-sheet-in", sheet)

    def test_catalog_menus_keep_base_styles_and_defer_their_decoration(self):
        stylesheet = "/static/css/components/km_filter_menus.css"
        link = f'<link rel="stylesheet" href="{stylesheet}">'
        catalog = self.client.get(reverse("place_list"))
        self.assertContains(catalog, f'<template data-catalog-filter-menu-styles>{link}</template>')
        self.assertContains(catalog, stylesheet, count=1)
        self.assertNotContains(self.client.get(reverse("place_new")), stylesheet)
        base = Path(finders.find(CATALOG_FILTER_STYLES.removeprefix("/static/"))).read_text(encoding="utf-8")
        menus = Path(finders.find(stylesheet.removeprefix("/static/"))).read_text(encoding="utf-8")
        eager = Path(finders.find(SHARED_FILTER_STYLES.removeprefix("/static/"))).read_text(encoding="utf-8")
        self.assertIn(".km-custom-select.is-open .km-custom-select__menu.km-pop", base)
        self.assertNotIn("@keyframes kmc-pop-in", base)
        self.assertIn("@keyframes kmc-pop-in", menus)
        self.assertIn("@keyframes kmc-pop-in", eager)

    def test_catalog_phone_group_styles_are_deferred_for_map_contacts(self):
        with self.settings(GOOGLE_MAPS_API_KEY="catalog-test-key"):
            catalog = self.client.get(reverse("place_list"))
        compact_asset = "css/components/phone_reveal_compact.css"
        group_asset = "css/components/phone_reveal_group.css"
        self.assertContains(catalog, f'/static/{compact_asset}', count=1)
        self.assertNotContains(catalog, "/static/css/components/phone_reveal.css")
        self.assertContains(
            catalog, f'<template data-catalog-map-phone-styles><link rel="stylesheet" href="/static/{group_asset}">',
        )
        self.assertContains(catalog, f'/static/{group_asset}', count=1)
        compact = Path(finders.find(compact_asset)).read_text(encoding="utf-8")
        map_styles = Path(finders.find("css/pages/catalog_map.css")).read_text(encoding="utf-8")
        group = Path(finders.find(group_asset)).read_text(encoding="utf-8")
        self.assertIn(".km-phone-whatsapp-revealed", compact)
        self.assertNotIn(".km-phone-copy-btn", compact)
        self.assertNotIn(".km-phone-copy-btn", map_styles)
        self.assertIn(".km-phone-copy-btn", group)

    def test_location_tree_options_styles_follow_the_widget(self):
        stylesheet = "/static/css/components/location_tree_options.css"
        anchor = f'<template id="location-tree-options-styles"><link rel="stylesheet" href="{stylesheet}">'
        pages = (
            ("place_list", "catalog_filters_bundle.js"),
            ("home", "home_sections_bundle.js"),
        )
        for name, script in pages:
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, anchor)
                self.assertContains(response, stylesheet, count=1)
                self.assertContains(response, f'src="/static/js/{script}"', count=1)
                self.assertLess(
                    response.content.index(b"/static/css/public_base.css"),
                    response.content.index(anchor.encode()),
                )
        self.assertNotContains(self.client.get(reverse("place_new")), stylesheet)

        base = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        tree = Path(finders.find(stylesheet.removeprefix("/static/"))).read_text(encoding="utf-8")
        self.assertIn(".km-tree-dropdown {", base)
        self.assertNotIn(".km-tree-chevron {", base)
        self.assertIn(".km-tree-chevron {", tree)

    def test_subcategory_styles_are_in_the_catalog_controls_bundle(self):
        shared = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        bundle = Path(finders.find("css/components/km_catalog_controls.css")).read_text(encoding="utf-8")
        for selector in (".filter-item.filter-subcategory", ".subcategory-chip"):
            with self.subTest(selector=selector):
                self.assertNotRegex(shared, re.compile(rf"(?m)^\s*{re.escape(selector)}\s*\{{"))
                self.assertRegex(bundle, re.compile(rf"(?m)^\s*{re.escape(selector)}\s*\{{"))

    def test_card_batch_reads_weekly_schedules_with_one_query(self):
        structured = self.place
        legacy = create_ready_place(schedule="On request", with_schedule_days=False)
        structured.schedule_days.all().delete()
        monday = PlaceScheduleDay.objects.create(place=structured, weekday="mon", is_closed=False)
        PlaceScheduleDay.objects.create(place=structured, weekday="sun", is_closed=False, is_24_hours=True)
        PlaceScheduleInterval.objects.create(schedule_day=monday, start_time=time(14), end_time=time(17), order=2)
        PlaceScheduleInterval.objects.create(schedule_day=monday, start_time=time(9), end_time=time(12), order=1)

        expected = {
            place.pk: (serialize_place_schedule(place), place.schedule_summary)
            for place in (structured, legacy)
        }
        self.assertEqual(expected[legacy.pk], ([], "On request"))
        with CaptureQueriesContext(connection) as queries:
            cards = prepare_cards(Place.objects.filter(pk__in=expected), "en")
        schedule_queries = [
            query["sql"] for query in queries
            if 'FROM "catalog_placescheduleday"' in query["sql"]
            or 'FROM "catalog_placescheduleinterval"' in query["sql"]
        ]
        self.assertEqual(len(schedule_queries), 1)
        with self.assertNumQueries(0):
            actual = {card.pk: (serialize_place_schedule(card), card.schedule_summary) for card in cards}
        self.assertEqual(actual, expected)

    def test_newest_catalog_selects_public_page_ids_before_loading_cards(self):
        published = [self.place]
        for index in range(13):
            published.append(create_ready_place(name_az=f"Public page fixture {index}"))
        create_ready_place(name_az="Private page fixture", status=Place.STATUS_DRAFT)
        create_ready_place(name_az="Inactive page fixture", is_active=False)
        expected = list(reversed([place.pk for place in published]))

        with CaptureQueriesContext(connection) as queries:
            page = self.client.get("/ru/catalog/")
        self.assertEqual(page.status_code, 200)
        self.assertEqual([place.pk for place in page.context["places"]], expected[:12])
        page_selection = re.compile(r'WHERE "catalog_place"\."id" IN \(SELECT .+ LIMIT 12\)')
        self.assertEqual(sum(bool(page_selection.search(query["sql"])) for query in queries), 1)

        second = self.client.get("/ru/catalog/", {"page": 2})
        self.assertEqual(second.status_code, 200)
        self.assertEqual([place.pk for place in second.context["places"]], expected[12:])

    def test_entry_form_controls_are_only_delivered_with_their_forms(self):
        entry_css = "/static/css/components/entry_form_controls.css"
        for url, styles in (
            (reverse("home"), NATIVE_FIELD_STYLES),
            (reverse("place_list"), CATALOG_FILTER_STYLES),
            (self.place.get_absolute_url(), NATIVE_FIELD_STYLES),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, styles)
                self.assertNotContains(response, entry_css)

        routes = ("account_login", "account_register", "password_reset")
        for name in routes:
            with self.subTest(route=name):
                self.assert_entry_form_cascade(self.client.get(reverse(name)), NATIVE_FIELD_STYLES, entry_css)

        SiteSettings.objects.filter(pk=self.cfg.pk).update(specialists_section_enabled=True)
        self.client.force_login(get_user_model().objects.create_user(username="entry-form-editor"))
        self.assert_entry_form_cascade(
            self.client.get(reverse("specialist_workspace_proposal")), NATIVE_FIELD_STYLES, entry_css,
        )

        shared_source = Path(finders.find(SHARED_FILTER_STYLES.removeprefix("/static/"))).read_text(encoding="utf-8")
        self.assertNotIn(".register-password-rules", shared_source)
        self.assertNotIn(".km-journey", shared_source)

    def test_filter_styles_match_the_controls_rendered_on_each_page(self):
        SiteSettings.objects.filter(pk=self.cfg.pk).update(
            events_section_enabled=True, specialists_section_enabled=True,
        )
        for route, stylesheet in (
            ("home", NATIVE_FIELD_STYLES), ("faq_page", NATIVE_FIELD_STYLES),
            ("events_landing", NATIVE_FIELD_STYLES), ("specialist_list", RANGE_FILTER_STYLES),
            ("place_list", CATALOG_FILTER_STYLES), ("place_new", SHARED_FILTER_STYLES),
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                for candidate in (SHARED_FILTER_STYLES, NATIVE_FIELD_STYLES, RANGE_FILTER_STYLES, CATALOG_FILTER_STYLES):
                    self.assertContains(response, candidate, count=int(candidate == stylesheet))

        self.client.force_login(get_user_model().objects.create_user(username="place-picker-styles"))
        editor = self.client.get(reverse("owner_place_create"), {"type": "permanent", "fresh": "1"})
        self.assertContains(editor, SHARED_FILTER_STYLES, count=1)
        self.assertNotContains(editor, NATIVE_FIELD_STYLES)

        for stylesheet, has_ranges, has_catalog_controls in (
            (SHARED_FILTER_STYLES, False, False),
            (RANGE_FILTER_STYLES, True, False),
            (CATALOG_FILTER_STYLES, True, True),
        ):
            with self.subTest(stylesheet=stylesheet):
                path = finders.find(stylesheet.removeprefix("/static/"))
                self.assertIsNotNone(path)
                styles = Path(path).read_text(encoding="utf-8")
                self.assertEqual(".kmr-host" in styles, has_ranges)
                self.assertEqual(".results-view-mode" in styles, has_catalog_controls)
                self.assertEqual(".mobile-quick-filter" in styles, has_catalog_controls)
                self.assertIn(".km-location-tree", styles)

        native = Path(finders.find(NATIVE_FIELD_STYLES.removeprefix("/static/"))).read_text(encoding="utf-8")
        self.assertIn("select.events-filter-select", native)
        self.assertIn("font-size: 16px !important", native)
        self.assertNotIn(".km-location-tree", native)
        self.assertNotIn(".kmr-host", native)

    def assert_entry_form_cascade(self, response, shared_css, entry_css):
        self.assertContains(response, entry_css, count=1)
        html = response.content.decode(response.charset)
        self.assertLess(html.index(shared_css), html.index(entry_css))
        self.assertNotContains(response, "/static/css/components/km_nav.css")

    def test_specialist_styles_follow_the_directory_profile_and_editor(self):
        SiteSettings.objects.filter(pk=self.cfg.pk).update(specialists_section_enabled=True)
        person = Specialist.objects.create(name="QA specialist", status="published", is_active=True)
        directory = "css/pages/specialists.css"
        profile = "css/pages/specialist_profile_visuals.css"
        editor = "css/pages/specialists_owner.css"

        self.client.force_login(get_user_model().objects.create_user(username="specialist-style-owner"))
        for url, expected in (
            (reverse("specialist_list"), directory),
            (person.get_absolute_url(), profile),
            (reverse("specialist_workspace_proposal"), editor),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                for candidate in (directory, profile, editor):
                    self.assertContains(response, f'/static/{candidate}"', count=int(candidate == expected))

        for bundle, included, excluded in (
            (directory, ".sp-directory-card", ".km-head-title-group {"),
            (profile, ".sp-photo-dialog::backdrop", ".sp-directory-card"),
            (editor, ".km-head-title-group {", ".sp-photo-dialog::backdrop"),
        ):
            with self.subTest(bundle=bundle):
                source = finders.find(bundle)
                self.assertIsNotNone(source)
                styles = Path(source).read_text(encoding="utf-8")
                self.assertIn(included, styles)
                self.assertNotIn(excluded, styles)

    def test_event_datetime_styles_are_scoped_to_the_owner_form(self):
        picker_css = "/static/css/components/owner_event_datetime.css"
        for route in ("home", "place_list"):
            with self.subTest(route=route):
                self.assertNotContains(self.client.get(reverse(route)), picker_css)
        SiteSettings.objects.filter(pk=self.cfg.pk).update(events_section_enabled=True)
        self.client.force_login(get_user_model().objects.create_user(username="event-picker-owner"))
        response = self.client.get(reverse("owner_event_create"))

        self.assertContains(response, picker_css, count=1)
        self.assertNotContains(response, "/static/css/public_base.css")
        html = response.content.decode(response.charset)
        self.assertLess(html.index("/static/css/core.css"), html.index(picker_css))
        self.assertLess(html.index(picker_css), html.index("/static/css/site.css"))
        self.assertLess(html.index("/static/css/site.css"), html.index("flatpickr.min.css"))
        shared_source = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        self.assertNotIn(".kidsmap-flatpickr", shared_source)

    def test_owner_legacy_styles_are_scoped_to_account_pages(self):
        stylesheet = b"/static/css/pages/legacy_owner.css"
        self.assertNotContains(self.client.get("/ru/"), stylesheet.decode())
        self.assertNotContains(self.client.get("/ru/catalog/"), stylesheet.decode())
        owner = get_user_model().objects.create_user(username="owner-styles")
        self.client.force_login(owner)
        self.assertNotContains(self.client.get("/ru/catalog/"), stylesheet.decode())
        self.assertContains(self.client.get(reverse("account_dashboard")), stylesheet.decode())
        response = self.client.get("/ru/account/places/create/?type=permanent&fresh=1")
        map_styles = b"/static/css/components/owner_map_picker.css"
        self.assertNotContains(response, stylesheet.decode())
        self.assertContains(response, map_styles.decode(), count=1)
        self.assertLess(response.content.index(b"/static/css/public_base.css"), response.content.index(map_styles))

    def test_review_styles_are_scoped_to_their_templates(self):
        stylesheet = b"/static/css/pages/legacy_reviews.css"
        list_styles = b"/static/css/pages/public_review_lists.css"
        for url in ("/", "/ru/catalog/", "/en/events/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertNotContains(response, stylesheet.decode())
                self.assertNotContains(response, list_styles.decode())
        for url, asset, unrelated in (
            (reverse("site_reviews"), list_styles, stylesheet),
            (reverse("place_reviews"), list_styles, stylesheet),
            (reverse("typed_reviews", args=["place", self.place.pk]), stylesheet, list_styles),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, asset.decode())
                self.assertNotContains(response, unrelated.decode())
                self.assertLess(response.content.index(b"/static/css/public_base.css"), response.content.index(asset))
        shared = Path(finders.find(stylesheet.decode().removeprefix("/static/"))).read_text(encoding="utf-8")
        review_lists = Path(finders.find(list_styles.decode().removeprefix("/static/"))).read_text(encoding="utf-8")
        self.assertIn(".review-form {", shared)
        self.assertIn(".review-form {", review_lists)
        self.assertNotIn(".review-place-card {", shared)
        self.assertIn(".review-place-card {", review_lists)
        self.assertNotIn(".site-reviews-hero {", shared)
        self.assertIn(".site-reviews-hero {", review_lists)

    def test_place_detail_review_list_styles_require_published_reviews(self):
        url = self.place.get_absolute_url()
        legacy = "/static/css/pages/legacy_reviews.css"
        official = "/static/css/components/official_reviews.css"
        response = self.client.get(url)
        self.assertNotContains(response, legacy)
        self.assertNotContains(response, official)

        PlaceReview.objects.create(place=self.place, rating=5, text="Хорошо", author_name="User")
        response = self.client.get(url)
        self.assertContains(response, "detail-reviews-list")
        for anchor, stylesheet in (("place-reviews-layout", legacy), ("place-reviews-byline", official)):
            with self.subTest(stylesheet=stylesheet):
                self.assertContains(response, stylesheet, count=2)
                self.assertContains(response, f'<template id="{anchor}"><link rel="stylesheet" href="{stylesheet}">')
                self.assertContains(response, f'<noscript><link rel="stylesheet" href="{stylesheet}"></noscript>')
        self.assertContains(
            response, 'data-scripts-near="#reviews" data-section-styles="#place-reviews-layout, #place-reviews-byline"',
        )
        self.assertLess(
            response.content.index(legacy.encode()), response.content.index(b"/static/css/pages/detail.css"),
        )
        self.assertLess(
            response.content.index(b"/static/css/pages/detail_refresh.css"), response.content.index(official.encode()),
        )

    def test_place_detail_related_entity_styles_require_a_visible_section(self):
        url = self.place.get_absolute_url()
        related = "/static/css/pages/place_related.css"
        self.assertNotContains(self.client.get(url), related)

        SiteSettings.objects.filter(pk=self.cfg.pk).update(events_section_enabled=True)
        start = timezone.now() + timedelta(days=2)
        Event.objects.create(
            name="Workshop", related_place=self.place, category_id=self.place.category_id, status=Event.STATUS_PUBLISHED,
            start_datetime=start, end_datetime=start + timedelta(hours=2),
        )
        response = self.client.get(url)
        self.assertContains(response, "detail-entity-card--event")
        self.assertContains(response, related, count=2)
        self.assertContains(response, f'<template id="place-related-styles"><link rel="stylesheet" href="{related}">')
        self.assertContains(response, f'<noscript><link rel="stylesheet" href="{related}"></noscript>')
        self.assertContains(response, 'data-scripts-near="#specialists, #events" data-section-styles="#place-related-styles"')
        self.assertLess(
            response.content.index(b"/static/css/pages/detail.css"), response.content.index(related.encode()),
        )
        self.assertLess(
            response.content.index(related.encode()), response.content.index(b"/static/css/pages/detail_polish.css"),
        )

    def test_place_detail_loads_shared_public_detail_styles_in_the_original_cascade(self):
        shared = "css/components/public_detail_shared.css"
        entities = "css/pages/public_entities.css"
        response = self.client.get(self.place.get_absolute_url())
        self.assertContains(response, "/static/" + shared, count=1)
        self.assertNotContains(response, "/static/" + entities)
        html = response.content.decode(response.charset)
        self.assertLess(html.index("/static/css/pages/detail.css"), html.index("/static/" + shared))
        self.assertLess(html.index("/static/" + shared), html.index("/static/css/pages/detail_polish.css"))

        shared_css = Path(finders.find(shared)).read_text(encoding="utf-8")
        entity_css = Path(finders.find(entities)).read_text(encoding="utf-8")
        for selector in (".public-notice", ".public-offerings a", ".km-typed-review-link"):
            with self.subTest(selector=selector):
                self.assertIn(selector, shared_css)
                self.assertIn(selector, entity_css)
        self.assertNotIn(".public-entity{", shared_css)
        self.assertIn(".public-entity{", entity_css)

    def test_mappy_styles_follow_the_companion_and_contextual_scenes(self):
        helper = "css/pages/home_hero_gallery.css"
        scenes = "css/components/mappy.css"
        response = self.client.get(reverse("home"))
        self.assertContains(response, "/static/" + helper, count=1)
        self.assertNotContains(response, "/static/css/pages/home_presentation.css")
        self.assertNotContains(response, "/static/css/components/mappy_home.css")
        self.assertNotContains(response, "/static/css/pages/home_refresh.css")
        self.assertNotContains(response, "/static/" + scenes)
        self.assertContains(response, "data-mappy-helper")

        for name in ("place_list", "place_new"):
            with self.subTest(route=name):
                response = self.client.get(reverse(name), {"q": "no-matching-place"})
                self.assertContains(response, "/static/" + scenes, count=1)
                self.assertNotContains(response, "/static/" + helper)
                self.assertNotContains(response, "data-catalog-empty-styles")
                self.assertContains(response, "mappy-empty-state")

        catalog = self.client.get(reverse("place_list"))
        self.assertNotContains(catalog, "mappy-empty-state")
        self.assertContains(
            catalog, f'<template data-catalog-empty-styles><link rel="stylesheet" href="/static/{scenes}" /></template>',
            count=1,
        )
        self.assertContains(catalog, "/static/" + scenes, count=1)
        # The first five listings belong to the timeline above the results grid.
        for index in range(5):
            create_ready_place(name_az=f"Recent QA listing {index}")
        newest = self.client.get(reverse("place_new"))
        self.assertNotContains(newest, "mappy-empty-state")
        self.assertNotContains(newest, "/static/" + scenes)

        helper_css = Path(finders.find(helper)).read_text(encoding="utf-8")
        context_css = Path(finders.find(scenes)).read_text(encoding="utf-8")
        self.assertIn(".mappy-helper", helper_css)
        self.assertNotIn(".mappy-empty-state", helper_css)
        self.assertIn(".mappy-empty-state", context_css)
        self.assertIn(".mappy-submission", context_css)
        self.assertNotIn(".mappy-helper", context_css)

    def test_home_gallery_keeps_fullscreen_styles_off_the_first_screen(self):
        response = self.client.get(reverse("home"))
        viewer_style = "css/components/photo_viewer.css"
        self.assertContains(
            response,
            '<template id="home-photo-viewer-assets">'
            f'<link rel="stylesheet" href="/static/{viewer_style}">'
            '<script defer src="/static/js/photo_stack_viewer.js"></script></template>',
            html=True,
        )
        self.assertContains(response, "/static/" + viewer_style, count=1)
        self.assertContains(response, 'data-viewer-assets="home-photo-viewer-assets"', count=1)
        initial = Path(finders.find("css/pages/home_hero_gallery.css")).read_text(encoding="utf-8")
        self.assertIn(".km-pstack__deck", initial)
        self.assertNotIn(".km-pview", initial)
        self.assertNotIn(".km-photo-viewer-control", initial)
        script = Path(finders.find("js/home_hero_bundle.js")).read_text(encoding="utf-8")
        self.assertNotIn('document.createElement("dialog")', script)
        detail_script = Path(finders.find("js/place_detail_bundle.js")).read_text(encoding="utf-8")
        self.assertIn('document.createElement("dialog")', detail_script)
        for asset in (viewer_style, "css/pages/place_poster.css"):
            css = Path(finders.find(asset)).read_text(encoding="utf-8")
            self.assertIn(".km-pview[open]", css)
            self.assertIn(".km-photo-viewer-control", css)

    def test_place_card_styles_are_loaded_on_pages_that_use_the_cards(self):
        card_styles = (
            "/static/css/components/km_card_refine.css",
            "/static/css/components/km_card.css",
        )
        SiteSettings.objects.filter(pk=self.cfg.pk).update(
            events_section_enabled=True, specialists_section_enabled=True,
        )
        self.client.force_login(get_user_model().objects.create_user(username="place-card-styles"))
        nearby_styles = "/static/css/pages/place_nearby_symmetry.css"
        nearby_layout = "/static/css/pages/place_nearby_layout.css"
        nearby_boot = "/static/js/place_nearby_boot.js"
        detail_without_nearby = self.client.get(self.place.get_absolute_url())
        self.assertNotContains(detail_without_nearby, "data-nearby-rail")
        self.assertNotContains(detail_without_nearby, nearby_boot)
        for stylesheet in (*card_styles, nearby_styles, nearby_layout):
            self.assertNotContains(detail_without_nearby, stylesheet)

        create_ready_place(name_az="Yaxın məkan")
        detail_with_nearby = self.client.get(self.place.get_absolute_url())
        self.assertContains(detail_with_nearby, "data-nearby-rail")
        self.assertContains(detail_with_nearby, f'<script src="{nearby_boot}" defer></script>', count=1)
        self.assertContains(detail_with_nearby, 'data-nearby-script="/static/js/place_nearby.js"', count=1)
        self.assertNotContains(detail_with_nearby, '<script src="/static/js/place_nearby.js"')
        self.assertContains(detail_with_nearby, nearby_layout, count=1)
        for stylesheet in (*card_styles, nearby_styles):
            with self.subTest(nearby_stylesheet=stylesheet):
                self.assertContains(
                    detail_with_nearby,
                    f'<template data-place-nearby-styles><link rel="stylesheet" href="{stylesheet}"></template>',
                    count=1,
                )
                self.assertContains(detail_with_nearby, stylesheet, count=2)
        detail_html = detail_with_nearby.content.decode(detail_with_nearby.charset)
        self.assertNotContains(detail_with_nearby, "/static/css/components/km_card_fx.css")
        self.assertLess(detail_html.index(card_styles[0]), detail_html.index("/static/css/public_shell.css"))
        self.assertLess(detail_html.index(NATIVE_FIELD_STYLES), detail_html.index(card_styles[1]))
        home = self.client.get(reverse("home"))
        self.assertContains(home, "data-places-rail")
        self.assertContains(home, 'class="home-rail-nav-group" inert')
        self.assertContains(home, 'data-rail-progress inert')
        home_html = home.content.decode(home.charset)
        for stylesheet, anchor in zip(card_styles, ("home-rail-card-refinements", "home-rail-card-styles"), strict=True):
            with self.subTest(home_rail_stylesheet=stylesheet):
                self.assertContains(home, stylesheet, count=2)
                self.assertIn(f'<template id="{anchor}"><link rel="stylesheet" href="{stylesheet}"', home_html)
                self.assertIn(f'<noscript><link rel="stylesheet" href="{stylesheet}"', home_html)
        self.assertLess(home_html.index(card_styles[0]), home_html.index("/static/css/public_shell.css"))
        self.assertLess(home_html.index(NATIVE_FIELD_STYLES), home_html.index(card_styles[1]))
        self.assertNotContains(home, "/static/css/components/km_card_fx.css")

        card_pages = (
            (reverse("place_list"), CATALOG_FILTER_STYLES),
            (reverse("place_new"), SHARED_FILTER_STYLES),
            (reverse("account_favorites"), NATIVE_FIELD_STYLES),
        )
        for url, styles in card_pages:
            with self.subTest(url=url):
                response = self.client.get(url)
                for stylesheet in card_styles:
                    self.assertContains(response, stylesheet, count=1)
                html = response.content.decode(response.charset)
                self.assertNotContains(response, "data-catalog-card-styles>")
                self.assertNotContains(response, 'data-catalog-card-styles="place"')
                if url == reverse("place_list"):
                    event_anchor = (
                        '<template data-catalog-card-styles="event">'
                        f'<link rel="stylesheet" href="{CATALOG_EVENT_BADGE_STYLES}"'
                    )
                    self.assertContains(response, event_anchor, count=1)
                    self.assertContains(response, CATALOG_EVENT_BADGE_STYLES, count=1)
                else:
                    self.assertNotContains(response, "data-catalog-card-styles")
                self.assertNotContains(response, "/static/css/components/km_card_fx.css")
                self.assertLess(html.index(card_styles[0]), html.index("/static/css/public_shell.css"))
                self.assertLess(html.index(styles), html.index(card_styles[1]))

        empty = self.client.get(reverse("place_list"), {"q": "empty-place-card-fixture"})
        self.assertNotContains(empty, 'class="card place-card')
        for stylesheet in card_styles:
            self.assertContains(empty, stylesheet, count=1)
            self.assertContains(empty, f'<template data-catalog-card-styles><link rel="stylesheet" href="{stylesheet}"')

        start = timezone.now() + timedelta(days=2)
        Event.objects.create(
            name="QA event for catalog styles", category_id=self.place.category_id, status=Event.STATUS_PUBLISHED,
            start_datetime=start, end_datetime=start + timedelta(hours=2),
        )
        events = self.client.get(reverse("place_list"), {"event_type": "temporary"})
        self.assertContains(events, 'class="card event-card"')
        self.assertNotContains(events, 'class="card place-card')
        self.assertContains(events, f'<link rel="stylesheet" href="{CATALOG_EVENT_BADGE_STYLES}">', count=1)
        self.assertNotContains(events, 'data-catalog-card-styles="event"')
        for stylesheet in (*card_styles, "/static/css/pages/catalog_list_presentation_cards.css"):
            self.assertContains(events, stylesheet, count=1)
            self.assertContains(events, f'<template data-catalog-card-styles="place"><link rel="stylesheet" href="{stylesheet}"')
        for stylesheet in (
            "components/place_card_grid.css", "pages/catalog_event_presentation.css",
            "components/card_action_alignment.css", "components/phone_reveal_base.css",
        ):
            self.assertContains(events, f'<link rel="stylesheet" href="/static/css/{stylesheet}"', count=1)

        layout = Path(finders.find(card_styles[0].removeprefix("/static/"))).read_text(encoding="utf-8")
        shared = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        self.assertIn(".card.place-card .card-contact-toggle:hover", layout)
        self.assertIn("--pc-perf", layout)
        self.assertNotIn(".card.place-card .card-contact-toggle:hover", shared)
        controls = Path(finders.find(SHARED_FILTER_STYLES.removeprefix("/static/"))).read_text(encoding="utf-8")
        cards = Path(finders.find(card_styles[1].removeprefix("/static/"))).read_text(encoding="utf-8")
        self.assertNotIn(".card-go-arrow", controls)
        self.assertIn(".card-go-arrow", cards)

        Place.objects.all().update(is_active=False)
        cache.clear()
        home_without_rail = self.client.get(reverse("home"))
        self.assertNotContains(home_without_rail, "data-places-rail")
        empty_newest = self.client.get(reverse("place_new"))
        for stylesheet in card_styles:
            self.assertNotContains(home_without_rail, stylesheet)
            self.assertNotContains(empty_newest, stylesheet)

        for name in ("faq_page", "events_landing", "specialist_list", "account_dashboard"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                for stylesheet in card_styles:
                    self.assertNotContains(response, stylesheet)

    def test_catalog_visual_styles_for_cards_are_only_active_with_results(self):
        filled = self.client.get(reverse("place_list"))
        empty = self.client.get(reverse("place_list"), {"q": "empty-catalog-style-fixture"})
        self.assertContains(filled, 'class="card place-card')
        self.assertNotContains(empty, 'class="card place-card')
        self.assertContains(filled, f'<link rel="stylesheet" href="{FILLED_CATALOG_STYLES}"', count=1)
        self.assertNotContains(empty, FILLED_CATALOG_STYLES)
        for name, marker in (
            ("catalog_places", ".card h3 a"),
            ("catalog_list_presentation", ".catalog-card-info"),
        ):
            with self.subTest(name=name):
                full = f"/static/css/pages/{name}.css"
                base = f"/static/css/pages/{name}_base.css"
                cards = f"/static/css/pages/{name}_cards.css"
                self.assertNotContains(filled, full)
                self.assertNotContains(filled, base)
                self.assertNotContains(filled, cards)
                self.assertNotContains(empty, full)
                self.assertContains(empty, f'<link rel="stylesheet" href="{base}"')
                anchor = f'<template data-catalog-card-styles><link rel="stylesheet" href="{cards}"'
                self.assertContains(empty, anchor)
                self.assertLess(empty.content.index(base.encode()), empty.content.index(anchor.encode()))
                for asset, should_include in ((FILLED_CATALOG_STYLES, True), (base, False), (cards, True)):
                    css = Path(finders.find(asset.removeprefix("/static/"))).read_text(encoding="utf-8")
                    self.assertEqual(marker in css, should_include, asset)

    def test_catalog_empty_presentation_loads_only_for_an_empty_response(self):
        asset = "/static/css/pages/catalog_empty_results.css"
        anchor = f'<template data-catalog-empty-results-styles><link rel="stylesheet" href="{asset}"'
        filled = self.client.get(reverse("place_list"))
        self.assertContains(filled, 'class="card place-card')
        self.assertContains(filled, anchor)
        self.assertContains(filled, asset, count=1)

        empty = self.client.get(reverse("place_list"), {"q": "missing-empty-presentation-fixture"})
        self.assertContains(empty, "catalog-empty-state")
        self.assertNotContains(empty, 'class="card place-card')
        self.assertNotContains(empty, "data-catalog-empty-results-styles")
        empty_bundle = "css/pages/catalog_list_presentation_base.css"
        self.assertContains(empty, f'<link rel="stylesheet" href="/static/{empty_bundle}"')
        empty_css = Path(finders.find(empty_bundle)).read_text(encoding="utf-8")
        self.assertIn(".catalog-empty-state", empty_css)
        filled_bundle = Path(finders.find("css/pages/catalog_list_presentation.css")).read_text(encoding="utf-8")
        self.assertNotIn(".catalog-empty-state", filled_bundle)

    def test_catalog_price_and_type_badges_are_loaded_with_event_cards(self):
        asset = CATALOG_EVENT_BADGE_STYLES
        catalog = reverse("place_list")
        for query in ({}, {"q": "no-catalog-matches"}):
            with self.subTest(query=query):
                response = self.client.get(catalog, query)
                self.assertContains(response, asset, count=1)
                self.assertContains(
                    response, f'<template data-catalog-card-styles="event"><link rel="stylesheet" href="{asset}"',
                )

        start = timezone.now() + timedelta(days=2)
        Event.objects.create(
            name="QA paid event", category_id=self.place.category_id, status=Event.STATUS_PUBLISHED,
            start_datetime=start, end_datetime=start + timedelta(hours=2), price_mode="fixed", price_amount=12,
        )
        events = self.client.get(catalog, {"event_type": "temporary"})
        self.assertContains(events, 'class="card-price-pill"')
        self.assertContains(events, f'<link rel="stylesheet" href="{asset}">', count=1)
        self.assertNotContains(events, EVENT_BADGE_STYLES)
        self.assertNotContains(events, 'data-catalog-card-styles="event"')
        self.assertNotContains(self.client.get(reverse("place_new")), asset)

        for name in ("css/site.css", "css/public_shell.css", "css/pages/catalog_filled.css"):
            with self.subTest(name=name):
                source = Path(finders.find(name)).read_text(encoding="utf-8")
                self.assertNotIn(".card-price-pill", source)

    def test_catalog_countdown_script_is_deferred_to_results_with_a_timer(self):
        timer = "/static/js/temporary_event_timer.js"
        source = f'<template id="catalog-event-timer"><script src="{timer}"></script></template>'
        observer = '<template data-scripts-near="[data-temporary-event-timer]" data-section-script="#catalog-event-timer">'
        category_strip = "/static/js/catalog_category_strip.js"
        site = SiteSettings.get_solo()
        site.events_section_enabled = True
        site.save(update_fields=["events_section_enabled"])
        start = timezone.now() + timedelta(days=2)
        Event.objects.create(
            name="QA event with a countdown", category_id=self.place.category_id,
            status=Event.STATUS_PUBLISHED, start_datetime=start, end_datetime=start + timedelta(hours=2),
        )
        catalog = reverse("place_list")
        for query, has_timer in (({}, False), ({"event_type": "temporary"}, True)):
            with self.subTest(query=query):
                response = self.client.get(catalog, query)
                self.assertContains(response, timer, count=1)
                self.assertContains(response, source, count=1)
                self.assertContains(response, observer, count=1)
                self.assertEqual(b"data-label-upcoming=" in response.content, has_timer)
                self.assertContains(response, f'<script async src="{category_strip}">', count=1)

        newest = self.client.get(reverse("place_new"))
        self.assertContains(newest, source, count=1)
        self.assertNotContains(newest, category_strip)

        site.events_section_enabled = False
        site.save(update_fields=["events_section_enabled"])
        self.assertNotContains(self.client.get(catalog), timer)

    def test_newest_uses_shared_styles_without_regular_catalog_rules(self):
        newest_site_asset = "css/pages/catalog_newest_site.css"
        full = "/static/css/pages/catalog_newest.css"
        base = "/static/css/pages/catalog_newest_base.css"
        normal = self.client.get(reverse("place_list"))
        newest = self.client.get(reverse("place_new"))
        self.assertContains(normal, FILLED_CATALOG_STYLES, count=1)
        self.assertNotContains(normal, full)
        self.assertNotContains(normal, newest_site_asset)
        newest_site_link = f'<link rel="stylesheet" href="/static/{newest_site_asset}"'
        self.assertContains(newest, newest_site_link, count=1)
        shared_site = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        newest_site = Path(finders.find(newest_site_asset)).read_text(encoding="utf-8")
        self.assertNotIn(".new-stats-grid", shared_site)
        self.assertIn(".new-stats-grid", newest_site)
        for asset in ("catalog_places", "catalog_places_base"):
            regular_styles = Path(finders.find(f"css/pages/{asset}.css")).read_text(encoding="utf-8")
            self.assertNotIn(".page-place_new .catalog-hero-image", regular_styles)
        self.assertContains(newest, "new-timeline-grid")
        self.assertContains(newest, f'<link rel="stylesheet" href="{full}"', count=1)
        self.assertNotContains(newest, FILLED_CATALOG_STYLES)
        self.assertNotContains(newest, "/static/css/pages/catalog_places.css")
        self.assertNotContains(newest, base)
        self.assertContains(newest, '<label id="district-select-label" for="newest-district-select">')
        self.assertContains(newest, '<select class="filter-select" name="district" id="newest-district-select">')
        self.assertContains(normal, '<select class="filter-select filter-select-fallback" name="district"')

        empty = self.client.get(reverse("place_new"), {"q": "empty-newest-style-fixture"})
        self.assertNotContains(empty, "new-timeline-grid")
        self.assertContains(empty, f'<link rel="stylesheet" href="{base}"', count=1)
        self.assertNotContains(empty, full)
        self.assertNotContains(empty, "/static/css/pages/catalog_places_base.css")
        self.assertNotContains(empty, "data-catalog-card-styles")
        self.assertContains(empty, newest_site_link, count=1)

        styles = Path(finders.find(full.removeprefix("/static/"))).read_text(encoding="utf-8")
        self.assertIn(".page-place_new .catalog-hero-image", styles)
        self.assertNotIn(".page-place_list .catalog-layout", styles)
        self.assertNotIn(".page-place_list .catalog-faq-hero", styles)

    def test_catalog_below_results_styles_are_deferred_in_cascade_order(self):
        stylesheet = "/static/css/pages/catalog_lower_sections.css"
        styles = Path(finders.find(stylesheet.removeprefix("/static/"))).read_text(encoding="utf-8")
        self.assertLess(styles.index(".catalog-seo-queries-section"), styles.index(".catalog-expansion-banner"))
        for route in ("place_list", "place_new"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                html = response.content.decode(response.charset)
                self.assertContains(response, stylesheet, count=2)
                self.assertContains(
                    response, f'<template id="catalog-lower-styles"><link rel="stylesheet" href="{stylesheet}">',
                )
                self.assertContains(
                    response, f'<noscript><link rel="stylesheet" href="{stylesheet}"></noscript>',
                )
                self.assertContains(
                    response, 'data-scripts-near=".catalog-expansion-banner, .catalog-seo-queries-section" '
                    'data-section-styles="#catalog-lower-styles"',
                )
                catalog_asset = (
                    FILLED_CATALOG_STYLES if route == "place_list" else "/static/css/pages/catalog_newest.css"
                )
                self.assertLess(html.index(catalog_asset), html.index(stylesheet))
                self.assertLess(html.index(stylesheet), html.index("/static/css/public_shell.css"))

    def test_catalog_navigation_buttons_only_request_styles_when_visible(self):
        asset = "/static/css/components/km_nav.css"
        home = self.client.get(reverse("home"))
        self.assertContains(home, asset, count=1)

        catalog = self.client.get(reverse("place_list"))
        self.assertContains(
            catalog, f'<template data-catalog-strip-nav-styles><link rel="stylesheet" href="{asset}"></template>',
            count=1,
        )
        self.assertContains(catalog, f'<noscript><link rel="stylesheet" href="{asset}"></noscript>', count=1)
        self.assertContains(catalog, asset, count=2)
        for name in ("place_new", "faq_page", "account_login"):
            with self.subTest(route=name):
                self.assertNotContains(self.client.get(reverse(name)), asset)

    def test_catalog_expansion_banner_follows_the_page_language(self):
        titles = (
            ("az", "Baza daim inkişaf edir və yeni məkanlarla zənginləşir"),
            ("ru", "База постоянно развивается и пополняется новыми местами"),
            ("en", "Our directory is actively growing and expanding"),
        )
        for language, title in titles:
            with self.subTest(language=language), override(language):
                self.assertContains(self.client.get(reverse("place_list")), title)

    def test_catalog_suggestion_styles_are_scoped_to_home_and_catalog_pages(self):
        home = "/static/css/pages/home_search_suggestions.css"
        catalog = "/static/css/pages/catalog_search_suggestions.css"
        for name, styles, stylesheet, other in (
            ("home", NATIVE_FIELD_STYLES, home, catalog),
            ("place_list", CATALOG_FILTER_STYLES, catalog, home),
        ):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, stylesheet, count=1)
                self.assertNotContains(response, other)
                html = response.content.decode(response.charset)
                self.assertIn(
                    f'<template data-search-suggestion-styles><link rel="stylesheet" href="{stylesheet}"></template>',
                    html,
                )
                self.assertLess(html.index(styles), html.index(stylesheet))
                self.assertLess(html.index(stylesheet), html.index("/static/css/components/km_card.css"))

        for url in (reverse("place_new"), self.place.get_absolute_url(), reverse("faq_page"), reverse("account_login")):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertNotContains(response, home)
                self.assertNotContains(response, catalog)

        for asset in ("home_redesign.css", "home_layout.css", "catalog_places.css"):
            css = Path(finders.find(f"css/pages/{asset}")).read_text(encoding="utf-8")
            self.assertNotIn(".home-search-autocomplete", css)
            self.assertNotIn(".catalog-search-dropdown", css)
        for stylesheet, selector, unrelated in (
            (home, ".hs-ac-item", ".kms-tile"),
            (catalog, ".kms-tile", ".hs-ac-item"),
        ):
            css = Path(finders.find(stylesheet.removeprefix("/static/"))).read_text(encoding="utf-8")
            self.assertIn(selector, css)
            self.assertNotIn(unrelated, css)
            self.assertIn("@keyframes kms-pop", css)
            self.assertIn("@keyframes kms-in", css)

    def test_home_guide_presentation_loads_before_the_slider_with_a_no_script_fallback(self):
        stylesheet = "/static/css/pages/home_guide_presentation.css"
        link = f'<link rel="stylesheet" href="{stylesheet}">'
        response = self.client.get(reverse("home"))
        self.assertContains(response, stylesheet, count=2)
        self.assertContains(response, f'<template id="home-guide-styles">{link}</template>', html=True)
        self.assertContains(response, f"<noscript>{link}</noscript>", html=True)
        self.assertContains(
            response,
            '<template data-scripts-near="[data-guide-slider]" data-section-styles="#home-guide-styles">'
            '<script defer src="/static/js/home_guide_slider.js"></script></template>',
            html=True,
        )

        presentation = Path(finders.find(stylesheet.removeprefix("/static/"))).read_text(encoding="utf-8")
        self.assertIn("@keyframes guide-card-float", presentation)
        for asset in ("home_layout_bundle.css", "home_layout_map_bundle.css"):
            initial = Path(finders.find(f"css/pages/{asset}")).read_text(encoding="utf-8")
            self.assertNotIn("@keyframes guide-card-float", initial)

    def test_home_scene_styles_load_on_approach_with_a_no_script_fallback(self):
        stylesheet = "/static/css/pages/home_scene_details.css"
        response = self.client.get(reverse("home"))
        self.assertContains(response, stylesheet, count=2)
        self.assertContains(
            response,
            '<template data-scripts-near="#how-it-works, #add-place" '
            'data-section-styles="#home-scene-layout-styles">'
            f'<link rel="stylesheet" href="{stylesheet}"></template>',
        )
        self.assertContains(response, f'<noscript><link rel="stylesheet" href="{stylesheet}"></noscript>')
        layout_url = "/static/css/pages/home_scene_layout.css"
        link = f'<link rel="stylesheet" href="{layout_url}">'
        self.assertContains(response, f'<template id="home-scene-layout-styles">{link}</template>')
        self.assertContains(response, f"<noscript>{link}</noscript>")
        self.assertContains(response, layout_url, count=2)
        self.assertNotContains(response, "/static/css/components/editorial_art.css")
        layout = Path(finders.find("css/pages/home_scene_layout.css")).read_text(encoding="utf-8")
        self.assertIn(".home-hiw-viewport {", layout)
        self.assertIn(".home-hiw-scene-link {", layout)
        self.assertNotIn(".home-hiw-mini-pin {", layout)
        self.assertIn(".home-join-card__stage {", layout)
        self.assertIn(".home-join-card__cta {", layout)
        self.assertNotIn(".home-join-stage__mini-card {", layout)

    def test_catalog_and_phone_scripts_receive_copy_in_the_response_language(self):
        for prefix, call, loading in (
            ("", "Zəng et", "Nəticələr yüklənir…"),
            ("/ru", "Позвонить", "Загружаем результаты…"),
            ("/en", "Call", "Loading results…"),
        ):
            with self.subTest(prefix=prefix):
                catalog = self.client.get(f"{prefix}/catalog/")
                for script_id, key, expected in (
                    ("km-phone-reveal-copy", "call", call),
                    ("km-catalog-search-copy", "loading", loading),
                ):
                    pattern = rf'<script id="{script_id}" type="application/json">([^<]+)</script>'.encode()
                    payloads = re.findall(pattern, catalog.content)
                    self.assertEqual(len(payloads), 1)
                    self.assertEqual(json.loads(payloads[0])[key], expected)

    def test_phone_reveal_assets_are_scoped_to_contact_controls(self):
        stylesheet = b"/static/css/components/phone_reveal.css"
        compact_stylesheet = b"/static/css/components/phone_reveal_compact.css"
        detail_stylesheet = b"/static/css/components/phone_reveal_detail.css"
        script = "/static/js/place_phone_reveal.js"
        SiteSettings.objects.filter(pk=self.cfg.pk).update(
            events_section_enabled=True, specialists_section_enabled=True,
        )
        self.client.force_login(get_user_model().objects.create_user(username="phone-styles"))
        home = self.client.get(reverse("home"))
        link = f'<link rel="stylesheet" href="{stylesheet.decode()}">'
        self.assertContains(home, 'data-places-rail')
        self.assertContains(home, f'<template id="home-phone-styles">{link}</template>')
        self.assertContains(home, f"<noscript>{link}</noscript>")
        self.assertContains(home, stylesheet.decode(), count=2)
        self.assertContains(home, script, count=1)
        self.assertContains(
            home, 'data-scripts-near="[data-places-rail]" '
            'data-section-styles="#home-phone-styles"',
        )
        for url, expected in (
            (reverse("place_list"), compact_stylesheet),
            (reverse("place_new"), stylesheet),
            (self.place.get_absolute_url(), detail_stylesheet),
            (reverse("account_favorites"), stylesheet),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, expected.decode(), count=1)
                self.assertContains(response, script, count=1)
                self.assertLess(
                    response.content.index(b"/static/css/public_shell.css"),
                    response.content.index(expected),
                )
                self.assertLess(
                    response.content.index(expected),
                    response.content.index(b"<template data-header-popover-styles>"),
                )

        for name in ("faq_page", "events_landing", "specialist_list", "account_dashboard"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertNotContains(response, stylesheet.decode())
                self.assertNotContains(response, script)

        for asset, has_detail_styles in ((stylesheet, False), (detail_stylesheet, True)):
            css = Path(finders.find(asset.decode().removeprefix("/static/"))).read_text(encoding="utf-8")
            self.assertEqual(".detail-contacts__row.km-phone-control" in css, has_detail_styles)
            self.assertEqual(".detail-mobile-bar .detail-cta--soft" in css, has_detail_styles)
            self.assertIn(".home-map-popup-phone-link.km-phone-control", css)

    def test_editor_form_states_are_scoped_to_the_editors(self):
        shared = "/static/css/components/states_bundle.css"
        background = "/static/css/bg_admin_background.css"
        editor = "/static/css/components/states_editor_bundle.css"
        SiteSettings.objects.filter(pk=self.cfg.pk).update(events_section_enabled=True, specialists_section_enabled=True)
        self.client.force_login(get_user_model().objects.create_user(username="editor-styles"))
        for name in ("home", "account_dashboard"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, shared, count=1)
                self.assertNotContains(response, background)
                self.assertNotContains(response, editor)
        for name, params in (
            ("place_list", {}), ("place_list", {"q": "no-matching-place"}),
            ("place_list", {"event_type": "temporary"}), ("place_new", {}),
        ):
            with self.subTest(name=name, params=params):
                response = self.client.get(reverse(name), params)
                self.assertNotContains(response, shared)
                self.assertNotContains(response, editor)
                self.assertContains(response, background, count=1)
        for name in ("owner_event_create", "specialist_workspace_proposal", "organization_workspace_create"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, editor, count=1)
                self.assertNotContains(response, shared)
                self.assertNotContains(response, background)
                self.assertLess(
                    response.content.index(editor.encode()),
                    response.content.index(b"/static/css/public_shell.css"),
                )

        for asset, has_editor_styles in ((shared, False), (editor, True)):
            css = Path(finders.find(asset.removeprefix("/static/"))).read_text(encoding="utf-8")
            self.assertEqual(".km-form-error-summary {" in css, has_editor_styles)
            self.assertEqual(".km-dropzone-error-box {" in css, has_editor_styles)
            self.assertIn(".km-state-card {", css)

    def test_map_fallback_styles_stay_with_the_detail_and_editor_assets(self):
        shared = Path(finders.find("css/components/states.css")).read_text(encoding="utf-8")
        self.assertNotIn(".km-map-fallback-card {", shared)
        self.assertNotIn(".km-map-btn {", shared)
        for name in ("states_place_bundle.css", "states_editor_bundle.css"):
            css = Path(finders.find(f"css/components/{name}")).read_text(encoding="utf-8")
            self.assertIn(".km-map-fallback-card {", css)
            self.assertIn(".km-map-btn {", css)
        detail = "/static/css/components/states_place_bundle.css"
        url = self.place.get_absolute_url()
        self.assertNotContains(self.client.get(url), detail)
        Place.objects.filter(pk=self.place.pk).update(lat=None, lng=None)
        fallback = self.client.get(url)
        self.assertContains(fallback, detail, count=1)
        self.assertContains(fallback, 'class="km-map-fallback-card"')
        SiteSettings.objects.filter(pk=self.cfg.pk).update(specialists_section_enabled=True)
        for name in ("home", "place_list", "specialist_list"):
            with self.subTest(name=name):
                self.assertNotContains(self.client.get(reverse(name)), detail)

    def test_legacy_wizard_styles_are_isolated_from_shared_pages(self):
        shared = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        page_styles = Path(finders.find("css/site_form_styles.css")).read_text(encoding="utf-8")
        legacy = Path(finders.find("css/pages/legacy_place_wizard.css")).read_text(encoding="utf-8")
        for selector in (
            ".km-preview-card {", ".km-verification-todo {", ".km-pricing-editor__guide {", ".ui-toggle {",
        ):
            with self.subTest(selector=selector):
                self.assertNotIn(selector, shared)
                self.assertNotIn(selector, page_styles)
                self.assertIn(selector, legacy)
        self.assertIn(".field-check {", page_styles)
        self.assertNotContains(self.client.get(reverse("home")), "/static/css/pages/legacy_place_wizard.css")

    def test_owner_tariff_styles_are_scoped_to_the_place_editor(self):
        stylesheet = b"/static/css/pages/legacy_owner_tariffs.css"
        owner = get_user_model().objects.create_user(username="tariff-styles")
        Place.objects.filter(pk=self.place.pk).update(owner=owner)
        self.client.force_login(owner)
        for url in ("/ru/account/places/create/?type=permanent&fresh=1", reverse("owner_place_edit", args=[self.place.pk])):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, stylesheet.decode(), count=1)
                self.assertLess(response.content.index(stylesheet), response.content.index(b"/static/css/public_base.css"))
        for name in ("home", "place_list", "account_dashboard", "account_favorites"):
            with self.subTest(name=name):
                self.assertNotContains(self.client.get(reverse(name)), stylesheet.decode())

    def test_auth_page_styles_use_one_bundle_on_each_auth_page(self):
        form_styles = b"/static/css/components/auth_forms_bundle.css"
        verify_styles = b"/static/css/pages/auth_verify_bundle.css"
        form_pages = ("account_login", "account_register", "password_reset", "password_reset_done", "password_reset_complete")
        auth_styles = dict.fromkeys(form_pages, form_styles)
        auth_styles["account_verify_email"] = verify_styles
        for name, stylesheet in auth_styles.items():
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertContains(response, stylesheet.decode(), count=1)
                self.assertNotContains(response, "/static/css/pages/auth_layout.css")
                self.assertLess(
                    response.content.index(b"/static/css/public_base.css"),
                    response.content.index(stylesheet),
                )

        for name in ("home", "place_list", "faq_page"):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                for stylesheet in (form_styles, verify_styles):
                    self.assertNotContains(response, stylesheet.decode())

    def test_seo_landing_styles_are_scoped_to_the_landing_page(self):
        stylesheet = "/static/css/pages/seo_landing.css"
        for prefix in ("/", "/ru/", "/en/"):
            with self.subTest(prefix=prefix):
                landing = self.client.get(f"{prefix}catalog/kruzhki-v-baku/")
                catalog = self.client.get(f"{prefix}catalog/")
                self.assertContains(landing, stylesheet)
                self.assertNotContains(catalog, stylesheet)
                self.assertLess(
                    landing.content.index(b"/static/css/public_base.css"),
                    landing.content.index(stylesheet.encode()),
                )

    def test_catalog_presents_each_place_once_for_map_and_list(self):
        from catalog.services.public_presentation import present

        displayed = []
        def record(obj, *args, **kwargs):
            if isinstance(obj, type(self.place)):
                displayed.append(obj.pk)
            return present(obj, *args, **kwargs)

        with patch("catalog.services.public_presentation.present", side_effect=record):
            response = self.client.get("/ru/catalog/")
        self.assertContains(response, "Детский парк")
        self.assertEqual(displayed.count(self.place.pk), 1)
