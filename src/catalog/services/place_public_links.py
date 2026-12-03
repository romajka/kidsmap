"""Small, validated public contact links shared by all Place entry points."""
from urllib.parse import urlsplit
from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.utils.translation import override, pgettext

from catalog.services.permanent_place_rules import place_editor_language


def normalize_public_links(value):
    if value is None or value == "":
        return []
    with override(place_editor_language()):
        if not isinstance(value, list) or len(value) > 5:
            raise ValidationError(pgettext("Place contact links validation", "Добавьте не больше 5 ссылок."))
        result = []
        for row in value:
            if not isinstance(row, dict) or set(row) != {"label", "url"}:
                raise ValidationError(pgettext("Place contact links validation", "Для ссылки нужны название и адрес."))
            label, url = row["label"], row["url"]
            if not isinstance(label, str) or not isinstance(url, str):
                raise ValidationError(pgettext("Place contact links validation", "Для ссылки нужны название и адрес."))
            label, url = label.strip(), url.strip()
            if not label or len(label) > 80 or len(url) > 500 or any(ord(c) < 32 for c in label + url):
                raise ValidationError(
                    pgettext(
                        "Place contact links validation",
                        "Название ссылки — от 1 до 80 символов, адрес — до 500.",
                    )
                )
            try:
                parts = urlsplit(url)
                if parts.username or parts.password:
                    raise ValueError
                URLValidator(schemes=["http", "https"])(url)
            except (ValueError, ValidationError) as exc:
                raise ValidationError(
                    pgettext(
                        "Place contact links validation",
                        "Укажите публичную ссылку с https:// или http://, без логина и пароля.",
                    )
                ) from exc
            result.append({"label": label, "url": url})
        return result


def validate_public_links(value):
    normalize_public_links(value)


class PublicLinksFormMixin:
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if 'public_links' in self.fields:
            self.fields['public_links'].widget=forms.HiddenInput(attrs={'data-public-links-input':''})
            self.fields['public_links'].required=False

    def clean_public_links(self):
        if self.is_bound and 'public_links' not in self.data:
            return normalize_public_links(self.initial.get('public_links',getattr(self.instance,'public_links',[])))
        return normalize_public_links(self.cleaned_data.get('public_links'))
