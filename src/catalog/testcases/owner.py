import json
from catalog.services.publication_forms import version_token
from catalog.models import VolunteerPlaceRevision
from pathlib import Path
from io import BytesIO, StringIO
from datetime import timedelta
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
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
from catalog.controllers.owner_places_controller import OwnerPlacesController
from catalog.repositories.django_repositories import DjangoOwnerTeamRepository
from catalog.services.owner_place_use_cases import resolve_owner_permission_scopes
from catalog.services.place_access import (
    PLACE_PERMISSION_EDIT,
    PLACE_PERMISSION_MANAGE_TEAM,
    PLACE_PERMISSION_MODERATE_REVIEWS,
    PLACE_PERMISSION_VIEW,
    PLACE_ROLE_EDITOR,
    PLACE_ROLE_MANAGER,
    PLACE_ROLE_MODERATOR,
    has_place_permission,
)
from catalog.testcases.tracking import TestGoogleAnalyticsEvents, TestSiteVisitMiddleware, TestTrackingController
from config.views import serve_media_file
User = get_user_model()

from catalog.testcases.utils import *

# Candidate fields are distinct from the approved Place projection.
def candidate_payload(place):
    return VolunteerPlaceRevision.objects.get(place=place).payload

# Historical cabinet entry point, kept alive as a permanent redirect.
LEGACY_OWNER_CABINET_URL = "/account/owner/"


