import json
import re
from pathlib import Path
from io import StringIO
from datetime import timedelta
from html.parser import HTMLParser
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urljoin, urlparse
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.messages import WARNING
from django.contrib.messages.storage.cookie import CookieStorage
from django.contrib.staticfiles.storage import staticfiles_storage
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from catalog.services.place_urls import place_path_for_language
from django.utils.datastructures import MultiValueDict
from django.utils import timezone
from django.utils.translation import gettext as translate, override
from catalog.controllers.place_controller import PlaceController
from catalog.forms import OwnerPlaceCreateForm
from catalog.interfaces.geocoding import GeocodingPoint
from catalog.models import (
    CatalogContentSettings,
    Category,
    Event,
    FunnelEvent,
    OwnerTeamInvitation,
    OwnerTeamMembership,
    Place,
    PlaceChangeAudit,
    PlaceLike,
    PlacePhoto,
    PlaceScheduleDay,
    PlaceScheduleInterval,
    PlaceOwnershipRequest,
    PlaceOwnershipRequestAudit,
    PlaceReview,
    PlaceReviewReaction,
    SiteGalleryImage,
    SiteSettings,
    SiteReview,
    Specialist,
    SiteReviewReaction,
    SiteVisit,
    Subcategory,
    UserEmailVerification,
    UserProfile,
)
from catalog.services.geocoding import PlaceGeocodingService
from catalog.services.content_quality import public_place_queryset, public_review_queryset, review_quality_check
from catalog.services.place_schedule import dump_schedule_payload
from catalog.testcases.auth_access import TestAccountsAndReviewAccess
from catalog.testcases.auth_flow import (
    TestAccountProfileUpdates,
    TestAuthValidationAndNextSecurity,
    TestEmailVerificationFlow,
    TestPasswordResetIdentifierSupport,
)
from catalog.services.tracking import GA4_CONVERSION_EVENT_NAMES, TRACKED_EVENT_NAMES
from catalog.testcases.tracking import TestGoogleAnalyticsEvents, TestSiteVisitMiddleware, TestTrackingController
from catalog.testcases.utils import create_ready_place
from config.views import serve_media_file
User = get_user_model()

from catalog.testcases.utils import *

class StylesheetLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
        self.inert_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("template", "noscript"):
            self.inert_depth += 1
            return
        if tag != "link" or self.inert_depth:
            return
        values = dict(attrs)
        if "stylesheet" in (values.get("rel") or "").split() and values.get("href"):
            self.urls.append(values["href"])

    def handle_endtag(self, tag):
        if tag in ("template", "noscript") and self.inert_depth:
            self.inert_depth -= 1


def initial_stylesheet_sizes(html, root, extra_stylesheets=()):
    links = StylesheetLinks()
    links.feed(html)
    links.urls.extend(extra_stylesheets)
    assets = set()
    raw_total = gzip_total = brotli_total = 0
    while links.urls:
        url = urlparse(links.urls.pop())
        if url.netloc or not url.path.startswith("/static/") or url.path in assets:
            continue
        assets.add(url.path)
        file = root / url.path.removeprefix("/static/")
        raw = file.stat().st_size
        gzip = file.with_name(file.name + ".gz")
        brotli = file.with_name(file.name + ".br")
        raw_total += raw
        gzip_total += gzip.stat().st_size if gzip.is_file() else raw
        brotli_total += brotli.stat().st_size if brotli.is_file() else raw
        imports = re.findall(
            r"""@import\s+(?:url\(\s*)?["']?([^"'\s;)]+)""",
            file.read_text(encoding="utf-8"),
        )
        links.urls.extend(urljoin(url.path, name) for name in imports)
    return raw_total, gzip_total, brotli_total


