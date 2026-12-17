"""Read curated links through the same eligibility rules as the catalogue and afisha."""
from django.db.models import Prefetch
from django.utils.translation import npgettext, override, pgettext

from catalog.models import Event, Place
from catalog.services import event_languages
from catalog.services.content_quality import public_place_queryset
from catalog.services.event_images import poster
from catalog.services.event_presentation import localize_event_address, public_detail_venue
from catalog.services.event_queries import BAKU, query_public_events
from catalog.services.locations import AZERBAIJAN_REGIONS_MAP, BAKU_DISTRICTS_MAP, normalize_to_key
from catalog.services.public_presentation import prepare_cards
from catalog.templatetags.event_editorial import event_listing_age

# Keep this UI vocabulary together with the multilingual editorial content.
_COPY = {
    'az': {
        'day': 'Tarix', 'age_short': 'Yaş', 'language_short': 'Dil', 'timetable': 'Cədvəl',
        'home': 'Seçmələr', 'preview': 'Önizləmə', 'updated': 'Yenilənib',
        'time': 'Bakı vaxtı ilə',
        'contents': 'Mündəricat', 'tip': 'Məsləhət', 'about': 'KidsMap haqqında',
        'event_source': 'Vaxt, yaş həddi və qiymət hər seansın səhifəsindən götürülür. Bilet almadan əvvəl seçdiyiniz seansın şərtlərinə baxın.',
        'place_source': 'Ünvanlar və qiymətlər KidsMap kataloqundandır. Səfərdən əvvəl məkanın səhifəsində iş saatlarını və giriş şərtlərini yoxlayın.',
        'age': 'Uşağın yaşı', 'age_unit': 'yaş', 'any_age': 'Bütün yaşlar',
        'language': 'Tədbirin dili', 'any_language': 'Bütün dillər',
        'reset': 'Sıfırla', 'no_matches': 'Seçilmiş şərtlərə uyğun seans yoxdur.',
        'empty': 'Hazırda bu seçmədə aktiv təklif yoxdur.',
        'unknown_price': 'Qiyməti dəqiqləşdirin', 'online': 'Onlayn',
        'unknown_age': 'Yaş göstərilməyib', 'unknown_lang': 'Dil göstərilməyib',
        'sold_out': 'Biletlər bitib', 'rescheduled': 'Vaxt dəyişib',
        'place': 'Məkana bax', 'all_events': 'Bütün tədbirlər',
        'browse': 'Bütün seçmələr', 'related': 'Digər seçmələr',
    },
    'ru': {
        'day': 'Дата', 'age_short': 'Возраст', 'language_short': 'Язык', 'timetable': 'Расписание',
        'home': 'Подборки', 'preview': 'Предпросмотр', 'updated': 'Обновлено',
        'time': 'По времени Баку',
        'contents': 'В этом гиде', 'tip': 'Совет', 'about': 'О проекте',
        'event_source': 'Время, возраст и цены взяты из афиши KidsMap. Нажмите на время, чтобы посмотреть условия именно этого сеанса перед покупкой.',
        'place_source': 'Адреса и цены взяты из каталога KidsMap. Перед поездкой загляните в карточку места и уточните часы работы и условия входа.',
        'age': 'Возраст ребёнка', 'age_unit': 'лет', 'any_age': 'Все возрасты',
        'language': 'Язык программы', 'any_language': 'Все языки',
        'reset': 'Сбросить', 'no_matches': 'По этим условиям сеансов нет.',
        'empty': 'В этой подборке пока нет доступных вариантов.',
        'unknown_price': 'Уточните цену', 'online': 'Онлайн',
        'unknown_age': 'Возраст не указан', 'unknown_lang': 'Язык не указан',
        'sold_out': 'Билеты распроданы', 'rescheduled': 'Время изменилось',
        'place': 'Открыть место', 'all_events': 'Вся афиша',
        'browse': 'Все подборки', 'related': 'Ещё подборки для вас',
    },
    'en': {
        'day': 'Date', 'age_short': 'Age', 'language_short': 'Language', 'timetable': 'Schedule',
        'home': 'Collections', 'preview': 'Preview', 'updated': 'Updated',
        'time': 'Baku time',
        'contents': 'In this guide', 'tip': 'Tip', 'about': 'About KidsMap',
        'event_source': 'Times, ages and prices come from KidsMap event listings. Select a time to check the details of that session before booking.',
        'place_source': 'Addresses and prices come from the KidsMap directory. Check the venue page for opening hours and admission details before you go.',
        'age': 'Child’s age', 'age_unit': 'y.o.', 'any_age': 'All ages',
        'language': 'Event language', 'any_language': 'All languages',
        'reset': 'Reset', 'no_matches': 'No sessions match these filters.',
        'empty': 'There are no available options in this collection right now.',
        'unknown_price': 'Check price', 'online': 'Online',
        'unknown_age': 'Age not listed', 'unknown_lang': 'Language not listed',
        'sold_out': 'Sold out', 'rescheduled': 'Rescheduled',
        'place': 'View place', 'all_events': 'All events',
        'browse': 'All collections', 'related': 'More collections for your family',
    },
}
_CHILD_AGES = range(18)


