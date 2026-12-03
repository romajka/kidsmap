from django.utils.translation import get_language, gettext, npgettext, override, pgettext


def pricing_editor_copy():
    """Copy for the shared tariff widget, separate from the allowed values."""
    language = (get_language() or "ru").split("-", 1)[0].lower()
    if language not in ("az", "ru", "en"):
        language = "ru"
    with override(language):
        copy = {
            "interface": {
                "tariff": pgettext("Specialist lesson pricing", "Тариф"),
                "chooseType": pgettext("Place pricing editor headings", "Выберите тип"),
                "noPrice": pgettext("Place pricing editor headings", "Цена не указана"),
                "advanced": pgettext("Place pricing editor headings", "Дополнительные условия"),
                "advancedHint": pgettext("Place pricing editor headings", "аудитория, сроки, переводы, источник"),
            },
            "labels": {
                "format": pgettext("Moderation tariff details", "Формат"),
                "week": pgettext("Place pricing editor fields", "Занятий в неделю"),
                "month": pgettext("Place pricing editor fields", "Занятий в месяц"),
                "price": pgettext("Place tariff details", "Цена"),
                "priceMin": pgettext("Place pricing editor fields", "Цена от"),
                "priceMax": pgettext("Place pricing editor fields", "Цена до"),
                "titleAz": pgettext("Legacy place wizard", "Название тарифа (AZ)"),
                "titleRu": pgettext("Legacy place wizard", "Название тарифа (RU)"),
                "titleEn": pgettext("Legacy place wizard", "Название тарифа (EN)"),
                "active": pgettext("Moderation tariff details", "Активен"),
                "remove": pgettext("Specialist lesson pricing", "Удалить"),
                "up": pgettext("Place pricing editor fields", "Вверх"),
                "down": pgettext("Place pricing editor fields", "Вниз"),
                "addTranslation": pgettext("Legacy place wizard", "Добавить перевод (RU, EN)"),
                "egSessionsWeek": pgettext("Legacy place wizard", "например, 3"),
                "egSessionsMonth": pgettext("Legacy place wizard", "например, 12"),
                "egPackageSessions": pgettext("Legacy place wizard", "например, 10"),
                "egPrice": pgettext("Legacy place wizard", "например, 120"),
                "choose": pgettext("Legacy place wizard", "Выберите"),
                "kind": pgettext("permanent place editor", "Тип тарифа"),
                "priceKind": pgettext("Place pricing editor fields", "Как указана цена"),
                "free": pgettext("Offering public tariff", "Бесплатно"),
                "from": pgettext("permanent place editor", "От"),
                "onRequest": pgettext("permanent place editor", "По запросу"),
                "billingMode": pgettext("Place pricing editor fields", "Оплата"),
                "recurring": pgettext("Place pricing editor fields", "Регулярная"),
                "interval": gettext("Период"),
                "intervalCount": pgettext("Place pricing editor fields", "Количество периодов"),
                "cycles": pgettext("Place pricing editor fields", "Количество платежей"),
                "quantity": pgettext("permanent place editor", "Количество"),
                "quantityUnit": pgettext("Moderation tariff details", "Единица"),
                "audience": pgettext("Place pricing editor fields", "Аудитория"),
                "ageFrom": pgettext("Place pricing editor fields", "Возраст от"),
                "ageTo": pgettext("Place pricing editor fields", "Возраст до"),
                "conditionsAz": pgettext("Place pricing editor fields", "Условия (AZ)"),
                "conditionsRu": pgettext("Place pricing editor fields", "Условия (RU)"),
                "conditionsEn": pgettext("Place pricing editor fields", "Условия (EN)"),
                "sourceUrl": pgettext("Place pricing editor fields", "Источник"),
                "verifiedAt": pgettext("Place pricing editor fields", "Подтверждено сотрудником"),
                "currency": pgettext("Moderation tariff details", "Валюта"),
                "unlimited": pgettext("Place pricing editor fields", "Без ограничений"),
                "validity": pgettext("Place pricing editor fields", "Срок действия"),
                "validityCount": pgettext("Place pricing editor fields", "Срок"),
                "validFrom": pgettext("Place pricing editor fields", "Действует с"),
                "validUntil": pgettext("Place pricing editor fields", "Действует до"),
                "minPeople": pgettext("Place pricing editor fields", "Минимум людей"),
                "maxPeople": pgettext("Place pricing editor fields", "Максимум людей"),
                "dayType": pgettext("Moderation tariff details", "Дни"),
                "required": pgettext("Public place offerings", "Обязательный платёж"),
                "oneTime": pgettext("Place pricing editor fields", "Разовая"),
            },
            "special": {
                "package": pgettext("Specialist lesson pricing", "Пакет занятий"),
                "monthly": pgettext("Place pricing editor tariff types", "Ежемесячная оплата"),
                "trial": pgettext("Place pricing editor tariff types", "Пробное"),
                "included": pgettext("Place pricing editor tariff types", "Занятий включено"),
            },
            "workflow": {
                "product": pgettext("Place pricing editor workflow", "За что платят"),
                "payment": pgettext("Place pricing editor workflow", "Цена и оплата"),
                "included": pgettext("Place pricing editor workflow", "Что входит и на какой срок"),
                "validity": pgettext("Place pricing editor workflow", "Использовать в течение"),
                "count": pgettext("Place pricing editor workflow", "Количество"),
                "unit": pgettext("Place pricing editor workflow", "Единица срока"),
                "validityHelp": pgettext(
                    "Place pricing editor workflow",
                    "Необязательно. Например, 8 занятий нужно использовать за 1 месяц. Это срок использования, а не "
                    "частота оплаты.",
                ),
                "dates": pgettext("Place pricing editor workflow", "Даты предложения · необязательно"),
                "datesHelp": pgettext(
                    "Place pricing editor workflow",
                    "Например, летняя акция с 1 июня по 31 августа. Эти даты не заменяют срок использования "
                    "купленных посещений.",
                ),
                "from": pgettext("Place pricing editor workflow", "Предложение действует с"),
                "until": pgettext("Place pricing editor workflow", "Предложение действует до"),
                "once": pgettext("Place pricing editor workflow", "Один платёж"),
                "recurring": pgettext("Place pricing editor workflow", "Оплата каждые"),
                "installments": pgettext("permanent place editor", "Количество платежей"),
                "unlimited": pgettext("Place pricing editor workflow", "Безлимит посещений"),
                "useWithin": pgettext("Place pricing editor workflow", "Использовать за"),
                "paymentHelp": pgettext(
                    "Place pricing editor workflow",
                    "Один платёж может покрывать месяц или весь курс. Регулярные платежи повторяются через "
                    "выбранный период.",
                ),
            },
            "amounts": {
                "price": pgettext("Place pricing editor amount fields", "Стоимость"),
                "price_min": pgettext("Place pricing editor amount fields", "Стоимость от"),
                "price_max": pgettext("Place pricing editor amount fields", "Стоимость до"),
            },
            "hints": {
                "editor_kind": pgettext(
                    "Place pricing editor field hints",
                    "За урок — одно занятие. Пакет — несколько занятий, например 8. Абонемент — оплата за неделю "
                    "или месяц.",
                ),
                "quantity": pgettext(
                    "Place pricing editor field hints", "Сколько входит в эту цену: например 8 занятий или 2 часа."
                ),
                "billing_mode": pgettext(
                    "Place pricing editor field hints",
                    "Разово — один платёж; регулярно — каждую неделю или месяц; рассрочка — несколько платежей за "
                    "весь курс.",
                ),
                "billing_interval": pgettext(
                    "Place pricing editor field hints", "Как часто повторяется оплата: например раз в неделю или месяц."
                ),
                "billing_interval_count": pgettext(
                    "Place pricing editor field hints", "Например, 1 — каждый период, 2 — раз в два периода."
                ),
                "validity_interval": pgettext(
                    "Place pricing editor field hints", "За какое время нужно использовать купленные посещения."
                ),
                "validity_interval_count": pgettext(
                    "Place pricing editor field hints", "Например, 2 месяца с даты покупки."
                ),
                "source_url": pgettext(
                    "Place pricing editor field hints", "Необязательно: публичная страница с подтверждением цены."
                ),
                "is_unlimited": pgettext(
                    "Place pricing editor field hints", "Количество посещений не ограничено в пределах срока действия."
                ),
            },
            "messages": {
                "confirmUnlimited": pgettext(
                    "Place pricing editor feedback", "Заменить количество занятий безлимитом?"
                ),
                "confirmMode": pgettext(
                    "Place pricing editor feedback", "Смена типа может очистить суммы или периоды. Продолжить?"
                ),
                "confirmRemove": pgettext("Place pricing editor feedback", "Удалить этот тариф?"),
                "noticeFree": pgettext("Place pricing editor feedback", "Этот тариф предоставляется бесплатно (0 ₼)"),
                "noticeRequest": pgettext("Place pricing editor feedback", "Цена согласуется по запросу клиента"),
                "currency": pgettext(
                    "Place pricing editor feedback",
                    "Цена сохранена в {currency}. В бюджетном фильтре AZN этот тариф не участвует. Автоматической "
                    "конвертации нет; добавьте отдельный тариф AZN только при подтверждённой цене.",
                ),
                "title": pgettext("Place pricing editor feedback", "название"),
                "conditions": pgettext("Place pricing editor feedback", "условия"),
                "missing": pgettext("Place pricing editor feedback", "Не заполнены переводы — "),
                "freePreserved": pgettext("Place pricing editor feedback", "Сохранённые тарифы не удаляются."),
            },
            "policy": {
                "heading": pgettext("permanent place editor", "Тарифы места"),
                "paid": pgettext("Place pricing editor price policy", "Платные услуги"),
                "add": pgettext("permanent place editor", "Добавить тариф"),
                "addPaid": pgettext("Place pricing editor price policy", "Добавить платную услугу"),
                "paidHint": pgettext(
                    "Place pricing editor price policy",
                    "Вход бесплатный. Добавьте цены только на платные услуги: например аттракцион, прокат или "
                    "занятие. У каждой услуги — свои цена, период оплаты и условия.",
                ),
            },
            "events": {
                "title": pgettext("Owner place workflow", "Цена зависит от мероприятия"),
                "description": pgettext(
                    "Place pricing editor event prices",
                    "У места нет постоянного тарифа. Стоимость указывается отдельно для каждого мероприятия.",
                ),
                "badgeNote": pgettext(
                    "Place pricing editor event prices", "Необязательно: свой текст о стоимости мероприятий"
                ),
                "badgeHint": pgettext(
                    "Place pricing editor event prices",
                    "Оставьте поля пустыми — посетители увидят «Цена зависит от мероприятия». Свой текст нужен "
                    "только для дополнительного пояснения; стоимость каждого мероприятия укажите в его карточке.",
                ),
                "automatic": pgettext("Place pricing editor event prices", "Автоматически по режиму цены"),
                "preserved": pgettext(
                    "Place pricing editor event prices",
                    "Ранее добавленные тарифы сохранены. Их можно снова показать, выбрав режим «Есть тарифы».",
                ),
            },
        }
        copy["periodForms"] = _period_forms() if language in ("ru", "en") else {}
    copy["titleExamples"] = {}
    copy["eventExamples"] = {}
    for field_language in ("az", "ru", "en"):
        with override(field_language):
            copy["titleExamples"][field_language] = pgettext(
                "Place pricing editor examples", "например, Абонемент на месяц (12 занятий)"
            )
            copy["eventExamples"][field_language] = pgettext(
                "Place pricing editor examples", "Например: Стоимость уточняйте в карточке мероприятия"
            )
    return copy


def _period_forms():
    # Keep plural forms in gettext. The client uses them for edits without a request.
    return {
        "day": [npgettext("Place pricing editor duration units", "день", "дней", count) for count in (1, 2, 5)],
        "week": [npgettext("Place pricing editor duration units", "неделя", "недель", count) for count in (1, 2, 5)],
        "month": [npgettext("Place pricing editor duration units", "месяц", "месяцев", count) for count in (1, 2, 5)],
        "year": [npgettext("Place pricing editor duration units", "год", "лет", count) for count in (1, 2, 5)],
    }
