from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import time

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import get_language, gettext as _, gettext_lazy, gettext_noop, override, pgettext_lazy

from catalog.services.place_editorial import split_public_text


SCHEDULE_NOTE_FIELDS = ("schedule_note_az", "schedule_note_ru", "schedule_note_en")
SCHEDULE_TEXT_FIELDS = ("schedule", *SCHEDULE_NOTE_FIELDS)
TICKET_CALENDAR_SCHEDULE_ERROR = gettext_lazy(
    "Уберите из расписания места часы, взятые из календаря продажи билетов."
)
_TICKET_OPERATOR = r"\biTicket\b(?:\.az)?(?:['’]s|[-–]d[əa])?"
_TICKET_CALENDAR = r"(?:(?:təqvim|cədvəl|календар|расписани)\w{0,12}|calendar|schedule)"
_TICKET_CALENDAR_ATTRIBUTION = re.compile(
    rf"(?:{_TICKET_OPERATOR}[\s:]+(?:{_TICKET_CALENDAR}|lists\b|shows\b|указывает\b|показывает\b)"
    rf"|{_TICKET_CALENDAR}\s+(?:(?:в|на|of|on|from)\s+)?{_TICKET_OPERATOR})",
    re.IGNORECASE,
)
_CLOCK_TIME = re.compile(r"\b[0-9]{1,2}:[0-5][0-9]\b")

_BOOKING_CALENDAR = re.compile(
    r"\b(?:(?:ticket(?:ing)?|booking|reservation)\s+calendar"
    r"|(?:календар|расписани)\w*\s+(?:продаж\w+\s+билет\w*|бронировани\w*)"
    r"|(?:bilet satışı|rezervasiya|bron)\s+təqvim\w*)\b",
    re.IGNORECASE,
)


def is_ticket_calendar_hours(value: str) -> bool:
    """Recognize clocks explicitly attributed to the ticket calendar."""
    if not value:
        return False
    return any(
        _CLOCK_TIME.search(sentence)
        and (_TICKET_CALENDAR_ATTRIBUTION.search(sentence) or _BOOKING_CALENDAR.search(sentence))
        for sentence in re.split(r"(?<=[.!?;])\s+|[\r\n]+", value)
    )


WEEKDAY_ORDER = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAY_CHOICES = tuple((value, value) for value in WEEKDAY_ORDER)

SHORT_DAY_LABELS = {
    "mon": gettext_noop("Пн"),
    "tue": gettext_noop("Вт"),
    "wed": gettext_noop("Ср"),
    "thu": gettext_noop("Чт"),
    "fri": gettext_noop("Пт"),
    "sat": gettext_noop("Сб"),
    "sun": gettext_noop("Вс"),
}

SCHEDULE_MODE_LABELS = {
    "regular": pgettext_lazy("Public place schedule mode", "Расписание"),
    "always_open": pgettext_lazy("Public place schedule mode", "Круглосуточно"),
    "by_appointment": pgettext_lazy("Public place schedule mode", "По предварительной записи"),
    "variable": pgettext_lazy("Public place schedule mode", "Переменное расписание"),
    "events": pgettext_lazy("Public place schedule mode", "Ближайшие мероприятия"),
}

CLOSED_DAY_LABEL = pgettext_lazy("Place schedule closed day", "Закрыто")
FULL_DAY_LABEL = pgettext_lazy("Place schedule full day", "Круглосуточно")
SHORT_FULL_DAY_LABEL = pgettext_lazy("Place schedule short full day", "круглосуточно")

WEEKDAY_LABELS = {
    "mon": pgettext_lazy("Place schedule weekday", "Понедельник"),
    "tue": pgettext_lazy("Place schedule weekday", "Вторник"),
    "wed": pgettext_lazy("Place schedule weekday", "Среда"),
    "thu": pgettext_lazy("Place schedule weekday", "Четверг"),
    "fri": pgettext_lazy("Place schedule weekday", "Пятница"),
    "sat": pgettext_lazy("Place schedule weekday", "Суббота"),
    "sun": pgettext_lazy("Place schedule weekday", "Воскресенье"),
}

