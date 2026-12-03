"""Localize captions and plural count templates for the public map widgets."""

from django.utils.translation import get_language, npgettext, override, pgettext

_COUNTS = {"one": 1, "few": 2, "many": 5}


def public_map_copy(chooser, events=False):
    language = (get_language() or "az").split("-", 1)[0]
    if language not in {"az", "ru", "en"}:
        language = "az"

    with override(language):
        copy = {
            "language": language,
            "counts": {
                "places": {
                    form: npgettext("Public map place count", "{count} место", "{count} места", count)
                    for form, count in _COUNTS.items()
                },
            },
        }
        if chooser:
            copy["chooser"] = {
                "location": pgettext("Public map venue selector", "В этой локации"),
                "close": pgettext("Home page", "Закрыть"),
            }
            copy["counts"]["chooser"] = {
                form: npgettext("Public map venue selector count", "{count} место", "{count} места", count)
                for form, count in _COUNTS.items()
            }
        if events:
            copy["events"] = {
                "about": pgettext("Home map venue", "О месте"),
                "here": pgettext("Home map venue", "Афиша здесь"),
                "places": pgettext("Home map venue", "Места здесь"),
                "back": pgettext("Home map venue", "Все события здесь"),
            }
            copy["counts"]["events"] = {
                form: npgettext("Home map venue event count", "{count} событие", "{count} события", count)
                for form, count in _COUNTS.items()
            }
        return copy