class TestPublicPagesSmoke(TestCase):
    def test_back_to_top_reserves_space_for_chat_launcher(self):
        """The fixed scroll control must stay above Tawk's bottom-right launcher."""
        css = (settings.BASE_DIR / "static/css/site.css").read_text(encoding="utf-8")

        base_rule = re.search(r"\.km-back-to-top\s*\{(?P<rules>.*?)\n\}", css, re.DOTALL)
        mobile_rule = re.search(
            r"@media \(max-width: 820px\)\s*\{\s*\.km-back-to-top\s*\{(?P<rules>.*?)\n  \}",
            css,
            re.DOTALL,
        )

        self.assertIsNotNone(base_rule)
        self.assertIsNotNone(mobile_rule)
        self.assertIn("bottom: 104px;", base_rule.group("rules"))
        self.assertIn("bottom: calc(94px + env(safe-area-inset-bottom));", mobile_rule.group("rules"))

    def test_back_to_top_hover_effect_is_limited_to_pointer_devices(self):
        """A tap must not leave the scroll control in its desktop hover state."""
        css = (settings.BASE_DIR / "static/css/site.css").read_text(encoding="utf-8")

        self.assertIn("@media (hover: hover) and (pointer: fine)", css)
        hover_block = re.search(
            r"@media \(hover: hover\) and \(pointer: fine\)\s*\{(?P<rules>.*?)\n\}",
            css,
            re.DOTALL,
        )

        self.assertIsNotNone(hover_block)
        self.assertIn(".km-back-to-top:hover", hover_block.group("rules"))
        self.assertIn("opacity: 1 !important;", hover_block.group("rules"))

    def test_home_page_opens_with_i18n_redirect(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<html lang="az">', html=False)
        self.assertNotContains(response, "total_place_reviews_count")
        self.assertNotContains(response, "data-count-target")
        self.assertNotContains(response, "css/pages/home_map_fx.css")
        self.assertContains(response, "css/pages/home_hero_gallery.css", count=1)
        self.assertNotContains(response, "css/components/photo_stack.css")
        self.assertNotContains(response, "css/pages/place_poster.css")
        self.assertContains(response, "js/home_hero_bundle.js")

    def test_home_hero_statistics_do_not_add_plus_to_exact_counts(self):
        template_source = (settings.BASE_DIR / "src/catalog/templates/pages/home.html").read_text(encoding="utf-8")

        self.assertIn("<strong>{{ map_business_count }}</strong>", template_source)
        self.assertIn(
            "<strong>{% if total_place_reviews_count %}{{ total_place_reviews_count }}{% else %}—{% endif %}</strong>",
            template_source,
        )
        self.assertNotIn("{{ map_business_count }}+</strong>", template_source)
        self.assertNotIn("{{ total_place_reviews_count }}+", template_source)

    def test_legacy_az_urls_redirect_to_default_language_without_prefix(self):
        response = self.client.get("/az/catalog/", {"category": "EDU"})

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], "/catalog/?category=EDU")

    def test_legacy_redirect_keeps_catalog_filter_but_drops_foreign_query(self):
        response = self.client.get("/az/catalog/?category=EDU&next=/place/33-slug/")

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], "/catalog/?category=EDU")

    def test_catalog_page_opens_with_i18n_redirect(self):
        response = self.client.get("/catalog/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<html lang="az">', html=False)

    def test_public_pages_without_trailing_slash_redirect_to_canonical_url(self):
        checks = {
            "/catalog": "/catalog/",
            "/contacts": "/contacts/",
            "/about": "/about/",
            "/ru/catalog": "/ru/catalog/",
            "/en/contacts": "/en/contacts/",
            "/ru/about?source=footer": "/ru/about/",
            "/catalog?category=EDU": "/catalog/?category=EDU",
        }

        for source_url, canonical_url in checks.items():
            with self.subTest(source_url=source_url):
                response = self.client.get(source_url)
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response["Location"], canonical_url)

    def test_site_reviews_page_opens_with_i18n_redirect(self):
        response = self.client.get("/reviews/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<html lang="az">', html=False)

    def test_admin_page_opens_login(self):
        response = self.client.get("/admin/", follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.redirect_chain)
        self.assertIn("/admin/login/", response.redirect_chain[-1][0])

    def test_contacts_page_shows_public_phone(self):
        response = self.client.get("/contacts/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "+994 55 497 97 23")
        self.assertContains(response, "https://wa.me/994554979723")
        self.assertNotContains(response, "540 66 39")
        self.assertNotContains(response, "994505406639")
        self.assertNotContains(response, "contacts-hero-subtext", html=False)

    def test_contacts_page_shows_public_social_links(self):
        response = self.client.get("/contacts/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "https://t.me/KidsMap_az")
        youtube_link = re.search(
            r'class="contacts-social-item youtube"\s+href="([^"]+)"', response.content.decode()
        )
        self.assertIsNotNone(youtube_link)
        self.assertEqual(youtube_link.group(1), "https://www.youtube.com/@KidsMap_az")
        self.assertContains(response, "https://www.tiktok.com/@kidsmap.az?lang=ru-RU")
        self.assertContains(response, "https://www.instagram.com/kidsmap.az/")
        self.assertContains(response, "https://www.facebook.com/people/KidsMap/61583913364027/")
        self.assertContains(response, "https://www.linkedin.com/company/kidsmap-az/")
        self.assertContains(response, "icon-telegram")
        self.assertContains(response, "icon-youtube")
        self.assertContains(response, "icon-tiktok")
        self.assertContains(response, "icon-instagram")
        self.assertContains(response, "icon-facebook")
        self.assertContains(response, "icon-linkedin")

    def test_add_place_and_legal_pages_open_in_languages(self):
        checks = {
            "/add-place/": "Uşaq məkanınızı KidsMap-də yerləşdirin",
            "/ru/add-place/": "Разместите детское место на KidsMap",
            "/en/add-place/": "List your kids place on KidsMap",
            "/privacy/": "Məxfilik siyasəti",
            "/ru/terms/": "Условия использования",
            "/en/review-rules/": "Review Rules",
            "/listing-rules/": "Yerləşdirmə qaydaları",
            "/ru/listing-rules/": "Правила размещения",
        }
        for path, text in checks.items():
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, text)

    def test_add_place_page_explains_free_listing_moderation_and_actions_in_all_languages(self):
        checks = {
            "/add-place/": (
                "Əsas yerləşdirmə pulsuzdur",
                "Foto, ünvan, əlaqə məlumatları, iş qrafiki və qiyməti olan kart yaradın.",
                "Məkan əlavə et",
                "Kartı tap",
                "Moderasiya nəyi yoxlayır",
            ),
            "/ru/add-place/": (
                "Базовое размещение бесплатно",
                "Создайте карточку с фото, адресом, контактами, расписанием и ценой.",
                "Добавить место",
                "Найти карточку",
                "Что проверяет модерация",
            ),
            "/en/add-place/": (
                "Basic listing is free",
                "Create a listing with photos, address, contacts, schedule and price.",
                "Add a place",
                "Find a listing",
                "What moderation checks",
            ),
        }

        for path, texts in checks.items():
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                for text in texts:
                    self.assertContains(response, text)
                language_prefix = path.removesuffix("/add-place/")
                create_url = f"{language_prefix}/account/places/create/"
                self.assertContains(response, f'href="{create_url}"', count=2)
                self.assertNotContains(response, f'href="{create_url}?fresh=1"')
                self.assertContains(response, f'href="{language_prefix}/catalog/"', html=False)
                self.assertNotContains(response, "готовую структуру", html=False)
                self.assertNotContains(response, "Coming soon", html=False)
                self.assertNotContains(response, "VIP", html=False)

                create_response = self.client.get(create_url)
                login_url = urlparse(create_response.headers["Location"])
                self.assertEqual(login_url.path, f"{language_prefix}/auth/login/")
                self.assertEqual(parse_qs(login_url.query).get("next"), [create_url])

                login_response = self.client.get(create_response.headers["Location"])
                self.assertEqual(login_response.context["next_url"], create_url)
                register_response = self.client.get(
                    f"{language_prefix}/auth/register/",
                    {"next": create_url},
                )
                self.assertEqual(register_response.context["next_url"], create_url)

    def test_choosing_a_listing_type_only_starts_a_new_draft_on_selection(self):
        self.client.force_login(User.objects.create_user(username="listing-selector"))
        draft_key = "owner-place-create_last_key"
        create_url = "/ru/account/places/create/"
        for query in ("", "?fresh=1"):
            chooser = self.client.get(create_url + query)
            self.assertTemplateUsed(chooser, "pages/owner_listing_type_select.html")
            self.assertContains(chooser, f'href="{create_url}?type=permanent&amp;fresh=1"')
            self.assertNotIn(draft_key, self.client.session)

        select_place = create_url + "?type=permanent&fresh=1"
        first = self.client.get(select_place)
        self.assertEqual(first.status_code, 200)
        first_key = self.client.session[draft_key]
        self.client.get(create_url)
        self.assertEqual(self.client.session[draft_key], first_key)
        self.assertEqual(self.client.get(select_place).status_code, 200)
        self.assertNotEqual(self.client.session[draft_key], first_key)

    def test_legacy_for_business_url_redirects_permanently_to_add_place(self):
        checks = {
            "/for-business/": "/add-place/",
            "/ru/for-business/": "/ru/add-place/",
            "/en/for-business/": "/en/add-place/",
        }
        for legacy_path, target in checks.items():
            with self.subTest(path=legacy_path):
                response = self.client.get(legacy_path)
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response.headers["Location"], target)

    def test_legacy_owner_account_urls_redirect_permanently_to_places_section(self):
        checks = {
            "/account/owner/": "/account/places/",
            "/account/owner/places/": "/account/places/",
            "/account/owner/places/create/": "/account/places/create/",
            "/account/owner/places/12/edit/": "/account/places/12/edit/",
            "/account/owner/events/create/": "/account/places/events/create/",
            "/account/owner/team/": "/account/places/team/",
            "/account/owner/reviews/": "/account/places/reviews/",
            "/ru/account/owner/places/": "/ru/account/places/",
        }
        for legacy_path, target in checks.items():
            with self.subTest(path=legacy_path):
                response = self.client.get(legacy_path)
                self.assertEqual(response.status_code, 301)
                self.assertEqual(response.headers["Location"], target)

    def test_legacy_owner_account_url_keeps_query_string(self):
        response = self.client.get("/account/owner/places/", {"tab": "events"})

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.headers["Location"], "/account/places/?tab=events")

    def test_privacy_policy_is_full_document_in_all_languages(self):
        current_email = "legal@kidsmap.az"
        site_settings = SiteSettings.get_solo()
        site_settings.footer_email = current_email
        site_settings.save(update_fields=["footer_email"])
        checks = (
            (
                "/privacy/",
                "Məxfilik siyasəti",
                "22 iyun 2026",
                "Mündəricat",
                "http://testserver/privacy/",
                {
                    "az": "http://testserver/privacy/",
                    "ru": "http://testserver/ru/privacy/",
                    "en": "http://testserver/en/privacy/",
                },
            ),
            (
                "/ru/privacy/",
                "Политика конфиденциальности",
                "22 июня 2026 года",
                "Оглавление",
                "http://testserver/ru/privacy/",
                {
                    "az": "http://testserver/privacy/",
                    "ru": "http://testserver/ru/privacy/",
                    "en": "http://testserver/en/privacy/",
                },
            ),
            (
                "/en/privacy/",
                "Privacy Policy",
                "June 22, 2026",
                "Contents",
                "http://testserver/en/privacy/",
                {
                    "az": "http://testserver/privacy/",
                    "ru": "http://testserver/ru/privacy/",
                    "en": "http://testserver/en/privacy/",
                },
            ),
        )
        for path, title, effective_date, toc_title, canonical, alternates in checks:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "pages/legal.html")
                self.assertContains(response, title)
                self.assertContains(response, effective_date)
                self.assertContains(response, current_email)
                self.assertContains(response, f'href="mailto:{current_email}"', html=False)
                self.assertContains(response, toc_title)
                self.assertContains(response, f'<link rel="canonical" href="{canonical}" />', html=False)
                for code, url in alternates.items():
                    self.assertContains(response, f'<link rel="alternate" hreflang="{code}" href="{url}" />', html=False)
                self.assertNotContains(response, "[info@kidsmap.az]")
                self.assertNotContains(response, "[]")
                self.assertNotContains(response, "info@kidsmap.az")
                self.assertNotContains(response, "VÖEN")

                page_sections = response.context["sections"]
                anchor_ids = [item["id"] for item in page_sections]
                self.assertEqual(len(anchor_ids), len(set(anchor_ids)))

    def test_privacy_describes_configured_metrica_in_all_languages(self):
        for counter_id in ("", "invalid", "12345678"):
            with override_settings(YANDEX_METRICA_COUNTER_ID=counter_id, YANDEX_METRICA_WEBVISOR_ENABLED=True):
                for path, label in (("/privacy/", "Yandex Metrica"), ("/ru/privacy/", "Яндекс Метрика"), ("/en/privacy/", "Yandex Metrica")):
                    with self.subTest(counter_id=counter_id, path=path):
                        response = self.client.get(path)
                        if counter_id == "12345678":
                            self.assertContains(response, label)
                        else:
                            self.assertNotContains(response, label)
                        self.assertNotContains(response, 'id="kidsmap-yandex-metrica"')

    def test_terms_of_use_is_full_document_in_all_languages(self):
        current_email = "legal@kidsmap.az"
        site_settings = SiteSettings.get_solo()
        site_settings.footer_email = current_email
        site_settings.save(update_fields=["footer_email"])
        checks = (
            (
                "/terms/",
                "İstifadə şərtləri",
                "22 iyun 2026",
                "Mündəricat",
                "http://testserver/terms/",
                {
                    "az": "http://testserver/terms/",
                    "ru": "http://testserver/ru/terms/",
                    "en": "http://testserver/en/terms/",
                },
            ),
            (
                "/ru/terms/",
                "Условия использования",
                "22 июня 2026 года",
                "Оглавление",
                "http://testserver/ru/terms/",
                {
                    "az": "http://testserver/terms/",
                    "ru": "http://testserver/ru/terms/",
                    "en": "http://testserver/en/terms/",
                },
            ),
            (
                "/en/terms/",
                "Terms of Use",
                "June 22, 2026",
                "Contents",
                "http://testserver/en/terms/",
                {
                    "az": "http://testserver/terms/",
                    "ru": "http://testserver/ru/terms/",
                    "en": "http://testserver/en/terms/",
                },
            ),
        )
        for path, title, effective_date, toc_title, canonical, alternates in checks:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "pages/legal.html")
                self.assertContains(response, title)
                self.assertContains(response, effective_date)
                self.assertContains(response, current_email)
                self.assertContains(response, f'href="mailto:{current_email}"', html=False)
                self.assertContains(response, toc_title)
                self.assertContains(response, f'<link rel="canonical" href="{canonical}" />', html=False)
                for code, url in alternates.items():
                    self.assertContains(response, f'<link rel="alternate" hreflang="{code}" href="{url}" />', html=False)
                self.assertNotContains(response, "[info@kidsmap.az]")
                self.assertNotContains(response, "[]")
                self.assertNotContains(response, "info@kidsmap.az")

                page_sections = response.context["sections"]
                anchor_ids = [item["id"] for item in page_sections]
                self.assertEqual(len(anchor_ids), len(set(anchor_ids)))

    def test_terms_page_mentions_public_sources_disclaimer(self):
        response = self.client.get("/ru/terms/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "может быть получена из открытых источников")
        self.assertContains(response, "не гарантирует полноту, актуальность и безошибочность")

    def test_listing_rules_is_full_document_in_all_languages(self):
        checks = (
            ("/listing-rules/", "Məkan və dərnəklərin yerləşdirilməsi qaydaları", "12 vacib tələb", "Pulsuz fəaliyyətlər"),
            ("/ru/listing-rules/", "Правила размещения мест и кружков", "12 обязательных критериев", "Бесплатные занятия"),
            ("/en/listing-rules/", "Place & Activity Listing Rules", "12 Core Readiness Requirements", "Free Activities"),
        )
        for path, title, criteria_text, free_text in checks:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "pages/listing_rules.html")
                self.assertContains(response, title)
                self.assertContains(response, criteria_text)
                self.assertContains(response, free_text)
                self.assertContains(response, "info@kidsmap.az")

    def test_ru_footer_privacy_link_points_to_ru_privacy(self):
        response = self.client.get("/ru/contacts/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/ru/privacy/"', html=False)
        self.assertContains(response, "Часть информации на сайте может быть получена из открытых источников и от третьих лиц.")

    def test_about_page_shows_extended_project_description(self):
        response = self.client.get("/ru/about/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Что такое KidsMap")
        self.assertContains(response, "Как это работает")
        self.assertContains(response, "Что получает родитель")
        self.assertContains(response, "Что даёт размещение кружка")

    def test_en_login_page_uses_english_auth_labels(self):
        response = self.client.get("/en/auth/login/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sign in to your account")
        self.assertContains(response, "Email")
        self.assertContains(response, "Remember me")
        self.assertContains(response, "Forgot password?")
        self.assertNotContains(response, "Логин или email")
        self.assertNotContains(response, "Запомнить меня")
        self.assertNotContains(response, "Забыли пароль?")

    def test_en_password_reset_page_uses_english_text(self):
        response = self.client.get("/en/auth/password-reset/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reset password")
        self.assertContains(response, "Send reset link")
        self.assertContains(response, "Remember your password?")
        self.assertContains(response, "Sign in")
        self.assertNotContains(response, "Восстановление пароля")
        self.assertNotContains(response, "Отправить ссылку")
        self.assertNotContains(response, "Вернуться ко входу")

    def test_en_register_page_uses_english_helper_text(self):
        response = self.client.get("/en/auth/register/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Create your account")
        self.assertContains(response, "Register")
        self.assertContains(response, "Already have an account?")
        self.assertNotContains(response, "Выберите статус аккаунта")
        self.assertNotContains(response, "Кто вы?")
        self.assertNotContains(response, "* işarəsi olan sahələr mütləq doldurulmalıdır.")

    def test_en_catalog_page_uses_english_map_strings(self):
        response = self.client.get("/en/catalog/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Results on the map")
        self.assertContains(response, "The interactive map is temporarily unavailable. The list of places is still available.")
        self.assertNotContains(response, "Результаты на карте")
        self.assertNotContains(response, "Интерактивная карта временно недоступна. Можно пользоваться списком мест.")

    def test_az_catalog_page_localizes_catalog_seo_strings(self):
        response = self.client.get("/catalog/")

        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertIn('<html lang="az">', content)
        self.assertIn("Azərbaycanda uşaqlar üçün dərnəklər və məşğələlər kataloqu", content)
        self.assertNotIn("Каталог кружков и секций для детей в Баку", content)
        self.assertNotIn("Найдено %(total)s карточек", content)

    def test_en_catalog_page_localizes_catalog_seo_strings(self):
        response = self.client.get("/en/catalog/")

        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertIn('<html lang="en">', content)
        self.assertIn("Catalog of clubs and activities for kids in Azerbaijan", content)
        self.assertNotIn("Каталог кружков и секций для детей в Баку", content)
        self.assertNotIn("Найдено %(total)s карточек", content)

    def test_ru_catalog_uses_neutral_place_result_count(self):
        create_quality_place(
            name="Unique singular search place",
            name_ru="Уникальный кружок для проверки склонения",
        )

        response = self.client.get(
            "/ru/catalog/",
            {"q": "Уникальный кружок для проверки склонения"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Найдено мест: 1")
        self.assertNotContains(response, "kart tapıldı")
        self.assertNotContains(response, "dərnək tapıldı")
        self.assertNotContains(response, "məkan tapıldı")

    def test_en_home_title_is_localized(self):
        response = self.client.get("/en/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<title>Places, clubs and activities for kids in Azerbaijan | KidsMap</title>", html=True)

    def test_en_reviews_page_sets_html_lang_and_translates_apply_button(self):
        response = self.client.get("/en/reviews/")

        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertIn('<html lang="en">', content)
        self.assertIn("General site reviews", content)
        self.assertIn(">Apply<", content)
        self.assertIn("Leave a site review", content)
        self.assertNotIn(">Применить<", content)
        self.assertNotIn("Оставить отзыв о сайте", content)

    def test_az_home_page_translates_faq_supporting_cards(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "KidsMap haqqında tez-tez verilən suallar")
        self.assertContains(response, "Uşaq üçün dərnəyi necə tez tapmaq olar?")
        self.assertContains(response, "Kataloqa bax")
        self.assertNotContains(response, "Частые вопросы о KidsMap")

    def test_faq_page_loads_in_all_languages(self):
        for path, expected_text in [
            ("/faq/", "KidsMap haqqında tez-tez verilən suallar"),
            ("/ru/faq/", "Частые вопросы о KidsMap"),
            ("/en/faq/", "Frequently Asked Questions about KidsMap"),
        ]:
            with self.subTest(path=path):
                response = self.client.get(path, follow=True)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected_text)

    @staticmethod
    def _language_menu_options(html, language):
        return re.findall(
            rf'<a\b(?=[^>]*\bhreflang="{language}")(?=[^>]*\brole="menuitemradio")[^>]*>.*?</a>',
            html, flags=re.DOTALL,
        )

    def test_faq_page_has_no_russian_copy_in_azerbaijani_or_english(self):
        for path in ("/faq/", "/en/faq/"):
            with self.subTest(path=path):
                response = self.client.get(path, follow=True)
                html = response.content.decode("utf-8")
                # Both language menus display each language in its own language.
                name = '<span class="km-mlang__opt-name">Русский</span>'
                for option in self._language_menu_options(html, "ru"):
                    html = html.replace(option, option.replace(name, ""))
                visible_text = re.findall(r">([^<>]*[А-Яа-яЁё][^<>]*)<", html)
                self.assertEqual(visible_text, [])

    def test_faq_page_has_no_russian_accessibility_copy_in_azerbaijani_or_english(self):
        for path in ("/faq/", "/en/faq/"):
            with self.subTest(path=path):
                response = self.client.get(path, follow=True)
                localized_attributes = re.findall(
                    r'(?:aria-label|title|placeholder|alt)="([^"]*[А-Яа-яЁё][^"]*)"',
                    response.content.decode("utf-8"),
                )
                self.assertEqual(localized_attributes, [])

    def test_az_reviews_page_translates_reaction_helper(self):
        response = self.client.get("/reviews/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Rəylər məhz KidsMap haqqındadır")
        self.assertContains(response, "Bir kliklə like və dislike")
        self.assertNotContains(response, "Лайк и дизлайк в один клик")

    def test_az_contacts_page_uses_azerbaijani_contact_helpers(self):
        response = self.client.get("/contacts/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sizin üçün uyğun əlaqə üsulunu seçin: zəng, email və ya WhatsApp.")
        self.assertContains(response, "KidsMap yeniliklərini öyrəşdiyiniz kanallardan izləyin.")
        self.assertContains(response, "Saytın əsas bölmələrinə sürətli keçidlər.")
        self.assertContains(response, "Yüzlərlə idman bölməsi")
        self.assertNotContains(response, "Выберите удобный способ связи: звонок, email или WhatsApp.")

    def test_register_page_hides_role_selector(self):
        response = self.client.get("/ru/auth/register/")

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Кто вы?")

    def test_en_home_page_translates_current_faq_interface(self):
        response = self.client.get("/en/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Frequently asked questions about KidsMap")
        self.assertContains(response, "How can I quickly find a club for my child?")
        self.assertNotContains(response, "Частые вопросы о KidsMap")

    def test_en_header_uses_flagged_language_codes(self):
        response = self.client.get("/en/auth/login/")

        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        for code, name in (("az", "Azərbaycanca"), ("ru", "Русский"), ("en", "English")):
            with self.subTest(language=code):
                options = self._language_menu_options(html, code)
                self.assertEqual(len(options), 2)  # Desktop and mobile.
                for option in options:
                    target = re.search(r'\bhref="([^"]+)"', option)
                    self.assertIsNotNone(target)
                    prefix = "" if code == "az" else f"/{code}"
                    self.assertEqual(urlparse(target.group(1)).path, f"{prefix}/auth/login/")
                    self.assertIn(f'aria-checked="{str(code == "en").lower()}"', option)
                    self.assertIn(f'img/flags/{code}.svg"', option)
                    self.assertIn(f'<span class="km-mlang__opt-name">{name}</span>', option)
                    self.assertIn(f'<span class="km-mlang__opt-code">{code.upper()}</span>', option)
        self.assertNotContains(response, "Азербайджанский")

    @override_settings(ADMIN_HOST="admin.kidsmap.az")
    def test_admin_page_redirects_to_admin_host_when_configured(self):
        response = self.client.get(
            "/ru/admin/login/?next=/ru/admin/",
            secure=True,
            HTTP_HOST="testserver",
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            "https://admin.kidsmap.az/ru/admin/login/?next=/ru/admin/",
        )

    @override_settings(
        PUBLIC_BASE_URL="https://kidsmap.az",
        ALLOWED_HOSTS=["kidsmap.az", "www.kidsmap.az", "testserver"],
    )
    def test_www_alias_redirects_permanently_to_canonical_origin(self):
        for secure in (False, True):
            with self.subTest(secure=secure):
                response = self.client.get(
                    "/ru/catalog/",
                    {"category": "SPRT", "page": "2"},
                    secure=secure,
                    HTTP_HOST="www.kidsmap.az",
                )

                self.assertEqual(response.status_code, 301)
                self.assertEqual(
                    response["Location"],
                    "https://kidsmap.az/ru/catalog/?category=SPRT&page=2",
                )

    def test_legacy_azerbaijani_reviews_url_redirects_to_canonical_reviews_page(self):
        response = self.client.get("/az/reviews/?sort=likes", follow=False)

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], "/reviews/?sort=likes")

    @override_settings(
        PUBLIC_BASE_URL="https://kidsmap.az",
        ALLOWED_HOSTS=["admin.kidsmap.az", "kidsmap.az", "testserver"],
        ADMIN_HOST="admin.kidsmap.az",
    )
    def test_canonical_host_redirect_does_not_capture_admin_subdomain(self):
        response = self.client.get(
            "/ru/admin/login/",
            secure=True,
            HTTP_HOST="admin.kidsmap.az",
        )

        self.assertEqual(response.status_code, 200)

    @override_settings(
        PUBLIC_BASE_URL="https://kidsmap.az",
        ALLOWED_HOSTS=["admin.kidsmap.az", "kidsmap.az", "testserver"],
        ADMIN_HOST="admin.kidsmap.az",
    )
    def test_public_urls_on_admin_host_redirect_to_public_origin(self):
        for path in (
            "/auth/login/?next=/place/64-klub-dzyudo-ben/%23reviews",
            "/auth/register/?next=/place/64-klub-dzyudo-ben/%23reviews",
            "/place/64-klub-dzyudo-ben/?source=search",
        ):
            with self.subTest(path=path):
                response = self.client.get(
                    path,
                    secure=True,
                    HTTP_HOST="admin.kidsmap.az",
                )

                self.assertEqual(response.status_code, 301)
                self.assertEqual(response["Location"], f"https://kidsmap.az{path}")

    def test_production_nginx_keeps_admin_host_out_of_www_redirect_block(self):
        nginx_config = (settings.BASE_DIR / "deploy/nginx/kidsmap.az.conf").read_text(encoding="utf-8")

        self.assertIn("server_name www.kidsmap.az;", nginx_config)
        self.assertIn("server_name admin.kidsmap.az;", nginx_config)
        self.assertIn("server_name kidsmap.az admin.kidsmap.az;", nginx_config)

    @override_settings(
        PUBLIC_BASE_URL="https://kidsmap.az",
        ALLOWED_HOSTS=["preview.internal", "testserver"],
    )
    def test_public_seo_urls_ignore_request_host_when_origin_is_configured(self):
        response = self.client.get(
            "/ru/catalog/kruzhki-v-baku/",
            secure=True,
            HTTP_HOST="preview.internal",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            '<link rel="canonical" href="https://kidsmap.az/ru/catalog/kruzhki-v-baku/" />',
            html=False,
        )
        self.assertContains(
            response,
            '<meta property="og:url" content="https://kidsmap.az/ru/catalog/kruzhki-v-baku/" />',
            html=False,
        )
        self.assertContains(
            response,
            '<link rel="alternate" hreflang="az" href="https://kidsmap.az/catalog/kruzhki-v-baku/" />',
            html=False,
        )
        self.assertContains(response, '"item": "https://kidsmap.az/ru/"', html=False)
        self.assertNotContains(response, "preview.internal")

    def test_home_page_renders_interactive_map_without_google_maps_key(self):
        create_quality_place(
            name="Home Map Place",
            name_ru="Кружок для карты на главной",
            category="EDU",
            is_active=True,
            lat=40.4093,
            lng=49.8671,
        )

        response = self.client.get("/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="home-map"', html=False)
        self.assertContains(response, "leaflet@1.9.4/dist/leaflet.css")
        self.assertContains(response, "leaflet@1.9.4/dist/leaflet.js")
        self.assertContains(response, "home-map-data")
        self.assertContains(response, "css/pages/home_layout_map_bundle.css")
        self.assertNotContains(response, "css/pages/home_map_fx.css")

    def test_home_page_limits_recommended_places_to_four_cards(self):
        for idx in range(4):
            create_quality_place(
                name=f"Popular Place {idx + 1}",
                name_ru=f"Популярный кружок {idx + 1}",
                category="EDU",
                is_active=True,
                likes_count=10 - idx,
            )

        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["popular_places"]), 4)

    def test_home_rail_uses_the_catalog_place_card(self):
        place = create_quality_place(
            name="Rail card place",
            name_ru="Карточка ленты",
            category="EDU",
            is_home_recommended=True,
            phone1="+994501112233",
            photo=SimpleUploadedFile("rail-card.jpg", b"rail-card-image", content_type="image/jpeg"),
        )

        response = self.client.get("/ru/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="home-places-rail"', html=False)
        self.assertContains(response, f'data-place-id="{place.pk}"', html=False)
        self.assertContains(response, 'class="card place-card"', html=False)
        self.assertContains(response, "card-go-btn", html=False)
        self.assertNotContains(response, "card-media-blur-bg")

    def test_home_place_card_reveals_first_number_on_demand(self):
        place = create_quality_place(
            name="Callable Home Place",
            name_ru="Кружок с телефоном",
            category="EDU",
            phone1="+994501112233",
            phone2="+994551112233",
            is_home_recommended=True,
        )

        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="card-contact-toggle km-phone-control km-phone-control--card"', html=False)
        self.assertContains(response, f'data-phone-reveal="{place.pk}"', html=False)
        self.assertContains(response, 'data-phone-index="0"', html=False)
        self.assertNotContains(response, f'href="tel:{place.phone1}"', html=False)
        self.assertNotContains(response, place.phone1)

    def test_home_page_uses_admin_selected_recommendations_in_configured_order(self):
        create_quality_place(
            name="Automatic Popular Place",
            name_ru="Автоматически популярный кружок",
            category="EDU",
            likes_count=100,
        )
        second = create_quality_place(
            name="Second Recommended Place",
            name_ru="Вторая рекомендация",
            category="EDU",
            is_home_recommended=True,
            home_recommended_order=20,
        )
        first = create_quality_place(
            name="First Recommended Place",
            name_ru="Первая рекомендация",
            category="EDU",
            is_home_recommended=True,
            home_recommended_order=10,
        )

        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [place.pk for place in response.context["popular_places"]],
            [first.pk, second.pk],
        )

    def test_home_page_uses_compact_conversion_flow_without_dropping_seo_links(self):
        create_quality_place(
            name="Compact Home Place",
            name_ru="Место для компактной главной",
            category="EDU",
            is_active=True,
            lat=40.4093,
            lng=49.8671,
            likes_count=20,
        )

        response = self.client.get("/ru/", follow=True)

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        ordered_markers = (
            'class="home-hero panel',
            'id="home-map-section"',
            'class="home-places-rail"',
            'class="home-steps panel home-steps-lite',
            'id="add-place"',
            'class="panel home-faq-panel"',
        )
        # The interest/category section was explicitly removed from the homepage.
        self.assertNotContains(response, 'class="home-discover"', html=False)
        positions = [content.index(marker) for marker in ordered_markers]
        self.assertEqual(positions, sorted(positions))

        self.assertContains(response, 'class="home-search home-search-compact"', html=False)
        self.assertContains(response, "Открыть весь каталог")
        self.assertContains(response, "Ваше следующее любимое место")
        self.assertContains(response, "Как это работает")
        self.assertContains(response, "Добавить свое место")
        self.assertContains(response, "Частые вопросы о KidsMap")
        # Popular SEO links live beside search after removing the duplicate FAQ cloud.
        self.assertRegex(
            content,
            r'<div\b[^>]*\bclass="(?:[^"]*\s)?home-search-popular-row(?:\s[^"]*)?"',
        )
        self.assertContains(response, 'href="/ru/catalog/?category=EDU"', html=False)
        self.assertContains(response, "Курсы для детей в Азербайджане")
        self.assertContains(response, "Сравните варианты")
        self.assertContains(response, "Смотрите фото, цену, рейтинг, отзывы и расположение на карте.")
        self.assertNotContains(response, 'class="panel home-events"', html=False)
        self.assertNotContains(response, 'class="home-owner-showcase"', html=False)

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    def test_home_page_prefers_google_maps_when_key_is_configured(self):
        create_quality_place(
            name="Home Map Place",
            name_ru="Кружок для карты на главной",
            category="EDU",
            is_active=True,
            lat=40.4093,
            lng=49.8671,
        )

        response = self.client.get("/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "static/js/home_map_bundle.js")
        self.assertNotContains(response, 'id="home-map-sdk"')
        self.assertContains(response, 'data-home-map-google-src="https://maps.googleapis.com/maps/api/js?key=test-key')
        self.assertNotContains(response, "kidsMapInitHomeMap")

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    def test_home_map_uses_current_page_language_for_google_maps(self):
        create_quality_place(
            name="Home Map Place",
            name_ru="Кружок для карты на главной",
            category="EDU",
            is_active=True,
            lat=40.4093,
            lng=49.8671,
        )

        ru_response = self.client.get("/ru/", follow=True)
        en_response = self.client.get("/en/", follow=True)
        self.assertContains(ru_response, "&amp;language=ru&amp;region=AZ")
        self.assertContains(en_response, "&amp;language=en&amp;region=AZ")

    def test_home_page_links_shared_styles_and_the_phone_control(self):
        response = self.client.get("/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "css/public_shell.css", html=False)
        self.assertNotContains(response, "css/components/header.css", html=False)
        self.assertContains(response, 'src="/static/js/place_phone_reveal.js"', html=False)

    @override_settings(
        DEBUG=False,
        ALLOWED_HOSTS=["kidsmap.az"],
        GOOGLE_ANALYTICS_MEASUREMENT_ID="G-TEST123",
    )
    @override_settings(TESTING=False)
    def test_home_page_includes_google_analytics_tag_when_configured(self):
        response = self.client.get("/", HTTP_HOST="kidsmap.az", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "https://www.googletagmanager.com/gtag/js?id=G-TEST123")
        self.assertContains(response, 'data-measurement-id="G-TEST123"', html=False)

    def test_home_without_photo_stack_skips_gallery_assets(self):
        SiteGalleryImage.objects.filter(placement=SiteGalleryImage.PLACEMENT_HOME_HERO).delete()
        with patch("catalog.controllers.home_controller.HomeController._default_hero_gallery_items", return_value=[]):
            response = self.client.get("/")

        self.assertNotContains(response, "data-km-pstack-card")
        self.assertContains(response, "css/pages/home_hero.css", count=1)
        self.assertNotContains(response, "css/pages/home_hero_gallery.css")
        self.assertNotContains(response, "css/components/photo_viewer.css")
        self.assertNotContains(response, "css/components/photo_stack.css")
        self.assertNotContains(response, "css/pages/place_poster.css")
        self.assertNotContains(response, "js/home_hero_bundle.js")

    def test_home_page_renders_stack_with_controls_only_for_multiple_photos(self):
        for count in (1, 3):
            with self.subTest(count=count):
                SiteGalleryImage.objects.all().delete()
                for index in range(count):
                    SiteGalleryImage.objects.create(
                        placement=SiteGalleryImage.PLACEMENT_HOME_HERO,
                        image=SimpleUploadedFile(
                            f"hero-{index + 1}.jpg",
                            b"hero-image",
                            content_type="image/jpeg",
                        ),
                        title_ru=f"Фото {index + 1}",
                        order=index + 1,
                        is_active=True,
                    )

                response = self.client.get("/", follow=True)

                self.assertContains(response, "home-hero-stack")
                self.assertContains(response, "data-km-pstack-card", count=count)
                self.assertContains(response, "css/pages/home_hero_gallery.css", count=1)
                self.assertNotContains(response, "css/components/photo_stack.css")
                self.assertContains(response, "js/home_hero_bundle.js", count=1)
                self.assertNotContains(response, "css/pages/place_poster.css")
                self.assertNotContains(response, "data-home-hero-slider-track")
                if count == 1:
                    self.assertContains(response, "km-pstack--single")
                    self.assertNotContains(response, "data-km-pstack-next")
                else:
                    self.assertContains(response, "data-km-pstack-next", count=1)

    def test_home_page_includes_website_schema(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '"@type": "WebSite"', html=False)
        self.assertNotContains(response, '"SearchAction"')

    def test_home_page_does_not_show_site_reviews_teaser(self):
        SiteReview.objects.create(author_name="No Text", rating=4, text="")
        SiteReview.objects.create(author_name="With Text", rating=5, text="Очень полезный сервис для родителей.")

        response = self.client.get("/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("site_reviews_teaser", response.context)
        self.assertNotContains(response, 'id="site-reviews"', html=False)
        self.assertNotContains(response, "Очень полезный сервис для родителей.")

    def test_login_page_is_marked_noindex(self):
        response = self.client.get("/ru/auth/login/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<meta name="robots" content="noindex,follow" />', html=False)
        self.assertNotContains(response, '<meta name="googlebot"')

    def test_filtered_catalog_page_uses_noindex_and_itemlist_schema(self):
        create_quality_place(
            name="Seo Place",
            name_ru="SEO кружок", lat=None, lng=None,
            category="EDU",
            is_active=True,
            district="Ясамал",
        )

        response = self.client.get("/ru/catalog/", {"category": "EDU"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<meta name="robots" content="noindex,follow" />', html=False)
        self.assertContains(response, "<title>Образование для детей в Азербайджане | KidsMap</title>", html=False)
        self.assertContains(response, '"@type": "ItemList"', html=False)
        self.assertContains(response, '"@type": "BreadcrumbList"', html=False)

    def test_place_detail_page_includes_breadcrumb_and_aggregate_rating_schema(self):
        place = create_quality_place(
            name="Seo Place",
            name_ru="SEO кружок", description_ru="Занятия для детей и родителей с опытными педагогами.",
            category="EDU",
            is_active=True,
            district="Ясамал", lat=None, lng=None,
            rating_avg=4.7,
            rating_count=12,
        )

        # The assertions below are on Russian output, so ask for the Russian URL
        # rather than relying on whatever language a previous test left active.
        response = self.client.get(place_path_for_language(place, 'ru'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '"@type": "BreadcrumbList"', html=False)
        self.assertContains(response, '"AggregateRating"', html=False)
        self.assertContains(response, "<title>SEO кружок — Образование для детей в регионе Баку, Ясамальский район | KidsMap</title>", html=False)

    def test_seo_landing_breadcrumbs_include_the_catalog_level(self):
        response = self.client.get("/ru/catalog/kruzhki-v-baku/")

        self.assertEqual(response.status_code, 200)
        # The landing lives under /catalog/<slug>/, so the catalog is its parent
        # in both the visible trail and the BreadcrumbList markup.
        self.assertContains(response, '<a class="km-breadcrumbs__link" href="/ru/catalog/">Каталог</a>', html=False)
        self.assertContains(response, '"position": 3', html=False)

    def test_catalog_page_renders_visible_breadcrumbs(self):
        response = self.client.get("/ru/catalog/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            '<span class="km-breadcrumbs__current" aria-current="page">Каталог</span>',
            html=False,
        )

    def test_filtered_catalog_breadcrumbs_match_the_place_card_trail(self):
        create_quality_place(
            name="Seo Place",
            name_ru="SEO кружок",
            category="EDU",
            is_active=True,
            district="Ясамал",
        )

        response = self.client.get("/ru/catalog/", {"category": "EDU"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<a class="km-breadcrumbs__link" href="/ru/catalog/">Каталог</a>', html=False)
        self.assertContains(
            response,
            '<span class="km-breadcrumbs__current" aria-current="page">Образование</span>',
            html=False,
        )
        self.assertContains(response, '"position": 3', html=False)

    def test_bare_place_segment_redirects_to_catalog(self):
        # Breadcrumbs name the catalog as the parent of a place card, so the
        # /place/ segment must resolve instead of returning 404.
        response = self.client.get("/ru/place/")

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.headers["Location"], "/ru/catalog/")

    def test_place_detail_page_renders_visible_breadcrumbs(self):
        place = create_quality_place(
            name="Seo Place",
            name_ru="SEO кружок",
            category="EDU",
            is_active=True,
            district="Ясамал",
        )

        response = self.client.get(place_path_for_language(place, 'ru'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-label="Хлебные крошки"', html=False)
        self.assertContains(response, '<a class="km-breadcrumbs__link" href="/ru/catalog/" lang="ru">Каталог</a>', html=False)
        self.assertContains(
            response,
            '<a class="km-breadcrumbs__link" href="/ru/catalog/?category=EDU" lang="ru">Образование</a>',
            html=False,
        )
        self.assertContains(
            response,
            '<span class="km-breadcrumbs__current" aria-current="page" lang="ru">SEO кружок</span>',
            html=False,
        )
        # The visible trail and the BreadcrumbList markup must stay in sync.
        self.assertContains(response, '"position": 4', html=False)

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    def test_place_detail_map_pin_and_link_open_directions(self):
        place = create_quality_place(
            name="Directions Place",
            name_ru="Место с маршрутом",
            lat=40.4093,
            lng=49.8671,
        )

        with override("ru"):
            response = self.client.get(place.get_absolute_url(), follow=True)

        directions_url = (
            "https://www.google.com/maps/dir/?api=1"
            "&destination=40.4093,49.8671"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["map_open_url"], directions_url)
        self.assertContains(
            response,
            f'data-map-open-url="{directions_url.replace("&", "&amp;")}"',
            html=False,
        )
        from django.contrib.staticfiles import finders

        asset_path = "js/place_detail_map_bundle.js"
        html = response.content.decode()
        _, lazy_template, assets = html.partition('<template data-scripts-near="#detail-map">')
        self.assertTrue(lazy_template)
        assets = assets.partition("</template>")[0]
        self.assertIn('href="/static/css/components/google_maps.css"', assets)
        self.assertLess(assets.index(asset_path), assets.index("callback=kidsMapInitDetailMap"))
        self.assertEqual(html.count("callback=kidsMapInitDetailMap"), 1)
        marker_source = Path(finders.find(asset_path)).read_text()
        self.assertIn("marker.addListener('click'", marker_source)
        self.assertIn("window.location.assign(mapOpenUrl)", marker_source)
        self.assertNotContains(response, "marker.addListener('click'", html=False)
        self.assertContains(response, "Проложить маршрут")

    @override_settings(GOOGLE_MAPS_API_KEY="")
    def test_place_detail_map_embed_url_and_title_are_passed_as_data(self):
        from catalog.testcases.utils import create_quality_place

        place = create_quality_place(name="Embedded map place", name_ru="Место на карте",
                                     lat=40.4093, lng=49.8671)
        response = self.client.get(place_path_for_language(place, "ru"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-map-embed-title="Карта места"')
        self.assertContains(response, 'data-map-embed-url="https://maps.google.com/')
        self.assertNotContains(response, "callback=kidsMapInitDetailMap")

    def test_place_detail_page_reveals_all_phone_numbers_on_demand(self):
        place = create_quality_place(
            name="Multiple phones place",
            name_ru="Кружок с несколькими телефонами",
            category="EDU",
            phone1="+994501112233",
            phone2="+994551112233",
            phone3="+994701112233",
        )

        response = self.client.get(place.get_absolute_url())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'data-phone-reveal="{place.pk}"', html=False)
        for index, phone in enumerate(place.phone_numbers):
            self.assertContains(response, f'data-phone-index="{index}"', html=False)
            self.assertNotContains(response, f'href="tel:{phone}"', html=False)
            self.assertNotContains(response, phone)

    def test_robots_txt_disallows_private_sections(self):
        response = self.client.get("/robots.txt")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Disallow: /auth/")
        self.assertContains(response, "Disallow: /account/")
        self.assertContains(response, "Disallow: /admin/")
        self.assertContains(response, "Disallow: /ru/auth/")
        self.assertContains(response, "Sitemap: http://testserver/sitemap.xml")

    def test_sitemap_includes_all_languages_and_hreflang_alternates(self):
        place = create_quality_place(
            name="Sitemap place",
            name_ru="Место для sitemap",
            name_en="Sitemap place", description_ru="Занятия для детей с опытными педагогами.",
            description_en="Classes for children led by experienced teachers.",
            category="EDU",
            is_active=True,
            district="Баку",
        )

        response = self.client.get("/sitemap.xml")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'xmlns:xhtml="http://www.w3.org/1999/xhtml"', html=False)
        self.assertContains(response, "<loc>http://testserver/</loc>", html=False)
        self.assertContains(response, "<loc>http://testserver/ru/</loc>", html=False)
        self.assertContains(response, "<loc>http://testserver/en/</loc>", html=False)
        self.assertContains(response, f"<loc>http://testserver{place.get_absolute_url()}</loc>", html=False)
        self.assertContains(response, f'<xhtml:link rel="alternate" hreflang="ru" href="http://testserver{place_path_for_language(place, "ru")}"', html=False)
        self.assertContains(response, f'<xhtml:link rel="alternate" hreflang="en" href="http://testserver{place_path_for_language(place, "en")}"', html=False)
        self.assertContains(response, f'<xhtml:link rel="alternate" hreflang="x-default" href="http://testserver{place.get_absolute_url()}"', html=False)

    @override_settings(
        PUBLIC_BASE_URL="https://kidsmap.az",
        ALLOWED_HOSTS=["preview.internal", "testserver"],
    )
    def test_sitemap_and_robots_use_configured_public_origin(self):
        sitemap_response = self.client.get(
            "/sitemap.xml",
            secure=True,
            HTTP_HOST="preview.internal",
        )
        robots_response = self.client.get(
            "/robots.txt",
            secure=True,
            HTTP_HOST="preview.internal",
        )

        self.assertEqual(sitemap_response.status_code, 200)
        self.assertContains(sitemap_response, "<loc>https://kidsmap.az/</loc>", html=False)
        self.assertContains(
            sitemap_response,
            '<xhtml:link rel="alternate" hreflang="ru" href="https://kidsmap.az/ru/"',
            html=False,
        )
        self.assertNotContains(sitemap_response, "preview.internal")
        self.assertEqual(robots_response.status_code, 200)
        self.assertContains(robots_response, "Sitemap: https://kidsmap.az/sitemap.xml")

    def test_sitemap_xml_is_valid_xml(self):
        create_quality_place(name="Valid XML test place", category="EDU")
        response = self.client.get("/sitemap.xml")

        self.assertEqual(response.status_code, 200)
        self.assertIn("application/xml", response["Content-Type"])
        self.assertNotIn("X-Robots-Tag", response.headers)
        self.assertEqual(
            response.content.splitlines()[:2],
            [
                b'<?xml version="1.0" encoding="utf-8"?>',
                b'<?xml-stylesheet type="text/xsl" href="/sitemap.xsl"?>',
            ],
        )

        import xml.etree.ElementTree as ET
        try:
            root = ET.fromstring(response.content)
        except ET.ParseError as exc:
            self.fail(f"sitemap.xml is not valid XML: {exc}")

        self.assertEqual(root.tag, "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset")
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        urls = root.findall("s:url", ns)
        self.assertGreater(len(urls), 0)
        for url_el in urls:
            loc = url_el.find("s:loc", ns)
            self.assertIsNotNone(loc, "Every <url> must have a <loc>")
            self.assertTrue(
                loc.text.startswith("http://") or loc.text.startswith("https://"),
                f"URL must be absolute: {loc.text}",
            )

    def test_sitemap_excludes_place_new(self):
        response = self.client.get("/sitemap.xml")

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "/catalog/new/")

    def test_sitemap_excludes_draft_places(self):
        create_quality_place(
            name="Draft place",
            name_az="Qaralama məkan",
            category="EDU",
            status=Place.STATUS_DRAFT,
        )
        published = create_quality_place(
            name="Published place",
            name_az="Nəşr olunmuş məkan",
            category="EDU",
        )

        response = self.client.get("/sitemap.xml")

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Draft place")
        self.assertContains(response, published.get_absolute_url())

    def test_sitemap_excludes_deleted_places(self):
        from django.utils import timezone
        deleted = create_quality_place(
            name="Deleted place",
            name_az="Silinmiş məkan",
            category="EDU",
        )
        deleted.deleted_at = timezone.now()
        deleted.save(update_fields=["deleted_at"])

        response = self.client.get("/sitemap.xml")

        self.assertNotContains(response, deleted.get_absolute_url())

    def test_sitemap_has_no_duplicate_urls(self):
        create_quality_place(name="Unique place", category="EDU")

        response = self.client.get("/sitemap.xml")

        import xml.etree.ElementTree as ET
        root = ET.fromstring(response.content)
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [u.find("s:loc", ns).text for u in root.findall("s:url", ns)]
        self.assertEqual(len(locs), len(set(locs)), f"Duplicate URLs found: {[l for l in locs if locs.count(l) > 1]}")

    def test_sitemap_lastmod_matches_model_updated_at(self):
        place = create_quality_place(name="Lastmod check place", name_az="Lastmod yoxlama məkanı", category="EDU")

        response = self.client.get("/sitemap.xml")

        import xml.etree.ElementTree as ET
        root = ET.fromstring(response.content)
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}

        place_path = place.get_absolute_url()
        found = False
        for url_el in root.findall("s:url", ns):
            loc = url_el.find("s:loc", ns)
            if loc is not None and loc.text.endswith(place_path):
                lastmod = url_el.find("s:lastmod", ns)
                self.assertIsNotNone(lastmod, "Place URL must have lastmod")
                expected_date = timezone.localtime(place.updated_at).strftime("%Y-%m-%d")
                self.assertTrue(
                    lastmod.text.startswith(expected_date),
                    f"lastmod {lastmod.text} should start with {expected_date}",
                )
                found = True
                break

        self.assertTrue(found, f"Place URL ending with {place_path} not found in sitemap")

    def test_sitemap_does_not_contain_changefreq_or_priority(self):
        create_quality_place(name="Clean sitemap place", category="EDU")

        response = self.client.get("/sitemap.xml")

        self.assertNotContains(response, "<changefreq>")
        self.assertNotContains(response, "<priority>")

    def test_seo_landing_uses_matching_language_content_and_hreflang(self):
        checks = (
            (
                "/catalog/kruzhki-v-baku/",
                "Bakıda uşaqlar üçün dərnəklər",
                "http://testserver/catalog/kruzhki-v-baku/",
            ),
            (
                "/ru/catalog/kruzhki-v-baku/",
                "Кружки в Баку для детей",
                "http://testserver/ru/catalog/kruzhki-v-baku/",
            ),
            (
                "/en/catalog/kruzhki-v-baku/",
                "Kids' clubs in Baku",
                "http://testserver/en/catalog/kruzhki-v-baku/",
            ),
        )

        for path, heading, canonical in checks:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, heading)
                self.assertContains(response, " | KidsMap</title>", html=False)
                self.assertContains(response, f'<link rel="canonical" href="{canonical}" />', html=False)
                self.assertContains(response, '<meta property="og:description"', html=False)
                self.assertContains(response, '<meta name="twitter:description"', html=False)
                self.assertContains(response, '<link rel="alternate" hreflang="az" href="http://testserver/catalog/kruzhki-v-baku/" />', html=False)
                self.assertContains(response, '<link rel="alternate" hreflang="ru" href="http://testserver/ru/catalog/kruzhki-v-baku/" />', html=False)
                self.assertContains(response, '<link rel="alternate" hreflang="en" href="http://testserver/en/catalog/kruzhki-v-baku/" />', html=False)

    def test_home_map_popup_uses_main_photo_preview(self):
        place = Place.objects.create(
            name="Home Map Place",
            name_ru="Кружок для карты на главной",
            category="EDU",
            is_active=True,
            status=Place.STATUS_PUBLISHED,
            lat=40.4093,
            lng=49.8671,
            age_from=6,
            age_to=12,
            address="Баку, ул. Низами, 10",
            price_from=50,
            price_to=80,
            description_ru=(
                "Достаточно подробное описание карточки, чтобы место прошло фильтры "
                "публичной выдачи и отобразилось на главной карте. "
                "Текст специально сделан длиннее минимального порога для public-выдачи. "
                "Здесь есть формат занятий, возрастная группа, полезные детали для родителей "
                "и ещё одна фраза, чтобы описание уверенно прошло проверку длины."
            ),
            phone1="+994501112233",
            schedule="Пн-Пт 10:00-18:00",
            website="https://example.com/home-map-place",
            photo=SimpleUploadedFile("popup-main.png", b"main-image", content_type="image/png"),
            cover_photo=SimpleUploadedFile("popup-cover.png", b"cover-image", content_type="image/png"),
        )

        response = self.client.get("/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["map_places"][0]["image_url"], place.photo.url)
        self.assertTrue(response.context["map_places"][0]["price"])
        self.assertContains(response, "home-map-data")
        self.assertContains(response, place.photo.url)

    def test_home_map_search_text_includes_subcategory_name(self):
        category = Category.objects.create(code="SPORT", name="Sport", name_ru="Спорт")
        subcategory = Subcategory.objects.create(
            category=category,
            code="judo-test",
            name="Judo",
            name_ru="Дзюдо",
        )
        Place.objects.create(
            name="Judo Place",
            name_ru="Секция дзюдо",
            category=category.code,
            subcategory=subcategory,
            is_active=True,
            status=Place.STATUS_PUBLISHED,
            lat=40.4093,
            lng=49.8671,
            age_from=6,
            age_to=12,
            district="Ясамал",
            address="Баку, ул. Низами, 10",
            price_from=60,
            price_to=90,
            description_ru=(
                "Достаточно подробное описание карточки, чтобы место прошло фильтры "
                "публичной выдачи и отобразилось на главной карте. "
                "Текст специально сделан длиннее минимального порога для public-выдачи. "
                "Здесь есть формат занятий, возрастная группа, полезные детали для родителей "
                "и ещё одна фраза, чтобы описание уверенно прошло проверку длины."
            ),
            phone1="+994501112233",
            schedule="Пн-Пт 10:00-18:00",
            website="https://example.com/judo-place",
        )

        response = self.client.get("/", follow=True)

        self.assertEqual(response.status_code, 200)
        # Map search now uses the shared server endpoint, including subcategory filters.
        point = response.context["map_places"][0]
        filtered = self.client.get(reverse('public_map'), {'category': category.pk, 'subcategory': subcategory.pk})
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual([p['id'] for p in filtered.json()['points']], [point['id']])
        self.assertEqual(filtered.json()['points'][0]['members'][0]['id'], point['id'])
        wrong = self.client.get(reverse('public_map'), {'category': 'EDU'})
        self.assertEqual(wrong.json()['points'], [])

    def test_public_site_css_uses_subset_font_without_heavy_ttf(self):
        css_path = Path(settings.BASE_DIR) / "static" / "css" / "core.css"
        self.assertTrue(css_path.exists())
        css = css_path.read_text(encoding="utf-8")
        self.assertIn("ChironGoRoundTC-PublicSubset.woff2", css)
        self.assertIn("Chiron GoRound TC Public", css)
        self.assertNotIn("ChironGoRoundTC-VariableFont_wght.ttf", css)
        font = css_path.parent.parent / "fonts" / "chiron" / "ChironGoRoundTC-PublicSubset.woff2"
        self.assertLessEqual(font.stat().st_size, 58_000)
        self.assertIn("unicode-range: U+0-45F, U+530-10FFFF", css)
        self.assertIn("unicode-range: U+460-52F", css)
        extended = font.with_name("ChironGoRoundTC-PublicExtendedCyrillic.woff2")
        self.assertLessEqual(extended.stat().st_size, 28_000)

    def test_collectstatic_builds_manifest_for_public_assets_in_production_mode(self):
        with TemporaryDirectory() as tmp_dir:
            manifest_root = Path(tmp_dir)
            production_storages = {
                "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                "staticfiles": {"BACKEND": "config.static_styles.PublicStaticFilesStorage"},
            }

            site = SiteSettings.get_solo()
            site.events_section_enabled = True
            site.specialists_section_enabled = True
            site.save(update_fields=["events_section_enabled", "specialists_section_enabled"])
            category, _ = Category.objects.get_or_create(code="ART", defaults={"name": "QA events"})
            start = timezone.now() + timedelta(days=2)
            Event.objects.create(
                name="QA catalog CSS event", status=Event.STATUS_PUBLISHED, category=category,
                start_datetime=start, end_datetime=start + timedelta(hours=2),
            )
            for index in range(13):
                Specialist.objects.create(
                    name=f"QA teacher {index}", status=Specialist.STATUS_PUBLISHED, is_active=True,
                )
            place = create_ready_place(name="QA CSS budget homepage", lat=None, lng=None)
            gallery_image = settings.BASE_DIR / "static/img/guides/choice-judo.webp"
            SiteGalleryImage.objects.create(
                placement=SiteGalleryImage.PLACEMENT_HOME_HERO, is_active=True,
                image=SimpleUploadedFile("qa-hero-budget.webp", gallery_image.read_bytes(), content_type="image/webp"),
            )
            with override_settings(
                DEBUG=False, STATIC_ROOT=manifest_root, STATIC_URL="/static/", STORAGES=production_storages,
            ):
                call_command("collectstatic", interactive=False, verbosity=0, clear=True)
                for language in ("az", "ru", "en"):
                    with self.subTest(language=language, home="without map"), override(language):
                        response = self.client.get(reverse("home"))
                        self.assertContains(response, "data-places-rail")
                        self.assertNotContains(response, 'id="home-map-section"')
                        raw, gzip, brotli = initial_stylesheet_sizes(
                            response.content.decode(response.charset), manifest_root,
                        )
                        self.assertLessEqual(raw, 300_000)
                        self.assertLessEqual(gzip, 60_000)
                        self.assertLessEqual(brotli, 60_000)

                    with override(language):
                        afisha = reverse("events_landing")
                    for mode in ("list", "calendar"):
                        with self.subTest(language=language, mode=mode):
                            response = self.client.get(afisha, {"view": "calendar"} if mode == "calendar" else {})
                            self.assertEqual(response.status_code, 200)
                            raw, gzip, brotli = initial_stylesheet_sizes(
                                response.content.decode(response.charset), manifest_root,
                            )
                            self.assertGreater(raw, 0)
                            self.assertLessEqual(raw, 300_000)
                            self.assertLessEqual(brotli, 60_000)
                            if mode == "list":
                                self.assertLessEqual(gzip, 60_000)

                    with self.subTest(language=language, catalog="filled"), override(language):
                        response = self.client.get(reverse("place_list"))
                        self.assertContains(response, 'class="card place-card')
                        raw, gzip, brotli = initial_stylesheet_sizes(
                            response.content.decode(response.charset), manifest_root,
                        )
                        self.assertGreater(raw, 0)
                        self.assertLessEqual(raw, 300_000)
                        self.assertLessEqual(gzip, 60_000)
                        self.assertLessEqual(brotli, 60_000)

                    with self.subTest(language=language, catalog="empty"), override(language):
                        response = self.client.get(reverse("place_list"), {"q": "empty-css-budget-fixture"})
                        self.assertContains(response, "data-catalog-card-styles")
                        self.assertNotContains(response, 'class="card place-card')
                        raw, gzip, brotli = initial_stylesheet_sizes(
                            response.content.decode(response.charset), manifest_root,
                        )
                        self.assertGreater(raw, 0)
                        self.assertLessEqual(raw, 300_000)
                        self.assertLessEqual(gzip, 60_000)
                        self.assertLessEqual(brotli, 60_000)

                    with self.subTest(language=language, catalog="events"), override(language):
                        response = self.client.get(reverse("place_list"), {"event_type": "temporary"})
                        self.assertContains(response, 'class="card event-card"')
                        self.assertNotContains(response, 'class="card place-card')
                        raw, gzip, brotli = initial_stylesheet_sizes(
                            response.content.decode(response.charset), manifest_root,
                        )
                        self.assertGreater(raw, 0)
                        self.assertLessEqual(raw, 300_000)
                        self.assertLessEqual(gzip, 60_000)
                        self.assertLessEqual(brotli, 60_000)

                    with override(language):
                        directory = reverse("specialist_list")
                    for page in (1, 2):
                        with self.subTest(language=language, specialist_page=page):
                            response = self.client.get(directory, {"page": page} if page > 1 else {})
                            self.assertContains(response, "QA teacher")
                            raw, gzip, brotli = initial_stylesheet_sizes(
                                response.content.decode(response.charset), manifest_root,
                            )
                            self.assertGreater(raw, 0)
                            self.assertLessEqual(raw, 300_000)
                            self.assertLessEqual(brotli, 60_000)
                            self.assertLessEqual(gzip, 60_000)

                Place.objects.filter(pk=place.pk).update(lat=40.41, lng=49.85)
                cache.clear()
                for language in ("az", "ru", "en"):
                    with self.subTest(language=language, home="with map"), override(language):
                        response = self.client.get(reverse("home"))
                        self.assertContains(response, 'id="home-map-section"')
                        self.assertContains(response, 'data-places-rail')
                        self.assertContains(response, 'data-km-pstack-card')
                        raw, gzip, brotli = initial_stylesheet_sizes(
                            response.content.decode(response.charset), manifest_root,
                        )
                        self.assertLessEqual(raw, 300_000)
                        self.assertLessEqual(gzip, 60_000)
                        self.assertLessEqual(brotli, 60_000)

                Place.objects.filter(pk=place.pk).update(lat=None, lng=None)
                cache.clear()
                self.assert_place_detail_css_budgets(manifest_root)
                self.assert_interactive_catalog_css_budget(manifest_root)
                self.assert_owner_place_css_budgets(manifest_root)
                for language in ("az", "ru", "en"):
                    with override(language):
                        newest = reverse("place_new")
                    for populated, params in ((True, {}), (False, {"q": "empty-newest-css-budget-fixture"})):
                        with self.subTest(language=language, newest_populated=populated):
                            response = self.client.get(newest, params)
                            self.assertEqual(response.status_code, 200)
                            self.assertEqual(bool(response.context["timeline_places"]), populated)
                            raw, gzip, brotli = initial_stylesheet_sizes(
                                response.content.decode(response.charset), manifest_root,
                            )
                            self.assertGreater(raw, 0)
                            self.assertLessEqual(raw, 300_000)
                            self.assertLessEqual(gzip, 60_000)
                            self.assertLessEqual(brotli, 60_000)

                member = User.objects.create_user(username="qa-css-favorites")
                self.client.force_login(member)
                for has_favorites in (False, True):
                    if has_favorites:
                        PlaceLike.objects.create(user=member, place=place)
                    for language in ("az", "ru", "en"):
                        with self.subTest(language=language, favorites=has_favorites), override(language):
                            response = self.client.get(reverse("account_favorites"))
                            self.assertEqual(response.status_code, 200)
                            self.assertEqual(bool(response.context["favorite_entries"]), has_favorites)
                            raw, gzip, brotli = initial_stylesheet_sizes(
                                response.content.decode(response.charset), manifest_root,
                            )
                            self.assertGreater(raw, 0)
                            self.assertLessEqual(raw, 300_000)
                            self.assertLessEqual(gzip, 60_000)
                            self.assertLessEqual(brotli, 60_000)

            manifest_path = manifest_root / "staticfiles.json"
            self.assertTrue(manifest_path.exists())

            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            paths = manifest.get("paths", {})

            for asset in (
                "css/site.css", "css/core.css", "css/public_base.css", "css/tokens.css", "css/public_shell.css",
                "css/components/mappy.css", "css/components/mappy_home.css",
                "css/pages/home_hero.css",
                "css/pages/faq.css", "img/icon/public-card-symbols.svg",
                "css/components/photo_stack.css", "css/pages/place_poster.css", "css/pages/home_hero_gallery.css",
                "css/components/km_card_refine.css",
                "css/components/public_detail_shared.css", "css/pages/public_entities.css",
                "css/components/km_controls.css", "css/components/km_native_fields.css",
                "css/components/km_controls_ranges_bundle.css", "css/components/km_controls_catalog_bundle.css",
                "css/pages/afisha-collections.css", "css/pages/afisha-calendar-bundle.css",
                "css/pages/owner_place_form.css", "css/components/owner_map_picker.css",
                "js/home_hero_bundle.js", "js/home_map_bundle.js", "js/place_detail_bundle.js",
                "js/place_detail_map_bundle.js",
            ):
                with self.subTest(asset=asset):
                    self.assertIn(asset, paths)
                    self.assertNotEqual(asset, paths[asset])
                    self.assertTrue((manifest_root / paths[asset]).is_file())
            auth_hero = paths["img/auth/auth-hero-baku.webp"]
            auth_forms = (manifest_root / paths["css/components/auth_forms_bundle.css"]).read_text()
            verify = (manifest_root / paths["css/pages/auth_verify_bundle.css"]).read_text()
            self.assertIn(auth_hero, auth_forms)
            self.assertLess(auth_forms.index(".page-account_login .auth-panel"), auth_forms.index(".login-actions"))
            self.assertLess(verify.index(".page-account_verify_email .auth-panel"), verify.index(".verify-page-shell"))
            self.assertIn("img/logo.svg", paths)
            self.assertIn("fonts/chiron/ChironGoRoundTC-PublicSubset.woff2", paths)
            self.assertIn("fonts/chiron/ChironGoRoundTC-PublicExtendedCyrillic.woff2", paths)
            self.assertIn("js/doodle_background.js", paths)
            self.assertIn("admin/css/pages/kidsmap_changelist.css", paths)
            self.assertIn("admin/css/kidsmap_taxonomy.css", paths)
            self.assertIn("admin/js/kidsmap_place_changelist.js", paths)
            self.assertIn("admin/js/kidsmap_place_form.js", paths)

    @override_settings(GOOGLE_MAPS_API_KEY="local-budget-key")
    def assert_interactive_catalog_css_budget(self, manifest_root):
        client = Client()
        client.force_login(User.objects.create_user(username="catalog-css-budget"))
        notice = CookieStorage(RequestFactory().get("/"))
        notice.add(WARNING, "QA catalog stylesheet budget notice")
        notice_response = HttpResponse()
        notice.update(notice_response)
        client.cookies[notice.cookie_name] = notice_response.cookies[notice.cookie_name].value

        with override("ru"):
            response = client.get(reverse("place_list"))
        self.assertContains(response, "QA catalog stylesheet budget notice")
        self.assertContains(response, 'class="card place-card')
        self.assertContains(response, 'data-map-provider="google"')

        # Confirmed by the mobile browser journey through the footer, menu,
        # shared marker, phone disclosure and category and district filters.
        deferred_assets = (
            "css/pages/catalog_lower_sections.css",
            "css/components/header_drawer_account.css",
            "css/pages/catalog_map.css",
            "css/pages/catalog_map_cards.css",
            "css/components/google_map_chooser.css",
            "css/components/phone_reveal_group.css",
            "css/pages/catalog_filter_sheet.css",
            "css/components/km_filter_menus.css",
            "css/components/location_tree_options.css",
        )
        raw, gzip, brotli = initial_stylesheet_sizes(
            response.content.decode(response.charset),
            manifest_root,
            (staticfiles_storage.url(asset) for asset in deferred_assets),
        )
        with self.subTest(raw=raw, gzip=gzip, brotli=brotli):
            self.assertLessEqual(raw, 300_000)
            self.assertLessEqual(gzip, 60_000)
            self.assertLessEqual(brotli, 60_000)

    def assert_owner_place_css_budgets(self, manifest_root):
        owner = User.objects.create_user(username="owner-css-budget")
        place = create_ready_place(name="QA owner editor CSS", owner=owner)
        client = Client()
        client.force_login(owner)
        for language in ("az", "ru", "en"):
            with override(language):
                urls = (
                    reverse("owner_place_create") + "?type=permanent&fresh=1",
                    reverse("owner_place_edit", args=[place.pk]),
                )
            for url in urls:
                with self.subTest(language=language, editor=url):
                    response = client.get(url)
                    self.assertContains(response, 'data-place-mode="continuous"')
                    raw, gzip, brotli = initial_stylesheet_sizes(
                        response.content.decode(response.charset), manifest_root,
                    )
                    self.assertGreater(raw, 0)
                    self.assertLessEqual(raw, 300_000)
                    self.assertLessEqual(gzip, 60_000)
                    self.assertLessEqual(brotli, 60_000)

    def assert_place_detail_css_budgets(self, manifest_root):
        place = create_ready_place(name="QA place detail CSS", lat=40.4, lng=49.8)
        for state in ("basic", "related", "review"):
            if state == "related":
                create_ready_place(name="QA nearby CSS", lat=40.401, lng=49.801)
                start = timezone.now() + timedelta(days=2)
                Event.objects.create(
                    name="QA event CSS",
                    related_place=place,
                    category_id=place.category_id,
                    status=Event.STATUS_PUBLISHED,
                    start_datetime=start,
                    end_datetime=start + timedelta(hours=2),
                )
            if state == "review":
                PlaceReview.objects.create(place=place, rating=5, text="Sample review for CSS.", author_name="QA")
            cache.clear()
            for language in ("az", "ru", "en"):
                with self.subTest(place_detail=state, language=language), override(language):
                    response = self.client.get(place.get_absolute_url())
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(bool(response.context["nearby_places"]), state != "basic")
                    self.assertEqual(bool(response.context["place_events"]), state != "basic")
                    self.assertEqual(bool(response.context["place_reviews"]), state == "review")
                    raw, gzip, brotli = initial_stylesheet_sizes(
                        response.content.decode(response.charset), manifest_root,
                    )
                    self.assertGreater(raw, 0)
                    self.assertLessEqual(raw, 300_000)
                    self.assertLessEqual(gzip, 60_000)
                    self.assertLessEqual(brotli, 60_000)

    @override_settings(MEDIA_CACHE_MAX_AGE=3600)
    def test_media_serve_view_sets_cache_headers(self):
        request = RequestFactory().get("/media/example.jpg")
        response = HttpResponse(b"content", content_type="image/jpeg")

        with patch("config.views.serve_static_file", return_value=response) as serve_mock:
            served = serve_media_file(request, "example.jpg")

        serve_mock.assert_called_once_with(request, "example.jpg", document_root=settings.MEDIA_ROOT)
        self.assertEqual(served["Cache-Control"], "public, max-age=3600")
        self.assertEqual(served["X-Content-Type-Options"], "nosniff")

    def test_header_exposes_account_and_all_language_controls(self):
        response = self.client.get("/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "user-entry-link")
        self.assertContains(response, 'id="km-site-header"')
        self.assertContains(response, "km-login-btn")
        self.assertContains(response, "lang-flag-icon")
        self.assertContains(response, "img/flags/ru.webp")
        self.assertContains(response, "img/flags/az.webp")
        self.assertContains(response, "img/flags/en.webp")
        self.assertContains(response, "km-lang-btn")
        for language in ("az", "ru", "en"):
            self.assertContains(response, f'hreflang="{language}"')
        self.assertContains(response, 'aria-expanded="false"')

class TestCatalogContentSettingsWiring(TestCase):
    def test_default_metro_station_list_contains_all_open_baku_metro_stations(self):
        settings_obj = CatalogContentSettings.get_solo()
        settings_obj.metro_stations_json = []
        settings_obj.save(update_fields=["metro_stations_json", "updated_at"])

        # The previous public-page test may leave another locale active in the
        # current thread. A form request always has an explicit URL language.
        with override("az"):
            form = OwnerPlaceCreateForm()
        metro_values = [value for value, _label in form.fields["metro"].choices if value]

        self.assertEqual(len(metro_values), 27)
        self.assertIn("Memar Əcəmi-2", metro_values)

    def test_home_page_uses_catalog_settings_districts(self):
        settings_obj = CatalogContentSettings.get_solo()
        settings_obj.districts_json = ["Тестовый район"]
        settings_obj.save(update_fields=["districts_json", "updated_at"])
        create_quality_place(
            name="District Visible",
            name_ru="Район в фильтре",
            district="Тестовый район", lat=None, lng=None,
        )

        response = self.client.get("/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["value"] for item in response.context["home_districts"]], ["тестовый район"])

    def test_owner_place_form_uses_catalog_settings_metro_options(self):
        settings_obj = CatalogContentSettings.get_solo()
        settings_obj.metro_stations_json = ["Тестовое метро"]
        settings_obj.save(update_fields=["metro_stations_json", "updated_at"])

        form = OwnerPlaceCreateForm()
        metro_values = [value for value, _label in form.fields["metro"].choices]

        self.assertIn("Тестовое метро", metro_values)
        self.assertNotIn("Иншаатчылар", metro_values)

    def test_owner_place_form_uses_only_main_photo_field(self):
        form = OwnerPlaceCreateForm()

        self.assertIn("photo", form.fields)
        self.assertNotIn("cover_photo", form.fields)

    def test_place_gallery_files_prefers_main_photo_before_cover(self):
        place = Place.objects.create(
            name="Media Place",
            name_ru="Медиа-кружок",
            category="EDU",
            photo=SimpleUploadedFile("main-photo.png", b"main-image", content_type="image/png"),
            cover_photo=SimpleUploadedFile("cover-photo.png", b"cover-image", content_type="image/png"),
        )

        files = place.gallery_files()

        self.assertEqual(len(files), 1)
        self.assertIn("main-photo", files[0].name)

    def test_place_gallery_files_uses_cover_photo_only_as_fallback(self):
        place = Place.objects.create(
            name="Fallback Media Place",
            name_ru="Медиа без главного фото",
            category="EDU",
            photo=None,
            cover_photo=SimpleUploadedFile("cover-photo.png", b"cover-image", content_type="image/png"),
        )

        files = place.gallery_files()

        self.assertEqual(len(files), 1)
        self.assertIn("cover-photo", files[0].name)

    def test_place_public_media_ignores_missing_storage_files(self):
        place = Place.objects.create(
            name="Missing Media Place",
            name_ru="Место без файла",
            category="EDU",
            photo="places/missing-public-image.jpg",
        )

        self.assertEqual(place.gallery_files(), [])
        self.assertIsNone(place.public_image_file)
        self.assertEqual(place.public_image_url, "")
        self.assertFalse(place.has_public_image)

    def test_catalog_filter_values_are_sorted_alphabetically(self):
        settings_obj = CatalogContentSettings.get_solo()
        settings_obj.districts_json = ["Забрат", "Ахмедлы", "Бинагади"]
        settings_obj.metro_stations_json = ["Нариман Нариманов", "20 Января", "Азадлыг проспекти"]
        settings_obj.save(update_fields=["districts_json", "metro_stations_json", "updated_at"])
        create_quality_place(name="District 1", name_ru="District 1", district="Забрат", lat=None, lng=None, metro="Нариман Нариманов")
        create_quality_place(name="District 2", name_ru="District 2", district="Ахмедлы", lat=None, lng=None, metro="20 Января")
        create_quality_place(name="District 3", name_ru="District 3", district="Бинагади", lat=None, lng=None, metro="Азадлыг проспекти")

        response = self.client.get(reverse("place_list"), follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["value"] for item in response.context["district_options"]], ["baku", "baku_binagadi", "baku_sabunchu", "baku_khatai"])
        labels = [item['label'] for item in response.context['district_options']]
        self.assertEqual(labels, sorted(labels, key=str.casefold))
        self.assertEqual(
            [item["value"] for item in response.context["metro_options"]],
            ["20 Января", "Азадлыг проспекти", "Нариман Нариманов"],
        )

class TestLocalizedFilterOptions(TestCase):
    @classmethod
    def setUpTestData(cls):
        settings_obj = CatalogContentSettings.get_solo()
        settings_obj.districts_json = ["Баку", "Нариманов"]
        settings_obj.metro_stations_json = ["Ичеришехер"]
        settings_obj.save(update_fields=["districts_json", "metro_stations_json", "updated_at"])
        cls.category = Category.objects.create(
            code="L10N",
            name="Тестовая категория",
            name_az="Kateqoriya test",
            name_ru="Тестовая категория",
            name_en="Category test",
            is_active=True,
            order=999,
        )
        cls.subcategory = Subcategory.objects.create(
            category=cls.category,
            code="localized-filter-test",
            name="Подготовка к школе",
            name_az="Məktəbə hazırlıq",
            name_ru="Подготовка к школе",
            name_en="School prep",
            is_active=True,
            order=999,
        )
        cls.public_place = create_quality_place(
            name="Localized Public Place",
            name_ru="Локализованное место",
            name_az="Lokallaşdırılmış məkan",
            name_en="Localized place",
            category="L10N",
            subcategory=cls.subcategory,
            district="Баку",
            metro="Ичеришехер",
        )
        cls.public_place_two = create_quality_place(
            name="Localized Public Place Two",
            name_ru="Локализованное место 2",
            name_az="Lokallaşdırılmış məkan 2",
            name_en="Localized place 2",
            category="L10N",
            district="Нариманов",
            metro="Ичеришехер",
        )

    def test_az_catalog_and_home_render_localized_labels_with_stable_values(self):
        catalog_response = self.client.get("/az/catalog/", follow=True)
        home_response = self.client.get("/az/", follow=True)

        self.assertEqual(catalog_response.status_code, 200)
        self.assertContains(catalog_response, 'value="baku"', html=False)
        self.assertContains(catalog_response, 'data-label-current="Bakı"', html=False)
        self.assertContains(catalog_response, "Bakı — 2")
        self.assertContains(catalog_response, "Nərimanov", html=False)
        self.assertTrue(any(item["value"] == "L10N" and item["label"] == "Kateqoriya test" and item["count"] == 2 for item in catalog_response.context["categories"]))
        self.assertContains(home_response, 'value="baku"', html=False)
        self.assertContains(home_response, 'data-label-current="Bakı"', html=False)
        self.assertContains(home_response, 'Bakı — 2', html=False)
        self.assertNotContains(home_response, 'value="Bakı"', html=False)
        self.assertContains(home_response, '<option value="">Bütün kateqoriyalar</option>', html=False)

    def test_ru_catalog_renders_russian_labels(self):
        response = self.client.get("/ru/catalog/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-label-current="Баку"', html=False)
        self.assertContains(response, "Баку — 2")
        self.assertContains(response, "Нариманов", html=False)
        self.assertTrue(any(item["value"] == "L10N" and item["label"] == "Тестовая категория" and item["count"] == 2 for item in response.context["categories"]))

    def test_en_catalog_renders_english_labels(self):
        response = self.client.get("/en/catalog/", follow=True)
        home_response = self.client.get("/en/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-label-current="Baku"', html=False)
        self.assertContains(response, "Baku — 2")
        self.assertContains(response, "Narimanov", html=False)
        self.assertTrue(any(item["value"] == "L10N" and item["label"] == "Category test" and item["count"] == 2 for item in response.context["categories"]))
        self.assertContains(home_response, '<option value="">All categories</option>', html=False)

    def test_ru_home_uses_single_all_categories_option(self):
        response = self.client.get("/ru/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<option value="">Все категории</option>', html=False)
        self.assertNotContains(response, '<option value="">Категория</option>', html=False)

    def test_catalog_autocomplete_omits_hidden_metro_search(self):
        response = self.client.get("/az/catalog/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-label-current="Bakı"', html=False)
        self.assertContains(response, 'data-label-ru="Баку"', html=False)
        self.assertContains(response, 'data-label-en="Baku"', html=False)
        self.assertNotContains(response, 'data-autocomplete="metro"', html=False)
        self.assertNotContains(response, 'class="filter-item filter-metro"', html=False)
        self.assertNotContains(response, 'id="quick-menu-metro"', html=False)
        self.assertNotContains(response, 'name="metro"', html=False)

    def test_owner_place_form_uses_current_language_labels_and_stable_codes(self):
        with override("en"):
            form = OwnerPlaceCreateForm()
            category_html = form["category"].as_widget()
            subcategory_html = form["subcategory"].as_widget()
            district_choices = dict(form.fields["district"].choices)
            region_choices = dict(form.fields["region"].choices)

            self.assertIn('value="L10N"', category_html)
            self.assertIn(">Category test<", category_html)
            self.assertIn(f'value="{self.subcategory.pk}"', subcategory_html)
            self.assertIn(">School prep<", subcategory_html)
            self.assertIn(f'data-category="{self.category.code}"', subcategory_html)
            self.assertEqual(region_choices["baku"], "Baku")
            self.assertEqual(district_choices["baku_yasamal"], "Yasamal")

    def test_catalog_keeps_category_filter_by_stable_code_on_localized_pages(self):
        response = self.client.get("/az/catalog/?category=L10N", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected"]["category"], "L10N")
        self.assertContains(response, 'option value="L10N" selected', html=False)

class TestPublicFilterCounts(TestCase):
    @classmethod
    def setUpTestData(cls):
        settings_obj = CatalogContentSettings.get_solo()
        settings_obj.districts_json = ["Баку", "Нариманов", "Пустой район"]
        settings_obj.metro_stations_json = ["Ичеришехер", "28 Май", "Пустое метро"]
        settings_obj.save(update_fields=["districts_json", "metro_stations_json", "updated_at"])

        cls.visible_category = Category.objects.create(
            code="COUNTED",
            name="Счетная категория",
            name_az="Sayılan kateqoriya",
            name_ru="Счетная категория",
            name_en="Counted category",
            is_active=True,
            order=1000,
        )
        cls.empty_category = Category.objects.create(
            code="EMPTYCAT",
            name="Пустая категория",
            name_az="Boş kateqoriya",
            name_ru="Пустая категория",
            name_en="Empty category",
            is_active=True,
            order=1001,
        )
        cls.visible_subcategory = Subcategory.objects.create(
            category=cls.visible_category,
            code="counted-subcategory",
            name="Счетная подкатегория",
            name_az="Sayılan alt kateqoriya",
            name_ru="Счетная подкатегория",
            name_en="Counted subcategory",
            is_active=True,
            order=1000,
        )
        cls.empty_subcategory = Subcategory.objects.create(
            category=cls.empty_category,
            code="empty-subcategory",
            name="Пустая подкатегория",
            name_az="Boş alt kateqoriya",
            name_ru="Пустая подкатегория",
            name_en="Empty subcategory",
            is_active=True,
            order=1001,
        )

        cls.visible_place_one = create_quality_place(
            name="Counted One", lat=None, lng=None,
            name_ru="Счетное место 1",
            category="COUNTED",
            subcategory=cls.visible_subcategory,
            district="Баку",
            metro="Ичеришехер",
        )
        cls.visible_place_two = create_quality_place(
            name="Counted Two",
            name_ru="Счетное место 2",
            category="COUNTED",
            district="Нариманов",
            metro="Ичеришехер",
        )
        cls.visible_place_three = create_quality_place(
            name="Education One", lat=None, lng=None,
            name_ru="Образовательное место",
            category="EDU",
            district="Баку",
            metro="28 Май",
        )
        for order, weekday in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun")):
            PlaceScheduleDay.objects.create(
                place=cls.visible_place_three,
                weekday=weekday,
                is_closed=False,
                order=order,
            )

        create_quality_place(
            name="Draft Counted",
            name_ru="Черновик счетной категории",
            category="COUNTED",
            subcategory=cls.visible_subcategory,
            district="Пустой район",
            metro="Пустое метро",
            status=Place.STATUS_DRAFT,
        )
        create_quality_place(
            name="Inactive Counted",
            name_ru="Неактивное счетное место",
            category="COUNTED",
            district="Пустой район",
            metro="Пустое метро",
            is_active=False,
        )
        create_quality_place(
            name="Deleted Counted",
            name_ru="Удаленное счетное место",
            category="COUNTED",
            district="Пустой район",
            metro="Пустое метро",
            deleted_at=timezone.now(),
        )
        create_quality_place(
            name="No Description Counted",
            name_ru="Счетное место без описания",
            category="COUNTED",
            district="Пустой район",
            metro="Пустое метро",
            description_az="",
            description_ru="",
            description_en="",
        )

    def test_catalog_filters_hide_zero_options_and_show_public_counts(self):
        response = self.client.get("/ru/catalog/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["value"] for item in response.context["categories"][:2]],
            ["COUNTED", "EDU"],
        )
        self.assertEqual(
            {item["value"]: item["count"] for item in response.context["categories"] if item.get("count") is not None},
            {"COUNTED": 2, "EDU": 1},
        )
        self.assertEqual(
            {item["value"]: item["count"] for item in response.context["district_options"] if item.get("count") is not None},
            {"baku": 3, "baku_narimanov": 1},
        )
        self.assertEqual(
            {item["value"]: item["count"] for item in response.context["metro_options"] if item.get("count") is not None},
            {"28 Май": 1, "Ичеришехер": 2},
        )
        self.assertEqual(
            {item["value"]: item["count"] for item in response.context["subcategory_options"] if item.get("count") is not None},
            {str(self.visible_subcategory.pk): 1},
        )
        self.assertNotContains(response, "Пустая категория")
        self.assertNotContains(response, "Пустой район")
        self.assertNotContains(response, "Пустое метро")

    def test_catalog_dropdown_keeps_every_category_beyond_the_first_ten(self):
        for index in range(9):
            category = Category.objects.create(
                code=f"OVERFLOW{index}",
                name=f"Категория {index}",
                name_az=f"Kateqoriya {index}",
                name_ru=f"Категория {index}",
                name_en=f"Category {index}",
                is_active=True,
                order=1100 + index,
            )
            create_quality_place(
                name=f"Overflow place {index}",
                name_ru=f"Место категории {index}",
                category=category,
            )

        response = self.client.get("/ru/catalog/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["categories"][0]["value"], "COUNTED")
        # The shared dropdown replaces duplicate collapsed chip lists. Both the
        # visible listbox and native fallback must retain every counted category.
        from html.parser import HTMLParser
        class CategoryOptions(HTMLParser):
            def __init__(self):
                super().__init__(); self.in_category = False; self.native = []; self.custom = []
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'select':
                    self.in_category = attrs.get('name') == 'category'
                elif tag == 'option' and self.in_category:
                    self.native.append(attrs.get('value'))
                elif attrs.get('role') == 'option' and 'data-category-code' in attrs:
                    self.custom.append(attrs['data-category-code'])
            def handle_endtag(self, tag):
                if tag == 'select': self.in_category = False
        options = CategoryOptions(); options.feed(response.content.decode())
        codes = [category['value'] for category in response.context['categories']]
        self.assertGreater(len(codes), 10)
        self.assertEqual(options.native, [''] + codes)
        self.assertEqual(options.custom, ['ALL'] + codes)

    def test_home_filters_use_same_public_counts(self):
        response = self.client.get("/ru/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Счетная категория — 2")
        self.assertContains(response, "Баку — 3")
        self.assertNotContains(response, "Пустая категория")
        self.assertNotContains(response, "Пустой район")

    def test_selected_zero_value_is_preserved_in_catalog_form(self):
        response = self.client.get("/ru/catalog/?category=EMPTYCAT&district=Пустой район&metro=Пустое метро", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(item["value"] == "EMPTYCAT" and item.get("count") is None for item in response.context["categories"]))
        self.assertTrue(any(item["value"] == "пустой район" and item.get("count") is None for item in response.context["district_options"]))
        self.assertTrue(any(item["value"] == "Пустое метро" and item.get("count") is None for item in response.context["metro_options"]))
        self.assertContains(response, 'option value="EMPTYCAT" selected', html=False)
        self.assertContains(response, 'name="district" value="пустой район"', html=False)
        self.assertNotContains(response, 'name="metro"', html=False)

    def test_public_filter_counts_are_localized_in_all_languages(self):
        az_response = self.client.get("/az/catalog/", follow=True)
        en_response = self.client.get("/en/catalog/", follow=True)

        self.assertTrue(any(item["value"] == "COUNTED" and item["label_with_count"] == "Sayılan kateqoriya — 2" for item in az_response.context["categories"]))
        self.assertTrue(any(item["value"] == "COUNTED" and item["label_with_count"] == "Counted category — 2" for item in en_response.context["categories"]))
        self.assertTrue(any(item["value"] == "baku" and item["label_with_count"] == "Bakı — 3" for item in az_response.context["district_options"]))
        self.assertTrue(any(item["value"] == "baku" and item["label_with_count"] == "Baku — 3" for item in en_response.context["district_options"]))

    def test_home_page_uses_consistent_localized_ui_for_az_ru_en(self):
        Category.objects.create(
            code="L10N",
            name="Локализованная категория",
            name_az="Lokalizasiya kateqoriyası",
            name_ru="Локализованная категория",
            name_en="Localized category",
            is_active=True,
            order=1002,
        )
        structured_place = create_quality_place(
            name="Structured Place",
            name_ru="Структурированное место",
            name_az="Strukturlaşdırılmış məkan",
            name_en="Structured place",
            category="L10N",
            district="baku_narimanov",
            metro="28 Май",
            schedule="",
            lat=40.4093,
            lng=49.8671,
        )
        for order, weekday in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun")):
            day = PlaceScheduleDay.objects.create(
                place=structured_place,
                weekday=weekday,
                is_closed=(weekday == "sun"),
                is_24_hours=False,
                order=order,
            )
            if weekday != "sun":
                PlaceScheduleInterval.objects.create(
                    schedule_day=day,
                    start_time="09:00",
                    end_time="18:00",
                    order=0,
                )

        second_place = create_quality_place(
            name="Sabail Place",
            name_ru="Место в Сабаиле",
            name_az="Səbaildə məkan",
            name_en="Sabail place",
            category="L10N",
            district="baku_sabail",
            lat=40.3700,
            lng=49.8400,
        )
        third_place = create_quality_place(
            name="Khatai Place",
            name_ru="Место в Хатаи",
            name_az="Xətaidə məkan",
            name_en="Khatai place",
            category="L10N",
            district="baku_khatai",
            lat=40.3850,
            lng=49.8900,
        )

        az_response = self.client.get("/", follow=True)
        ru_response = self.client.get("/ru/", follow=True)
        en_response = self.client.get("/en/", follow=True)

        for response in (az_response, ru_response, en_response):
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, ">baku_narimanov<", html=False)
            self.assertNotContains(response, ">baku_sabail<", html=False)
            self.assertNotContains(response, ">baku_khatai<", html=False)

        self.assertContains(az_response, "Bakı, Nərimanov rayonu")
        self.assertContains(az_response, "Bakı, Səbail rayonu")
        self.assertContains(az_response, "Bakı, Xətai rayonu")
        self.assertTrue(any("Bazar ertəsi" in item["schedule"] for item in az_response.context["map_places"]))
        self.assertContains(az_response, "Hələ rəy yoxdur")
        self.assertNotContains(az_response, "Пока нет отзывов")
        self.assertNotContains(az_response, "No reviews yet")
        self.assertNotContains(az_response, "Monday")

        self.assertContains(ru_response, "Баку, Наримановский район")
        self.assertContains(ru_response, "Баку, Сабаильский район")
        self.assertContains(ru_response, "Баку, Хатаинский район")
        self.assertTrue(any("Понедельник" in item["schedule"] for item in ru_response.context["map_places"]))
        self.assertContains(ru_response, "Пока нет отзывов")
        self.assertNotContains(ru_response, "Hələ rəy yoxdur")
        self.assertNotContains(ru_response, "No reviews yet")
        self.assertNotContains(ru_response, "Monday")

        self.assertContains(en_response, "Narimanov District, Baku")
        self.assertContains(en_response, "Sabail District, Baku")
        self.assertContains(en_response, "Khatai District, Baku")
        self.assertTrue(any("Monday" in item["schedule"] for item in en_response.context["map_places"]))
        self.assertContains(en_response, "No reviews yet")
        self.assertNotContains(en_response, "Hələ rəy yoxdur")
        self.assertNotContains(en_response, "Пока нет отзывов")
        self.assertNotContains(en_response, "Понедельник")

        # Two address-only fixture cards stay in the list/counts without invented pins.
        self.assertEqual(len(az_response.context["map_places"]), 4)
        self.assertEqual(len(ru_response.context["map_places"]), 4)
        self.assertEqual(len(en_response.context["map_places"]), 4)
        self.assertEqual(
            {item["value"]: item.get("count") for item in az_response.context["home_categories"]},
            {item["value"]: item.get("count") for item in ru_response.context["home_categories"]},
        )
        self.assertEqual(
            {item["value"]: item.get("count") for item in az_response.context["home_categories"]},
            {item["value"]: item.get("count") for item in en_response.context["home_categories"]},
        )

    def test_catalog_category_colors_fall_back_to_preset_palette(self):
        category = Category.objects.get(code="EDU")
        category.color_bg = "#FFFFFF"
        category.color_text = "#111827"
        category.save(update_fields=["color_bg", "color_text"])

        response = self.client.get("/ru/catalog/", follow=True)

        self.assertEqual(response.status_code, 200)
        edu_option = next(item for item in response.context["categories"] if item["value"] == "EDU")
        self.assertEqual(edu_option["color_bg"], "#E6ECFF")
        self.assertEqual(edu_option["color_text"], "#4F46E5")

class TestCatalogEnhancements(TestCase):
    def test_home_map_and_favorite_buttons_have_localized_names(self):
        create_quality_place(
            name="Home Accessible Place",
            name_az="Əlçatan Ev Məkanı",
            name_ru="Доступное место на главной",
            name_en="Accessible Home Place",
            lat=40.4093,
            lng=49.8671,
            likes_count=50,
        )
        expectations = {
            "az": ("Xəritədə məkanı aç: {name}", "Seçilmişlərə əlavə et"),
            "ru": ("Открыть место на карте: {name}", "Добавить в избранное"),
            "en": ("Open place on map: {name}", "Add to favorites"),
        }

        for language_code, (marker_label, favorite_label) in expectations.items():
            url = "/" if language_code == "az" else f"/{language_code}/"
            response = self.client.get(url, follow=True)

            self.assertEqual(response.status_code, 200)
            self.assertContains(response, f'data-marker-label="{marker_label}"', html=False)
            self.assertContains(response, f'aria-label="{favorite_label}"', html=False)
            self.assertContains(response, 'aria-pressed="false"', html=False)

    def test_public_catalog_accessibility_labels_are_localized(self):
        create_quality_place(
            name="Accessible Place",
            name_az="Əlçatan Məkan",
            name_ru="Доступное место",
            name_en="Accessible Place",
            lat=40.4093,
            lng=49.8671,
            rating_avg=4.8,
            rating_count=12,
        )
        expectations = {
            "az": ("Seçilmişlərə əlavə et", "Filtrləri aç", "Nəticələri xəritədə göstər", "Reytinq: 5 baldan 4,8"),
            "ru": ("Добавить в избранное", "Открыть фильтры", "Показать результаты на карте", "Рейтинг 4,8 из 5"),
            "en": ("Add to favorites", "Open filters", "Show results on map", "Rating 4.8 out of 5"),
        }

        for language_code, labels in expectations.items():
            url = "/catalog/" if language_code == "az" else f"/{language_code}/catalog/"
            response = self.client.get(url, follow=True)

            self.assertEqual(response.status_code, 200)
            for label in labels:
                self.assertContains(response, f'aria-label="{label}"', html=False)
            self.assertContains(response, 'class="like-btn"', html=False)
            self.assertContains(response, 'aria-pressed="false"', html=False)
            self.assertContains(response, 'data-marker-label=', html=False)
            self.assertContains(response, 'aria-expanded="false"', html=False)

    def test_authenticated_favorite_exposes_pressed_state_and_both_labels(self):
        user = User.objects.create_user(username="accessible_user", password="StrongPass123!!")
        UserProfile.objects.create(user=user)
        place = create_quality_place(name="Favorite Accessible Place")
        PlaceLike.objects.create(place=place, user=user)
        self.client.force_login(user)

        response = self.client.get("/en/catalog/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'aria-pressed="true"', html=False)
        self.assertContains(response, 'aria-label="Remove from favorites"', html=False)
        self.assertContains(response, 'data-favorite-add-label="Add to favorites"', html=False)
        self.assertContains(response, 'data-favorite-remove-label="Remove from favorites"', html=False)

    def test_place_detail_star_picker_has_localized_names_and_hidden_glyphs(self):
        user = User.objects.create_user(username="rating_access_user", password="StrongPass123!!")
        UserProfile.objects.create(user=user)
        place = create_quality_place(name="Rating Accessible Place")
        self.client.force_login(user)
        expectations = {
            "az": "5 baldan 1 bal",
            "ru": "1 из 5 звёзд",
            "en": "1 out of 5 stars",
        }

        for language_code, label in expectations.items():
            with override(language_code):
                detail_url = place.get_absolute_url()
            response = self.client.get(detail_url, follow=True)

            self.assertEqual(response.status_code, 200)
            self.assertContains(response, f'aria-label="{label}"', html=False)
            self.assertContains(response, '<span aria-hidden="true">★</span>', count=5, html=False)

    def test_review_count_filter_localizes_zero_one_two_and_five(self):
        from django.template import Context, Template

        template = Template("{% load catalog_i18n %}{{ count|review_count }}")
        expected_by_language = {
            "az": {0: "0 rəy", 1: "1 rəy", 2: "2 rəy", 5: "5 rəy"},
            "ru": {0: "0 отзывов", 1: "1 отзыв", 2: "2 отзыва", 5: "5 отзывов"},
            "en": {0: "0 reviews", 1: "1 review", 2: "2 reviews", 5: "5 reviews"},
        }

        for language_code, cases in expected_by_language.items():
            with override(language_code):
                for count, expected in cases.items():
                    with self.subTest(language_code=language_code, count=count):
                        self.assertEqual(template.render(Context({"count": count})), expected)

    def test_place_detail_drops_foreign_next_query_parameter(self):
        place = create_quality_place(
            name="Context Place",
            name_ru="Карточка с контекстом",
        )

        next_url = "/ru/catalog/?district=%D0%AF%D1%81%D0%B0%D0%BC%D0%B0%D0%BB"
        response = self.client.get(f"{place.get_absolute_url()}?next={next_url}")

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], place.get_absolute_url())

    def test_catalog_keeps_its_own_filter_query_and_detail_links_are_clean(self):
        place = create_quality_place(name="Clean catalog link", name_ru="Чистая ссылка")

        response = self.client.get(f"{reverse('place_list')}?q=%D0%A7%D0%B8%D1%81%D1%82%D0%B0%D1%8F")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'href="{place.get_absolute_url()}"', html=False)
        self.assertNotContains(response, f'{place.get_absolute_url()}?next=', html=False)

    def test_language_switch_preserves_catalog_filters_only(self):
        response = self.client.get(f"{reverse('place_list')}?category=EDU&next=/catalog/")

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response["Location"], f"{reverse('place_list')}?category=EDU")

    def test_catalog_can_sort_places_by_review_count(self):
        low_reviews = create_quality_place(
            name="Few Reviews",
            name_ru="Мало отзывов",
            rating_count=1,
            rating_avg=4.2,
        )
        high_reviews = create_quality_place(
            name="Many Reviews",
            name_ru="Много отзывов",
            rating_count=9,
            rating_avg=4.8,
        )

        response = self.client.get(reverse("place_list"), {"sort": "reviews_desc"}, follow=True)

        self.assertEqual(response.status_code, 200)
        ordered_names = [item.name_ru for item in response.context["places"]]
        self.assertLess(ordered_names.index(high_reviews.name_ru), ordered_names.index(low_reviews.name_ru))

    def test_catalog_district_filter_matches_exact_value_only(self):
        exact_place = create_quality_place(
            name="Exact District",
            name_ru="Точный район",
            district="Ясамал", lat=None, lng=None,
        )
        partial_place = create_quality_place(
            name="Partial District",
            name_ru="Похожий район",
            district="Новый Ясамал", lat=None, lng=None,
        )

        with override("ru"):
            response = self.client.get(reverse("place_list"), {"district": "Ясамал"}, follow=True)

        self.assertEqual(response.status_code, 200)
        names = [item.name_ru for item in response.context["places"]]
        self.assertIn(exact_place.name_ru, names)
        self.assertNotIn(partial_place.name_ru, names)

    def test_catalog_metro_filter_matches_exact_value_only(self):
        exact_place = create_quality_place(
            name="Exact Metro",
            name_ru="Точное метро",
            metro="28 Май",
        )
        partial_place = create_quality_place(
            name="Partial Metro",
            name_ru="Похожее метро",
            metro="Около 28 Май",
        )

        response = self.client.get(reverse("place_list"), {"metro": "28 Май"}, follow=True)

        self.assertEqual(response.status_code, 200)
        names = [item.name_ru for item in response.context["places"]]
        self.assertIn(exact_place.name_ru, names)
        self.assertNotIn(partial_place.name_ru, names)

    def test_catalog_price_filter_uses_range_overlap(self):
        overlapping_place = create_quality_place(
            name="Overlap Price",
            name_ru="Подходящий диапазон цены",
            price_from=80,
            price_to=120,
        )
        out_of_range_place = create_quality_place(
            name="Out Price",
            name_ru="Неподходящий диапазон цены",
            price_from=200,
            price_to=260,
        )
        from catalog.models import PricingPlan
        PricingPlan.objects.create(
            place=overlapping_place,
            product_type="lesson",
            price_kind="exact",
            price=100,
        )
        PricingPlan.objects.create(
            place=out_of_range_place,
            product_type="lesson",
            price_kind="exact",
            price=200,
        )

        response = self.client.get(
            reverse("place_list"),
            {"price_from": "100", "price_to": "150"},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        names = [item.name_ru for item in response.context["places"]]
        self.assertIn(overlapping_place.name_ru, names)
        self.assertNotIn(out_of_range_place.name_ru, names)
        self.assertContains(response, 'name="price_from"')
        self.assertContains(response, 'name="price_to"')

    def test_new_page_with_photo_filter_ignores_null_photo_fields(self):
        with_photo_place = create_quality_place(
            name="Recent With Photo",
            name_ru="Новое с фото",
            photo=SimpleUploadedFile("new-photo.png", b"main-image", content_type="image/png"),
        )
        without_photo_place = create_quality_place(
            name="Recent Without Photo",
            name_ru="Новое без фото",
            photo=None,
            cover_photo=None,
        )

        response = self.client.get(reverse("place_new"), {"with_photo": "1"}, follow=True)

        self.assertEqual(response.status_code, 200)
        timeline_names = [item.name_ru for item in response.context["timeline_places"]]
        page_names = [item.name_ru for item in response.context["places"]]
        all_names = timeline_names + page_names
        self.assertIn(with_photo_place.name_ru, all_names)
        self.assertNotIn(without_photo_place.name_ru, all_names)

    def test_place_detail_renders_extended_schedule_and_pricing_information(self):
        place = create_quality_place(
            name="Detailed Place",
            name_ru="Кружок с подробной ценой",
            schedule="Пн/Ср/Пт 18:00-19:00",
            lesson_duration_minutes=60,
            lesson_format="group",
            price_from=80,
            price_to=120,
            price_per_lesson=20,
            price_per_month=160,
            price_per_8_lessons=140,
            extra_conditions="Пробный урок бесплатно",
            additional_info="Нужна спортивная форма",
        )

        with override("ru"):
            response = self.client.get(place.get_absolute_url(), follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Цена и занятия")
        self.assertContains(response, 'class="detail-decision__price-value"', html=False)
        self.assertContains(response, 'class="detail-schedule-rows"', html=False)
        self.assertContains(response, "80–120")
        self.assertContains(response, "Формат")
        self.assertContains(response, "Групповые")
        self.assertContains(response, "Длительность")
        self.assertContains(response, "60 мин")
        # A place without tariff rows must not render the collapsed tariff list.
        self.assertNotContains(response, 'id="pricing-plans-container"', html=False)
        self.assertContains(response, "Пн/Ср/Пт 18:00-19:00")
        self.assertContains(response, "Пробный урок бесплатно")
        self.assertContains(response, "Нужна спортивная форма")

    def test_place_detail_renders_structured_schedule_rows(self):
        place = create_quality_place(
            name="Structured Detail Place",
            name_ru="Кружок со структурированным расписанием",
            schedule="",
            lesson_duration_minutes=60,
        )
        payload = json.loads(build_structured_schedule_payload())
        from catalog.services.place_schedule import sync_place_schedule

        sync_place_schedule(place, payload)

        with override("ru"):
            response = self.client.get(place.get_absolute_url(), follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["pricing_summary"]["schedule_rows"][0]["days"], "Понедельник–Пятница")
        self.assertContains(response, "<span>Понедельник</span>", html=True)
        self.assertContains(response, "<span>Пятница</span>", html=True)
        self.assertContains(response, "09:00–18:00")
        self.assertContains(response, "<span>Суббота</span>", html=True)
        self.assertContains(response, "10:00–16:00")

    def test_place_detail_does_not_show_owner_request_block(self):
        place = create_quality_place(
            name="Owner Claim Place",
            name_ru="Кружок без блока управления",
            address="Баку, Низами 10",
            schedule="Пн-Пт 10:00-18:00",
            phone1="+994501112233",
            age_from=5,
            price_from=30,
            description_ru=(
                "Полезное место для детей и родителей с понятным расписанием, контактами, "
                "возрастными ограничениями и описанием услуг для семейного каталога KidsMap."
            ),
        )

        with override("ru"):
            response = self.client.get(
                reverse("place_detail", kwargs={"pk": place.pk, "slug": place.slug}),
                follow=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Вы представитель этого кружка?")
        self.assertNotContains(response, "intent=owner_place")

    def test_place_detail_shows_information_disclaimer(self):
        place = create_quality_place(
            name="Place With Disclaimer",
            name_ru="Кружок с дисклеймером",
        )

        with override("az"):
            response = self.client.get(
                reverse("place_detail", kwargs={"pk": place.pk, "slug": place.slug}),
                follow=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Bu səhifədəki məlumatların bir hissəsi açıq mənbələrdən və üçüncü şəxslərdən əldə oluna bilər.")
        self.assertContains(response, "Cədvəli, qiyməti, ünvanı və şərtləri ziyarətdən əvvəl birbaşa təşkilatla dəqiqləşdirin.")
        self.assertNotContains(response, reverse("request_place_ownership", args=[place.id]))

    def test_card_price_badge_label_keeps_from_prefix_for_lower_bound_price(self):
        with override("ru"):
            place = Place(price_from=80, category="EDU")

            self.assertEqual(place.card_price_badge_label, "")
            self.assertEqual(place.card_price_badge_value, "От 80 ₼")
            self.assertEqual(place.card_price_badge_currency, "")

    def test_free_place_prices_are_localized_in_model_helpers(self):
        with override("ru"):
            ru_place = Place(category="EDU", price_from=0, price_to=0)
            self.assertEqual(ru_place.price_range_display, "Бесплатно")
            self.assertEqual(ru_place.card_price_badge_value, "Бесплатно")
            self.assertEqual(ru_place.card_price_badge_currency, "")

        with override("az"):
            az_place = Place(category="EDU", price_from=0, price_to=0, price_per_month=0)
            self.assertEqual(az_place.price_range_display, "Pulsuz")
            self.assertEqual(az_place.card_price_badge_value, "Pulsuz")
            self.assertIn(("1 ay", "Pulsuz"), az_place.pricing_options)

        with override("en"):
            en_place = Place(category="EDU", price_per_lesson=0)
            self.assertEqual(en_place.card_price_badge, "Price on request")
            self.assertEqual(en_place.card_price_badge_value, "Price on request")
            self.assertEqual(en_place.card_price_badge_currency, "")

    def test_place_detail_and_catalog_show_free_instead_of_zero_price(self):
        place = create_quality_place(
            name="Free Place",
            name_ru="Бесплатный кружок",
            price_from=0,
            price_to=0,
            price_per_month=0,
        )

        with override("ru"):
            detail_response = self.client.get(place.get_absolute_url(), follow=True)
            catalog_response = self.client.get(reverse("place_list"), follow=True)

        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, "Бесплатно")
        self.assertNotContains(detail_response, "0 AZN")
        self.assertContains(catalog_response, "Бесплатно")
        self.assertContains(catalog_response, '<span class="card-stub-price">Бесплатно</span>', html=True)
        self.assertNotContains(catalog_response, "card-price-pill")

    def test_owner_place_form_uses_tariffs_instead_of_legacy_price_fields(self):
        with override("ru"):
            form = OwnerPlaceCreateForm()

        self.assertIn("pricing_plans", form.fields)
        self.assertNotIn("price_from", form.fields)
        self.assertNotIn("price_per_lesson", form.fields)

    def test_place_detail_renders_swipe_ready_gallery(self):
        place = create_quality_place(
            name="Gallery Place",
            name_ru="Кружок с галереей",
            photo=SimpleUploadedFile("detail-main.png", b"main-image", content_type="image/png"),
        )
        extra = PlacePhoto.objects.create(
            place=place,
            image=SimpleUploadedFile("detail-gallery.png", b"gallery-image", content_type="image/png"),
            order=1,
        )

        response = self.client.get(place.get_absolute_url(), follow=True)

        self.assertEqual(response.status_code, 200)
        from html.parser import HTMLParser

        expected_urls = {place.photo.url, extra.image.url}
        gallery_photos = []

        class Photos(HTMLParser):
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "img" and attrs.get("src") in expected_urls:
                    gallery_photos.append((attrs["src"], attrs.get("alt", "").strip()))

        Photos().feed(response.content.decode())
        self.assertEqual({url for url, alt in gallery_photos}, expected_urls)
        self.assertTrue(all(alt for url, alt in gallery_photos))

    def test_single_place_photo_has_no_gallery_arrows(self):
        place = create_quality_place(photo=SimpleUploadedFile("one-photo.png", b"one", content_type="image/png"))
        with override("ru"):
            response = self.client.get(place.get_absolute_url(), follow=True)
        self.assertContains(response, place.photo.url)
        self.assertNotContains(response, 'aria-label="Предыдущее фото"')
        self.assertNotContains(response, 'aria-label="Следующее фото"')

    def test_catalog_card_does_not_render_redundant_more_details_block(self):
        create_quality_place(
            name="More Details Kids Club",
            name_ru="Карточка с блоком другое",
            address="Баку, улица Низами, 5",
            schedule="Вторник и четверг 15:00-17:00",
            additional_info="Есть пробное занятие",
        )

        with override("ru"):
            response = self.client.get(reverse("place_list"), follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "place-more-details")
        self.assertNotContains(response, "Есть пробное занятие")

    def test_catalog_map_uses_only_filtered_map_ready_places(self):
        self.maxDiff = None
        matching_place = create_quality_place(
            name="Map Match",
            name_ru="Точка на карте",
            district="Ясамал",
            metro="Низами",
            lat=40.4,
            lng=49.8,
        )
        Place.objects.create(
            name="Map Other District",
            name_ru="Чужой район",
            category="EDU",
            is_active=True,
            district="Нариманов",
            lat=40.4001,
            lng=49.8532,
        )
        create_quality_place(
            name="Map Missing Coordinates",
            name_ru="Без координат",
            district="Ясамал",
            lat=None,
            lng=None,
        )

        response = self.client.get(reverse("place_list"), {"district": "Ясамал"}, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-catalog-map-open")
        self.assertNotContains(response, 'id="catalog-map-data"')
        self.assertEqual(response.context["catalog_map_places_count"], 1)
        self.assertEqual(response.context["catalog_map_missing_count"], 1)
        language_code = response.context["language"]
        from catalog.services.locations import get_location_translation
        with override(language_code):
            expected_location = " / ".join(
                part for part in (get_location_translation(matching_place.district, language_code), translate(matching_place.metro)) if part
            )
            expected_category = matching_place.get_category_display()
        expected = [
                {
                    "id": matching_place.id,
                    "name": matching_place.name_i18n(language_code),
                    "lat": matching_place.lat,
                    "lng": matching_place.lng,
                    "url": matching_place.get_absolute_url(),
                    "category": expected_category,
                    "category_code": matching_place.category_code,
                    "category_color_bg": matching_place.category.resolved_color_bg,
                    "category_color_text": matching_place.category.resolved_color_text,
                    "category_icon_url": matching_place.category.icon_file_url,
                    "category_icon_is_svg": matching_place.category.icon_is_svg,
                    "category_icon_is_font": matching_place.category.icon_is_font_class,
                    "category_icon_name": matching_place.category.icon or "",
                    "category_icon_svg": matching_place.category.icon_svg_source,
                    "image_url": "",
                    "price": str(matching_place.card_price_badge),
                    "location": expected_location,
                    "address": matching_place.address_i18n(language_code),
                    "district": get_location_translation(matching_place.district, language_code),
                    "metro": translate(matching_place.metro),
                    "rating": 0.0,
                    "reviews_count": 0,
                    "has_phone": True,
                    "has_whatsapp": True,
                    "has_contact": True,
                    "schedule": "Bazar ertəsi, çərşənbə və cümə 15:00-17:00",
                }
            ]
        member = expected[0]
        member.update(publication_date=(matching_place.published_at or matching_place.created_at).isoformat(),
            age='6–12 yaş', district=matching_place.district, district_label=matching_place.district_i18n(language_code),
            metro=matching_place.metro, metro_label=matching_place.metro_i18n(language_code),
            matched_offers=[], translation_fallback=False,
            content_language=language_code, translation_label='')
        expected = [{**member, 'key': f'place:{matching_place.pk}', 'members': [{k: v for k, v in member.items() if k != 'category_icon_svg'}]}]
        points = self.client.get(reverse("public_map"), {"district": "Ясамал"}).json()["points"]
        self.assertEqual(points, expected)
        actual_member = points[0]["members"][0]
        self.assertNotIn("phone1", actual_member)
        self.assertNotIn("whatsapp_url", actual_member)

    def test_catalog_map_serialization_includes_card_fields(self):
        self.maxDiff = None
        place = create_quality_place(
            name="Map Card Place",
            name_ru="Карточка на карте",
            district="Ясамал",
            metro="Низами",
            lat=40.4,
            lng=49.8,
            address="Bakı, Yasamal, Mərkəzi küçə 12",
            phone1="+994501234567",
            rating_avg=4.6,
            rating_count=128,
        )

        with override("ru"):
            serialized = PlaceController.build_default()._serialize_map_places(
                Place.objects.filter(pk=place.pk),
                language_code="ru",
            )
            expected_category = place.get_category_display()
            expected_url = place.get_absolute_url()
            expected_price = str(place.card_price_badge)

        expected = [
                {
                    "id": place.id,
                    "name": place.name_i18n("ru"),
                    "lat": place.lat,
                    "lng": place.lng,
                    "url": expected_url,
                    "category": expected_category,
                    "category_code": place.category_code,
                    "category_color_bg": place.category.resolved_color_bg,
                    "category_color_text": place.category.resolved_color_text,
                    "category_icon_url": place.category.icon_file_url,
                    "category_icon_is_svg": place.category.icon_is_svg,
                    "category_icon_is_font": place.category.icon_is_font_class,
                    "category_icon_name": place.category.icon or "",
                    "category_icon_svg": place.category.icon_svg_source,
                    "image_url": "",
                    "price": expected_price,
                    "location": "Баку, Ясамальский район / Низами",
                    "address": "Bakı, Yasamal, Mərkəzi küçə 12",
                    "district": "Баку, Ясамальский район",
                    "metro": "Низами",
                    "rating": 4.6,
                    "reviews_count": 128,
                    "has_phone": True,
                    "has_whatsapp": True,
                    "has_contact": True,
                    "schedule": "Bazar ertəsi, çərşənbə və cümə 15:00-17:00",
                }
            ]
        member = expected[0]
        member.update(publication_date=(place.published_at or place.created_at).isoformat(),
            age='6–12 лет', district=place.district, district_label=place.district_i18n('ru'),
            metro=place.metro, metro_label=place.metro_i18n('ru'),
            matched_offers=[], translation_fallback=True,
            content_language='az', translation_label='Текст на азербайджанском')
        expected = [{**member, 'key': f'place:{place.pk}', 'members': [{k: v for k, v in member.items() if k != 'category_icon_svg'}]}]
        self.assertEqual(serialized, expected)
        self.assertNotIn("+994501234567", str(serialized))
        self.assertNotIn("wa.me/", str(serialized))

    def test_az_place_detail_uses_translated_labels_and_duration(self):
        place = create_quality_place(
            name="AZ Place",
            name_az="AZ Məkan",
            lesson_duration_minutes=90,
        )

        with override("az"):
            response = self.client.get(
                reverse("place_detail", kwargs={"pk": place.pk, "slug": place.slug}),
                follow=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Əsas məlumatlar")
        self.assertContains(response, "Əlaqə")
        self.assertContains(response, "Dərsin müddəti")
        self.assertContains(response, "90 dəqiqə")
        self.assertNotContains(response, "Основные сведения")
        self.assertNotContains(response, "Контакты")
        self.assertNotContains(response, "Длительность")
        self.assertNotContains(response, "90 мин")

    def test_catalog_card_uses_localized_district_instead_of_code(self):
        baku_place = create_quality_place(
            name="District Code Place",
            name_az="Rayon Kodlu Məkan",
            district="baku_narimanov",
        )
        region_place = create_quality_place(
            name="Region Code Place",
            name_az="Region Kodlu Məkan",
            district="agdash", lat=None, lng=None,
        )

        response = self.client.get("/az/catalog/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Bakı, Nərimanov rayonu")
        self.assertContains(response, "Ağdaş")
        self.assertNotContains(response, ">baku_narimanov<", html=False)
        self.assertNotContains(response, ">agdash<", html=False)
        self.assertContains(response, baku_place.name_az)
        self.assertContains(response, region_place.name_az)

    def test_localized_address_removes_duplicate_city_and_district_segments(self):
        from catalog.services.locations import localize_address_text

        cases = (
            (
                "az",
                "Bakı şəhəri, Bakı, Bakı, Nərimanov rayonu rayonu",
                "Bakı şəhəri, Nərimanov rayonu",
            ),
            (
                "az",
                "Баку город, Баку, Наримановский район район",
                "Bakı şəhəri, Nərimanov rayonu",
            ),
            (
                "en",
                "Baku city, Baku, Baku, Narimanov District district",
                "Baku city, Narimanov District",
            ),
            (
                "ru",
                "Баку город, Баку, Баку, Наримановский район район",
                "Баку город, Наримановский район",
            ),
            (
                "ru",
                "Bakı şəhəri, Bakı, Nərimanov rayonu rayonu",
                "Баку город, Наримановский район",
            ),
        )

        for language_code, value, expected in cases:
            with self.subTest(language_code=language_code, value=value):
                self.assertEqual(localize_address_text(value, language_code), expected)

class TestReviewEnhancements(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="review_user",
            email="review_user@example.com",
            password="StrongPass123!!",
        )
        UserProfile.objects.create(user=self.user)
        self.place = Place.objects.create(
            name="Review Place",
            name_ru="Кружок для отзывов",
            category="EDU",
            is_active=True,
        )

    def test_guest_review_block_is_localized_on_place_detail(self):
        expected_by_language = {
            "ru": (
                "Отзывы",
                "Пока нет опубликованных отзывов.",
                "Чтобы оставить отзыв, войдите или зарегистрируйтесь.",
            ),
            "en": (
                "Reviews",
                "No published reviews yet.",
                "To leave a review, log in or register.",
            ),
        }

        for language_code, labels in expected_by_language.items():
            with self.subTest(language_code=language_code):
                response = self.client.get(
                    place_path_for_language(self.place, language_code)
                )

                self.assertEqual(response.status_code, 200)
                for label in labels:
                    self.assertContains(response, label)

    def test_place_review_profanity_is_masked_before_publish(self):
        self.client.login(username="review_user", password="StrongPass123!!")

        response = self.client.post(
            reverse("add_place_review", args=[self.place.id]),
            data={
                "rating": "5",
                "text": "This place is fucking great",
                "author_name": "Tester",
                "next": f"{self.place.get_absolute_url()}#reviews",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        review = PlaceReview.objects.get(place=self.place)
        self.assertTrue(review.contains_profanity)
        self.assertNotIn("fucking", review.text.lower())
        self.assertIn("*", review.text)
        self.assertContains(response, "автоматически скрыты")

    def test_place_review_reactions_update_counters(self):
        review = PlaceReview.objects.create(place=self.place, rating=5, text="Хорошо", author_name="User")
        self.client.login(username="review_user", password="StrongPass123!!")

        response = self.client.post(
            reverse("vote_place_review", args=[review.id]),
            data={"value": "1", "next": f"{self.place.get_absolute_url()}#reviews"},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        review.refresh_from_db()
        self.assertEqual(review.likes_count, 1)
        self.assertEqual(review.dislikes_count, 0)
        self.assertTrue(PlaceReviewReaction.objects.filter(review=review, value=1).exists())

        self.client.post(
            reverse("vote_place_review", args=[review.id]),
            data={"value": "-1", "next": f"{self.place.get_absolute_url()}#reviews"},
            follow=True,
        )
        review.refresh_from_db()
        self.assertEqual(review.likes_count, 0)
        self.assertEqual(review.dislikes_count, 1)

    def test_place_review_reaction_ajax_updates_without_reload(self):
        review = PlaceReview.objects.create(place=self.place, rating=5, text="Отлично", author_name="User")
        self.client.login(username="review_user", password="StrongPass123!!")

        response = self.client.post(
            reverse("vote_place_review", args=[review.id]),
            data={"value": "1", "next": f"{self.place.get_absolute_url()}#reviews"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(payload["current_reaction"], 1)
        self.assertEqual(payload["likes_count"], 1)
        self.assertEqual(payload["dislikes_count"], 0)
        self.assertEqual(PlaceReviewReaction.objects.filter(review=review, user=self.user).count(), 1)

    def test_place_review_reaction_can_be_removed_and_not_duplicated(self):
        review = PlaceReview.objects.create(place=self.place, rating=5, text="Отлично", author_name="Other")
        self.client.login(username="review_user", password="StrongPass123!!")
        url = reverse("vote_place_review", args=[review.id])

        self.client.post(url, data={"value": "1"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        response = self.client.post(url, data={"value": "1"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["current_reaction"], 0)
        self.assertEqual(payload["likes_count"], 0)
        self.assertEqual(payload["dislikes_count"], 0)
        self.assertFalse(PlaceReviewReaction.objects.filter(review=review, user=self.user).exists())

    def test_user_cannot_react_to_own_place_review(self):
        review = PlaceReview.objects.create(
            place=self.place,
            user=self.user,
            rating=5,
            text="Мой отзыв",
            author_name="Owner",
        )
        self.client.login(username="review_user", password="StrongPass123!!")

        response = self.client.post(
            reverse("vote_place_review", args=[review.id]),
            data={"value": "1"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()["ok"])
        self.assertEqual(PlaceReviewReaction.objects.filter(review=review).count(), 0)

    def test_place_review_reaction_requires_login_for_guest_ajax(self):
        review = PlaceReview.objects.create(place=self.place, rating=5, text="Отлично", author_name="User")

        response = self.client.post(
            reverse("vote_place_review", args=[review.id]),
            data={"value": "1", "next": f"{self.place.get_absolute_url()}#reviews"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 401)
        payload = json.loads(response.content)
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["auth_required"])
        self.assertIn(reverse("account_login"), payload["redirect_url"])
        self.assertIn("message", payload)
        self.assertEqual(PlaceReviewReaction.objects.filter(review=review).count(), 0)

    def test_place_review_reaction_requires_csrf_token(self):
        review = PlaceReview.objects.create(place=self.place, rating=5, text="Отлично", author_name="Other")
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)

        response = csrf_client.post(
            reverse("vote_place_review", args=[review.id]),
            data={"value": "1"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(PlaceReviewReaction.objects.filter(review=review).exists())

    def test_place_reviews_feed_shows_a_clear_link_to_the_reviewed_place(self):
        self.place.district = "Nərimanov"
        self.place.save(update_fields=["district"])
        PlaceReview.objects.create(
            place=self.place,
            rating=5,
            text="Очень удобная страница с отзывами.",
            author_name="Alina",
        )

        response = self.client.get(reverse("place_reviews"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="review-place-card"', html=False)
        self.assertContains(response, 'class="review-place-card__thumb', html=False)
        self.assertContains(response, self.place.get_absolute_url(), html=False)
        self.assertContains(response, self.place.name_i18n())
        self.assertContains(response, "Alina")

        from django.core.files.uploadedfile import SimpleUploadedFile
        self.place.cover_photo = SimpleUploadedFile("thumb.jpg", b"dummy_content", content_type="image/jpeg")
        self.place.save(update_fields=["cover_photo"])
        response_with_photo = self.client.get(reverse("place_reviews"))
        self.assertContains(response_with_photo, 'class="review-place-card__thumb"', html=False)
        self.assertContains(response_with_photo, 'class="review-place-card__img"', html=False)

    def test_review_models_disable_anonymous_flag_and_keep_author_name(self):
        place_review = PlaceReview.objects.create(
            place=self.place,
            author_name="Мария",
            rating=5,
            text="Текст отзыва",
            is_anonymous=True,
        )
        site_review = SiteReview.objects.create(
            author_name="Ирина",
            rating=4,
            text="Текст отзыва о сайте",
            is_anonymous=True,
        )

        place_review.refresh_from_db()
        site_review.refresh_from_db()

        self.assertTrue(place_review.is_anonymous)
        self.assertFalse(site_review.is_anonymous)
        with override("ru"):
            self.assertEqual(place_review.author_name_i18n, "Аноним")
        self.assertEqual(place_review.author_name, "Мария")
        self.assertEqual(site_review.author_name_i18n, "Ирина")

    def test_site_reviews_page_can_sort_reviews_by_likes(self):
        SiteReview.objects.create(author_name="Low", rating=4, text="Нормально", likes_count=1, dislikes_count=0)
        SiteReview.objects.create(author_name="High", rating=5, text="Отлично", likes_count=7, dislikes_count=0)

        response = self.client.get(reverse("site_reviews"), {"sort": "likes"}, follow=True)

        self.assertEqual(response.status_code, 200)
        ordered_authors = [item.author_name for item in response.context["site_reviews"]]
        self.assertEqual(ordered_authors[:2], ["High", "Low"])

    def test_site_reviews_page_skips_blank_text_reviews(self):
        SiteReview.objects.create(author_name="Blank", rating=4, text="   ", likes_count=1, dislikes_count=0)
        SiteReview.objects.create(author_name="Empty", rating=5, text="", likes_count=0, dislikes_count=0)
        SiteReview.objects.create(author_name="Visible", rating=5, text="Отличный сервис", likes_count=3, dislikes_count=0)

        response = self.client.get(reverse("site_reviews"), follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["site_reviews_count"], 1)
        self.assertEqual(len(response.context["site_reviews"]), 1)
        self.assertEqual(response.context["site_reviews"][0].author_name, "Visible")
        self.assertContains(response, 'class="review-item"', count=1)
        self.assertNotContains(response, "Пока нет отзывов с текстом.")

    def test_site_reviews_page_shows_empty_state_without_text_reviews(self):
        SiteReview.objects.create(author_name="Blank", rating=4, text="  ", likes_count=1, dislikes_count=0)
        SiteReview.objects.create(author_name="Empty", rating=5, text="", likes_count=0, dislikes_count=0)

        response = self.client.get("/ru/reviews/", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["site_reviews_count"], 0)
        self.assertContains(response, "Пока нет отзывов с текстом.")
        self.assertNotContains(response, 'class="review-item"')

    def test_site_review_demo_content_is_localized_in_az_and_en(self):
        review = SiteReview.objects.create(
            author_name="Наталья М.",
            rating=4,
            text="Хороший каталог, особенно полезны карта и быстрые фильтры по категориям.",
        )

        with override("az"):
            self.assertEqual(review.author_name_i18n, "Nataliya M.")
            self.assertEqual(review.text_i18n, "Yaxşı kataloqdur, xüsusilə xəritə və kateqoriyalar üzrə sürətli filtrlər faydalıdır.")

        with override("en"):
            self.assertEqual(review.author_name_i18n, "Natalia M.")
            self.assertEqual(review.text_i18n, "A good catalog, especially useful for the map and quick category filters.")

    def test_home_and_catalog_use_localized_strings_in_az_and_en(self):
        Place.objects.create(name="Test", name_ru="Тест", category="EDU", is_active=True)
        SiteReview.objects.create(
            author_name="Рамин А.",
            rating=5,
            text="Сайт помогает быстро находить новые кружки в Баку, интерфейс понятный.",
        )

        az_home = self.client.get("/az/", follow=True)
        self.assertEqual(az_home.status_code, 200)
        self.assertContains(az_home, "Valideynlərə sizi yaxınlıqda tapmağa kömək edin")
        self.assertNotContains(az_home, "Приведите новых родителей через KidsMap")

        az_catalog = self.client.get("/az/catalog/", follow=True)
        self.assertEqual(az_catalog.status_code, 200)
        self.assertContains(az_catalog, "Filtrləri seçin")
        self.assertContains(az_catalog, "Kateqoriya, region və uşağın yaşı.")
        self.assertNotContains(az_catalog, "Подобрать кружок")
        self.assertNotContains(az_catalog, "Категория, район, возраст и бюджет в одном месте.")

        en_home = self.client.get("/en/", follow=True)
        self.assertEqual(en_home.status_code, 200)
        self.assertContains(en_home, "Help parents find you nearby")
        self.assertNotContains(en_home, "Приведите новых родителей через KidsMap")

        ru_home = self.client.get("/ru/", follow=True)
        self.assertEqual(ru_home.status_code, 200)
        self.assertContains(ru_home, "Помогите родителям найти вас рядом")
        self.assertContains(ru_home, "Добавить свое место")
        self.assertNotContains(ru_home, "Valideynlərə sizi yaxınlıqda tapmağa kömək edin")
        self.assertNotContains(ru_home, "Məkan yerləşdir")

        az_catalog = self.client.get("/az/catalog/", follow=True)
        self.assertEqual(az_catalog.status_code, 200)
        self.assertContains(az_catalog, "məkan tapıldı")
        self.assertNotContains(az_catalog, "Найдено")

        en_catalog = self.client.get("/en/catalog/", follow=True)
        self.assertEqual(en_catalog.status_code, 200)
        self.assertContains(en_catalog, "Places found:")
        self.assertNotContains(en_catalog, "Найдено")

    def test_site_review_reactions_update_counters(self):
        review = SiteReview.objects.create(author_name="Site User", rating=5, text="Люблю этот сайт")
        self.client.login(username="review_user", password="StrongPass123!!")

        response = self.client.post(
            reverse("vote_site_review", args=[review.id]),
            data={"value": "1", "next": reverse("site_reviews")},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        review.refresh_from_db()
        self.assertEqual(review.likes_count, 1)
        self.assertEqual(review.dislikes_count, 0)
        self.assertTrue(SiteReviewReaction.objects.filter(review=review, value=1).exists())

    def test_user_cannot_react_to_own_site_review(self):
        review = SiteReview.objects.create(user=self.user, author_name="Owner", rating=5, text="Мой отзыв")
        self.client.login(username="review_user", password="StrongPass123!!")

        response = self.client.post(
            reverse("vote_site_review", args=[review.id]),
            data={"value": "-1"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()["ok"])
        self.assertEqual(SiteReviewReaction.objects.filter(review=review).count(), 0)

    def test_site_review_reaction_requires_login_for_guest_ajax(self):
        review = SiteReview.objects.create(author_name="Site User", rating=5, text="Люблю этот сайт")

        response = self.client.post(
            reverse("vote_site_review", args=[review.id]),
            data={"value": "1", "next": reverse("site_reviews")},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 401)
        payload = json.loads(response.content)
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["auth_required"])
        self.assertIn(reverse("account_login"), payload["redirect_url"])
        self.assertIn("message", payload)
        self.assertEqual(SiteReviewReaction.objects.filter(review=review).count(), 0)

    def test_place_like_requires_login_and_redirects_guest(self):
        response = self.client.post(
            reverse("toggle_place_like", args=[self.place.id]),
            data={"next": self.place.get_absolute_url()},
            follow=False,
        )

        self.assertEqual(response.status_code, 302)
        location = response["Location"]
        self.assertIn(reverse("account_login"), location)
        self.assertEqual(parse_qs(urlparse(location).query).get("next"), [self.place.get_absolute_url()])
        self.assertEqual(PlaceLike.objects.filter(place=self.place).count(), 0)

    def test_place_like_requires_login_for_guest_ajax(self):
        response = self.client.post(
            reverse("toggle_place_like", args=[self.place.id]),
            data={"next": self.place.get_absolute_url()},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 401)
        payload = json.loads(response.content)
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["auth_required"])
        self.assertIn(reverse("account_login"), payload["redirect_url"])
        self.assertEqual(PlaceLike.objects.filter(place=self.place).count(), 0)

    def test_place_like_ajax_updates_without_reload_for_authenticated_user(self):
        self.client.login(username="review_user", password="StrongPass123!!")

        response = self.client.post(
            reverse("toggle_place_like", args=[self.place.id]),
            data={"next": self.place.get_absolute_url()},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["liked"])
        self.assertEqual(payload["likes_count"], 1)
        self.assertEqual(payload["analytics_event"]["name"], FunnelEvent.EVENT_FAVORITE_ADDED)
        self.assertEqual(payload["analytics_event"]["params"]["action"], "saved")
        self.assertEqual(PlaceLike.objects.filter(place=self.place, user=self.user).count(), 1)

        response = self.client.post(
            reverse("toggle_place_like", args=[self.place.id]),
            data={"next": self.place.get_absolute_url()},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        payload = json.loads(response.content)
        self.assertFalse(payload["liked"])
        self.assertEqual(payload["likes_count"], 0)
        self.assertEqual(payload["analytics_event"]["name"], FunnelEvent.EVENT_FAVORITE_REMOVED)
        self.assertEqual(payload["analytics_event"]["params"]["action"], "removed")

    def test_add_place_review_requires_login_and_redirects_guest(self):
        response = self.client.post(
            reverse("add_place_review", args=[self.place.id]),
            data={
                "rating": "5",
                "text": "Хороший кружок",
                "author_name": "Guest",
                "next": f"{self.place.get_absolute_url()}#reviews",
            },
            follow=False,
        )

        self.assertEqual(response.status_code, 302)
        location = response["Location"]
        self.assertIn(reverse("account_login"), location)
        self.assertEqual(parse_qs(urlparse(location).query).get("next"), [f"{self.place.get_absolute_url()}#reviews"])
        self.assertEqual(PlaceReview.objects.filter(place=self.place).count(), 0)

    def test_az_guest_review_block_uses_azerbaijani_text(self):
        response = self.client.get(f"/az{self.place.get_absolute_url()}", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Rəy yazmaq üçün daxil olun və ya qeydiyyatdan keçin.")
        self.assertNotContains(response, "Чтобы оставить отзыв, войдите или зарегистрируйтесь.")

class PublicLanguageConsistencyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.place = create_quality_place(
            name="KidsMap Test Place",
            name_az="KidsMap Sınaq Məkanı",
            name_ru="Тестовое место KidsMap",
            name_en="KidsMap Test Place",
            description_az="Azərbaycan dilində uşaqlar üçün məşğələlər, yaş qrupları, müntəzəm cədvəl, müəllimlər və şərait haqqında ətraflı faktiki təsvir.",
            description_ru="Подробное фактическое описание занятий для детей, расписания и условий на русском языке.",
            description_en="A detailed factual description in English covering activities for children, schedules, and conditions.",
            lat=40.4093,
            lng=49.8671,
        )

    def test_public_pages_keep_system_text_in_url_language_across_requests(self):
        checks = (
            ("/", "xəritədə məkan və məşğələ", ("мест и занятий на карте", "places and activities on the map")),
            ("/ru/", "мест и занятий на карте", ("xəritədə məkan və məşğələ", "places and activities on the map")),
            ("/en/", "places and activities on the map", ("xəritədə məkan və məşğələ", "мест и занятий на карте")),
            ("/catalog/", "məkan tapıldı", ("Найден", "club found")),
            ("/ru/catalog/", "Найден", ("məkan tapıldı", "club found")),
            ("/en/catalog/", "found", ("məkan tapıldı", "Найден")),
            (place_path_for_language(self.place, 'az'), "Son rəylər", ("Последние отзывы", "Latest reviews")),
            (place_path_for_language(self.place, 'ru'), "Последние отзывы", ("Son rəylər", "Latest reviews")),
            (place_path_for_language(self.place, 'en'), "Latest reviews", ("Son rəylər", "Последние отзывы")),
            ("/catalog/kruzhki-v-baku/", "Bakıda uşaqlar üçün dərnəklər", ("Кружки в Баку для детей", "Kids' clubs in Baku")),
            ("/ru/catalog/kruzhki-v-baku/", "Кружки в Баку для детей", ("Bakıda uşaqlar üçün dərnəklər", "Kids' clubs in Baku")),
            ("/en/catalog/kruzhki-v-baku/", "Kids' clubs in Baku", ("Bakıda uşaqlar üçün dərnəklər", "Кружки в Баку для детей")),
            ("/reviews/", "Sayt haqqında ümumi rəylər", ("Общие отзывы о сайте", "General site reviews")),
            ("/ru/reviews/", "Общие отзывы о сайте", ("Sayt haqqında ümumi rəylər", "General site reviews")),
            ("/en/reviews/", "General site reviews", ("Sayt haqqında ümumi rəylər", "Общие отзывы о сайте")),
            ("/place-reviews/", "Dərnəklər haqqında real rəylər", ("Честные отзывы о кружках", "Real reviews of kids' activities")),
            ("/ru/place-reviews/", "Честные отзывы о кружках", ("Dərnəklər haqqında real rəylər", "Real reviews of kids' activities")),
            ("/en/place-reviews/", "Real reviews of kids' activities", ("Dərnəklər haqqında real rəylər", "Честные отзывы о кружках")),
        )

        for path, expected, forbidden in checks:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected)
                for phrase in forbidden:
                    self.assertNotContains(response, phrase)

    def test_place_review_block_uses_the_page_language_for_all_system_copy(self):
        checks = (
            ("/ru/", ("Отзывы", "Последние отзывы", "Пока нет опубликованных отзывов.", "Чтобы оставить отзыв"), ("Rəylər", "Son rəylər", "Latest reviews")),
            ("/en/", ("Reviews", "Latest reviews", "No published reviews yet.", "To leave a review"), ("Rəylər", "Son rəylər", "Последние отзывы")),
            ("/", ("Rəylər", "Son rəylər", "Hələ dərc olunmuş rəy yoxdur.", "Rəy yazmaq üçün"), ("Отзывы", "Latest reviews")),
        )

        for prefix, expected, forbidden in checks:
            with self.subTest(prefix=prefix):
                response = self.client.get(place_path_for_language(self.place, prefix.strip('/') or 'az'))
                content = response.content.decode()
                section_start = content.index('id="reviews"')
                section_end = content.index("</section>", section_start)
                section = content[section_start:section_end]
                for phrase in expected:
                    self.assertIn(phrase, section)
                for phrase in forbidden:
                    self.assertNotIn(phrase, section)

    def test_place_review_list_has_no_extra_framed_wrapper(self):
        PlaceReview.objects.create(
            place=self.place,
            author_name="Review author",
            rating=5,
            text="Полезный отзыв о занятиях для проверки карточки.",
        )

        response = self.client.get(place_path_for_language(self.place, 'ru'))

        self.assertContains(response, 'class="reviews-list detail-reviews-list"', html=False)
        self.assertNotContains(response, 'class="detail-reviews-panel"', html=False)

    def test_home_join_block_uses_the_page_language(self):
        site_settings = SiteSettings.get_solo()
        site_settings.specialists_section_enabled = True
        site_settings.save(update_fields=["specialists_section_enabled"])
        checks = (
            ("/", "~5 dəqiqə", "Məkanınızı əlavə edin", "KidsMap tərəfindən yoxlanılıb", "Mütəxəssis profili yaradın"),
            ("/ru/", "~5 мин", "Добавить свое место", "Проверен KidsMap", "Создать анкету специалиста"),
            ("/en/", "~5 min", "Add your place", "Verified by KidsMap", "Create a specialist profile"),
        )
        for path, duration, place_cta, verified, specialist_cta in checks:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                section = response.content.decode().split('id="add-place"', 1)[1].split("</section>", 1)[0]
                self.assertIn(f'<strong class="home-join__stat-val">{duration}</strong>', section)
                for label in (place_cta, verified, specialist_cta):
                    self.assertIn(label, section)

    def test_home_how_it_works_block_uses_one_language_only(self):
        checks = (
            (
                "/",
                (
                    "Necə işləyir",
                    "Filtrləri seçin",
                    "Variantları müqayisə edin",
                    "Məkanla əlaqə saxlayın",
                ),
                ("Как это работает", "Choose filters"),
            ),
            (
                "/ru/",
                (
                    "Как это работает",
                    "Выберите фильтры",
                    "Сравните варианты",
                    "Свяжитесь с местом",
                ),
                ("Necə işləyir", "Choose filters"),
            ),
            (
                "/en/",
                (
                    "How it works",
                    "Choose filters",
                    "Compare options",
                    "Contact the place",
                ),
                ("Necə işləyir", "Выберите фильтры"),
            ),
        )

        for path, expected, forbidden in checks:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                content = response.content.decode()
                section_start = content.index('id="how-it-works"')
                section_end = content.index("</section>", section_start)
                section = content[section_start:section_end]
                for phrase in expected:
                    self.assertIn(phrase, section)
                for phrase in forbidden:
                    self.assertNotIn(phrase, section)

    def test_base_template_uses_request_language_even_if_active_locale_differs(self):
        with override("ru"):
            self.assertEqual(translate("Последние отзывы"), "Последние отзывы")
            self.assertEqual(translate("мест и занятий на карте"), "мест и занятий на карте")
            self.assertEqual(translate("Афиша"), "Афиша")

    def test_header_and_footer_follow_url_language(self):
        checks = (
            ("/", ("Ana səhifə", "Kataloqu aç", "Əlaqə"), ("Главная", "Open catalog")),
            ("/ru/", ("Главная", "Открыть каталог", "Контакты"), ("Ana səhifə", "Open catalog")),
            ("/en/", ("Home", "Open catalog", "Contacts"), ("Ana səhifə", "Открыть каталог")),
        )

        for path, expected, forbidden in checks:
            with self.subTest(path=path):
                response = self.client.get(path)
                for phrase in expected:
                    self.assertContains(response, phrase)
                for phrase in forbidden:
                    self.assertNotContains(response, phrase)

    def test_place_missing_translation_stays_hidden_and_event_source_is_identified(self):
        place = Place(
            name="Fallback Place",
            name_ru="Место без перевода",
            description_ru="Описание есть только по-русски.",
            extra_conditions="Условия есть только по-русски.",
        )
        event = Event(
            name="Fallback Event",
            name_ru="Событие без перевода",
            description_ru="Описание события есть только по-русски.",
        )

        self.assertEqual(place.description_i18n("ru"), "Описание есть только по-русски.")
        self.assertEqual(place.description_i18n("az"), "")
        self.assertEqual(place.description_i18n("en"), "")
        self.assertEqual(place.extra_conditions_i18n("ru"), "Условия есть только по-русски.")
        self.assertEqual(place.extra_conditions_i18n("az"), "")
        self.assertEqual(event.description_i18n("ru"), "Описание события есть только по-русски.")
        self.assertEqual(event.description_i18n("en"), "Описание события есть только по-русски.")
        from catalog.services.localized_content import localized_content
        source = localized_content(event, 'description', language='en')
        self.assertTrue(source['is_fallback'])
        self.assertEqual(source['language'], 'ru')
        self.assertEqual(event.description_en, '')

    def test_site_settings_and_legacy_seo_json_do_not_leak_ru_or_az_copy(self):
        site = SiteSettings(
            home_title_ru="Русский заголовок",
            about_text_ru="Русский текст о проекте",
        )
        self.assertEqual(site.home_title_i18n("az"), "")
        self.assertEqual(site.about_text_i18n("en"), "")

        content = CatalogContentSettings(
            seo_pages_json={
                "legacy-page": {
                    "title": "AZ legacy title",
                    "meta_description": "AZ legacy description",
                    "intro": "AZ legacy intro",
                    "benefits": [],
                    "catalog_query": "",
                    "faq": [],
                }
            }
        )
        self.assertIn("legacy-page", content.seo_pages("az"))
        self.assertNotIn("legacy-page", content.seo_pages("ru"))
        self.assertNotIn("legacy-page", content.seo_pages("en"))

    def test_home_map_javascript_gets_age_and_error_labels_from_template(self):
        source = (settings.BASE_DIR / "static/js/home_map.js").read_text(encoding="utf-8")
        self.assertNotIn('return from + "–" + to + " yaş"', source)
        self.assertIn("mapEl.dataset.ageRangeLabel", source)
        self.assertIn("homeMapUnavailableLabel", source)
        # This class also has an intentionally demo-named card, excluded from maps.
        create_quality_place(name="Age range venue", name_az="Yaşa uyğun dərslər",
                             name_ru="Занятия по возрасту", name_en="Activities by age")
        # Verify the rendered include wiring, including the active URL language.
        for path, label in (("/", "{from}–{to} yaş"),
                            ("/ru/", "{from}–{to} лет"),
                            ("/en/", "Ages {from}–{to}")):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'data-age-range-label="{label}"')

    def test_home_map_marker_click_uses_shared_age_labels(self):
        source = (settings.BASE_DIR / "static/js/home_map.js").read_text(encoding="utf-8")

        self.assertIn(
            "const { mapEl, mapNoteEl, places, detailsLabel, ageLabels } = sharedState;",
            source,
        )
        self.assertIn(
            "renderPopupContent(place, detailsLabel, ageLabels)",
            source,
        )
        self.assertNotIn("state.ageLabels", source)


class EventsLandingTests(TestCase):
    def setUp(self):
        self.place = create_quality_place(
            name="Event Place",
            name_ru="Площадка для событий",
            district="Ясамал",
        )
        now = timezone.now()
        self.upcoming_event = Event.objects.create(
            related_place=self.place,
            name="Weekend Workshop",
            name_ru="Мастер-класс выходного дня",
            description_ru="Подробное описание открытого семейного мастер-класса для детей и родителей.",
            category="ART",
            start_datetime=now + timedelta(days=2),
            end_datetime=now + timedelta(days=2, hours=2),
            status=Event.STATUS_PUBLISHED,
            address="Ясамал, Баку",
            price_text="25 AZN",
        )
        Event.objects.create(
            name="Past Event",
            name_ru="Прошедшее событие",
            description_ru="Это событие уже завершилось и не должно быть на афише.",
            category="ART",
            start_datetime=now - timedelta(days=3),
            end_datetime=now - timedelta(days=2),
            status=Event.STATUS_PUBLISHED,
            address="Баку",
        )

    def test_events_landing_shows_only_active_events(self):
        with override("ru"):
            response = self.client.get(reverse("events_landing"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["results_total"], 1)
        self.assertContains(response, "Мастер-класс выходного дня")
        self.assertNotContains(response, "Прошедшее событие")

    def test_events_landing_does_not_render_filter_controls(self):
        response = self.client.get(reverse("events_landing"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="q"')
        self.assertContains(response, 'name="category"')
        self.assertContains(response, 'name="district"')
        self.assertContains(response, 'name="format"')
        self.assertContains(response, 'name="age_from"')
        self.assertContains(response, 'name="age_to"')

    def test_home_upcoming_events_link_points_to_events_landing(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, f'href="{reverse("events_landing")}"')

    def test_home_slider_shows_at_most_eight_upcoming_events(self):
        now = timezone.now()
        for idx in range(9):
            Event.objects.create(
                name=f"Extra Event {idx}",
                name_ru=f"Дополнительное событие {idx}",
                description_ru="Дополнительное событие для проверки лимита на главной.",
                category="ART",
                start_datetime=now + timedelta(days=3 + idx),
                end_datetime=now + timedelta(days=3 + idx, hours=2),
                status=Event.STATUS_PUBLISHED,
                address="Баку",
            )

        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["upcoming_events"]), 8)

    def event_with_approved_address(self, address):
        event = Event.objects.create(name_ru='Событие с историческим адресом', category='ART',
            start_datetime=self.upcoming_event.start_datetime, end_datetime=self.upcoming_event.end_datetime,
            status=Event.STATUS_PUBLISHED, address=address, venue_snapshot={'address': address})
        event.address = 'Legacy address must not leak'
        event.save(update_fields=['address', 'updated_at'])
        return event

    def test_event_address_is_localized_for_az_public_pages(self):
        self.upcoming_event = self.event_with_approved_address('ул. Школьная 9, Баку')

        with override("az"):
            events_response = self.client.get(reverse("events_landing"))
            detail_response = self.client.get(self.upcoming_event.get_absolute_url())

        self.assertContains(events_response, "küç. Məktəb 9, Bakı")
        self.assertContains(detail_response, "küç. Məktəb 9, Bakı")
        self.assertNotContains(detail_response, 'Legacy address must not leak')
        self.upcoming_event.refresh_from_db()
        self.assertEqual(self.upcoming_event.venue_snapshot['address'], 'ул. Школьная 9, Баку')

    def test_event_address_is_localized_for_en_public_pages(self):
        self.upcoming_event = self.event_with_approved_address('пр. Гусейна Джавида 18, Баку')

        with override("en"):
            response = self.client.get(reverse("events_landing"))

        self.assertContains(response, "Ave. Huseyn Javid 18, Baku")
        self.assertNotContains(response, 'Legacy address must not leak')
        self.upcoming_event.refresh_from_db()
        self.assertEqual(self.upcoming_event.venue_snapshot['address'], 'пр. Гусейна Джавида 18, Баку')
