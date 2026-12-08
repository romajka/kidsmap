"""Typed Event price and explicit registration, with conservative legacy reads."""
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.utils import timezone
from django.utils.translation import npgettext, override

from catalog.services.locations import localize_address_text, normalize_to_key
from catalog.services.phone_numbers import normalize_phone, normalize_whatsapp
from catalog.services.ui_translation import pgettext


EVENT_UI_CONFIG = {
    'priceFields': {'legacy': ['price_text'], 'free': [], 'fixed': ['price_amount', 'price_currency'],
        'from': ['price_amount', 'price_currency'], 'range': ['price_amount', 'price_amount_max', 'price_currency'], 'unknown': []},
    'registrationFields': {'phone': ['phone'], 'whatsapp': ['whatsapp'], 'link': ['registration_url']},
}
# Exact labels only: "free entry, workshop 15 AZN" must never become free.
_FREE_TOKEN = r'(?:pulsuz|ödənişsiz|бесплатно|free|0(?:[.,]0{1,2})?(?:\s*azn)?)'
LEGACY_FREE_PATTERN = rf'^\s*{_FREE_TOKEN}(?:\s*[/|]\s*{_FREE_TOKEN})*\s*$'


def legacy_is_free(value):
    return bool(re.fullmatch(LEGACY_FREE_PATTERN, str(value or ''), re.IGNORECASE))


def is_free(event):
    return event.price_mode == 'free' or (event.price_mode == 'legacy' and legacy_is_free(event.price_text))


def _amount(value):
    return format(Decimal(value), 'f').rstrip('0').rstrip('.') if Decimal(value) % 1 else str(int(Decimal(value)))


def price_display(event):
    mode = event.price_mode
    if is_free(event):
        return pgettext("Event price", "Бесплатно")
    if mode == 'unknown':
        return pgettext("Event price", "Уточнить стоимость")
    if mode in {'fixed', 'from', 'range'} and event.price_amount is not None:
        amount = _amount(event.price_amount)
        if mode == 'range' and event.price_amount_max is not None:
            amount += '–' + _amount(event.price_amount_max)
        value = f'{amount} {event.price_currency}'
        if mode == 'from':
            return pgettext("Event price", "от {value}").format(value=value)
        return value
    return str(event.price_text or '').strip()


def _registration_url(event):
    method = event.registration_method
    try:
        if method == 'phone':
            number = normalize_phone(event.phone)
            return 'tel:'+number if number else ''
        if method == 'whatsapp':
            number = normalize_whatsapp(event.whatsapp)
            return 'https://wa.me/'+number.lstrip('+') if number else ''
        if method == 'link':
            value = str(event.registration_url or '').strip()
            URLValidator(schemes=['http', 'https'])(value)
            parsed = urlsplit(value)
            if parsed.username or parsed.password:
                return ''
            return value
    except (ValidationError, ValueError):
        pass
    return ''


def registration(event):
    method = event.registration_method
    url = _registration_url(event)
    availability = ''
    checked_at = event.ticket_availability_checked_at
    if method == 'link' and url and checked_at and event.ticket_availability in event.TicketAvailability.values:
        now = timezone.now()
        if now - timedelta(hours=24) <= checked_at <= now:
            availability = event.ticket_availability
    if method == 'phone':
        label = pgettext("Event registration", "Позвонить")
    elif method == 'whatsapp':
        label = 'WhatsApp'
    elif method == 'link':
        if availability == event.TicketAvailability.SOLD_OUT:
            label = pgettext("Event registration", "Проверить наличие")
        else:
            label = pgettext("Event registration", "Записаться")
    else:
        label = ''
    return {'url': url, 'label': label, 'kind': method, 'availability': availability}


def localize_event_address(value, language):
    address = localize_address_text(value, language)
    if language != 'ru' or not address:
        return address

    parts = []
    for segment in address.split(', '):
        if segment.casefold() == 'баку город':
            segment = 'Баку'
        avenue = re.fullmatch(r'Neftçilər prospekti(?: (\d.*))?', segment, re.IGNORECASE)
        if avenue:
            parts.append('проспект Нефтяников')
            if avenue[1]:
                parts.append(avenue[1])
        else:
            parts.append(segment)
    return ', '.join(parts)


def russian_event_age_label(low, high):
    if low is None and high is None:
        return ""
    with override("ru"):
        if low is not None and high is not None:
            bounds = str(low) if low == high else f"{low}–{high}"
            return npgettext(
                "Event age interval", "%(age)s год", "%(age)s лет", abs(int(high)),
            ) % {"age": bounds}
        if low == 0:
            return pgettext("Event age", "С рождения")
        if low is not None:
            return npgettext(
                "Event minimum age", "От %(age)s года", "От %(age)s лет", abs(int(low)),
            ) % {"age": low}
        return npgettext(
            "Event maximum age", "До %(age)s года", "До %(age)s лет", abs(int(high)),
        ) % {"age": high}