def _age_options(event):
    """Match the afisha's exact-age filter, including zero and open-ended bounds."""
    if event.age_from is None and event.age_to is None:
        return ''
    return ' '.join(
        str(age) for age in _CHILD_AGES
        if (event.age_from is None or event.age_from <= age)
        and (event.age_to is None or event.age_to >= age)
    )


def _location_parts(value):
    """Compare whole components, keeping the original spelling for display."""
    parts = {}
    for part in value.replace(' — ', ',').split(','):
        text = ' '.join(part.split())
        if text:
            parts.setdefault(normalize_to_key(text), text)
    return parts


def _linked_venue_name(event, address, language):
    """Use the same public name as the event page, unless already in the address."""
    venue, shown = public_detail_venue(event, language)
    if not shown:
        return ''
    parts = _location_parts(address)
    place = event.related_place
    for alias in (place.name_az, place.name_ru, place.name_en, place.name):
        key = normalize_to_key((alias or '').partition(' — ')[0])
        if key in parts:
            return parts[key]
    return venue['label']


def _session_venues(events, language):
    """Return each ticket's location and the common header, if one is safe."""
    labels = set()
    venues = []
    resolved = {}
    for event in events:
        if event.event_format == Event.FORMAT_ONLINE:
            venues.append({'online': _COPY[language]['online']})
            continue
        snapshot = event.venue_snapshot if isinstance(event.venue_snapshot, dict) else {}
        label = str(snapshot.get('label') or '').strip()
        address = str(snapshot.get('address') or '').strip()
        # A linked Place may have changed since the session was approved.
        if not event.related_place_id or not snapshot:
            label = label or event.venue_label
            address = address or event.address
        # Older listings combine the name and city in either field.
        if not label and ' — ' in address:
            label, _, address = address.partition(' — ')
        elif not label and address and snapshot and event.related_place_id:
            # Reuse the event page's visibility and location checks once per identical snapshot.
            previous, label = resolved.get(event.related_place_id, (None, ''))
            if previous != snapshot:
                label = _linked_venue_name(event, address, language)
                resolved[event.related_place_id] = (snapshot, label)
        label, _, city = label.partition(' — ')
        name = _location_parts(label)
        labels.update(name)
        venues.append(name | _location_parts(city) | _location_parts(address))

    def display(parts):
        # Exclude known names before localizing streets: Nizami Kino is not a district.
        names = [text for key, text in parts.items() if key in labels]
        address = ', '.join(text for key, text in parts.items() if key not in labels)
        return ', '.join(filter(None, [*names, localize_event_address(address, language)]))

    tickets = [display(parts) for parts in venues]
    if not venues or len({event.event_format for event in events}) > 1:
        return tickets, ''
    if len({event.related_place_id for event in events if event.related_place_id}) > 1:
        return tickets, ''

    # Only a single complete record can confirm all the shorter spellings.
    complete = max(venues, key=len)
    for parts in venues:
        if parts.keys() == complete.keys():
            continue
        if parts.keys() - complete.keys():
            return tickets, ''
        # A city/district alone cannot identify a particular theatre or branch.
        if not any(key not in AZERBAIJAN_REGIONS_MAP and key not in BAKU_DISTRICTS_MAP for key in parts):
            return tickets, ''
    return tickets, display(complete)


def _session(event, language, venue):
    start = event.start_datetime.astimezone(BAKU)
    end = event.end_datetime.astimezone(BAKU)
    price = event.price_display
    if event.price_mode in ('fixed', 'from', 'range') and event.price_currency == 'AZN':
        # Azerbaijani adds a suffix after the currency (e.g. 8 AZN-dan).
        price = price.replace(' AZN', ' ₼', 1)
    return {
        'id': event.pk, 'url': event.get_absolute_url(), 'name': event.name_i18n(language),
        'day': start.date(), 'start': start, 'end': end, 'overnight': start.date() != end.date(),
        'price': price, 'venue': venue, 'age_options': _age_options(event),
        'age': event_listing_age(event.age_public_label, language),
        'language_codes': ' '.join(event_languages.split(event.languages)),
        'languages': event_languages.present(event.languages, language),
        'rescheduled': event.occurrence_state == 'rescheduled',
        'sold_out': event.registration['availability'] == Event.TicketAvailability.SOLD_OUT,
    }


def is_baku_play_center(place):
    """Use the public card snapshot, including its already-loaded taxonomy."""
    district = place.district or ''
    return (
        not place.is_temporary and (district.lower() == 'baku' or district.startswith('baku_'))
        and place.category_id == 'FUN' and place.category.is_active and not place.category.deleted_at
        and place.subcategory is not None and place.subcategory.category_id == place.category_id
        and place.subcategory.code == 'kids-play-centers'
        and place.subcategory.is_active and not place.subcategory.deleted_at
    )


