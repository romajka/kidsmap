"""Email for a moderator's decision on a place: what was decided, why, what next.

The author asked for the moderator's reason to be in the email itself, so the
reason is included (escaped in HTML). The link leads to the login-protected
notification inbox, where the current edit link is authorized at click time.
"""
from django.conf import settings
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import override, pgettext_lazy

DECISIONS = ('needs_changes', 'rejected')

_TONES = {
    'needs_changes': {'accent': '#a8660b', 'badge_bg': '#fdf3dc', 'badge_fg': '#7a5300', 'note_bg': '#fffaf0'},
    'rejected': {'accent': '#a3342d', 'badge_bg': '#fcebea', 'badge_fg': '#7a231e', 'note_bg': '#fff7f6'},
}


_COMMON_MESSAGES = {
    "note_label": pgettext_lazy("Place moderation decision email", "Комментарий модератора"),
    "place": pgettext_lazy("Place moderation decision email", "Место"),
    "button": pgettext_lazy("Place moderation decision email", "Открыть в кабинете"),
    "footer": pgettext_lazy(
        "Place moderation decision email",
        "Письмо отправлено, потому что модератор KidsMap проверил ваше место.",
    ),
}
_DECISION_MESSAGES = {
    ("needs_changes", True): {
        "badge": pgettext_lazy("Place moderation decision email", "Нужна доработка"),
        "lead": pgettext_lazy(
            "Place moderation decision email",
            "Правки к месту «{name}» вернули на доработку. "
            "Текущая версия на сайте не меняется.",
        ),
        "next": pgettext_lazy(
            "Place moderation decision email",
            "Исправьте отмеченное и отправьте правки на проверку снова.",
        ),
    },
    ("needs_changes", False): {
        "badge": pgettext_lazy("Place moderation decision email", "Нужна доработка"),
        "lead": pgettext_lazy("Place moderation decision email", "Модератор вернул место «{name}» на доработку."),
        "next": pgettext_lazy(
            "Place moderation decision email",
            "Исправьте отмеченное и отправьте карточку на проверку снова — мы посмотрим её в ближайшее время.",
        ),
    },
    ("rejected", True): {
        "badge": pgettext_lazy("Place moderation decision email", "Отклонено"),
        "lead": pgettext_lazy(
            "Place moderation decision email",
            "Правки к месту «{name}» отклонены. "
            "Текущая версия на сайте не меняется.",
        ),
        "next": pgettext_lazy("Place moderation decision email", "Если есть вопросы, напишите нам на info@kidsmap.az."),
    },
    ("rejected", False): {
        "badge": pgettext_lazy("Place moderation decision email", "Отклонено"),
        "lead": pgettext_lazy(
            "Place moderation decision email",
            "Место «{name}» не прошло модерацию и не будет опубликовано.",
        ),
        "next": pgettext_lazy("Place moderation decision email", "Если есть вопросы, напишите нам на info@kidsmap.az."),
    },
}


def _copy(decision, name, edits):
    state = 'needs_changes' if decision == 'needs_changes' else 'rejected'
    messages = _DECISION_MESSAGES[state, bool(edits)]
    result = {}
    for language in ('az', 'ru', 'en'):
        with override(language):
            result[language] = {
                **{key: str(label) for key, label in _COMMON_MESSAGES.items()},
                'badge': str(messages['badge']),
                'lead': messages['lead'].format(name=name),
                'next': str(messages['next']),
            }
    return result


def is_place_decision(item):
    context = item.event_context if isinstance(item.event_context, dict) else {}
    return (item.event_kind == 'moderation_decision' and context.get('decision') in DECISIONS
            and isinstance(context.get('reason'), str) and context.get('reason').strip()
            and (item.entity_type == 'place'
                 or (item.entity_type == 'volunteer_revision' and context.get('target_type') == 'place')))


def _edits(item):
    """Edits to a public card (the live version stays) vs. a new card."""
    from catalog.models import Place, VolunteerPlaceRevision
    if item.entity_type == 'place':
        return False
    revision = VolunteerPlaceRevision.objects.filter(pk=item.entity_id).select_related('place').first()
    place = getattr(revision, 'place', None)
    return bool(place and isinstance(place, Place) and place.is_public)


def build(item):
    """(subject, text_body, html_body) for one place decision."""
    from catalog.services.workflow_email_policy import inbox_url
    context = item.event_context
    decision = context['decision']
    titles = context.get('titles') if isinstance(context.get('titles'), dict) else {}
    name = ' '.join(str(titles.get('az') or titles.get('ru') or titles.get('en') or '').split())[:120] or 'KidsMap'
    reason = context['reason'].strip()[:4000]
    copy = _copy(decision, name, _edits(item))
    url = inbox_url()
    subject = f"KidsMap: {copy['az']['badge']} / {copy['ru']['badge']} — {name}"
    langs = ('az', 'ru', 'en')
    body = '\n'.join([
        *(copy[lang]['lead'] for lang in langs), '',
        ' / '.join(copy[lang]['note_label'] for lang in langs) + ':', reason, '',
        *(copy[lang]['next'] for lang in langs), '',
        ' / '.join(copy[lang]['button'] for lang in langs) + ':', url, '',
    ])
    site_url = (settings.PUBLIC_BASE_URL or 'https://kidsmap.az').rstrip('/')
    html = render_to_string('emails/place_moderation_decision.html', {
        'subject': subject, 'preheader': copy['ru']['lead'], 'title': name, 'reason': reason,
        'copy': copy, 'tone': _TONES[decision], 'action_url': url, 'site_url': site_url,
        'languages': [{'code': lang, 'text': copy[lang]} for lang in ('az', 'ru', 'en')],
    })
    return subject, body, html