TODAY_STATUS_LABELS = {
    "open": pgettext_lazy("Place schedule daily status", "Сегодня открыто"),
    "closed": pgettext_lazy("Place schedule daily status", "Сегодня закрыто"),
}

CURRENT_STATUS_LABELS = {
    "open": pgettext_lazy("Place schedule current status", "Сейчас открыто"),
    "closed": pgettext_lazy("Place schedule current status", "Сейчас закрыто"),
}

EVENT_MONTHS = (
    pgettext_lazy("Place schedule event month", "января"),
    pgettext_lazy("Place schedule event month", "февраля"),
    pgettext_lazy("Place schedule event month", "марта"),
    pgettext_lazy("Place schedule event month", "апреля"),
    pgettext_lazy("Place schedule event month", "мая"),
    pgettext_lazy("Place schedule event month", "июня"),
    pgettext_lazy("Place schedule event month", "июля"),
    pgettext_lazy("Place schedule event month", "августа"),
    pgettext_lazy("Place schedule event month", "сентября"),
    pgettext_lazy("Place schedule event month", "октября"),
    pgettext_lazy("Place schedule event month", "ноября"),
    pgettext_lazy("Place schedule event month", "декабря"),
)


def _schedule_lang(language=None) -> str:
    lang = (language or get_language() or "ru").split("-")[0]
    return lang if lang in ("az", "ru", "en") else "ru"


def _schedule_label(message, language: str) -> str:
    if language == get_language():
        return str(message)
    with override(language):
        return str(message)


def schedule_mode_label(place, language=None) -> str:
    lang = _schedule_lang(language)
    mode = getattr(place, "schedule_mode", "regular") or "regular"
    return _schedule_label(SCHEDULE_MODE_LABELS.get(mode, SCHEDULE_MODE_LABELS["regular"]), lang)


def _public_schedule_note(place, lang) -> str:
    if not hasattr(place, "schedule_note_i18n"):
        return ""
    note = (place.schedule_note_i18n(lang) or "").strip()
    return "" if is_ticket_calendar_hours(note) else split_public_text(note)[0]


def _is_closed_place(place) -> bool:
    return getattr(place, "operating_state", "") == "closed" and bool(
        getattr(place, "operating_state_approved_at", None)
    )


def _format_event_date(value, lang: str) -> str:
    local_value = timezone.localtime(value) if timezone.is_aware(value) else value
    month = _schedule_label(EVENT_MONTHS[local_value.month - 1], lang)
    if lang == "en":
        return f"{month} {local_value.day}"
    return f"{local_value.day} {month}"


def _upcoming_place_events(place, limit=3):
    if not getattr(place, "pk", None) or not getattr(place, "events", None):
        return []
    from catalog.services.features import is_events_section_enabled

    if not is_events_section_enabled():
        return []
    now = timezone.now()
    prefetched = getattr(place, "_prefetched_objects_cache", {}).get("events")
    if prefetched is not None:
        candidates = [
            event for event in prefetched
            if event.status == "published"
            and event.deleted_at is None
            and event.start_datetime is not None
            and event.end_datetime is not None
            and event.end_datetime >= now
        ]
        return sorted(candidates, key=lambda event: (event.start_datetime, event.id))[:limit]
    return list(
        place.events.filter(
            status="published",
            deleted_at__isnull=True,
            start_datetime__isnull=False,
            end_datetime__gte=now,
        ).order_by("start_datetime", "id")[:limit]
    )


def build_default_schedule_payload() -> list[dict[str, object]]:
    return [
        {
            "weekday": weekday,
            "is_closed": True,
            "is_24_hours": False,
            "intervals": [],
        }
        for weekday in WEEKDAY_ORDER
    ]


