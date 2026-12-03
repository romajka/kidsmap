from __future__ import annotations

from urllib.parse import parse_qs

from django.utils.translation import override, pgettext_lazy

from catalog.services.options import sort_translated_values
from catalog.services.seo_landing_visibility import seo_landing_place_queryset


JUDO_COMPARISON_KEY = "judo"
_JUDO_QUERY_VALUES = frozenset({"judo", "дзюдо", "cüdo", "cudo", "dzudo"})

_LABELS = {
    "summary_title": pgettext_lazy("Judo comparison", "Данные по реальным секциям дзюдо"),
    "sections": pgettext_lazy("Judo comparison", "Опубликованные секции"),
    "price": pgettext_lazy("Judo comparison", "Известный сопоставимый диапазон цен"),
    "price_missing": pgettext_lazy(
        "Judo comparison", "Сопоставимый диапазон цены указан не у всех секций: {known} из {total}.",
    ),
    "price_complete": pgettext_lazy("Judo comparison", "Сопоставимый диапазон цены указан у всех секций."),
    "districts": pgettext_lazy("Judo comparison", "Представленные районы"),
    "metro": pgettext_lazy("Judo comparison", "Ближайшие станции метро"),
    "age": pgettext_lazy("Judo comparison", "Возраст детей"),
    "comparison_title": pgettext_lazy("Judo comparison", "Сравнение секций дзюдо"),
    "name": pgettext_lazy("Judo comparison", "Название"),
    "district": pgettext_lazy("Judo comparison", "Район"),
    "age_column": pgettext_lazy("Judo comparison", "Возраст"),
    "price_column": pgettext_lazy("Judo comparison", "Цена"),
    "schedule": pgettext_lazy("Judo comparison", "Расписание или формат"),
    "card": pgettext_lazy("Judo comparison", "Карточка"),
    "details": pgettext_lazy("Judo comparison", "Открыть карточку"),
    "missing": pgettext_lazy("Judo comparison", "Не указано"),
    "no_places": pgettext_lazy("Judo comparison", "В этой подборке пока нет опубликованных секций."),
    "updated": pgettext_lazy("Judo comparison", "Последнее обновление данных"),
    "from_age": pgettext_lazy("Judo comparison", "От {value} лет"),
    "to_age": pgettext_lazy("Judo comparison", "До {value} лет"),
    "age_range": pgettext_lazy("Judo comparison", "{minimum}–{maximum} лет"),
    "open_age": pgettext_lazy("Judo comparison", "От {minimum} лет, верхняя граница не указана"),
    "price_range": pgettext_lazy("Judo comparison", "{minimum}–{maximum} AZN"),
    "lessons_per_week": pgettext_lazy("Judo comparison", "Занятий в неделю: {value}"),
    "lessons_per_month": pgettext_lazy("Judo comparison", "Занятий в месяц: {value}"),
}


def is_judo_landing(*, seo_slug: str, page: dict) -> bool:
    if str(page.get("comparison_key") or "").strip().casefold() == JUDO_COMPARISON_KEY:
        return True

    query = parse_qs(str(page.get("catalog_query") or "").lstrip("?"))
    search_term = str((query.get("q") or [""])[-1]).strip().casefold()
    subcategory = str((query.get("subcategory") or [""])[-1]).strip().casefold()
    return search_term in _JUDO_QUERY_VALUES or subcategory in _JUDO_QUERY_VALUES


def _age_label(place, labels: dict[str, str]) -> str:
    if place.age_from is not None and place.age_to is not None:
        return labels["age_range"].format(minimum=place.age_from, maximum=place.age_to)
    if place.age_from is not None:
        return labels["from_age"].format(value=place.age_from)
    if place.age_to is not None:
        return labels["to_age"].format(value=place.age_to)
    return labels["missing"]


def _price_bounds(place) -> tuple[int | None, int | None]:
    values = [value for value in (place.price_from, place.price_to) if value is not None]
    return (min(values), max(values)) if values else (None, None)


def _price_text(value):
    from catalog.services.pricing_plans import format_price_amount
    return format_price_amount(value)


