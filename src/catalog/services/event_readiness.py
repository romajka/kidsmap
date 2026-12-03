"""One new-publication contract for owner, reviewer and admin entry surfaces."""
from django.utils import timezone
from catalog.services.event_presentation import detail_errors
from catalog.services.ui_translation import pgettext


def publication_errors(event, *, allow_missing_organizer=False):
    errors = detail_errors(event)
    required = {
        'name_az': (event.name_az, pgettext("Event publication", "Укажите название на AZ.")),
        'category': (event.category_id, pgettext("Event publication", "Выберите категорию.")),
        'description_az': (event.description_az, pgettext("Event publication", "Добавьте описание на AZ.")),
        'photo': (event.photo, pgettext("Event publication", "Добавьте обложку.")),
        # Parents choose by language: every published event states it.
        'languages': (getattr(event, 'languages', ''), pgettext("Event publication", "Укажите язык проведения.")),
    }
    for field, (value, message) in required.items():
        if not value or isinstance(value, str) and not value.strip():
            errors[field] = message
    organizer_count = bool(event.organizer_organization_id) + bool(event.organizer_specialist_id)
    if organizer_count > 1 or (organizer_count == 0 and not allow_missing_organizer):
        errors['organizer_organization'] = pgettext("Event publication", "Выберите одного организатора.")
    start, end = event.start_datetime, event.end_datetime
    if not start or timezone.is_naive(start):
        errors['start_datetime'] = pgettext("Event publication", "Укажите начало мероприятия.")
    if not end or timezone.is_naive(end):
        errors['end_datetime'] = pgettext("Event publication", "Укажите окончание мероприятия.")
    elif not errors.get('start_datetime') and end <= start:
        errors['end_datetime'] = pgettext("Event publication", "Окончание должно быть позже начала.")
    elif end <= timezone.now():
        errors['end_datetime'] = pgettext("Event publication", "Мероприятие уже завершилось.")
    if event.price_mode == 'legacy' and not str(event.price_text or '').strip():
        errors['price_mode'] = pgettext("Event publication", "Выберите цену или «Уточнить».")
    if not event.registration['url']:
        field = {'phone':'phone', 'whatsapp':'whatsapp', 'link':'registration_url'}.get(event.registration_method, 'registration_method')
        errors.setdefault(field, pgettext("Event publication", "Укажите выбранный способ записи."))
    if event.event_format != 'online':
        address = event.address
        if event.related_place_id:
            # Same source as capture_venue_snapshot; permission/availability remains domain-owned.
            address = event.related_place.address
        if not str(address or '').strip():
            errors['address'] = pgettext("Event publication", "Укажите адрес площадки.")
    return errors


def required_missing(event):
    return list(publication_errors(event).values())


def has_possible_duplicate(event):
    from catalog.models import Event
    if not event.start_datetime or not str(event.name_az or '').strip():
        return False
    matches = Event.objects.filter(
        deleted_at__isnull=True, name_az__iexact=event.name_az.strip(), start_datetime=event.start_datetime,
    ).exclude(pk=event.pk)
    if event.organizer_organization_id or event.organizer_specialist_id:
        return matches.filter(
            organizer_organization_id=event.organizer_organization_id,
            organizer_specialist_id=event.organizer_specialist_id,
        ).exists()
    if event.related_place_id:
        return matches.filter(related_place_id=event.related_place_id).exists()
    if event.address.strip():
        return matches.filter(address__iexact=event.address.strip()).exists()
    return False
