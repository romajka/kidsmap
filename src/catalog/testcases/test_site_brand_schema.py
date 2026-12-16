"""One website identity across localized pages, with localized navigation."""

import json
from html.parser import HTMLParser
from urllib.robotparser import RobotFileParser

from PIL import Image
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.utils.translation import override

from catalog.services.seo import build_branded_seo_title, build_sitewide_schema_payload


LANGUAGE_PATHS = (("az", ""), ("ru", "/ru"), ("en", "/en"))
PROFILES = [
    "https://www.instagram.com/kidsmap.az/",
    "https://www.linkedin.com/company/kidsmap-az/",
]


class BrandSuffixTests(SimpleTestCase):
    def test_long_editorial_titles_keep_their_text_and_only_one_suffix(self):
        title = 'Новый год — спектакли и концерты для всей семьи в праздничные дни'
        for suffix in ('', ' | KidsMap', ' — KidsMap', ' -- KidsMap'):
            with self.subTest(suffix=suffix):
                self.assertEqual(build_branded_seo_title(title + suffix, limit=None), title + ' | KidsMap')
        self.assertEqual(build_branded_seo_title('abcdefghijkl', limit=14), 'abc… | KidsMap')

    def test_verification_and_reset_email_html_titles(self):
        user = get_user_model()(username='reader', email='reader@example.invalid')
        html = render_to_string('auth/email_verification_email.html')
        self.assertIn('<title>Код подтверждения email | KidsMap</title>', html)
        for lang, title in (('az', 'Şifrənin bərpası'), ('ru', 'Восстановление пароля'), ('en', 'Password Reset')):
            with self.subTest(lang=lang):
                html = render_to_string('auth/password_reset_email.html', {
                    'LANGUAGE_CODE': lang, 'user': user, 'email': user.email,
                    'reset_url': 'https://example.invalid/reset/',
                })
                self.assertIn(f'<title>{title} | KidsMap</title>', html)


class PageTitleTests(TestCase):
    def test_pages_append_the_same_brand_separator(self):
        self.client.force_login(get_user_model().objects.create_user('page-titles'))
        for path in ('organizations', 'privacy', 'terms', 'add-place', 'account/notifications', 'account/appeals'):
            for _, prefix in LANGUAGE_PATHS:
                with self.subTest(path=path, prefix=prefix):
                    page = self.client.get(f'{prefix}/{path}/')
                    self.assertEqual(page.status_code, 200)
                    self.assertRegex(page.content.decode(), r'<title>[^<]+ \| KidsMap</title>')

    def test_review_conflict_title_uses_the_same_brand_separator(self):
        html = render_to_string('catalog/review_reaction_conflict.html', {'language': 'ru'})
        self.assertIn('<title>Отзыв изменился | KidsMap</title>', html)


