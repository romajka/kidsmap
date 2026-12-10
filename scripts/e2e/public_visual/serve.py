"""Seed and serve the real Django pages against an empty local QA database."""
import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from django.utils import timezone

ROOT = Path(__file__).resolve().parents[3]
NOW = datetime.fromisoformat('2026-11-18T12:00:00+04:00')


def seed(output, *, hero_gallery=False, catalog_map_coverage=False, home_map_events=False):
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.core.files.base import ContentFile
    from django.test import Client
    from django.urls import reverse
    from django.utils.translation import override

    from catalog.models import Event, Location, Place, PlacePhoto, SiteGalleryImage, SiteSettings, Specialist
    from catalog.testcases.utils import create_ready_place

    def photo(path):
        return ContentFile((ROOT / 'static/img' / path).read_bytes(), name=Path(path).name)

    if hero_gallery:
        for index, image in enumerate((
            'guides/choice-judo.webp', 'guides/choice-gallery.webp', 'guides/parks-hero-small.webp',
        ), start=1):
            SiteGalleryImage.objects.create(
                placement=SiteGalleryImage.PLACEMENT_HOME_HERO, image=photo(image),
                title_az=f'Foto {index}', title_ru=f'Фотография {index}', title_en=f'Photo {index}',
                order=index, is_active=True,
            )

    user = get_user_model().objects.create_user(
        username='visual-parent', email='visual-parent@example.invalid', first_name='Анна', last_name='Тестова',
    )
    place = create_ready_place(
        name='KidsMap Visual Judo', name_az='Uşaqlar üçün cüdo', name_ru='Дзюдо для детей',
        name_en='Judo for children', owner=user, category='SPRT', district='baku_yasamal',
        address='Yasamal, Bakı', photo=photo('guides/choice-judo.webp'), last_verified_at=NOW,
    )
    drawing = create_ready_place(
        name='KidsMap Visual Drawing', name_az='Rəsm studiyası', name_ru='Студия рисования',
        name_en='Drawing studio', category='ART', district='baku_nasimi',
        address='Nəsimi, Bakı', photo=photo('guides/choice-gallery.webp'),
    )
    if hero_gallery:
        PlacePhoto.objects.create(place=place, image=photo('guides/choice-gallery.webp'), order=1)
    if catalog_map_coverage:
        location = Location.objects.create(address='Synthetic shared venue', lat=40.4093, lng=49.8671, confirmed_at=NOW)
        Place.objects.filter(pk__in=(place.pk, drawing.pk)).update(
            confirmed_location=location, venue_confirmed_at=NOW,
            phone1='+994501234567', phone2='+12025550101',
        )
    event = Event.objects.create(
        name='KidsMap Visual Festival', name_ru='Семейный фестиваль', name_az='Ailə festivalı',
        status=Event.STATUS_PUBLISHED, category_id=place.category_id, related_place=place,
        start_datetime=NOW + timedelta(days=2), end_datetime=NOW + timedelta(days=2, hours=2),
        photo=photo('events/family-afisha-small.webp'),
    )
    if home_map_events:
        Event.objects.bulk_create([
            Event(
                name=f'Visual map session {index}', name_az=f'Xəritə tədbiri {index}',
                name_ru=f'Событие на карте {index}', name_en=f'Map event {index}',
                slug=f'visual-map-session-{index}',
                status=Event.STATUS_PUBLISHED, category_id=place.category_id,
                start_datetime=NOW + timedelta(hours=index + 1),
                end_datetime=NOW + timedelta(hours=index + 3),
                venue_snapshot={'lat': 40.41 + index / 1000, 'lng': 49.87, 'label': 'Visual QA venue'},
                photo=event.photo.name,
            )
            for index in range(16)
        ])
    if hero_gallery:
        Event.objects.create(
            name='KidsMap Visual Workshop', name_az='Uşaq emalatxanası', name_ru='Детская мастерская',
            status=Event.STATUS_PUBLISHED, category_id=place.category_id, related_place=place,
            start_datetime=NOW + timedelta(days=1), end_datetime=NOW + timedelta(days=1, hours=2),
        )
    specialist = Specialist.objects.create(
        name='Лейла Агаева', is_active=True, status=Specialist.STATUS_PUBLISHED, lesson_price=35,
        bio_ru='Педагог по творчеству, занятия для детей от шести лет.',
        photo=photo('editorial/music.webp'),
    )
    settings_row = SiteSettings.get_solo()
    settings_row.events_section_enabled = settings_row.specialists_section_enabled = True
    settings_row.save(update_fields=['events_section_enabled', 'specialists_section_enabled'])
    client = Client()
    client.force_login(user)
    with override('ru'):
        newest_url = reverse('place_new')
        routes = [
            ['home-ru', reverse('home')], ['catalog-ru', reverse('place_list')],
            ['catalog-filtered-ru', reverse('place_list') + '?q=Дзюдо'],
            ['place-ru', place.get_absolute_url()], ['events-ru', reverse('events_landing')],
            ['specialists-ru', reverse('specialist_list')], ['faq-ru', reverse('faq_page')],
            ['place-add-ru', reverse('owner_place_create') + '?type=permanent&fresh=1'],
            ['account-ru', reverse('account_dashboard')],
        ]
    with override('az'):
        routes.extend([['home-az', reverse('home')], ['catalog-az', reverse('place_list')]])
    coverage_routes = []
    for language in ('az', 'ru', 'en'):
        with override(language):
            coverage_routes.extend([
                [f'catalog-empty-{language}', reverse('place_list') + '?q=empty-coverage-fixture'],
                [f'event-detail-{language}', event.get_absolute_url()],
                [f'specialist-detail-{language}', specialist.get_absolute_url()],
                [f'login-{language}', reverse('account_login')],
                [f'register-{language}', reverse('account_register')],
                [f'password-reset-{language}', reverse('password_reset')],
                [f'place-add-chooser-{language}', reverse('owner_place_create')],
                [f'add-place-{language}', reverse('add_place')],
                [f'guide-{language}', reverse('parent_guide', kwargs={'slug': 'baku-with-kids'})],
                [f'site-reviews-{language}', reverse('site_reviews')],
            ])
            if language == 'ru':
                continue
            coverage_routes.extend([
                [f'place-{language}', place.get_absolute_url()],
                [f'events-{language}', reverse('events_landing')],
                [f'specialists-{language}', reverse('specialist_list')],
                [f'faq-{language}', reverse('faq_page')],
                [f'place-add-{language}', reverse('owner_place_create') + '?type=permanent&fresh=1'],
                [f'account-{language}', reverse('account_dashboard')],
            ])
            if language == 'en':
                coverage_routes.extend([['home-en', reverse('home')], ['catalog-en', reverse('place_list')]])
    output.write_text(json.dumps({
        'now': NOW.isoformat(), 'routes': routes, 'coverage_routes': coverage_routes, 'newest_url': newest_url,
        'markers': {'catalog-filtered-ru': 'Дзюдо для детей', 'place-ru': 'Дзюдо для детей',
                    'events-ru': 'Семейный фестиваль', 'specialists-ru': specialist.name,
                    'specialist-detail-ru': specialist.name},
        'session': {'name': settings.SESSION_COOKIE_NAME,
                    'value': client.cookies[settings.SESSION_COOKIE_NAME].value},
    }, ensure_ascii=False), encoding='utf-8')


