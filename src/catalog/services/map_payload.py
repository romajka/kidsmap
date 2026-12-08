"""Public map points: verified physical identity, never inferred business identity."""
import math
from django.utils.translation import gettext as _
from django.utils.translation import override, pgettext
from catalog.services.public_presentation import prepare_cards


def valid_coordinates(lat, lng):
    try:
        if lat is None or lng is None or isinstance(lat, bool) or isinstance(lng, bool):
            return None
        lat, lng = float(lat), float(lng)
    except (ValueError, TypeError, OverflowError):
        return None
    if not (math.isfinite(lat) and math.isfinite(lng) and -90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    # Existing map transport excludes the conventional missing-coordinate sentinel.
    if abs(lat) < .001 and abs(lng) < .001:
        return None
    return lat, lng


def map_identity(place):
    location = place.confirmed_location if place.confirmed_location_id else None
    if location and place.venue_confirmed_at and location.confirmed_at and location.archived_at is None:
        coords = valid_coordinates(location.lat, location.lng)
        if coords:
            return f'venue:{location.pk}', coords
        # A verified address-only location has no authoritative pin. Keep the list,
        # rather than choosing one business's coordinates for every member.
        return None
    coords = valid_coordinates(place.lat, place.lng)
    return (f'place:{place.pk}', coords) if coords else None


def serialize_map_places(qs, language_code, filters=None, *, ordering=None, already_filtered=False):
    with override(language_code):
        if filters is not None and not already_filtered:
            qs = filters.apply(qs)
        if ordering is not None:
            qs = qs.order_by(*ordering)
        return prepared_map_points(prepare_cards(qs, language_code, filters=filters), language_code)


def prepared_map_points(cards, language_code):
    label_language = language_code if language_code in ('az', 'ru', 'en') else 'az'
    with override(label_language):
        fallback_label = pgettext('Place card labels', 'Текст на азербайджанском')

    points = {}
    seen = set()
    addresses = {}
    categories = {}
    district_labels = {}
    metro_labels = {}
    for place in cards:
        if place.pk in seen:
            continue
        seen.add(place.pk)
        if place.district not in district_labels:
            district_labels[place.district] = place.district_i18n(language_code)
        if place.metro not in metro_labels:
            metro_labels[place.metro] = place.metro_i18n(language_code)
        district = district_labels[place.district]
        metro = metro_labels[place.metro]
        identity = map_identity(place)
        if not identity:
            continue
        key, (lat, lng) = identity
        data = place._card_presentation
        category = place.category
        if place.address not in addresses:
            addresses[place.address] = place.address_i18n(language_code)
        if place.category_id not in categories:
            categories[place.category_id] = {
                'category_color_bg': category.resolved_color_bg if category else '#F3F4F6',
                'category_color_text': category.resolved_color_text if category else '#6B7280',
                'category_icon_svg': category.icon_svg_source if category else '',
                'category_icon_url': category.icon_file_url if category else '',
                'category_icon_is_svg': category.icon_is_svg if category else False,
                'category_icon_is_font': category.icon_is_font_class if category else False,
                'category_icon_name': category.icon if category else '',
            }
        # Match shared cards: exact filters display matched group ages instead.
        age = data['age_label']
        member = {
            'id': place.pk, 'name': data['name'], 'url': data['url'],
            'publication_date': (place.published_at or place.created_at).isoformat() if (place.published_at or place.created_at) else '',
            'lat': lat, 'lng': lng, 'price': data['prices']['label'],
            'age': f"{age} {_('лет')}" if age else '',
            'image_url': data['image_url'], 'has_phone': data['contacts']['has_phone'],
            'has_whatsapp': data['contacts']['has_whatsapp'], 'has_contact': data['contacts']['has_contact'],
            'category': data['category_label'], 'category_code': place.category_code,
            **categories[place.category_id],
            'address': addresses[place.address],
            'district': place.district, 'district_label': district,
            'metro': place.metro, 'metro_label': metro,
            'location': ' / '.join(filter(None, (district, metro))),
            'rating': float(place.rating_avg) if place.rating_avg is not None else None,
            'reviews_count': int(place.rating_count or 0),
            'schedule': place.schedule_summary or '',
            'matched_offers': data['matched_offers'],
            'translation_fallback': data['translation_fallback'], 'content_language': data['content_language'],
            'translation_label': fallback_label if data['translation_fallback'] else '',
        }
        if data['prices'].get('admission_label'):
            member['admission_label'] = data['prices']['admission_label']
        if data['age_hint']:
            member['age_note'] = data['age_hint']
        if key not in points:
            points[key] = {**member, 'key': key, 'members': []}
        point = points[key]
        # The category icon SVG (~1 KB) is carried once per point; a member
        # in the same category inherits it client-side (pointMembers /
        # the map chooser). This roughly halves the icon weight of the payload.
        if member.get('category_icon_svg') and member['category_icon_svg'] == point.get('category_icon_svg'):
            member = {k: v for k, v in member.items() if k != 'category_icon_svg'}
        point['members'].append(member)
    return list(points.values())


def venue_identity_patch_changed(previous, values):
    return any(name in values and values[name] != getattr(previous, name) for name in ('address', 'lat', 'lng'))


def venue_identity_changed(previous, current, fields=None):
    return venue_identity_patch_changed(previous, {
        name: getattr(current, name) for name in ('address', 'lat', 'lng')
        if fields is None or name in fields
    })


def compact_map_point(point):
    """Drop ``members`` when it only repeats the point itself.

    A venue with one place is serialised as the place plus a one-item
    ``members`` copy; every map script already treats a point without
    ``members`` as ``[point]``.
    """
    members = point.get('members')
    if isinstance(members, list) and len(members) == 1 and isinstance(members[0], dict):
        if all(point.get(key) == value for key, value in members[0].items()):
            return {key: value for key, value in point.items() if key != 'members'}
    return point


def pack_map_points(points):
    """Send one copy of each category SVG across points and venue members."""
    icons = {}

    def share_icon(row):
        icon = row.get('category_icon_svg')
        return {**row, 'category_icon_svg': icons.setdefault(icon, len(icons))} if icon else row

    packed = []
    for point in points or ():
        row = share_icon(compact_map_point(point))
        members = row.get('members')
        if members:
            row = {**row, 'members': [share_icon(member) for member in members]}
        packed.append(row)
    return packed, list(icons)
