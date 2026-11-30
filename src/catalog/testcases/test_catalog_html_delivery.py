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
