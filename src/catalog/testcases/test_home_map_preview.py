import json
import re
from datetime import timedelta
from html import unescape
from pathlib import Path

from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.utils import timezone
from django.utils.translation import override
from PIL import Image

from catalog.models import Event, Place, SiteSettings
from catalog.testcases.utils import create_quality_place


@override_settings(GOOGLE_MAPS_API_KEY="map-preview-test", GOOGLE_MAPS_GEOCODING_API_KEY="offline-server")
class HomeMapPreviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.place = create_quality_place(name_az="Baku Place", lat=40.4, lng=49.8)

    def test_mappy_dialogue_uses_the_visible_page_language(self):
        cases = (
            ("", "Salam! Mən Mappy!", "Qıdığım gəlir!"),
            ("/ru", "Привет! Я Маппи!", "Щекотно!"),
            ("/en", "Hi! I’m Mappy!", "That tickles!"),
        )
        for prefix, greeting, tickle in cases:
            with self.subTest(prefix=prefix):
                response = self.client.get(f"{prefix}/")
                self.assertEqual(response.status_code, 200)
                html = response.content.decode(response.charset)
                payloads = re.findall(r'data-mappy-dialogue="([^"]+)"', html)
                self.assertEqual(len(payloads), 1)
                lines = json.loads(unescape(payloads[0]))
                self.assertEqual(len(lines), 12)
                self.assertEqual(lines["hello"], greeting)
                self.assertEqual(lines["tickle"], tickle)
                self.assertEqual(lines["zzz"], "Zzz…")

    def test_map_loader_receives_translated_copy_on_the_home_page(self):
        cases = (
            ("", "Mappy Azərbaycan xəritəsini açır…", "1 məkanı bölgələr üzrə düzürük…", "Naxçıvan"),
            ("/ru", "Mappy разворачивает карту Азербайджана…", "Расставляем 1 место по стране…", "Нахчыван"),
            ("/en", "Mappy is unfolding the Azerbaijan map…", "Pinning 1 place across Azerbaijan…", "Nakhchivan"),
        )
        for prefix, start, pins, nakhchivan in cases:
            with self.subTest(prefix=prefix):
                response = self.client.get(f"{prefix}/")
                self.assertEqual(response.status_code, 200)
                copy = self.map_loader_copy(response.content.decode(response.charset))
                self.assertEqual(len(copy["phrases"]), 5)
                self.assertEqual(copy["phrases"][0], start)
                self.assertEqual(copy["phrases"][2], pins)
                self.assertEqual(copy["labels"]["nakhchivan"], nakhchivan)

    def test_map_loader_count_preserves_zero_and_russian_plural_forms(self):
        cases = (
            (0, "Расставляем места по стране…"),
            (1, "Расставляем 1 место по стране…"),
            (2, "Расставляем 2 места по стране…"),
            (5, "Расставляем 5 мест по стране…"),
            (11, "Расставляем 11 мест по стране…"),
            (21, "Расставляем 21 место по стране…"),
            (22, "Расставляем 22 места по стране…"),
            (1500, "Расставляем 1500 мест по стране…"),
        )
        with override("ru"):
            for count, pins in cases:
                with self.subTest(count=count):
                    html = render_to_string("pages/includes/home_map_explorer.html", {"map_business_count": count})
                    self.assertEqual(self.map_loader_copy(html)["phrases"][2], pins)

    def map_loader_copy(self, html):
        copy = re.search(r'<script id="home-map-loader-copy" type="application/json">([^<]+)</script>', html)
        self.assertIsNotNone(copy)
        return json.loads(copy[1])

    def test_local_preview_is_reserved_before_the_rail_without_requesting_google_maps(self):
        for prefix, preview in (
            ("", "Azərbaycan xəritəsi"),
            ("/ru", "Карта Азербайджана"),
            ("/en", "Map of Azerbaijan"),
        ):
            with self.subTest(url=prefix + "/"):
                response = self.client.get(prefix + "/")
                html = response.content.decode()
                self.assertContains(
                    response,
                    '<img src="/static/img/azerbaijan-map-preview.webp" width="720" height="540" '
                    f'loading="lazy" decoding="async" fetchpriority="high" alt="{preview}">',
                    html=True,
                )
                self.assertNotContains(response, 'rel="preconnect" href="https://maps.googleapis.com"')
                self.assertNotContains(response, 'rel="preconnect" href="https://maps.gstatic.com"')
                self.assertContains(response, 'data-home-map-google-src="https://maps.googleapis.com/maps/api/js?')
                self.assertIn('key=map-preview-test', html)
                self.assertIn('&amp;auth_referrer_policy=origin"', html)
                self.assertNotIn('offline-server', html)
                self.assertLess(html.index('id="home-map-section"'), html.index("data-places-rail"))
                self.assertLess(html.index("js/home_map_bundle.js"), html.index("</head>"))
                map_trigger = ('<template data-scripts-near=".home-map-toolbar, #home-map" '
                               'data-section-styles="#home-event-visual-styles">')
                _, _, map_template = html.partition(map_trigger)
                map_template = map_template.partition("</template>")[0]
                self.assertNotIn("js/map_tools.js", html)
                self.assertEqual(map_template.count("js/home_map_bundle.js"), 1)
                self.assertContains(response, "css/pages/home_layout_map_bundle.css", count=1)
                self.assertNotContains(response, "css/pages/home_redesign.css")
                self.assertLess(
                    html.index("/static/css/pages/home_layout_map_bundle.css"),
                    html.index(map_trigger),
                )
                self.assertIn('href="/static/css/pages/home_map_results.css" data-section-optional', map_template)
                self.assertEqual(html.count("css/pages/home_map_results.css"), 1)
                self.assertContains(response, '<template id="home-map-base-styles"></template>', html=True)
                self.assertNotContains(response, "css/pages/home_map_fx.css")
                self.assertIn('data-home-map-overlay-css="/static/css/pages/home_map_overlays.css"', map_template)
                self.assertEqual(html.count("css/pages/home_map_overlays.css"), 1)
                self.assertIn(
                    'data-home-map-provider-css="/static/css/components/public_interactive_maps.css"', map_template,
                )
                self.assertEqual(html.count("css/components/public_interactive_maps.css"), 1)
                deferred_filters = (
                    '<template data-home-filter-styles><link rel="stylesheet" '
                    'href="/static/css/pages/home_map_filter_controls.css"></template>'
                )
                self.assertContains(response, deferred_filters, count=1)
                self.assertLess(html.index(deferred_filters), html.index("/static/css/components/km_native_fields.css"))
                self.assertNotContains(response, "/static/css/components/km_controls.css")
                self.assertNotContains(response, "output=embed")

    def test_home_map_age_menu_styles_are_only_in_the_optional_filter_bundle(self):
        path = finders.find("css/pages/home_map_filter_controls.css")
        stylesheet = Path(path).read_text()
        self.assertIn(".km-age-dropdown", stylesheet)
        for name in ("home_layout_bundle.css", "home_layout_map_bundle.css"):
            main_layout = Path(finders.find(f"css/pages/{name}")).read_text()
            self.assertNotIn(".km-age-dropdown", main_layout)

    def test_home_map_reset_highlight_is_in_the_deferred_results_styles(self):
        highlight = ".home-search-reset-btn:hover svg"
        results = Path(finders.find("css/pages/home_map_results.css")).read_text()
        initial = Path(finders.find("css/pages/home_layout_map_bundle.css")).read_text()
        self.assertIn(highlight, results)
        self.assertNotIn(highlight, initial)

    def test_public_map_selection_copy_uses_each_pages_language(self):
        for language, prefix, location, places, groups in (
            ("az", "", "Bu məkanda", ("1 məkan", "2 məkan", "5 məkan"), ("1 yer", "2 yer", "5 yer")),
            ("ru", "/ru", "В этой локации", ("1 место", "2 места", "5 мест"), ("1 место", "2 места", "5 мест")),
            ("en", "/en", "At this location", ("1 place", "2 places", "5 places"), ("1 place", "2 places", "5 places")),
        ):
            for suffix in ("/", "/catalog/"):
                path = prefix + suffix
                with self.subTest(path=path):
                    response = self.client.get(path)
                    match = re.search(
                        rb'<script id="km-public-map-copy" type="application/json">([^<]+)</script>', response.content,
                    )
                    self.assertIsNotNone(match)
                    copy = json.loads(match[1])
                    self.assertEqual(copy["language"], language)
                    self.assertEqual(copy["chooser"]["location"], location)
                    for key, expected in (("places", places), ("chooser", groups)):
                        forms = copy["counts"][key]
                        rendered = tuple(
                            forms[form].replace("{count}", str(number))
                            for form, number in (("one", 1), ("few", 2), ("many", 5))
                        )
                        self.assertEqual(rendered, expected)

    @override_settings(GOOGLE_MAPS_API_KEY="")
    def test_home_map_places_and_event_counts_render_without_google_maps(self):
        settings = SiteSettings.get_solo()
        settings.events_section_enabled = True
        settings.save(update_fields=["events_section_enabled"])
        start = timezone.now() + timedelta(hours=2)
        event = Event.objects.create(
            name="Synthetic map event",
            name_az="Sintetik xəritə tədbiri",
            name_ru="Синтетическое событие карты",
            name_en="Synthetic map event",
            category=self.place.category,
            status=Event.STATUS_PUBLISHED,
            start_datetime=start,
            end_datetime=start + timedelta(hours=1),
            venue_snapshot={"lat": "40.4", "lng": "49.8", "address": "Synthetic venue"},
        )
        for index, (state, venue, occurrence) in enumerate((
            (Event.STATUS_PUBLISHED, {"address": "Address only"}, ""),
            (Event.STATUS_PUBLISHED, event.venue_snapshot, "cancelled"),
            (Event.STATUS_DRAFT, event.venue_snapshot, ""),
        )):
            Event.objects.create(
                name=f"Synthetic event without map access {index}",
                category=self.place.category,
                status=state,
                start_datetime=start,
                end_datetime=start + timedelta(hours=1),
                venue_snapshot=venue,
                occurrence_state=occurrence or event.occurrence_state,
            )
        for path, caption, nouns in (
            ("/", "Burada afişa", ("tədbir", "tədbir", "tədbir")),
            ("/ru/", "Афиша здесь", ("событие", "события", "событий")),
            ("/en/", "Events here", ("event", "events", "events")),
        ):
            with self.subTest(path=path):
                page = self.client.get(path)
                endpoint = path + "api/events/map/"
                self.assertContains(page, f'data-home-map-events-url="{endpoint}"')
                self.assertContains(page, '<b data-home-map-event-count>1</b>')
                self.assertNotContains(page, 'id="home-map-events"')
                response = self.client.get(endpoint)
                self.assertEqual(response.status_code, 200)
                language = path.strip("/") or "az"
                self.assertEqual(response.headers["Content-Language"], language)
                self.assertIn("noindex", response.headers["X-Robots-Tag"])
                self.assertEqual([point["id"] for point in response.json()["points"]], [event.pk])
                point = response.json()["points"][0]
                self.assertEqual(point["name"], event.name_i18n(language))
                self.assertEqual((point["lat"], point["lng"]), (40.4, 49.8))
                match = re.search(
                    rb'<script id="km-public-map-copy" type="application/json">([^<]+)</script>', page.content,
                )
                self.assertIsNotNone(match)
                copy = json.loads(match[1])
                self.assertNotIn("chooser", copy)
                self.assertEqual(copy["events"]["here"], caption)
                self.assertEqual(
                    tuple(copy["counts"]["events"][form] for form in ("one", "few", "many")),
                    tuple("{count} " + noun for noun in nouns),
                )
        self.assertNotContains(self.client.get("/ru/catalog/"), 'id="km-public-map-copy"')
        settings.events_section_enabled = False
        settings.save(update_fields=["events_section_enabled"])
        self.assertNotContains(self.client.get("/ru/"), "data-home-map-events-url")
        self.assertEqual(self.client.get("/ru/api/events/map/").json(), {"points": []})

    def test_home_without_coordinates_keeps_catalog_link_and_skips_map_assets(self):
        Place.objects.filter(pk=self.place.pk).update(lat=None, lng=None)
        response = self.client.get("/ru/")
        self.assertContains(response, 'class="home-hero-map-link" href="/ru/catalog/"')
        self.assertNotContains(response, 'id="home-map-section"')
        self.assertContains(response, 'css/pages/home_layout_bundle.css', count=1)
        self.assertNotContains(response, "css/pages/home_redesign.css")
        self.assertNotContains(response, 'css/pages/home_layout_map_bundle.css')
        self.assertNotContains(response, 'css/pages/home_map_results.css')
        self.assertNotContains(response, 'data-home-filter-styles')

    def test_home_gallery_loads_the_hero_and_photo_stack_together(self):
        response = self.client.get("/ru/")
        gallery_css = "/static/css/pages/home_hero_gallery.css"
        self.assertContains(response, gallery_css, count=1)
        for path in ("css/components/photo_stack.css", "css/pages/home_hero.css",
                     "css/pages/home_hero_stage.css", "css/pages/home_hero_stack.css"):
            self.assertNotContains(response, path)
        html = response.content.decode()
        self.assertLess(html.index(gallery_css), html.index("/static/css/public_shell.css"))

    def test_catalog_sdk_configuration_is_inert_until_the_map_opens(self):
        response = self.client.get("/ru/catalog/")
        self.assertEqual(response.headers["Referrer-Policy"], "same-origin")
        html = response.content.decode()
        self.assertNotRegex(html, r'<script\b[^>]*\ssrc="https://maps\.googleapis\.com/maps/api/js\?')
        sdk = re.search(r'data-catalog-google-src="(https://maps\.googleapis\.com/maps/api/js\?[^"]+)"', html)
        self.assertIsNotNone(sdk)
        self.assertIn('key=map-preview-test', sdk[1])
        self.assertIn('language=ru', sdk[1])
        self.assertIn('auth_referrer_policy=origin', sdk[1])
        self.assertNotIn('offline-server', sdk[1])

    def test_public_place_sdk_sends_only_the_site_origin(self):
        response = self.client.get(self.place.get_absolute_url())
        self.assertEqual(response.headers["Referrer-Policy"], "same-origin")
        sdk = re.search(
            r'<script\b[^>]*\ssrc="https://maps\.googleapis\.com/maps/api/js\?[^>]*>',
            response.content.decode(),
        )
        self.assertIsNotNone(sdk)
        self.assertIn('referrerpolicy="strict-origin"', sdk[0])
        self.assertIn('auth_referrer_policy=origin', sdk[0])
        self.assertNotIn('offline-server', sdk[0])

    @override_settings(GOOGLE_MAPS_API_KEY="")
    def test_a_geocoding_only_key_does_not_enable_or_enter_the_browser_sdk(self):
        for url in ("/", "/ru/catalog/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertNotContains(response, "offline-server")
                self.assertNotContains(response, "https://maps.googleapis.com/maps/api/js?")

    def test_preview_image_matches_intrinsic_dimensions_and_budget(self):
        path = finders.find("img/azerbaijan-map-preview.webp")
        self.assertIsNotNone(path)
        self.assertLessEqual(Path(path).stat().st_size, 14_428)
        with Image.open(path) as image:
            self.assertEqual((image.format, image.size), ("WEBP", (720, 540)))

    def test_map_popup_styles_load_with_the_interactive_map(self):
        shared_css = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        overlay_css = Path(finders.find("css/pages/home_map_overlays.css")).read_text(encoding="utf-8")
        for selector in (".home-map-popup", ".home-map-popup-body", ".home-map-popup-age-note"):
            with self.subTest(selector=selector):
                self.assertNotIn(f"{selector} {{", shared_css)
                self.assertIn(f"{selector} {{", overlay_css)

    def test_native_popup_styles_load_with_the_provider_bundle(self):
        shared_css = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        bundle = Path(finders.find("css/components/public_interactive_maps.css")).read_text(
            encoding="utf-8",
        )
        for selector in (".gm-style .gm-style-iw-d", ".leaflet-popup-close-button"):
            with self.subTest(selector=selector):
                self.assertFalse(f"{selector} {{" in shared_css, "Native popup CSS shipped on every page")
                self.assertIn(f"{selector} {{", bundle)

    def test_catalog_google_map_uses_its_own_card_without_native_popup_styles(self):
        catalog = Path(finders.find("css/pages/catalog_map.css")).read_text(encoding="utf-8")
        cards = Path(finders.find("css/pages/catalog_map_cards.css")).read_text(encoding="utf-8")
        explorer = Path(finders.find("css/components/public_interactive_maps.css")).read_text(encoding="utf-8")
        detail = Path(finders.find("css/components/google_maps.css")).read_text(encoding="utf-8")
        self.assertIn(".catalog-map-mobile-sheet", catalog)
        self.assertNotIn(".catalog-map-venue::-webkit-scrollbar", catalog)
        self.assertIn(".catalog-map-desktop-card .catalog-map-members::-webkit-scrollbar", cards)
        self.assertIn("#home-map .gm-style-iw-d::-webkit-scrollbar-thumb {", explorer)
        for styles in (explorer, detail):
            self.assertNotIn(".catalog-map-mobile-sheet", styles)
            self.assertNotIn(".catalog-map-venue::-webkit-scrollbar", styles)
        for selector in (".gm-style-iw-c", ".gm-style-iw-chr", "@keyframes km-popup-spring-in"):
            with self.subTest(selector=selector):
                self.assertNotIn(selector, catalog)
                self.assertNotIn(selector, cards)
                self.assertIn(selector, explorer)
                self.assertIn(selector, detail)

    def test_map_motion_styles_load_with_the_explorer(self):
        preview_css = Path(finders.find("css/pages/home_map_fx.css")).read_text(encoding="utf-8")
        overlay_css = Path(finders.find("css/pages/home_map_overlays.css")).read_text(encoding="utf-8")
        self.assertIn("#home-map {", preview_css)
        self.assertIn(".home-map-head h2::after {", preview_css)
        for selector in (".kmfx-expand", ".kmfx-close", ".kmfx-expanded .home-explorer-workspace"):
            with self.subTest(selector=selector):
                self.assertNotIn(f"{selector} {{", preview_css)
                self.assertIn(f"{selector} {{", overlay_css)

    def test_map_loader_animation_is_outside_the_initial_stylesheet(self):
        response = self.client.get("/ru/")
        self.assertContains(response, 'data-home-map-loader-css="/static/css/pages/home_map_loader.css"', count=1)
        initial = Path(finders.find("css/pages/home_layout_map_bundle.css")).read_text(encoding="utf-8")
        self.assertNotIn(".kmfx-loader", initial)
        self.assertIn(".home-map-preview {", initial)
        loader = Path(finders.find("css/pages/home_map_loader.css")).read_text(encoding="utf-8")
        self.assertIn(".kmfx-loader {", loader)

    def test_leaflet_pin_and_cluster_styles_load_with_the_interactive_map(self):
        shared_css = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        bundle = finders.find("css/components/public_interactive_maps.css")
        self.assertIsNotNone(bundle)
        provider_css = Path(bundle).read_text(encoding="utf-8")
        for selector in (".custom-map-pin", ".kidsmap-map-cluster"):
            with self.subTest(selector=selector):
                self.assertNotIn(f"{selector} {{", shared_css)
                self.assertIn(f"{selector} {{", provider_css)
