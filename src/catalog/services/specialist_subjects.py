"""Tutoring taxonomy shared by entry, validation, discovery and presentation.

Subjects retain their existing specialization codes and M2M storage, including
legacy profiles with only a precise subject and no generic tutor selection.
"""
from django.utils.translation import get_language, override, pgettext, pgettext_lazy


SUBJECTS = {
    'english_teacher': (pgettext_lazy("Specialist teaching subject", "Английский язык"), 'translate'),
    'math_tutor': (pgettext_lazy("Specialist teaching subject", "Математика"), 'calculate'),
    'azerbaijani_teacher': (pgettext_lazy("Specialist teaching subject", "Азербайджанский язык"), 'translate'),
    'russian_teacher': (pgettext_lazy("Specialist teaching subject", "Русский язык"), 'translate'),
    'physics_tutor': (pgettext_lazy("Specialist teaching subject", "Физика"), 'science'),
    'chemistry_tutor': (pgettext_lazy("Specialist teaching subject", "Химия"), 'experiment'),
    'biology_tutor': (pgettext_lazy("Specialist teaching subject", "Биология"), 'eco'),
    'history_tutor': (pgettext_lazy("Specialist teaching subject", "История"), 'history_edu'),
    'geography_tutor': (pgettext_lazy("Specialist teaching subject", "География"), 'public'),
    'informatics_tutor': (pgettext_lazy("Specialist teaching subject", "Информатика"), 'computer'),
    'french_teacher': (pgettext_lazy("Specialist teaching subject", "Французский язык"), 'translate'),
    'german_teacher': (pgettext_lazy("Specialist teaching subject", "Немецкий язык"), 'translate'),
}
REQUIRES_SUBJECT = frozenset({'tutor', 'exam_prep_tutor'})
TUTOR_CODES = REQUIRES_SUBJECT | SUBJECTS.keys() | {'primary_teacher'}


def subject_item(code, language=None):
    language = (language or get_language() or 'az').split('-')[0]
    label, icon = SUBJECTS[code]
    with override(language if language in ('az', 'ru', 'en') else 'az'):
        return {'value': code, 'label': str(label), 'icon': icon}


def matching_subject_codes(query):
    term = query.casefold()
    matches = set()
    for language in ('az', 'ru', 'en'):
        with override(language):
            matches.update(code for code, (label, _) in SUBJECTS.items() if term in str(label).casefold())
    return [code for code in SUBJECTS if code in matches]


def subject_required(specializations):
    codes = {spec.code for spec in specializations}
    return bool(codes & REQUIRES_SUBJECT and not codes & SUBJECTS.keys())


def subject_error():
    language = (get_language() or 'az').split('-')[0]
    with override(language if language in ('az', 'ru', 'en') else 'en'):
        return pgettext(
            "Specialist subject validation",
            "Выберите хотя бы один предмет для репетитора или подготовки к экзаменам.",
        )


def profile_subjects(specialist, language=None):
    codes = {s.code for s in specialist.specializations.all()}
    return [subject_item(code, language) for code in SUBJECTS if code in codes]


def form_subject_options(form):
    specs = {str(spec.pk): spec for spec in form.fields['specializations'].queryset}
    widgets = {str(widget.data['value']): widget for widget in form['specializations']}
    by_code = {spec.code: (pk, spec) for pk, spec in specs.items()}
    return [dict(subject_item(code), widget=widgets[by_code[code][0]])
            for code in SUBJECTS if code in by_code]


def form_subject_rules(form):
    specs = list(form.fields['specializations'].queryset)
    return {
        'requires': [str(s.pk) for s in specs if s.code in REQUIRES_SUBJECT],
        'subjects': [str(s.pk) for s in specs if s.code in SUBJECTS],
    }
