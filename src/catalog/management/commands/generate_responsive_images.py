"""Generate media derivatives only; never change database rows or originals."""
from django.core.management.base import BaseCommand, CommandError
from django.core.files.storage import default_storage
from django.db import connection, transaction

from catalog.models import Event, EventPhoto, Organization, Place, PlacePhoto, SiteGalleryImage, SiteSettings
from catalog.services.content_quality import published_place_queryset
from catalog.services.organization_state import public_q
from catalog.services.responsive_images import generate_variants, responsive_image, static_photo
from catalog.services.specialist_portraits import public_portraits


class Command(BaseCommand):
    help = 'Inspect responsive photos; use --apply to generate missing WebP sizes.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        scope = parser.add_mutually_exclusive_group()
        scope.add_argument('--specialists-only', action='store_true', help='Process only published specialist photos.')
        scope.add_argument('--place-id', type=int, help='Process only this published place and its gallery.')

    def handle(self, *args, **options):
        counts = dict(sources=0, ready=0, generated=0, pending=0, failed=0)
        seen = set()
        place_id = options['place_id']
        all_media = place_id is None and not options['specialists_only']

        def process(image, target=None, *, portrait=False):
            if not image or not image.name or image.name.lower().endswith('.svg') or (image.name, portrait) in seen:
                return
            seen.add((image.name, portrait))
            counts['sources'] += 1
            ready = responsive_image(image, target_storage=target, portrait=portrait)
            if ready['srcset']:
                counts['ready'] += 1
            elif not options['apply']:
                counts['pending'] += 1
            else:
                result = generate_variants(image, target_storage=target, portrait=portrait)
                counts['generated' if result['srcset'] else 'failed'] += 1

        with transaction.atomic():
            if connection.vendor == 'postgresql':
                with connection.cursor() as cursor:
                    cursor.execute('SET TRANSACTION READ ONLY')
                    cursor.execute("SET LOCAL statement_timeout = '15s'")
                    cursor.execute("SET LOCAL lock_timeout = '2s'")
            photos = []
            if not options['specialists_only']:
                places = published_place_queryset(Place.objects.all())
                if place_id is not None:
                    places = places.filter(pk=place_id)
                    if not places.exists():
                        raise CommandError('Published place not found.')
                photos = [file for place in places.only('photo', 'cover_photo').iterator(chunk_size=100)
                          for file in (place.photo, place.cover_photo) if file]
                photos.extend(item.image for item in PlacePhoto.objects.filter(place__in=places).only('image').iterator(chunk_size=100))
            if all_media:
                events = Event.objects.filter(status=Event.STATUS_PUBLISHED, deleted_at__isnull=True)
                photos.extend(event.photo for event in events.only('photo').iterator(chunk_size=100))
                photos.extend(item.image for item in EventPhoto.objects.filter(event__in=events).only('image').iterator(chunk_size=100))
                photos.extend(item.image for item in SiteGalleryImage.objects.filter(is_active=True).only('image').iterator(chunk_size=100))
                for org in Organization.objects.filter(public_q()).only('logo', 'cover_photo').iterator(chunk_size=100):
                    photos.extend((org.logo, org.cover_photo))
                site_fields = [field.name for field in SiteSettings._meta.fields if hasattr(field, 'upload_to')]
                for site in SiteSettings.objects.only(*site_fields):
                    photos.extend(getattr(site, field) for field in site_fields)
            portraits = (
                [person.photo for person in public_portraits().iterator(chunk_size=100)]
                if place_id is None else []
            )

        # Close the read-only database transaction before encoding photos.
        for photo in photos:
            process(photo)
        for photo in portraits:
            process(photo, portrait=True)

        if all_media:
            for filename in ('family-studio', 'kids-craft', 'music-lesson', 'family-balloons', 'art-class', 'sports-class', 'family-park', 'art-drawing', 'team-hands'):
                process(static_photo(f'img/home/photos/{filename}.jpg'), default_storage)
        self.stdout.write(('APPLY' if options['apply'] else 'DRY RUN') + ' ' + ' '.join(f'{k}={v}' for k, v in counts.items()))