def parse_schedule_payload(raw_value) -> list[dict[str, object]]:
    if isinstance(raw_value, list):
        return raw_value
    if isinstance(raw_value, dict):
        return raw_value.get("days") or []

    text = str(raw_value or "").strip()
    if not text:
        return []

    try:
        payload = json.loads(text)
    except (TypeError, ValueError, json.JSONDecodeError):
        return []

    if isinstance(payload, dict):
        return payload.get("days") or []
    if isinstance(payload, list):
        return payload
    return []


def dump_schedule_payload(days: list[dict[str, object]]) -> str:
    return json.dumps(days, ensure_ascii=False)


def is_meaningful_schedule(days: list[dict[str, object]]) -> bool:
    for day in days or []:
        if day.get("is_closed"):
            continue
        if day.get("is_24_hours"):
            return True
        for interval in day.get("intervals") or []:
            start, end = _parse_time(interval.get("start")), _parse_time(interval.get("end"))
            if start is not None and end is not None and start != end:
                return True
    return False


def is_complete_week(days: list[dict[str, object]]) -> bool:
    return {day["weekday"] for day in days} == set(WEEKDAY_ORDER)


def schedule_editor_display_days(days, errors=None):
    known_days = {day["weekday"]: day for day in days}
    return [
        {**known_days.get(day["weekday"], day),
         "is_unknown": day["weekday"] not in known_days,
         "errors": (errors or {}).get(day["weekday"], [])}
        for day in build_default_schedule_payload()
    ]


def weekday_full_label(weekday: str, language=None) -> str:
    lang = _schedule_lang(language)
    label = WEEKDAY_LABELS.get(weekday)
    return _schedule_label(label, lang) if label is not None else weekday


def weekday_short_label(weekday: str, language=None) -> str:
    lang = _schedule_lang(language)
    with override(lang):
        return _(SHORT_DAY_LABELS.get(weekday, weekday))


def _coerce_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _parse_time(raw_value: str) -> time | None:
    text = str(raw_value or "").strip()
    if not text:
        return None
    try:
        hours, minutes = text.split(":", 1)
        hour_value = int(hours)
        minute_value = int(minutes)
        if hour_value < 0 or hour_value > 23 or minute_value < 0 or minute_value > 59:
            return None
        return time(hour=hour_value, minute=minute_value)
    except (TypeError, ValueError):
        return None


def _format_time(value: time) -> str:
    return value.strftime("%H:%M")


def _localized_closed_label(language=None) -> str:
    return _schedule_label(CLOSED_DAY_LABEL, _schedule_lang(language))


def _localized_around_clock_label(language=None) -> str:
    return _schedule_label(FULL_DAY_LABEL, _schedule_lang(language))


@dataclass(slots=True)
class ScheduleValidationResult:
    days: list[dict[str, object]]
    errors: dict[str, list[str]]

    @property
    def is_valid(self) -> bool:
        return not self.errors


