import json
import re
from pathlib import Path
from io import BytesIO, StringIO
from datetime import timedelta
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils.datastructures import MultiValueDict
from django.utils.html import escape
from django.utils import timezone
from django.utils.translation import gettext as translate, override
from catalog.controllers.place_controller import PlaceController
from catalog.forms import OwnerPlaceCreateForm
from catalog.domain_admin.place import EventAdminForm, PlaceAdmin, PlaceAdminForm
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
    PlaceReviewsByClub,
    SiteGalleryImage,
    SiteSettings,
    SiteReview,
    SiteReviewReaction,
    SiteVisit,
    Specialist,
    Subcategory,
    UserEmailVerification,
    UserProfile,
)
from catalog.services.geocoding import PlaceGeocodingService
from catalog.services.content_quality import (
    PLACE_QUALITY_ERROR_LABELS,
    QualityCheck,
    place_quality_error_labels,
    public_place_queryset,
    public_review_queryset,
    review_quality_check,
)
from catalog.services.place_readiness import evaluate_place_readiness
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
from config.views import serve_media_file
User = get_user_model()

from catalog.testcases.utils import *
from catalog.testcases.utils import create_ready_place


def create_reviewable_event(actor, *, name, published=False, **values):
    """Exercise actual organizer and interval validation, never a publication mock."""
    from catalog.models import Organization
    from catalog.services import event_domain
    organizer = Organization.objects.create(owner=actor, created_by=actor, name_az='Confirmed organizer',
        status='published', approved_at=timezone.now())
    start = timezone.now() + timedelta(days=5)
    event = event_domain.create_event(actor=actor, values={
        'name': name, 'name_az': name, 'description_az': 'Approved event description', 'category_id': 'EDU',
        'organizer_organization_id': organizer.pk, 'event_format': 'online',
        'photo': 'events/reviewable-fixture.jpg', 'phone': '+994501112233', 'price_mode': 'unknown',
        'start_datetime': start, 'end_datetime': start+timedelta(hours=2), 'languages': 'az', **values})
    if published:
        event_domain.publish_event(actor=actor, event_id=event.pk, expected_updated_at=event.updated_at)
        event.refresh_from_db()
    return event


def decide_admin_review_bulk(client, heads, action):
    """Bind a bulk decision to the candidate/visibility shown by its admin list."""
    url = reverse('admin:catalog_' + heads[0]._meta.model_name + '_changelist')
    snapshot = client.get(url).context_data['review_snapshot']
    return client.post(url, {'action': action, '_selected_action': [head.pk for head in heads],
                             'review_snapshot': snapshot})


def decide_typed_review(client, head, *, kind, approve):
    """The current review workflow names an exact pending revision, not a bulk toggle."""
    head.refresh_from_db()
    assert head.candidate_revision_id is not None
    return client.post(reverse('typed_review_action', args=[kind, head.pk, 'approve' if approve else 'reject']),
        {'revision_id': head.candidate_revision_id, 'reason': 'Reviewed synthetic revision'})


def create_pending_review(target, rating, text):
    from catalog.services.review_versions import submit_review
    author = User.objects.create_user('versioned_review_' + str(User.objects.count()))
    return submit_review(target=target, user=author, rating=rating, text=text)[0]


