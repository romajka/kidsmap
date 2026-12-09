import json

from django import template
from django.utils.html import json_script
from django.utils.translation import get_language, npgettext, override, pgettext

from catalog.services.place_editorial import photo_credit_lines, split_public_text

register = template.Library()


@register.filter
def supported_language(value, fallback="ru"):
    return value if value in ("az", "ru", "en") else fallback


@register.simple_tag
def mappy_dialogue():
    language = (get_language() or "az").split("-", 1)[0]
    with override(supported_language(language, "az")):
        return json.dumps({
            "hello": pgettext("Mappy dialogue", "Привет! Я Маппи!"),
            "hooray": pgettext("Mappy dialogue", "Ура!"),
            "hop": pgettext("Mappy dialogue", "Опа!"),
            "play": pgettext("Mappy dialogue", "Давай поиграем!"),
            "oops": pgettext("Mappy dialogue", "Ой!"),
            "hug": pgettext("Mappy dialogue", "Обнимашки!"),
            "map": pgettext("Mappy dialogue", "Загляни на карту!"),
            "tickle": pgettext("Mappy dialogue", "Щекотно!"),
            "zzz": "Zzz…",
            "like": pgettext("Mappy dialogue", "Мне нравится!"),
            "nose": pgettext("Mappy dialogue", "Мой нос!"),
            "five": pgettext("Mappy dialogue", "Дай пять!"),
        }, ensure_ascii=False, separators=(",", ":"))


@register.simple_tag
def home_map_loader_copy(place_count):
    language = (get_language() or "az").split("-", 1)[0]
    with override(supported_language(language, "az")):
        if place_count:
            pinning = npgettext(
                "Home map loader",
                "Расставляем {count} место по стране…",
                "Расставляем {count} мест по стране…",
                place_count,
            ).format(count=place_count)
        else:
            pinning = pgettext("Home map loader", "Расставляем места по стране…")
        return {
            "phrases": [
                pgettext("Home map loader", "Mappy разворачивает карту Азербайджана…"),
                pgettext("Home map loader", "Заглядываем в парки, секции и музеи…"),
                pinning,
                pgettext("Home map loader", "Секундочку, подтягиваем последние пины…"),
                pgettext("Home map loader", "Готово! Выбирайте, куда пойти сегодня"),
            ],
            "labels": {
                "baku": pgettext("Home map loader labels", "Баку"),
                "ganja": pgettext("Home map loader labels", "Гянджа"),
                "quba": pgettext("Home map loader labels", "Губа"),
                "sheki": pgettext("Home map loader labels", "Шеки"),
                "lankaran": pgettext("Home map loader labels", "Лянкяран"),
                "nakhchivan": pgettext("Home map loader labels", "Нахчыван"),
                "sea": pgettext("Home map loader labels", "Каспий"),
            },
        }


@register.simple_tag
def place_editor_interaction_config(default_language="az"):
    """Serialize the messages used by the shared place editors."""
    language = (get_language() or default_language).split("-", 1)[0]
    if language not in ("az", "ru", "en"):
        return json_script(None, "km-place-editor-interaction")
    with override(language):
        config = {
            "fields": {
                "phone": pgettext(
                    "Place editor field feedback",
                    "В телефоне используйте цифры, пробелы, скобки, дефис и + в начале.",
                ),
                "title": pgettext("Place editor field feedback", "Проверьте отмеченные поля"),
                "chars": pgettext("Place editor field feedback", "символов"),
                "lines": pgettext("Place editor field feedback", "строк"),
                "required": pgettext("Place editor field feedback", "Заполните это поле."),
                "invalid": pgettext("Place editor field feedback", "Проверьте формат значения."),
                "long": pgettext("Place editor field feedback", "Сократите текст до указанного ограничения."),
            },
            "check": {
                "busy": pgettext("Place editor validation feedback", "Проверяем данные…"),
                "ready": pgettext(
                    "Place editor validation feedback",
                    "Обязательные данные заполнены. Откройте предпросмотр перед отправкой.",
                ),
                "changed": pgettext(
                    "Place editor validation feedback",
                    "Данные изменились во время проверки. Проверьте заполнение ещё раз.",
                ),
                "failed": pgettext(
                    "Place editor validation feedback",
                    "Проверка не завершилась. Введённые данные остались в форме. Повторите попытку.",
                ),
            },
            "recovery": {
                "notice": pgettext(
                    "Place draft photo recovery",
                    "Часть фотографий не успела загрузиться до закрытия страницы. "
                    "Уже загруженные фото восстановлены. "
                    "Добавьте недостающие заново или сохраните только доступные.",
                ),
                "keep": pgettext("Place draft photo recovery", "Сохранить доступные фотографии"),
            },
        }
    return json_script(config, "km-place-editor-interaction")