def build_judo_landing_aggregates(*, seo_slug: str, page: dict, language_code: str) -> dict | None:
    if not is_judo_landing(seo_slug=seo_slug, page=page):
        return None

    language_code = language_code if language_code in ("az", "ru", "en") else "az"
    queryset = (
        seo_landing_place_queryset(str(page.get("catalog_query") or ""))
        .prefetch_related(None)
        .select_related("category", "subcategory")
    )

    with override(language_code):
        labels = {key: str(label) for key, label in _LABELS.items()}
        from catalog.services.pricing_plans import prefetch_place_pricing_records
        places = prefetch_place_pricing_records(queryset)
        rows = []
        districts = set()
        metros = set()
        price_minimums = []
        price_maximums = []
        known_price_count = 0
        known_age_minimums = []
        known_age_maximums = []
        has_open_ended_age = False

        for place in places:
            district = place.district_i18n(language_code)
            metro = place.metro_i18n(language_code)
            if district:
                districts.add(district)
            if metro:
                metros.add(metro)

            price_minimum, price_maximum = _price_bounds(place)
            if price_minimum is not None:
                known_price_count += 1
                price_minimums.append(price_minimum)
                price_maximums.append(price_maximum)

            if place.age_from is not None:
                known_age_minimums.append(place.age_from)
            if place.age_to is not None:
                known_age_maximums.append(place.age_to)
            if place.age_from is not None and (place.age_open_ended or place.age_to is None):
                has_open_ended_age = True

            pricing = [f"{label}: {value}" for label, value in place.pricing_options]
            # schedule_days supports closed/24-hour states and represents opening
            # hours in parts of the current UI. Do not present it as class times.
            schedule_or_format = (place.schedule or "").strip()
            if not schedule_or_format:
                format_parts = []
                if place.lesson_format:
                    format_parts.append(place.get_lesson_format_display())
                if place.lessons_per_week is not None:
                    format_parts.append(labels["lessons_per_week"].format(value=place.lessons_per_week))
                if place.lessons_per_month is not None:
                    format_parts.append(labels["lessons_per_month"].format(value=place.lessons_per_month))
                schedule_or_format = " · ".join(format_parts)

            rows.append(
                {
                    "name": place.name_i18n(language_code),
                    "district": district or labels["missing"],
                    "metro": metro or labels["missing"],
                    "age": _age_label(place, labels),
                    "prices": pricing or [labels["missing"]],
                    "schedule_or_format": schedule_or_format or labels["missing"],
                    "url": place.get_absolute_url(),
                }
            )

        rows.sort(key=lambda row: row["name"].casefold())
        total = len(places)
        price_min = min(price_minimums) if price_minimums else None
        price_max = max(price_maximums) if price_maximums else None
        age_min = min(known_age_minimums) if known_age_minimums else None
        age_max = None if has_open_ended_age else (max(known_age_maximums) if known_age_maximums else None)

        if price_min is None:
            price_range_label = labels["missing"]
        elif price_min == price_max:
            price_range_label = f"{_price_text(price_min)} AZN"
        else:
            price_range_label = labels["price_range"].format(minimum=_price_text(price_min), maximum=_price_text(price_max))

        if age_min is None and age_max is None:
            age_range_label = labels["missing"]
        elif has_open_ended_age and age_min is not None:
            age_range_label = labels["open_age"].format(minimum=age_min)
        elif age_min is None:
            age_range_label = labels["to_age"].format(value=age_max)
        elif age_max is None:
            age_range_label = labels["from_age"].format(value=age_min)
        else:
            age_range_label = labels["age_range"].format(minimum=age_min, maximum=age_max)

        coverage_template = labels["price_complete"] if known_price_count == total and total else labels["price_missing"]
        price_coverage_label = coverage_template.format(known=known_price_count, total=total)

        return {
            "labels": labels,
            "count": total,
            "price_min": price_min,
            "price_max": price_max,
            "price_range_label": price_range_label,
            "known_price_count": known_price_count,
            "price_coverage_complete": bool(total and known_price_count == total),
            "price_coverage_label": price_coverage_label,
            "districts": sort_translated_values(districts),
            "metros": sort_translated_values(metros),
            "age_min": age_min,
            "age_max": age_max,
            "age_open_ended": has_open_ended_age,
            "age_range_label": age_range_label,
            "rows": rows,
            "last_updated_at": max((place.updated_at for place in places), default=None),
        }