def validate_schedule_payload(raw_value) -> ScheduleValidationResult:
    # Display parsing is deliberately forgiving for old saved drafts. A writer
    # must distinguish a missing input from corrupt syntax or schema instead of
    # interpreting corruption as an explicit week of closed days.
    payload = raw_value
    if payload is None or (isinstance(payload, str) and not payload.strip()):
        payload = []
    elif isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (TypeError, ValueError):
            payload = None
    if isinstance(payload, dict):
        payload = payload.get('days')
    invalid = not isinstance(payload, list)
    raw_days = payload if isinstance(payload, list) else []
    seen_weekdays = set()
    for day in raw_days:
        if not isinstance(day, dict) or day.get('weekday') not in WEEKDAY_ORDER:
            invalid = True
            continue
        weekday = day['weekday']
        if weekday in seen_weekdays:
            invalid = True
        seen_weekdays.add(weekday)
        intervals = day.get('intervals', [])
        if intervals is not None and (not isinstance(intervals, list)
                or any(not isinstance(interval, dict) for interval in intervals)):
            invalid = True
        if any(isinstance(day.get(flag), (dict, list)) for flag in ('is_closed', 'is_24_hours')):
            invalid = True
    if invalid:
        return ScheduleValidationResult(days=[],
            errors={'__all__': [_("Проверьте расписание работы.")]})
    if not raw_days:
        return ScheduleValidationResult(days=[], errors={})
    indexed_raw = {}
    for item in raw_days:
        if not isinstance(item, dict):
            continue
        weekday = str(item.get("weekday") or "").strip()
        if weekday in WEEKDAY_ORDER and weekday not in indexed_raw:
            indexed_raw[weekday] = item

    normalized_days: list[dict[str, object]] = []
    errors: dict[str, list[str]] = {}

    for weekday in WEEKDAY_ORDER:
        day_payload = indexed_raw.get(weekday)
        if day_payload is None:
            continue
        if day_payload.get("is_closed") is None and not (
            _coerce_bool(day_payload.get("is_24_hours")) or day_payload.get("intervals")
        ):
            continue
        is_closed = _coerce_bool(day_payload.get("is_closed", False))
        is_24_hours = _coerce_bool(day_payload.get("is_24_hours", False))
        raw_intervals = day_payload.get("intervals") or []
        normalized_intervals: list[dict[str, str]] = []
        parsed_intervals: list[tuple[time, time]] = []
        day_errors: list[str] = []

        if is_closed:
            is_24_hours = False
            raw_intervals = []
        elif is_24_hours:
            raw_intervals = []
        else:
            for raw_interval in raw_intervals:
                if not isinstance(raw_interval, dict):
                    continue
                start_raw = str(raw_interval.get("start") or "").strip()
                end_raw = str(raw_interval.get("end") or "").strip()
                if not start_raw and not end_raw:
                    continue
                if not start_raw or not end_raw:
                    day_errors.append(_("Для интервала укажите и начало, и конец."))
                    continue

                start_value = _parse_time(start_raw)
                end_value = _parse_time(end_raw)
                if start_value is None or end_value is None:
                    day_errors.append(_("Время должно быть в формате HH:MM."))
                    continue
                if start_value == end_value:
                    day_errors.append(_("Начало и конец интервала не должны совпадать."))
                    continue
                if start_value > end_value:
                    day_errors.append(_("Интервал не может переходить через полночь. Разделите его на два дня."))
                    continue

                parsed_intervals.append((start_value, end_value))

            parsed_intervals.sort(key=lambda item: (item[0], item[1]))
            deduplicated: list[tuple[time, time]] = []
            seen = set()
            for item in parsed_intervals:
                key = (_format_time(item[0]), _format_time(item[1]))
                if key in seen:
                    continue
                seen.add(key)
                deduplicated.append(item)
            parsed_intervals = deduplicated

            previous_end: time | None = None
            for start_value, end_value in parsed_intervals:
                if previous_end is not None and start_value < previous_end:
                    day_errors.append(_("Интервалы одного дня не должны пересекаться."))
                    break
                previous_end = end_value

            normalized_intervals = [
                {"start": _format_time(start_value), "end": _format_time(end_value)}
                for start_value, end_value in parsed_intervals
            ]
            if not normalized_intervals and not day_errors:
                day_errors.append(_("Добавьте хотя бы один интервал, отметьте «24 часа» или закройте день."))

        normalized_days.append(
            {
                "weekday": weekday,
                "is_closed": is_closed,
                "is_24_hours": is_24_hours,
                "intervals": normalized_intervals,
            }
        )
        if day_errors:
            errors[weekday] = day_errors

    return ScheduleValidationResult(days=normalized_days, errors=errors)


def load_public_schedule_rows(places):
    """Load weekly schedules on the read-only card snapshot without model hydration."""
    from catalog.models import PlaceScheduleDay

    by_place = {place.pk: [] for place in places}
    # The outer join retains closed and all-day rows with no intervals.
    rows = PlaceScheduleDay.objects.filter(place_id__in=by_place).order_by(
        "order", "pk", "intervals__order", "intervals__pk",
    ).values_list(
        "place_id", "weekday", "is_closed", "is_24_hours", "intervals__start_time", "intervals__end_time",
    )
    for place_id, *row in rows:
        by_place[place_id].append(row)
    for place in places:
        place._public_schedule_rows = by_place[place.pk]


