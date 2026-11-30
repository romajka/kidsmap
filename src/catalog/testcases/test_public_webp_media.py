from io import BytesIO, StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from catalog.domain_admin.place_admin.forms import EventPhotoInlineForm
from catalog.models import Category, Event, PlacePhoto
from catalog.services.responsive_images import responsive_image
from catalog.testcases.test_parent_guide_images import ImageMarkup
from catalog.testcases.utils import create_quality_place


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
