from django import forms
from django.core.validators import URLValidator
from django.utils.functional import lazy

from catalog.services.permanent_place_rules import editor_pgettext

pgettext_lazy = lazy(editor_pgettext, str)


class AppealForm(forms.Form):
    explanation = forms.CharField(
        label=pgettext_lazy("Moderation appeal form", "Почему вы не согласны?"),
        max_length=4000, widget=forms.Textarea(attrs={"rows": 4}),
    )
    evidence_url = forms.CharField(
        label=pgettext_lazy("Moderation appeal form", "Ссылка на материалы"),
        max_length=2000, required=False,
        validators=[URLValidator(schemes=["http", "https"])],
        widget=forms.URLInput(attrs={"placeholder": "https://", "dir": "ltr"}),
    )


class DecisionForm(forms.Form):
    reason = forms.CharField(
        label=pgettext_lazy("Moderation appeal form", "Обоснование решения"),
        max_length=4000, widget=forms.Textarea(attrs={"rows": 4}),
    )