def collections_for_place(place_id, language):
    """Link back only from public member venues. Play centres have a separate contextual link."""
    from django.urls import reverse

    from catalog.models import GuideCollection
    from catalog.services.guide_urls import BUILTIN_SLUGS

    visible = public_place_queryset(Place.objects.filter(pk=place_id))
    rows = GuideCollection.objects.filter(
        is_published=True, blocks__place__in=visible, blocks__events__isnull=True,
    ).exclude(slug_az=BUILTIN_SLUGS['play-centers']['az']).order_by(
        '-featured', '-updated_at', 'pk',
    ).values_list(f'slug_{language}', f'title_{language}').distinct()[:3]
    with override(language):
        return [{'url': reverse('parent_guide', kwargs={'slug': slug}), 'title': title} for slug, title in rows]


def _places(blocks, language):
    ids = {block.place_id for block in blocks if block.place_id}
    if not ids:
        return {}
    queryset = public_place_queryset(Place.objects.filter(pk__in=ids))
    places = {}
    for place in prepare_cards(queryset, language):
        card = place._card_presentation
        if card['visible']:
            places[place.pk] = {
                'is_play_center': is_baku_play_center(place),
                'name': card['name'], 'name_language': card['name_language'],
                'url': card['url'], 'image': card['image_url'], 'age': card['age_label'],
                'age_hint': card['age_hint'], 'address': place.address_i18n(language),
                'price': card['prices'].get('card_label') or card['prices']['label'],
            }
    return places


def _reading_parts(text):
    """Group plain text into paragraphs, lists and tips. Keep all values autoescaped."""
    parts = []
    previous = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            previous = None
            continue
        if line.startswith(('- ', '• ')):
            kind, line = 'list', line[2:].strip()
        elif line.startswith('> '):
            kind, line = 'tip', line[2:].strip()
        else:
            kind = 'paragraph'
        if previous != kind:
            parts.append((kind, []))
        parts[-1][1].append(line)
        previous = kind
    return [(kind, lines if kind == 'list' else '\n'.join(lines)) for kind, lines in parts]


def build_blocks(collection, language):
    """Never repurpose hidden links as editorial text or copy facts between sessions."""
    with override(language):
        blocks = list(collection.blocks.order_by('order', 'pk').prefetch_related(
            Prefetch('events', queryset=Event.objects.only('pk').order_by(), to_attr='_extra_slots'),
        ))
        place_by_id = _places(blocks, language)
        event_ids = {
            block.pk: {event.pk for event in block._extra_slots}
            | ({block.event_id} if block.event_id else set())
            for block in blocks
        }
        ids = set().union(*event_ids.values())
        events = query_public_events().filter(pk__in=ids).in_bulk() if ids else {}
        output = []
        for block in blocks:
            place = place_by_id.get(block.place_id)
            if block.place_id and not place:
                continue
            linked = event_ids[block.pk]
            current = sorted(
                (events[pk] for pk in linked if pk in events),
                key=lambda item: (item.start_datetime, item.pk),
            )
            if linked and not current:
                continue
            venues, shared_venue = _session_venues(current, language)
            slots = [_session(event, language, venue) for event, venue in zip(current, venues, strict=True)]
            image = next((poster(event) for event in current if event.photo), None)
            title = getattr(block, 'title_' + language).strip()
            text = getattr(block, 'text_' + language).strip()
            if not title:
                title = slots[0]['name'] if slots else (place or {}).get('name', '')
            if not title and not text:
                continue
            output.append({
                'title': title, 'text': text, 'reading': _reading_parts(text),
                'place': place, 'poster': image,
                'sessions': slots, 'shared_venue': shared_venue,
                'single_program': len({slot['name'] for slot in slots}) == 1,
            })
        return output


def _age_choices(language):
    with override(language):
        return [
            (age, f'Age {age}' if language == 'en' else
             npgettext('Catalog age slider', '{age} год', '{age} лет', age).format(age=age))
            for age in _CHILD_AGES
        ]


def collection_detail_context(collection, language):
    blocks = build_blocks(collection, language)
    sessions = [slot for block in blocks for slot in block['sessions']]
    dates = sorted({slot['day'] for slot in sessions})
    codes = {entry['code'] for slot in sessions for entry in slot['languages']}
    has_places = any(block['place'] for block in blocks)
    chapters = [(index, block['title']) for index, block in enumerate(blocks, 1) if block['title']]
    with override(language):
        editorial_label = pgettext('Parent guide navigation', 'Редакция KidsMap')
    return {
        'editorial_label': editorial_label, 'has_places': has_places,
        'has_play_center': any(block['place'] and block['place']['is_play_center'] for block in blocks),
        'reading_index': chapters if not sessions and not has_places and len(chapters) >= 4 else [],
        'blocks': blocks, 'copy': _COPY[language], 'event_count': len(sessions),
        'session_dates': dates if len(dates) > 1 else [],
        'available_languages': [
            (code, label) for code, label in event_languages.choices(language) if code in codes
        ],
        'child_ages': _age_choices(language) if any(slot['age_options'] for slot in sessions) else (),
    }
