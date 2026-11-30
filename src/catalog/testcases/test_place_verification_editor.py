from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override

from catalog.models import FunnelEvent, Place
from catalog.services.staff_roles import VOLUNTEER_GROUP


class PlaceVerificationEditorTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.editor = users.objects.create_superuser("verify-editor", password="fixture")
        self.volunteer = users.objects.create_user("verify-volunteer", password="fixture", is_staff=True)
        self.volunteer.groups.add(Group.objects.get_or_create(name=VOLUNTEER_GROUP)[0])
        self.client.force_login(self.editor)
        self.never = self.make_place("Never checked")
        self.old = self.make_place("Old check", last_verified_at=timezone.now() - timedelta(days=91))
        self.current = self.make_place("Recent check", last_verified_at=timezone.now() - timedelta(days=7))

    @staticmethod
    def make_place(name, **kwargs):
        return Place.objects.create(
            name=name, name_ru=name, name_en=name, name_az=name,
            category="EDU", status=Place.STATUS_PUBLISHED, is_active=True, **kwargs,
        )

    def test_changelist_filters_by_the_actual_verification_date(self):
        url = reverse("admin:catalog_place_changelist")
        for key, place in (("never", self.never), ("older_90d", self.old), ("fresh", self.current)):
            with self.subTest(key=key):
                response = self.client.get(url, {"verification_status": key})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(list(response.context["cl"].result_list), [place])
                self.assertContains(response, "field-last_verified_at_display")

    @override_settings(LOCAL_ANALYTICS_STORAGE_ENABLED=True)
    def test_popularity_sort_uses_recent_public_card_views(self):
        for _ in range(2):
            FunnelEvent.objects.create(
                event_type=FunnelEvent.EVENT_PLACE_VIEW, schema_version=2,
                subject_type="place", subject_id=self.old.pk,
            )
        FunnelEvent.objects.create(event_type=FunnelEvent.EVENT_PLACE_OPEN, place=self.current)
        for fields in (
            {"event_type": FunnelEvent.EVENT_PHONE_CLICK},
            {"device_class": "bot"},
            {"user": self.editor},
        ):
            FunnelEvent.objects.create(**({"event_type": FunnelEvent.EVENT_PLACE_VIEW, "place": self.never} | fields))
        response = self.client.get(reverse("admin:catalog_place_changelist"), {"sort": "popular"})
        self.assertEqual(list(response.context["cl"].result_list), [self.old, self.current, self.never])

    def test_editor_confirms_saved_information_and_stale_confirmations_do_not_write(self):
        change = reverse("admin:catalog_place_change", args=[self.never.pk])
        mark = reverse("admin:catalog_place_mark_info_verified", args=[self.never.pk])
        response = self.client.get(change)
        self.assertContains(response, 'id="km-mark-info-verified-form"')
        self.assertContains(response, 'form="km-mark-info-verified-form"')
        Place.objects.filter(pk=self.never.pk).update(content_version=99)
        self.assertRedirects(
            self.client.post(mark, {"content_version": self.never.content_version}), change,
            fetch_redirect_response=False,
        )
        self.never.refresh_from_db()
        self.assertIsNone(self.never.last_verified_at)
        self.assertEqual(self.client.get(mark).status_code, 405)
        self.assertRedirects(
            self.client.post(mark, {"content_version": 99}), change, fetch_redirect_response=False,
        )
        self.never.refresh_from_db()
        self.assertIsNotNone(self.never.last_verified_at)
        self.assertEqual(self.never.content_version, 100)
        self.assertFalse(self.never.is_verified)
        with override("ru"):
            response = self.client.get(self.never.get_absolute_url())
        self.assertContains(response, 'data-verification="verified"')

    def test_volunteer_cannot_mark_place_with_a_direct_post(self):
        self.client.force_login(self.volunteer)
        change = reverse("admin:catalog_place_change", args=[self.never.pk])
        mark = reverse("admin:catalog_place_mark_info_verified", args=[self.never.pk])
        self.assertNotContains(self.client.get(change), "km-mark-info-verified-form", status_code=403)
        response = self.client.post(mark, {"content_version": self.never.content_version})
        self.assertEqual(response.status_code, 403)
        self.never.refresh_from_db()
        self.assertIsNone(self.never.last_verified_at)
