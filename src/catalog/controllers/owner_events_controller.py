from dataclasses import dataclass
from types import SimpleNamespace
from datetime import datetime
from django.db import transaction
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext, pgettext
from django.utils.translation import gettext_lazy as _

from catalog.models import Event
from catalog.forms import OwnerEventForm

@dataclass
class EventActionResponse:
    ok: bool
    message: str
    event: Event | None = None
    form: OwnerEventForm | None = None
    error_code: str = ""

def _event_required_missing(event: Event) -> list[str]:
    from catalog.services.event_readiness import required_missing
    missing = required_missing(event)
    # Organisers must say which language the event is held in; staff may still
    # publish older or imported events without it.
    if not str(getattr(event, 'languages', '') or '').strip():
        from catalog.services.ui_translation import pgettext
        missing.append(pgettext("Event publication", "Укажите язык проведения."))
    return missing


def _managed_event(request, pk):
    from catalog.services.event_domain import require_manage_event
    event = get_object_or_404(Event, pk=pk, deleted_at__isnull=True)
    require_manage_event(request.user, event)
    return event


def _values(form):
    from catalog.services.event_domain import CONTENT_FIELDS, ORGANIZER_FIELDS
    event = form.save(commit=False)
    return {key: getattr(event, key) for key in CONTENT_FIELDS | ORGANIZER_FIELDS}


def _save_form(request, form, draft_save_only, event=None):
    from django.core.exceptions import ValidationError
    from catalog.services import event_domain
    if not form.is_valid():
        return EventActionResponse(ok=False, message=_("Ошибка в форме."), form=form, event=event)
    try:
        with transaction.atomic():
            if event is None:
                saved = event_domain.create_event(actor=request.user, values=_values(form))
            else:
                saved = event_domain.save_event(actor=request.user, event_id=event.pk, values=_values(form), expected_updated_at=form.cleaned_data.get('expected_updated_at'))
            if not draft_save_only:
                saved = event_domain.submit_event(actor=request.user, event_id=saved.pk, expected_updated_at=saved.updated_at.isoformat())
        return EventActionResponse(ok=True, message=_("Qaralama saxlanıldı.") if draft_save_only else _("Tədbir moderasiyaya göndərildi."), event=saved)
    except ValidationError as exc:
        if hasattr(exc, 'error_dict'):
            for field, errors in exc.error_dict.items():
                form.add_error(field if field in form.fields else None, errors)
        else:
            form.add_error(None, exc.messages)
        return EventActionResponse(ok=False, message=_("Ошибка в форме."), form=form, event=event, error_code=validation_code(exc))


def create_event(request, data, files, draft_save_only: bool) -> EventActionResponse:
    form=OwnerEventForm(data=data, files=files, user=request.user, draft_save_only=draft_save_only)
    return _save_form(request, form, draft_save_only)


def edit_event(request, pk: int, data, files, draft_save_only: bool) -> EventActionResponse:
    event=_managed_event(request, pk)
    if event.status not in {'draft', 'rejected'}:
        return EventActionResponse(ok=False, message=_("Tədbir yalnız qaralama və ya rədd edildikdən sonra redaktə oluna bilər."), event=event)
    form=OwnerEventForm(data=data, files=files, instance=event, user=request.user, draft_save_only=draft_save_only)
    return _save_form(request, form, draft_save_only, event)


def submit_event_for_review(request, pk: int) -> EventActionResponse:
    from django.core.exceptions import ValidationError
    from catalog.services.event_domain import submit_event
    event=_managed_event(request, pk)
    missing=_event_required_missing(event)
    if missing:
        return EventActionResponse(ok=False, message=_("Заполните перед отправкой: %(fields)s.") % {'fields': ', '.join(str(item) for item in missing)}, event=event)
    try:
        saved=submit_event(actor=request.user, event_id=pk, expected_updated_at=request.POST.get('expected_updated_at'))
        return EventActionResponse(ok=True, message=_("Tədbir moderasiyaya göndərildi."), event=saved)
    except ValidationError as exc:
        return EventActionResponse(ok=False, message='; '.join(exc.messages), event=event)


def delete_event(request, pk: int) -> EventActionResponse:
    from django.core.exceptions import ValidationError
    from catalog.services.event_domain import delete_event as delete
    event=_managed_event(request, pk)
    try:
        delete(actor=request.user, event_id=pk, expected_updated_at=request.POST.get('expected_updated_at'))
        return EventActionResponse(ok=True, message=_("Tədbir silindi."), event=event)
    except ValidationError as exc:
        return EventActionResponse(ok=False, message='; '.join(exc.messages), event=event)