class TestOwnershipWorkflow(TestCase):
    def setUp(self):
        self.place = create_quality_place(
            name="Ownership Place",
            name_ru="Кружок для привязки",
        )
        self.owner_user = User.objects.create_user(
            username="owner_role_user",
            email="owner-role@example.com",
            password="StrongPass123!!",
        )
        self.regular_user = User.objects.create_user(
            username="regular_role_user",
            email="regular-role@example.com",
            password="StrongPass123!!",
        )
        self.moderator = User.objects.create_superuser(
            username="moderator_admin",
            email="moderator@example.com",
            password="StrongPass123!!",
        )

        UserProfile.objects.create(user=self.owner_user)
        UserProfile.objects.create(user=self.regular_user)

    def test_owner_can_submit_place_ownership_request(self):
        self.client.login(username="owner_role_user", password="StrongPass123!!")
        response = self.client.post(
            reverse("request_place_ownership", args=[self.place.id]),
            data={"note": "Я представитель кружка"},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(PlaceOwnershipRequest.objects.count(), 1)
        ownership_request = PlaceOwnershipRequest.objects.first()
        self.assertEqual(ownership_request.applicant, self.owner_user)
        self.assertEqual(ownership_request.place, self.place)
        self.assertEqual(ownership_request.status, PlaceOwnershipRequest.STATUS_PENDING)
        self.assertEqual(PlaceOwnershipRequestAudit.objects.filter(ownership_request=ownership_request).count(), 1)
        self.assertContains(response, '"name": "claim_place_submit"')
        self.assertContains(response, f'"place_id": {self.place.id}')

    def test_legacy_owner_cabinet_url_redirects_to_places_dashboard(self):
        self.client.login(username="owner_role_user", password="StrongPass123!!")
        response = self.client.get(LEGACY_OWNER_CABINET_URL)

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.url, reverse("owner_places_dashboard"))

    def test_legacy_owner_cabinet_url_ignores_legacy_claim_search_and_redirects(self):
        Place.objects.create(
            name="Another Place",
            name_ru="Другой кружок",
            category="TECH",
            is_active=True,
        )
        self.client.login(username="owner_role_user", password="StrongPass123!!")
        response = self.client.get(LEGACY_OWNER_CABINET_URL, data={"claim_q": "Другой"})

        self.assertEqual(response.status_code, 301)
        self.assertEqual(response.url, f"{reverse('owner_places_dashboard')}?claim_q=%D0%94%D1%80%D1%83%D0%B3%D0%BE%D0%B9")

    @override("ru")
    def test_legacy_owner_cabinet_url_does_not_render_legacy_request_sections(self):
        PlaceOwnershipRequest.objects.create(
            place=self.place,
            applicant=self.owner_user,
            status=PlaceOwnershipRequest.STATUS_PENDING,
            note="Ожидает",
        )
        PlaceOwnershipRequest.objects.create(
            place=self.place,
            applicant=self.owner_user,
            status=PlaceOwnershipRequest.STATUS_APPROVED,
            note="Принято",
        )
        PlaceOwnershipRequest.objects.create(
            place=self.place,
            applicant=self.owner_user,
            status=PlaceOwnershipRequest.STATUS_REJECTED,
            note="Отклонено",
        )

        self.client.login(username="owner_role_user", password="StrongPass123!!")
        response = self.client.get(f"/ru{LEGACY_OWNER_CABINET_URL}", follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Заявки на рассмотрении")
        self.assertNotContains(response, "Принятые заявки")
        self.assertNotContains(response, "Отклоненные заявки")
        self.assertNotContains(response, "Создать заявку на управление карточкой")
        self.assertContains(response, "Мои места")

    def test_regular_user_can_submit_place_ownership_request(self):
        self.client.login(username="regular_role_user", password="StrongPass123!!")
        response = self.client.post(
            reverse("request_place_ownership", args=[self.place.id]),
            data={"note": "Хочу управлять карточкой"},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(PlaceOwnershipRequest.objects.count(), 1)
        ownership_request = PlaceOwnershipRequest.objects.first()
        self.assertEqual(ownership_request.applicant, self.regular_user)
        self.assertEqual(ownership_request.status, PlaceOwnershipRequest.STATUS_PENDING)
        self.assertContains(response, '"name": "claim_place_submit"')

    def test_approve_request_assigns_place_owner_and_writes_audit(self):
        ownership_request = PlaceOwnershipRequest.objects.create(
            place=self.place,
            applicant=self.regular_user,
            note="Подтверждаю права на кружок",
        )

        ownership_request.apply_moderation(
            moderator=self.moderator,
            new_status=PlaceOwnershipRequest.STATUS_APPROVED,
            note="Проверено",
        )
        ownership_request.refresh_from_db()
        self.place.refresh_from_db()

        self.assertEqual(ownership_request.status, PlaceOwnershipRequest.STATUS_APPROVED)
        self.assertEqual(ownership_request.moderated_by, self.moderator)
        self.assertEqual(self.place.owner, self.regular_user)
        self.assertEqual(PlaceOwnershipRequestAudit.objects.filter(ownership_request=ownership_request).count(), 2)
        latest_audit = PlaceOwnershipRequestAudit.objects.filter(ownership_request=ownership_request).first()
        self.assertEqual(latest_audit.action, PlaceOwnershipRequestAudit.ACTION_APPROVED)

    def test_reject_request_keeps_place_unassigned_and_writes_audit(self):
        ownership_request = PlaceOwnershipRequest.objects.create(
            place=self.place,
            applicant=self.owner_user,
            note="Подтверждаю права на кружок",
        )

        ownership_request.apply_moderation(
            moderator=self.moderator,
            new_status=PlaceOwnershipRequest.STATUS_REJECTED,
            note="Недостаточно подтверждений",
        )
        ownership_request.refresh_from_db()
        self.place.refresh_from_db()

        self.assertEqual(ownership_request.status, PlaceOwnershipRequest.STATUS_REJECTED)
        self.assertIsNone(self.place.owner)
        self.assertEqual(PlaceOwnershipRequestAudit.objects.filter(ownership_request=ownership_request).count(), 2)
        latest_audit = PlaceOwnershipRequestAudit.objects.filter(ownership_request=ownership_request).first()
        self.assertEqual(latest_audit.action, PlaceOwnershipRequestAudit.ACTION_REJECTED)


class TestOwnerPhoneValidation(TestCase):
    def test_owner_place_create_form_normalizes_azerbaijan_phone(self):
        form = OwnerPlaceCreateForm()
        form.cleaned_data = {"phone1": "055 123 45 67"}

        self.assertEqual(form.clean_phone1(), "+994551234567")

    def test_owner_place_create_form_rejects_possible_but_invalid_azerbaijan_phone(self):
        form = OwnerPlaceCreateForm()
        form.cleaned_data = {"phone1": "+994 66 666 66 66"}

        with self.assertRaises(ValidationError) as caught:
            form.clean_phone1()
        self.assertEqual(caught.exception.code, "invalid_phone")

    def test_owner_place_create_form_accepts_explicit_international_phone(self):
        form = OwnerPlaceCreateForm()
        form.cleaned_data = {"phone1": "+1 202 555 0100"}

        self.assertEqual(form.clean_phone1(), "+12025550100")

    def test_owner_place_create_form_rejects_truncated_or_excessively_long_phone(self):
        form = OwnerPlaceCreateForm()
        for raw in ("+994 13 104 56 49", "+1 310 456 49180000", "not a phone"):
            with self.subTest(raw=raw):
                form.cleaned_data = {"phone1": raw}
                with self.assertRaises(ValidationError):
                    form.clean_phone1()

class TestOwnerPlaceManagementAndPermissions(TestCase):
    def setUp(self):
        self.manager_user = User.objects.create_user(
            username="owner_manager",
            email="manager@example.com",
            password="StrongPass123!!",
        )
        self.editor_user = User.objects.create_user(
            username="owner_editor",
            email="editor@example.com",
            password="StrongPass123!!",
        )
        self.moderator_user = User.objects.create_user(
            username="owner_moderator",
            email="moderator-role@example.com",
            password="StrongPass123!!",
        )
        self.regular_user = User.objects.create_user(
            username="regular_for_owner_pages",
            email="regular-owner-pages@example.com",
            password="StrongPass123!!",
        )

        UserProfile.objects.create(user=self.manager_user)
        UserProfile.objects.create(user=self.editor_user)
        UserProfile.objects.create(user=self.moderator_user)
        UserProfile.objects.create(user=self.regular_user)

        self.manager_place = Place.objects.create(
            name="Manager Place",
            name_ru="Кружок менеджера",
            category="EDU",
            owner=self.manager_user,
            is_active=False,
            rating_avg=4.7,
            rating_count=10,
            likes_count=25,
        )
        self.editor_place = Place.objects.create(
            name="Editor Place",
            name_ru="Кружок редактора",
            category="TECH",
            owner=self.editor_user,
            is_active=False,
        )
        self.moderator_place = Place.objects.create(
            name="Moderator Place",
            name_ru="Кружок модератора",
            category="MUS",
            owner=self.moderator_user,
            is_active=True,
        )

    def _image_upload(self, name: str) -> SimpleUploadedFile:
        from PIL import Image

        image_bytes = BytesIO()
        Image.new("RGB", (32, 24), "#2f8f5b").save(image_bytes, format="PNG")
        return SimpleUploadedFile(name, image_bytes.getvalue(), content_type="image/png")

    def _oversized_image_upload(self, name: str) -> SimpleUploadedFile:
        return SimpleUploadedFile(name, b"x" * (15 * 1024 * 1024 + 1), content_type="image/png")

    def test_owner_manager_can_open_places_dashboard(self):
        self.manager_place.status = Place.STATUS_DRAFT
        self.manager_place.save(update_fields=["status", "updated_at"])
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.get(reverse("owner_places_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Кружок менеджера")
        self.assertContains(response, "Redaktəni davam et")
        self.assertContains(response, reverse("owner_place_edit", args=[self.manager_place.id]))

    def test_owner_can_open_published_place_for_editing(self):
        self.manager_place.lat, self.manager_place.lng = 40.4093, 49.8671
        self.manager_place.save(update_fields=["lat", "lng"])
        self.manager_place.status = Place.STATUS_PUBLISHED
        self.manager_place.is_active = True
        self.manager_place.save(update_fields=["status", "is_active", "updated_at"])
        self.client.login(username="owner_manager", password="StrongPass123!!")

        dashboard_response = self.client.get(reverse("owner_places_dashboard"))
        edit_response = self.client.get(reverse("owner_place_edit", args=[self.manager_place.id]))

        self.assertEqual(edit_response.status_code, 200)
        self.assertContains(
            dashboard_response,
            reverse("owner_place_edit", args=[self.manager_place.id]),
        )

    def test_owner_can_resubmit_published_place_for_moderation(self):
        self.manager_place = create_ready_place(
            owner=self.manager_user,
            name="Manager Place",
            name_ru="Кружок менеджера",
        )
        PlaceOwnershipRequest.objects.create(
            place=self.manager_place,
            applicant=self.manager_user,
            status=PlaceOwnershipRequest.STATUS_APPROVED,
        )
        self.client.login(username="owner_manager", password="StrongPass123!!")
        from catalog.services import publication
        revision = publication.propose(actor=self.manager_user, target_type='place', target_id=self.manager_place.pk,
            patch={'description_az': self.manager_place.description_az + ' Yeni məlumat.'},
            schema_version=publication.SCHEMA_VERSION, expected_version=self.manager_place.content_version,
            revision_version=0, submit=False, explicit_save=True)

        response = self.client.post(
            reverse("owner_place_submit_review", args=[self.manager_place.id]),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.manager_place.refresh_from_db()
        self.assertEqual(self.manager_place.status, Place.STATUS_PUBLISHED)
        self.assertTrue(self.manager_place.is_active)
        revision.refresh_from_db()
        self.assertEqual(revision.status, 'pending')
        self.assertEqual(revision.author_id, self.manager_user.pk)
        self.assertEqual(revision.version, 2)
        self.assertTrue(
            PlaceOwnershipRequest.objects.filter(
                place=self.manager_place,
                applicant=self.manager_user,
                status=PlaceOwnershipRequest.STATUS_APPROVED,
            ).exists()
        )

    def test_owner_cannot_open_another_owners_place_for_editing(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")

        response = self.client.get(
            reverse("owner_place_edit", args=[self.editor_place.id]),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.redirect_chain[-1][0], reverse("owner_places_dashboard"))
        self.assertNotContains(response, reverse("owner_place_edit", args=[self.editor_place.id]))

    def test_owner_edit_page_shows_current_photo_preview(self):
        self.editor_place.photo = self._image_upload("preview-main.png")
        self.editor_place.save(update_fields=["photo"])

        self.client.login(username="owner_editor", password="StrongPass123!!")
        response = self.client.get(reverse("owner_place_edit", args=[self.editor_place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.editor_place.photo.url)
        self.assertContains(response, "data-permanent-place-form")
        self.assertContains(response, 'data-place-section="4"')
        self.assertContains(response, 'data-pc-save-status')
        self.assertContains(response, 'name="photo-clear"')
        self.assertContains(response, "owner_place_continuous.js")
        self.assertNotContains(response, 'name="cover_photo"')


    def test_owner_edit_page_rehydrates_saved_pricing_plans(self):
        self.editor_place.pricing_plans = [
            {
                "lesson_format": "individual",
                "payment_type": "per_lesson",
                "price": "40.00",
                "currency": "AZN",
                "title_ru": "Индивидуальный",
                "is_active": True,
                "sort_order": 0,
            },
        ]
        self.editor_place.save(update_fields=["pricing_plans"])

        self.client.login(username="owner_editor", password="StrongPass123!!")
        response = self.client.get(reverse("owner_place_edit", args=[self.editor_place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Индивидуальный")
        self.assertContains(response, "&quot;price&quot;: &quot;40.00&quot;", html=False)
        self.assertContains(response, "owner_place_continuous.js")
        self.assertContains(response, "data-tariff-input")

    @override("ru")
    def test_owner_edit_shows_pricing_validation_error_and_keeps_saved_plans(self):
        existing_plans = [
            {
                "lesson_format": "group",
                "payment_type": "per_month",
                "price": "120.00",
                "currency": "AZN",
                "is_active": True,
                "sort_order": 0,
            },
        ]
        self.editor_place.pricing_plans = existing_plans
        self.editor_place.save(update_fields=["pricing_plans"])

        self.client.login(username="owner_editor", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_edit", args=[self.editor_place.id]),
            data={
                     "publication_token": version_token(self.editor_place),
                "form_action": "save_draft",
                "name_az": "Tarif testi",
                "category": "TECH",
                "pricing_plans": json.dumps([
                    {
                        "lesson_format": "group",
                        "payment_type": "package",
                        "price": "90",
                    },
                ]),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.wsgi_request.LANGUAGE_CODE, "ru")
        self.assertContains(response, "Тариф 1:")
        self.assertContains(response, "Количество и единица должны быть указаны вместе.")
        self.editor_place.refresh_from_db()
        self.assertEqual(len(self.editor_place.pricing_plans), 1)
        self.assertEqual(self.editor_place.pricing_plans[0]["price"], "120.00")

    def test_owner_editor_can_save_incomplete_edit_as_draft(self):
        self.editor_place.name_az = "Redakte qaralama"
        self.editor_place.description_az = "Ilkin tesvir"
        self.editor_place.category_id = "EDU"
        self.editor_place.status = Place.STATUS_DRAFT
        self.editor_place.is_active = False
        self.editor_place.photo = self._image_upload("draft-edit.png")
        self.editor_place.save()

        self.client.login(username="owner_editor", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_edit", args=[self.editor_place.id]),
            data={
                     "publication_token": version_token(self.editor_place),
                "form_action": "save_draft",
                "name_ru": "",
                "name_az": "Redakte qaralama",
                "name_en": "",
                "description_ru": "",
                "description_az": "Yenilenmis qaralama tesviri",
                "description_en": "",
                "category": "EDU",
                "subcategory": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "",
                "metro": "",
                "address": "",
                "lat": "",
                "lng": "",
                "phone1": "",
                "instagram": "",
                "website": "",
                "schedule": "",
                "lesson_duration_minutes": "",
                "price_per_lesson": "",
                "price_per_month": "",
                "price_per_8_lessons": "",
                "extra_conditions": "",
                "additional_info": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.editor_place.refresh_from_db()
        self.assertEqual(self.editor_place.name_az, "Redakte qaralama")
        self.assertEqual(candidate_payload(self.editor_place)["description_az"], "Yenilenmis qaralama tesviri")
        self.assertEqual(self.editor_place.status, Place.STATUS_DRAFT)
        self.assertEqual(VolunteerPlaceRevision.objects.get(place=self.editor_place).status, "draft")

    def test_owner_editor_can_save_draft_and_exit_to_dashboard(self):
        self.editor_place.name_az = "Redakte qaralama"
        self.editor_place.description_az = "Ilkin tesvir"
        self.editor_place.category_id = "EDU"
        self.editor_place.status = Place.STATUS_DRAFT
        self.editor_place.is_active = False
        self.editor_place.save()

        self.client.login(username="owner_editor", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_edit", args=[self.editor_place.id]),
            data={
                     "publication_token": version_token(self.editor_place),
                "form_action": "save_draft_exit",
                "name_ru": "",
                "name_az": "Redakte qaralama cixis",
                "name_en": "",
                "description_ru": "",
                "description_az": "Yenilenmis cixis qaralamasi",
                "description_en": "",
                "category": "EDU",
                "subcategory": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "",
                "metro": "",
                "address": "",
                "lat": "",
                "lng": "",
                "phone1": "",
                "instagram": "",
                "website": "",
                "schedule": "",
                "lesson_duration_minutes": "",
                "price_per_lesson": "",
                "price_per_month": "",
                "price_per_8_lessons": "",
                "extra_conditions": "",
                "additional_info": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("owner_places_dashboard"))
        self.editor_place.refresh_from_db()
        self.assertEqual(candidate_payload(self.editor_place)["name_az"], "Redakte qaralama cixis")
        self.assertEqual(candidate_payload(self.editor_place)["description_az"], "Yenilenmis cixis qaralamasi")
        self.assertEqual(self.editor_place.status, Place.STATUS_DRAFT)
        self.assertEqual(VolunteerPlaceRevision.objects.get(place=self.editor_place).status, "draft")

    def test_owner_edit_page_hides_public_link_for_inactive_place(self):
        self.client.login(username="owner_editor", password="StrongPass123!!")
        response = self.client.get(reverse("owner_place_edit", args=[self.editor_place.id]))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Открыть страницу кружка")
        self.assertContains(response, "pc-nav")

    def test_owner_dashboard_draft_card_name_is_not_public_link(self):
        self.client.login(username="owner_editor", password="StrongPass123!!")
        response = self.client.get(reverse("owner_places_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, f'href="{self.editor_place.get_absolute_url()}"', html=False)
        self.assertContains(response, self.editor_place.name_i18n())

    @override_settings(GOOGLE_MAPS_API_KEY="")
    def test_owner_create_page_renders_map_picker(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.get(reverse("owner_place_create"), {"type": "permanent"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-owner-map-picker")
        self.assertContains(response, "pc-section")
        self.assertContains(response, "AZ")
        self.assertContains(response, 'name="lat"', html=False)
        self.assertContains(response, 'name="lng"', html=False)
        self.assertContains(response, "data-permanent-place-form")
        self.assertContains(response, "data-map-search-input")
        self.assertRegex(
            response.content.decode(),
            r'<input\b[^>]*data-map-search-input[^>]*aria-label="Ad və ya ünvanla axtarış"',
        )
        self.assertContains(response, "data-map-search")
        self.assertContains(response, "data-pc-errors")
        self.assertContains(response, "owner_place_map_picker.js")
        self.assertContains(response, "owner_place_continuous.js")
        self.assertNotContains(response, "unpkg.com/leaflet")
        self.assertContains(response, 'data-map-provider="unavailable"', html=False)
        self.assertNotContains(response, '<footer class="site-footer panel">', html=False)
        self.assertNotContains(response, "Фото для шапки")

    def test_owner_edit_saves_structured_schedule_and_creates_schedule_audit(self):
        self.editor_place.status = Place.STATUS_DRAFT
        self.editor_place.save(update_fields=["status", "updated_at"])
        self.client.login(username="owner_editor", password="StrongPass123!!")

        response = self.client.post(
            reverse("owner_place_edit", args=[self.editor_place.id]),
            data={
                "form_action": "save_draft",
                     "publication_token": version_token(self.editor_place),
                "name_ru": "Кружок редактора",
                "name_az": "Редактор dərnəyi",
                "name_en": "",
                "description_ru": "Описание редактора",
                "description_az": "Redaktor təsviri",
                "description_en": "",
                "category": "TECH",
                "subcategory": "",
                "age_from": "7",
                "age_to": "12",
                "price_from": "50",
                "price_to": "70",
                "region": "baku",
                "district": "baku_yasamal",
                "metro": "",
                "address": "Баку, Низами 10",
                "phone1": "+994501112233",
                "instagram": "",
                "website": "",
                "schedule": "",
                "structured_schedule": build_structured_schedule_payload(),
                "lesson_duration_minutes": "60",
                "price_per_lesson": "",
                "price_per_month": "",
                "price_per_8_lessons": "",
                "extra_conditions": "",
                "additional_info": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.editor_place.refresh_from_db()
        self.assertTrue(self.editor_place.schedule_days.filter(weekday="mon", is_closed=False).exists())
        revision = VolunteerPlaceRevision.objects.get(place=self.editor_place)
        self.assertEqual(revision.author_id, self.editor_user.pk)
        self.assertEqual(revision.base_content_version, self.editor_place.content_version)
        self.assertTrue(any(day['weekday'] == 'mon' and not day['is_closed'] for day in revision.base_snapshot['structured_schedule']))

    def test_owner_place_create_opens_listing_type_choice_first(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.get(reverse("owner_place_create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Nə əlavə etmək istəyirsiniz?")
        self.assertContains(response, "Daimi məkan")
        self.assertContains(response, "Tədbir əlavə et")
        self.assertContains(response, reverse("owner_event_create"))

    def test_owner_place_create_fresh_page_uses_unique_browser_draft_key(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")

        response_one = self.client.get(reverse("owner_place_create"), {"type": "permanent", "fresh": "1"})
        response_two = self.client.get(reverse("owner_place_create"), {"type": "permanent", "fresh": "1"})

        key_one = response_one.context["draft_client_key"]
        key_two = response_two.context["draft_client_key"]

        self.assertTrue(key_one.startswith("owner-place-create-"))
        self.assertTrue(key_two.startswith("owner-place-create-"))
        self.assertNotEqual(key_one, key_two)
        self.assertContains(response_one, f'data-draft-key="{key_one}"', html=False)
        self.assertContains(response_one, f'name="draft_client_key" value="{key_one}"', html=False)

    def test_owner_place_create_invalid_post_preserves_browser_draft_key(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        draft_key = "owner-place-create-test-session"

        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "draft_client_key": draft_key,
                "name_az": "",
                "category": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["draft_client_key"], draft_key)
        self.assertContains(response, f'data-draft-key="{draft_key}"', html=False)

    def test_owner_can_save_and_exit_create_draft_before_category_is_selected(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")

        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "form_action": "save_draft_exit",
                "name_az": "Erkən saxlanan qaralama",
                "category": "",
                "description_az": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "",
                "metro": "",
                "address": "",
                "phone1": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("owner_places_dashboard"))
        place = VolunteerPlaceRevision.objects.get(place__owner=self.manager_user, payload__name_az="Erkən saxlanan qaralama").place
        self.assertEqual(place.status, Place.STATUS_DRAFT)
        self.assertIsNotNone(place.category_id)

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    def test_owner_create_page_uses_google_maps_when_key_is_configured(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.get(reverse("owner_place_create"), {"type": "permanent"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "maps.googleapis.com/maps/api/js?key=test-key&libraries=places")
        self.assertContains(response, "kidsMapInitOwnerMapPickers")
        self.assertContains(response, 'data-map-provider="google"', html=False)
        self.assertContains(response, "data-map-search-input")
        self.assertNotContains(response, "unpkg.com/leaflet")
        self.assertContains(response, 'data-owner-map-sdk="google"', html=False)

    def test_owner_editor_can_edit_but_cannot_publish(self):
        self.client.login(username="owner_editor", password="StrongPass123!!")

        edit_response = self.client.post(
            reverse("owner_place_edit", args=[self.editor_place.id]),
            data={
                "form_action": "save_draft",
                     "publication_token": version_token(self.editor_place),
                "name_ru": "Кружок редактора обновлен",
                "name_az": "",
                "name_en": "",
                "description_ru": "Новое описание",
                "description_az": "",
                "description_en": "",
                "category": "TECH",
                "subcategory": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "",
                "metro": "",
                "address": "",
                "phone1": "",
                "instagram": "",
                "website": "",
                "schedule": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
            },
            follow=True,
        )
        self.assertEqual(edit_response.status_code, 200)
        self.editor_place.refresh_from_db()
        self.assertEqual(self.editor_place.name_ru, "Кружок редактора")
        self.assertEqual(candidate_payload(self.editor_place)["name_ru"], "Кружок редактора обновлен")

        publish_response = self.client.post(
            reverse("owner_place_publish", args=[self.editor_place.id]),
            follow=True,
        )
        self.assertEqual(publish_response.status_code, 200)
        self.editor_place.refresh_from_db()
        self.assertFalse(self.editor_place.is_active)

    def test_legacy_owner_profile_cannot_publish_draft_without_staff_permission(self):
        self.manager_place = create_ready_place(
            owner=self.manager_user,
            name="Manager Place",
            name_ru="Кружок менеджера",
            is_active=False,
            status=Place.STATUS_DRAFT,
            district='baku_yasamal', lat=None, lng=None,
        )
        PlaceOwnershipRequest.objects.create(
            place=self.manager_place,
            applicant=self.manager_user,
            status=PlaceOwnershipRequest.STATUS_APPROVED,
            request_kind=PlaceOwnershipRequest.KIND_PUBLICATION,
            note="Одобрено модератором",
        )
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_publish", args=[self.manager_place.id]),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.manager_place.refresh_from_db()
        self.assertFalse(self.manager_place.is_active)

    def test_owner_manager_cannot_publish_draft_without_approval(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_publish", args=[self.manager_place.id]),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.manager_place.refresh_from_db()
        self.assertFalse(self.manager_place.is_active)

    def test_staff_with_change_place_permission_can_publish_after_approval(self):
        from django.contrib.auth.models import Permission

        self.manager_place = create_ready_place(
            owner=self.manager_user,
            name="Staff Publish Place",
            name_ru="Карточка для служебной публикации",
            is_active=False,
            status=Place.STATUS_DRAFT,
            district='baku_yasamal', lat=40.4093, lng=49.8671,
        )
        PlaceOwnershipRequest.objects.create(
            place=self.manager_place,
            applicant=self.manager_user,
            status=PlaceOwnershipRequest.STATUS_APPROVED,
        )
        PlaceOwnershipRequest.objects.filter(place=self.manager_place).update(request_kind=PlaceOwnershipRequest.KIND_PUBLICATION)
        staff = User.objects.create_user(username="place_staff", password="StrongPass123!!", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="change_place"))
        self.client.login(username="place_staff", password="StrongPass123!!")

        response = self.client.post(reverse("owner_place_publish", args=[self.manager_place.id]), follow=True)

        self.assertEqual(response.status_code, 200)
        self.manager_place.refresh_from_db()
        self.assertTrue(self.manager_place.is_active)

    def test_owner_dashboard_shows_publish_hint_for_unapproved_draft(self):
        PlaceOwnershipRequest.objects.create(
            place=self.manager_place,
            applicant=self.manager_user,
            request_kind=PlaceOwnershipRequest.KIND_PUBLICATION,
            status=PlaceOwnershipRequest.STATUS_PENDING,
            note="Ожидает проверки",
        )
        self.client.login(username="owner_manager", password="StrongPass123!!")

        response = self.client.get(reverse("owner_places_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-publish-unavailable="1"')
        self.assertNotContains(response, 'owner-place-btn-primary')

    def test_owner_dashboard_shows_clear_moderation_statuses_on_cards(self):
        rejected_place = Place.objects.create(
            name="Rejected Place",
            name_ru="Отклоненный кружок",
            category="EDU",
            owner=self.manager_user,
            is_active=False,
        )
        approved_place = Place.objects.create(
            name="Approved Place",
            name_ru="Одобренный кружок",
            category="TECH",
            owner=self.manager_user,
            is_active=False,
        )

        PlaceOwnershipRequest.objects.create(
            place=self.manager_place,
            applicant=self.manager_user,
            request_kind=PlaceOwnershipRequest.KIND_PUBLICATION,
            status=PlaceOwnershipRequest.STATUS_PENDING,
            note="Ожидает проверки",
        )
        PlaceOwnershipRequest.objects.create(
            place=rejected_place,
            applicant=self.manager_user,
            request_kind=PlaceOwnershipRequest.KIND_PUBLICATION,
            status=PlaceOwnershipRequest.STATUS_REJECTED,
            moderation_note="Нужно добавить нормальное фото",
        )
        PlaceOwnershipRequest.objects.create(
            place=approved_place,
            applicant=self.manager_user,
            request_kind=PlaceOwnershipRequest.KIND_PUBLICATION,
            status=PlaceOwnershipRequest.STATUS_APPROVED,
            note="Одобрено",
        )

        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.get(reverse("owner_places_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "owner-place-fact-label")
        self.assertContains(response, "owner-status-badge-pending")
        self.assertContains(response, "owner-status-badge-approved")
        self.assertContains(response, "owner-status-badge-rejected")
        self.assertContains(response, "Нужно добавить нормальное фото")

    def test_owner_dashboard_shows_coordinates_and_map_readiness_statuses(self):
        self.manager_place.lat = 40.4093
        self.manager_place.lng = 49.8671
        self.manager_place.is_active = True
        self.manager_place.save(update_fields=["lat", "lng", "is_active", "updated_at"])
        Place.objects.create(
            name="Manager Draft Without Coordinates",
            name_ru="Черновик без координат",
            category="EDU",
            owner=self.manager_user,
            is_active=False,
            address="Улица без координат",
        )

        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.get(reverse("owner_places_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Koordinatlar var")
        self.assertContains(response, "Koordinatlar tələb olunur")
        self.assertContains(response, "Xəritə üçün hazırdır")

    def test_owner_manager_can_soft_delete_own_place(self):
        self.manager_place.lat, self.manager_place.lng = 40.4093, 49.8671
        self.manager_place.save(update_fields=["lat", "lng"])
        self.manager_place.is_active = True
        self.manager_place.save(update_fields=["is_active", "updated_at"])

        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_delete", args=[self.manager_place.id]),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.manager_place.refresh_from_db()
        self.assertIsNotNone(self.manager_place.deleted_at)
        self.assertEqual(self.manager_place.deleted_by, self.manager_user)
        self.assertFalse(self.manager_place.is_active)
        self.assertTrue(
            PlaceChangeAudit.objects.filter(
                place=self.manager_place,
                changed_by=self.manager_user,
                source=PlaceChangeAudit.SOURCE_OWNER_PANEL,
                field_name="deleted_at",
            ).exists()
        )

        dashboard_response = self.client.get(reverse("owner_places_dashboard"))
        self.assertEqual(dashboard_response.status_code, 200)
        self.assertNotContains(dashboard_response, "Кружок менеджера")

        public_response = self.client.get(reverse("place_detail_legacy", args=[self.manager_place.id]))
        self.assertEqual(public_response.status_code, 404)

    def test_owner_cannot_delete_place_of_another_owner(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_delete", args=[self.editor_place.id]),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Kart tapılmadı")
        self.editor_place.refresh_from_db()
        self.assertIsNone(self.editor_place.deleted_at)
        self.assertIsNone(self.editor_place.deleted_by)

    def test_owner_moderator_cannot_edit_place(self):
        self.client.login(username="owner_moderator", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_edit", args=[self.moderator_place.id]),
            data={
                "form_action": "save_draft",
                     "publication_token": version_token(self.moderator_place),
                "name_ru": "Изменение от модератора",
                "name_az": "",
                "name_en": "",
                "description_ru": "",
                "description_az": "",
                "description_en": "",
                "category": "MUS",
                "subcategory": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "",
                "metro": "",
                "address": "",
                "phone1": "",
                "instagram": "",
                "website": "",
                "schedule": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.moderator_place.refresh_from_db()
        self.assertEqual(self.moderator_place.name_ru, "Кружок модератора")
        self.assertEqual(candidate_payload(self.moderator_place)["name_ru"], "Изменение от модератора")

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    @patch("catalog.repositories.geocoding_repositories.GoogleMapsGeocodingRepository.geocode")
    def test_owner_manager_can_create_place_and_send_for_moderation(self, geocode_mock):
        geocode_mock.return_value = GeocodingPoint(lat=40.380000, lng=49.820000)
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "form_action": "save_and_publish",
                "name_ru": "Новая карточка владельца",
                "name_az": "Yeni owner karti",
                "name_en": "",
                "description_ru": "Описание новой карточки",
                "description_az": (
                    "Yeni owner karti ushaqlar ucun robototexnika dersleri, praktiki meshgeler, "
                    "muntezem cedvel ve valideynlerle aciq elaqe imkani teqdim edir."
                ),
                "description_en": "",
                "category": "EDU",
                "subcategory": "Английский язык",
                "age_from": "7",
                "age_to": "12",
                "price_from": "100",
                "price_to": "200",
                "pricing_plans": json.dumps([
                    {
                        "lesson_format": "group",
                        "payment_type": "per_month",
                        "price": "100",
                        "currency": "AZN",
                        "is_active": True,
                    }
                ]),
                "district": "Yasamal",
                "metro": "",
                "address": "Улица 1",
                "lat": "40.4", "lng": "49.8",
                "phone1": "+994501112233",
                "instagram": "",
                "website": "",
                "schedule": "Пн-Сб",
                "structured_schedule": build_structured_schedule_payload(),
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "moderation_note": "Новая карточка на проверку",
                "photo": self._image_upload("main.png"),
                "gallery_images": [
                    self._image_upload("g1.png"),
                    self._image_upload("g2.png"),
                    self._image_upload("g3.png"),
                    self._image_upload("g4.png"),
                ],
            },
        )

        self.assertEqual(
            response.status_code,
            302,
            response.context["form"].errors.as_text() if response.status_code != 302 else "",
        )
        self.assertEqual(response.headers["Location"], reverse("owner_places_dashboard"))

        place = VolunteerPlaceRevision.objects.get(place__owner=self.manager_user, payload__name_ru="Новая карточка владельца").place
        self.assertFalse(place.is_active)
        self.assertFalse(place.is_verified)
        self.assertEqual(place.name, "Yeni owner karti")
        self.assertEqual(PlacePhoto.objects.filter(place=place).count(), 0)
        self.assertEqual(len(candidate_payload(place)["gallery"]), 4)
        self.assertEqual(candidate_payload(place)["name_ru"], "Новая карточка владельца")
        self.assertEqual(VolunteerPlaceRevision.objects.get(place=place).status, "pending")
        self.assertEqual(place.owner_id, self.manager_user.pk)
        self.assertFalse(PlaceOwnershipRequest.objects.filter(place=place).exists())

    def test_owner_create_page_has_review_and_draft_actions(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")

        response = self.client.get(reverse("owner_place_create"), {"type": "permanent"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-pc-submit', html=False)
        self.assertContains(response, 'value="save_and_publish"', html=False)
        self.assertContains(response, 'data-pc-save-draft', html=False)
        self.assertContains(response, reverse('server_draft_collection'), html=False)
        self.assertContains(response, 'data-pc-errors', html=False)

    def test_owner_edit_publish_action_revalidates_required_fields_on_server(self):
        self.editor_place.status = Place.STATUS_DRAFT
        self.editor_place.photo = self._image_upload("saved-photo.png")
        self.editor_place.save()
        self.client.login(username="owner_editor", password="StrongPass123!!")

        response = self.client.post(
            reverse("owner_place_edit", args=[self.editor_place.id]),
            data={"publication_token": version_token(self.editor_place), "form_action": "save_and_publish"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("description_az", response.context["form"].errors)
        self.assertIn("phone1", response.context["form"].errors)
        self.editor_place.refresh_from_db()
        self.assertEqual(self.editor_place.status, Place.STATUS_DRAFT)

    def test_owner_manager_can_save_incomplete_place_as_draft(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "form_action": "save_draft",
                "name_az": "Yarımçıq qaralama",
                "category": "EDU",
                "description_az": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "",
                "metro": "",
                "address": "",
                "phone1": "",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        place = VolunteerPlaceRevision.objects.get(place__owner=self.manager_user, payload__name_az="Yarımçıq qaralama").place
        self.assertEqual(place.status, Place.STATUS_DRAFT)
        self.assertFalse(place.is_active)
        self.assertFalse(place.is_verified)
        self.assertFalse(PlaceOwnershipRequest.objects.filter(place=place, applicant=self.manager_user).exists())

    def test_owner_cannot_create_more_than_ten_places(self):
        for index in range(2, 11):
            Place.objects.create(
                name=f"Manager Place {index}",
                name_ru=f"Кружок менеджера {index}",
                category="EDU",
                owner=self.manager_user,
                is_active=False,
                status=Place.STATUS_DRAFT,
            )

        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.get(reverse("owner_place_create"), follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Limit dolub")
        self.assertContains(response, reverse("owner_place_create"))

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    @patch("catalog.repositories.geocoding_repositories.GoogleMapsGeocodingRepository.geocode")
    def test_owner_create_requires_selected_coordinates_before_saving(self, geocode_mock):
        geocode_mock.return_value = GeocodingPoint(lat=40.401, lng=49.801, formatted_address="Baku")

        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "name_ru": "Карточка с геокодированием",
                "name_az": "Geokodlasdirma karti",
                "name_en": "",
                "description_ru": "Описание новой карточки",
                "description_az": (
                    "Geokodlasdirma karti ushaqlar ucun robototexnika dersleri, praktiki meshgeler, "
                    "muntezem cedvel ve valideynlerle aciq elaqe imkani teqdim edir."
                ),
                "description_en": "",
                "category": "EDU",
                "subcategory": "Английский язык",
                "age_from": "7",
                "age_to": "12",
                "price_from": "100",
                "price_to": "200",
                "pricing_plans": json.dumps([{
                    "lesson_format": "group",
                    "payment_type": "per_month",
                    "price": "100",
                    "currency": "AZN",
                    "is_active": True,
                }]),
                "district": "Yasamal",
                "metro": "",
                "address": "Улица 5",
                "lat": "40.401", "lng": "49.801",
                "phone1": "+994501112233",
                "instagram": "",
                "website": "",
                "schedule": "Пн-Сб",
                "structured_schedule": build_structured_schedule_payload(),
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "moderation_note": "Проверка координат",
                "photo": self._image_upload("main-geocoded.png"),
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        revision = VolunteerPlaceRevision.objects.get(place__owner=self.manager_user, payload__name_ru="Карточка с геокодированием")
        self.assertEqual(revision.status, 'pending')
        self.assertEqual(revision.payload['lat'], 40.401)
        self.assertEqual(revision.payload['lng'], 49.801)
        self.assertIsNone(revision.place.lat)
        self.assertFalse(revision.place.is_active)
        geocode_mock.assert_not_called()


    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    @patch("catalog.repositories.geocoding_repositories.GoogleMapsGeocodingRepository.geocode")
    def test_owner_manager_cannot_submit_a_place_without_coordinates(self, geocode_mock):
        geocode_mock.return_value = None
        self.client.login(username="owner_manager", password="StrongPass123!!")

        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "name_ru": "Карточка без точки",
                "name_az": "Xeritesiz kart",
                "description_az": "Bu təsvir kifayət qədər uzundur və məkanın uşaqlar üçün proqramlarını, müəllimlərini və dərs cədvəlini izah edir.",
                "category": "EDU",
                "age_from": "7",
                "age_to": "12",
                "price_from": "100",
                "pricing_plans": json.dumps([{
                    "lesson_format": "group",
                    "payment_type": "per_month",
                    "price": "100",
                    "currency": "AZN",
                    "is_active": True,
                }]),
                "district": "Yasamal",
                "address": "Tapılmayan ünvan 5",
                "phone1": "+994501112233",
                "schedule": "Пн-Сб",
                "structured_schedule": build_structured_schedule_payload(),
                "photo": self._image_upload("missing-coordinates.png"),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("lat", response.context["form"].errors)
        self.assertNotIn("lng", response.context["form"].errors)
        self.assertIn("subcategory", response.context["form"].errors)
        self.assertFalse(Place.objects.filter(name_ru="Карточка без точки").exists())

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    @patch("catalog.repositories.geocoding_repositories.GoogleMapsGeocodingRepository.geocode")
    def test_owner_manager_create_place_keeps_manual_map_coordinates(self, geocode_mock):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "name_ru": "Карточка с ручной точкой",
                "name_az": "Xeritede el ile secilen kart",
                "name_en": "",
                "description_ru": "Описание новой карточки",
                "description_az": (
                    "Xeritede el ile secilen kart ushaqlar ucun yaradiciliq dersleri, praktiki meshgeler, "
                    "muntezem cedvel ve valideynlerle aciq elaqe imkani teqdim edir."
                ),
                "description_en": "",
                "category": "EDU",
                "subcategory": "Английский язык",
                "age_from": "6",
                "age_to": "10",
                "price_from": "80",
                "price_to": "140",
                "pricing_plans": json.dumps([{
                    "lesson_format": "group",
                    "payment_type": "per_month",
                    "price": "80",
                    "currency": "AZN",
                    "is_active": True,
                }]),
                "district": "baku_khatai",
                "metro": "",
                "address": "Улица с ручной точкой 8",
                "lat": "40.377700",
                "lng": "49.892200",
                "phone1": "+994501112233",
                "instagram": "",
                "website": "",
                "schedule": "Вт/Чт",
                "structured_schedule": build_structured_schedule_payload(),
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "moderation_note": "Проверка ручной точки",
                "photo": self._image_upload("main-manual-point.png"),
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        place = VolunteerPlaceRevision.objects.get(place__owner=self.manager_user, payload__name_ru="Карточка с ручной точкой").place
        self.assertIsNone(place.lat)
        self.assertIsNone(place.lng)
        self.assertEqual(candidate_payload(place)["lat"], 40.3777)
        self.assertEqual(candidate_payload(place)["lng"], 49.8922)
        geocode_mock.assert_not_called()
        revision = VolunteerPlaceRevision.objects.get(place=place)
        self.assertEqual(revision.author_id, self.manager_user.pk)
        self.assertIn("lat", revision.changed_fields)
        self.assertIsNone(revision.base_snapshot["lat"])

    def test_owner_place_create_rejects_more_than_ten_gallery_files(self):
        form = OwnerPlaceCreateForm(
            data={
                "name_ru": "Слишком много фото",
                "name_az": "Cox sekil",
                "name_en": "",
                "description_ru": "",
                "description_az": "Sekiller ucun tesvir",
                "description_en": "",
                "category": "EDU",
                "subcategory": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "",
                "metro": "",
                "address": "",
                "phone1": "",
                "instagram": "",
                "website": "",
                "schedule": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "moderation_note": "",
            },
            files=MultiValueDict(
                {
                    "gallery_images": [
                        self._image_upload("g1.png"),
                        self._image_upload("g2.png"),
                        self._image_upload("g3.png"),
                        self._image_upload("g4.png"),
                        self._image_upload("g5.png"),
                        self._image_upload("g6.png"),
                        self._image_upload("g7.png"),
                        self._image_upload("g8.png"),
                        self._image_upload("g9.png"),
                        self._image_upload("g10.png"),
                        self._image_upload("g11.png"),
                    ]
                }
            ),
        )

        self.assertFalse(form.is_valid())
        self.assertIn("gallery_images", form.errors)

    @override("ru")
    def test_owner_place_create_rejects_main_photo_larger_than_fifteen_mb(self):
        form = OwnerPlaceCreateForm(
            data={
                "name_ru": "Большое фото",
                "name_az": "Boyuk sekil",
                "name_en": "",
                "description_ru": "",
                "description_az": "Boyuk sekil ucun tesvir",
                "description_en": "",
                "category": "EDU",
                "subcategory": "",
                "age_from": "7",
                "age_to": "12",
                "price_from": "10",
                "price_to": "20",
                "district": "Yasamal",
                "metro": "",
                "address": "Улица 1",
                "phone1": "+994501112233",
                "instagram": "",
                "website": "",
                "schedule": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "moderation_note": "",
            },
            files=MultiValueDict({"photo": [self._oversized_image_upload("too-large.png")]}),
        )

        self.assertFalse(form.is_valid())
        self.assertIn("photo", form.errors)
        self.assertIn("15 МБ", form.errors["photo"][0])

    def test_owner_place_create_requires_structured_schedule_for_permanent_place(self):
        from catalog.testcases.utils import ensure_quality_subcategory
        base_data = {
            "name_ru": "",
            "name_az": "Is qrafiki teleb olunur",
            "name_en": "",
            "description_ru": "",
            "description_az": "Daimi mekan ucun is qrafiki mutleq secilmelidir. " * 4,
            "lat": "40.4", "lng": "49.8",
            "pricing_plans": json.dumps([{"product_type":"lesson", "price_kind":"on_request"}]),
            "description_en": "",
            "category": "EDU",
            "subcategory": str(ensure_quality_subcategory("EDU").pk),
            "age_from": "6",
            "age_to": "12",
            "price_from": "10",
            "price_to": "20",
            "region": "baku",
            "district": "Yasamal",
            "metro": "",
            "address": "Baki, Nizami kucesi 10",
            "phone1": "+994501112233",
            "instagram": "",
            "website": "",
            "schedule": "",
            "is_temporary": "",
            "temporary_start": "",
            "temporary_end": "",
            "moderation_note": "",
        }

        form = OwnerPlaceCreateForm(
            data=base_data,
            files=MultiValueDict({"photo": [self._image_upload("main.png")]}),
        )

        self.assertFalse(form.is_valid())
        self.assertIn("structured_schedule", form.errors)

        form = OwnerPlaceCreateForm(
            data={**base_data, "structured_schedule": build_structured_schedule_payload()},
            files=MultiValueDict({"photo": [self._image_upload("main-with-schedule.png")]}),
        )

        self.assertTrue(form.is_valid(), form.errors)

    def test_owner_submission_accepts_a_short_description_when_canonical_readiness_is_complete(self):
        from catalog.testcases.utils import ensure_quality_subcategory

        form = OwnerPlaceCreateForm(
            data={
                "name_ru": "",
                "name_az": "Qisa tesvirli mekan",
                "name_en": "",
                "description_ru": "",
                "description_az": "Qısa təsvir.",
                "description_en": "",
                "lat": "40.4",
                "lng": "49.8",
                "pricing_plans": json.dumps([{"product_type": "lesson", "price_kind": "on_request"}]),
                "category": "EDU",
                "subcategory": str(ensure_quality_subcategory("EDU").pk),
                "age_from": "6",
                "age_to": "12",
                "region": "baku",
                "district": "Yasamal",
                "metro": "",
                "address": "Baki, Nizami kucesi 10",
                "phone1": "+994501112233",
                "instagram": "",
                "website": "",
                "schedule": "",
                "structured_schedule": build_structured_schedule_payload(),
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "moderation_note": "",
            },
            files=MultiValueDict({"photo": [self._image_upload("short-description.png")]}),
        )

        self.assertTrue(form.is_valid(), form.errors)

    def test_owner_place_create_requires_description_in_azerbaijani(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "name_ru": "Карточка без описания",
                "name_az": "Tesvirsiz kart",
                "name_en": "",
                "description_ru": "",
                "description_az": "",
                "description_en": "",
                "category": "EDU",
                "subcategory": "Английский язык",
                "age_from": "7",
                "age_to": "12",
                "price_from": "100",
                "price_to": "200",
                "district": "Yasamal",
                "metro": "İnşaatçılar",
                "address": "Улица 1",
                "phone1": "+994501112233",
                "instagram": "",
                "website": "",
                "schedule": "Пн-Сб",
                "structured_schedule": build_structured_schedule_payload(),
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "moderation_note": "Проверка обязательного описания",
                "photo": self._image_upload("main-description-required.png"),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("description_az", response.context["form"].errors)
        self.assertFalse(Place.objects.filter(name_ru="Карточка без описания").exists())

    def test_owner_place_create_requires_point_when_region_cannot_be_resolved(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "name_ru": "Карточка без локации",
                "name_az": "Lokasiyasiz kart",
                "name_en": "",
                "description_ru": "Описание есть",
                "description_az": "Tesvir var",
                "description_en": "",
                "category": "EDU",
                "subcategory": "Английский язык",
                "age_from": "7",
                "age_to": "12",
                "price_from": "100",
                "price_to": "200",
                "district": "",
                "metro": "",
                "address": "Улица 1",
                "phone1": "+994501112233",
                "instagram": "",
                "website": "",
                "schedule": "Пн-Сб",
                "structured_schedule": build_structured_schedule_payload(),
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "moderation_note": "Проверка обязательной локации",
                "photo": self._image_upload("main-location-required.png"),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("region", response.context["form"].errors)
        self.assertIn("lat", response.context["form"].errors)
        self.assertNotIn("metro", response.context["form"].errors)
        self.assertFalse(Place.objects.filter(name_ru="Карточка без локации").exists())

    def test_owner_event_create_requires_start_and_end(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_event_create"),
            data={
                "name_az": "Tarixsiz tədbir",
                "description_az": "Tedbir tesviri var",
                "category": "EDU",
                "age_from": "7",
                "age_to": "12",
                "price_text": "100 AZN",
                "address": "Улица 1",
                "phone": "+994501112233",
                "start_datetime": "",
                "end_datetime": "",
                "moderation_note": "Проверка обязательных дат",
                "photo": self._image_upload("main-temporary-required.png"),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("event_date", response.context["form"].errors)
        self.assertIn("start_time_input", response.context["form"].errors)
        self.assertIn("end_time_input", response.context["form"].errors)
        self.assertContains(response, "Yeni tədbir yarat")
        self.assertFalse(Event.objects.filter(name_az="Tarixsiz tədbir").exists())

    def test_owner_event_create_prefills_related_place_from_schedule_editor(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")

        response = self.client.get(
            reverse("owner_event_create"),
            {"related_place": self.manager_place.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            str(response.context["form"].initial["related_place"]),
            str(self.manager_place.pk),
        )

    def test_owner_place_create_rejects_custom_metro_value(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "name_ru": "Карточка с невалидным метро",
                "name_az": "Metro xetasi olan kart",
                "name_en": "",
                "description_ru": "Описание есть",
                "description_az": "Tesvir var",
                "description_en": "",
                "category": "EDU",
                "subcategory": "Английский язык",
                "age_from": "7",
                "age_to": "12",
                "price_from": "100",
                "price_to": "200",
                "district": "Yasamal",
                "metro": "Произвольное значение",
                "address": "Улица 1",
                "phone1": "+994501112233",
                "instagram": "",
                "website": "",
                "schedule": "Пн-Сб",
                "structured_schedule": build_structured_schedule_payload(),
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "moderation_note": "Проверка списка метро",
                "photo": self._image_upload("main-metro-list-only.png"),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("metro", response.context["form"].errors)
        self.assertFalse(Place.objects.filter(name_ru="Карточка с невалидным метро").exists())

    def test_owner_place_create_requires_main_photo(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "name_ru": "Карточка без фото",
                "name_az": "Fotosuz kart",
                "name_en": "",
                "description_ru": "Описание есть",
                "description_az": "Tesvir var",
                "description_en": "",
                "category": "EDU",
                "subcategory": "Английский язык",
                "age_from": "7",
                "age_to": "12",
                "price_from": "100",
                "price_to": "200",
                "district": "Yasamal",
                "metro": "İnşaatçılar",
                "address": "Улица 1",
                "phone1": "+994501112233",
                "instagram": "",
                "website": "",
                "schedule": "Пн-Сб",
                "structured_schedule": build_structured_schedule_payload(),
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "moderation_note": "Проверка обязательного фото",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("photo", response.context["form"].errors)
        self.assertIn("pricing_plans", response.context["form"].errors)
        self.assertFalse(Place.objects.filter(name_ru="Карточка без фото").exists())

    def test_owner_place_create_requires_name_in_azerbaijani(self):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "name_ru": "Карточка без AZ названия",
                "name_az": "",
                "name_en": "",
                "description_ru": "Описание есть",
                "description_az": "Tesvir var",
                "description_en": "",
                "category": "EDU",
                "subcategory": "Английский язык",
                "age_from": "7",
                "age_to": "12",
                "price_from": "100",
                "price_to": "200",
                "district": "Yasamal",
                "metro": "İnşaatçılar",
                "address": "Улица 1",
                "phone1": "+994501112233",
                "instagram": "",
                "website": "",
                "schedule": "Пн-Сб",
                "structured_schedule": build_structured_schedule_payload(),
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "moderation_note": "Проверка обязательного AZ названия",
                "photo": self._image_upload("main-az-name-required.png"),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("name_az", response.context["form"].errors)
        self.assertNotIn("description_az", response.context["form"].errors)
        self.assertFalse(Place.objects.filter(name_ru="Карточка без AZ названия").exists())

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    @patch("catalog.repositories.geocoding_repositories.GoogleMapsGeocodingRepository.geocode")
    def test_owner_create_form_can_check_coordinates_before_saving(self, geocode_mock):
        geocode_mock.return_value = GeocodingPoint(lat=40.411111, lng=49.822222, formatted_address="Baku")

        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "address": "Улица 77",
                "district": "Yasamal",
                "metro": "İnşaatçılar",
                "form_action": "check_coordinates",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "40.411111")
        self.assertContains(response, "49.822222")
        self.assertFalse(Place.objects.filter(owner=self.manager_user, address="Улица 77").exists())
        geocode_mock.assert_called_once()

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    @patch("catalog.repositories.geocoding_repositories.GoogleMapsGeocodingRepository.geocode")
    def test_owner_create_form_prefers_manual_point_when_previewing_coordinates(self, geocode_mock):
        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_create"),
            data={
                "address": "Улица 77",
                "district": "Yasamal",
                "metro": "İnşaatçılar",
                "lat": "40.500000",
                "lng": "49.900000",
                "form_action": "check_coordinates",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "40.500000")
        self.assertContains(response, "49.900000")
        geocode_mock.assert_not_called()

    @override("ru")
    def test_owner_cannot_submit_incomplete_draft_for_moderation(self):
        self.client.login(username="owner_editor", password="StrongPass123!!")

        first_response = self.client.post(
            reverse("owner_place_submit_review", args=[self.editor_place.id]),
            follow=True,
        )
        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(first_response.wsgi_request.LANGUAGE_CODE, "ru")
        self.assertContains(first_response, "Перед отправкой на проверку исправьте")
        self.assertContains(first_response, 'Название: заполните название на азербайджанском.')
        self.assertContains(first_response, 'Описание: добавьте описание на азербайджанском.')
        self.assertContains(first_response, 'Телефон: укажите номер телефона.')
        self.assertContains(first_response, 'Фото: загрузите основное фото')
        self.assertContains(first_response, 'Точка на карте: выберите точку вручную')
        self.editor_place.refresh_from_db()
        self.assertNotEqual(self.editor_place.status, Place.STATUS_PENDING)
        self.assertEqual(
            PlaceOwnershipRequest.objects.filter(place=self.editor_place, applicant=self.editor_user).count(),
            0,
        )

    @override("ru")
    def test_regular_user_can_open_places_dashboard(self):
        self.client.login(username="regular_for_owner_pages", password="StrongPass123!!")
        response = self.client.get(reverse("owner_places_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Мои места")

    def test_regular_user_legacy_owner_cabinet_url_redirects_to_places_dashboard(self):
        self.client.login(username="regular_for_owner_pages", password="StrongPass123!!")
        response = self.client.get(LEGACY_OWNER_CABINET_URL, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.redirect_chain[-1][0], reverse("owner_places_dashboard"))
        self.assertNotContains(response, "Этот раздел доступен только для расширенного доступа команды.")

    @override("ru")
    def test_regular_user_can_open_place_create_flow(self):
        self.client.login(username="regular_for_owner_pages", password="StrongPass123!!")
        response = self.client.get(reverse("owner_place_create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Выбор типа объявления")

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    @patch("catalog.repositories.geocoding_repositories.GoogleMapsGeocodingRepository.geocode")
    def test_owner_edit_preserves_selected_coordinates_when_location_changes(self, geocode_mock):
        self.manager_place.address = "Старый адрес"
        self.manager_place.district = "Ясамал"
        self.manager_place.metro = "Иншаатчылар"
        self.manager_place.lat = 40.11
        self.manager_place.lng = 49.11
        self.manager_place.save(update_fields=["address", "district", "metro", "lat", "lng", "updated_at"])
        geocode_mock.return_value = GeocodingPoint(lat=40.55, lng=49.55, formatted_address="Baku")

        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_edit", args=[self.manager_place.id]),
            data={
                     "publication_token": version_token(self.manager_place),
                "name_ru": "Кружок менеджера",
                "name_az": "",
                "name_en": "",
                "description_ru": "Описание обновлено",
                "description_az": "",
                "description_en": "",
                "category": "EDU",
                "subcategory": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "Yasamal",
                "metro": "28 May",
                "address": "Новый адрес 10",
                "phone1": "",
                "instagram": "",
                "website": "",
                "schedule": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.manager_place.refresh_from_db()
        self.assertEqual(self.manager_place.lat, 40.11)
        self.assertEqual(self.manager_place.lng, 49.11)
        geocode_mock.assert_not_called()


    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    @patch("catalog.repositories.geocoding_repositories.GoogleMapsGeocodingRepository.geocode")
    def test_owner_edit_form_can_force_refresh_coordinates(self, geocode_mock):
        self.manager_place.address = "Тот же адрес"
        self.manager_place.district = "baku_narimanov"
        self.manager_place.metro = "Иншаатчылар"
        self.manager_place.lat = 40.4093
        self.manager_place.lng = 49.8671
        self.manager_place.save(update_fields=["address", "district", "metro", "lat", "lng", "updated_at"])
        geocode_mock.return_value = GeocodingPoint(lat=40.409264, lng=49.867092, formatted_address="Baku")

        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_edit", args=[self.manager_place.id]),
            data={
                     "publication_token": version_token(self.manager_place),
                "name_ru": "Кружок менеджера",
                "name_az": "",
                "name_en": "",
                "description_ru": "Описание без смены адреса",
                "description_az": "",
                "description_en": "",
                "category": "EDU",
                "subcategory": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "baku_narimanov",
                "metro": "İnşaatçılar",
                "address": "Тот же адрес",
                "phone1": "",
                "instagram": "",
                "website": "",
                "schedule": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
                "form_action": "refresh_coordinates",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.manager_place.refresh_from_db()
        self.assertEqual(self.manager_place.lat, 40.4093)
        self.assertEqual(self.manager_place.lng, 49.8671)
        if response.context and response.context.get('form'):
            self.assertFalse(response.context['form'].errors, response.context['form'].errors)
        geocode_mock.assert_called_once()
        self.assertEqual(candidate_payload(self.manager_place)['lat'], 40.409264)
        self.assertEqual(candidate_payload(self.manager_place)['lng'], 49.867092)
        self.assertContains(response, 'value="40.409264"')
        geocode_mock.assert_called_once()

    @override_settings(GOOGLE_MAPS_API_KEY="test-key")
    @patch("catalog.repositories.geocoding_repositories.GoogleMapsGeocodingRepository.geocode")
    def test_owner_edit_keeps_manual_map_coordinates_when_address_changes(self, geocode_mock):
        self.manager_place.address = "Старый адрес"
        self.manager_place.district = "Ясамал"
        self.manager_place.metro = "Иншаатчылар"
        self.manager_place.lat = 40.111111
        self.manager_place.lng = 49.111111
        self.manager_place.save(update_fields=["address", "district", "metro", "lat", "lng", "updated_at"])

        self.client.login(username="owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_edit", args=[self.manager_place.id]),
            data={
                     "publication_token": version_token(self.manager_place),
                "name_ru": "Кружок менеджера",
                "name_az": "",
                "name_en": "",
                "description_ru": "Описание с ручной точкой",
                "description_az": "",
                "description_en": "",
                "category": "EDU",
                "subcategory": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "baku_binagadi",
                "metro": "Gənclik",
                "address": "Новый адрес вручную 15",
                "lat": "40.455500",
                "lng": "49.833300",
                "phone1": "",
                "instagram": "",
                "website": "",
                "schedule": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.manager_place.refresh_from_db()
        self.assertEqual(self.manager_place.lat, 40.111111)
        self.assertEqual(self.manager_place.lng, 49.111111)
        self.assertEqual(candidate_payload(self.manager_place)['lat'], 40.4555)
        self.assertEqual(candidate_payload(self.manager_place)['lng'], 49.8333)
        geocode_mock.assert_not_called()

class TestOwnerTeamAndReviewModeration(TestCase):
    def setUp(self):
        self.owner_manager = User.objects.create_user(
            username="team_owner_manager",
            email="team-owner@example.com",
            password="StrongPass123!!",
        )
        self.team_member = User.objects.create_user(
            username="team_member_user",
            email="team-member@example.com",
            password="StrongPass123!!",
        )
        self.other_user = User.objects.create_user(
            username="team_other_user",
            email="team-other@example.com",
            password="StrongPass123!!",
        )
        UserProfile.objects.create(user=self.owner_manager)
        UserProfile.objects.create(user=self.team_member)
        UserProfile.objects.create(user=self.other_user)

        self.place = Place.objects.create(
            name="Team Place",
            name_ru="Кружок команды",
            category="EDU",
            owner=self.owner_manager,
            is_active=True,
        )
        self.second_place = Place.objects.create(
            name="Second Team Place",
            name_ru="Второй кружок команды",
            category="EDU",
            owner=self.owner_manager,
            is_active=True,
        )
        self.place_review = PlaceReview.objects.create(
            place=self.place,
            user=self.other_user,
            author_name="Тест",
            rating=4,
            text="Нормальный кружок",
            is_approved=True,
        )

    def test_owner_manager_can_create_team_invitation(self):
        self.client.login(username="team_owner_manager", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_team_invite"),
            data={"place": self.place.id, "email": "team-member@example.com", "role": PLACE_ROLE_MODERATOR},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        invitation = OwnerTeamInvitation.objects.get(place=self.place, email="team-member@example.com")
        self.assertEqual(invitation.status, OwnerTeamInvitation.STATUS_PENDING)
        self.assertEqual(invitation.role, PLACE_ROLE_MODERATOR)

    def test_user_can_accept_team_invitation(self):
        invitation = OwnerTeamInvitation.objects.create(
            place=self.place,
            owner=self.owner_manager,
            invited_by=self.owner_manager,
            email="team-member@example.com",
            role=PLACE_ROLE_MODERATOR,
        )

        self.client.login(username="team_member_user", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_team_accept_invitation", args=[invitation.id]),
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, OwnerTeamInvitation.STATUS_ACCEPTED)
        membership = OwnerTeamMembership.objects.get(place=self.place, member=self.team_member)
        self.assertTrue(membership.is_active)
        self.assertEqual(membership.role, PLACE_ROLE_MODERATOR)

    def test_team_moderator_can_moderate_reviews_but_cannot_edit_content(self):
        OwnerTeamMembership.objects.create(
            place=self.place,
            owner=self.owner_manager,
            member=self.team_member,
            role=PLACE_ROLE_MODERATOR,
            is_active=True,
            invited_by=self.owner_manager,
        )

        self.client.login(username="team_member_user", password="StrongPass123!!")
        reviews_response = self.client.get(reverse("owner_reviews_dashboard"))
        self.assertEqual(reviews_response.status_code, 200)
        self.assertNotContains(reviews_response, "Кружок команды")
        self.assertFalse(has_place_permission(user=self.team_member, place=self.place, permission_code='place.reviews.reply'))

        reject_response = self.client.post(
            reverse("owner_review_reject", args=[self.place_review.id]),
            follow=True,
        )
        self.assertEqual(reject_response.status_code, 403)
        self.place_review.refresh_from_db()
        self.assertTrue(self.place_review.is_approved)

        edit_response = self.client.post(
            reverse("owner_place_edit", args=[self.place.id]),
            data={
                     "publication_token": version_token(self.place),
                "name_ru": "Нельзя менять",
                "name_az": "",
                "name_en": "",
                "description_ru": "",
                "description_az": "",
                "description_en": "",
                "category": "EDU",
                "subcategory": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "",
                "metro": "",
                "address": "",
                "phone1": "",
                "instagram": "",
                "website": "",
                "schedule": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
            },
            follow=True,
        )
        self.assertEqual(edit_response.status_code, 200)
        self.place.refresh_from_db()
        self.assertEqual(self.place.name_ru, "Кружок команды")

    def test_membership_does_not_grant_access_to_another_place(self):
        OwnerTeamMembership.objects.create(
            place=self.place,
            owner=self.owner_manager,
            member=self.team_member,
            role=PLACE_ROLE_EDITOR,
            is_active=True,
            invited_by=self.owner_manager,
        )
        self.client.login(username="team_member_user", password="StrongPass123!!")

        allowed = self.client.get(reverse("owner_place_edit", args=[self.place.id]))
        denied = self.client.get(reverse("owner_place_edit", args=[self.second_place.id]), follow=True)

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(denied.status_code, 200)
        self.assertNotContains(denied, reverse("owner_place_edit", args=[self.second_place.id]))

    def test_owner_edit_creates_place_change_audit(self):
        # Task33 stores moderation provenance in the versioned candidate.
        self.place = create_ready_place(owner=self.owner_manager, name_ru="Кружок команды",
                                        district="baku_yasamal", lat=40.4093, lng=49.8671)
        self.client.login(username="team_owner_manager", password="StrongPass123!!")
        url = reverse("owner_place_edit", args=[self.place.id])
        rendered = self.client.get(url)
        self.assertEqual(rendered.status_code, 200)
        form = rendered.context['form']
        from django.forms import FileField
        data = {name: form[name].value() for name, field in form.fields.items()
                if not isinstance(field, FileField) and form[name].value() is not None}
        data.update(name_ru="Кружок команды обновлен", form_action="save_and_publish")
        response = self.client.post(url, data=data, follow=True)
        self.assertEqual(response.status_code, 200)
        self.place.refresh_from_db()
        self.assertEqual(self.place.name_ru, "Кружок команды")
        revision = VolunteerPlaceRevision.objects.get(place=self.place)
        self.assertEqual(revision.status, 'pending')
        self.assertEqual(revision.author_id, self.owner_manager.pk)
        self.assertEqual(revision.schema_version, 1)
        self.assertEqual(revision.base_content_version, self.place.content_version)
        self.assertEqual(revision.base_snapshot['name_ru'], "Кружок команды")
        self.assertIn('name_ru', revision.changed_fields)
        self.assertEqual(revision.payload['name_ru'], "Кружок команды обновлен")
        from catalog.services import publication
        reviewer = User.objects.create_superuser('owner_audit_reviewer', password='password')
        publication.review(actor=reviewer, revision_id=revision.pk, version=revision.version, approve=True)
        self.place.refresh_from_db(); revision.refresh_from_db()
        self.assertEqual(self.place.name_ru, "Кружок команды обновлен")
        self.assertEqual(revision.status, 'approved')
        self.assertEqual(revision.reviewed_by_id, reviewer.pk)


class TestPlaceScopedAccessIsolation(TestCase):
    """Access granted on one place must never reach another place.

    These guard the core invariant of the place-scoped access model: a team
    role is a grant on exactly one card, and a legacy owner-wide row that was
    never resolved to a card grants nothing at all.
    """

    def setUp(self):
        self.owner = User.objects.create_user(
            username="isolation_owner",
            email="isolation-owner@example.com",
            password="StrongPass123!!",
        )
        self.member = User.objects.create_user(
            username="isolation_member",
            email="isolation-member@example.com",
            password="StrongPass123!!",
        )
        self.reviewer = User.objects.create_user(
            username="isolation_reviewer",
            email="isolation-reviewer@example.com",
            password="StrongPass123!!",
        )

        self.granted_place = Place.objects.create(
            name="Granted Place",
            name_ru="Разрешённый кружок",
            category="EDU",
            owner=self.owner,
            is_active=True,
        )
        self.other_place = Place.objects.create(
            name="Other Place",
            name_ru="Другой кружок",
            category="EDU",
            owner=self.owner,
            is_active=True,
        )
        # Same owner, so an owner-wide grant would have covered both cards.
        self.membership = OwnerTeamMembership.objects.create(
            place=self.granted_place,
            owner=self.owner,
            member=self.member,
            role=PLACE_ROLE_MANAGER,
            is_active=True,
            invited_by=self.owner,
        )
        self.other_place_review = PlaceReview.objects.create(
            place=self.other_place,
            user=self.reviewer,
            author_name="Тест",
            rating=4,
            text="Отзыв о другом кружке",
            is_approved=True,
        )

    def _scopes(self):
        return resolve_owner_permission_scopes(
            user=self.member,
            team_repository=DjangoOwnerTeamRepository(),
        )

    def test_membership_grants_permissions_only_on_its_own_place(self):
        self.assertFalse(has_place_permission(user=self.member, place=self.granted_place, permission_code=PLACE_PERMISSION_MODERATE_REVIEWS))
        self.assertFalse(has_place_permission(user=self.member, place=self.granted_place, permission_code=PLACE_PERMISSION_MANAGE_TEAM))
        for permission in (
            PLACE_PERMISSION_VIEW,
            PLACE_PERMISSION_EDIT,
        ):
            self.assertTrue(
                has_place_permission(
                    user=self.member, place=self.granted_place, permission_code=permission
                ),
                msg=f"{permission} should be granted on the member's own place",
            )
            self.assertFalse(
                has_place_permission(
                    user=self.member, place=self.other_place, permission_code=permission
                ),
                msg=f"{permission} must not leak to another place of the same owner",
            )

    def test_resolved_scopes_contain_only_the_granted_place(self):
        place_ids = {scope.place_id for scope in self._scopes()}
        self.assertEqual(place_ids, {self.granted_place.id})

    def test_member_cannot_edit_another_place(self):
        self.client.login(username="isolation_member", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_place_edit", args=[self.other_place.id]),
            data={
                     "publication_token": version_token(self.other_place),
                "name_ru": "Захват чужой карточки",
                "name_az": "",
                "name_en": "",
                "description_ru": "",
                "description_az": "",
                "description_en": "",
                "category": "EDU",
                "subcategory": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "",
                "metro": "",
                "address": "",
                "phone1": "",
                "instagram": "",
                "website": "",
                "schedule": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.other_place.refresh_from_db()
        self.assertNotEqual(self.other_place.name_ru, "Захват чужой карточки")

    def test_member_cannot_moderate_reviews_of_another_place(self):
        self.client.login(username="isolation_member", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_review_reject", args=[self.other_place_review.id]),
            follow=True,
        )
        self.assertEqual(response.status_code, 403)
        self.other_place_review.refresh_from_db()
        self.assertTrue(self.other_place_review.is_approved)

    def test_member_cannot_invite_to_another_place(self):
        self.client.login(username="isolation_member", password="StrongPass123!!")
        response = self.client.post(
            reverse("owner_team_invite"),
            data={
                "place": self.other_place.id,
                "email": "outsider@example.com",
                "role": PLACE_ROLE_EDITOR,
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            OwnerTeamInvitation.objects.filter(
                place=self.other_place, email="outsider@example.com"
            ).exists()
        )

    def test_legacy_membership_without_place_grants_nothing(self):
        legacy_member = User.objects.create_user(
            username="isolation_legacy",
            email="isolation-legacy@example.com",
            password="StrongPass123!!",
        )
        OwnerTeamMembership.objects.create(
            place=None,
            owner=self.owner,
            member=legacy_member,
            role=PLACE_ROLE_MANAGER,
            is_active=True,
            invited_by=self.owner,
        )

        for place in (self.granted_place, self.other_place):
            for permission in (PLACE_PERMISSION_VIEW, PLACE_PERMISSION_EDIT, PLACE_PERMISSION_MANAGE_TEAM):
                self.assertFalse(
                    has_place_permission(user=legacy_member, place=place, permission_code=permission),
                    msg="an unresolved owner-wide membership must not grant access",
                )

        scopes = resolve_owner_permission_scopes(
            user=legacy_member,
            team_repository=DjangoOwnerTeamRepository(),
        )
        self.assertEqual(scopes, [])

    def test_deactivated_membership_stops_granting_access(self):
        self.membership.is_active = False
        self.membership.save(update_fields=["is_active"])

        self.assertFalse(
            has_place_permission(
                user=self.member, place=self.granted_place, permission_code=PLACE_PERMISSION_EDIT
            )
        )
        self.assertEqual(self._scopes(), [])


class TestLegacyTeamAccessBackfill(TestCase):
    """Migration 0093 converts only rows whose owner has exactly one place."""

    def setUp(self):
        from importlib import import_module

        # The module name starts with a digit, so it can only be imported by name.
        module = import_module("catalog.migrations.0093_backfill_place_scoped_team_access")
        self.backfill = module.backfill_place_scope

    def _apply(self):
        from django.apps import apps as global_apps

        self.backfill(global_apps, None)

    def test_membership_is_assigned_when_owner_has_exactly_one_place(self):
        owner = User.objects.create_user(username="bf_single", password="StrongPass123!!")
        member = User.objects.create_user(username="bf_single_member", password="StrongPass123!!")
        place = Place.objects.create(
            name="Single", name_ru="Одна карточка", category="EDU", owner=owner, is_active=True
        )
        membership = OwnerTeamMembership.objects.create(
            place=None, owner=owner, member=member, role=PLACE_ROLE_EDITOR, is_active=True
        )

        self._apply()

        membership.refresh_from_db()
        self.assertEqual(membership.place_id, place.id)

    def test_membership_is_left_alone_when_owner_has_several_places(self):
        owner = User.objects.create_user(username="bf_many", password="StrongPass123!!")
        member = User.objects.create_user(username="bf_many_member", password="StrongPass123!!")
        Place.objects.create(name="A", name_ru="А", category="EDU", owner=owner, is_active=True)
        Place.objects.create(name="B", name_ru="Б", category="EDU", owner=owner, is_active=True)
        membership = OwnerTeamMembership.objects.create(
            place=None, owner=owner, member=member, role=PLACE_ROLE_EDITOR, is_active=True
        )

        self._apply()

        membership.refresh_from_db()
        self.assertIsNone(membership.place_id)

    def test_membership_is_left_alone_when_owner_has_no_places(self):
        owner = User.objects.create_user(username="bf_none", password="StrongPass123!!")
        member = User.objects.create_user(username="bf_none_member", password="StrongPass123!!")
        membership = OwnerTeamMembership.objects.create(
            place=None, owner=owner, member=member, role=PLACE_ROLE_EDITOR, is_active=True
        )

        self._apply()

        membership.refresh_from_db()
        self.assertIsNone(membership.place_id)

    def test_soft_deleted_place_still_counts_as_ambiguity(self):
        owner = User.objects.create_user(username="bf_deleted", password="StrongPass123!!")
        member = User.objects.create_user(username="bf_deleted_member", password="StrongPass123!!")
        Place.objects.create(name="Live", name_ru="Живая", category="EDU", owner=owner, is_active=True)
        Place.objects.create(
            name="Gone",
            name_ru="Удалённая",
            category="EDU",
            owner=owner,
            is_active=False,
            deleted_at=timezone.now(),
        )
        membership = OwnerTeamMembership.objects.create(
            place=None, owner=owner, member=member, role=PLACE_ROLE_EDITOR, is_active=True
        )

        self._apply()

        membership.refresh_from_db()
        self.assertIsNone(membership.place_id)

    def test_existing_place_scoped_row_blocks_a_conflicting_assignment(self):
        owner = User.objects.create_user(username="bf_clash", password="StrongPass123!!")
        member = User.objects.create_user(username="bf_clash_member", password="StrongPass123!!")
        place = Place.objects.create(
            name="Clash", name_ru="Конфликт", category="EDU", owner=owner, is_active=True
        )
        OwnerTeamMembership.objects.create(
            place=place, owner=owner, member=member, role=PLACE_ROLE_MANAGER, is_active=True
        )
        legacy = OwnerTeamMembership.objects.create(
            place=None, owner=owner, member=member, role=PLACE_ROLE_EDITOR, is_active=True
        )

        self._apply()

        legacy.refresh_from_db()
        self.assertIsNone(legacy.place_id)

    def test_pending_invitation_is_assigned_for_single_place_owner(self):
        owner = User.objects.create_user(username="bf_inv", password="StrongPass123!!")
        place = Place.objects.create(
            name="Inv", name_ru="Приглашение", category="EDU", owner=owner, is_active=True
        )
        invitation = OwnerTeamInvitation.objects.create(
            place=None,
            owner=owner,
            invited_by=owner,
            email="invited@example.com",
            role=PLACE_ROLE_EDITOR,
            status=OwnerTeamInvitation.STATUS_PENDING,
        )

        self._apply()

        invitation.refresh_from_db()
        self.assertEqual(invitation.place_id, place.id)

    def test_backfilled_membership_grants_access_only_to_that_place(self):
        owner = User.objects.create_user(username="bf_scope", password="StrongPass123!!")
        member = User.objects.create_user(username="bf_scope_member", password="StrongPass123!!")
        place = Place.objects.create(
            name="Scoped", name_ru="Скоуп", category="EDU", owner=owner, is_active=True
        )
        OwnerTeamMembership.objects.create(
            place=None, owner=owner, member=member, role=PLACE_ROLE_MANAGER, is_active=True
        )

        self._apply()

        other_owner = User.objects.create_user(username="bf_scope_other", password="StrongPass123!!")
        elsewhere = Place.objects.create(
            name="Elsewhere", name_ru="Чужая", category="EDU", owner=other_owner, is_active=True
        )
        self.assertTrue(
            has_place_permission(user=member, place=place, permission_code=PLACE_PERMISSION_EDIT)
        )
        self.assertFalse(
            has_place_permission(user=member, place=elsewhere, permission_code=PLACE_PERMISSION_EDIT)
        )


class TestCreatedByIsAuditOnly(TestCase):
    """`Place.created_by` records who made the card and never grants standing rights.

    Management flows through `Place.owner` plus place-scoped memberships, so a
    handover moves control with ownership while the creation record stays put.
    """

    def setUp(self):
        self.creator = User.objects.create_user(
            username="audit_creator",
            email="audit-creator@example.com",
            password="StrongPass123!!",
        )
        self.new_owner = User.objects.create_user(
            username="audit_new_owner",
            email="audit-new-owner@example.com",
            password="StrongPass123!!",
        )
        self.moderator = User.objects.create_user(
            username="audit_moderator",
            email="audit-moderator@example.com",
            password="StrongPass123!!",
            is_staff=True,
        )
        from django.contrib.auth.models import Permission
        self.moderator.user_permissions.add(
            Permission.objects.get(content_type__app_label="catalog", codename="change_placeownershiprequest")
        )
        self.place = create_quality_place(
            owner=self.creator,
            created_by=self.creator,
            name="Audit Place",
            name_ru="Карточка создателя",
        )

    def _transfer_to_new_owner(self):
        ownership_request = PlaceOwnershipRequest.objects.create(
            place=self.place,
            applicant=self.new_owner,
            status=PlaceOwnershipRequest.STATUS_PENDING,
        )
        ownership_request.apply_moderation(
            moderator=self.moderator,
            new_status=PlaceOwnershipRequest.STATUS_APPROVED,
        )
        self.place.refresh_from_db()

    def test_creator_manages_the_new_place_through_ownership(self):
        self.assertEqual(self.place.owner, self.creator)
        for permission in (PLACE_PERMISSION_VIEW, PLACE_PERMISSION_EDIT, PLACE_PERMISSION_MANAGE_TEAM):
            self.assertTrue(
                has_place_permission(user=self.creator, place=self.place, permission_code=permission)
            )

        scopes = resolve_owner_permission_scopes(
            user=self.creator, team_repository=DjangoOwnerTeamRepository()
        )
        self.assertEqual({scope.place_id for scope in scopes}, {self.place.id})
        self.assertEqual({scope.source for scope in scopes}, {"direct"})

    def test_creator_loses_management_after_ownership_transfer(self):
        self._transfer_to_new_owner()

        self.assertEqual(self.place.owner, self.new_owner)
        for permission in (
            PLACE_PERMISSION_VIEW,
            PLACE_PERMISSION_EDIT,
            PLACE_PERMISSION_MANAGE_TEAM,
            PLACE_PERMISSION_MODERATE_REVIEWS,
        ):
            self.assertFalse(
                has_place_permission(user=self.creator, place=self.place, permission_code=permission),
                msg=f"created_by must not keep {permission} after a handover",
            )
        self.assertTrue(
            has_place_permission(
                user=self.new_owner, place=self.place, permission_code=PLACE_PERMISSION_EDIT
            )
        )

    def test_creator_cannot_edit_or_invite_after_transfer_over_http(self):
        self._transfer_to_new_owner()
        self.client.login(username="audit_creator", password="StrongPass123!!")

        edit_response = self.client.post(
            reverse("owner_place_edit", args=[self.place.id]),
            data={
                     "publication_token": version_token(self.place),
                "name_ru": "Правка бывшего создателя",
                "name_az": "",
                "name_en": "",
                "description_ru": "",
                "description_az": "",
                "description_en": "",
                "category": "EDU",
                "subcategory": "",
                "age_from": "",
                "age_to": "",
                "price_from": "",
                "price_to": "",
                "district": "",
                "metro": "",
                "address": "",
                "phone1": "",
                "instagram": "",
                "website": "",
                "schedule": "",
                "is_temporary": "",
                "temporary_start": "",
                "temporary_end": "",
            },
            follow=True,
        )
        self.assertEqual(edit_response.status_code, 200)
        self.place.refresh_from_db()
        self.assertNotEqual(self.place.name_ru, "Правка бывшего создателя")

        invite_response = self.client.post(
            reverse("owner_team_invite"),
            data={
                "place": self.place.id,
                "email": "someone@example.com",
                "role": PLACE_ROLE_EDITOR,
            },
            follow=True,
        )
        self.assertEqual(invite_response.status_code, 200)
        self.assertFalse(
            OwnerTeamInvitation.objects.filter(place=self.place, email="someone@example.com").exists()
        )

    def test_membership_is_suspended_after_transfer_without_granting_extra_rights(self):
        holder = User.objects.create_user(
            username="audit_member",
            email="audit-member@example.com",
            password="StrongPass123!!",
        )
        membership = OwnerTeamMembership.objects.create(
            place=self.place,
            owner=self.creator,
            member=holder,
            role=PLACE_ROLE_MODERATOR,
            is_active=True,
            invited_by=self.creator,
        )
        self._transfer_to_new_owner()
        # D03 suspends the old team; D07 also forbids business review moderation.
        membership.refresh_from_db()
        self.assertFalse(membership.is_active)
        self.assertFalse(
            has_place_permission(
                user=holder, place=self.place, permission_code=PLACE_PERMISSION_MODERATE_REVIEWS
            )
        )
        self.assertFalse(
            has_place_permission(user=holder, place=self.place, permission_code=PLACE_PERMISSION_VIEW)
        )
        # A moderator grant never included editing or team management.
        for permission in (PLACE_PERMISSION_EDIT, PLACE_PERMISSION_MANAGE_TEAM):
            self.assertFalse(
                has_place_permission(user=holder, place=self.place, permission_code=permission),
                msg=f"a moderator membership must not gain {permission} through a handover",
            )

    def test_created_by_is_unchanged_by_the_transfer(self):
        self._transfer_to_new_owner()

        self.assertEqual(self.place.created_by, self.creator)
        self.assertEqual(self.place.owner, self.new_owner)

    def test_creator_slot_is_released_after_transfer(self):
        controller = OwnerPlacesController.build_default()

        _, before = controller._has_place_capacity(user=self.creator)
        self.assertEqual(before, 1)

        self._transfer_to_new_owner()

        _, after = controller._has_place_capacity(user=self.creator)
        self.assertEqual(after, 0, "a handed-over card must stop occupying the creator's quota")
        _, new_owner_count = controller._has_place_capacity(user=self.new_owner)
        self.assertEqual(new_owner_count, 1)

    def test_unowned_card_stays_reachable_for_its_creator(self):
        orphan = Place.objects.create(
            name="Orphan",
            name_ru="Карточка без владельца",
            category="EDU",
            created_by=self.creator,
            owner=None,
        )
        self.assertTrue(
            has_place_permission(user=self.creator, place=orphan, permission_code=PLACE_PERMISSION_EDIT)
        )
        # ...but only for its creator, and only while nobody owns it.
        self.assertFalse(
            has_place_permission(user=self.new_owner, place=orphan, permission_code=PLACE_PERMISSION_EDIT)
        )
        orphan.owner = self.new_owner
        orphan.save(update_fields=["owner"])
        self.assertFalse(
            has_place_permission(user=self.creator, place=orphan, permission_code=PLACE_PERMISSION_EDIT)
        )
