"""Localized copy shared by identity pages and editor hints."""

from django.utils.translation import override, pgettext

from catalog.services.permanent_place_rules import place_editor_language


def identity_copy():
    with override(place_editor_language()):
        return {
            "retry": pgettext("Place duplication review", "Повторить проверку"),
            "title": pgettext("Place duplication review", "Проверка дублей"),
            "compare_title": pgettext("Place duplication review", "Сравнение версий"),
            "intro": pgettext("Place duplication review", "Базовая запись и сохранённые правки показаны отдельно."),
            "scope_hint": pgettext(
                "Place duplication review",
                "Проверены доступные вам записи и версии. Личные черновики других пользователей сюда не входят. "
                "Отсутствие совпадения не доказывает отсутствие во всей базе.",
            ),
            "generated": pgettext("Place duplication review", "Срез данных"),
            "records": pgettext("Place duplication review", "Доступных записей"),
            "versions": pgettext("Place duplication review", "Версии"),
            "stored": pgettext("Place duplication review", "Базовая запись"),
            "candidate": pgettext("Place duplication review", "Сохранённые правки"),
            "own_draft": pgettext("Place duplication review", "Ваш личный черновик"),
            "stale": pgettext("Place duplication review", "Основана на старой версии — нужна сверка"),
            "stored_hint": pgettext(
                "Place duplication review",
                "Пустые поля базовой записи не означают, что их нет в сохранённых правках.",
            ),
            "compare": pgettext("Place duplication review", "Сравнить версии"),
            "export": pgettext("Place duplication review", "Экспорт для проверки дублей (JSON)"),
            "export_hint": pgettext(
                "Place duplication review",
                "Экспорт содержит все доступные записи, обе версии и ограничения охвата. Это файл для сверки, не "
                "для импорта в редактор.",
            ),
            "edit": pgettext("Place duplication review", "Открыть редактор"),
            "back": pgettext("Place duplication review", "К списку мест"),
            "name": pgettext("Place duplication review", "Название AZ/RU/EN"),
            "address": pgettext("Place duplication review", "Адрес"),
            "phone": pgettext("Place duplication review", "Телефон"),
            "website": pgettext("Place duplication review", "Сайт"),
            "instagram": pgettext("Place duplication review", "Instagram"),
            "coordinates": pgettext("Place duplication review", "Координаты"),
            "search": pgettext("Place duplication review", "Проверить"),
            "reset": pgettext("Place duplication review", "Сбросить"),
            "not_found": pgettext("Place duplication review", "Совпадений в доступных версиях не найдено."),
            "failed": pgettext(
                "Place duplication review",
                "Проверка дублей не выполнена. Повторите её или откройте реестр.",
            ),
            "checking": pgettext("Place duplication review", "Проверяем доступные версии…"),
            "confirmed": pgettext("Place duplication review", "Совпадение места"),
            "probable": pgettext("Place duplication review", "Нужна ручная сверка"),
            "possible_branch": pgettext("Place duplication review", "Возможный отдельный филиал"),
            "network_contact": pgettext("Place duplication review", "Общий контакт — проверьте филиал"),
            "address_match": pgettext("Place duplication review", "Совпал адрес"),
            "nearby": pgettext("Place duplication review", "Рядом на карте"),
            "show_all": pgettext("Place duplication review", "Все результаты и версии"),
            "next": pgettext("Place duplication review", "Следующая"),
            "previous": pgettext("Place duplication review", "Предыдущая"),
            "source": pgettext("Place duplication review", "Источник совпадения"),
            "field": pgettext("Place duplication review", "Поле"),
            "status": pgettext("Place duplication review", "Статус"),
            "published": pgettext("Place duplication review", "Видно на сайте"),
            "unpublished": pgettext("Place duplication review", "Не опубликовано"),
            "deleted": pgettext("Place duplication review", "В удалённых"),
            "changed": pgettext("Place duplication review", "Отличается от базовой записи"),
            "branch": pgettext("Place duplication review", "Подтверждаю: это отдельный филиал с другим адресом"),
            "branch_hint": pgettext(
                "Place duplication review",
                "Сначала сравните найденные карточки. Подтверждение не разрешает повтор той же карточки по тому же "
                "адресу.",
            ),
            "snapshot_changed": pgettext(
                "Place duplication review",
                "Реестр изменился. Начните проверку заново или скачайте свежий экспорт.",
            ),
            "not_edit_import": pgettext(
                "Place duplication review",
                "Это экспорт для сверки дублей. Для редактирования используйте обычный экспорт одной карточки.",
            ),
            "results": pgettext("Place duplication review", "Совпадений"),
        }