def repeat_event(request, pk: int) -> EventActionResponse:
    from django.core.exceptions import ValidationError
    from catalog.services.event_domain import repeat_event as repeat
    event = _managed_event(request, pk)
    try:
        repeated = repeat(actor=request.user, event_id=pk, expected_updated_at=request.POST.get('expected_updated_at'))
        return EventActionResponse(ok=True, message=_('Создан похожий черновик. Укажите новые даты.'), event=repeated)
    except ValidationError as exc:
        return EventActionResponse(ok=False, message='; '.join(exc.messages), event=event, error_code=validation_code(exc))


def validation_code(exc):
    errors = [item for values in exc.error_dict.values() for item in values] if hasattr(exc, 'error_dict') else exc.error_list
    return 'stale_version' if any(getattr(item, 'code', None) == 'stale_version' for item in errors) else 'validation_error'


def _entry_messages():
    return {
        "venueRequired": pgettext(
            "Event editor browser messages",
            "Выберите доступную площадку или собственный адрес.",
        ),
        "fieldsReady": pgettext(
            "Event editor browser messages",
            "Поля заполнены. При отправке сервер проверит значения, даты и права.",
        ),
        "errorCount": pgettext("Event editor browser messages", "Ошибок: "),
        "preview": {
            "dateMissing": pgettext("Event editor browser messages", "Дата и время не указаны"),
            "title": gettext("Название мероприятия (AZ)"),
            "organizerMissing": pgettext("Event editor browser messages", "Организатор не выбран"),
            "online": gettext("Онлайн"),
            "inPerson": gettext("Очно"),
            "addressOptional": gettext("Физический адрес не требуется"),
            "addressMissing": pgettext("Event editor browser messages", "Адрес не указан"),
            "ageYears": gettext("лет"),
            "ageMaximum": pgettext("Event editor browser messages", "До "),
            "ageUnknown": pgettext("Event editor browser messages", "Возраст уточняется"),
            "minutes": gettext("мин."),
        },
        "photo": {
            "selectionFailed": pgettext("Event editor browser messages", "Не удалось выбрать фото"),
            "sourceTooLarge": pgettext(
                "Event editor browser messages",
                "Исходник превышает лимит сервера. Выберите меньший файл.",
            ),
            "unsupportedType": pgettext("Event editor browser messages", "Выберите JPG, PNG, WEBP или HEIC/HEIF."),
            "selected": pgettext("Event editor browser messages", "Выбранное фото"),
            "previewUnavailable": pgettext(
                "Event editor browser messages",
                "Предпросмотр недоступен; файл проверит сервер.",
            ),
        },
        "saveStatus": {
            "unsaved": pgettext("Event editor browser messages", "Ещё не сохранено на сервере"),
            "saved": pgettext("Event editor browser messages", "Данные сохранены на сервере"),
            "loaded": pgettext("Event editor browser messages", "Данные загружены с сервера"),
            "dirty": pgettext("Event editor browser messages", "Есть несохранённые изменения"),
            "saving": pgettext("Event editor browser messages", "Сохранение…"),
            "error": pgettext("Event editor browser messages", "Изменения не сохранены. Исправьте ошибки."),
            "conflict": pgettext("Event editor browser messages", "Конфликт версии. Изменения не сохранены."),
        },
        "recovery": {
            "storageUnavailable": pgettext(
                "Event editor browser messages",
                "Хранилище браузера недоступно. Сохраняйте черновик кнопкой.",
            ),
            "conflict": pgettext(
                "Event editor browser messages",
                "Версия сервера изменилась. Сравните ввод ниже; восстановление старой версии заблокировано. "
                "Файл выберите заново.",
            ),
            "offer": pgettext(
                "Event editor browser messages",
                "Восстановление только по вашему выбору. Это локальная копия, не сохранение на сервере. Файл "
                "нужно выбрать заново.",
            ),
            "form": pgettext("Event editor browser messages", "Форма: "),
            "server": pgettext("Event editor browser messages", "Сервер: "),
            "copy": pgettext("Event editor browser messages", "Копия: "),
        },
    }