def _related_schedule_rows(days):
    for day in days:
        identity = (day.weekday, day.is_closed, day.is_24_hours)
        intervals = day.intervals.all()
        if not intervals:
            yield (*identity, None, None)
        for interval in intervals:
            yield (*identity, interval.start_time, interval.end_time)


def serialize_place_schedule(place) -> list[dict[str, object]]:
    if not getattr(place, "pk", None):
        return []

    rows = getattr(place, "_public_schedule_rows", None)
    if rows is None:
        manager = getattr(place, "schedule_days", None)
        if manager is None:
            return []
        rows = _related_schedule_rows(manager.all())

    days_by_weekday = {}
    for weekday, is_closed, is_24_hours, start, end in rows:
        day = days_by_weekday.setdefault(weekday, {
            "weekday": weekday,
            "is_closed": is_closed,
            "is_24_hours": is_24_hours,
            "intervals": [],
        })
        if start is not None:
            day["intervals"].append({"start": start.strftime("%H:%M"), "end": end.strftime("%H:%M")})

    return [days_by_weekday[weekday] for weekday in WEEKDAY_ORDER if weekday in days_by_weekday]


def public_weekly_schedule_days(place) -> list[dict[str, object]]:
    """Read usable stored days without inventing a day off for a missing day."""
    days = []
    for day in serialize_place_schedule(place):
        if day["is_closed"] or day["is_24_hours"]:
            days.append(day)
            continue
        intervals = [item for item in day["intervals"] if item["start"] != item["end"]]
        if intervals:
            days.append({**day, "intervals": intervals})
    return days


@transaction.atomic
def sync_place_schedule(place, days: list[dict[str, object]]) -> None:
    from catalog.models import PlaceScheduleDay, PlaceScheduleInterval

    checked = validate_schedule_payload(days)
    if checked.errors:
        raise ValidationError({'structured_schedule': _("Проверьте расписание работы.")})
    days = checked.days
    place.schedule_days.all().delete()
    if not days:
        return

    created_days: dict[str, PlaceScheduleDay] = {}
    for order, day in enumerate(days):
        created_day = PlaceScheduleDay.objects.create(
            place=place,
            weekday=day["weekday"],
            is_closed=bool(day["is_closed"]),
            is_24_hours=bool(day["is_24_hours"]),
            order=order,
        )
        created_days[created_day.weekday] = created_day

    interval_objects: list[PlaceScheduleInterval] = []
    for day in days:
        schedule_day = created_days[day["weekday"]]
        for order, interval in enumerate(day.get("intervals") or []):
            start_value = _parse_time(interval.get("start"))
            end_value = _parse_time(interval.get("end"))
            if start_value is None or end_value is None:
                continue
            interval_objects.append(
                PlaceScheduleInterval(
                    schedule_day=schedule_day,
                    start_time=start_value,
                    end_time=end_value,
                    order=order,
                )
            )
    if interval_objects:
        PlaceScheduleInterval.objects.bulk_create(interval_objects)


def schedule_signature(day: dict[str, object]) -> tuple:
    intervals = tuple((item["start"], item["end"]) for item in (day.get("intervals") or []))
    return (bool(day.get("is_closed")), bool(day.get("is_24_hours")), intervals)


