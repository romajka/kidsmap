"""Public labels and consent/date presentation; no inferred identity or consent."""
import math
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import npgettext_lazy, override, pgettext, pgettext_lazy

from catalog.models.specialist_domain import SpecialistEmployment
from catalog.services.age_display import format_age_range
from catalog.services.specialist_formats import profile_format_codes, public_format_label
from catalog.services.phone_numbers import normalize_whatsapp, safe_phone
from catalog.services.pricing_plans import format_price_amount, format_price_range
from catalog.services.public_presentation import language_code, visible


_LABELS = {
    "any_age": pgettext_lazy("Public specialist labels", "Любой возраст"),
    "years": pgettext_lazy("Public specialist labels", "лет"),
    "from_price": pgettext_lazy("Public specialist labels", "от {value} AZN"),
    "to_price": pgettext_lazy("Public specialist labels", "до {value} AZN"),
    "private_office": pgettext_lazy("Public specialist labels", "Собственный кабинет"),
    "per_lesson": pgettext_lazy("Public specialist labels", "{amount} ₼ за занятие"),
    "at_location": pgettext_lazy("Public specialist labels", "по адресу приёма"),
    "free": pgettext_lazy("Public specialist labels", "Бесплатно"),
    "month": pgettext_lazy("Public specialist labels", "Месячный абонемент"),
    "package": pgettext_lazy("Public specialist labels", "Пакет занятий"),
    "single": pgettext_lazy("Public specialist labels", "Разовое занятие"),
    "per_month": pgettext_lazy("Public specialist labels", "в месяц"),
    "saving": pgettext_lazy("Public specialist labels", "выгода {value}%"),
    "minutes": pgettext_lazy("Public specialist labels", "мин"),
    "session": pgettext_lazy("Public specialist labels", "занятие"),
}
_LANGUAGE_NAMES = {
    "az": pgettext_lazy("Specialist language names", "Азербайджанский"),
    "ru": pgettext_lazy("Specialist language names", "Русский"),
    "en": pgettext_lazy("Specialist language names", "Английский"),
}
_LESSON_COUNT = npgettext_lazy("Specialist lesson count", "%(count)s занятие", "%(count)s занятий", number="count")


@lru_cache(maxsize=64)
def _label(key, language):
    # The compiled text is static for the lifetime of a worker.
    with override(language):
        return str(_LABELS[key])


def _legacy_price(low, high, language):
    if low is not None and high is not None:
        return format_price_range(low, high, language)['full']
    if low is not None:
        return _label('from_price', language).format(value=format_price_amount(low))
    if high is not None:
        return _label('to_price', language).format(value=format_price_amount(high))
    return ''


