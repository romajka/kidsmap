"""Read-only review cues. Never interprets a visual diff as permission to publish."""
import json
import re
from difflib import SequenceMatcher
from django.core.exceptions import FieldDoesNotExist
from django.utils.translation import override, pgettext, pgettext_lazy

from catalog.services.permanent_place_rules import place_editor_language


_TARIFF_LABELS = {
    "product_type": pgettext_lazy("Moderation tariff details", "Тип тарифа"),
    "lesson_format": pgettext_lazy("Moderation tariff details", "Формат"),
    "charge_role": pgettext_lazy("Moderation tariff details", "Назначение платежа"),
    "billing_mode": pgettext_lazy("Moderation tariff details", "Оплата"),
    "billing_interval": pgettext_lazy("Moderation tariff details", "Период оплаты"),
    "billing_interval_count": pgettext_lazy("Moderation tariff details", "Длительность периода"),
    "billing_cycles": pgettext_lazy("Moderation tariff details", "Количество платежей"),
    "price_kind": pgettext_lazy("Moderation tariff details", "Вид цены"),
    "price": pgettext_lazy("Moderation tariff details", "Стоимость"),
    "price_min": pgettext_lazy("Moderation tariff details", "Цена от"),
    "price_max": pgettext_lazy("Moderation tariff details", "Цена до"),
    "currency": pgettext_lazy("Moderation tariff details", "Валюта"),
    "quantity": pgettext_lazy("Moderation tariff details", "Количество"),
    "quantity_unit": pgettext_lazy("Moderation tariff details", "Единица"),
    "sessions_per_week": pgettext_lazy("Moderation tariff details", "Занятий в неделю"),
    "sessions_per_month": pgettext_lazy("Moderation tariff details", "Занятий в месяц"),
    "is_unlimited": pgettext_lazy("Moderation tariff details", "Безлимит"),
    "validity_interval": pgettext_lazy("Moderation tariff details", "Срок использования"),
    "validity_interval_count": pgettext_lazy("Moderation tariff details", "Длительность"),
    "valid_from": pgettext_lazy("Moderation tariff details", "Действует с"),
    "valid_until": pgettext_lazy("Moderation tariff details", "Действует до"),
    "audience_type": pgettext_lazy("Moderation tariff details", "Для кого"),
    "age_from": pgettext_lazy("Moderation tariff details", "Возраст от"),
    "age_to": pgettext_lazy("Moderation tariff details", "Возраст до"),
    "min_people": pgettext_lazy("Moderation tariff details", "Минимум участников"),
    "max_people": pgettext_lazy("Moderation tariff details", "Максимум участников"),
    "day_type": pgettext_lazy("Moderation tariff details", "Дни"),
    "is_required": pgettext_lazy("Moderation tariff details", "Обязательный платёж"),
    "is_trial": pgettext_lazy("Moderation tariff details", "Пробное занятие"),
    "is_active": pgettext_lazy("Moderation tariff details", "Активен"),
    "source_url": pgettext_lazy("Moderation tariff details", "Источник"),
}

_CHANGE_LABELS = {
    'added': pgettext_lazy("Place moderation comparison", "Добавлено"),
    'removed': pgettext_lazy("Place moderation comparison", "Удалено"),
    'changed': pgettext_lazy("Place moderation comparison", "Изменено"),
    'unchanged': pgettext_lazy("Place moderation comparison", "Совпадает с текущим"),
}

def _localized(label):
    with override(place_editor_language()):
        return str(label)


