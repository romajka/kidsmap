"""Gettext for UI paths that predate the site's current locale handling."""

from django.utils.translation import get_language, override
from django.utils.translation import pgettext as django_pgettext


def pgettext(context, message, *, default="az", fallback="en"):
    active = get_language()
    language = (active or default).split("-", 1)[0]
    if language not in ("az", "ru", "en"):
        language = fallback
    if language == active:
        return django_pgettext(context, message)
    with override(language):
        return django_pgettext(context, message)
