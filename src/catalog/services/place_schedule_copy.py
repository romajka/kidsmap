from django.utils.translation import get_language, npgettext, override, pgettext


def schedule_editor_copy():
    """Return the copy used after the schedule widget has been rendered."""
    language = (get_language() or "ru").split("-", 1)[0].lower()
    supported = language in ("az", "ru", "en")
    with override(language if supported else "ru"):
        copy = {
            "full": {
                "mon": pgettext("place schedule editor", "Понедельник"),
                "tue": pgettext("place schedule editor", "Вторник"),
                "wed": pgettext("place schedule editor", "Среда"),
                "thu": pgettext("place schedule editor", "Четверг"),
                "fri": pgettext("place schedule editor", "Пятница"),
                "sat": pgettext("place schedule editor", "Суббота"),
                "sun": pgettext("place schedule editor", "Воскресенье"),
            },
            "short": {
                "mon": pgettext("Schedule editor weekdays", "Пн"),
                "tue": pgettext("Schedule editor weekdays", "Вт"),
                "wed": pgettext("Schedule editor weekdays", "Ср"),
                "thu": pgettext("Schedule editor weekdays", "Чт"),
                "fri": pgettext("Schedule editor weekdays", "Пт"),
                "sat": pgettext("Schedule editor weekdays", "Сб"),
                "sun": pgettext("Schedule editor weekdays", "Вс"),
            },
            "confirm": {
                "clearTitle": pgettext("Schedule editor confirmation", "Очистить расписание?"),
                "clearMessage": pgettext(
                    "Schedule editor confirmation",
                    "Указанные часы будут удалены. После этого можно выбрать шаблон или заполнить расписание заново.",
                ),
                "clear": pgettext("Schedule editor confirmation", "Очистить"),
                "copyTitle": pgettext("Schedule editor confirmation", "Заменить часы выбранных дней?"),
                "copyMessage": pgettext(
                    "Schedule editor confirmation",
                    "Текущие часы выбранных дней будут заменены расписанием, которое вы копируете.",
                ),
                "replace": pgettext("Schedule editor confirmation", "Заменить часы"),
                "cancel": pgettext("Schedule editor confirmation", "Отмена"),
            },
            "modes": {
                "": pgettext(
                    "Schedule editor mode help",
                    "Выберите режим посещения. Если часы ещё неизвестны, сохраните черновик.",
                ),
                "regular": pgettext(
                    "Schedule editor mode help",
                    "Отметьте рабочие дни и введите время открытия и закрытия. Эти дни и часы появятся в карточке.",
                ),
                "always_open": pgettext(
                    "Schedule editor mode help", "Выберите этот режим, если вход открыт 24 часа каждый день."
                ),
                "by_appointment": pgettext(
                    "Schedule editor mode help",
                    "Выберите этот режим, если визит нужно согласовать заранее. Укажите в примечании, как записаться.",
                ),
                "variable": pgettext(
                    "Schedule editor mode help",
                    "Выберите этот режим, если площадка подтверждает, что график меняется. "
                    "Укажите, где посетитель может проверить время.",
                ),
            },
            "controls": {
                "openHours": pgettext("place schedule editor", "Указать часы"),
                "startTime": pgettext("place schedule editor", "Время начала"),
                "endTime": pgettext("place schedule editor", "Время окончания"),
                "selectTime": pgettext("place schedule editor", "Выбрать время"),
            },
            "presets": {
                "weekdays": pgettext("Schedule editor copy presets", "Все будние дни"),
                "weekends": pgettext("Schedule editor copy presets", "Все выходные"),
                "allDays": pgettext("Schedule editor copy presets", "Все дни"),
                "noDays": pgettext("Schedule editor copy presets", "Снять выбор"),
                "apply": pgettext("Schedule editor copy presets", "Применить"),
            },
            "validation": {
                "format": pgettext("Schedule editor time validation", "Неверный формат времени (ЧЧ:ММ)"),
                "end": pgettext("Schedule editor time validation", "Заполните время окончания"),
                "start": pgettext("Schedule editor time validation", "Заполните время начала"),
                "order": pgettext("Schedule editor time validation", "Начало должно быть раньше окончания"),
            },
        }
    with override(language if supported else "en"):
        copy["copyTitles"] = {
            "mon": pgettext("Schedule editor copy title", "Скопировать расписание понедельника"),
            "tue": pgettext("Schedule editor copy title", "Скопировать расписание вторника"),
            "wed": pgettext("Schedule editor copy title", "Скопировать расписание среды"),
            "thu": pgettext("Schedule editor copy title", "Скопировать расписание четверга"),
            "fri": pgettext("Schedule editor copy title", "Скопировать расписание пятницы"),
            "sat": pgettext("Schedule editor copy title", "Скопировать расписание субботы"),
            "sun": pgettext("Schedule editor copy title", "Скопировать расписание воскресенья"),
        }
        # A source day can be copied to at most the six other weekdays.
        copy["success"] = [
            npgettext(
                "Schedule editor copy result",
                "Расписание скопировано на %(count)s день.",
                "Расписание скопировано на %(count)s дней.",
                count,
            )
            % {"count": count}
            for count in range(1, 7)
        ]
    return copy
