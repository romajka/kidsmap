from django.utils.functional import lazy

from catalog.services.permanent_place_rules import editor_pgettext

pgettext_lazy = lazy(editor_pgettext, str)

STATUS_LABELS = {
    "open": pgettext_lazy("Moderation appeal status", "Открытые"),
    "all": pgettext_lazy("Moderation appeal status", "Все"),
    "submitted": pgettext_lazy("Moderation appeal status", "Подана"),
    "second_review": pgettext_lazy("Moderation appeal status", "На повторной проверке"),
    "approved": pgettext_lazy("Moderation appeal status", "Удовлетворена"),
    "rejected": pgettext_lazy("Moderation appeal status", "Отклонена"),
}
KIND_LABELS = {
    "place": pgettext_lazy("Moderation appeal type", "Место"),
    "volunteer_revision": pgettext_lazy("Moderation appeal type", "Заявка на публикацию"),
    "publication_request": pgettext_lazy("Moderation appeal type", "Заявка на публикацию места"),
    "specialist": pgettext_lazy("Moderation appeal type", "Анкета специалиста"),
    "event": pgettext_lazy("Moderation appeal type", "Событие"),
    "place_review": pgettext_lazy("Moderation appeal type", "Отзыв о месте"),
    "specialist_review": pgettext_lazy("Moderation appeal type", "Отзыв о специалисте"),
    "activity_review": pgettext_lazy("Moderation appeal type", "Отзыв о занятии"),
    "event_review": pgettext_lazy("Moderation appeal type", "Отзыв о событии"),
    "site_review": pgettext_lazy("Moderation appeal type", "Отзыв о KidsMap"),
}


def kind_label(kind):
    return str(KIND_LABELS[kind])


def status_label(status):
    return str(STATUS_LABELS[status])


def present(appeal):
    appeal.kind_label = kind_label(appeal.kind)
    appeal.status_label = status_label(appeal.status)
    return appeal
