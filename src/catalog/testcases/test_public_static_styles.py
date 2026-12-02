import re
from gzip import decompress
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

    def test_admin_css_imports_rely_on_manifest_versioning(self):
        source = settings.BASE_DIR / "static/admin/css/kidsmap_admin.css"
        self.assertNotIn("?v=", source.read_text(encoding="utf-8"))

    def test_public_base_bundles_keep_the_stylesheet_order(self):
        for bundle, styles in (
            ("css/public_theme.css", ("css/tokens.css", "css/components/icons.css")),
            ("css/public_motion.css", ("css/motion.css", "css/components/motion_budget.css")),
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
                "css/pages/catalog_list_presentation_base.css",
                ("css/pages/catalog_polish.css", "css/pages/catalog_layout.css",
                 "css/pages/catalog_shared_empty.css", "css/pages/catalog_list_empty.css"),
            ),
        ):
            with self.subTest(bundle=bundle):
                expected = b"".join(Path(finders.find(name)).read_bytes() + b"\n" for name in styles)
                self.assertEqual(Path(finders.find(bundle)).read_bytes(), expected)

    def test_hidden_mobile_filter_details_are_in_the_filter_sheet(self):
        selector = ".page-place_list .mobile-filters-head h2::after"
        sheet = Path(finders.find("css/pages/catalog_filter_sheet.css")).read_text(encoding="utf-8")
        self.assertIn(selector, sheet)
        for bundle in ("catalog_places.css", "catalog_places_base.css"):
            initial = Path(finders.find(f"css/pages/{bundle}")).read_text(encoding="utf-8")
            self.assertNotIn(selector, initial)
            self.assertIn(".page-place_list .mobile-filters-backdrop[hidden]", initial)

    def test_catalog_site_styles_skip_rules_for_other_pages(self):
        full = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        catalogs = {}
        for asset in ("css/site_catalog.css", "css/site_newest.css"):
            with self.subTest(asset=asset):
                source = finders.find(asset)
                self.assertTrue(source, f"Missing catalog stylesheet {asset}")
                catalog = Path(source).read_text(encoding="utf-8")
                catalogs[asset] = catalog
                for selector in (".topbar", ".km-tree-dropdown", ".home-map", ".listing-placeholder-image"):
                    self.assertIn(f"{selector} {{", catalog)
                for selector in (
                    ".place-gallery__slide", ".home-map-catalog-link", ".faq-grid",
                    ".auth-panel", ".legal-document", ".pac-container",
                ):
                    self.assertIn(f"{selector} {{", full)
                    self.assertFalse(f"{selector} {{" in catalog, f"{selector} was included in {asset}")
        newest_rules = Path(finders.find("css/pages/catalog_newest_site.css")).read_text(encoding="utf-8")
        self.assertEqual(catalogs["css/site_newest.css"], catalogs["css/site_catalog.css"] + newest_rules + "\n")

    def test_registration_fields_are_in_the_auth_form_bundle(self):
        selector = ".register-field-input::placeholder"
        site = Path(finders.find("css/site.css")).read_text(encoding="utf-8")
        forms = Path(finders.find("css/components/auth_forms_bundle.css")).read_text(encoding="utf-8")
        self.assertNotIn(selector, site)
        self.assertIn(selector, forms)
        self.assertIn(".auth-field-error::before", site)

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
                self.assertEqual(decompress(style_path.with_suffix(".css.gz").read_bytes()), collected)
                self.assertEqual(public.read_bytes(), styles.encode())
                self.assertNotEqual(token_url, "tokens.css")
                self.assertEqual(
                    admin_path.read_bytes(),
                    admin.read_bytes().replace(b'"tokens.css"', f'url("{token_url}")'.encode()),
                )

                call_command("collectstatic", interactive=False, verbosity=0)
                self.assertEqual(static("css/pages/example.css"), stylesheet_url)
                self.assertEqual(style_path.read_bytes(), collected)
