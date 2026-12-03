from django.utils.translation import get_language, override, pgettext


def photo_editor_copy():
    """Messages used while editing photos on the place form."""
    language = (get_language() or "az").split("-", 1)[0]
    with override(language if language in ("az", "ru", "en") else "az"):
        return {
            "cover": pgettext("Owner photo editor", "Обложка карточки"),
            "choose": pgettext("Owner photo editor", "Выбрать фото"),
            "drop": pgettext("permanent place editor", "Перетащите сюда или нажмите для выбора"),
            "ready": pgettext("Owner photo editor", "Готово к сохранению"),
            "saved": pgettext("Account draft progress", "Сохранено"),
            "preparing": pgettext("Owner photo editor", "Загружается и обрабатывается"),
            "queued": pgettext("Owner photo editor", "В очереди"),
            "saving": pgettext("Owner photo editor", "Загружается"),
            "error": pgettext("Owner photo editor", "Ошибка — повторить"),
            "retry": pgettext("Owner photo editor", "Повторить"),
            "remove": pgettext("Cover photo uploader", "Удалить"),
            "main": pgettext("Owner photo editor", "Сделать главным"),
            "up": pgettext("Owner photo editor", "Раньше"),
            "down": pgettext("Owner photo editor", "Позже"),
            "count": pgettext("permanent place editor", "из"),
            "duplicate": pgettext("Owner photo editor", "Это фото уже добавлено"),
            "format": pgettext("Owner photo editor", "Поддерживаются JPG, PNG, WEBP, HEIC/HEIF"),
            "size": pgettext("Owner photo editor", "Файл пустой или превышает 15 МБ"),
            "pixels": pgettext("Owner photo editor", "Максимум 50 Мп и 12000 пикселей по стороне"),
            "full": pgettext("Owner photo editor", "Можно добавить до 10 дополнительных фото"),
            "one": pgettext("Owner photo editor", "Для главного фото выберите один файл"),
            "failed": pgettext("Owner photo editor", "Не удалось обработать фото. Повторите попытку."),
            "wait": pgettext("Owner photo editor", "Дождитесь обработки фото или удалите файлы с ошибками."),
            "unsaved": pgettext("Owner photo editor", "Изменения фотографий ещё не сохранены"),
            "saveFailed": pgettext(
                "Owner photo editor", "Не удалось сохранить. Фото остаются в форме — повторите сохранение."
            ),
            "order": pgettext("Owner photo editor", "Порядок можно изменить стрелками или перетаскиванием."),
            "heif": pgettext("Owner photo editor", "HEIC сейчас недоступен. Выберите JPG, PNG или WEBP."),
            "batch": pgettext("Owner photo editor", "Общий размер подготовленных фото превышает 22 МБ."),
        }