def public_detail_venue(event, language):
    """Resolve one venue for the detail header, visit panel and Event schema.

    Current Place geography can disprove a match, but never supplies the
    occurrence's address or coordinates. Those belong to its approved snapshot.
    """
    if event.event_format == event.FORMAT_ONLINE:
        return {}, None
    venue = event.public_venue(language)
    if not event.related_place_id:
        return venue, None

    from catalog.services.public_presentation import present
    place = event.related_place
    shown = present(place, language)
    if not shown["visible"] or not shown["name"]:
        return venue, None

    def normalize(value):
        return " ".join(str(value or "").casefold().split())

    saved_name = normalize(venue.get("label"))
    names = {normalize(value) for value in (place.name, place.name_az, place.name_ru, place.name_en)}
    if saved_name and saved_name not in names:
        return venue, None
    saved_address = normalize(venue.get("address"))
    current_address = normalize(localize_event_address(place.address_i18n(language), language))
    if saved_address and current_address and saved_address != current_address:
        return venue, None
    saved_district = normalize_to_key(venue.get("district"))
    current_district = normalize_to_key(place.district)
    if saved_district and current_district and saved_district != current_district:
        return venue, None
    same_point = False
    if all(venue.get(field) is not None and getattr(place, field) is not None for field in ("lat", "lng")):
        try:
            same_point = all(
                abs(float(venue[field]) - float(getattr(place, field))) <= 0.00001
                for field in ("lat", "lng")
            )
        except (TypeError, ValueError):
            return venue, None
        if not same_point:
            return venue, None
    # A district alone cannot identify a venue. An empty legacy snapshot can
    # safely reuse just the public name the visitor sees in the hero.
    same_address = saved_address and saved_address == current_address
    if any(venue.values()) and not (saved_name or same_address or same_point):
        return venue, None
    return {**venue, "label": shown["name"]}, shown


def detail_errors(event, original=None):
    """Validate supplied data even for drafts, without requiring unfinished fields."""
    errors = {}
    mode = event.price_mode
    if mode not in EVENT_UI_CONFIG['priceFields']:
        errors['price_mode'] = pgettext("Event form", "Выберите тип цены.")
    if event.price_currency not in {'AZN', 'USD', 'EUR'}:
        errors['price_currency'] = pgettext("Event form", "Выберите валюту.")
    amounts = {}
    for field in ('price_amount', 'price_amount_max'):
        value = getattr(event, field)
        if value is not None:
            try:
                number = Decimal(str(value))
                if not number.is_finite() or number < 0 or number >= Decimal('100000000') or number.as_tuple().exponent < -2:
                    raise InvalidOperation
                amounts[field] = number
            except (InvalidOperation, ValueError, TypeError):
                errors[field] = pgettext("Event form", "Укажите корректную цену.")
    if mode in {'fixed', 'from', 'range'} and event.price_amount is None:
        errors['price_amount'] = pgettext("Event form", "Укажите цену.")
    if mode == 'range':
        if event.price_amount_max is None:
            errors['price_amount_max'] = pgettext("Event form", "Укажите верхнюю цену.")
        elif 'price_amount' in amounts and 'price_amount_max' in amounts and amounts['price_amount_max'] < amounts['price_amount']:
            errors['price_amount_max'] = pgettext("Event form", "Верхняя цена меньше нижней.")
    if event.registration_method not in EVENT_UI_CONFIG['registrationFields']:
        errors['registration_method'] = pgettext("Event form", "Выберите способ записи.")
    for field, normalizer in (('phone', normalize_phone), ('whatsapp', normalize_whatsapp)):
        # Old phone text may be retained on an unrelated edit. A fresh
        # submission/publication calls this without original and validates it.
        if field == 'phone' and original is not None and event.phone == original.phone:
            continue
        if getattr(event, field):
            try:
                normalizer(getattr(event, field))
            except ValidationError as exc:
                errors[field] = exc.messages[0]
    if event.registration_url and not _registration_url(type('Link', (), {'registration_method':'link', 'registration_url':event.registration_url})()):
        errors['registration_url'] = pgettext("Event form", "Укажите ссылку http:// или https:// без пароля.")
    if event.age_from is not None and event.age_to is not None and event.age_from > event.age_to:
        errors['age_to'] = pgettext("Event form", "Возраст «до» меньше «от».")
    return errors
