from pathlib import Path

from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import SimpleTestCase

from catalog.templatetags.kidsmap_map import compact_catalog_layout


class CompactCatalogLayoutTests(SimpleTestCase):
    def test_compacts_indented_attributes_without_changing_values_or_text(self):
        source = '<input\n  title="Line one\n  line two"\n  data-example=\'x > y\'\n>\n  <span>keep  this</span>'
        expected = '<input title="Line one\n  line two" data-example=\'x > y\' > <span>keep  this</span>'
        self.assertEqual(compact_catalog_layout(source), expected)

    def test_preserves_script_style_pre_textarea_and_comments(self):
        for fragment in (
            '<script type="application/json">{"description": "<div>\n  value"}</script>',
            '<style>\n  p::before { content: "  "; }\n</style>',
            '<pre>\n  <span>  value</span>\n</pre>',
            '<textarea>\n  value\n</textarea>',
            '<!--\n  <div>\n-->',
        ):
            with self.subTest(fragment=fragment):
                self.assertEqual(compact_catalog_layout(f'<section>\n{fragment}\n</section>'),
                                 f'<section> {fragment} </section>')



class CategoryVisualIconDeliveryTests(SimpleTestCase):
    def test_svg_reference_is_emitted_once(self):
        url = "/media/category_icons/art.svg"
        html = render_to_string("catalog/includes/category_visual_icon.html", {
            "icon_file_url": url,
            "icon_is_svg": True,
        })
        self.assertEqual(html.count(url), 1)
        self.assertIn(f'''class="category-visual-icon" style="--km-mask:url('{url}')"''', html)
        self.assertNotIn("<img", html)


class CatalogDistrictDeliveryTests(SimpleTestCase):
    def test_district_options_keep_labels_and_values_without_optional_end_tags(self):
        html = render_to_string("catalog/includes/list_filters.html", {
            "is_new_page": True,
            "district_options": [
                {"value": "baku_yasamal", "label": "Yasamal", "label_with_count": "Yasamal (2)"},
                {"value": "baku_khatai", "label": "Khatai", "label_with_count": "Khatai (1)"},
            ],
            "selected": {"district": "baku_yasamal"},
        })
        html = compact_catalog_layout(html)
        self.assertIn('selected >Yasamal (2)<option value="baku_khatai"', html)
        self.assertIn('>Khatai (1)</select>', html)


class CatalogShortcutDeliveryTests(SimpleTestCase):
    def test_catalog_shortcuts_keep_controls_without_repeated_inline_chevrons(self):
        html = render_to_string("catalog/includes/list_seo_queries.html")
        self.assertIn('data-catalog-shortcut', html)
        self.assertIn('name="district" value="baku_yasamal"', html)
        self.assertIn('catalog-seo-link-item--plain', html)
        self.assertNotIn('class="catalog-seo-arrow"', html)


class ReviewNoticeStylesTests(SimpleTestCase):
    def test_review_only_rules_are_scoped_to_bundles_for_review_pages(self):
        notice_selectors = (
            ".flash-message [data-review-title]:not([hidden])",
            ".flash-message [data-review-message]",
        )
        shared = Path(finders.find("css/components/flash_messages.css")).read_text()
        for selector in notice_selectors:
            self.assertNotIn(selector, shared)

        for asset in (
            "css/pages/detail.css",
            "css/pages/site_reviews.css",
            "css/pages/specialist_profile_visuals.css",
            "css/pages/specialist_profile_visuals_map.css",
        ):
            with self.subTest(asset=asset):
                styles = Path(finders.find(asset)).read_text()
                for selector in notice_selectors:
                    self.assertEqual(styles.count(selector), 1)