class TestAdminTemporaryEventInputs(TestCase):
    def setUp(self):
        Category.objects.get_or_create(
            code="EDU",
            defaults={"name": "Education", "name_ru": "Образование"},
        )
        self.superuser = User.objects.create_superuser(
            username="admin_temp_fields",
            email="admin-temp-fields@example.com",
            password="StrongPass123!!",
        )
        self.place = Place.objects.create(
            name="Temporary Admin Place",
            name_az="Temporary Admin Place",
            category="EDU",
            is_temporary=True,
            temporary_start=timezone.now() + timedelta(days=2),
            temporary_end=timezone.now() + timedelta(days=2, hours=2),
        )
        self.client.login(username="admin_temp_fields", password="StrongPass123!!")

    def test_place_admin_form_uses_compact_datetime_local_inputs(self):
        form = PlaceAdminForm(instance=self.place)

        self.assertEqual(form.fields["temporary_start"].widget.input_type, "datetime-local")
        self.assertEqual(form.fields["temporary_end"].widget.input_type, "datetime-local")
        self.assertEqual(
            form.initial["temporary_start"],
            timezone.localtime(self.place.temporary_start).strftime(PlaceAdminForm.DATETIME_LOCAL_FORMAT),
        )
        self.assertEqual(
            form.initial["temporary_end"],
            timezone.localtime(self.place.temporary_end).strftime(PlaceAdminForm.DATETIME_LOCAL_FORMAT),
        )

    def test_place_admin_form_supports_open_ended_age(self):
        self.place.age_to = 12
        self.place.save(update_fields=["age_to"])
        form = PlaceAdminForm(
            data={
                "name_az": "Yaş limiti olmayan yer",
                "publication_token": PlaceAdminForm(instance=self.place).initial['publication_token'],
                "category": "EDU",
                "age_from": "3",
                "age_open_ended": "on",
                "status": Place.STATUS_DRAFT,
                "is_active": "",
                "likes_count": "0",
                "rating_avg": "0",
                "rating_count": "0",
                "region": "baku",
                "district": "baku_yasamal",
                "pricing_plans": "[]",
            },
            instance=self.place,
        )

        self.assertTrue(form.is_valid(), form.errors)
        place = form.save()
        self.assertEqual(place.age_from, 3)
        self.assertIsNone(place.age_to)
        self.assertTrue(place.age_open_ended)

    def test_duplicate_candidates_warn_about_matching_contact_and_address(self):
        duplicate = Place.objects.create(
            name="Existing place",
            name_az="Mövcud yer",
            category="EDU",
            phone3="+994501234567",
            website="https://example.com/club",
            instagram="example_club",
            address="Bakı, Yasamal, Nizami küçəsi 10",
        )

        response = self.client.get(
            reverse("admin:catalog_place_duplicate_candidates"),
            {
                "phone": "+994 50 123 45 67",
                "website": "https://www.example.com/club/",
                "instagram": "@example_club",
                "address": "Bakı, Yasamal, Nizami küçəsi 10",
            },
        )

        self.assertEqual(response.status_code, 200)
        result = response.json()["results"]
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], duplicate.pk)
        self.assertEqual(set(result[0]["matched"]), {"Телефон", "Сайт", "Instagram", "Адрес"})
        self.assertEqual(set(result[0]["evidence"][0]["signals"]), {"phone", "website", "instagram", "address"})

    def test_place_form_exposes_age_and_duplicate_controls(self):
        response = self.client.get(f"{reverse('admin:catalog_place_add')}?type=place")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="age_open_ended"', html=False)
        self.assertContains(response, "data-duplicate-candidates-url", html=False)
        self.assertContains(response, "kidsmap_place_duplicates.js", html=False)

    def test_place_admin_form_exposes_and_saves_custom_price_badges(self):
        response = self.client.get(reverse("admin:catalog_place_change", args=[self.place.pk]))

        self.assertEqual(response.status_code, 200)
        form_class = response.context["adminform"].form.__class__
        badge_fields = {
            "custom_price_badge_az",
            "custom_price_badge_ru",
            "custom_price_badge_en",
        }
        self.assertTrue(badge_fields.issubset(form_class.base_fields))
        self.assertContains(response, 'name="custom_price_badge_az"', count=1, html=False)
        self.assertContains(response, 'name="custom_price_badge_ru"', count=1, html=False)
        self.assertContains(response, 'name="custom_price_badge_en"', count=1, html=False)

        form = form_class(
            data={
                "_save_draft": "1",
                "publication_token": response.context['adminform'].form.initial['publication_token'],
                "name_az": self.place.name_az,
                "category": "EDU",
                "pricing_plans": "[]",
                "custom_price_badge_az": "İlk dərs pulsuzdur",
                "custom_price_badge_ru": "Первый урок бесплатно",
                "custom_price_badge_en": "First lesson free",
            },
            instance=self.place,
        )
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.place.refresh_from_db()
        self.assertEqual(self.place.custom_price_badge_az, "İlk dərs pulsuzdur")
        self.assertEqual(self.place.custom_price_badge_ru, "Первый урок бесплатно")
        self.assertEqual(self.place.custom_price_badge_en, "First lesson free")

    def test_place_json_export_includes_custom_price_badges(self):
        self.place.custom_price_badge_az = "Pulsuz"
        self.place.custom_price_badge_ru = "Бесплатно"
        self.place.custom_price_badge_en = "Free"
        self.place.save(
            update_fields=[
                "custom_price_badge_az",
                "custom_price_badge_ru",
                "custom_price_badge_en",
            ]
        )

        response = self.client.get(
            reverse("admin:catalog_place_export_json", args=[self.place.pk])
        )

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(payload["custom_price_badge_az"], "Pulsuz")
        self.assertEqual(payload["custom_price_badge_ru"], "Бесплатно")
        self.assertEqual(payload["custom_price_badge_en"], "Free")

    def test_place_management_controls_are_compact_and_not_duplicated(self):
        response = self.client.get(reverse("admin:catalog_place_change", args=[self.place.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-place-management", html=False)
        self.assertContains(response, "data-place-recommendation-order", html=False)
        self.assertContains(response, 'id="id_is_active"', count=1, html=False)
        self.assertNotContains(response, 'id="id_is_verified"', html=False)
        self.assertNotContains(response, 'name="likes_count"', html=False)

    def test_place_changelist_filters_by_staff_member_who_added_card(self):
        other_staff = User.objects.create_user(
            username="content_manager_filter",
            email="content-manager-filter@example.com",
            password="StrongPass123!!",
            is_staff=True,
        )
        Place.objects.create(
            name="Added by admin",
            name_az="Admin əlavə edib",
            category="EDU",
            created_by=self.superuser,
        )
        Place.objects.create(
            name="Added by content manager",
            name_az="Menecer əlavə edib",
            category="EDU",
            created_by=other_staff,
        )
        Place.objects.bulk_create(
            [
                Place(
                    name=f"Admin pagination place {index}",
                    name_az=f"Admin səhifələmə {index}",
                    slug=f"admin-pagination-place-{index}",
                    category="EDU",
                    created_by=self.superuser,
                )
                for index in range(15)
            ]
        )

        response = self.client.get(
            reverse("admin:catalog_place_changelist"),
            {"created_by": self.superuser.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Added by content manager")
        self.assertContains(response, 'data-field="created_by"', html=False)
        self.assertContains(response, 'km-redesign-pagination__page', html=False)
        self.assertContains(response, f"?created_by={self.superuser.pk}&amp;p=2", html=False)

        unknown_response = self.client.get(
            reverse("admin:catalog_place_changelist"),
            {"created_by": "__unknown__"},
        )
        self.assertEqual(unknown_response.status_code, 200)
        self.assertContains(unknown_response, self.place.name)
        self.assertNotContains(unknown_response, "Added by content manager")

    def test_place_change_page_hides_legacy_temporary_datetime_inputs(self):
        response = self.client.get(reverse("admin:catalog_place_change", args=[self.place.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="temporary_start"', html=False)
        self.assertNotContains(response, 'name="temporary_end"', html=False)
        self.assertNotContains(response, 'name="temporary_start_0"', html=False)
        self.assertNotContains(response, 'name="temporary_end_0"', html=False)
        self.assertContains(response, "Постоянное место")

    def test_place_change_page_exposes_home_recommendation_controls(self):
        response = self.client.get(reverse("admin:catalog_place_change", args=[self.place.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="is_home_recommended"', html=False)
        self.assertContains(response, 'name="home_recommended_order"', html=False)

    def test_localized_admin_add_choice_route_is_reachable(self):
        response = self.client.get("/ru/admin/add-choice/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Добавить публикацию")
        self.assertContains(response, "data-km-sidebar-group", html=False)
        self.assertContains(response, "kidsmap_add_choice.css", html=False)

    def test_place_form_breadcrumb_returns_to_safe_previous_admin_page(self):
        previous_url = "/ru/admin/add-choice/"
        response = self.client.get(
            f"{reverse('admin:catalog_place_add')}?type=permanent",
            HTTP_REFERER=f"http://testserver{previous_url}",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'href="http://testserver{previous_url}"', html=False)
        self.assertContains(response, "Вернуться на предыдущий шаг", html=False)

    def test_place_form_breadcrumb_falls_back_to_place_list_without_referer(self):
        response = self.client.get(f"{reverse('admin:catalog_place_add')}?type=permanent")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("admin:catalog_place_changelist"), html=False)


class TestAdminHomeRecommendations(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="admin_home_recommendations",
            email="admin-home-recommendations@example.com",
            password="StrongPass123!!",
        )
        self.client.login(username="admin_home_recommendations", password="StrongPass123!!")
        self.places = [
            create_quality_place(
                name=f"Recommendation Place {index}",
                name_az=f"Tövsiyə məkanı {index}",
                name_ru=f"Рекомендуемое место {index}",
            )
            for index in range(1, 6)
        ]

    def test_place_list_renders_visual_home_recommendation_editor(self):
        self.places[0].is_home_recommended = True
        self.places[0].home_recommended_order = 10
        self.places[0].save(update_fields=["is_home_recommended", "home_recommended_order"])

        response = self.client.get(reverse("admin:catalog_place_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-home-recommendations", html=False)
        self.assertContains(response, "kidsmap_home_recommendations.css", html=False)
        self.assertContains(response, "kidsmap_home_recommendations.js", html=False)
        self.assertContains(response, "Рекомендуемые места")
        self.assertContains(response, "Рекомендуемое место 1")
        self.assertContains(response, "data-home-recs-limit", html=False)
        self.assertContains(response, 'value="4"', html=False)
        self.assertContains(
            response,
            f'data-save-url="{reverse("admin:catalog_place_home_recommendations_save")}"',
            html=False,
        )
        self.assertNotContains(response, "catalog_moderation/moderationplace/home-recommendations", html=False)

    def test_admin_can_save_home_recommendations_and_order(self):
        save_url = reverse("admin:catalog_place_home_recommendations_save")

        response = self.client.post(
            save_url,
            data=json.dumps({"place_ids": [self.places[2].pk, self.places[0].pk]}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.places[0].refresh_from_db()
        self.places[2].refresh_from_db()
        self.assertTrue(self.places[2].is_home_recommended)
        self.assertEqual(self.places[2].home_recommended_order, 10)
        self.assertTrue(self.places[0].is_home_recommended)
        self.assertEqual(self.places[0].home_recommended_order, 20)

    def test_admin_can_expand_carousel_and_home_uses_that_limit(self):
        response = self.client.post(
            reverse("admin:catalog_place_home_recommendations_save"),
            data=json.dumps(
                {
                    "place_ids": [place.pk for place in self.places],
                    "limit": 5,
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["max_items"], 5)
        home = self.client.get("/ru/")
        self.assertEqual(
            [place.pk for place in home.context["home_rail_places"]],
            [place.pk for place in self.places],
        )

    def test_admin_rejects_more_than_four_home_recommendations(self):
        response = self.client.post(
            reverse("admin:catalog_place_home_recommendations_save"),
            data=json.dumps({"place_ids": [place.pk for place in self.places]}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])
        self.assertFalse(Place.objects.filter(is_home_recommended=True).exists())

    def test_candidate_search_returns_only_public_places(self):
        hidden_place = create_quality_place(
            name="Hidden Recommendation Place",
            name_ru="Скрытое место",
            is_active=False,
            status=Place.STATUS_DRAFT,
        )

        response = self.client.get(
            reverse("admin:catalog_place_home_recommendation_candidates"),
            {"q": "Recommendation Place"},
        )

        self.assertEqual(response.status_code, 200)
        result_ids = {item["id"] for item in response.json()["results"]}
        self.assertEqual(result_ids, {place.pk for place in self.places})
        self.assertNotIn(hidden_place.pk, result_ids)

    def test_admin_cannot_add_temporary_place_to_home_carousel(self):
        temporary_place = create_quality_place(
            name="Temporary carousel place",
            name_ru="Временное место для карусели",
            is_temporary=True,
        )

        response = self.client.post(
            reverse("admin:catalog_place_home_recommendations_save"),
            data=json.dumps({"place_ids": [temporary_place.pk], "limit": 1}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Place.objects.filter(is_home_recommended=True).exists())


class TestAzerbaijanPhoneFormatting(TestCase):
    def test_place_admin_form_formats_existing_phone_for_input(self):
        place = Place(
            name="Phone Formatting Club",
            name_az="Phone Formatting Club",
            category="EDU",
            phone1="+994501234567",
        )

        form = PlaceAdminForm(instance=place)

        self.assertEqual(form.initial["phone1"], "+994 50 123 45 67")

    def test_place_admin_form_normalizes_local_azerbaijan_phone(self):
        form = PlaceAdminForm()
        form.cleaned_data = {"phone1": "050 123 45 67"}

        self.assertEqual(form.clean_phone1(), "+994501234567")


class TestAdminEventInputs(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="admin_event_fields",
            email="admin-event-fields@example.com",
            password="StrongPass123!!",
        )
        now = timezone.now() + timedelta(days=3)
        self.event = Event.objects.create(
            name="Admin Event Compact",
            name_az="Admin Event Compact",
            category="EDU",
            start_datetime=now,
            end_datetime=now + timedelta(hours=2),
            published_at=now - timedelta(hours=1),
            status=Event.STATUS_DRAFT,
        )
        self.client.login(username="admin_event_fields", password="StrongPass123!!")

    def test_event_admin_form_uses_datetime_picker_inputs(self):
        form = EventAdminForm(instance=self.event)

        self.assertEqual(form.fields["start_datetime"].widget.input_type, "text")
        self.assertEqual(form.fields["end_datetime"].widget.input_type, "text")
        self.assertEqual(form.fields["published_at"].widget.input_type, "datetime-local")
        self.assertEqual(
            form.initial["start_datetime"],
            timezone.localtime(self.event.start_datetime).strftime(EventAdminForm.PICKER_DATETIME_FORMAT),
        )
        self.assertEqual(
            form.initial["end_datetime"],
            timezone.localtime(self.event.end_datetime).strftime(EventAdminForm.PICKER_DATETIME_FORMAT),
        )

    def test_event_admin_supplies_localized_calendar_accessible_names(self):
        for language, monday, hour in (
            ('az', 'Bazar ertəsi', 'Saat'),
            ('ru', 'Понедельник', 'Часы'),
            ('en', 'Monday', 'Hour'),
        ):
            with self.subTest(language=language), override(language):
                self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
                response = self.client.get(reverse("admin:catalog_event_change", args=[self.event.pk]))
                self.assertContains(response, 'id="km-datetime-picker-copy"', count=1)
                copy = json.loads(re.search(
                    r'<script id="km-datetime-picker-copy" type="application/json">(.*?)</script>',
                    response.content.decode(),
                ).group(1))
                self.assertEqual(copy['weekdays']['longhand'][1], monday)
                self.assertEqual(copy['hourAriaLabel'], hour)

    def test_event_gallery_receives_localized_dynamic_count(self):
        for language, text in (
            ("az", "Yüklənib: {count} / 10 şəkil"),
            ("ru", "Сейчас загружено {count} из 10 фото"),
            ("en", "Uploaded: {count} of 10 photos"),
        ):
            with self.subTest(language=language):
                self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
                response = self.client.get(reverse("admin:catalog_event_change", args=[self.event.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertIn(f'data-gallery-count-message="{text}"', response.content.decode())

    def test_event_change_page_renders_flatpickr_datetime_inputs(self):
        response = self.client.get(reverse("admin:catalog_event_change", args=[self.event.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="start_datetime"', html=False)
        self.assertContains(response, 'name="end_datetime"', html=False)
        self.assertContains(response, 'name="published_at"', html=False)
        self.assertContains(response, 'data-kidsmap-datetime-picker="1"', count=2, html=False)
        self.assertContains(response, 'type="datetime-local" name="published_at"', count=1)
        self.assertContains(response, 'type="datetime-local" name="ticket_availability_checked_at"', count=1)
        self.assertNotContains(response, 'name="start_datetime_0"', html=False)
        self.assertNotContains(response, 'name="end_datetime_0"', html=False)
        self.assertNotContains(response, 'name="published_at_0"', html=False)

class TestAdminOwnershipModerationUX(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(
            username="superadmin_adminux",
            email="superadmin-adminux@example.com",
            password="StrongPass123!!",
        )
        self.owner_user = User.objects.create_user(
            username="owner_adminux",
            email="owner-adminux@example.com",
            password="StrongPass123!!",
        )
        self.second_owner_user = User.objects.create_user(
            username="owner_adminux_second",
            email="owner-adminux-second@example.com",
            password="StrongPass123!!",
        )
        UserProfile.objects.create(user=self.owner_user)
        UserProfile.objects.create(user=self.second_owner_user)
        self.place = Place.objects.create(
            name="Admin UX Place",
            name_ru="Кружок для модерации",
            category="EDU",
            is_active=True,
        )
        self.request_item = PlaceOwnershipRequest.objects.create(
            place=self.place,
            applicant=self.owner_user,
            note="Прошу одобрить владение",
            status=PlaceOwnershipRequest.STATUS_PENDING,
        )
        self.client.login(username="superadmin_adminux", password="StrongPass123!!")

    def _ga4_disabled_context(self):
        return {
            "enabled": False,
            "connected": False,
            "measurement_id": "",
            "property_id": "",
            "credentials_path": "",
            "error": "",
            "period_stats": {
                "day": {"active_users": 0, "sessions": 0, "page_views": 0},
                "week": {"active_users": 0, "sessions": 0, "page_views": 0},
                "month": {"active_users": 0, "sessions": 0, "page_views": 0},
                "year": {"active_users": 0, "sessions": 0, "page_views": 0},
            },
            "daily_chart": {"labels": [], "active_users": [], "page_views": []},
            "top_pages": [],
            "top_events": [],
        }

    def _admin_place_change_payload(self, **overrides):
        source = self.client.get(reverse('admin:catalog_place_change', args=[self.place.pk]))
        self.assertEqual(source.status_code, 200)
        token = source.context['adminform'].form.initial['publication_token']
        overridden_district = overrides.pop("district", None)
        overridden_region = overrides.pop("region", None)

        from catalog.services.locations import normalize_to_key
        db_district = normalize_to_key(overridden_district or self.place.district or "")

        if not db_district:
            region_val = "baku"
            district_val = "baku_yasamal"
        elif db_district.startswith("baku_"):
            region_val = "baku"
            district_val = db_district
        elif db_district == "baku":
            region_val = "baku"
            district_val = "baku_yasamal"
        else:
            region_val = db_district
            district_val = ""

        if overridden_region:
            region_val = overridden_region
        if overridden_district and overridden_district != "baku":
            # If overridden_district is a key like baku_yasamal or a normalized key, use it
            norm_overridden = normalize_to_key(overridden_district)
            if norm_overridden.startswith("baku_"):
                region_val = "baku"
                district_val = norm_overridden
            elif norm_overridden != "baku":
                region_val = norm_overridden
                district_val = ""

        data = {
            "publication_token": token,
            "unpublish_version": Place.objects.get(pk=self.place.pk).content_version,
            "name": self.place.name,
            "name_ru": self.place.name_ru,
            "name_az": self.place.name_az,
            "name_en": self.place.name_en,
            "description_ru": self.place.description_ru,
            "description_az": self.place.description_az,
            "description_en": self.place.description_en,
            "category": self.place.category_id or "",
            "subcategory": self.place.subcategory_id or "",
            "is_temporary": "on" if self.place.is_temporary else "",
            "temporary_start": "",
            "temporary_end": "",
            "is_active": "on" if self.place.is_active else "",
            "is_verified": "on" if self.place.is_verified else "",
            "status": self.place.status,
            "rejection_reason": self.place.rejection_reason,
            "owner": str(self.place.owner_id or ""),
            "likes_count": str(self.place.likes_count or 0),
            "age_from": "" if self.place.age_from is None else str(self.place.age_from),
            "age_to": "" if self.place.age_to is None else str(self.place.age_to),
            "price_from": "" if self.place.price_from is None else str(self.place.price_from),
            "price_to": "" if self.place.price_to is None else str(self.place.price_to),
            "price_per_lesson": "" if self.place.price_per_lesson is None else str(self.place.price_per_lesson),
            "price_per_month": "" if self.place.price_per_month is None else str(self.place.price_per_month),
            "price_per_8_lessons": "" if self.place.price_per_8_lessons is None else str(self.place.price_per_8_lessons),
            "lesson_duration_minutes": (
                "" if self.place.lesson_duration_minutes is None else str(self.place.lesson_duration_minutes)
            ),
            "region": region_val,
            "district": district_val,
            "metro": self.place.metro,
            "address": self.place.address,
            "lat": "" if self.place.lat is None else str(self.place.lat),
            "lng": "" if self.place.lng is None else str(self.place.lng),
            "phone1": self.place.phone1,
            "phone2": self.place.phone2,
            "phone3": self.place.phone3,
            "instagram": self.place.instagram,
            "website": self.place.website,
            "schedule": self.place.schedule,
            "schedule_mode": self.place.schedule_mode,
            "schedule_note_az": self.place.schedule_note_az,
            "schedule_note_ru": self.place.schedule_note_ru,
            "schedule_note_en": self.place.schedule_note_en,
            "extra_conditions": self.place.extra_conditions,
            "additional_info": self.place.additional_info,
            "gallery-TOTAL_FORMS": "0",
            "gallery-INITIAL_FORMS": "0",
            "gallery-MIN_NUM_FORMS": "0",
            "gallery-MAX_NUM_FORMS": "1000",
            "reviews-TOTAL_FORMS": "0",
            "reviews-INITIAL_FORMS": "0",
            "reviews-MIN_NUM_FORMS": "0",
            "reviews-MAX_NUM_FORMS": "1000",
            "change_audits-TOTAL_FORMS": "0",
            "change_audits-INITIAL_FORMS": "0",
            "change_audits-MIN_NUM_FORMS": "0",
            "change_audits-MAX_NUM_FORMS": "1000",
        }
        data.update(overrides)
        return data

    def _admin_event_change_payload(self, event=None, **overrides):
        event = event or Event.objects.create(
            name="Admin Event",
            name_az="Admin Event",
            category="EDU",
            start_datetime=timezone.now() + timedelta(days=2),
            end_datetime=timezone.now() + timedelta(days=2, hours=2),
            status=Event.STATUS_DRAFT,
        )
        data = {
            "expected_updated_at": event.updated_at.isoformat(),
            "event_format": event.event_format,
            "organizer_organization": str(event.organizer_organization_id or ""),
            "organizer_specialist": str(event.organizer_specialist_id or ""),
            "owner": str(event.owner_id or ""),
            "related_place": str(event.related_place_id or ""),
            "name": event.name,
            "slug": event.slug,
            "category": event.category_id or "",
            "name_az": event.name_az,
            "name_ru": event.name_ru,
            "name_en": event.name_en,
            "description_az": event.description_az,
            "description_ru": event.description_ru,
            "description_en": event.description_en,
            "start_datetime": "" if event.start_datetime is None else timezone.localtime(event.start_datetime).strftime(EventAdminForm.PICKER_DATETIME_FORMAT),
            "end_datetime": "" if event.end_datetime is None else timezone.localtime(event.end_datetime).strftime(EventAdminForm.PICKER_DATETIME_FORMAT),
            "age_from": "" if event.age_from is None else str(event.age_from),
            "age_to": "" if event.age_to is None else str(event.age_to),
            "price_text": event.price_text,
            "price_mode": event.price_mode, "price_amount": "" if event.price_amount is None else event.price_amount,
            "price_amount_max": "" if event.price_amount_max is None else event.price_amount_max, "price_currency": event.price_currency,
            "registration_method": event.registration_method, "registration_url": event.registration_url,
            "whatsapp": event.whatsapp,
            "address": event.address,
            "phone": event.phone,
            "instagram": event.instagram,
            "moderation_note": event.moderation_note,
            "status": event.status,
            "published_at_0": "" if event.published_at is None else timezone.localtime(event.published_at).strftime("%Y-%m-%d"),
            "published_at_1": "" if event.published_at is None else timezone.localtime(event.published_at).strftime("%H:%M:%S"),
            "rejection_reason": event.rejection_reason,
            "gallery-TOTAL_FORMS": "0",
            "gallery-INITIAL_FORMS": "0",
            "gallery-MIN_NUM_FORMS": "0",
            "gallery-MAX_NUM_FORMS": "10",
        }
        data.update(overrides)
        return data

    def test_admin_index_shows_pending_badge_and_hides_internal_models(self):
        response = self.client.get("/ru/admin/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "На рассмотрении: 1")
        self.assertContains(response, "Заявки на владение кружком")
        self.assertContains(response, "Пользователи сайта")
        self.assertContains(response, "Сотрудники админки")
        self.assertContains(response, "Отзывы о сайте")
        self.assertNotContains(response, "Профили пользователей")
        self.assertContains(response, reverse('admin:catalog_offeringgroup_changelist'))
        self.assertNotContains(response, "Аудит заявок на владение")

    def test_admin_navigation_pending_count_uses_only_ownership_requests(self):
        Place.objects.create(
            name="Pending Nav Place",
            name_ru="Pending Nav Place",
            category="EDU",
            is_active=False,
            status=Place.STATUS_PENDING,
        )
        Event.objects.create(
            name="Pending Nav Event",
            name_ru="Pending Nav Event",
            description_ru="Тестовое pending-мероприятие для проверки счётчика в меню админки.",
            category="EDU",
            start_datetime=timezone.now() + timedelta(days=3),
            end_datetime=timezone.now() + timedelta(days=3, hours=2),
            status=Event.STATUS_PENDING,
        )

        response = self.client.get("/ru/admin/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "На рассмотрении: 1")
        self.assertContains(response, "Заявки на владение кружком (на рассмотрении: 1)")
        self.assertNotContains(response, "На рассмотрении: 3")
        self.assertNotContains(response, "Заявки на владение кружком (на рассмотрении: 3)")

    def test_admin_index_dashboard_summary_uses_real_database_counts(self):
        Place.objects.create(
            name="Pending Summary Club",
            name_ru="Pending Summary Club",
            description_ru=(
                "Достаточно длинное описание для проверки дашборда админки и связи карточек сайта с базой данных."
            ),
            category="EDU",
            age_from=7,
            age_to=12,
            district="Baku",
            address="Summary street 10",
            phone1="+994501234567",
            schedule="Mon-Fri 15:00-18:00",
            price_from=90,
            price_to=120,
            is_active=False,
            status=Place.STATUS_PENDING,
        )
        Event.objects.create(
            name="Pending Summary Event",
            name_ru="Pending Summary Event",
            description_ru="Описание тестового мероприятия для проверки pending-счётчика в админке.",
            category="EDU",
            start_datetime=timezone.now() + timedelta(days=2),
            end_datetime=timezone.now() + timedelta(days=2, hours=2),
            status=Event.STATUS_PENDING,
        )
        PlaceReview.objects.create(
            place=self.place,
            user=self.owner_user,
            rating=4,
            text="Этот отзыв создан для проверки блока модерации на главной странице админки.",
            status=PlaceReview.STATUS_PENDING,
            is_approved=False,
        )

        response = self.client.get("/ru/admin/")
        content = response.content.decode("utf-8")

        self.assertEqual(response.status_code, 200)
        self.assertIn('aria-label="Постоянных мест: 2"', content)
        self.assertIn('aria-label="Опубликовано мест: 0"', content)
        self.assertIn(
            '<span class="km-dash-pending-card__count">1</span>\n'
            '                            <span class="km-dash-pending-card__label">Места на проверке</span>',
            content,
        )
        self.assertIn(
            '<span class="km-dash-pending-card__count">1</span>\n'
            '                            <span class="km-dash-pending-card__label">Мероприятия на проверке</span>',
            content,
        )
        self.assertIn(
            '<span class="km-dash-pending-card__count">1</span>\n'
            '                            <span class="km-dash-pending-card__label">Отзывы на проверке</span>',
            content,
        )
        self.assertIn(
            '<span class="km-dash-pending-card__count">1</span>\n'
            '                            <span class="km-dash-pending-card__label">Заявки владельцев</span>',
            content,
        )
        self.assertIn('aria-label="Пользователей сайта: 2"', content)
        self.assertContains(response, '/admin/catalog_moderation/moderationplace/', html=False)
        self.assertContains(response, '/admin/catalog/place/?is_temporary__exact=0" class="km-dash-kpi-card"', html=False)
        self.assertContains(response, '/admin/catalog/place/?is_temporary__exact=0&amp;status__exact=published" class="km-dash-kpi-card km-dash-kpi-card--success"', html=False)
        self.assertContains(response, '/admin/catalog_moderation/moderationevent/', html=False)
        self.assertContains(response, '/admin/catalog/event/?status__exact=published" class="km-dash-kpi-card km-dash-kpi-card--info"', html=False)
        self.assertContains(response, '/admin/catalog_moderation/moderationreview/', html=False)
        self.assertContains(response, '/admin/catalog/placeownershiprequest/?status__exact=PENDING', html=False)
        self.assertContains(response, '/admin/catalog/siteregistereduser/" class="km-dash-kpi-card"', html=False)

    def test_admin_language_switcher_uses_language_specific_next_urls(self):
        response = self.client.get("/ru/admin/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="language" value="ru"', html=False)
        self.assertContains(response, 'name="next" value="http://testserver/ru/admin/"', html=False)
        self.assertContains(response, 'name="language" value="az"', html=False)
        self.assertContains(response, 'name="next" value="http://testserver/admin/"', html=False)
        self.assertContains(response, 'name="language" value="en"', html=False)
        self.assertContains(response, 'name="next" value="http://testserver/en/admin/"', html=False)

    def test_admin_place_changelist_renders_search_suggestions_hook(self):
        response = self.client.get(reverse("admin:catalog_place_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-search-suggest-root', html=False)
        self.assertContains(
            response,
            f'data-suggestions-url="{reverse("admin:catalog_place_search_suggestions")}"',
            html=False,
        )
        self.assertContains(response, 'id="place-search-suggestions"', html=False)

    def test_admin_place_search_suggestions_returns_matching_places(self):
        Category.objects.get_or_create(code="TECH", defaults={"name": "Technology"})
        Place.objects.create(
            name="Robot Academy",
            name_ru="Robot Academy",
            category="TECH",
            address="Baku, Tech street 1",
            phone1="+994551112233",
            owner=self.owner_user,
            is_active=True,
        )

        response = self.client.get(
            reverse("admin:catalog_place_search_suggestions"),
            {"q": "Robot"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["results"])
        self.assertEqual(payload["results"][0]["label"], "Robot Academy")
        self.assertIn("Baku, Tech street 1", payload["results"][0]["meta"])

    def test_search_suggestions_do_not_reuse_the_previous_places_owner(self):
        unowned = Place.objects.create(name='late-owner-marker unowned', category='EDU')
        owned = Place.objects.create(name='late-owner-marker owned', category='EDU', owner=self.owner_user)
        response = self.client.get(reverse('admin:catalog_place_search_suggestions'), {'q': 'late-owner-marker'})
        self.assertEqual(response.status_code, 200)
        rows = response.json()['results']
        self.assertEqual([row['id'] for row in rows], [owned.pk, unowned.pk])
        self.assertEqual(rows[0]['owner'], self.owner_user.get_username())
        self.assertEqual(rows[1]['owner'], '')
        for row in rows:
            self.assertEqual(row['change_url'], reverse('admin:catalog_place_change', args=[row['id']]))
            self.assertTrue(row['category'])

    def test_admin_place_changelist_renders_filter_controls(self):
        response = self.client.get(reverse("admin:catalog_place_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-field="category"', html=False)
        self.assertNotContains(response, 'data-field="status"', html=False)
        self.assertContains(response, 'class="km-status-tabs"', html=False)
        self.assertContains(response, "Вкладки — единственный фильтр по статусу")
        self.assertContains(response, "Образование")
        self.assertContains(response, "На рассмотрении")

    @override_settings(
        GOOGLE_ANALYTICS_MEASUREMENT_ID="G-TEST123",
        GOOGLE_ANALYTICS_PROPERTY_ID="123456789",
    )
    @patch("catalog.services.admin_analytics.build_google_analytics_context")
    def test_admin_site_analytics_page_shows_ga4_block(self, ga4_context_mock):
        ga4_context_mock.return_value = {
            "enabled": True,
            "connected": True,
            "measurement_id": "G-TEST123",
            "property_id": "123456789",
            "credentials_path": "/app/.secrets/ga4.json",
            "error": "",
            "period_stats": {
                "day": {"active_users": 4, "sessions": 5, "page_views": 9},
                "week": {"active_users": 14, "sessions": 18, "page_views": 42},
                "month": {"active_users": 40, "sessions": 57, "page_views": 130},
                "year": {"active_users": 180, "sessions": 260, "page_views": 920},
            },
            "daily_chart": {
                "labels": ["01.04", "02.04"],
                "active_users": [3, 4],
                "page_views": [7, 9],
            },
            "top_pages": [{"page_path": "/ru/catalog/", "page_views": 55}],
            "top_events": [{"event_name": "place_open", "event_count": 17}],
        }

        response = self.client.get(reverse("admin:catalog_siteanalytics_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Статистика")
        self.assertContains(response, "/ru/catalog/")
        self.assertContains(response, "place_open")

    @patch("catalog.services.admin_analytics.build_google_analytics_context")
    def test_admin_site_analytics_page_uses_new_dashboard_layout_and_period_fallback(self, ga4_context_mock):
        ga4_context_mock.return_value = {
            "enabled": True,
            "connected": True,
            "measurement_id": "G-TEST123",
            "property_id": "123456789",
            "credentials_path": "/app/.secrets/ga4.json",
            "error": "",
            "period_stats": {
                "day": {"active_users": 4, "sessions": 5, "page_views": 9},
                "week": {"active_users": 14, "sessions": 18, "page_views": 42},
                "month": {"active_users": 40, "sessions": 57, "page_views": 130},
                "year": {"active_users": 180, "sessions": 260, "page_views": 920},
            },
            "daily_chart": {
                "labels": ["01.04", "02.04"],
                "active_users": [3, 4],
                "page_views": [7, 9],
            },
            "top_pages": [{"page_path": "/ru/catalog/", "page_views": 55}],
            "top_events": [{"event_name": "place_open", "event_count": 17}],
        }

        PlaceReview.objects.create(
            place=self.place,
            user=self.owner_user,
            rating=5,
            text="Отзывы нужны для карточки состояния каталога.",
            status=PlaceReview.STATUS_APPROVED,
            is_approved=True,
        )

        response_week = self.client.get(reverse("admin:catalog_siteanalytics_changelist"), {"period": 7})
        response_fallback = self.client.get(reverse("admin:catalog_siteanalytics_changelist"), {"period": 999})
        week_content = response_week.content.decode("utf-8")
        fallback_content = response_fallback.content.decode("utf-8")

        self.assertEqual(response_week.status_code, 200)
        self.assertContains(response_week, 'class="km-statistics-page"', html=False)
        self.assertContains(response_week, 'data-period="7"', html=False)
        self.assertContains(response_week, 'data-kpi="unique_sessions"', html=False)
        self.assertRegex(week_content, r'data-kpi-value="unique_sessions">\s*14\s*<')
        self.assertRegex(week_content, r'data-kpi-value="sessions">\s*18\s*<')
        self.assertRegex(week_content, r'data-kpi-value="page_views">\s*42\s*<')
        self.assertContains(response_week, "Популярные страницы GA4")
        self.assertContains(response_week, "/ru/catalog/")
        self.assertContains(response_week, "place_open")

        self.assertEqual(response_fallback.status_code, 200)
        self.assertContains(response_fallback, 'data-period="30"', html=False)
        self.assertRegex(fallback_content, r'data-kpi-value="unique_sessions">\s*40\s*<')

    @patch("catalog.services.admin_analytics.build_google_analytics_context")
    def test_admin_site_analytics_page_shows_empty_ga_blocks_without_local_fallback(self, ga4_context_mock):
        ga4_context_mock.return_value = self._ga4_disabled_context()

        response = self.client.get(reverse("admin:catalog_siteanalytics_changelist"), {"period": 30})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "GA4 пока не вернул событийные данные.")
        self.assertContains(response, "GA4 пока не вернул данные по страницам.")

    @patch("catalog.services.admin_analytics.build_google_analytics_context")
    def test_admin_site_analytics_page_does_not_create_demo_places(self, ga4_context_mock):
        ga4_context_mock.return_value = self._ga4_disabled_context()
        before_count = Place.objects.count()

        response = self.client.get(reverse("admin:catalog_siteanalytics_changelist"), {"period": 30})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Place.objects.count(), before_count)
        self.assertFalse(Place.objects.filter(slug__startswith="club-in-").exists())

    def test_admin_can_approve_request_with_direct_button_url(self):
        self.place.is_active = False
        self.place.save(update_fields=["is_active"])

        approve_url = reverse("admin:catalog_placeownershiprequest_approve", args=[self.request_item.id])
        confirm_response = self.client.get(approve_url)
        self.assertEqual(confirm_response.status_code, 200)

        response = self.client.post(
            approve_url,
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.request_item.refresh_from_db()
        self.place.refresh_from_db()
        self.assertEqual(self.request_item.status, PlaceOwnershipRequest.STATUS_APPROVED)
        self.assertEqual(self.place.owner, self.owner_user)
        self.assertFalse(self.place.is_active)  # Management approval does not publish content.

    def test_admin_can_reject_request_with_direct_button_url(self):
        second_request = PlaceOwnershipRequest.objects.create(
            place=self.place,
            applicant=self.second_owner_user,
            note="Повторная заявка",
            status=PlaceOwnershipRequest.STATUS_PENDING,
        )

        reject_url = reverse("admin:catalog_placeownershiprequest_reject", args=[second_request.id])
        confirm_response = self.client.get(reject_url)
        self.assertEqual(confirm_response.status_code, 200)

        response = self.client.post(
            reject_url,
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        second_request.refresh_from_db()
        self.assertEqual(second_request.status, PlaceOwnershipRequest.STATUS_REJECTED)

    def test_place_admin_shows_coordinates_and_readiness_statuses(self):
        self.place.lat = 40.4093
        self.place.lng = 49.8671
        self.place.save(update_fields=["lat", "lng", "updated_at"])
        Place.objects.create(
            name="Place Without Coordinates",
            name_ru="Карточка без координат",
            category="EDU",
            is_active=True,
        )

        response = self.client.get(reverse("admin:catalog_place_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Точка на карте есть")
        self.assertContains(response, "Нет координат")
        self.assertContains(response, "data-readiness-trigger", html=False)
        self.assertContains(response, 'data-total="12"', html=False)
        self.assertContains(response, "Локация")
        self.assertContains(response, "Состояние")
        self.assertContains(response, "Метки")
        self.assertContains(response, "Обновлено")
        self.assertContains(response, "admin/css/kidsmap_admin.css")

    def test_place_admin_changelist_shows_bulk_bar_quick_filters_and_row_actions(self):
        deleted_place = Place.objects.create(
            name="Deleted place",
            name_ru="Удалённая карточка",
            category="EDU",
            slug="deleted-place",
            is_active=True,
        )
        deleted_place.soft_delete(deleted_by=self.superuser)

        response = self.client.get(reverse("admin:catalog_place_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "km-bulk-floating-bar")
        self.assertContains(response, 'data-bulk-submit="move_selected_to_deleted"', html=False)
        self.assertContains(response, "Все на странице")
        self.assertContains(response, "Снять выбор")
        self.assertContains(response, "Опубликованы")
        self.assertContains(response, "Черновики")
        self.assertContains(response, 'href="?status__exact=draft"', html=False)
        self.assertContains(response, "В удалённых")
        self.assertContains(response, "Без координат")
        self.assertContains(response, 'data-row-action="toggle_pub"', html=False)

        deleted_response = self.client.get(
            reverse("admin:catalog_place_changelist"),
            data={"deleted_state": "deleted"},
        )
        self.assertContains(deleted_response, 'data-row-action="restore"', html=False)
        self.assertContains(response, "km-row-actions-dropdown")
        self.assertContains(response, "В удалённые")
        self.assertContains(response, "Восстановить")
        self.assertContains(response, "place-admin-dashboard")
        self.assertContains(response, "admin/css/pages/kidsmap_changelist.css")

    def test_place_state_rules_explain_blocked_publication_and_deleted_restore(self):
        place_admin = PlaceAdmin(Place, admin.site)
        self.place.status = Place.STATUS_DRAFT
        self.place.is_active = False
        self.place.save(update_fields=["status", "is_active", "updated_at"])
        draft_rules = place_admin.place_state_rules(self.place, self.superuser)
        self.assertEqual(draft_rules["toggle_pub"][0], "conditional")
        self.assertTrue(draft_rules["toggle_pub"][1])

        self.place.soft_delete(deleted_by=self.superuser)
        deleted_rules = place_admin.place_state_rules(self.place, self.superuser)
        self.assertEqual(deleted_rules["restore"][0], "allowed")
        self.assertEqual(deleted_rules["toggle_pub"][0], "disabled")

    def test_event_admin_changelist_shows_bulk_bar_and_visibility_actions(self):
        response = self.client.get(reverse("admin:catalog_event_changelist"))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertTrue("Мероприятия" in content or "Tədbirlər" in content)
        self.assertContains(response, "km-place-bulk-bar")
        self.assertContains(response, 'data-action="mark_published"', html=False)
        self.assertContains(response, 'data-action="mark_draft"', html=False)
        self.assertContains(response, 'data-action="mark_pending"', html=False)

    def test_event_admin_bulk_publish_action_updates_status(self):
        event = create_reviewable_event(self.superuser, name='Draft Event')

        response = self.client.post(
            reverse("admin:catalog_event_changelist"),
            data={
                "action": "mark_published",
                "_selected_action": [str(event.pk)],
                "index": "0",
                "select_across": "0",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        event.refresh_from_db()
        self.assertEqual(event.status, Event.STATUS_PUBLISHED)
        self.assertIsNotNone(event.published_at)

    def test_place_admin_changelist_uses_compact_search_panel(self):
        response = self.client.get(reverse("admin:catalog_place_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "km-search-section")
        self.assertContains(response, 'class="km-search-form"', html=False)
        self.assertContains(response, "Название AZ/RU/EN, адрес, телефон, владелец")
        self.assertContains(response, 'aria-label="Поиск"', html=False)
        self.assertContains(response, 'id="km-toggle-filters-btn"', html=False)
        self.assertContains(response, "Фильтры")
        self.assertContains(response, "Категория")
        self.assertContains(response, "Регион / район")
        self.assertContains(response, "Вкладки — единственный фильтр по статусу")
        self.assertNotContains(response, 'id="toolbar"', html=False)

    def test_place_admin_changelist_searches_by_azerbaijani_name(self):
        Place.objects.create(
            name="English fallback",
            name_az="Balaca Rəssamlar Studiyası",
            name_ru="Студия маленьких художников",
            category="ART",
            is_active=True,
        )

        response = self.client.get(reverse("admin:catalog_place_changelist"), data={"q": "Rəssamlar"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Студия маленьких художников")
        self.assertNotContains(response, "Кружок для модерации")

    def test_place_admin_changelist_shows_status_tabs_and_counts(self):
        Place.objects.create(
            name="Pending place",
            name_ru="На модерации",
            category="EDU",
            status=Place.STATUS_PENDING,
            is_active=False,
        )
        Place.objects.create(
            name="No coordinates place",
            name_ru="Без координат",
            category="ART",
            is_active=True,
        )

        response = self.client.get(reverse("admin:catalog_place_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Постоянные места")
        self.assertContains(response, "km-status-tabs")
        self.assertContains(response, "km-status-tab__count")
        self.assertContains(response, "Все")
        self.assertContains(response, "Опубликовано")
        self.assertContains(response, "Черновики")
        self.assertContains(response, "На модерации")
        self.assertContains(response, "Без координат")

    def test_place_admin_change_form_shows_coordinate_refresh_button(self):
        response = self.client.get(reverse("admin:catalog_place_change", args=[self.place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Сохранить и рассчитать координаты")
        self.assertContains(response, "_refresh_coordinates_from_address")

    def test_place_admin_change_form_shows_all_saved_phone_numbers(self):
        self.place.phone1 = "+994501112233"
        self.place.phone2 = "+994551112233"
        self.place.phone3 = "+994701112233"
        self.place.save(update_fields=["phone1", "phone2", "phone3"])

        response = self.client.get(reverse("admin:catalog_place_change", args=[self.place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="phone1"', html=False)
        self.assertContains(response, 'name="phone2"', html=False)
        self.assertContains(response, 'name="phone3"', html=False)
        self.assertContains(response, 'value="+994 50 111 22 33"', html=False)
        self.assertContains(response, 'value="+994 55 111 22 33"', html=False)
        self.assertContains(response, 'value="+994 70 111 22 33"', html=False)
        self.assertContains(response, "Добавить номер")
        self.assertContains(response, 'data-km-phone-remove', count=2, html=False)

    def test_place_admin_can_add_change_and_delete_phone_numbers(self):
        self.place.lat, self.place.lng = 40.4093, 49.8671
        self.place.save(update_fields=["lat", "lng"])
        self.place.phone1 = "+994501112233"
        self.place.phone2 = "+994551112233"
        self.place.phone3 = ""
        self.place.save(update_fields=["phone1", "phone2", "phone3"])

        response = self.client.post(
            reverse("admin:catalog_place_change", args=[self.place.id]),
            data=self._admin_place_change_payload(
                phone1="+994 50 999 88 77",
                phone2="",
                phone3="070 333 22 11",
                _save_draft="1",
            ),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        if response.context and response.context.get("adminform"):
            self.assertFalse(response.context["adminform"].form.errors, response.context["adminform"].form.errors)
        self.place.refresh_from_db()
        from catalog.models import VolunteerPlaceRevision
        from catalog.services import publication
        revision = VolunteerPlaceRevision.objects.get(place=self.place)
        self.assertEqual(revision.status, 'draft')
        self.assertEqual(self.place.phone1, '+994501112233')
        self.assertEqual(revision.payload['phone1'], '+994509998877')
        self.assertEqual(revision.payload['phone2'], '')
        self.assertEqual(revision.payload['phone3'], '+994703332211')
        revision = publication.propose(actor=self.superuser, target_type='place', target_id=self.place.pk,
            patch=revision.payload, schema_version=1, expected_version=self.place.content_version,
            revision_version=revision.version, submit=True)
        publication.review(actor=self.superuser, revision_id=revision.pk, version=revision.version, approve=True)
        self.place.refresh_from_db()
        self.assertEqual(self.place.phone1, "+994509998877")
        self.assertEqual(self.place.phone2, "")
        self.assertEqual(self.place.phone3, "+994703332211")

    def test_place_admin_change_form_shows_public_site_link_for_published_place(self):
        public_place = create_quality_place(name="Published admin preview", name_az="Published Admin Preview", name_ru="Published Admin Preview")
        response = self.client.get(reverse("admin:catalog_place_change", args=[public_place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Открыть карточку на сайте")
        self.assertContains(response, 'href="http://testserver/ru/place/published-admin-preview/"', html=False)

    def test_place_admin_change_form_uses_readonly_service_dates_instead_of_raw_datetime_widgets(self):
        response = self.client.get(reverse("admin:catalog_place_change", args=[self.place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Проверено модератором")
        self.assertContains(response, "Дата публикации")
        self.assertNotContains(response, "Информация проверена")
        self.assertNotContains(response, 'name="last_verified_at_0"', html=False)
        self.assertNotContains(response, 'name="last_verified_at_1"', html=False)
        self.assertNotContains(response, 'name="published_at_0"', html=False)
        self.assertNotContains(response, 'name="published_at_1"', html=False)

    def test_place_publish_timestamp_is_preserved_after_unpublish_and_draft_save(self):
        initial_published_at = timezone.now() - timedelta(days=2)
        self.place.published_at = initial_published_at
        self.place.status = Place.STATUS_PUBLISHED
        self.place.is_active = True
        self.place.save(update_fields=["published_at", "status", "is_active", "updated_at"])

        unpublish_response = self.client.post(
            reverse("admin:catalog_place_change", args=[self.place.id]),
            data={**self._admin_place_change_payload(), "_unpublish_place": "1"},
            follow=True,
        )
        self.assertEqual(unpublish_response.status_code, 200)

        self.place.refresh_from_db()
        self.assertEqual(self.place.published_at, initial_published_at)

        draft_response = self.client.post(
            reverse("admin:catalog_place_change", args=[self.place.id]),
            data={**self._admin_place_change_payload(), "_save_draft": "1"},
            follow=True,
        )
        self.assertEqual(draft_response.status_code, 200)

        self.place.refresh_from_db()
        self.assertEqual(self.place.published_at, initial_published_at)

    def test_place_first_verification_timestamp_is_preserved(self):
        first_verified_at = timezone.now() - timedelta(days=1)
        self.place.is_verified = True
        self.place.last_verified_at = first_verified_at
        self.place.save(update_fields=["is_verified", "last_verified_at", "updated_at"])

        response = self.client.post(
            reverse("admin:catalog_place_change", args=[self.place.id]),
            data={**self._admin_place_change_payload(), "is_verified": "on", "_save": "1"},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.place.refresh_from_db()
        self.assertEqual(self.place.last_verified_at, first_verified_at)

    def test_place_admin_change_form_hides_public_site_button_for_unpublished_place(self):
        draft_place = Place.objects.create(
            name="Draft admin preview",
            name_ru="Черновик для админки",
            category="ART",
            is_active=False,
            status=Place.STATUS_DRAFT,
        )

        response = self.client.get(reverse("admin:catalog_place_change", args=[draft_place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Открыть карточку на сайте")

    def test_published_place_with_test_content_is_clearly_hidden_from_public_catalog(self):
        hidden_place = create_quality_place(
            name="Test place",
            name_ru="Тестовое место",
            phone1="+994501234567",
            lat=40.3754,
            lng=49.8327,
        )

        response = self.client.get(reverse("admin:catalog_place_change", args=[hidden_place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Скрыто с сайта")
        self.assertNotContains(response, "Открыть карточку на сайте")

    def test_admin_visibility_badge_matches_public_catalog_queryset(self):
        public_place = create_quality_place(name="Badge visible place")
        hidden_place = create_quality_place(name="test badge hidden place")

        for place in (public_place, hidden_place):
            with self.subTest(place=place.pk):
                response = self.client.get(reverse("admin:catalog_place_change", args=[place.pk]))
                visibility = response.context["km_place_form_summary"]["visibility"]
                in_catalog = public_place_queryset(Place.objects.filter(pk=place.pk)).exists()

                self.assertEqual(visibility["is_public"], in_catalog)
                self.assertEqual(visibility["label"], "Опубликовано" if in_catalog else "Скрыто с сайта")

    def test_place_admin_change_form_uses_step_layout(self):
        response = self.client.get(f"{reverse('admin:catalog_place_add')}?type=permanent")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "admin/css/pages/kidsmap_place_form.css")
        self.assertContains(response, "km-pf__shell")
        self.assertContains(response, 'class="km-pf__layout"', html=False)
        self.assertContains(response, 'class="km-pf__main"', html=False)
        self.assertContains(response, "km-pf-navitem")
        self.assertContains(response, 'class="km-pf__side"', html=False)
        self.assertContains(response, 'class="km-pf__stickybar"', html=False)
        for section_id in ("basics", "pricing", "location", "media", "verification"):
            self.assertContains(response, f'id="{section_id}"', html=False)
        self.assertContains(response, "data-place-accordion-collapse-all")
        self.assertContains(response, "data-place-accordion-expand-all")
        self.assertContains(response, "data-place-section-toggle")
        self.assertContains(response, "data-place-accordion-key")
        self.assertContains(response, "Фото")
        self.assertContains(response, "Главное фото")
        self.assertContains(response, "Дополнительные фотографии")
        self.assertContains(response, "data-gallery-root")
        self.assertContains(response, "Готовность")
        self.assertContains(response, "Черновик")
        self.assertContains(response, "Название, описание и рубрика карточки.")
        self.assertContains(response, "Возраст и цены")
        self.assertEqual([section['id'] for section in response.context['km_place_form_sections']], ['basics','location','pricing','media'])
        self.assertContains(response, 'data-tariff-input=""', html=False)
        self.assertNotContains(response, "URL-слаг")
        self.assertNotContains(response, "Временное мероприятие")
        self.assertContains(response, "km-place-progress-config")
        self.assertContains(response, "data-progress-pct")
        self.assertContains(response, "data-rejected-status")
        self.assertContains(response, "Импорт из JSON")
        self.assertContains(response, "data-place-json-import-open")
        self.assertContains(response, "data-place-json-prompt-copy")
        self.assertContains(response, "Промты для ChatGPT")
        self.assertContains(response, 'data-place-json-prompt-mode', count=3)
        self.assertContains(response, "data-place-json-search-category")
        self.assertContains(response, "data-place-json-search-subcategory")
        self.assertContains(response, "data-place-json-prompt-input")
        self.assertContains(response, "JSON и примечание")
        self.assertContains(response, "admin/js/kidsmap_place_json_import.js")

    def test_place_admin_schedule_error_identifies_day_and_reason(self):
        invalid_schedule = json.dumps(
            [
                {
                    "weekday": "mon",
                    "is_closed": False,
                    "is_24_hours": False,
                    "intervals": [{"start": "18:00", "end": "09:00"}],
                },
                *[
                    {"weekday": weekday, "is_closed": True, "is_24_hours": False, "intervals": []}
                    for weekday in ("tue", "wed", "thu", "fri", "sat", "sun")
                ],
            ]
        )
        payload = self._admin_place_change_payload(structured_schedule=invalid_schedule)
        payload["_save_draft"] = "1"

        response = self.client.post(
            reverse("admin:catalog_place_change", args=[self.place.id]),
            payload,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Изменения не сохранены")
        self.assertContains(response, "Расписание: Понедельник")
        self.assertContains(response, "Интервал не может переходить через полночь")
        self.assertContains(response, "Исправить")
        self.assertContains(response, 'href="#admin-place-schedule-row-mon"', html=False)
        self.assertContains(response, 'id="admin-place-schedule-row-mon"', html=False)
        self.assertContains(response, "km-schedule-editor__row has-errors", html=False)

    @override("ru")
    def test_manual_weekly_schedule_publishes_without_website_or_links(self):
        self.place = create_ready_place(
            status=Place.STATUS_DRAFT, is_active=False,
            with_schedule_days=False, schedule="", website="", public_links=[],
        )
        hours = [
            {"weekday": day, "is_closed": False, "is_24_hours": False,
             "intervals": [{"start": start, "end": end}]}
            for day, start, end in (
                ("mon", "11:15", "17:45"),
                ("sat", "10:30", "14:30"),
            )
        ]
        hours.extend(
            {"weekday": day, "is_closed": True, "is_24_hours": False, "intervals": []}
            for day in ("tue", "wed", "thu", "fri", "sun")
        )
        url = reverse("admin:catalog_place_change", args=[self.place.pk])
        draft = self.client.post(url, self._admin_place_change_payload(
            _save_draft="1", website="", public_links="[]",
            structured_schedule=json.dumps(hours),
        ))
        self.assertEqual(draft.status_code, 302)
        self.place.refresh_from_db()
        self.assertEqual(self.place.status, Place.STATUS_DRAFT)
        self.assertContains(self.client.get(url), 'value="11:15"')
        self.assertContains(self.client.get(url), 'value="14:30"')
        published = self.client.post(url, self._admin_place_change_payload(
            _publish_place="1", website="", public_links="[]",
            pricing_plans=json.dumps(self.place.pricing_plans),
            structured_schedule=json.dumps(hours),
        ))
        if published.context and published.context.get("adminform"):
            self.assertFalse(published.context["adminform"].form.errors, published.context["adminform"].form.errors)
        self.assertEqual(published.status_code, 302)
        self.place.refresh_from_db()
        self.assertEqual(self.place.status, Place.STATUS_PUBLISHED)
        self.assertFalse(self.place.website)
        self.assertEqual(self.place.public_links, [])
        page = self.client.get(self.place.get_absolute_url())
        self.assertContains(page, "Понедельник")
        self.assertContains(page, "11:15–17:45")
        self.assertContains(page, "Суббота")
        self.assertContains(page, "10:30–14:30")

    def test_place_admin_saves_valid_structured_schedule(self):
        valid_schedule = json.dumps(
            [
                {
                    "weekday": "mon",
                    "is_closed": False,
                    "is_24_hours": False,
                    "intervals": [{"start": "09:00", "end": "18:00"}],
                },
                *[
                    {"weekday": weekday, "is_closed": True, "is_24_hours": False, "intervals": []}
                    for weekday in ("tue", "wed", "thu", "fri", "sat", "sun")
                ],
            ]
        )
        payload = self._admin_place_change_payload(structured_schedule=valid_schedule)
        payload["_save_draft"] = "1"

        response = self.client.post(
            reverse("admin:catalog_place_change", args=[self.place.id]),
            payload,
        )

        self.assertEqual(response.status_code, 302)
        monday = PlaceScheduleDay.objects.get(place=self.place, weekday="mon")
        self.assertFalse(monday.is_closed)
        interval = monday.intervals.get()
        self.assertEqual(interval.start_time.strftime("%H:%M"), "09:00")
        self.assertEqual(interval.end_time.strftime("%H:%M"), "18:00")

    def test_place_admin_add_form_hides_change_only_inlines_and_collapses_system_fields(self):
        response = self.client.get(f'{reverse("admin:catalog_place_add")}?type=permanent')

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="reviews"', html=False)
        self.assertNotContains(response, 'id="audit"', html=False)
        self.assertNotContains(response, 'name="reviews-TOTAL_FORMS"', html=False)
        self.assertNotContains(response, 'name="change_audits-TOTAL_FORMS"', html=False)
        self.assertContains(response, "Главное фото")
        self.assertContains(response, "Дополнительные фотографии")
        self.assertContains(response, "data-gallery-root")
        self.assertContains(response, 'name="gallery-TOTAL_FORMS"', html=False)
        self.assertContains(response, "Служебное")
        self.assertContains(response, "Создание новой карточки")

    def test_new_place_service_summary_shows_draft_before_first_save(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ru"
        response = self.client.get(reverse("admin:catalog_place_add"), {"type": "permanent"})
        self.assertEqual(response.status_code, 200)
        form = response.context["adminform"].form
        self.assertEqual(form["status"].value(), Place.STATUS_DRAFT)
        self.assertFalse(form["is_active"].value())
        self.assertEqual(response.context["km_place_form_summary"]["visibility"]["label"], "Черновик")
        self.assertContains(response, '<span class="km-pf-side__more-value">Черновик</span>', html=True)

    def test_saved_place_service_summary_keeps_moderation_status_when_hidden(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ru"
        Place.objects.filter(pk=self.place.pk).update(status=Place.STATUS_PUBLISHED, is_active=False)
        response = self.client.get(reverse("admin:catalog_place_change", args=[self.place.pk]))
        self.assertContains(response, '<span class="km-pf-side__more-value">Опубликовано</span>', html=True)

    def test_place_admin_can_save_place_as_draft_and_continue_later(self):
        before = (self.place.status, self.place.is_active, self.place.published_at)
        payload = self._admin_place_change_payload(name_az='Candidate draft name')
        payload["_save_draft"] = "1"

        response = self.client.post(
            reverse("admin:catalog_place_change", args=[self.place.id]),
            data=payload,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("admin:catalog_place_change", args=[self.place.id]))
        self.place.refresh_from_db()
        self.assertEqual((self.place.status, self.place.is_active, self.place.published_at), before)
        from catalog.models import VolunteerPlaceRevision
        revision = VolunteerPlaceRevision.objects.get(place=self.place)
        self.assertEqual(revision.status, 'draft')
        self.assertEqual(revision.payload['name_az'], 'Candidate draft name')
        continued = self.client.get(response['Location'])
        self.assertEqual(continued.status_code, 200)
        self.assertEqual(continued.context['adminform'].form['name_az'].value(), 'Candidate draft name')

    def test_place_admin_saves_pricing_plans_from_change_form(self):
        self.place.lat, self.place.lng = 40.4093, 49.8671
        self.place.save(update_fields=["lat", "lng"])
        pricing_plans = [
            {
                "lesson_format": "group",
                "payment_type": "per_month",
                "sessions_per_month": 12,
                "price": "120",
                "currency": "AZN",
                "title_az": "Aylıq abonement",
                "is_active": True,
            },
            {
                "lesson_format": "individual",
                "payment_type": "per_lesson",
                "price": "40",
                "currency": "AZN",
                "is_active": True,
            },
        ]
        payload = self._admin_place_change_payload(
            pricing_plans=json.dumps(pricing_plans),
            _save_draft="1",
        )

        response = self.client.post(
            reverse("admin:catalog_place_change", args=[self.place.id]),
            data=payload,
        )

        self.assertEqual(response.status_code, 302)
        self.place.refresh_from_db()
        from catalog.models import VolunteerPlaceRevision
        from catalog.services import publication
        revision = VolunteerPlaceRevision.objects.get(place=self.place)
        self.assertEqual(revision.status, 'draft')
        self.assertEqual(len(revision.payload['pricing_plans']), 2)
        self.assertEqual(self.place.pricing_plans, [])
        revision = publication.propose(actor=self.superuser, target_type='place', target_id=self.place.pk,
            patch=revision.payload, schema_version=1, expected_version=self.place.content_version,
            revision_version=revision.version, submit=True)
        publication.review(actor=self.superuser, revision_id=revision.pk, version=revision.version, approve=True)
        self.place.refresh_from_db()
        self.assertEqual(len(self.place.pricing_plans), 2)
        self.assertEqual(self.place.pricing_plans[0]["price"], "120.00")
        self.assertEqual(self.place.pricing_plans[1]["price"], "40.00")
        self.assertEqual(self.place.price_from, 40)
        self.assertEqual(self.place.price_to, 120)

    def test_place_admin_saves_gallery_photo_with_draft(self):
        self.place.lat, self.place.lng = 40.4093, 49.8671
        self.place.save(update_fields=["lat", "lng"])
        payload = self._admin_place_change_payload(
            **{
                "gallery-TOTAL_FORMS": "1",
                "gallery-0-order": "1",
                "_save_draft": "1",
            }
        )
        photo = SimpleUploadedFile(
            "gallery.gif",
            (
                b"GIF87a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00"
                b"\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00"
                b"\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
            ),
            content_type="image/gif",
        )

        response = self.client.post(
            reverse("admin:catalog_place_change", args=[self.place.id]),
            data={**payload, "gallery-0-image": photo},
        )

        self.assertEqual(response.status_code, 302)
        from catalog.models import VolunteerPlaceRevision
        from catalog.services import publication
        revision = VolunteerPlaceRevision.objects.get(place=self.place)
        self.assertEqual(revision.status, 'draft')
        self.assertFalse(PlacePhoto.objects.filter(place=self.place).exists())
        self.assertEqual(len(revision.payload['gallery']), 1)
        self.assertEqual(revision.payload['gallery'][0]['order'], 1)
        revision = publication.propose(actor=self.superuser, target_type='place', target_id=self.place.pk,
            patch=revision.payload, schema_version=1, expected_version=self.place.content_version,
            revision_version=revision.version, submit=True)
        publication.review(actor=self.superuser, revision_id=revision.pk, version=revision.version, approve=True)
        saved_photo = PlacePhoto.objects.get(place=self.place)
        self.assertEqual(saved_photo.order, 1)
        self.assertTrue(saved_photo.image.name.startswith("places/gallery/gallery"))
        self.assertTrue(saved_photo.image.name.endswith(".gif"))

    def test_new_place_draft_reopens_with_baku_before_selecting_a_district(self):
        from catalog.services.place_readiness import evaluate_saved_place_readiness

        fields = {
            "name_az": "Balaca şəhər",
            "description_az": "Uşaqlar üçün oyun mərkəzi.",
            "category": self.place.category_id,
            "region": "baku",
            "district": "",
        }
        inlines = {f"{prefix}-{key}_FORMS": "0" for prefix in ("gallery", "reviews", "change_audits")
                   for key in ("TOTAL", "INITIAL")}
        response = self.client.post(
            f"{reverse('admin:catalog_place_add')}?type=permanent",
            data={**fields, **inlines, "_save_draft": "1", "pricing_plans": "[]"},
        )
        self.assertEqual(response.status_code, 302, response.context and response.context["errors"])
        draft = Place.objects.get(status=Place.STATUS_DRAFT)
        self.assertFalse(draft.is_active)
        self.assertRedirects(response, reverse("admin:catalog_place_change", args=[draft.pk]),
                             fetch_redirect_response=False)
        reopened = self.client.get(response["Location"]).context["adminform"].form
        for name, value in fields.items():
            with self.subTest(field=name):
                self.assertEqual(reopened[name].value(), value)
        readiness = evaluate_saved_place_readiness(draft)
        self.assertIn("region", [issue.code for issue in readiness.issues])

    def test_place_admin_can_save_an_empty_new_place_as_draft(self):
        response = self.client.post(
            f"{reverse('admin:catalog_place_add')}?type=permanent",
            data={
                "_save_draft": "1",
                "pricing_plans": "[]",
                "gallery-TOTAL_FORMS": "0",
                "gallery-INITIAL_FORMS": "0",
                "gallery-MIN_NUM_FORMS": "0",
                "gallery-MAX_NUM_FORMS": "1000",
                "reviews-TOTAL_FORMS": "0",
                "reviews-INITIAL_FORMS": "0",
                "reviews-MIN_NUM_FORMS": "0",
                "reviews-MAX_NUM_FORMS": "1000",
                "change_audits-TOTAL_FORMS": "0",
                "change_audits-INITIAL_FORMS": "0",
                "change_audits-MIN_NUM_FORMS": "0",
                "change_audits-MAX_NUM_FORMS": "1000",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            list(Place.objects.filter(status=Place.STATUS_DRAFT).values_list("name", flat=True)),
            ["Черновик без названия"],
        )
        draft = Place.objects.get(name="Черновик без названия")
        self.assertEqual(draft.name, "Черновик без названия")
        self.assertEqual(draft.status, Place.STATUS_DRAFT)
        self.assertFalse(draft.is_active)
        self.assertIsNotNone(draft.category_id)

    def test_place_admin_change_form_shows_visibility_controls(self):
        public_place = create_ready_place(name="Published visibility controls place")

        response = self.client.get(reverse("admin:catalog_place_change", args=[public_place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Публикация")
        self.assertContains(response, "Показывать на сайте")
        self.assertContains(response, "Снять с публикации")

    def test_place_admin_can_unpublish_place_from_change_form(self):
        payload = self._admin_place_change_payload()
        payload["_unpublish_place"] = "1"

        response = self.client.post(
            reverse("admin:catalog_place_change", args=[self.place.id]),
            data=payload,
        )

        self.assertEqual(response.status_code, 302)
        self.place.refresh_from_db()
        self.assertFalse(self.place.is_active)
        self.assertEqual(self.place.status, Place.STATUS_DRAFT)

    def test_place_admin_can_toggle_publication_from_changelist(self):
        published_place = create_quality_place(
            name="Toggle publication place",
            name_ru="Место для переключения публикации",
            status=Place.STATUS_PUBLISHED,
            is_active=True,
        )
        response = self.client.post(
            reverse("admin:catalog_place_toggle_publication", args=[published_place.id]),
            HTTP_REFERER=reverse("admin:catalog_place_changelist"),
        )

        self.assertEqual(response.status_code, 302)
        published_place.refresh_from_db()
        self.assertFalse(published_place.is_active)
        self.assertEqual(published_place.status, Place.STATUS_DRAFT)

    def test_place_admin_can_publish_ready_place_from_change_form(self):
        ready_place = create_ready_place(
            name="Ready Admin Place",
            name_ru="Готовое место",
            status=Place.STATUS_DRAFT,
            is_active=False,
            published_at=None,
        )
        self.place = ready_place  # Sign the form for the record actually being posted.
        payload = self._admin_place_change_payload(
            name=ready_place.name,
            name_ru=ready_place.name_ru,
            name_az=ready_place.name_az,
            name_en=ready_place.name_en,
            description_ru=ready_place.description_ru,
            description_az=ready_place.description_az,
            description_en=ready_place.description_en,
            category=ready_place.category_id or "",
            subcategory=ready_place.subcategory_id or "",
            is_temporary="on" if ready_place.is_temporary else "",
            is_active="on" if ready_place.is_active else "",
            is_verified="on" if ready_place.is_verified else "",
            status=ready_place.status,
            rejection_reason=ready_place.rejection_reason,
            owner=str(ready_place.owner_id or ""),
            likes_count=str(ready_place.likes_count or 0),
            age_from="" if ready_place.age_from is None else str(ready_place.age_from),
            age_to="" if ready_place.age_to is None else str(ready_place.age_to),
            price_from="" if ready_place.price_from is None else str(ready_place.price_from),
            price_to="" if ready_place.price_to is None else str(ready_place.price_to),
            price_per_lesson="" if ready_place.price_per_lesson is None else str(ready_place.price_per_lesson),
            price_per_month="" if ready_place.price_per_month is None else str(ready_place.price_per_month),
            price_per_8_lessons="" if ready_place.price_per_8_lessons is None else str(ready_place.price_per_8_lessons),
            lesson_duration_minutes="" if ready_place.lesson_duration_minutes is None else str(ready_place.lesson_duration_minutes),
            district=ready_place.district,
            metro=ready_place.metro,
            address=ready_place.address,
            lat="" if ready_place.lat is None else str(ready_place.lat),
            lng="" if ready_place.lng is None else str(ready_place.lng),
            phone1=ready_place.phone1,
            instagram=ready_place.instagram,
            website=ready_place.website,
            schedule=ready_place.schedule,
            extra_conditions=ready_place.extra_conditions,
            additional_info=ready_place.additional_info,
        )
        payload["_publish_place"] = "1"

        payload['pricing_plans'] = json.dumps(ready_place.pricing_plans)
        response = self.client.post(reverse('admin:catalog_place_change', args=[ready_place.pk]), payload)

        if response.context and response.context.get('adminform'):
            self.assertFalse(response.context['adminform'].form.errors, response.context['adminform'].form.errors)
        self.assertEqual(response.status_code, 302)
        ready_place.refresh_from_db()
        self.assertTrue(ready_place.is_active, [str(m) for m in response.wsgi_request._messages])
        self.assertEqual(ready_place.status, Place.STATUS_PUBLISHED)
        self.assertIsNotNone(ready_place.published_at)

    def test_place_quality_labels_cover_every_code_without_exposing_codes(self):
        codes = tuple(PLACE_QUALITY_ERROR_LABELS)

        labels = place_quality_error_labels(codes)

        self.assertEqual(len(labels), len(codes))
        self.assertTrue(all(label.strip() for label in labels))
        self.assertTrue(all(code not in labels for code in codes))
        self.assertNotEqual(place_quality_error_labels(("unknown_internal_code",))[0], "unknown_internal_code")

    def test_failed_publish_keeps_published_card_active_and_shows_all_issues(self):
        self.place = create_ready_place(name='Approved card', name_ru='Одобренная карточка')
        before = (self.place.name_az, self.place.description_az, self.place.content_version)
        payload = self._admin_place_change_payload(_publish_place='1', lat='91', lng='200')
        response = self.client.post(reverse('admin:catalog_place_change', args=[self.place.pk]), payload)
        self.assertEqual(response.status_code, 200)
        form = response.context['adminform'].form
        self.assertIn('lat', form.errors)
        self.assertIn('lng', form.errors)
        for field in ('lat', 'lng'):
            for error in form.errors[field]:
                self.assertContains(response, escape(error))
        self.place.refresh_from_db()
        self.assertEqual(self.place.status, 'published'); self.assertTrue(self.place.is_active)
        self.assertEqual((self.place.name_az,self.place.description_az,self.place.content_version), before)
        from catalog.models import VolunteerPlaceRevision
        self.assertFalse(VolunteerPlaceRevision.objects.filter(place=self.place).exists())

    def test_place_admin_change_form_keeps_gallery_reviews_and_audit_sections(self):
        response = self.client.get(reverse("admin:catalog_place_change", args=[self.place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Дополнительные фотографии")
        self.assertContains(response, "Отзывы по кружкам")
        self.assertContains(response, "История изменений карточек")

    def test_place_admin_review_inline_hides_anonymous_and_shows_readable_author(self):
        PlaceReview.objects.create(
            place=self.place,
            user=self.owner_user,
            author_name="Leyla",
            rating=5,
            text="Подробный отзыв для проверки компактного inline-блока в админке.",
            is_anonymous=True,
        )

        response = self.client.get(reverse("admin:catalog_place_change", args=[self.place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Leyla")
        self.assertContains(response, "@owner_adminux")
        self.assertContains(response, "owner-adminux@example.com")
        self.assertContains(response, "column-review_author_display")
        self.assertNotContains(response, "Анонимно")

    def test_event_admin_change_form_uses_step_layout(self):
        response = self.client.get(reverse("admin:catalog_event_add"))

        self.assertEqual(response.status_code, 200)
        for section in ('id="event-basics"', 'id="event-schedule"', 'id="event-media"'):
            self.assertContains(response, section)
        self.assertContains(response, "Новое мероприятие")
        self.assertContains(response, 'name="_continue"')
        self.assertContains(response, 'name="_save"')
        self.assertContains(response, 'name="_publish_event"')
        self.assertNotContains(response, "km-place-form-steps")
        self.assertContains(response, "data-km-admin-form")

    def test_event_admin_can_save_draft_and_continue_later(self):
        event = Event.objects.create(
            name="Draft Admin Event",
            name_az="Draft Admin Event",
            category="EDU",
            description_az="Описание",
            start_datetime=timezone.now() + timedelta(days=3),
            end_datetime=timezone.now() + timedelta(days=3, hours=1),
            status=Event.STATUS_PENDING,
            published_at=timezone.now(),
        )
        payload = self._admin_event_change_payload(event)
        payload["_save_draft"] = "1"

        response = self.client.post(
            reverse("admin:catalog_event_change", args=[event.id]),
            data=payload,
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("admin:catalog_event_change", args=[event.id]))
        event.refresh_from_db()
        self.assertEqual(event.status, Event.STATUS_DRAFT)
        self.assertIsNone(event.published_at)

    def test_event_admin_can_publish_from_change_form(self):
        event = create_reviewable_event(self.superuser,
            name="Publish Admin Event",
            description_az="Описание для публикации",
            start_datetime=timezone.now() + timedelta(days=5),
            end_datetime=timezone.now() + timedelta(days=5, hours=2),
        )
        event.phone = '+994501234567'
        event.photo = 'events/admin-publication-fixture.jpg'
        event.save(update_fields=['phone', 'photo'])
        payload = self._admin_event_change_payload(event)
        payload["_publish_event"] = "1"

        response = self.client.post(
            reverse("admin:catalog_event_change", args=[event.id]),
            data=payload,
        )

        if response.context and response.context.get('adminform'):
            self.assertFalse(response.context['adminform'].form.errors, response.context['adminform'].form.errors)
        self.assertEqual(response.status_code, 302)
        event.refresh_from_db()
        self.assertEqual(event.status, Event.STATUS_PUBLISHED)
        self.assertIsNotNone(event.published_at)

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    @patch("catalog.repositories.geocoding_repositories.GoogleMapsGeocodingRepository.geocode")
    def test_place_admin_can_refresh_coordinates_from_address(self, geocode_mock):
        from catalog.models import VolunteerPlaceRevision

        self.place.address = "ул. Низами, 15"
        self.place.district = "Ясамал"
        self.place.metro = "Ичеришехер"
        self.place.save(update_fields=["address", "district", "metro", "updated_at"])
        geocode_mock.return_value = GeocodingPoint(lat=40.401234, lng=49.812345, formatted_address="Baku")
        payload = self._admin_place_change_payload(
            address="ул. Низами, 15",
            district="Ясамал",
            metro="Ичеришехер",
        )
        payload["_refresh_coordinates_from_address"] = "1"

        response = self.client.post(
            reverse("admin:catalog_place_change", args=[self.place.id]),
            data=payload,
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["adminform"].form.errors, response.context["adminform"].form.errors)
        self.place.refresh_from_db()
        self.assertEqual((self.place.lat, self.place.lng), (None, None))
        revision = VolunteerPlaceRevision.objects.get(place=self.place)
        self.assertEqual((revision.payload["lat"], revision.payload["lng"]), (40.401234, 49.812345))
        self.assertContains(response, "Изменения сохранены. Координаты обновлены: 40.401234, 49.812345.")
        geocode_mock.assert_called_once()
        self.assertIn("ул. Низами, 15", geocode_mock.call_args.kwargs["query"])
        self.assertFalse(
            PlaceChangeAudit.objects.filter(
                place=self.place,
                changed_by=self.superuser,
                source=PlaceChangeAudit.SOURCE_SYSTEM,
                field_name="lat",
            ).exists()
        )

    def test_place_admin_delete_view_confirms_move_to_deleted(self):
        delete_url = reverse("admin:catalog_place_delete", args=[self.place.id])

        response = self.client.get(delete_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "будет перемещен в раздел удаленных")
        self.assertContains(response, "Переместить в удаленные")

    def test_place_admin_single_delete_moves_place_to_deleted(self):
        delete_url = reverse("admin:catalog_place_delete", args=[self.place.id])

        response = self.client.post(delete_url, data={"post": "yes"}, follow=True)

        self.assertEqual(response.status_code, 200)
        self.place.refresh_from_db()
        self.assertTrue(Place.objects.filter(pk=self.place.pk).exists())
        self.assertIsNotNone(self.place.deleted_at)
        self.assertFalse(self.place.is_active)
        self.assertEqual(self.place.deleted_by, self.superuser)
        self.assertContains(response, "перемещена в удалённые")
        public_response = self.client.get(self.place.get_absolute_url(), follow=True)
        self.assertEqual(public_response.status_code, 404)

    def test_place_admin_restore_view_confirms_and_restores_place(self):
        self.place.soft_delete(deleted_by=self.superuser)
        restore_url = reverse("admin:catalog_place_restore", args=[self.place.id])
        self.assertEqual(restore_url, f"/admin/catalog/place/{self.place.id}/restore/")

        response = self.client.get(restore_url)

        self.assertEqual(response.status_code, 200, response.get("Location"))
        self.assertContains(response, "будет восстановлена из раздела удалённых")
        self.assertContains(response, "Восстановить карточку")

        post_response = self.client.post(restore_url, follow=True)

        self.assertEqual(post_response.status_code, 200)
        self.place.refresh_from_db()
        self.assertIsNone(self.place.deleted_at)
        self.assertFalse(self.place.is_active)
        self.assertContains(post_response, "восстановлена из удалённых и оставлена неактивной")

    def test_place_admin_bulk_move_to_deleted_and_restore(self):
        confirm_response = self.client.post(
            reverse("admin:catalog_place_changelist"),
            data={
                "action": "move_selected_to_deleted",
                "_selected_action": [str(self.place.id)],
                "index": 0,
            },
        )

        self.assertEqual(confirm_response.status_code, 200)
        self.assertContains(confirm_response, "будут перемещены в раздел удаленных")

        response = self.client.post(
            reverse("admin:catalog_place_changelist"),
            data={
                "action": "move_selected_to_deleted",
                "_selected_action": [str(self.place.id)],
                "post": "yes",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.place.refresh_from_db()
        self.assertIsNotNone(self.place.deleted_at)
        self.assertContains(response, "В удалённые перемещена 1 карточка")

        deleted_list_response = self.client.get(
            reverse("admin:catalog_place_changelist"),
            data={"deleted_state": "deleted"},
        )
        self.assertContains(deleted_list_response, "Кружок для модерации")
        self.assertContains(deleted_list_response, "В удаленных")

        restore_response = self.client.post(
            reverse("admin:catalog_place_changelist"),
            data={
                "action": "restore_selected",
                "_selected_action": [str(self.place.id)],
                "index": 0,
            },
            follow=True,
        )

        self.assertEqual(restore_response.status_code, 200)
        self.place.refresh_from_db()
        self.assertIsNone(self.place.deleted_at)
        self.assertFalse(self.place.is_active)
        self.assertContains(restore_response, "Из удалённых восстановлена 1 карточка")

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    @patch("catalog.repositories.geocoding_repositories.GoogleMapsGeocodingRepository.geocode")
    def test_place_admin_bulk_action_regeocodes_selected_places(self, geocode_mock):
        geocode_mock.return_value = GeocodingPoint(lat=40.409264, lng=49.867092, formatted_address="Baku")
        self.place.address = "Проспект 10"
        self.place.district = "Ясамал"
        self.place.lat = 40.4093
        self.place.lng = 49.8671
        self.place.save(update_fields=["address", "district", "lat", "lng", "updated_at"])

        response = self.client.post(
            reverse("admin:catalog_place_changelist"),
            data={
                "action": "refresh_coordinates",
                "_selected_action": [str(self.place.id)],
                "index": 0,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.place.refresh_from_db()
        self.assertEqual(self.place.lat, 40.409264)
        self.assertEqual(self.place.lng, 49.867092)
        response_content = response.content.decode("utf-8")
        self.assertTrue(
            "Повторное геокодирование завершено: обновлено 1" in response_content
            or "Təkrar geokodlaşdırma tamamlandı: yeniləndi 1" in response_content
        )
        self.assertTrue(
            PlaceChangeAudit.objects.filter(
                place=self.place,
                changed_by=self.superuser,
                source=PlaceChangeAudit.SOURCE_SYSTEM,
                field_name="lat",
            ).exists()
        )

    def test_place_change_audit_changelist_uses_human_readable_labels_and_filters(self):
        PlaceChangeAudit.objects.create(
            place=self.place,
            changed_by=self.superuser,
            source=PlaceChangeAudit.SOURCE_ADMIN,
            field_name="deleted_at",
            old_value="",
            new_value="2026-04-15 09:00:00",
        )
        PlaceChangeAudit.objects.create(
            place=self.place,
            changed_by=self.owner_user,
            source=PlaceChangeAudit.SOURCE_OWNER_PANEL,
            field_name="phone1",
            old_value="+994 55 111 11 11",
            new_value="+994 55 222 22 22",
        )

        response = self.client.get(reverse("admin:catalog_placechangeaudit_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "История изменений карточек")
        self.assertContains(response, "Карточка перемещена в удалённые")
        self.assertContains(response, "Контакты карточки обновлены")
        self.assertContains(response, "Удаление")
        self.assertContains(response, "Телефон")
        self.assertContains(response, "km-audit-actions")
        self.assertContains(response, "km-audit-action")
        self.assertContains(response, "km-audit-place-link")
        self.assertContains(response, reverse("admin:catalog_place_change", args=[self.place.id]))
        self.assertContains(response, self.place.get_absolute_url())

        filtered_response = self.client.get(
            reverse("admin:catalog_placechangeaudit_changelist"),
            data={"change_kind": "delete"},
        )
        self.assertEqual(filtered_response.status_code, 200)
        self.assertContains(filtered_response, "Карточка перемещена в удалённые")
        self.assertNotContains(filtered_response, "Телефон")

    def test_place_review_admin_changelist_shows_preview_status_filters_and_row_actions(self):
        published_review = PlaceReview.objects.create(
            place=self.place,
            author_name="Мария",
            rating=5,
            text="Очень подробный и полезный отзыв о кружке для проверки админского списка.",
            is_approved=True,
        )
        suspicious_review = PlaceReview.objects.create(
            place=self.place,
            author_name="",
            is_anonymous=True,
            rating=1,
            text="",
            contains_profanity=True,
            status=PlaceReview.STATUS_PENDING,
            is_approved=False,
            dislikes_count=3,
        )

        response = self.client.get(reverse("admin:catalog_placereview_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "km-place-bulk-bar")
        self.assertContains(response, "Модерация отзывов по кружкам")
        self.assertContains(response, "Только оценка без комментария")
        self.assertContains(response, "Есть скрытая лексика")
        self.assertContains(response, "Требуют проверки")
        self.assertContains(response, "Опубликованы")
        self.assertContains(response, "Скрытые")
        self.assertContains(response, 'data-action="approve_selected"', html=False)
        self.assertContains(response, 'data-action="hide_selected"', html=False)
        self.assertContains(response, 'data-action="reject_selected"', html=False)
        self.assertContains(response, 'data-action="delete_selected"', html=False)
        self.assertContains(response, reverse("admin:catalog_placereview_change", args=[published_review.id]))
        self.assertContains(response, reverse("admin:catalog_placereview_approve", args=[suspicious_review.id]))
        self.assertContains(response, reverse("admin:catalog_placereview_hide", args=[published_review.id]))
        self.assertContains(response, reverse("admin:catalog_place_change", args=[self.place.id]))

    def test_place_review_admin_bulk_hide_and_approve_actions(self):
        from catalog.services.review_versions import submit_review
        review = create_pending_review(self.place, 4, 'Helpful review')
        self.assertEqual(decide_typed_review(self.client, review, kind='place', approve=True).status_code, 302)
        review.refresh_from_db(); approved_id = review.current_revision_id
        self.assertEqual(decide_admin_review_bulk(self.client, [review], 'hide_selected').status_code, 302)
        review.refresh_from_db()
        self.assertFalse(review.is_approved)
        self.assertEqual(review.current_revision_id, approved_id)
        self.assertIsNone(review.candidate_revision_id)
        self.assertEqual(self.client.post(reverse('admin:catalog_placereview_restore', args=[review.pk]),
            {'expected_current_revision_id': approved_id, 'expected_visibility': '0'}).status_code, 302)
        review, candidate = submit_review(target=self.place, user=review.user, rating=3, text='New version')
        self.assertEqual(decide_admin_review_bulk(self.client, [review], 'approve_selected').status_code, 302)
        review.refresh_from_db()
        self.assertTrue(review.is_approved)
        self.assertEqual(review.current_revision_id, candidate.pk); self.assertEqual(review.rating, 3)


    def test_place_review_admin_moderation_views_update_visibility(self):
        from catalog.services.review_versions import submit_review
        review = create_pending_review(self.place, 2, 'Needs review')
        url = reverse('typed_review_action', args=['place',review.pk,'approve'])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(decide_typed_review(self.client, review, kind='place', approve=True).status_code, 302)
        review.refresh_from_db(); approved_id = review.current_revision_id
        review, candidate = submit_review(target=self.place, user=review.user, rating=1, text='Rejected update')
        self.assertEqual(decide_typed_review(self.client, review, kind='place', approve=False).status_code, 302)
        review.refresh_from_db(); candidate.refresh_from_db()
        self.assertTrue(review.is_approved); self.assertEqual(review.rating, 2)
        self.assertEqual(review.current_revision_id, approved_id)
        self.assertEqual(candidate.status, 'rejected'); self.assertIsNone(review.candidate_revision_id)
        self.assertEqual(self.client.post(url, {'revision_id':candidate.pk}).status_code, 409)


    def test_place_review_admin_change_form_shows_place_link_and_full_text(self):
        review = PlaceReview.objects.create(
            place=self.place,
            author_name="Карина",
            rating=5,
            text="Полный текст отзыва для детального просмотра в админке.",
            is_approved=True,
        )

        response = self.client.get(reverse("admin:catalog_placereview_change", args=[review.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="km-review-place-link"', html=False)
        self.assertContains(response, "Кружок для модерации")
        self.assertContains(response, review.text)

    def test_userprofile_changelist_works_without_500(self):
        response = self.client.get("/ru/admin/catalog/userprofile/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Профили пользователей")

    def test_user_change_form_has_no_groups_block_and_uses_profile_actions(self):
        response = self.client.get(reverse("admin:auth_user_change", args=[self.owner_user.id]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="groups"')
        self.assertNotContains(response, "id_groups")
        self.assertNotContains(response, 'name="_addanother"')
        self.assertContains(response, "km-user-profile-page")
        self.assertContains(response, 'name="_continue"', html=False)
        self.assertContains(response, "km-btn--primary-save")
        self.assertContains(response, "km-btn--secondary-save")

    def test_user_change_form_uses_isolated_profile_layout(self):
        response = self.client.get(reverse("admin:auth_user_change", args=[self.owner_user.id]))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertIn("km-user-profile-page", content)
        self.assertNotIn("km-place-form-page", content)
        self.assertNotIn("km-place-form-layout", content)
        self.assertIn('name="user_permissions"', content)

    def test_site_users_section_shows_only_non_staff_users(self):
        staff_user = User.objects.create_user(
            username="staff_adminux",
            email="staff-adminux@example.com",
            password="StrongPass123!!",
            is_staff=True,
        )

        response = self.client.get(reverse("admin:catalog_siteregistereduser_changelist"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("admin:catalog_siteregistereduser_change", args=[self.owner_user.id]),
        )
        self.assertNotContains(
            response,
            reverse("admin:catalog_siteregistereduser_change", args=[self.superuser.id]),
        )
        self.assertNotContains(
            response,
            reverse("admin:catalog_siteregistereduser_change", args=[staff_user.id]),
        )

    def test_site_users_changelist_shows_profile_details(self):
        self.owner_user.first_name = "Али"
        self.owner_user.last_name = "Керимов"
        self.owner_user.email = "ali.kerimov@example.com"
        self.owner_user.save(update_fields=["first_name", "last_name", "email"])
        profile = self.owner_user.profile
        profile.phone = "+994 50 123 45 67"
        profile.save(update_fields=["phone"])

        response = self.client.get(reverse("admin:catalog_siteregistereduser_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "owner_adminux")
        self.assertContains(response, "ali.kerimov@example.com")
        self.assertContains(response, "Али Керимов")
        self.assertEqual(response.content.decode("utf-8").count("+994 50 123 45 67"), 1)

    def test_staff_section_shows_only_staff_and_superusers(self):
        staff_user = User.objects.create_user(
            username="staff_adminux_2",
            email="staff-adminux-2@example.com",
            password="StrongPass123!!",
            is_staff=True,
        )

        response = self.client.get(reverse("admin:catalog_staffaccessuser_changelist"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("admin:catalog_staffaccessuser_change", args=[self.superuser.id]),
        )
        self.assertContains(
            response,
            reverse("admin:catalog_staffaccessuser_change", args=[staff_user.id]),
        )
        self.assertNotContains(
            response,
            reverse("admin:catalog_staffaccessuser_change", args=[self.owner_user.id]),
        )

class TestSiteGalleryImageAdminMedia(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser("media_admin", "media@example.com", "password")
        self.client.force_login(self.admin_user)

    def test_ajax_delete_main_image_clears_uploaded_site_settings_file(self):
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            site = SiteSettings.get_solo()
            site.site_background_image = SimpleUploadedFile(
                "background.jpg",
                b"image-content",
                content_type="image/jpeg",
            )
            site.save()
            self.assertTrue(site.site_background_image)

            response = self.client.post(
                reverse("admin:catalog_sitegalleryimage_ajax_delete_main_image"),
                {"field": "site_background_image"},
            )

            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json(),
                {"success": True, "field": "site_background_image", "deleted": True},
            )
            site.refresh_from_db()
            self.assertFalse(site.site_background_image)

class TestCategoryAdminFormLayout(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser(
            username="category_admin_ui",
            email="category-admin-ui@example.com",
            password="StrongPass123!!",
        )

    def setUp(self):
        self.client.force_login(self.superuser)

    def test_category_add_form_uses_two_column_layout(self):
        response = self.client.get(reverse("admin:catalog_category_add"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "km-category-form-page")
        self.assertContains(response, "km-category-card__step")
        self.assertContains(response, "km-category-grid")
        self.assertContains(response, 'placeholder="Например: education"', html=False)
        self.assertContains(response, 'name="_save"', html=False)
        self.assertContains(response, 'name="_addanother"', html=False)
        self.assertContains(response, 'name="_continue"', html=False)
        self.assertContains(response, "data-km-category-icon-preview")
        self.assertContains(response, 'name="icon_upload"', html=False)
        self.assertContains(response, 'type="file"', html=False)
        self.assertContains(response, 'enctype="multipart/form-data"', html=False)
        self.assertContains(response, "km-category-actions-card")
        self.assertContains(response, 'name="is_active"', html=False)

    def test_category_change_form_keeps_inline_section_and_actions(self):
        category = Category.objects.create(
            code="UIEDU",
            name="Education",
            name_az="Təhsil",
            name_ru="Образование",
            name_en="Education",
            icon="fas fa-graduation-cap",
        )

        response = self.client.get(reverse("admin:catalog_category_change", args=[category.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "km-category-form-page")
        self.assertContains(response, "km-category-inline-card")
        self.assertContains(response, "Подкатегории")
        self.assertContains(response, 'name="_save"', html=False)
        self.assertContains(response, 'name="_addanother"', html=False)
        self.assertContains(response, 'name="_continue"', html=False)

    def test_category_add_form_saves_uploaded_icon_into_media_and_sets_icon_url(self):
        with TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                response = self.client.post(
                    reverse("admin:catalog_category_add"),
                    data={
                        "code": "UPLOADCAT",
                        "name": "",
                        "name_az": "Kateqoriya",
                        "name_ru": "Категория",
                        "name_en": "Category",
                        "order": "0",
                        "icon": "",
                        "icon_upload": SimpleUploadedFile(
                            "category-icon.svg",
                            b"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'></svg>",
                            content_type="image/svg+xml",
                        ),
                        "_save": "Save",
                    },
                )

        self.assertEqual(response.status_code, 302)
        category = Category.objects.get(pk="UPLOADCAT")
        self.assertTrue(category.icon.startswith("/media/cat_icons/"))
        self.assertTrue(category.icon.endswith(".svg"))

    def test_category_icon_rejects_raster_with_wrong_dimensions(self):
        from PIL import Image

        image_bytes = BytesIO()
        Image.new("RGBA", (256, 256), "#ffffff").save(image_bytes, format="PNG")
        response = self.client.post(
            reverse("admin:catalog_category_add"),
            data={
                "code": "BADICON",
                "name_az": "Kateqoriya",
                "name_ru": "Категория",
                "name_en": "Category",
                "order": "0",
                "icon_upload": SimpleUploadedFile("too-small.png", image_bytes.getvalue(), content_type="image/png"),
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "PNG и WebP должны быть ровно 512×512 px.")
        self.assertFalse(Category.objects.filter(pk="BADICON").exists())

    def test_subcategory_form_saves_its_own_uploaded_icon(self):
        category = Category.objects.create(code="SUBICON", name="Категория", name_az="Kateqoriya", name_ru="Категория")
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = self.client.post(
                reverse("admin:catalog_subcategory_add"),
                data={
                    "category": category.pk,
                    "name": "Подкатегория",
                    "name_az": "Alt kateqoriya",
                    "name_ru": "Подкатегория",
                    "name_en": "Subcategory",
                    "icon_upload": SimpleUploadedFile(
                        "subcategory.svg",
                        b"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'></svg>",
                        content_type="image/svg+xml",
                    ),
                    "_save": "Save",
                },
            )

        self.assertEqual(response.status_code, 302)
        subcategory = Subcategory.objects.get(name_ru="Подкатегория")
        self.assertTrue(subcategory.icon.startswith("/media/subcategory_icons/"))

    def test_category_admin_rejects_duplicate_translated_name(self):
        Category.objects.create(
            code="EXISTING-CATEGORY",
            name="Təhsil",
            name_az="Təhsil",
            name_ru="Образование",
            name_en="Education",
        )

        response = self.client.post(
            reverse("admin:catalog_category_add"),
            {
                "code": "DUPLICATE-CATEGORY",
                "name_az": "  TƏHSİL  ",
                "name_ru": "Другое название",
                "name_en": "Another name",
                "order": "1",
                "is_active": "on",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Категория с таким названием уже существует")
        self.assertFalse(Category.objects.filter(pk="DUPLICATE-CATEGORY").exists())

    def test_subcategory_admin_rejects_duplicate_name_inside_category(self):
        category = Category.objects.create(code="DUP-SUB-CAT", name="Категория")
        Subcategory.objects.create(
            category=category,
            code="existing-subcategory",
            name="Робототехника",
            name_ru="Робототехника",
        )

        response = self.client.post(
            reverse("admin:catalog_subcategory_add"),
            {
                "category": category.pk,
                "code": "duplicate-subcategory",
                "name_az": "Robototexnika",
                "name_ru": "  РОБОТОТЕХНИКА ",
                "name_en": "Robotics duplicate",
                "order": "1",
                "is_active": "on",
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Подкатегория с таким названием уже существует")
        self.assertFalse(Subcategory.objects.filter(code="duplicate-subcategory").exists())

    def test_taxonomy_toggle_restores_archived_category(self):
        category = Category.objects.create(code="RESTORE-CAT", name="Архивная категория")
        category.archive(self.superuser)

        response = self.client.post(
            reverse("admin:catalog_taxonomy_toggle_active"),
            {"obj_type": "category", "obj_id": category.pk},
        )

        self.assertEqual(response.status_code, 200)
        category.refresh_from_db()
        self.assertTrue(category.is_active)
        self.assertIsNone(category.deleted_at)

class ReviewAdminModerationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("admin", "admin@example.com", "password")
        self.client.login(username="admin", password="password")
        self.place = create_quality_place()
        self.review = PlaceReview.objects.create(
            place=self.place,
            rating=5,
            text="Test review for admin",
            status=PlaceReview.STATUS_PENDING,
            is_approved=False,
        )

    def test_approve_single_review_action(self):
        url = reverse("admin:catalog_placereview_approve", args=[self.review.pk])
        response = self.client.post(url, {'revision_id': self.review.candidate_revision_id})
        self.assertEqual(response.status_code, 302)
        self.review.refresh_from_db()
        self.assertTrue(self.review.is_approved)
        self.assertEqual(self.review.status, PlaceReview.STATUS_APPROVED)

    def test_reject_single_review_action(self):
        url = reverse("admin:catalog_placereview_reject", args=[self.review.pk])
        response = self.client.post(url, {'revision_id': self.review.candidate_revision_id})
        self.assertEqual(response.status_code, 302)
        self.review.refresh_from_db()
        self.assertFalse(self.review.is_approved)
        self.assertEqual(self.review.status, PlaceReview.STATUS_REJECTED)

    def test_change_form_injects_km_review_form_summary(self):
        url = reverse("admin:catalog_placereview_change", args=[self.review.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("km_review_form_summary", response.context)
        summary = response.context["km_review_form_summary"]
        self.assertEqual(summary["rating"], 5)
        self.assertEqual(summary["has_text"], True)

class OwnershipRequestAdminModerationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("admin", "admin@example.com", "password")
        self.client.login(username="admin", password="password")
        self.place = create_quality_place()
        self.applicant = User.objects.create_user("applicant", "app@example.com", "password")
        self.request_obj = PlaceOwnershipRequest.objects.create(
            place=self.place,
            applicant=self.applicant,
            status=PlaceOwnershipRequest.STATUS_PENDING,
        )

    def test_approve_single_ownership_request(self):
        url = reverse("admin:catalog_placeownershiprequest_approve", args=[self.request_obj.pk])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.status, PlaceOwnershipRequest.STATUS_APPROVED)

    def test_reject_single_ownership_request(self):
        url = reverse("admin:catalog_placeownershiprequest_reject", args=[self.request_obj.pk])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.status, PlaceOwnershipRequest.STATUS_REJECTED)

    def test_staff_without_moderation_permission_cannot_process_request(self):
        staff = User.objects.create_user("limited_staff", is_staff=True)
        self.client.force_login(staff)
        original_owner = self.place.owner_id
        for action in ("approve", "reject"):
            url = reverse(f"admin:catalog_placeownershiprequest_{action}", args=[self.request_obj.pk])
            for method in (self.client.get, self.client.post):
                with self.subTest(action=action, method=method.__name__):
                    self.assertEqual(method(url).status_code, 403)
                    self.request_obj.refresh_from_db()
                    self.place.refresh_from_db()
                    self.assertEqual(self.request_obj.status, PlaceOwnershipRequest.STATUS_PENDING)
                    self.assertEqual(self.place.owner_id, original_owner)

    def test_staff_with_moderation_permission_can_approve_request(self):
        from django.contrib.auth.models import Permission

        staff = User.objects.create_user("moderator_staff", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(
            content_type__app_label="catalog", codename="change_placeownershiprequest",
        ))
        self.client.force_login(staff)
        url = reverse("admin:catalog_placeownershiprequest_approve", args=[self.request_obj.pk])
        self.assertEqual(self.client.post(url).status_code, 302)
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.status, PlaceOwnershipRequest.STATUS_APPROVED)

    def test_change_form_injects_km_request_form_summary(self):
        url = reverse("admin:catalog_placeownershiprequest_change", args=[self.request_obj.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("km_request_form_summary", response.context)
        summary = response.context["km_request_form_summary"]
        self.assertTrue(summary["is_pending"])
        self.assertEqual(summary["applicant"], "app@example.com")

    def test_changelist_view_renders_redesigned_template(self):
        url = reverse("admin:catalog_placeownershiprequest_changelist")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "km-table-container")
        self.assertContains(response, "km-bulk-floating-bar")
        self.assertContains(response, "km-admin-crumbs")

class UserAdminUXTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        User = get_user_model()
        self.superadmin = User.objects.create_superuser(
            username="superadmin", email="superadmin@example.com", password="password"
        )
        self.client.login(username="superadmin", password="password")

        self.user = User.objects.create_user(
            username="testuser", email="test@example.com", password="password", first_name="Test", last_name="User"
        )
        from catalog.models.user import UserProfile, UserEmailVerification
        self.profile = UserProfile.get_or_create_for_user(self.user)
        self.profile.phone = "+994501234567"
        self.profile.save()

        UserEmailVerification.objects.create(
            user=self.user,
            email=self.user.email,
            is_verified=True,
        )

    def test_siteregistereduser_change_form_injects_km_user_form_summary(self):
        url = reverse("admin:catalog_siteregistereduser_change", args=[self.user.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("km_user_form_summary", response.context)

        summary = response.context["km_user_form_summary"]
        self.assertEqual(summary["full_name"], "Test User")
        self.assertEqual(summary["email"], "test@example.com")
        self.assertTrue(summary["email_verified"])
        self.assertEqual(summary["phone"], "+994501234567")
        self.assertFalse(summary["owner_workflow"]["has_requests"])

        content = response.content.decode("utf-8")
        self.assertIn("Email подтвержден", content)
        self.assertIn("Test User", content)
        self.assertIn("+994501234567", content)

    def test_site_gallery_changelist_renders_banner_overview(self):
        """The banner overview links to /add-place/, the page the old /for-business/ became."""
        response = self.client.get(reverse("admin:catalog_sitegalleryimage_changelist"))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertIn(reverse("add_place"), content)
        self.assertNotIn("Баннер страницы владельцам", content)

    def test_registered_users_are_shown_as_one_category(self):
        """The public account is a single kind: no owner/regular split in admin."""
        url = reverse("admin:catalog_siteregistereduser_changelist")
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertNotIn("profile__role", content)
        self.assertNotIn("Владельцы кружков", content)
        self.assertNotIn("Обычные пользователи", content)
        self.assertNotIn("Статус на сайте", content)

    def test_registered_user_change_form_has_no_owner_role_fields(self):
        url = reverse("admin:catalog_siteregistereduser_change", args=[self.user.pk])
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertNotIn('name="profile-0-role"', content)
        self.assertNotIn('name="profile-0-owner_role"', content)
        self.assertNotIn('name="profile-0-owner_permissions_override"', content)
        self.assertNotIn("Роль владельца", content)

    def test_admin_sidebar_has_no_owners_entry(self):
        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertNotIn("profile__role__exact=owner", content)
        self.assertIn('href="/admin/catalog/siteregistereduser/"', content)

    def test_staffaccessuser_changelist_is_compact_and_supports_role_filter(self):
        staff_user = User.objects.create_user(
            username="staff-list-user",
            email="staff-list@example.com",
            password="password",
            is_staff=True,
        )
        url = reverse("admin:catalog_staffaccessuser_changelist")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertIn("km-staff-access-list__table", content)
        self.assertIn('name="role"', content)
        self.assertIn("Добавленные места", content)
        self.assertIn(staff_user.email, content)
        self.assertNotIn("Дата регистрации", content)

        response = self.client.get(url, {"role": "superadmin"})
        self.assertContains(response, self.superadmin.username)
        self.assertNotContains(response, staff_user.username)

    def test_superadmin_can_delete_staff_member_after_confirmation(self):
        staff_user = User.objects.create_user(
            username="staff-to-delete",
            email="staff-delete@example.com",
            password="password",
            is_staff=True,
        )
        delete_url = reverse("admin:catalog_staffaccessuser_delete", args=[staff_user.pk])

        self.assertEqual(self.client.get(delete_url).status_code, 200)
        response = self.client.post(delete_url, {"post": "yes"})

        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(pk=staff_user.pk).exists())

    def test_superadmin_cannot_delete_self_or_last_superadmin(self):
        delete_url = reverse("admin:catalog_staffaccessuser_delete", args=[self.superadmin.pk])

        response = self.client.get(delete_url)

        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(pk=self.superadmin.pk).exists())

    def test_superadmin_can_create_staff_user_with_profile_fields(self):
        response = self.client.get(reverse("admin:catalog_staffaccessuser_add"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "km-user-access-page")
        self.assertContains(response, "Новый сотрудник")
        self.assertContains(response, 'name="email"', html=False)
        self.assertContains(response, 'name="admin_role"', html=False)
        self.assertContains(response, "Модератор")
        self.assertContains(response, "Контент-менеджер")
        self.assertNotContains(response, 'value="superadmin"', html=False)
        self.assertNotContains(response, 'name="profile-0-role"', html=False)
        self.assertNotContains(response, 'name="profile-0-owner_role"', html=False)
        self.assertNotContains(response, 'name="profile-0-owner_permissions_override"', html=False)
        self.assertNotContains(response, "Профили пользователей")

        response = self.client.post(
            reverse("admin:catalog_staffaccessuser_add"),
            data={
                "username": "new_staff_admin",
                "email": "new-staff@example.com",
                "first_name": "New",
                "last_name": "Staff",
                "password1": "StrongPass123!!",
                "password2": "StrongPass123!!",
                "admin_role": "moderator",
                "is_active": "on",
                "is_staff": "on",
                "profile-TOTAL_FORMS": "1",
                "profile-INITIAL_FORMS": "0",
                "profile-MIN_NUM_FORMS": "0",
                "profile-MAX_NUM_FORMS": "1",
                "profile-0-phone": "",
                "profile-0-gender": UserProfile.GENDER_UNSPECIFIED,
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 302)
        created_user = User.objects.get(username="new_staff_admin")
        self.assertTrue(created_user.is_staff)
        self.assertFalse(created_user.is_superuser)
        self.assertEqual(created_user.email, "new-staff@example.com")
        self.assertIsNotNone(created_user.profile)
        self.assertTrue(created_user.has_perm("catalog.change_placereview"))
        self.assertFalse(created_user.has_perm("catalog.change_place"))

    def test_staff_creation_shows_specific_validation_errors(self):
        response = self.client.post(
            reverse("admin:catalog_staffaccessuser_add"),
            data={
                "username": "ChatGPT",
                "email": "chatgpt@example.com",
                "password1": "ChatGPT123!!",
                "password2": "ChatGPT123!!",
                "admin_role": "content_manager",
                "is_active": "on",
                "is_staff": "on",
                "profile-TOTAL_FORMS": "1",
                "profile-INITIAL_FORMS": "0",
                "profile-MIN_NUM_FORMS": "0",
                "profile-MAX_NUM_FORMS": "1",
                "profile-0-phone": "",
                "profile-0-gender": UserProfile.GENDER_UNSPECIFIED,
                "_save": "Save",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Не удалось создать сотрудника.")
        self.assertContains(response, "Пароль:")
        self.assertContains(response, "слишком похож на имя пользователя")

    def test_superadmin_can_create_content_manager_but_superadmin_requires_approval(self):
        base_payload = {
            "email": "role-staff@example.com",
            "password1": "StrongPass123!!",
            "password2": "StrongPass123!!",
            "is_active": "on",
            "is_staff": "on",
            "profile-TOTAL_FORMS": "1",
            "profile-INITIAL_FORMS": "0",
            "profile-MIN_NUM_FORMS": "0",
            "profile-MAX_NUM_FORMS": "1",
            "profile-0-phone": "",
            "profile-0-gender": UserProfile.GENDER_UNSPECIFIED,
            "_save": "Save",
        }

        response = self.client.post(
            reverse("admin:catalog_staffaccessuser_add"),
            data={
                **base_payload,
                "username": "content_manager_admin",
                "admin_role": "content_manager",
            },
        )
        self.assertEqual(response.status_code, 302)
        content_manager = User.objects.get(username="content_manager_admin")
        self.assertTrue(content_manager.is_staff)
        self.assertFalse(content_manager.is_superuser)
        self.assertTrue(content_manager.has_perm("catalog.change_place"))
        self.assertFalse(content_manager.has_perm("catalog.change_placereview"))

        response = self.client.post(
            reverse("admin:catalog_staffaccessuser_add"),
            data={
                **base_payload,
                "username": "super_role_admin",
                "email": "super-role@example.com",
                "admin_role": "superadmin",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="super_role_admin").exists())

    def test_non_superuser_staff_cannot_open_user_add_form(self):
        staff_user = User.objects.create_user(
            username="limited_staff",
            email="limited-staff@example.com",
            password="password",
            is_staff=True,
        )
        self.client.force_login(staff_user)

        response = self.client.get(reverse("admin:catalog_staffaccessuser_add"))

        self.assertEqual(response.status_code, 403)

class TestAdminBulkActions(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser("admin_tester", "admin@example.com", "password")
        self.client.login(username="admin_tester", password="password")

    from unittest.mock import patch

    def test_place_make_published_action(self):
        place1 = create_ready_place(name="Place 1", status=Place.STATUS_DRAFT)
        place2 = create_ready_place(name="Place 2", status=Place.STATUS_DRAFT)

        url = reverse("admin:catalog_place_changelist")
        response = self.client.post(url, {
            "action": "mark_published",
            "_selected_action": [place1.pk, place2.pk]
        })

        self.assertEqual(response.status_code, 302)
        place1.refresh_from_db()
        place2.refresh_from_db()
        self.assertEqual(place1.status, Place.STATUS_PUBLISHED)
        self.assertEqual(place2.status, Place.STATUS_PUBLISHED)

    def test_place_make_draft_action(self):
        place1 = create_quality_place(name="Place 1", status=Place.STATUS_PUBLISHED)

        url = reverse("admin:catalog_place_changelist")
        response = self.client.post(url, {
            "action": "mark_draft",
            "_selected_action": [place1.pk]
        })

        self.assertEqual(response.status_code, 302)
        place1.refresh_from_db()
        self.assertEqual(place1.status, Place.STATUS_DRAFT)

    def test_place_mark_inactive_action(self):
        place1 = create_quality_place(name="Place 1", status=Place.STATUS_PUBLISHED)
        place1.is_active = True
        place1.save()

        url = reverse("admin:catalog_place_changelist")
        response = self.client.post(url, {
            "action": "mark_inactive",
            "_selected_action": [place1.pk]
        })

        self.assertEqual(response.status_code, 302)
        place1.refresh_from_db()
        self.assertFalse(place1.is_active)

    def test_place_mark_pending_action(self):
        place1 = create_ready_place(name="Place 1", status=Place.STATUS_DRAFT)

        url = reverse("admin:catalog_place_changelist")
        response = self.client.post(url, {
            "action": "mark_pending",
            "_selected_action": [place1.pk]
        })

        self.assertEqual(response.status_code, 302)
        place1.refresh_from_db()
        self.assertEqual(place1.status, Place.STATUS_PENDING)

    def test_place_move_to_deleted_and_restore(self):
        place1 = create_quality_place(name="Place 1", status=Place.STATUS_PUBLISHED)

        url = reverse("admin:catalog_place_changelist")

        # Test soft delete (requires a confirmation POST, but wait, move_selected_to_deleted checks request.POST.get("post"))
        # If "post" is not in request, it returns a TemplateResponse.
        # So we must include "post": "yes"
        response = self.client.post(url, {
            "action": "move_selected_to_deleted",
            "_selected_action": [place1.pk],
            "post": "yes",
        })

        self.assertEqual(response.status_code, 302)
        place1.refresh_from_db()
        self.assertTrue(place1.is_deleted)
        self.assertIsNotNone(place1.deleted_at)

        # Test restore
        response = self.client.post(url, {
            "action": "restore_selected",
            "_selected_action": [place1.pk]
        })
        self.assertEqual(response.status_code, 302)
        place1.refresh_from_db()
        self.assertFalse(place1.is_deleted)
        self.assertIsNone(place1.deleted_at)
        self.assertFalse(place1.is_active) # Restored places remain inactive

    def test_review_action_approve_and_reject(self):
        place = create_quality_place(name='Review Place')
        first = create_pending_review(place, 5, 'Good')
        second = create_pending_review(place, 1, 'Needs review')
        response = self.client.post(reverse('admin:catalog_placereview_changelist'),
            {'action':'approve_selected', '_selected_action':[first.pk]})
        self.assertEqual(response.status_code, 400)
        first.refresh_from_db(); self.assertEqual(first.status, 'pending')
        self.assertEqual(decide_typed_review(self.client, first, kind='place', approve=True).status_code, 302)
        self.assertEqual(decide_typed_review(self.client, second, kind='place', approve=False).status_code, 302)
        first.refresh_from_db(); second.refresh_from_db(); place.refresh_from_db()
        self.assertEqual(first.status, 'approved'); self.assertTrue(first.is_approved)
        self.assertEqual(second.status, 'rejected'); self.assertFalse(second.is_approved)
        self.assertEqual(place.rating_count, 1); self.assertEqual(place.rating_avg, 5)


    def test_event_make_published_and_draft_action(self):
        event1 = create_reviewable_event(self.admin_user, name='Event 1')
        event2 = create_reviewable_event(self.admin_user, name='Event 2', published=True)

        url = reverse("admin:catalog_event_changelist")

        # Publish event1
        response = self.client.post(url, {
            "action": "mark_published",
            "_selected_action": [event1.pk]
        })
        self.assertEqual(response.status_code, 302)
        event1.refresh_from_db()
        self.assertEqual(event1.status, Event.STATUS_PUBLISHED)
        self.assertIsNotNone(event1.published_at)

        # Draft event2
        response = self.client.post(url, {
            "action": "mark_draft",
            "_selected_action": [event2.pk]
        })
        self.assertEqual(response.status_code, 302)
        event2.refresh_from_db()
        self.assertEqual(event2.status, Event.STATUS_DRAFT)

    def test_ownership_request_approve_and_reject_action(self):
        from catalog.models.owner import PlaceOwnershipRequest
        place1 = create_quality_place(name="Owner Place 1", status=Place.STATUS_PUBLISHED)
        place2 = create_quality_place(name="Owner Place 2", status=Place.STATUS_PUBLISHED)
        user = User.objects.create_user("applicant", "app@example.com", "pass")
        req1 = PlaceOwnershipRequest.objects.create(place=place1, applicant=user, status=PlaceOwnershipRequest.STATUS_PENDING)
        req2 = PlaceOwnershipRequest.objects.create(place=place2, applicant=user, status=PlaceOwnershipRequest.STATUS_PENDING)

        url = reverse("admin:catalog_placeownershiprequest_changelist")

        # Approve req1
        response = self.client.post(url, {
            "action": "approve_requests",
            "_selected_action": [req1.pk]
        })
        self.assertEqual(response.status_code, 302)
        req1.refresh_from_db()
        self.assertEqual(req1.status, PlaceOwnershipRequest.STATUS_APPROVED)

        # Reject req2
        response = self.client.post(url, {
            "action": "reject_requests",
            "_selected_action": [req2.pk]
        })
        self.assertEqual(response.status_code, 302)
        req2.refresh_from_db()
        self.assertEqual(req2.status, PlaceOwnershipRequest.STATUS_REJECTED)

class TestAdminChangelistUI(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_superuser("admin_ui", "admin_ui@example.com", "pass")

    def setUp(self):
        self.client.force_login(self.admin_user)

    def test_shared_search_panel_rendered_in_all_models(self):
        urls = [
            reverse("admin:catalog_place_changelist"),
            reverse("admin:catalog_event_changelist"),
            reverse("admin:catalog_placereview_changelist"),
            reverse("admin:catalog_placeownershiprequest_changelist"),
            reverse("admin:catalog_siteregistereduser_changelist"),
        ]

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                # Check for the unified row search
                self.assertContains(response, "place-admin-dashboard__row-search--unified")
                # Check for the extra filters details element
                self.assertContains(response, "place-admin-dashboard__extra-filters")
                # Check for quick filters row
                self.assertContains(response, "place-admin-dashboard__row-tabs")

    def test_quick_tabs_preserves_url_parameters(self):
        from catalog.models.review import PlaceReview
        place = create_quality_place(name="Review test place")
        user = User.objects.create_user("review_user", "review@example.com", "pass")
        PlaceReview.objects.create(place=place, user=user, text="Bad text", rating=1)

        url = reverse("admin:catalog_placereview_changelist") + "?q=Bad&rating=1"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        # Verify that the quick tab link contains the query parameters
        self.assertContains(response, "q=Bad")
        self.assertContains(response, "rating=1")

    def test_pagination_classes_match_the_stylesheet(self):
        """Стили пагинации молча отваливались, когда шаблон и CSS расходились
        в именах классов. Проверяем, что каждый km-класс из шаблона реально
        объявлен в kidsmap_pagination.css."""
        import re

        template = (settings.BASE_DIR / "templates" / "admin" / "pagination.html").read_text(encoding="utf-8")
        stylesheet = (
            settings.BASE_DIR / "static" / "admin" / "css" / "kidsmap_pagination.css"
        ).read_text(encoding="utf-8")

        template_classes = set()
        for attr in re.findall(r'class="([^"{}]+)"', template):
            template_classes.update(c for c in attr.split() if c.startswith("km-"))
        styled = set(re.findall(r"\.(km-[a-z0-9_-]+)", stylesheet))

        self.assertTrue(template_classes, "в шаблоне пагинации не нашлось km-классов")
        self.assertEqual(
            template_classes - styled,
            set(),
            "классы есть в шаблоне, но не описаны в kidsmap_pagination.css",
        )

    def test_pagination_stylesheet_is_loaded_on_every_changelist(self):
        """Файл подключается глобально, а не только на страницах,
        которые грузят kidsmap_changelist.css."""
        global_css = (
            settings.BASE_DIR / "static" / "admin" / "css" / "kidsmap_admin.css"
        ).read_text(encoding="utf-8")
        self.assertIn("kidsmap_pagination.css", global_css)
        self.assertEqual(settings.JAZZMIN_SETTINGS["custom_css"], "admin/css/kidsmap_admin.css")

    def test_pagination_page_status_is_translated_as_one_string(self):
        """Строка собиралась из кусков и выдавала смесь языков
        вроде «Səhifə 1 из 19»."""
        place = create_quality_place(name="Pagination locale place")
        self.assertTrue(place.pk)
        url = reverse("admin:catalog_place_changelist")

        with override("az"):
            response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="az")
            self.assertEqual(response.status_code, 200)
            body = response.content.decode()

        self.assertNotIn("Səhifə 1 из", body)
        self.assertNotIn("Страница 1 из", body)

    def test_pagination_template_does_not_leak_its_own_comment(self):
        """{# … #} работает только в одну строку — многострочный комментарий
        Django печатает на страницу как обычный текст."""
        response = self.client.get(reverse("admin:catalog_category_changelist"))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertNotIn("kidsmap_pagination.css", body)
        self.assertNotIn("{#", body)



class TestAdminStylesheetIntegrity(TestCase):
    """Сторожа против тихих поломок в CSS админки.

    var(--несуществующий-токен) без запасного значения делает объявление
    невалидным, и свойство просто не применяется — без ошибки в консоли.
    Так по всей админке пропали фоны панелей и бейджей.
    """

    CSS_ROOT = Path(settings.BASE_DIR) / "static" / "admin" / "css"

    def _stylesheets(self):
        return sorted(self.CSS_ROOT.rglob("*.css"))

    def test_every_used_token_is_declared(self):
        import re

        declared = set()
        for path in self._stylesheets():
            declared.update(re.findall(r"(--km-[a-z0-9-]+)\s*:", path.read_text(encoding="utf-8")))

        broken = []
        for path in self._stylesheets():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                # var(--token) без запятой = без fallback
                for match in re.finditer(r"var\(\s*(--km-[a-z0-9-]+)\s*\)", line):
                    if match.group(1) not in declared:
                        broken.append(f"{path.relative_to(self.CSS_ROOT)}:{number} {match.group(1)}")

        self.assertEqual(broken, [], "var() ссылается на необъявленные токены")

    def test_badge_component_has_a_single_definition(self):
        """Определений .km-admin-badge было два, побеждало сломанное."""
        import re

        owners = [
            path.name
            for path in self._stylesheets()
            if re.search(r"^\.km-admin-badge\s*\{", path.read_text(encoding="utf-8"), re.M)
        ]
        self.assertEqual(owners, ["kidsmap_admin_components.css"])


class TestPlaceRatingsAdmin(TestCase):
    @classmethod
    def setUpTestData(cls):
        Category.objects.get_or_create(
            code="EDU",
            defaults={"name": "Education", "name_ru": "Образование"},
        )
        cls.admin_user = User.objects.create_superuser("ratings_admin", "ratings@example.com", "pass")

    def setUp(self):
        self.client.force_login(self.admin_user)

    def test_changelist_uses_current_public_review_stats_and_hides_deleted_places(self):
        visible = create_quality_place(
            name="Ratings visible place",
            name_ru="Рейтинговое место",
            district="Bakı",
            is_verified=True,
            rating_count=99,
            rating_avg=1,
        )
        PlaceReview.objects.create(place=visible, rating=5, text="Очень хорошее место для регулярных детских занятий.")
        PlaceReview.objects.create(
            place=visible,
            rating=1,
            text="test review that must never affect the rating",
        )
        for weekday in ("mon", "tue", "wed", "thu", "fri", "sat", "sun"):
            PlaceScheduleDay.objects.create(place=visible, weekday=weekday)
        deleted = create_quality_place(name="Deleted rating place", name_ru="Удалённое рейтинговое место")
        deleted.soft_delete(deleted_by=self.admin_user)
        legacy = Place.objects.create(
            name="Legacy rating place",
            name_ru="Старое место вне сайта",
            category="EDU",
            is_active=True,
            status=Place.STATUS_PUBLISHED,
            rating_count=5,
            rating_avg=4.8,
        )

        response = self.client.get(reverse("admin:catalog_placereviewsbyclub_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Рейтинговое место")
        self.assertNotContains(response, "Удалённое рейтинговое место")
        self.assertNotContains(response, "Старое место вне сайта")
        self.assertContains(response, ">1<", html=False)
        self.assertContains(response, "5.0")

    def test_hard_delete_cascades_reviews_with_the_place(self):
        place = create_quality_place(name="Place to remove", name_ru="Место для удаления")
        review = PlaceReview.objects.create(
            place=place,
            rating=5,
            text="Настоящий отзыв, который должен удалиться только вместе с карточкой.",
        )

        place.delete()

        self.assertFalse(Place.objects.filter(pk=place.pk).exists())
        self.assertFalse(PlaceReview.objects.filter(pk=review.pk).exists())

    def test_changelist_pagination_preserves_filters_search_and_sorting(self):
        for index in range(5):
            place = create_quality_place(
                name=f"Ratings page {index}",
                name_ru=f"Пагинация рейтинг {index}",
                district="baku_narimanov",
                is_verified=True,
            )
            PlaceReview.objects.create(
                place=place,
                rating=5 - (index % 2),
                text=f"Подробный опубликованный отзыв номер {index} о занятиях для детей.",
            )

        ratings_admin = admin.site._registry[PlaceReviewsByClub]
        original_per_page = ratings_admin.list_per_page
        self.addCleanup(setattr, ratings_admin, "list_per_page", original_per_page)
        ratings_admin.list_per_page = 2
        url = reverse("admin:catalog_placereviewsbyclub_changelist")
        query = "?category__code__exact=EDU&district=baku_narimanov&is_active__exact=1&is_verified__exact=1&q=Пагинация&o=-1"

        first = self.client.get(url + query)
        second = self.client.get(url + query + "&p=2")
        last = self.client.get(url + query + "&p=3")

        for response in (first, second, last):
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "km-changelist-pagination__nav")
            self.assertContains(response, "category__code__exact=EDU")
            self.assertContains(response, "district=baku_narimanov")
            self.assertContains(response, "is_verified__exact=1")
            self.assertContains(response, "q=%D0%9F%D0%B0%D0%B3%D0%B8%D0%BD%D0%B0%D1%86%D0%B8%D1%8F")
            self.assertContains(response, "o=-1")

        self.assertContains(first, 'aria-current="page">1')
        self.assertContains(second, 'aria-current="page">2')
        self.assertContains(last, 'aria-current="page">3')
        self.assertContains(last, 'aria-disabled="true"')
        self.assertContains(last, "Далее")

class TestCategoryAdminHierarchy(TestCase):
    def setUp(self):
        from catalog.models.category import Subcategory
        self.admin = User.objects.create_superuser("admin", "admin@example.com", "pass")
        self.client.force_login(self.admin)
        self.category = Category.objects.create(code="TESTCAT", name_ru="Тестовая Категория")
        self.subcategory = Subcategory.objects.create(
            category=self.category,
            code="test-subcategory",
            name_ru="Тестовая Подкатегория",
        )

    def test_changelist_view_status_and_context(self):
        url = reverse("admin:catalog_category_changelist")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Тестовая Категория")
        self.assertContains(response, "Тестовая Подкатегория")
        self.assertTemplateUsed(response, "admin/catalog/category/change_list.html")

    def test_changelist_search_filters_and_expands_parent(self):
        url = reverse("admin:catalog_category_changelist") + "?q=Тестовая Подкатегория"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Тестовая Категория")
        self.assertContains(response, "Тестовая Подкатегория")

    def test_place_add_form_renders_subcategory_options(self):
        url = f'{reverse("admin:catalog_place_add")}?type=permanent'
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="subcategory"', html=False)
        self.assertContains(response, f'value="{self.subcategory.pk}"', html=False)
        self.assertContains(response, 'data-category="TESTCAT"', html=False)

    def test_place_add_form_renders_metro_select_options(self):
        url = f'{reverse("admin:catalog_place_add")}?type=permanent'
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<select name="metro"', html=False)
        self.assertContains(response, 'Выберите метро', html=False)
        self.assertNotContains(response, '<input type="text" name="metro"', html=False)


class TestAdminDeleteFlows(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin_delete", "admin_delete@example.com", "pass")
        self.client.force_login(self.admin)

    def test_can_delete_ownership_request_with_audit_entries(self):
        place = create_quality_place(name="Delete ownership request place")
        applicant = User.objects.create_user("delete_req_user", "delete_req@example.com", "pass")
        request_item = PlaceOwnershipRequest.objects.create(place=place, applicant=applicant)

        response = self.client.post(
            reverse("admin:catalog_placeownershiprequest_delete", args=[request_item.pk]),
            {"post": "yes"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(PlaceOwnershipRequest.objects.filter(pk=request_item.pk).exists())

    def test_can_delete_user_with_ownership_request_audit_history(self):
        place = create_quality_place(name="Delete user place")
        target_user = User.objects.create_user("delete_target", "delete_target@example.com", "pass")
        PlaceOwnershipRequest.objects.create(place=place, applicant=target_user)

        response = self.client.post(
            reverse("admin:auth_user_delete", args=[target_user.pk]),
            {"post": "yes"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(pk=target_user.pk).exists())


class TestAdminSidebarStructure(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("sidebar_admin", "sidebar@example.com", "pass")
        self.client.force_login(self.admin)
        now = timezone.now()

        Place.objects.create(
            name="Visible place",
            category="EDU",
            is_active=True,
            status=Place.STATUS_PUBLISHED,
        )
        Place.objects.create(
            name="Pending place",
            category="EDU",
            is_active=False,
            status=Place.STATUS_PENDING,
        )
        Event.objects.create(
            name="Visible event",
            category="EDU",
            status=Event.STATUS_PUBLISHED,
            start_datetime=now + timedelta(days=1),
            end_datetime=now + timedelta(days=1, hours=2),
        )
        Event.objects.create(
            name="Pending event",
            category="EDU",
            status=Event.STATUS_PENDING,
            start_datetime=now + timedelta(days=1),
            end_datetime=now + timedelta(days=1, hours=2),
        )
        Specialist.objects.create(
            name="Visible specialist",
            slug="visible-specialist",
            status=Specialist.STATUS_PUBLISHED,
            is_active=True,
        )
        Specialist.objects.create(
            name="Pending specialist",
            slug="pending-specialist",
            status=Specialist.STATUS_PENDING,
            is_active=False,
        )

    def test_catalog_and_moderation_use_real_admin_pages_and_metrics(self):
        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'km-admin-sidebar__access-card')
        self.assertContains(response, "Места")
        self.assertContains(response, "Мероприятия")
        self.assertContains(response, "Специалисты")
        self.assertContains(response, "Места на проверке")
        self.assertContains(response, "Мероприятия на проверке")
        self.assertContains(response, "Специалисты на проверке")
        self.assertContains(response, "Администраторы")
        self.assertNotContains(response, "Список администраторов")
        self.assertContains(response, 'href="/admin/catalog/place/?is_temporary__exact=0"', html=False)
        self.assertContains(response, 'href="/admin/catalog/event/"', html=False)
        self.assertContains(response, 'href="/admin/catalog/specialist/"', html=False)
        self.assertContains(response, 'href="/admin/catalog_moderation/moderationplace/"', html=False)
        self.assertContains(response, 'href="/admin/catalog_moderation/moderationevent/"', html=False)
        self.assertContains(response, 'href="/admin/catalog_moderation/moderationspecialist/"', html=False)
        self.assertContains(response, 'href="/admin/catalog_moderation/moderationreview/"', html=False)
        self.assertNotContains(response, 'href="/admin/catalog/staffaccessuser/add/" class="km-admin-sidebar__link', html=False)
        self.assertContains(response, 'href="/admin/catalog/staffaccessuser/"', html=False)
        self.assertContains(response, '>2</span>', html=False)
        self.assertContains(response, 'class="km-admin-sidebar__badge" aria-label="0">0</span>', html=False)

    def test_moderation_items_open_separate_pending_workspaces(self):
        place_url = reverse("admin:catalog_place_changelist")
        moderation_place_url = reverse("admin:catalog_moderation_moderationplace_changelist")
        event_url = reverse("admin:catalog_event_changelist")
        moderation_event_url = reverse("admin:catalog_moderation_moderationevent_changelist")
        specialist_url = reverse("admin:catalog_specialist_changelist")
        moderation_specialist_url = reverse("admin:catalog_moderation_moderationspecialist_changelist")
        review_url = reverse("admin:catalog_placereview_changelist")
        moderation_review_url = reverse("admin:catalog_moderation_moderationreview_changelist")

        self.assertNotEqual(place_url, moderation_place_url)
        self.assertNotEqual(event_url, moderation_event_url)
        self.assertNotEqual(specialist_url, moderation_specialist_url)
        self.assertNotEqual(review_url, moderation_review_url)

        response = self.client.get(moderation_place_url)
        self.assertContains(response, "Рабочая очередь модерации")
        self.assertContains(response, "Места на проверке")
        self.assertContains(response, "Pending place")
        self.assertContains(response, "Добавлено")
        pending_place = Place.objects.get(name="Pending place")
        self.assertContains(response, timezone.localtime(pending_place.created_at).strftime("%d.%m.%Y"))
        self.assertContains(response, timezone.localtime(pending_place.created_at).strftime("%H:%M"))
        self.assertNotContains(response, "Visible place")
        self.assertContains(response, "Одобрить и опубликовать")
        self.assertContains(response, "Вернуть на доработку")

        response = self.client.get(moderation_event_url)
        self.assertContains(response, "Мероприятия на проверке")
        self.assertContains(response, "Pending event")
        self.assertNotContains(response, "Visible event")

        response = self.client.get(moderation_specialist_url)
        self.assertContains(response, "Специалисты на проверке")
        self.assertContains(response, "Pending specialist")
        self.assertNotContains(response, "Visible specialist")

        response = self.client.get(moderation_review_url)
        self.assertContains(response, "Нет отзывов, ожидающих проверки")

    def test_place_moderation_shows_whether_creator_used_admin_or_site(self):
        site_user = User.objects.create_user("site_creator", "site_creator@example.com", "pass")
        admin_place = Place.objects.create(
            name="Created in admin",
            category="EDU",
            is_active=False,
            status=Place.STATUS_PENDING,
            created_by=self.admin,
        )
        site_place = Place.objects.create(
            name="Created on site",
            category="EDU",
            is_active=False,
            status=Place.STATUS_PENDING,
            owner=site_user,
            created_by=site_user,
        )
        PlaceChangeAudit.objects.create(
            place=admin_place,
            changed_by=self.admin,
            source=PlaceChangeAudit.SOURCE_ADMIN,
            field_name="created",
            old_value="",
            new_value="1",
        )
        PlaceChangeAudit.objects.create(
            place=site_place,
            changed_by=site_user,
            source=PlaceChangeAudit.SOURCE_OWNER_PANEL,
            field_name="created",
            old_value="",
            new_value="1",
        )

        response = self.client.get(reverse("admin:catalog_moderation_moderationplace_changelist"))

        self.assertContains(response, "admin")
        self.assertContains(response, "Сотрудник через админку")
        self.assertContains(response, "site_creator")
        self.assertContains(response, "Пользователь через сайт")

    def test_hidden_public_sections_remain_available_in_admin(self):
        site_settings = SiteSettings.get_solo()
        site_settings.events_section_enabled = False
        site_settings.specialists_section_enabled = False
        site_settings.save()

        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="/admin/catalog/event/"', html=False)
        self.assertContains(response, 'href="/admin/catalog/specialist/"', html=False)
        self.assertContains(response, 'title="Скрыто на сайте"', count=2, html=False)

    def test_staff_access_sidebar_marks_only_the_current_link_active(self):
        response = self.client.get(reverse("admin:catalog_staffaccessuser_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'href="/admin/catalog/staffaccessuser/add/"',
            html=False,
        )
        self.assertContains(
            response,
            'href="/admin/catalog/staffaccessuser/" class="km-admin-sidebar__link is-active"',
            html=False,
        )

        response = self.client.get(reverse("admin:catalog_staffaccessuser_add"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            'href="/admin/catalog/staffaccessuser/" class="km-admin-sidebar__link is-active"',
            html=False,
        )
        self.assertNotContains(
            response,
            'href="/admin/catalog/staffaccessuser/add/" class="km-admin-sidebar__link',
            html=False,
        )


class TestAdminSpecialistChangeList(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("specialist_list_admin", "specialist-list@example.com", "pass")
        self.client.force_login(self.admin)
        Specialist.objects.create(
            name="Published specialist",
            slug="published-specialist",
            status=Specialist.STATUS_PUBLISHED,
            is_active=True,
            is_verified=True,
        )
        Specialist.objects.create(
            name="Pending specialist",
            slug="pending-specialist-list",
            lesson_type="individual",
            lesson_price=30,
            offers_online=True,
            status=Specialist.STATUS_PENDING,
            is_active=False,
        )
        Specialist.objects.create(
            name="Inactive specialist",
            slug="inactive-specialist",
            status=Specialist.STATUS_DRAFT,
            is_active=False,
        )

    def test_change_list_uses_catalog_dashboard_and_real_specialist_metrics(self):
        response = self.client.get(reverse("admin:catalog_specialist_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Управляйте публикацией, модерацией")
        self.assertContains(response, "Всего специалистов")
        self.assertContains(response, "Опубликовано")
        self.assertContains(response, "На модерации")
        self.assertContains(response, "Неактивные")
        self.assertNotContains(response, "Без проверки")
        self.assertContains(response, "Все профили")
        self.assertContains(response, 'data-action="mark_published"', html=False)
        self.assertNotContains(response, 'data-action="mark_verified"', html=False)
        self.assertContains(response, 'href="?status__exact=published&amp;is_active__exact=1"', html=False)

    def test_specialist_bulk_publish_updates_public_visibility_fields(self):
        specialist = Specialist.objects.get(slug="pending-specialist-list")
        response = self.client.post(
            reverse("admin:catalog_specialist_changelist"),
            {"action": "mark_published", "_selected_action": [str(specialist.pk)], "index": "0"},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        specialist.refresh_from_db()
        specialist.refresh_from_db()
        self.assertEqual(specialist.status, Specialist.STATUS_PUBLISHED)
        self.assertTrue(specialist.is_active)


class TestReviewRatingSyncAndAdminBulkActions(TestCase):
    def setUp(self):
        from catalog.models.review import PlaceReview
        from catalog.models.specialist import Specialist, SpecialistReview
        self.admin = User.objects.create_superuser("admin_reviewsync", "admin_rs@example.com", "pass")
        self.client.force_login(self.admin)
        self.place = create_quality_place(name="Rating sync test place")
        self.specialist = Specialist.objects.create(
            name="Rating sync specialist",
            slug="rating-sync-spec",
            status=Specialist.STATUS_PUBLISHED,
            is_active=True,
        )

    def test_place_review_bulk_approve_updates_place_rating_stats(self):
        first = create_pending_review(self.place, 5, 'Great place!')
        second = create_pending_review(self.place, 4, 'Good place!')
        self.place.refresh_from_db()
        self.assertEqual(self.place.rating_count, 0); self.assertEqual(self.place.rating_avg, 0)
        legacy = self.client.post(reverse('admin:catalog_placereview_changelist'),
            {'action':'approve_selected', '_selected_action':[first.pk, second.pk]}, follow=True)
        self.assertEqual(legacy.status_code, 400)
        self.place.refresh_from_db(); self.assertEqual(self.place.rating_count, 0)
        self.assertEqual(decide_admin_review_bulk(self.client, [first, second], 'approve_selected').status_code, 302)
        self.place.refresh_from_db()
        self.assertEqual(self.place.rating_count, 2); self.assertEqual(self.place.rating_avg, 4.5)


    def test_specialist_review_bulk_approve_updates_specialist_rating_stats(self):
        review = create_pending_review(self.specialist, 5, 'Awesome specialist!')
        self.specialist.refresh_from_db(); self.assertEqual(self.specialist.rating_count, 0)
        legacy = self.client.post(reverse('admin:catalog_specialistreview_changelist'),
            {'action':'approve_selected', '_selected_action':[review.pk]}, follow=True)
        self.assertEqual(legacy.status_code, 400)
        self.specialist.refresh_from_db(); self.assertEqual(self.specialist.rating_count, 0)
        self.assertEqual(decide_admin_review_bulk(self.client, [review], 'approve_selected').status_code, 302)
        self.specialist.refresh_from_db()
        self.assertEqual(self.specialist.rating_count, 1); self.assertEqual(self.specialist.rating_avg, 5)


    def test_place_detail_self_heals_out_of_sync_rating_stats(self):
        from catalog.models.review import PlaceReview
        review = PlaceReview.objects.create(place=self.place, rating=5, text="Direct approved text", status=PlaceReview.STATUS_APPROVED, is_approved=True)
        # Manually force database out of sync to test self-healing
        self.place.__class__.objects.filter(pk=self.place.pk).update(rating_count=0, rating_avg=0.0)
        self.place.refresh_from_db()
        self.assertEqual(self.place.rating_count, 0)

        response = self.client.get(self.place.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.place.refresh_from_db()
        self.assertEqual(self.place.rating_count, 1)
        self.assertEqual(self.place.rating_avg, 5.0)


class TestAdminHeaderAndMarksUI(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser("admin_header_test", "admin_h@example.com", "pass123")
        Category.objects.get_or_create(
            code="EDU",
            defaults={"name": "Education", "name_ru": "Образование"},
        )
        cls.place = Place.objects.create(
            name="Test Header Place",
            name_az="Test Header Place AZ",
            name_ru="Тестовое место для хедера",
            category="EDU",
            rating_avg=4.8,
            rating_count=12,
            is_home_recommended=True,
            lat=40.4093,
            lng=49.8671,
        )
        cls.place_no_rating = Place.objects.create(
            name="No Rating Place",
            name_az="No Rating Place AZ",
            name_ru="Место без рейтинга",
            category="EDU",
            rating_avg=0,
            rating_count=0,
            is_home_recommended=False,
            lat=None,
            lng=None,
        )

    def setUp(self):
        self.client.force_login(self.superuser)

    def test_place_col_marks_structure_and_classes(self):
        from catalog.domain_admin.place import PlaceAdmin
        from catalog.models.place import Place
        from django.contrib.admin.sites import AdminSite

        admin_instance = PlaceAdmin(Place, AdminSite())

        # Test place with rating and coordinates
        html_with_rating = admin_instance.col_marks(self.place)
        self.assertIn("km-col-marks", html_with_rating)
        self.assertIn("km-marks-flags", html_with_rating)
        self.assertIn("km-marks-metrics", html_with_rating)
        self.assertIn("km-mark--home", html_with_rating)
        self.assertIn("km-mark--map", html_with_rating)
        self.assertIn("km-mark-stat--reviews", html_with_rating)
        self.assertIn("km-mark-stat--rating", html_with_rating)
        self.assertIn("has-rating", html_with_rating)
        self.assertIn("4.8", html_with_rating)
        self.assertIn("12", html_with_rating)

        # Test place without rating and coordinates
        html_no_rating = admin_instance.col_marks(self.place_no_rating)
        self.assertIn("no-rating", html_no_rating)
        self.assertIn("—", html_no_rating)
        self.assertIn("location_off", html_no_rating)

    def test_unified_admin_header_rendered_across_pages(self):
        urls = [
            reverse("admin:index"),
            reverse("admin:catalog_place_changelist"),
            reverse("admin:catalog_event_changelist"),
            reverse("admin:catalog_place_change", args=[self.place.pk]),
        ]

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

                # Header container exists
                self.assertContains(response, "km-admin-header")

                # "Перейти на сайт" button exists with target blank
                self.assertContains(response, "km-admin-header__btn--site")
                self.assertContains(response, 'href="/"')
                self.assertContains(response, 'target="_blank"')
                self.assertContains(response, "Перейти на сайт")

                # Navigation / breadcrumbs container exists
                self.assertContains(response, "km-admin-header__crumbs")

                # User dropdown exists
                self.assertContains(response, "km-admin-header__user-dropdown")
                self.assertContains(response, "jazzy-usermenu")

    def test_admin_header_stylesheet_is_loaded_globally(self):
        global_css = (
            settings.BASE_DIR / "static" / "admin" / "css" / "kidsmap_admin.css"
        ).read_text(encoding="utf-8")
        self.assertIn("kidsmap_admin_header.css", global_css)


class TestSiteRegisteredUserAdminUI(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser("admin_users_test", "admin_u@example.com", "pass123")
        cls.active_user = User.objects.create_user(
            username="active_site_user",
            email="active@example.com",
            first_name="Leyla",
            last_name="Aliyeva",
            is_active=True,
        )
        UserProfile.objects.create(
            user=cls.active_user,
            phone="+994509998877",
            gender="F",
        )
        UserEmailVerification.objects.create(
            user=cls.active_user,
            email="active@example.com",
            is_verified=True,
        )

        cls.inactive_user = User.objects.create_user(
            username="inactive_site_user",
            email="inactive@example.com",
            first_name="Farid",
            last_name="Mammadov",
            is_active=False,
        )
        UserProfile.objects.create(
            user=cls.inactive_user,
            phone="",
            gender="M",
        )

    def setUp(self):
        self.client.force_login(self.superuser)

    def test_users_changelist_elements_and_assets(self):
        url = reverse("admin:catalog_siteregistereduser_changelist")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)

        # Dashboard layout containers
        self.assertContains(resp, "km-u-dashboard")
        self.assertContains(resp, "km-u-header")
        self.assertContains(resp, "Пользователи сайта")
        self.assertContains(resp, "Управление зарегистрированными пользователями KidsMap")

        # Tabs
        self.assertContains(resp, "km-u-tabs")
        self.assertContains(resp, "Все пользователи")
        self.assertContains(resp, "Активные")
        self.assertContains(resp, "Неактивные")

        # Toolbar & search
        self.assertContains(resp, "km-u-toolbar")
        self.assertContains(resp, "changelist-search")
        self.assertContains(resp, "km-u-search-box")
        self.assertContains(resp, "km-users-filter-toggle")
        self.assertContains(resp, "km-users-sort-dropdown")
        self.assertContains(resp, "km-users-cols-dropdown")

        # Mass actions bar
        self.assertContains(resp, "km-users-bulk-bar")

        # Filter drawer & confirmation modal
        self.assertContains(resp, "km-users-filter-drawer")
        self.assertContains(resp, "km-users-confirm-modal")

        # Static assets
        self.assertContains(resp, "kidsmap_users.css")
        self.assertContains(resp, "kidsmap_users.js")

    def test_user_cells_formatting(self):
        url = reverse("admin:catalog_siteregistereduser_changelist")
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)

        # Profile cells
        self.assertContains(resp, "Leyla Aliyeva")
        self.assertContains(resp, "active@example.com")
        self.assertContains(resp, "@active_site_user")
        self.assertContains(resp, "Farid Mammadov")
        self.assertContains(resp, "inactive@example.com")

        # Status chips
        self.assertContains(resp, "km-u-status--active")
        self.assertContains(resp, "km-u-status--inactive")

        # Phone
        self.assertContains(resp, "+994509998877")

    def test_user_quick_toggle_active_api(self):
        user = self.inactive_user
        toggle_url = reverse("admin:catalog_siteregistereduser_toggle_active", args=[user.pk])

        # Ajax request to toggle
        resp = self.client.get(toggle_url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["success"])
        self.assertTrue(data["is_active"])

        user.refresh_from_db()
        self.assertTrue(user.is_active)

        # Toggle back
        resp2 = self.client.get(toggle_url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(resp2.status_code, 200)
        data2 = resp2.json()
        self.assertTrue(data2["success"])
        self.assertFalse(data2["is_active"])

        user.refresh_from_db()
        self.assertFalse(user.is_active)

    def test_bulk_actions_activate_and_deactivate(self):
        changelist_url = reverse("admin:catalog_siteregistereduser_changelist")

        # Bulk activate
        resp_act = self.client.post(changelist_url, {
            "action": "activate_users",
            "_selected_action": [self.inactive_user.pk],
        })
        self.assertIn(resp_act.status_code, (200, 302))
        self.inactive_user.refresh_from_db()
        self.assertTrue(self.inactive_user.is_active)

        # Bulk deactivate
        resp_deact = self.client.post(changelist_url, {
            "action": "deactivate_users",
            "_selected_action": [self.inactive_user.pk],
        })
        self.assertIn(resp_deact.status_code, (200, 302))
        self.inactive_user.refresh_from_db()
        self.assertFalse(self.inactive_user.is_active)

    def test_search_empty_state(self):
        url = reverse("admin:catalog_siteregistereduser_changelist") + "?q=nonexistent_query_12345"
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Ничего не найдено")
        self.assertContains(resp, "Попробуйте изменить поисковый запрос или сбросить фильтры")


class TestKidsMapAdminDashboard(TestCase):
    """
    Tests for the redesigned KidsMap modern executive SaaS dashboard.
    Verifies KPIs, workspace domain hubs, quick actions, moderation states, and recent activity.
    """

    def setUp(self):
        self.superuser = get_user_model().objects.create_superuser(
            username="dash_admin",
            email="dash_admin@kidsmap.test",
            password="adminpassword123",
        )
        self.client.force_login(self.superuser)

    def test_dashboard_renders_successfully(self):
        resp = self.client.get(reverse("admin:index"))
        self.assertEqual(resp.status_code, 200)

        # Header and main container
        self.assertContains(resp, "Панель управления KidsMap")
        self.assertContains(resp, "km-dash-container")

        # KPI section
        self.assertContains(resp, "Метрики каталога")
        self.assertContains(resp, "Постоянных мест")
        self.assertContains(resp, "Опубликовано мест")
        self.assertContains(resp, "Мероприятий")
        self.assertContains(resp, "Специалистов")
        self.assertContains(resp, "Пользователей")

        # Quick Actions
        self.assertContains(resp, "Создать объявление")
        self.assertContains(resp, "Добавить мероприятие")
        self.assertContains(resp, "Добавить специалиста")
        self.assertContains(resp, "Перейти на сайт")

        # 4 Domain Workspace Hubs
        self.assertContains(resp, "Рабочие области каталога")
        self.assertContains(resp, "Каталог и контент")
        self.assertContains(resp, "Модерация и заявки")
        self.assertContains(resp, "Пользователи и доступ")
        self.assertContains(resp, "SEO, аудит и система")

    def test_dashboard_zero_moderation_state(self):
        resp = self.client.get(reverse("admin:index"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Всё проверено — нет объектов, ожидающих модерации")
        self.assertContains(resp, "Все объекты проверены")

    def test_dashboard_pending_moderation_state(self):
        category = Category.objects.create(name="Тест Категория")
        place = Place.objects.create(
            name="Новый кружок на модерации",
            category=category,
            status=Place.STATUS_PENDING,
        )
        review = PlaceReview.objects.create(
            place=place,
            author_name="Мария Иванова",
            rating=5,
            text="Прекрасное место для развития детей!",
            status=PlaceReview.STATUS_PENDING,
        )

        resp = self.client.get(reverse("admin:index"))
        self.assertEqual(resp.status_code, 200)

        # Attention alert
        self.assertContains(resp, "Требует внимания")
        self.assertContains(resp, "km-dash-pending-card")

        # Review alert preview
        self.assertContains(resp, "Отзывы ждут решения")
        self.assertContains(resp, "Мария Иванова")
        self.assertContains(resp, "Прекрасное место")
        self.assertContains(resp, reverse("admin:catalog_placereview_change", args=[review.pk]))

    def test_dashboard_recent_admin_actions(self):
        from django.contrib.admin.models import LogEntry, ADDITION
        from django.contrib.contenttypes.models import ContentType

        category = Category.objects.create(name="Спорт Категория")
        ct = ContentType.objects.get_for_model(Category)
        LogEntry.objects.create(
            user=self.superuser,
            content_type=ct,
            object_id=str(category.pk),
            object_repr="Спорт Категория",
            action_flag=ADDITION,
            change_message="Создан тестовый объект",
        )

        resp = self.client.get(reverse("admin:index"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Журнал последних действий")
        self.assertContains(resp, "Спорт Категория")
        self.assertContains(resp, "Создание")
