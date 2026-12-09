import json
import re
from pathlib import Path
from shutil import rmtree

from django.contrib.staticfiles import finders
from django.test import SimpleTestCase

from catalog.templatetags.kidsmap_map import compact_json_script, map_points_json
from config.public_scripts import PublicScriptFinder


class HomeMapDataDeliveryTests(SimpleTestCase):
    def test_repeated_icons_are_shared_across_pins_and_venue_members(self):
        art = '<svg data-icon="art"><path fill="currentColor"/></svg>'
        music = '<svg data-icon="music"></svg>'
        points = [
            {"id": 1, "name": "Rəsm", "category_icon_svg": art},
            {"id": 2, "category_icon_svg": art, "members": [
                {"id": 2},
                {"id": 3, "category_icon_svg": music},
            ]},
            {"id": 4, "category_icon_svg": ""},
        ]
        html = map_points_json(points, "home-map-data")
        scripts = {
            key: json.loads(payload)
            for key, payload in re.findall(r'<script id="([^"]+)" type="application/json">(.*?)</script>', html)
        }
        self.assertEqual(scripts["home-map-data-icons"], [art, music])
        self.assertEqual(scripts["home-map-data"], [
            {"id": 1, "name": "Rəsm", "category_icon_svg": 0},
            {"id": 2, "category_icon_svg": 0, "members": [{"id": 2}, {"id": 3, "category_icon_svg": 1}]},
            {"id": 4, "category_icon_svg": ""},
        ])
        self.assertEqual(points[0]["category_icon_svg"], art)
        self.assertEqual(points[1]["members"][1]["category_icon_svg"], music)
        self.assertEqual(html.count("</script>"), 2)
        self.assertIn("Rəsm", html)

    def test_event_script_preserves_content_and_escapes_html(self):
        events = [{"name": "Musiqi və кино </script>&", "free": True}]
        html = compact_json_script(events, "home-map-events")
        start, end = html.split(">", 1)
        payload = end.removesuffix("</script>")
        self.assertIn('id="home-map-events"', start)
        self.assertEqual(json.loads(payload), events)
        self.assertEqual(html.count("</script>"), 1)
        self.assertIn("Musiqi və кино", payload)
        self.assertIn(r"\u003C/script\u003E\u0026", payload)


class PublicScriptDeliveryTests(SimpleTestCase):
    def test_development_and_collectstatic_resolve_the_same_bundles(self):
        for name, markers in {
            "js/public_shell.js": (b"kidsMapEmitAnalyticsEvent", b"IntersectionObserver", b"km-ripple-dot"),
            "js/map_tools.js": (b"KidsMapPaging", b"KidsMapPublicMapCopy"),
            "js/catalog_map_bundle.js": (
                b"KidsMapCountryView", b"KidsMapPins", b"KidsMapPaging", b"KidsMapPublicMapCopy",
                b"kidsMapOpenCatalogMap",
            ),
            "js/catalog_filters_bundle.js": (b"kidsMapInitLocationTreeSelect", b"bindDynamicCatalogControls"),
            "js/home_sections_bundle.js": (b"kidsMapInitLocationTreeSelect", b"initCategorySelect"),
            "js/home_hero_bundle.js": (b"km-pstack__deck", b".home-hero-stack .km-pstack"),
            "js/home_map_bundle.js": (
                b"KidsMapPins", b"KidsMapPublicMapCopy", b"kidsMapCreateGoogleMarker", b"KidsMapPaging",
                b"KidsMapCountryView", b"startMapBootstrap", b"kmfxReady",
            ),
        }.items():
            with self.subTest(name=name):
                path = finders.find(name)
                self.assertIsNotNone(path)
                source = Path(path).read_bytes()
                for marker in markers:
                    self.assertIn(marker, source)
                copies = []
                for finder in finders.get_finders():
                    for relative, storage in finder.list([]):
                        if relative == name:
                            with storage.open(name) as item:
                                copies.append(item.read())
                self.assertEqual(copies, [source])

    def test_finder_rebuilds_bundles_after_its_temporary_directory_disappears(self):
        finder = PublicScriptFinder()
        name = "js/public_shell.js"
        path = Path(finder.find(name))
        source = path.read_bytes()
        rmtree(path.parent.parent)
        self.assertEqual(Path(finder.find(name)).read_bytes(), source)

    def test_bundle_can_still_be_served_after_a_temporary_finder_is_released(self):
        path = Path(PublicScriptFinder().find("js/public_shell.js"))
        self.assertIn(b"kidsMapEmitAnalyticsEvent", path.read_bytes())
