from django.contrib.auth.models import Permission
from django.db.models import F
from django.test import Client, override_settings
from django.urls import reverse

from catalog.models import Organization, OrganizationPlaceRequest, Place, SiteSettings
from catalog.services import organization_ownership
from catalog.testcases.test_organization_lifecycle_v2 import OrganizationV2Base
from catalog.testcases.utils import create_quality_place


class OrganizationAdminPolishTests(OrganizationV2Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.staff)

    def test_sorting_keeps_working_with_the_draft_filter(self):
        older = self.org
        newer = Organization.objects.create(name_az='Zebra Academy', owner=self.owner)
        list_url = reverse('admin:catalog_organization_changelist')
        for order, expected in (
            ('created_asc', [older.pk, newer.pk]), ('created_desc', [newer.pk, older.pk]),
            ('updated_asc', [older.pk, newer.pk]), ('updated_desc', [newer.pk, older.pk]),
            ('name_asc', [older.pk, newer.pk]), ('name_desc', [newer.pk, older.pk]),
        ):
            with self.subTest(order=order):
                response = self.client.get(list_url, {'sort': order, 'status': 'draft'})
                self.assertEqual(response.status_code, 200)
                self.assertEqual([row.pk for row in response.context['cl'].result_list], expected)

    def test_list_has_status_tabs_without_an_empty_filter_drawer(self):
        response = self.client.get(reverse('admin:catalog_organization_changelist'))
        self.assertContains(response, 'href="?has_branches=stale"', count=0)
        self.assertContains(response, 'href="?has_branches=yes"')
        self.assertNotContains(response, 'id="km-toggle-filters-btn"')
        self.assertNotContains(response, 'id="km-filters-drawer"')

    def test_card_has_one_connection_link_in_related_sections(self):
        response = self.client.get(reverse('admin:catalog_organization_change', args=[self.org.pk]))
        connect_url = reverse('admin:catalog_place_organization_connections', query={'organization_id': self.org.pk})
        self.assertContains(response, f'href="{connect_url}"', count=2)

    def test_read_only_card_does_not_display_hidden_form_descriptors(self):
        self.stranger.is_staff = True
        self.stranger.save(update_fields=['is_staff'])
        self.stranger.user_permissions.add(Permission.objects.get(content_type__app_label='catalog', codename='view_organization'))
        self.client.force_login(self.stranger)
        response = self.client.get(reverse('admin:catalog_organization_change', args=[self.org.pk]))
        self.assertContains(response, self.org.name_az)
        self.assertNotContains(response, 'source_version')
        self.assertNotContains(response, 'candidate_version')

    def test_reconfirm_updates_an_ownerless_informational_link_only_once(self):
        self.publish()
        place = create_quality_place(owner=None)
        pending = organization_ownership.request_join(actor=self.staff, place_id=place.pk, organization_id=self.org.pk,
            relationship_kind='informational')
        organization_ownership.approve_informational_join(actor=self.staff, request_id=pending.pk)
        Place.objects.filter(pk=place.pk).update(ownership_version=F('ownership_version') + 1)
        place.refresh_from_db()
        self.assertFalse(organization_ownership.affiliation_current(place, self.org))
        url = reverse('admin:catalog_organization_transition', args=[self.org.pk])
        self.assertEqual(self.client.post(url, {'action': 'relink', 'place_id': place.pk}).status_code, 302)
        place.refresh_from_db()
        self.assertTrue(organization_ownership.affiliation_current(place, self.org))
        self.assertContains(self.client.get(self.org.get_absolute_url()), f'data-branch-id="{place.pk}"')
        version = place.content_version
        self.assertEqual(self.client.post(url, {'action': 'relink', 'place_id': place.pk}).status_code, 302)
        place.refresh_from_db()
        self.assertEqual(place.content_version, version)
        self.assertEqual(OrganizationPlaceRequest.objects.filter(place=place, status='approved').count(), 2)
        self.assertFalse(OrganizationPlaceRequest.objects.filter(place=place, status='pending').exists())

    def test_reconfirm_cannot_attach_a_place_from_another_organization(self):
        place = self.linked_place()
        other = Organization.objects.create(name_az='Other academy', owner=self.staff)
        url = reverse('admin:catalog_organization_transition', args=[other.pk])
        self.assertEqual(self.client.post(url, {'action': 'relink', 'place_id': place.pk}).status_code, 403)
        place.refresh_from_db()
        self.assertEqual(place.organization_id, self.org.pk)
        self.assertFalse(OrganizationPlaceRequest.objects.filter(place=place, organization=other).exists())

    def test_reconfirm_cannot_override_a_place_with_a_current_owner(self):
        place = self.linked_place()
        Place.objects.filter(pk=place.pk).update(ownership_version=F('ownership_version') + 1)
        url = reverse('admin:catalog_organization_transition', args=[self.org.pk])
        self.assertEqual(self.client.post(url, {'action': 'relink', 'place_id': place.pk}).status_code, 403)
        place.refresh_from_db()
        self.assertFalse(organization_ownership.affiliation_current(place, self.org))
        self.assertEqual(place.owner_id, self.owner.pk)
        self.assertEqual(place.organization_relationship_kind, 'business')


class OrganizationPhoneTests(OrganizationV2Base):
    def phone_url(self):
        return f'/api/organizations/{self.org.public_id}/phones/'

    def test_phone_only_organization_has_reveal_without_publishing_number_in_html(self):
        self.publish(phone='+994501234567')
        page = self.client.get(self.org.get_absolute_url())
        self.assertContains(page, f'data-phone-reveal-url="{self.phone_url()}"')
        self.assertNotContains(page, 'tel:+994501234567')

    @override_settings(PHONE_REVEAL_RATE_LIMIT=2)
    def test_phone_reveal_requires_post_and_csrf_and_obeys_rate_limit(self):
        self.publish(phone='+994501234567')
        visitor = Client(enforce_csrf_checks=True)
        url = self.phone_url()
        self.assertEqual(visitor.get(url).status_code, 405)
        self.assertEqual(visitor.post(url).status_code, 403)
        visitor.get(self.org.get_absolute_url())
        csrf_token = visitor.cookies['csrftoken'].value
        response = visitor.post(url, headers={'X-CSRFToken': csrf_token})
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertEqual(response.json()['phones'][0]['href'], 'tel:+994501234567')
        self.assertEqual(visitor.post(url, headers={'X-CSRFToken': csrf_token}).status_code, 200)
        self.assertEqual(visitor.post(url, headers={'X-CSRFToken': csrf_token}).status_code, 429)

    def test_reveal_does_not_expose_an_unpublished_or_disabled_organization(self):
        self.propose({'phone': '+994501234567'})
        self.assertEqual(self.client.post(self.phone_url()).status_code, 404)
        self.approve()
        site = SiteSettings.get_solo()
        site.organizations_section_enabled = False
        site.save(update_fields=['organizations_section_enabled'])
        self.assertEqual(self.client.post(self.phone_url()).status_code, 404)