def prepare_home_gallery(manifest):
    from catalog.models import SiteGalleryImage
    from catalog.services.responsive_images import generate_variants

    gallery = list(SiteGalleryImage.objects.filter(
        placement=SiteGalleryImage.PLACEMENT_HOME_HERO, is_active=True,
    ).exclude(image='').order_by('order', 'pk'))
    if not gallery:
        raise RuntimeError('The Lighthouse fixture has no homepage gallery.')
    responsive = [generate_variants(item.image) for item in gallery]
    if not all(photo['srcset'] for photo in responsive):
        raise RuntimeError('Could not prepare every homepage gallery photo for Lighthouse.')

    fixture = json.loads(manifest.read_text(encoding='utf-8'))
    fixture['home_gallery'] = {
        'originals': [item.image.url for item in gallery],
        'first_variants': [candidate.rsplit(' ', 1)[0] for candidate in responsive[0]['srcset'].split(', ')],
    }
    manifest.write_text(json.dumps(fixture, ensure_ascii=False), encoding='utf-8')
    print(f'Prepared responsive variants for {len(gallery)} homepage gallery photos.', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('port', type=int)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--hero-gallery', action='store_true')
    parser.add_argument('--catalog-map-coverage', action='store_true')
    parser.add_argument('--home-map-events', action='store_true')
    preparation = parser.add_mutually_exclusive_group()
    preparation.add_argument('--prepare-home-gallery', action='store_true')
    preparation.add_argument('--lighthouse', action='store_true')
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / 'src'))
    import django
    from django.core.management import call_command

    with patch.object(timezone, 'now', return_value=NOW):
        django.setup()
        from django.conf import settings
        from django.db import connection
        from django.test.utils import override_settings

        if not settings.TESTING or connection.vendor != 'sqlite':
            raise RuntimeError('A local disposable SQLite database is required.')
        database = Path(connection.settings_dict['NAME'])
        fixture_settings = (
            {'GOOGLE_MAPS_API_KEY': 'local-coverage-map'}
            if args.catalog_map_coverage or args.home_map_events else {}
        )
        if args.lighthouse:
            fixture_settings.update(
                DEBUG=False,
                SERVE_MEDIA_FILES=True,
                STORAGES={
                    **settings.STORAGES,
                    'staticfiles': {'BACKEND': 'config.static_styles.PublicStaticFilesStorage'},
                },
            )
        with override_settings(MEDIA_ROOT=database.parent / 'visual-media', **fixture_settings):
            if args.prepare_home_gallery:
                if not database.is_file() or not args.manifest.is_file():
                    raise RuntimeError('Prepare the homepage gallery after seeding the local test database.')
                prepare_home_gallery(args.manifest)
                return
            if database.exists() and not (args.lighthouse and args.manifest.is_file()):
                raise RuntimeError('A fresh local disposable SQLite database is required.')
            if not database.exists():
                call_command('migrate', interactive=False, verbosity=0)
                seed(args.manifest, hero_gallery=args.hero_gallery, catalog_map_coverage=args.catalog_map_coverage,
                     home_map_events=args.home_map_events)
            if args.lighthouse:
                prepare_home_gallery(args.manifest)
                call_command('collectstatic', interactive=False, verbosity=0)
            call_command('runserver', f'127.0.0.1:{args.port}', use_reloader=False,
                         use_static_handler=not args.lighthouse)


if __name__ == '__main__':
    main()
