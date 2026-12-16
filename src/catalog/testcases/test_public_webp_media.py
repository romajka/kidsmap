from io import BytesIO, StringIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from catalog.domain_admin.place_admin.forms import EventPhotoInlineForm
from catalog.models import Category, Event, Place, PlacePhoto
from catalog.services import publication
from catalog.services.responsive_images import responsive_image
from catalog.testcases.test_parent_guide_images import ImageMarkup
from catalog.testcases.utils import create_quality_place, create_ready_place


def photo():
    data = BytesIO()
    Image.new('RGB', (1600, 900), '#287a41').save(data, format='JPEG')
    return SimpleUploadedFile('fixture.jpg', data.getvalue(), content_type='image/jpeg')


@override_settings(PUBLIC_BASE_URL='', LOCAL_ANALYTICS_STORAGE_ENABLED=False)
class PublicWebpMediaTests(TestCase):
    def test_editor_event_gallery_upload_is_normalized_to_webp(self):
        category, _ = Category.objects.get_or_create(code='ART')
        event = Event(category=category, start_datetime=timezone.now())
        form = EventPhotoInlineForm(
            data={'caption': '', 'order': 0}, files={'image': photo()}, instance=None,
        )
        self.assertTrue(form.is_valid(), form.errors)
        image = form.save(commit=False)
        image.event = event
        self.assertTrue(image.image.name.endswith('.webp'))
        with Image.open(image.image.file) as decoded:
            self.assertEqual(decoded.format, 'WEBP')

    def test_backfill_reaches_public_gallery_without_exposing_drafts(self):
        place = create_quality_place()
        draft = create_quality_place(status='draft')
        current, private = PlacePhoto.objects.bulk_create([
            PlacePhoto(place=place, image=photo()),
            PlacePhoto(place=draft, image=photo()),
        ])
        self.assertFalse(responsive_image(current.image)['srcset'])
        call_command('generate_responsive_images', apply=True, stdout=StringIO())
        self.assertTrue(responsive_image(current.image)['srcset'])
        self.assertFalse(responsive_image(private.image)['srcset'])

    def test_scoped_backfill_repairs_one_public_card_and_its_gallery(self):
        selected = create_quality_place(photo='')
        other = create_quality_place(photo='')
        selected.photo.save('legacy.jpg', photo(), save=False)
        Place.objects.filter(pk=selected.pk).update(photo=selected.photo.name)
        current, unrelated = PlacePhoto.objects.bulk_create([
            PlacePhoto(place=selected, image=photo()),
            PlacePhoto(place=other, image=photo()),
        ])
        with selected.photo.storage.open(selected.photo.name) as source:
            original = source.read()
        output = StringIO()
        call_command('generate_responsive_images', '--place-id', str(selected.pk), stdout=output)
        self.assertIn('sources=2 ready=0 generated=0 pending=2 failed=0', output.getvalue())
        self.assertFalse(responsive_image(selected.photo)['srcset'])

        output = StringIO()
        call_command('generate_responsive_images', '--place-id', str(selected.pk), apply=True, stdout=output)
        self.assertIn('sources=2 ready=0 generated=2 pending=0 failed=0', output.getvalue())
        self.assertTrue(responsive_image(selected.photo)['srcset'])
        self.assertTrue(responsive_image(current.image)['srcset'])
        self.assertFalse(responsive_image(unrelated.image)['srcset'])
        with selected.photo.storage.open(selected.photo.name) as source:
            self.assertEqual(source.read(), original)
        selected.refresh_from_db()
        self.assertEqual(selected.photo.name.rsplit('/', 1)[-1], 'legacy.jpg')

    def test_scoped_backfill_rejects_a_private_place(self):
        draft = create_quality_place(status='draft')
        with self.assertRaisesMessage(CommandError, 'Published place not found.'):
            call_command('generate_responsive_images', '--place-id', str(draft.pk), apply=True, stdout=StringIO())

    def test_public_place_shares_webp_and_opens_webp_in_gallery(self):
        place = create_quality_place(photo=photo())
        response = self.client.get(f'/ru/place/{place.pk}/', follow=True)
        self.assertEqual(response.status_code, 200)
        markup = ImageMarkup(response.content.decode())
        image = responsive_image(place.photo)
        self.assertTrue(image['srcset'])
        self.assertEqual(markup.meta.get('og:image'), 'http://testserver' + image['src'])
        self.assertEqual(markup.meta.get('twitter:image'), 'http://testserver' + image['src'])
        photo_tag = next(item for item in markup.images if item.get('fetchpriority') == 'high')
        self.assertEqual(photo_tag['src'], image['src'])
        self.assertEqual(photo_tag['srcset'], image['srcset'])
        self.assertContains(response, 'href="' + image['srcset'].split(', ')[-1].split()[0] + '"')