@register.simple_tag
def place_schedule_copy_config(editor_id):
    from catalog.services.place_schedule_copy import schedule_editor_copy

    return json_script(schedule_editor_copy(), f"{editor_id}-copy")


@register.simple_tag
def place_pricing_copy_config():
    from catalog.services.place_pricing_copy import pricing_editor_copy

    return json_script(pricing_editor_copy(), "km-pricing-editor-copy")


@register.simple_tag
def place_photo_editor_copy_config():
    from catalog.services.place_photo_editor_copy import photo_editor_copy

    return json_script(photo_editor_copy(), "pw-photo-copy")


@register.simple_tag
def phone_reveal_copy_config():
    return json_script(
        {
            "show": pgettext("Public phone reveal", "Показать номер"),
            "loading": pgettext("Public phone reveal", "Загрузка…"),
            "error": pgettext("Public phone reveal", "Не удалось показать номер. Нажмите, чтобы повторить."),
            "limit": pgettext("Public phone reveal", "Слишком много запросов. Попробуйте через минуту."),
            "call": pgettext("Public phone reveal", "Позвонить"),
            "copy": pgettext("Public phone reveal", "Скопировать"),
            "copied": pgettext("Public phone reveal", "Скопировано!"),
        },
        "km-phone-reveal-copy",
    )


@register.simple_tag
def catalog_search_copy_config():
    return json_script(
        {
            "all": pgettext("Catalog search interface", "Все результаты"),
            "empty": pgettext("Catalog search interface", "Ничего не нашли"),
            "emptyHint": pgettext("Catalog search interface", "Попробуйте другое слово или сбросьте фильтры"),
            "error": pgettext("Catalog search interface", "Не удалось загрузить. Попробуйте ещё раз."),
            "retry": pgettext("Catalog search interface", "Повторить"),
            "label": pgettext("Catalog search interface", "Результаты поиска"),
            "loading": pgettext("Catalog search interface", "Загружаем результаты…"),
        },
        "km-catalog-search-copy",
    )


@register.simple_tag
def catalog_age_slider_labels(maximum):
    labels = [
        npgettext("Catalog age slider", "{age} год", "{age} лет", age).format(age=age)
        for age in range(maximum + 1)
    ]
    return json.dumps(labels, ensure_ascii=False, separators=(",", ":"))


@register.simple_tag
def public_map_copy_config(chooser, events=False):
    from catalog.services.public_map_copy import public_map_copy

    return json_script(public_map_copy(chooser, events), "km-public-map-copy")


@register.simple_tag
def datetime_picker_copy_config():
    from catalog.services.datetime_picker_copy import datetime_picker_copy

    return json_script(datetime_picker_copy(), "km-datetime-picker-copy")


@register.simple_tag
def working_draft_copy_config():
    return json_script(
        {
            "title": pgettext("Saved place draft", "Удалить этот черновик?"),
            "message": pgettext(
                "Saved place draft",
                "Удалится только эта сохранённая копия и её новые фотографии. "
                "Опубликованное место останется без изменений.",
            ),
            "confirmText": pgettext("Saved place draft", "Удалить черновик"),
            "cancelText": pgettext("Saved place draft", "Оставить"),
            "conflict": pgettext(
                "Saved place draft", "Черновик изменился. Обновите страницу и проверьте его перед удалением."
            ),
            "failure": pgettext(
                "Saved place draft", "Не удалось удалить черновик. Он сохранён — попробуйте ещё раз."
            ),
        },
        "km-working-draft-copy",
    )


@register.simple_tag
def place_editor_feedback_config(default_language="az"):
    from catalog.services.place_editor_feedback import editor_feedback_copy

    return json_script(editor_feedback_copy(default_language), "km-place-editor-feedback")


@register.filter
def with_owner_workflow(copy):
    from catalog.services.permanent_place_wizard import owner_workflow_copy

    return {**copy, "owner_workflow": owner_workflow_copy()}


@register.simple_tag
def localized_content(obj, field):
    from catalog.services.localized_content import localized_content as display
    return display(obj, field)


@register.simple_tag
def responsive_image(image, *, portrait=False):
    from catalog.services.responsive_images import responsive_image as image_urls
    return image_urls(image, portrait=portrait)


@register.filter
def optimized_photo_url(image, size='large'):
    from catalog.services.responsive_images import responsive_image as get_image
    return get_image(image)[size]


def _plural_form(count: int, language_code: str) -> str:
    if language_code == "ru":
        remainder_10 = count % 10
        remainder_100 = count % 100
        if remainder_10 == 1 and remainder_100 != 11:
            return "one"
        if 2 <= remainder_10 <= 4 and not 12 <= remainder_100 <= 14:
            return "few"
        return "many"
    return "one" if count == 1 else "many"


