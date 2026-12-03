"""Public wording for explicit stored tariff terms; never infer or rewrite them."""

from django.utils.translation import npgettext_lazy, override, pgettext_lazy

_RECURRING_UNITS = {
    "day": pgettext_lazy("Place recurring billing period", "день"),
    "week": pgettext_lazy("Place recurring billing period", "неделю"),
    "month": pgettext_lazy("Place recurring billing period", "месяц"),
    "year": pgettext_lazy("Place recurring billing period", "год"),
}

_TARIFF_TERMS = {
    "once": pgettext_lazy("Place tariff terms", "Разовая оплата"),
    "every": pgettext_lazy("Place tariff terms", "Оплата: раз в {value}"),
    "installment": pgettext_lazy("Place tariff terms", "Рассрочка: {value}"),
    "included": pgettext_lazy("Place tariff terms", "Включено: {value}"),
    "unlimited": pgettext_lazy("Place tariff terms", "Безлимит посещений"),
    "validity": pgettext_lazy("Place tariff terms", "Срок использования: {value}"),
    "from": pgettext_lazy("Place tariff terms", "Предложение с {value}"),
    "until": pgettext_lazy("Place tariff terms", "Предложение до {value}"),
}

_COUNTED_UNITS = {
    "entry": npgettext_lazy("Place tariff quantity", "%(count)s вход", "%(count)s входов", number="count"),
    "visit": npgettext_lazy("Place tariff quantity", "%(count)s посещение", "%(count)s посещений", number="count"),
    "lesson": npgettext_lazy("Place tariff quantity", "%(count)s занятие", "%(count)s занятий", number="count"),
    "minute": npgettext_lazy("Place tariff quantity", "%(count)s минута", "%(count)s минут", number="count"),
    "hour": npgettext_lazy("Place tariff quantity", "%(count)s час", "%(count)s часов", number="count"),
    "day": npgettext_lazy("Place tariff quantity", "%(count)s день", "%(count)s дней", number="count"),
    "week": npgettext_lazy("Place tariff quantity", "%(count)s неделя", "%(count)s недель", number="count"),
    "month": npgettext_lazy("Place tariff quantity", "%(count)s месяц", "%(count)s месяцев", number="count"),
    "year": npgettext_lazy("Place tariff quantity", "%(count)s год", "%(count)s лет", number="count"),
    "course": npgettext_lazy("Place tariff quantity", "%(count)s курс", "%(count)s курсов", number="count"),
    "event": npgettext_lazy("Place tariff quantity", "%(count)s мероприятие", "%(count)s мероприятий", number="count"),
    "camp_shift": npgettext_lazy("Place tariff quantity", "%(count)s смена", "%(count)s смен", number="count"),
    "person": npgettext_lazy("Place tariff quantity", "%(count)s человек", "%(count)s человек", number="count"),
    "family": npgettext_lazy("Place tariff quantity", "%(count)s семья", "%(count)s семей", number="count"),
    "group": npgettext_lazy("Place tariff quantity", "%(count)s группа", "%(count)s групп", number="count"),
}
_INSTALMENT_COUNT = npgettext_lazy(
    "Place tariff instalment count", "%(count)s платёж", "%(count)s платежей", number="count",
)


def recurring_billing_unit(unit, language):
    with override(language if language in ("az", "ru", "en") else "ru"):
        return str(_RECURRING_UNITS.get(unit, unit))


def _counted(count, unit):
    count = int(count)
    message = _COUNTED_UNITS.get(unit)
    return message % {"count": count} if message is not None else ''


def public_tariff_terms(plan, language):
    """Keep payment frequency, included quantity and usage validity separate."""
    if not plan.get('product_type'):
        # Free-form historical frequency is evidence, not an inferred enum.
        return [plan['payment_label']] if not plan.get('payment_type') and plan.get('payment_label') else []
    with override(language if language in ('az', 'ru', 'en') else 'ru'):
        return _tariff_terms(plan)


def _tariff_terms(plan):
    terms = []
    mode = plan.get('billing_mode')
    if mode == 'recurring' and plan.get('billing_interval'):
        count = plan.get('billing_interval_count') or 1
        unit = plan['billing_interval']
        period = str(_RECURRING_UNITS[unit]) if count == 1 else _counted(count, unit)
        terms.append(_TARIFF_TERMS['every'].format(value=period))
    elif mode == 'installment' and plan.get('billing_cycles'):
        count = int(plan['billing_cycles'])
        terms.append(_TARIFF_TERMS['installment'].format(value=_INSTALMENT_COUNT % {"count": count}))
    elif mode == 'one_time' and plan.get('price_kind') != 'free':
        terms.append(str(_TARIFF_TERMS['once']))
    if plan.get('is_unlimited'):
        terms.append(str(_TARIFF_TERMS['unlimited']))
    elif plan.get('quantity') and plan.get('quantity_unit'):
        # Package quantity is already included by the compatibility formatter.
        if not (plan.get('quantity_unit') == 'lesson' and plan.get('quantity') == plan.get('package_sessions')):
            terms.append(_TARIFF_TERMS['included'].format(value=_counted(plan['quantity'], plan['quantity_unit'])))
    if plan.get('validity_interval') and plan.get('validity_interval_count'):
        validity = _counted(plan['validity_interval_count'], plan['validity_interval'])
        terms.append(_TARIFF_TERMS['validity'].format(value=validity))
    for field, label in (('valid_from', 'from'), ('valid_until', 'until')):
        if plan.get(field):
            terms.append(_TARIFF_TERMS[label].format(value=plan[field]))
    return terms