@override_settings(PUBLIC_BASE_URL='', LOCAL_ANALYTICS_STORAGE_ENABLED=False, INDEXNOW_KEY='')
class PublishedPlacePhotoTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user('gallery-owner')
        self.staff = get_user_model().objects.create_superuser('gallery-reviewer', 'staff@example.invalid', 'test')
        self.place = create_ready_place(
            owner=self.owner, created_by=self.owner, district='baku_nasimi', status=Place.STATUS_DRAFT,
        )

    def publish(self):
        publication.publish(actor=self.staff, place_id=self.place.pk, expected_version=self.place.content_version)

    def propose(self, patch):
        return publication.propose(
            actor=self.owner, target_type='place', target_id=self.place.pk, patch=patch,
            schema_version=1, expected_version=self.place.content_version, revision_version=0,
        )

    def test_direct_publication_prepares_the_draft_gallery_after_commit(self):
        item = PlacePhoto.objects.create(place=self.place, image=photo())
        with self.captureOnCommitCallbacks(execute=True):
            self.publish()
            self.assertFalse(responsive_image(item.image)['srcset'])
        result = responsive_image(item.image)
        self.assertIn('960w', result['srcset'])
        response = self.client.get(f'/ru/place/{self.place.pk}/', follow=True)
        self.assertContains(response, result['srcset'])

    def test_first_approval_prepares_a_new_gallery_item(self):
        item = PlacePhoto(place=self.place)
        item.image.save('candidate.jpg', photo(), save=False)
        revision = self.propose({'gallery': [{'id': None, 'image': item.image.name, 'order': 1}]})
        self.assertFalse(responsive_image(item.image)['srcset'])
        with self.captureOnCommitCallbacks(execute=True):
            publication.review(actor=self.staff, revision_id=revision.pk, version=revision.version, approve=True)
            self.assertFalse(responsive_image(item.image)['srcset'])
        self.assertIn('960w', responsive_image(self.place.gallery.get().image)['srcset'])

    def test_review_replaces_live_photos_only_after_approval(self):
        Place.objects.filter(pk=self.place.pk).update(status=Place.STATUS_PUBLISHED)
        self.place.refresh_from_db()
        item = PlacePhoto.objects.create(place=self.place, image=photo())
        self.place.photo.save('new.jpg', photo(), save=False)
        self.place.cover_photo.save('cover.jpg', photo(), save=False)
        item.image.save('replacement.jpg', photo(), save=False)
        images = (self.place.photo, self.place.cover_photo, item.image)
        revision = self.propose({
            'photo': self.place.photo.name, 'cover_photo': self.place.cover_photo.name,
            'gallery': [{'id': item.pk, 'image': item.image.name, 'order': 1}],
        })
        with self.captureOnCommitCallbacks(execute=True):
            publication.review(actor=self.staff, revision_id=revision.pk, version=revision.version, approve=True)
            for image in images:
                self.assertFalse(responsive_image(image)['srcset'])
        for image in images:
            with self.subTest(field=image.field.name):
                self.assertIn('960w', responsive_image(image)['srcset'])

    def test_rolled_back_approval_does_not_prepare_a_new_photo_on_a_live_card(self):
        Place.objects.filter(pk=self.place.pk).update(status=Place.STATUS_PUBLISHED)
        self.place.refresh_from_db()
        item = PlacePhoto(place=self.place)
        item.image.save('pending.jpg', photo(), save=False)
        revision = self.propose({'gallery': [{'id': None, 'image': item.image.name, 'order': 1}]})
        with self.captureOnCommitCallbacks(execute=True):
            with transaction.atomic():
                publication.review(actor=self.staff, revision_id=revision.pk, version=revision.version, approve=True)
                transaction.set_rollback(True)
        self.assertFalse(self.place.gallery.exists())
        self.assertFalse(responsive_image(item.image)['srcset'])

    def test_withdrawn_before_commit_does_not_prepare_gallery(self):
        item = PlacePhoto.objects.create(place=self.place, image=photo())
        with self.captureOnCommitCallbacks(execute=True):
            self.publish()
            Place.objects.filter(pk=self.place.pk).update(is_active=False)
        self.assertFalse(responsive_image(item.image)['srcset'])

    def test_text_only_review_on_a_live_place_does_not_reprocess_legacy_files(self):
        item = PlacePhoto.objects.create(place=self.place, image=photo())
        Place.objects.filter(pk=self.place.pk).update(status=Place.STATUS_PUBLISHED)
        self.place.refresh_from_db()
        revision = self.propose({'name_en': 'New public name'})
        with self.captureOnCommitCallbacks(execute=True):
            publication.review(actor=self.staff, revision_id=revision.pk, version=revision.version, approve=True)
        self.assertFalse(responsive_image(item.image)['srcset'])

    def test_after_commit_uses_final_gallery_and_skips_a_broken_file(self):
        item = PlacePhoto.objects.create(place=self.place, image=photo())
        broken = PlacePhoto.objects.create(
            place=self.place, image=SimpleUploadedFile('invalid.jpg', b'invalid', content_type='image/jpeg'),
        )
        replacement = PlacePhoto(place=self.place)
        replacement.image.save('final.jpg', photo(), save=False)
        with self.captureOnCommitCallbacks(execute=True):
            self.publish()
            PlacePhoto.objects.filter(pk=item.pk).update(image=replacement.image.name)
        self.assertFalse(responsive_image(item.image)['srcset'])
        self.assertEqual(responsive_image(broken.image)['src'], broken.image.url)
        self.assertIn('960w', responsive_image(replacement.image)['srcset'])

    def test_direct_gallery_save_on_a_published_place_defers_until_commit(self):
        Place.objects.filter(pk=self.place.pk).update(status=Place.STATUS_PUBLISHED)
        with self.captureOnCommitCallbacks(execute=True):
            item = PlacePhoto.objects.create(place=self.place, image=photo())
            self.assertFalse(responsive_image(item.image)['srcset'])
        self.assertIn('960w', responsive_image(item.image)['srcset'])

    def test_rejection_leaves_candidate_files_unprocessed(self):
        item = PlacePhoto(place=self.place)
        item.image.save('private.jpg', photo(), save=False)
        revision = self.propose({'gallery': [{'id': None, 'image': item.image.name, 'order': 1}]})
        with self.captureOnCommitCallbacks(execute=True):
            publication.review(
                actor=self.staff, revision_id=revision.pk, version=revision.version, approve=False, note='Check photo',
            )
        self.assertFalse(responsive_image(item.image)['srcset'])
        self.assertFalse(self.place.gallery.exists())
