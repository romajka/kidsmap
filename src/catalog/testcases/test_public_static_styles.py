import re
from gzip import compress, decompress
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.templatetags.static import static
from django.test import SimpleTestCase, override_settings


class PublicStaticStylesTests(SimpleTestCase):
    def test_template_static_urls_rely_on_manifest_versioning(self):
        template_dirs = ("templates", "src/templates", "src/catalog/templates", "src/moderation_appeals/templates")
        manual_version = re.compile(r"{%\s*static\s+[^%]+%}\?v=")
        offenders = [
            path.relative_to(settings.BASE_DIR).as_posix()
            for directory in template_dirs
            for path in sorted((settings.BASE_DIR / directory).rglob("*.html"))
            if manual_version.search(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(offenders, [])

    def test_review_feedback_reuses_the_stylesheet_already_loaded_on_each_page(self):
        shared = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        self.assertNotIn(".flash-message {", shared)
        fragment = Path(finders.find("css/components/flash_messages.css")).read_bytes()
        for asset in ("detail.css", "site_reviews.css", "specialist_profile_visuals.css",
                      "specialist_profile_visuals_map.css"):
            with self.subTest(asset=asset):
                bundle = Path(finders.find(f"css/pages/{asset}")).read_bytes()
                self.assertTrue(bundle.startswith(fragment))

    def test_admin_css_imports_rely_on_manifest_versioning(self):
        source = settings.BASE_DIR / "static/admin/css/kidsmap_admin.css"
        self.assertNotIn("?v=", source.read_text(encoding="utf-8"))

    def test_help_pages_bundle_the_shared_hero_badge_once(self):
        for page in ("faq", "contacts", "review_rules", "legal"):
            with self.subTest(page=page):
                asset = f"css/pages/{page}_bundle.css"
                bundle_path = finders.find(asset)
                self.assertIsNotNone(bundle_path)
                bundle = Path(bundle_path).read_text(encoding="utf-8")
                template = settings.BASE_DIR / f"src/catalog/templates/pages/{page}.html"
                self.assertIn(asset, template.read_text(encoding="utf-8"))
                self.assertEqual(bundle.count(".faq-hero-ping-dot span {"), 1)
                self.assertEqual(bundle.count("@keyframes faqPing"), 1)
                self.assertIn("background: var(--km-hero-badge-surface);", bundle)

    def test_public_base_bundles_keep_the_stylesheet_order(self):
        for bundle, styles in (
            (
                "css/public_theme.css",
                (
                    "css/tokens.css", "css/components/icons.css", "css/icon_font.css",
                    "css/components/auth_navigation.css",
                ),
            ),
            (
                "css/public_theme_home.css",
                (
                    "css/tokens.css", "css/components/icons.css", "css/icon_font_home.css",
                    "css/components/auth_navigation.css",
                ),
            ),
            (
                "css/public_theme_guides.css",
                (
                    "css/tokens.css", "css/components/icons.css", "css/icon_font_guides.css",
                    "css/components/auth_navigation.css",
                ),
            ),
            (
                "css/public_theme_events.css",
                (
                    "css/tokens.css", "css/components/icons.css", "css/icon_font_events.css",
                    "css/components/auth_navigation.css",
                ),
            ),
            (
                "css/public_theme_subset.css",
                (
                    "css/tokens.css", "css/components/icons.css", "css/icon_font_subset.css",
                    "css/components/auth_navigation.css",
                ),
            ),
            (
                "css/components/states_bundle.css",
                ("css/components/states.css", "css/bg_admin_background.css"),
            ),
            (
                "css/components/states_place_bundle.css",
                ("css/components/states.css", "css/components/map_fallback.css", "css/bg_admin_background.css"),
            ),
            (
                "css/components/states_editor_bundle.css",
                (
                    "css/components/states.css", "css/components/map_fallback.css",
                    "css/components/editor_form_states.css", "css/bg_admin_background.css",
                ),
            ),
            ("css/public_base.css", ("css/core.css", "css/site.css")),
            (
                "css/public_shell.css",
                (
                    "css/pages/doodle_background.css", "css/motion.css", "css/components/motion_budget.css",
                    "css/components/header.css",
                ),
            ),
            (
                "css/pages/home_layout_bundle.css",
                ("css/pages/home_redesign.css", "css/pages/home_search.css", "css/pages/home_layout.css"),
            ),
            (
                "css/pages/home_layout_map_bundle.css",
                ("css/pages/home_redesign.css", "css/pages/home_search.css", "css/pages/home_layout.css",
                 "css/pages/home_map_explorer.css", "css/pages/home_map_fx.css"),
            ),
            (
                "css/pages/home_hero.css",
                (
                    "css/components/mappy_home.css", "css/pages/home_refresh.css",
                    "css/pages/home_hero_stage.css", "css/pages/home_hero_stack.css",
                ),
            ),
            (
                "css/pages/home_hero_gallery.css",
                (
                    "css/components/mappy_home.css", "css/pages/home_refresh.css",
                    "css/components/photo_stack.css",
                    "css/pages/home_hero_stage.css", "css/pages/home_hero_stack.css",
                ),
            ),
            (
                "css/components/photo_viewer.css",
                ("css/components/photo_stack_viewer.css", "css/components/photo_viewer_controls.css"),
            ),
            (
                "css/pages/place_poster.css",
                (
                    "css/components/photo_stack.css", "css/components/photo_stack_viewer.css",
                    "css/components/photo_viewer_controls.css",
                    "css/pages/place_poster_content.css",
                ),
            ),
            (
                "css/pages/catalog_filled.css",
                ("css/pages/catalog_shared_base.css", "css/pages/catalog_list_base.css",
                 "css/pages/catalog_shared_cards.css", "css/pages/catalog_list_cards.css",
                 "css/pages/catalog_polish.css", "css/pages/catalog_layout.css",
                 "css/pages/catalog_list_card_summary.css", "css/pages/catalog_list_card_layout.css",
                 "css/pages/catalog_list_place_cards.css", "css/components/pagination.css"),
            ),
            (
                "css/pages/catalog_places.css",
                ("css/pages/catalog_shared_base.css", "css/pages/catalog_list_base.css",
                 "css/pages/catalog_shared_cards.css", "css/pages/catalog_list_cards.css"),
            ),
            (
                "css/pages/catalog_places_base.css",
                ("css/pages/catalog_shared_base.css", "css/pages/catalog_list_base.css"),
            ),
            (
                "css/pages/catalog_places_cards.css",
                ("css/pages/catalog_shared_cards.css", "css/pages/catalog_list_cards.css"),
            ),
            (
                "css/pages/catalog_newest.css",
                ("css/pages/catalog_shared_base.css", "css/pages/catalog_newest_layout.css",
                 "css/pages/catalog_shared_empty.css", "css/pages/catalog_shared_cards.css"),
            ),
            (
                "css/pages/catalog_list_presentation.css",
                (
                    "css/pages/catalog_polish.css", "css/pages/catalog_layout.css",
                    "css/pages/catalog_list_card_summary.css", "css/pages/catalog_list_card_layout.css",
                    "css/pages/catalog_list_place_cards.css",
                ),
            ),
            (
                "css/pages/catalog_event_presentation.css",
                ("css/pages/catalog_polish.css", "css/pages/catalog_layout.css", "css/pages/catalog_list_card_layout.css"),
            ),
            (
                "css/pages/catalog_event_badges.css",
                ("css/components/temporary_event_badge.css", "css/pages/catalog_event_card_badges.css"),
            ),
            (
                "css/pages/catalog_list_presentation_base.css",
                ("css/pages/catalog_polish.css", "css/pages/catalog_layout.css",
                 "css/pages/catalog_shared_empty.css", "css/pages/catalog_list_empty.css"),
            ),
        ):
            with self.subTest(bundle=bundle):
                expected = b"".join(Path(finders.find(name)).read_bytes() + b"\n" for name in styles)
                path = finders.find(bundle)
                self.assertIsNotNone(path)
                self.assertEqual(Path(path).read_bytes(), expected)

    def test_icon_font_bundles_use_their_own_font_and_suppress_fallback_text(self):
        for bundle, font in (
            ("public_theme.css", "MaterialSymbolsRounded.woff2"),
            ("public_theme_home.css", "MaterialSymbolsRounded-Home.woff2"),
            ("public_theme_guides.css", "MaterialSymbolsRounded-Guides.woff2"),
            ("public_theme_events.css", "MaterialSymbolsRounded-Events.woff2"),
            ("public_theme_subset.css", "MaterialSymbolsRounded-Public.woff2"),
        ):
            with self.subTest(bundle=bundle):
                source = Path(finders.find(f"css/{bundle}")).read_text(encoding="utf-8")
                self.assertEqual(re.findall(r"\.\./fonts/(MaterialSymbolsRounded[^\"]*\.woff2)", source), [font])
                self.assertIn("html:not(.km-icons-ready) .material-symbols-rounded", source)

    def test_catalog_chooser_styles_load_separately_from_map_pins(self):
        catalog = Path(finders.find("css/pages/catalog_map.css")).read_text(encoding="utf-8")
        chooser = Path(finders.find("css/components/google_map_chooser.css")).read_text(encoding="utf-8")
        home = Path(finders.find("css/components/public_interactive_maps.css")).read_text(encoding="utf-8")
        self.assertIn(".kidsmap-marker-button {", catalog)
        self.assertNotIn(".kidsmap-map-chooser__thumb-box {", catalog)
        self.assertIn(".kidsmap-map-chooser__thumb-box {", chooser)
        self.assertIn(".kidsmap-map-chooser__thumb-box {", home)

    def test_catalog_map_cards_and_contacts_have_their_own_styles(self):
        catalog = Path(finders.find("css/pages/catalog_map.css")).read_text(encoding="utf-8")
        cards = Path(finders.find("css/pages/catalog_map_cards.css")).read_text(encoding="utf-8")
        phone = Path(finders.find("css/components/phone_reveal_group.css")).read_text(encoding="utf-8")
        self.assertNotIn(".catalog-map-card-shell {", catalog)
        self.assertNotIn(".km-phone-group {", catalog)
        self.assertIn(".catalog-map-card-shell {", cards)
        for removed in (".catalog-map-card-handle", ".catalog-map-card-action.is-icon"):
            self.assertNotIn(removed, cards)
        self.assertIn(".km-phone-group {", phone)

    def test_hidden_mobile_filter_details_are_in_the_filter_sheet(self):
        selector = ".page-place_list .mobile-filters-head h2::after"
        sheet = Path(finders.find("css/pages/catalog_filter_sheet.css")).read_text(encoding="utf-8")
        self.assertIn(selector, sheet)
        for bundle in ("catalog_places.css", "catalog_places_base.css"):
            initial = Path(finders.find(f"css/pages/{bundle}")).read_text(encoding="utf-8")
            self.assertNotIn(selector, initial)
            self.assertIn(".page-place_list .mobile-filters-backdrop[hidden]", initial)

    def test_shared_site_styles_skip_page_specific_rules(self):
        shared = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        for selector in (".topbar", ".km-tree-dropdown", ".home-map", ".listing-placeholder-image"):
            self.assertIn(f"{selector} {{", shared)
        for stylesheet, selectors in (
            ("css/pages/detail.css", (".place-gallery__slide",)),
            ("css/pages/home_redesign.css", (".home-map-catalog-link",)),
            ("css/pages/seo_landing.css", (".faq-grid",)),
            ("css/pages/legacy_reviews.css", (".review-star",)),
            ("css/pages/legal.css", (".legal-document",)),
            ("css/site_form_styles.css", (".auth-panel", ".pac-container")),
        ):
            with self.subTest(stylesheet=stylesheet):
                source = Path(finders.find(stylesheet)).read_text(encoding="utf-8")
                for selector in selectors:
                    self.assertFalse(f"{selector} {{" in shared, f"{selector} was in the shared stylesheet")
                    self.assertIn(f"{selector} {{", source)

    def test_legacy_card_and_countdown_styles_are_scoped_to_their_views(self):
        shared = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        for asset, selectors in (
            ("pages/catalog_newest_site.css", (".card-trust-badges", ".rating-row", ".card-cta-row", ".cta-btn")),
            ("pages/detail.css", (".detail-like-form",)),
            ("components/temporary_event_badge.css", (".temporary-event-badge", ".temporary-event-badge__icon")),
            ("components/review_stars.css", (".rating-stars",)),
            ("pages/event_public.css", (".event-detail-gallery",)),
        ):
            with self.subTest(asset=asset):
                stylesheet = finders.find(f"css/{asset}")
                self.assertIsNotNone(stylesheet)
                content = Path(stylesheet).read_text(encoding="utf-8")
                for selector in selectors:
                    self.assertNotIn(f"{selector} {{", shared)
                    self.assertIn(f"{selector} {{", content)

    def test_page_specific_hero_and_geocoding_rules_are_outside_shared_css(self):
        shared = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        for stylesheet, selectors in (
            ("css/pages/add_place.css", (".business-title-mobile", ".business-title-desktop")),
            ("css/pages/site_reviews.css", (".mobile-page-hero-actions",)),
            ("css/pages/contacts.css", (".page-contacts .contacts-hero-lead",)),
            ("css/site_form_styles.css", (".km-map-geocoding-status",)),
        ):
            source = Path(finders.find(stylesheet)).read_text(encoding="utf-8")
            for selector in selectors:
                with self.subTest(stylesheet=stylesheet, selector=selector):
                    self.assertNotIn(f"{selector} {{", shared)
                    self.assertIn(f"{selector} {{", source)

    def test_catalog_filter_layout_is_scoped_to_catalog_bundles(self):
        catalog_selectors = (".mobile-quick-filter {", ".event-type-option {")
        shared_selectors = (".desktop-category-chip {", ".mobile-category-chip {", ".active-filter-chip {")
        shared = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        for selector in (*catalog_selectors, *shared_selectors):
            self.assertNotIn(selector, shared)
        for asset in ("catalog_places.css", "catalog_places_base.css"):
            with self.subTest(asset=asset):
                source = Path(finders.find(f"css/pages/{asset}")).read_text(encoding="utf-8")
                for selector in (*catalog_selectors, *shared_selectors):
                    self.assertIn(selector, source)
        for asset in ("catalog_newest.css", "catalog_newest_base.css"):
            with self.subTest(asset=asset):
                source = Path(finders.find(f"css/pages/{asset}")).read_text(encoding="utf-8")
                for selector in shared_selectors:
                    self.assertIn(selector, source)
                for selector in catalog_selectors:
                    self.assertNotIn(selector, source)

    def test_catalog_range_inputs_use_the_shared_slider_layout(self):
        catalog = Path(finders.find("css/pages/catalog_filled.css")).read_text(encoding="utf-8")
        controls = Path(finders.find("css/components/km_controls_catalog_bundle.css")).read_text(encoding="utf-8")
        self.assertNotIn(".page-place_list .range-filter-track {", catalog)
        self.assertNotIn(".page-place_list .range-slider:focus {", catalog)
        self.assertNotIn(".page-place_list .range-slider:active {", catalog)
        self.assertIn(".kmr-host:not(#kmc-a):not(#kmc-b) > input", controls)
        self.assertIn(".kmr__thumb.is-focus {", controls)

    def test_catalog_map_button_uses_the_shared_view_switcher(self):
        for asset in ("catalog_filled.css", "catalog_places.css", "catalog_places_base.css", "catalog_newest.css"):
            with self.subTest(asset=asset):
                path = finders.find(f"css/pages/{asset}")
                self.assertNotIn(".results-map-toggle", Path(path).read_text(encoding="utf-8"))
        controls = Path(finders.find("css/components/km_controls_catalog_bundle.css")).read_text(encoding="utf-8")
        self.assertIn(".results-view-btn", controls)
        self.assertIn(".results-map-count", controls)

    def test_catalog_sort_select_only_has_hidden_field_layout(self):
        shared = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        self.assertNotIn(".results-toolbar-sort-select", shared)
        for asset in ("catalog_filled.css", "catalog_places.css", "catalog_places_base.css"):
            with self.subTest(asset=asset):
                styles = Path(finders.find(f"css/pages/{asset}")).read_text(encoding="utf-8")
                self.assertNotIn(".results-toolbar-sort-select {", styles)
                self.assertIn(".results-toolbar-sort-select.visually-hidden", styles)

    def test_registration_fields_are_in_the_auth_form_bundle(self):
        selector = ".register-field-input::placeholder"
        site = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        page_styles = Path(finders.find("css/site_form_styles.css")).read_text(encoding="utf-8")
        forms = Path(finders.find("css/components/auth_forms_bundle.css")).read_text(encoding="utf-8")
        self.assertNotIn(selector, site)
        self.assertNotIn(selector, page_styles)
        self.assertIn(selector, forms)
        self.assertIn(".auth-field-error::before", page_styles)

    def test_collectstatic_minifies_public_css_before_hashing(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "sources"
            static_root = root / "collected"
            public = source / "css/pages/example.css"
            admin = source / "admin/css/example.css"
            admin_tokens = source / "admin/css/tokens.css"
            svg = source / "css/illustration.svg"
            for path in (public, admin):
                path.parent.mkdir(parents=True)

            selector = 'form :is(input[type=text], input[type="url"], input[type=email])'
            styles = (
                f"/*! License */\n/* Readable source comment. */\n{selector} {{ min-height: 44px; }}\n"
                + "".join(
                    f'.demo-{index} {{\n    width: calc(100% - 2px);\n    background: url("../illustration.svg");\n}}\n'
                    for index in range(24)
                )
                + "".join(
                    f"#results .place-card:nth-child({index}) .schedule {{ "
                    f"margin: 0 {2 + index % 7}px; display: grid; grid-template-columns: 1em auto; gap: 4px; }}\n"
                    for index in range(90)
                )
            )
            public.write_bytes(styles.encode())
            admin_tokens.write_bytes(b':root { --accent: green; }\n')
            admin.write_bytes(b'@import "tokens.css";\n.dashboard { color: var(--accent); }\n')
            svg.write_bytes(b'<svg xmlns="http://www.w3.org/2000/svg"/>')

            with override_settings(
                DEBUG=False,
                STATICFILES_DIRS=[source],
                STATICFILES_FINDERS=["django.contrib.staticfiles.finders.FileSystemFinder"],
                STATIC_ROOT=static_root,
                STORAGES={"staticfiles": {"BACKEND": "config.static_styles.PublicStaticFilesStorage"}},
            ):
                call_command("collectstatic", interactive=False, verbosity=0)
                stylesheet_url = static("css/pages/example.css")
                style_path = static_root / stylesheet_url.removeprefix("/static/")
                collected = style_path.read_bytes()
                svg_path = static("css/illustration.svg").removeprefix("/static/css/")
                admin_path = static_root / static("admin/css/example.css").removeprefix("/static/")
                token_url = static("admin/css/tokens.css").removeprefix("/static/admin/css/")

                self.assertNotEqual(stylesheet_url, "/static/css/pages/example.css")
                self.assertLess(len(collected), len(styles.encode()))
                self.assertIn(b"/*! License */", collected)
                self.assertNotIn(b"Readable source comment", collected)
                self.assertIn(b"calc(100% - 2px)", collected)
                self.assertIn(selector.replace(", ", ",").encode(), collected)
                self.assertIn(f'url("../{svg_path}")'.encode(), collected)
                gzip_bytes = style_path.with_suffix(".css.gz").read_bytes()
                self.assertEqual(decompress(gzip_bytes), collected)
                self.assertLess(len(gzip_bytes), len(compress(collected, compresslevel=9, mtime=0)))
                self.assertEqual(public.read_bytes(), styles.encode())
                self.assertNotEqual(token_url, "tokens.css")
                self.assertEqual(
                    admin_path.read_bytes(),
                    admin.read_bytes().replace(b'"tokens.css"', f'url("{token_url}")'.encode()),
                )

                call_command("collectstatic", interactive=False, verbosity=0)
                self.assertEqual(static("css/pages/example.css"), stylesheet_url)
                self.assertEqual(style_path.read_bytes(), collected)