def entry_context(request, form, event=None, error_code=''):
    """UI inventory follows the current owner submission contract, not admin rules."""
    from catalog.services.locations import init_location_fields
    venues = list(form.fields['related_place'].queryset)
    for venue in venues:
        location = SimpleNamespace(initial={})
        init_location_fields(location, venue)
        venue.event_region = location.initial['region']
        venue.event_district = location.initial['district']
    requirements = [
        {'field': name, 'label': str(form.fields[name].label), 'physical': False}
        for name in form.SUBMIT_REQUIRED_FIELDS
    ]
    requirements.append({'field':'address', 'label':str(form.fields['address'].label), 'physical':True})
    requirements.append({'field':'price_mode', 'label':str(form.fields['price_mode'].label)})
    # UI only checks presence. Predicates and field maps come from the server;
    # numeric validity, dates, contact syntax and authority remain server checks.
    for selector, mapping in (('price_mode', form.event_ui_config['priceFields']), ('registration_method', form.event_ui_config['registrationFields'])):
        for name in dict.fromkeys(name for fields in mapping.values() for name in fields):
            requirements.append({'field':name, 'label':str(form.fields[name].label),
                'when':{'field':selector, 'values':[mode for mode,fields in mapping.items() if name in fields]}})
    requirements.insert(0, {'field': 'organizer_organization', 'oneOf': ['organizer_organization', 'organizer_specialist'], 'label': str(_('Организатор мероприятия'))})
    marker = request.session.pop('owner_event_explicit_save', None)
    identity = str(event.pk) if event else 'create'
    key = f'km-owner-event-v2:{request.user.pk}:{identity}'
    saved = bool(marker and event and marker.get('entity') == identity and marker.get('revision') == event.updated_at.isoformat())
    current = Event.objects.filter(pk=event.pk).first() if event and error_code == 'stale_version' else None
    from catalog.services.event_readiness import has_possible_duplicate
    venue_value = form['related_place'].value()
    venue_unavailable = bool(venue_value)
    if str(venue_value or '').isdigit():
        venue_unavailable = not form.fields['related_place'].queryset.filter(pk=venue_value).exists()
    revision = current or event
    return {
        'event_ui_config': {**form.event_ui_config, 'copy': _entry_messages()},
        'event_possible_duplicate': has_possible_duplicate(form.instance),
        'event_venues': venues,
        'event_requirements': requirements,
        'event_error_code': error_code,
        'event_recovery_key': key,
        'event_recovery_clear_key': marker.get('key', '') if marker else '',
        'event_explicit_saved': saved,
        'event_server_version': revision.updated_at.isoformat() if revision else '',
        'event_current': current,
        'event_venue_unavailable': venue_unavailable,
    }


from django import forms
from django.utils.dateparse import parse_datetime
from zoneinfo import ZoneInfo


class BakuDateTimeField(forms.DateTimeField):
    def to_python(self, value):
        if value in self.empty_values:
            return None
        if isinstance(value, str):
            try:
                value = parse_datetime(value)
            except ValueError:
                value = None
        if not isinstance(value, datetime):
            raise forms.ValidationError(_('Укажите дату и время в формате ГГГГ-ММ-ДД ЧЧ:ММ.'))
        return timezone.make_aware(value, ZoneInfo('Asia/Baku')) if timezone.is_naive(value) else value


class EventOccurrenceForm(forms.Form):
    expected_updated_at = forms.CharField(widget=forms.HiddenInput())
    reason = forms.CharField(label=_('Причина'), max_length=2000, widget=forms.Textarea(attrs={'class': 'field', 'rows': 3}))
    start_datetime = BakuDateTimeField(label=_('Новое начало (Asia/Baku)'), required=False, widget=forms.DateTimeInput(attrs={'class': 'field', 'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'))
    end_datetime = BakuDateTimeField(label=_('Новое окончание (Asia/Baku)'), required=False, widget=forms.DateTimeInput(attrs={'class': 'field', 'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'))

    def __init__(self, *args, reschedule=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.reschedule = reschedule
        for name in ('start_datetime', 'end_datetime'):
            self.fields[name].required = reschedule

    def clean(self):
        values = super().clean()
        start, end = values.get('start_datetime'), values.get('end_datetime')
        if self.reschedule and start and end and end <= start:
            self.add_error('end_datetime', _('Время окончания должно быть позже времени начала.'))
        return values


def change_occurrence(request, pk, reschedule=False):
    from django.core.exceptions import ValidationError
    from catalog.services import event_domain
    event = _managed_event(request, pk)
    form = EventOccurrenceForm(request.POST, reschedule=reschedule)
    if not form.is_valid():
        return EventActionResponse(False, _('Ошибка в форме.'), event, form)
    try:
        values = {'actor': request.user, 'event_id': pk, 'expected_updated_at': form.cleaned_data['expected_updated_at'], 'reason': form.cleaned_data['reason']}
        if reschedule:
            saved = event_domain.reschedule_event(**values, start_datetime=form.cleaned_data['start_datetime'], end_datetime=form.cleaned_data['end_datetime'])
        else:
            saved = event_domain.cancel_event(**values)
        return EventActionResponse(True, _('Мероприятие перенесено.') if reschedule else _('Мероприятие отменено.'), saved)
    except ValidationError as exc:
        messages = exc.messages if validation_code(exc) == 'stale_version' else [_('Действие отклонено: проверьте состояние мероприятия, причину и новый интервал. Начавшееся, прошедшее или отменённое мероприятие нельзя перенести; для него нужен новый ID.')]
        form.add_error(None, messages)
        return EventActionResponse(False, _('Ошибка в форме.'), event, form, validation_code(exc))