def review_copy():
    with override(place_editor_language()):
        return {
            'title': pgettext("Place moderation comparison", "Что изменено"),
            'pending': pgettext("Place moderation comparison", "Правки ждут проверки"),
            'fields': pgettext("Place moderation comparison", "Полей в предложении"),
            'help': pgettext(
                "Place moderation comparison",
                "Сравните выделенные фрагменты. На сайте изменения появятся только после одобрения.",
            ),
            'draft': pgettext(
                "Place moderation comparison",
                "Это сохранённый черновик. Он ещё не отправлен на проверку.",
            ),
            'history': pgettext(
                "Place moderation comparison",
                "Сравнение с текущими данными. Решение по этой заявке уже принято.",
            ),
            'review': pgettext("Place moderation comparison", "Сравнить и проверить"),
            'attention': pgettext("Place moderation comparison", "На что обратить внимание"),
            'empty': pgettext("Place moderation comparison", "В предложении нет изменённых полей."),
            'now': pgettext("Place moderation comparison", "Сейчас"),
            'proposed': pgettext("Place moderation comparison", "Предложено"),
            'new': pgettext(
                "Place moderation comparison",
                "Новая карточка: проверьте все данные перед первой публикацией.",
            ),
            'decision': pgettext("Place moderation comparison", "Решение по заявке"),
            'decision_help': pgettext(
                "Place moderation comparison",
                "Напишите, что проверено или что нужно исправить. При доработке или отказе автор увидит"
                " причину в кабинете.",
            ),
            'return_help': pgettext(
                "Place moderation comparison",
                "Автор сможет исправить данные и отправить их снова.",
            ),
            'details': pgettext("Place moderation comparison", "Все данные для сверки"),
            'details_changed': pgettext(
                "Place moderation comparison",
                "Изменены дополнительные данные. Раскройте все данные для сверки.",
            ),
        }


def review_hint(key):
    with override(place_editor_language()):
        if key in {'district', 'region', 'metro', 'address', 'lat', 'lng', 'location_override'}:
            return pgettext("Place moderation comparison", "Сверьте адрес, район и точку на карте.")
        if key.startswith(('price', 'custom_price')) or key in {'pricing_plans', 'nested_pricing', 'payment_type'}:
            return pgettext("Place moderation comparison", "Проверьте сумму, период оплаты и условия тарифа.")
        if key in {'administration_name', 'administration_phone'}:
            return pgettext(
                "Place moderation comparison",
                "Сверьте название и телефон администрации с официальным источником.",
            )
        if key.startswith('phone') or key in {'website', 'instagram', 'whatsapp_number', 'contact_email'}:
            return pgettext("Place moderation comparison", "Проверьте, что контакт принадлежит этому месту и работает.")
        if key in {'photo', 'cover_photo', 'gallery', 'logo'}:
            return pgettext("Place moderation comparison", "Сверьте место на фото, качество и права на использование.")
        if 'schedule' in key or key in {'start_datetime', 'end_datetime'}:
            return pgettext("Place moderation comparison", "Проверьте дни, время и исключения в расписании.")
        return pgettext(
            "Place moderation comparison",
            "Сверьте новые данные с источником; проверьте, не удалено ли важное.",
        )


def _empty(value):
    return value is None or value == '' or value == [] or value == {}


def _structured_text(value, key):
    """Readable review, including inactive/future tariffs; no public-only filtering."""
    if key == 'structured_schedule' and isinstance(value, list):
        from catalog.services.place_schedule import build_schedule_summary
        return build_schedule_summary(value)
    if key == 'pricing_plans' and isinstance(value, list):
        from catalog.models import PricingPlan
        lines = []
        for index, plan in enumerate(value, 1):
            if not isinstance(plan, dict):
                return None
            # Keep every nonempty business field; IDs/order are available in raw details.
            parts = []
            for field in PricingPlan._meta.concrete_fields:
                if field.is_relation or field.name in {'id', 'sort_order', 'created_at', 'updated_at', 'verified_at'}:
                    continue
                item = plan.get(field.name)
                if _empty(item):
                    continue
                if isinstance(item, bool):
                    if field.name != 'is_active' and not item:
                        continue
                    item = _localized(pgettext_lazy(
                        "Place moderation comparison",
                        "Да",
                    )) if item else _localized(pgettext_lazy(
                        "Place moderation comparison",
                        "Нет",
                    ))
                elif field.choices:
                    item = dict(field.flatchoices).get(item, item)
                parts.append(f'{_tariff_label(field.name)}: {item}')
            lines.append(f'{index}. ' + '\n   '.join(parts))
        return '\n\n'.join(lines) or _localized(pgettext_lazy("Place moderation comparison", "Нет тарифов"))
    if key == 'nested_pricing' and isinstance(value, dict):
        lines = []
        for activity in value.get('activities', []):
            for group in activity.get('groups', []):
                name = lambda row: row.get('name_az') or row.get('name_ru') or row.get('name_en') or '—'
                lines.append(f'{name(activity)} · {name(group)}\n' +
                             (_structured_text(group.get('pricing_plans', []), 'pricing_plans') or ''))
        return '\n\n'.join(lines) or _localized(pgettext_lazy(
            "Place moderation comparison",
            "Отдельные направления не добавлены",
        ))
    return None