def _tariff_amount(amount, language):
    """Whole manats stay short (30); fractional sums always show gapiks (32,50)."""
    value = Decimal(str(amount)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    text = str(int(value)) if value == value.to_integral_value() else format(value, 'f')
    return text if language == 'en' else text.replace('.', ',')


def _lesson_price_label(amount, language):
    if Decimal(str(amount)) == 0:
        return _label('free', language)
    return _label('per_lesson', language).format(amount=_tariff_amount(amount, language))


def _sessions_label(count, language):
    with override(language):
        return _LESSON_COUNT % {"count": count}


def specialist_card_price(specialist, language, locations=(), *, lower=None, upper=None):
    amount = specialist.lesson_price
    if amount is not None:
        sorted_price = getattr(specialist, '_single_price', None)
        if sorted_price is not None and sorted_price != amount:
            return f"{_lesson_price_label(sorted_price, language)} · {_label('at_location', language)}"
        if (lower is None or lower <= amount) and (upper is None or amount <= upper):
            return _lesson_price_label(amount, language)
        # This profile matched an active location at a different price.
        fees = [loc.price_per_session for loc in locations if loc.price_per_session is not None
                and (lower is None or lower <= loc.price_per_session)
                and (upper is None or loc.price_per_session <= upper)]
        if fees:
            return f"{_lesson_price_label(min(fees), language)} · {_label('at_location', language)}"
        return ''

    low, high = specialist.price_from, specialist.price_to
    if low is None and high is None:
        fees = [loc.price_per_session for loc in locations if loc.price_per_session is not None]
        if fees:
            low, high = min(fees), max(fees)
    price = _legacy_price(low, high, language)
    if not price:
        return ''
    if specialist.duration_minutes:
        session = f"{specialist.duration_minutes} {_label('minutes', language)}"
    else:
        session = _label('session', language)
    return f'{price} / {session}'


def public_lesson_packages(specialist, language):
    from catalog.forms_specialist_pricing import normalize_pricing_packages

    packages = []
    if not isinstance(specialist.pricing_packages, list):
        return packages
    for raw in specialist.pricing_packages:
        try:
            row, = normalize_pricing_packages([raw])
        except ValidationError:
            continue
        total = Decimal(row['amount'])
        unit = (total / row['sessions']).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        sessions = _sessions_label(row['sessions'], language)
        if row['period'] == 'month':
            sessions = f"{sessions} {_label('per_month', language)}"
        base = specialist.lesson_price
        saving = 0
        if base and unit < base:
            saving = int(((base - unit) * 100 / base).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        packages.append({
            'period': row['period'], 'sessions': row['sessions'],
            'title': _label(row['period'], language), 'sessions_label': sessions,
            'total': _tariff_amount(total, language),
            'unit_price': _lesson_price_label(unit, language) if row['sessions'] > 1 else '',
            'saving_label': _label('saving', language).format(value=saving) if saving >= 1 else '',
        })
    return packages


def public_single_lesson(specialist, language):
    """The always-bookable single lesson shown first in the pricing card."""
    if specialist.lesson_price is None:
        return None
    details = []
    if specialist.lesson_type:
        details.append(str(specialist.get_lesson_type_display()))
    if specialist.duration_minutes:
        unit = _label('minutes', language)
        details.append(f'{specialist.duration_minutes} {unit}')
    free = specialist.lesson_price == 0
    return {
        'title': _label('single', language), 'details': ' · '.join(details), 'is_free': free,
        'total': _label('free', language) if free else f"{_tariff_amount(specialist.lesson_price, language)} ₼",
    }


def _public_labels(specialist, language):
    price = (_lesson_price_label(specialist.lesson_price, language) if specialist.lesson_price is not None
             else _legacy_price(specialist.price_from, specialist.price_to, language) or '—')
    age = format_age_range(specialist.age_from, specialist.age_to, language)
    phone = safe_phone(specialist.phone)
    try:
        whatsapp = normalize_whatsapp(specialist.whatsapp)
    except ValidationError:
        whatsapp = ''
    rating = specialist.rating_avg or 0
    rating_percent = max(0, min(100, round(rating * 20))) if math.isfinite(rating) else 0
    with override(language):
        languages = [str(label) for code, label in _LANGUAGE_NAMES.items()
                     if getattr(specialist, f'language_{code}')]
    return {
        'price_label': price,
        'packages': public_lesson_packages(specialist, language),
        'single_lesson': public_single_lesson(specialist, language),
        'age_label': f"{age} {_label('years', language)}" if age else _label('any_age', language),
        'phone_href': f'tel:{phone}' if phone else '',
        'whatsapp_url': f'https://wa.me/{whatsapp.lstrip("+")}' if whatsapp else '',
        'languages': languages,
        'rating_percent': rating_percent,
        'format_label': public_format_label(specialist, language) or '—',
    }


def _map_locations(locations, language):
    """Plain data only: consumers must use JSON serialization and text DOM nodes."""
    result = []
    for location in locations:
        try:
            lat, lng = float(location.lat), float(location.lng)
        except (TypeError, ValueError, OverflowError):
            continue
        if not (math.isfinite(lat) and math.isfinite(lng) and -90 <= lat <= 90 and -180 <= lng <= 180):
            continue
        result.append({
            'lat': lat, 'lng': lng, 'address': location.address or '',
            # Preserve the existing unlink-only behavior for hidden place names.
            'place_name': location.place.name_i18n(language) if location.place else _label('private_office', language),
        })
    return result


def public_profile_context(specialist):
    current, past, future = [], [], []
    today = timezone.localdate()
    links = specialist.employment_links.select_related(
        'organization', 'organization__owner', 'specialist__verified_person_user'
    ).order_by('-start_date', '-pk')
    for item in links:
        # An unconfirmed invitation is never public employment history.
        if not (item.person_confirmed_at and item.organization_confirmed_at):
            continue
        org = item.organization
        if not visible(org):
            continue
        person = item.specialist
        live_consent = bool(
            person.verified_person_user_id and person.person_verified_at
            and person.verified_person_user.is_active
            and org.owner_id and org.owner.is_active
            and item.person_user_id == person.verified_person_user_id
            and item.person_confirmed_by_id == person.verified_person_user_id
            and item.organization_owner_id == org.owner_id
            and item.organization_confirmed_by_id == org.owner_id
            and item.organization_ownership_version == org.ownership_version
        )
        if item.status == SpecialistEmployment.CANCELLED or (item.end_date and item.end_date < today):
            item.temporal_state = 'history'
            past.append(item)
        elif item.status == SpecialistEmployment.ACTIVE and live_consent:
            if item.start_date > today:
                item.temporal_state = 'future'
                future.append(item)
            else:
                item.temporal_state = 'current'
                current.append(item)

    from catalog.services.features import is_organizations_section_enabled
    orgs_enabled = is_organizations_section_enabled()
    for item in current + past + future:
        item.organization_linkable = orgs_enabled and visible(item.organization)

    formats = profile_format_codes(specialist)
    active_locs = (list(specialist.practice_locations.filter(is_active=True)
                       .select_related('place', 'region', 'district', 'metro')) if 'office' in formats else [])
    for loc in active_locs:
        loc.is_place_visible = bool(loc.place and visible(loc.place))

    language = language_code()
    map_locations = _map_locations(active_locs, language)
    visit_area = ""
    if "visit" in formats and specialist.visit_region_id:
        if specialist.visit_citywide:
            with override(language):
                coverage = pgettext("Specialist session formats", "Весь город")
        else:
            coverage = ", ".join(d.name_i18n(language) for d in specialist.visit_districts.filter(region_id=specialist.visit_region_id))
        if coverage:
            visit_area = f"{specialist.visit_region.name_i18n(language)} · {coverage}"

    from catalog.services.specialist_subjects import SUBJECTS, profile_subjects
    return {
        'specialist_subjects': profile_subjects(specialist, language),
        'specialist_categories': [s for s in specialist.specializations.all() if s.code not in SUBJECTS],
        'specialist_public': _public_labels(specialist, language),
        'specialist_map_locations': map_locations,
        'specialist_visit_area': visit_area,
        'has_coords': bool(map_locations),
        'specialist_current_employment': current,
        'specialist_past_employment': past,
        'specialist_future_employment': future,
        'specialist_active_practice_locations': active_locs,
        'organizations_section_enabled': orgs_enabled,
        # Retired private addresses stay visible only in the person's workspace.
        'practice_history': [],
    }