@register.filter
def specialist_format_text(specialist):
    from catalog.services.specialist_formats import public_format_label
    return public_format_label(specialist)


@register.filter
def ru_plural(value, forms: str) -> str:
    """Pick a Russian noun form: {{ n|ru_plural:"место,места,мест" }}."""
    try:
        count = int(value or 0)
    except (TypeError, ValueError):
        count = 0
    parts = [part.strip() for part in str(forms).split(",")]
    if len(parts) != 3:
        return str(forms)
    return parts[{"one": 0, "few": 1, "many": 2}[_plural_form(count, "ru")]]


@register.filter
def review_count(value) -> str:
    """Return a localized place-review count with correct Russian declension."""
    try:
        count = int(value or 0)
    except (TypeError, ValueError):
        count = 0

    language_code = (get_language() or "az").split("-", 1)[0]
    plural_form = _plural_form(count, language_code)
    if plural_form == "one":
        message = pgettext("review count: one", "%(count)s reviews")
    elif plural_form == "few":
        message = pgettext("review count: few", "%(count)s reviews")
    else:
        message = pgettext("review count: many", "%(count)s reviews")
    return message % {"count": count}


@register.filter
def tariff_count(value) -> str:
    """Return a localized tariff count with correct Russian declension."""
    try:
        count = int(value or 0)
    except (TypeError, ValueError):
        count = 0

    language_code = (get_language() or "az").split("-", 1)[0]
    plural_form = _plural_form(count, language_code)
    if plural_form == "one":
        message = pgettext("tariff count: one", "%(count)s tariffs")
    elif plural_form == "few":
        message = pgettext("tariff count: few", "%(count)s tariffs")
    else:
        message = pgettext("tariff count: many", "%(count)s tariffs")
    return message % {"count": count}


@register.filter
def favorite_count(value) -> str:
    """Return concise social-proof copy with correct Russian declension."""
    try:
        count = int(value or 0)
    except (TypeError, ValueError):
        count = 0

    language_code = (get_language() or "az").split("-", 1)[0]
    if language_code == "az":
        return f"{count} istifadəçi saxlayıb"
    if language_code == "en":
        noun = "user" if count == 1 else "users"
        return f"Saved by {count} {noun}"

    plural_form = _plural_form(count, "ru")
    if plural_form == "one":
        return f"Сохранил {count} пользователь"
    if plural_form == "few":
        return f"Сохранили {count} пользователя"
    return f"Сохранили {count} пользователей"


@register.simple_tag(takes_context=True)
def public_presentation(context, obj):
    from catalog.services.public_presentation import present
    request = context.get('request')
    cached = getattr(obj, '_card_presentation', None)
    return cached if cached is not None else present(obj, getattr(request, 'LANGUAGE_CODE', None) or get_language())


@register.filter
def parent_review_label(value) -> str:
    """Label paired with the separate homepage review count."""
    try:
        count = int(value or 0)
    except (TypeError, ValueError):
        count = 0
    language = (get_language() or 'az').split('-', 1)[0]
    if language == 'az':
        return 'valideyn rəyi'
    if language == 'en':
        return 'parent review' if count == 1 else 'parent reviews'
    form = _plural_form(count, 'ru')
    return {'one': 'отзыв родителей', 'few': 'отзыва родителей', 'many': 'отзывов родителей'}[form]


@register.filter
def clean_public_note(value, language=None) -> str:
    """Keep visiting information separate from photo credits and internal markers."""
    from catalog.services.localized_content import separate_bilingual_note
    return separate_bilingual_note(split_public_text(value)[0], language)


@register.simple_tag
def public_photo_credits(place, description_credits=""):
    language = (get_language() or "az").split("-")[0]
    languages = dict.fromkeys((language, "az", "ru", "en"))
    if not description_credits:
        description_credits = next((
            credit for code in languages
            if (credit := split_public_text(place.description_i18n(code))[1])
        ), "")
    credits = [description_credits] if description_credits else []
    for field in ("extra_conditions_i18n", "additional_info_i18n"):
        for code in languages:
            value = split_public_text(getattr(place, field)(code))[1]
            if value:
                credits.append(value)
                break
    return photo_credit_lines("\n".join(dict.fromkeys(credits)))


@register.simple_tag
def public_visit_notes(place, description_credits=""):
    language = get_language()
    return {
        "conditions": clean_public_note(place.extra_conditions_i18n(language), language),
        "info": clean_public_note(place.additional_info_i18n(language), language),
        "photo_credits": public_photo_credits(place, description_credits),
    }

@register.simple_tag
def age_range(low, high):
    from catalog.services.age_display import format_age_range
    return format_age_range(low, high)