class _HeadParser(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = []
        self.meta = []
        self.schemas = []
        self._json_parts = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link":
            self.links.append(attrs)
        elif tag == "meta":
            self.meta.append(attrs)
        elif tag == "script" and attrs.get("type") == "application/ld+json":
            self._json_parts = []

    def handle_data(self, data):
        if self._json_parts is not None:
            self._json_parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._json_parts is not None:
            self.schemas.append(json.loads("".join(self._json_parts)))
            self._json_parts = None


@override_settings(PUBLIC_BASE_URL="https://kidsmap.az")
class SiteBrandSchemaTests(SimpleTestCase):
    def payload(self, language, prefix):
        request = RequestFactory().get(f"{prefix}/")
        request.LANGUAGE_CODE = language
        with override(language):
            result = build_sitewide_schema_payload(
                request=request,
                site_name="KidsMap",
                logo_url="/static/img/logo.svg",
                social_urls=PROFILES,
            )
        return {key: json.loads(value) for key, value in result.items()}

    def test_locales_share_the_domain_home_as_their_site_identity(self):
        for language, prefix in LANGUAGE_PATHS:
            with self.subTest(language=language):
                payload = self.payload(language, prefix)
                for schema in payload.values():
                    self.assertEqual(schema["url"], "https://kidsmap.az/")

    def test_domain_fallback_preserves_brand_profiles(self):
        for language, prefix in LANGUAGE_PATHS:
            with self.subTest(language=language):
                payload = self.payload(language, prefix)
                website = payload["website_schema_json"]
                organization = payload["organization_schema_json"]
                self.assertEqual(website.get("alternateName"), "kidsmap.az")
                self.assertEqual(website["name"], "KidsMap")
                self.assertEqual(organization["name"], "KidsMap")
                self.assertEqual(organization["sameAs"], PROFILES)
                self.assertEqual(organization["logo"], "https://kidsmap.az/static/img/logo.svg")
                self.assertNotIn("potentialAction", website)


@override_settings(PUBLIC_BASE_URL="https://kidsmap.az")
class HomepageSiteBrandTests(TestCase):
    def test_homepages_render_one_site_identity_with_localized_canonicals(self):
        for language, prefix in LANGUAGE_PATHS:
            with self.subTest(language=language):
                self.client.cookies["django_language"] = language
                response = self.client.get(f"{prefix}/")
                self.assertEqual(response.status_code, 200)
                head = _HeadParser(response.content.decode())
                websites = [schema for schema in head.schemas if schema.get("@type") == "WebSite"]
                organizations = [schema for schema in head.schemas if schema.get("@type") == "Organization"]
                self.assertEqual(len(websites), 1)
                self.assertEqual(len(organizations), 1)
                self.assertEqual(websites[0]["url"], "https://kidsmap.az/")
                self.assertEqual(organizations[0]["url"], "https://kidsmap.az/")
                self.assertEqual(websites[0].get("alternateName"), "kidsmap.az")
                self.assertNotIn("potentialAction", websites[0])
                canonicals = [link["href"] for link in head.links if link.get("rel") == "canonical"]
                self.assertEqual(canonicals, [f"https://kidsmap.az{prefix}/"])
                alternates = {
                    link["hreflang"]: link["href"] for link in head.links
                    if link.get("rel") == "alternate" and "hreflang" in link
                }
                self.assertEqual(alternates, {
                    "az": "https://kidsmap.az/",
                    "ru": "https://kidsmap.az/ru/",
                    "en": "https://kidsmap.az/en/",
                    "x-default": "https://kidsmap.az/",
                })

    def test_homepages_use_one_robots_tag_and_keep_the_visible_faq(self):
        for language, prefix in LANGUAGE_PATHS:
            with self.subTest(language=language):
                response = self.client.get(f"{prefix}/")
                self.assertContains(response, 'class="home-faq-item"')
                head = _HeadParser(response.content.decode())
                rules = [tag["content"] for tag in head.meta if tag.get("name") == "robots"]
                self.assertEqual(len(rules), 1)
                self.assertIn("max-image-preview:large", rules[0].split(","))
                self.assertFalse(any(tag.get("name") == "googlebot" for tag in head.meta))
                self.assertFalse(any(schema.get("@type") == "FAQPage" for schema in head.schemas))

    def test_home_links_a_square_png_for_search_and_ios(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        head = _HeadParser(response.content.decode())
        icons = {link["rel"]: link for link in head.links if link.get("rel") in {"icon", "apple-touch-icon"}}
        self.assertEqual(icons["icon"]["href"], icons["apple-touch-icon"]["href"])
        self.assertEqual(icons["icon"]["type"], "image/png")
        for icon in icons.values():
            self.assertEqual(icon["sizes"], "180x180")
        asset = finders.find(icons["icon"]["href"].removeprefix("/static/"))
        self.assertIsNotNone(asset)
        with Image.open(asset) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.size, (180, 180))

    def test_legacy_favicon_redirects_to_the_crawlable_png(self):
        icon_path = "/static/img/kidsmap-icon-180.png"
        self.assertRedirects(self.client.get("/favicon.ico"), icon_path, fetch_redirect_response=False)
        response = self.client.get("/robots.txt")
        self.assertEqual(response.status_code, 200)
        robots = RobotFileParser()
        robots.parse(response.content.decode().splitlines())
        for path in ("/favicon.ico", icon_path):
            self.assertTrue(robots.can_fetch("Googlebot-Image", f"https://kidsmap.az{path}"))

    def test_public_and_admin_tab_icons_have_transparent_backgrounds(self):
        for path in ("/", "/admin/login/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                head = _HeadParser(response.content.decode())
                icon = next(link for link in head.links if link.get("rel") == "icon")
                self.assertTrue(icon["href"].endswith(".png"))
                asset = finders.find(icon["href"].removeprefix("/static/"))
                with Image.open(asset) as image:
                    self.assertEqual(image.format, "PNG")
                    self.assertEqual(icon["sizes"], f"{image.width}x{image.height}")
                    alpha = image.convert("RGBA").getchannel("A")
                    for x in (0, image.width - 1):
                        for y in (0, image.height - 1):
                            self.assertEqual(alpha.getpixel((x, y)), 0)
                    self.assertEqual(alpha.getpixel((image.width // 2, image.height // 2)), 255)

    def test_home_campaign_tags_survive_without_entering_seo_urls(self):
        query = "utm_source=qa&utm_medium=cpc&utm_campaign=synthetic&gclid=synthetic"
        for language, prefix in LANGUAGE_PATHS:
            with self.subTest(language=language):
                path = f"{prefix}/"
                response = self.client.get(f"{path}?{query}")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.wsgi_request.META["QUERY_STRING"], query)
                head = _HeadParser(response.content.decode())
                canonical = [link["href"] for link in head.links if link.get("rel") == "canonical"]
                self.assertEqual(canonical, [f"https://kidsmap.az{path}"])
                self.assertEqual(response.context["language_switch_query"], "")
                self.assertTrue(all("?" not in url for url in response.context["alternate_urls"].values()))
                self.assertRedirects(self.client.get(f"{path}?{query}&unknown=1"), f"{path}?{query}", status_code=301)
        self.assertRedirects(self.client.get(f"/az/?{query}"), f"/?{query}", status_code=301)
        self.assertRedirects(self.client.get("/?unknown=1"), "/", status_code=301)