def build_schedule_rows(days: list[dict[str, object]], language=None) -> list[dict[str, object]]:
    lang = _schedule_lang(language)
    if not days:
        return []

    rows: list[dict[str, object]] = []
    current_group: list[dict[str, object]] = []
    current_signature: tuple | None = None

    def flush_group():
        nonlocal current_group, current_signature
        if not current_group:
            return
        first_weekday = current_group[0]["weekday"]
        last_weekday = current_group[-1]["weekday"]
        if len(current_group) == 1:
            day_label = weekday_full_label(first_weekday, lang)
        else:
            day_label = f"{weekday_full_label(first_weekday, lang)}–{weekday_full_label(last_weekday, lang)}"

        if current_group[0]["is_closed"]:
            lines = [_localized_closed_label(lang)]
        elif current_group[0]["is_24_hours"]:
            lines = [_localized_around_clock_label(lang)]
        else:
            lines = [f"{item['start']}–{item['end']}" for item in current_group[0]["intervals"]]
        rows.append({
            "days": day_label,
            "lines": lines,
            "is_closed": current_group[0]["is_closed"],
            "is_24_hours": current_group[0]["is_24_hours"],
        })
        current_group = []
        current_signature = None

    for day in days:
        signature = schedule_signature(day)
        if current_signature is None or (
            signature == current_signature and
            WEEKDAY_ORDER.index(day["weekday"]) == WEEKDAY_ORDER.index(current_group[-1]["weekday"]) + 1
        ):
            current_group.append(day)
            current_signature = signature
            continue
        flush_group()
        current_group.append(day)
        current_signature = signature

    flush_group()
    return rows


def build_schedule_summary(days: list[dict[str, object]], language=None) -> str:
    return "\n".join(
        f"{row['days']}  {'; '.join(row['lines'])}"
        for row in build_schedule_rows(days, language)
    )


def _text_schedule_row(text):
    return {"days": "", "time": text, "lines": [text], "is_closed": False, "url": ""}


def _public_schedule_rows(place, lang, mode, days, note, event_limit):
    if mode in {"always_open", "by_appointment"}:
        return [_text_schedule_row(_schedule_label(SCHEDULE_MODE_LABELS[mode], lang))]
    if mode == "variable":
        return [_text_schedule_row(note)] if note else []
    if mode == "events":
        rows = []
        for event in _upcoming_place_events(place, event_limit):
            name = (event.name_i18n(lang) or "").strip()
            if not name:
                continue
            starts_at = timezone.localtime(event.start_datetime) if timezone.is_aware(event.start_datetime) else event.start_datetime
            event_text = f"{starts_at:%H:%M} · {name}"
            rows.append({
                **_text_schedule_row(event_text),
                "days": _format_event_date(event.start_datetime, lang),
                "url": event.get_absolute_url(),
            })
        return rows

    if days:
        public_rows = []
        all_day_label = _schedule_label(SHORT_FULL_DAY_LABEL, lang)
        for row in build_schedule_rows(days, lang):
            lines = [all_day_label] if row["is_24_hours"] and not row["is_closed"] else row["lines"]
            public_rows.append({**row, "lines": lines, "time": ", ".join(lines), "url": ""})
        return public_rows

    legacy_text = (getattr(place, "schedule", "") or "").strip()
    if not is_ticket_calendar_hours(legacy_text):
        text, _credits = split_public_text(legacy_text)
        if text:
            return [_text_schedule_row(text)]
    return []


def build_public_schedule_rows(place, language=None, *, event_limit=3) -> list[dict[str, object]]:
    if _is_closed_place(place):
        return []
    lang = _schedule_lang(language)
    mode = getattr(place, "schedule_mode", "regular") or "regular"
    days = public_weekly_schedule_days(place) if mode == "regular" else []
    return _public_schedule_rows(place, lang, mode, days, _public_schedule_note(place, lang), event_limit)


def build_place_detail_schedule(place, language=None) -> dict[str, object]:
    """Use one set of public facts for the poster and schedule section."""
    if _is_closed_place(place):
        return {"rows": [], "week": [], "open_status": {}, "note": "", "has_details": False}

    lang = _schedule_lang(language)
    mode = getattr(place, "schedule_mode", "regular") or "regular"
    days = public_weekly_schedule_days(place) if mode == "regular" else []
    note = _public_schedule_note(place, lang)
    rows = _public_schedule_rows(place, lang, mode, days, note, 3)
    has_details = bool(rows or note)
    week_days = days
    if mode == "always_open":
        week_days = [
            {"weekday": weekday, "is_closed": False, "is_24_hours": True}
            for weekday in WEEKDAY_ORDER
        ]
    if len(rows) == 1 and rows[0]["time"] == note:
        note = ""

    return {
        "rows": rows,
        "week": _public_schedule_week(week_days, lang),
        "open_status": _open_status(mode, days, lang),
        "note": note,
        "has_details": has_details,
    }