def _tariff_label(name):
    if name.startswith(("title_", "conditions_")):
        with override(place_editor_language()):
            label = (
                pgettext("Moderation tariff details", "Название") if name.startswith("title_")
                else pgettext("Moderation tariff details", "Условия")
            )
        return f'{label} ({name[-2:].upper()})'
    label = _TARIFF_LABELS.get(name)
    return _localized(label) if label is not None else name


def _text(value, target=None, key=''):
    if _empty(value):
        return _localized(pgettext_lazy("Place moderation comparison", "Не указано"))
    if key in {'structured_schedule', 'pricing_plans', 'nested_pricing'}:
        try:
            rendered = _structured_text(value, key)
        except (TypeError, ValueError, KeyError, AttributeError):
            rendered = None
        if rendered is not None:
            return rendered
    if isinstance(value, bool):
        return _localized(pgettext_lazy(
            "Place moderation comparison",
            "Да",
        )) if value else _localized(pgettext_lazy(
            "Place moderation comparison",
            "Нет",
        ))
    if isinstance(value, str) and key in {'district', 'region', 'metro'}:
        from catalog.services.locations import get_location_translation, get_metro_translation
        return str(get_metro_translation(value) if key == 'metro' else get_location_translation(value))
    if target is not None:
        try:
            field = target._meta.get_field(key)
        except FieldDoesNotExist:
            field = None
        if field is not None and field.auto_created and not field.concrete:
            # Reverse relations (e.g. ``gallery``) carry structured payloads,
            # not a column value: they have no choices and no target field.
            field = None
        if field is not None and field.choices:
            return str(dict(field.flatchoices).get(value, value))
        if field is not None and field.is_relation and not isinstance(value, (dict, list)):
            related = field.remote_field.model.objects.filter(**{field.target_field.name: value}).first()
            return str(related) if related else str(value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, indent=2)
    return str(value)


def describe_change(key, before, after, target=None):
    """Plain segments stay autoescaped in templates; bounded work for long text."""
    before_text, after_text = _text(before, target, key), _text(after, target, key)
    kind = 'unchanged' if before == after else 'added' if _empty(before) else 'removed' if _empty(after) else 'changed'
    old, new = [], []
    a, b = re.findall(r'\s+|[^\s]+', before_text), re.findall(r'\s+|[^\s]+', after_text)
    if len(a) + len(b) <= 2000 and len(before_text) + len(after_text) <= 20000:
        for op, i, j, k, l in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if j > i: old.append({'text': ''.join(a[i:j]), 'changed': op != 'equal'})
            if l > k: new.append({'text': ''.join(b[k:l]), 'changed': op != 'equal'})
    else:
        old = [{'text': before_text, 'changed': kind != 'unchanged'}]
        new = [{'text': after_text, 'changed': kind != 'unchanged'}]
    return {'key': key, 'change_type': kind, 'change_label': _localized(_CHANGE_LABELS[kind]), 'hint': review_hint(key),
            'details_changed': before != after and before_text == after_text and isinstance(after, (dict, list)),
            'before_raw': json.dumps(before, ensure_ascii=False, indent=2) if isinstance(before, (dict, list)) else '',
            'after_raw': json.dumps(after, ensure_ascii=False, indent=2) if isinstance(after, (dict, list)) else '',
            'before_text': before_text, 'after_text': after_text, 'before_parts': old, 'after_parts': new}
