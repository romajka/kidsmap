from django.utils.translation import pgettext


def datetime_picker_copy():
    return {
        # The calendar expects Sunday first in the labels, even when Monday starts the week.
        "weekdays": {
            "shorthand": [
                pgettext("Date picker weekday abbreviation", "Вс"),
                pgettext("Date picker weekday abbreviation", "Пн"),
                pgettext("Date picker weekday abbreviation", "Вт"),
                pgettext("Date picker weekday abbreviation", "Ср"),
                pgettext("Date picker weekday abbreviation", "Чт"),
                pgettext("Date picker weekday abbreviation", "Пт"),
                pgettext("Date picker weekday abbreviation", "Сб"),
            ],
            "longhand": [
                pgettext("Date picker weekday", "Воскресенье"),
                pgettext("Date picker weekday", "Понедельник"),
                pgettext("Date picker weekday", "Вторник"),
                pgettext("Date picker weekday", "Среда"),
                pgettext("Date picker weekday", "Четверг"),
                pgettext("Date picker weekday", "Пятница"),
                pgettext("Date picker weekday", "Суббота"),
            ],
        },
        "months": {
            "shorthand": [
                pgettext("Date picker month abbreviation", "Янв"),
                pgettext("Date picker month abbreviation", "Фев"),
                pgettext("Date picker month abbreviation", "Мар"),
                pgettext("Date picker month abbreviation", "Апр"),
                pgettext("Date picker month abbreviation", "Май"),
                pgettext("Date picker month abbreviation", "Июн"),
                pgettext("Date picker month abbreviation", "Июл"),
                pgettext("Date picker month abbreviation", "Авг"),
                pgettext("Date picker month abbreviation", "Сен"),
                pgettext("Date picker month abbreviation", "Окт"),
                pgettext("Date picker month abbreviation", "Ноя"),
                pgettext("Date picker month abbreviation", "Дек"),
            ],
            "longhand": [
                pgettext("Afisha month name", "Январь"),
                pgettext("Afisha month name", "Февраль"),
                pgettext("Afisha month name", "Март"),
                pgettext("Afisha month name", "Апрель"),
                pgettext("Afisha month name", "Май"),
                pgettext("Afisha month name", "Июнь"),
                pgettext("Afisha month name", "Июль"),
                pgettext("Afisha month name", "Август"),
                pgettext("Afisha month name", "Сентябрь"),
                pgettext("Afisha month name", "Октябрь"),
                pgettext("Afisha month name", "Ноябрь"),
                pgettext("Afisha month name", "Декабрь"),
            ],
        },
        "yearAriaLabel": pgettext("Date picker control", "Год"),
        "monthAriaLabel": pgettext("Date picker control", "Месяц"),
        "hourAriaLabel": pgettext("Date picker control", "Часы"),
        "minuteAriaLabel": pgettext("Date picker control", "Минуты"),
        "firstDayOfWeek": 1,
        "time_24hr": True,
    }