def build_public_schedule_summary(place, language=None) -> str:
    rows = build_public_schedule_rows(place, language)
    return "\n".join(
        f"{row['days']}  {row['time']}".strip()
        for row in rows
        if row.get("time")
    )


def _today_weekday_key() -> str:
    return WEEKDAY_ORDER[timezone.localdate().weekday()]


def _day_display_lines(day: dict[str, object], language=None) -> list[str]:
    lang = _schedule_lang(language)
    if day["is_closed"]:
        return [_localized_closed_label(lang)]
    if day["is_24_hours"]:
        with override(lang):
            return [_("24 часа")]
    return [f"{item['start']}–{item['end']}" for item in day.get("intervals") or []]


def _public_schedule_week(days, lang) -> list[dict[str, object]]:
    if not days:
        return []

    with override(lang):
        labels = {day: _(label) for day, label in SHORT_DAY_LABELS.items()}
    today = _today_weekday_key()
    cells = []
    for day in days:
        weekday = day["weekday"]
        cells.append(
            {
                "weekday": weekday,
                "label": labels.get(weekday, weekday),
                "full_label": weekday_full_label(weekday, lang),
                "lines": _day_display_lines(day, lang),
                "is_closed": bool(day["is_closed"]),
                "is_24_hours": bool(day["is_24_hours"]),
                "is_today": weekday == today,
            }
        )
    return cells


def build_open_status(place, language=None) -> dict[str, object]:
    """Current opening status, or an empty result when the schedule cannot answer."""
    if _is_closed_place(place):
        return {}
    mode = getattr(place, "schedule_mode", "regular") or "regular"
    days = public_weekly_schedule_days(place) if mode == "regular" else []
    return _open_status(mode, days, _schedule_lang(language))


def _open_status(mode, days, lang) -> dict[str, object]:
    if mode == "always_open":
        label = _schedule_label(TODAY_STATUS_LABELS["open"], lang)
        with override(lang):
            return {"is_open": True, "label": label, "time": _("24 часа")}
    if not days:
        return {}

    today = _today_weekday_key()
    by_weekday = {day["weekday"]: day for day in days}
    day = by_weekday.get(today)
    yesterday = by_weekday.get(WEEKDAY_ORDER[WEEKDAY_ORDER.index(today) - 1])
    now = timezone.localtime().strftime("%H:%M")
    # Legacy schedules can still have intervals that continue after midnight.
    overnight = [] if not yesterday or yesterday["is_closed"] else [
        item for item in yesterday["intervals"] if item["end"] < item["start"]
    ]
    continuing_until = max((item["end"] for item in overnight if now < item["end"]), default="")
    if continuing_until and (not day or day["is_closed"]):
        label = _schedule_label(CURRENT_STATUS_LABELS["open"], lang)
        return {"is_open": True, "label": label, "time": f"00:00–{continuing_until}"}
    if not day:
        return {}
    if day["is_closed"]:
        labels = CURRENT_STATUS_LABELS if overnight else TODAY_STATUS_LABELS
        label = _schedule_label(labels["closed"], lang)
        return {"is_open": False, "label": label, "time": ""}
    lines = _day_display_lines(day, lang)
    if day["is_24_hours"]:
        return {"is_open": True, "label": _schedule_label(TODAY_STATUS_LABELS["open"], lang), "time": lines[0]}

    is_open = bool(continuing_until) or any(
        item["start"] <= now and (now < item["end"] or item["end"] < item["start"])
        for item in day["intervals"]
    )
    if continuing_until:
        lines.insert(0, f"00:00–{continuing_until}")
    return {
        "is_open": is_open,
        "label": _schedule_label(CURRENT_STATUS_LABELS["open" if is_open else "closed"], lang),
        "time": " · ".join(lines),
    }
