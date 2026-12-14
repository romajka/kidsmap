"""One-time editor outcomes, queued only after the database action commits."""
from django.db import transaction
from django.utils.translation import get_language, gettext, npgettext, override, pgettext

from catalog.services.permanent_place_rules import place_editor_language

_SESSION_KEY = '_km_place_editor_result'
_ACTIONS = frozenset({'draft', 'save', 'moderation', 'publish'})
_OWNER_DESTINATIONS = frozenset({'owner_place_create', 'owner_place_edit', 'owner_places_dashboard'})


def editor_feedback_copy(default_language):
    language = (get_language() or default_language).split("-", 1)[0]
    if language not in ("az", "ru", "en"):
        return None
    with override(language):
        return {
            "draft": pgettext("Place editor action feedback", "Черновик сохранён"),
            "moderation": pgettext("Place editor action feedback", "Место отправлено на модерацию"),
            "publish": pgettext("Place editor action feedback", "Место опубликовано"),
            "draftBody": pgettext(
                "Place editor action feedback",
                "Продолжить заполнение можно в своих черновиках. Место пока не опубликовано.",
            ),
            "moderationBody": pgettext(
                "Place editor action feedback",
                "Администратор проверит информацию перед публикацией.",
            ),
            "publishBody": pgettext("Place editor action feedback", "Карточка доступна посетителям сайта."),
            "validation": pgettext("Place editor action feedback", "Проверьте отмеченные поля"),
            "validationBody": pgettext(
                "Place editor action feedback",
                "Исправьте подсказанные ошибки и повторите действие. Введённые данные остаются в форме.",
            ),
            "conflict": pgettext("Place editor action feedback", "Карточка изменилась"),
            "conflictBody": pgettext(
                "Place editor action feedback",
                "Откройте актуальную версию перед продолжением. Ваши изменения остаются в этой форме.",
            ),
            "network": pgettext("Place editor action feedback", "Нет связи с сервером"),
            "networkBody": pgettext(
                "Place editor action feedback",
                "Проверьте соединение и нажмите «Повторить». Подтверждение сохранения ещё не получено.",
            ),
            "server": pgettext("Place editor action feedback", "Не удалось завершить действие"),
            "serverBody": pgettext(
                "Place editor action feedback",
                "Сервер не подтвердил сохранение. Данные остаются в форме — попробуйте ещё раз.",
            ),
            "pending": pgettext("Place editor action feedback", "Остались несохранённые изменения"),
            "pendingBody": pgettext(
                "Place editor action feedback",
                "Дождитесь завершения сохранения и повторите действие.",
            ),
            "save": pgettext("Place editor action feedback", "Изменения сохранены"),
            "saveBody": pgettext("Place editor action feedback", "Обновлённые данные успешно сохранены."),
            "okText": pgettext("Place editor action feedback", "Понятно"),
        }


def admin_place_action_copy():
    language = place_editor_language()
    with override(language):
        return {
            "language": language,
            "publish_title": pgettext("Place admin actions", "Опубликовать карточку?"),
            "publish_body": pgettext("Place admin actions", "Карточка станет доступна пользователям сайта."),
            "publish": gettext("Опубликовать"),
            "unpublish_title": pgettext("Place admin actions", "Снять карточку с публикации?"),
            "unpublish_body": pgettext(
                "Place admin actions", "Она перестанет отображаться на сайте и перейдёт в черновики.",
            ),
            "unpublish": gettext("Снять с публикации"),
            "cancel": gettext("Отмена"),
            "close": gettext("Закрыть"),
            "not_ready_title": pgettext("Place admin actions", "Карточка пока не готова"),
            "not_ready_progress": pgettext(
                "Place admin actions", "Заполнено %(done)s из %(total)s обязательных пунктов.",
            ),
            "view_problem": {
                category: npgettext(
                    "Place admin actions", "Посмотреть %(count)s проблему", "Посмотреть %(count)s проблем", count,
                )
                for category, count in (("one", 1), ("few", 2), ("many", 5), ("other", 5))
            },
            "save_error_title": pgettext("Place admin actions", "Не удалось сохранить карточку"),
            "validation_message": pgettext("Place admin actions", "Исправьте отмеченные поля и попробуйте снова."),
            "show_errors": pgettext("Place admin actions", "Показать ошибки"),
            "save_network_status": pgettext("Place admin actions", "Ошибка сохранения"),
            "save_network_message": pgettext("Place admin actions", "Проверьте соединение и попробуйте снова."),
            "save_success": pgettext("Place editor action feedback", "Изменения сохранены"),
        }


def queue_editor_result(request, *, action, message, next_url="", next_label=""):
    if action not in _ACTIONS:
        raise ValueError('Unsupported editor action')
    result = {'action': action, 'outcome': 'success', 'message': str(message)}
    if next_url and next_label and next_url.startswith('/') and not next_url.startswith('//'):
        result.update(next_url=str(next_url), next_label=str(next_label))
    transaction.on_commit(lambda: request.session.__setitem__(_SESSION_KEY, result))


def editor_result_context(request):
    user = getattr(request, 'user', None)
    if not getattr(user, 'is_authenticated', False) or not getattr(user, 'is_active', False):
        return {}
    if getattr(request, 'site_preview', False):
        return {}
    name = getattr(getattr(request, 'resolver_match', None), 'url_name', '')
    if name not in _OWNER_DESTINATIONS and not request.path.startswith('/admin/'):
        return {}
    if request.method != 'GET':
        # A failed native POST renders a bound form. Do not replay an older
        # successful action after it; read-only preview requests are excluded.
        request.session.pop(_SESSION_KEY, None)
        return {}
    result = request.session.pop(_SESSION_KEY, None)
    if not isinstance(result, dict) or result.get('action') not in _ACTIONS or result.get('outcome') != 'success':
        return {}
    return {'place_editor_result': result}
