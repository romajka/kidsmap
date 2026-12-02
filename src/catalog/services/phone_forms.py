"""Shared contact editing; model and publication validation use phone_numbers too."""
from functools import partial

import phonenumbers
from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator

from catalog.services.phone_numbers import format_phone, normalize_phone, normalize_whatsapp, require_administration_name
from catalog.services.ui_translation import pgettext as site_pgettext


pgettext = partial(site_pgettext, default="ru", fallback="ru")


def configure_contact_form(form):
    compact = getattr(form, 'compact_contact_fields', False)
    form._original_contact_values = {}
    region = form.initial.get('phone_country') or getattr(getattr(form, 'instance', None), 'phone_country', 'AZ') or 'AZ'
    for name in ('phone1', 'phone2', 'phone3', 'phone', 'whatsapp_number', 'whatsapp', 'administration_phone'):
        if name not in form.fields:
            continue
        field = form.fields[name]
        original = form.initial.get(name, getattr(getattr(form, 'instance', None), name, '')) or ''
        form._original_contact_values[name] = str(original)
        field.required = False
        field.max_length = 80
        field.validators = [v for v in field.validators if not isinstance(v, MaxLengthValidator)] + [MaxLengthValidator(80)]
        field.widget.attrs.update({'autocomplete': 'tel', 'inputmode': 'tel', 'maxlength': '80', 'placeholder': '+994 50 123 45 67', 'data-km-phone': '1'})
        field.widget.attrs.pop('data-km-az-phone', None)
        form.initial[name] = format_phone(original, default_region=region)
        if name in ('whatsapp_number', 'whatsapp'):
            field.help_text = pgettext(
                "Contact form",
                "Номер с кодом страны или ссылка https://wa.me/номер. Наличие аккаунта не проверяется.",
            )
            field.label = 'WhatsApp' if name == 'whatsapp' else pgettext("Contact form", "Отдельный номер WhatsApp")
        elif 'phone_country' not in form.fields:
            field.help_text = pgettext(
                "Contact form",
                "Местные номера — Азербайджан (+994). Для другой страны укажите +код. "
                "Формат не подтверждает существование номера.",
            )
        elif compact:
            field.help_text = pgettext(
                "Contact form",
                "Номер Азербайджана: 050 123 45 67 или +994 50 123 45 67. Для другой страны укажите +код.",
            )
        else:
            field.help_text = pgettext(
                "Contact form",
                "Местный номер — по выбранной стране. Для другой страны укажите +код. "
                "Формат не подтверждает существование номера.",
            )
    if 'administration_name' in form.fields:
        form.fields['administration_name'].label = pgettext("Contact form", "Ответственная организация")
    if 'administration_phone' in form.fields:
        field = form.fields['administration_phone']
        field.label = pgettext("Contact form", "Официальный телефон организации")
        field.help_text = pgettext("Contact form", "Укажите номер из официального источника организации.")
    if 'phone_country' in form.fields:
        original = form.initial.get('phone_country') or getattr(form.instance, 'phone_country', 'AZ') or 'AZ'
        form.fields['phone_country'] = forms.ChoiceField(
            required=True,
            label=pgettext("Contact form", "Страна местного номера"),
            choices=[
                (region, f'{region} (+{phonenumbers.country_code_for_region(region)})')
                for region in sorted(phonenumbers.SUPPORTED_REGIONS)
            ],
            widget=forms.Select(attrs={'class': 'field'}),
        )
        form.initial['phone_country'] = original
        if compact:
            form.fields['phone_country'].widget = forms.HiddenInput(attrs={'data-km-local-default':'AZ'})
    if 'whatsapp_mode' in form.fields:
        instance = getattr(form, 'instance', None)
        original = (form.initial.get('whatsapp_mode') or getattr(instance, 'whatsapp_mode', 'legacy')) if getattr(instance, 'pk', None) else 'same'
        if compact and not getattr(instance, 'pk', None):
            original = 'none'
        missing_whatsapp = (
            pgettext("Contact form", "Не указывать WhatsApp")
            if compact else pgettext("Contact form", "WhatsApp отсутствует")
        )
        choices = [
            ('same', pgettext("Contact form", "WhatsApp совпадает с телефоном")),
            ('separate', pgettext("Contact form", "Отдельный номер WhatsApp")),
            ('none', missing_whatsapp),
        ]
        if original == 'legacy':
            choices.insert(0, ('legacy', pgettext("Contact form", "Как в существующей карточке")))
        form.fields['whatsapp_mode'] = forms.ChoiceField(choices=choices, label='WhatsApp', widget=forms.Select(attrs={'class': 'field'}))
        form.initial['whatsapp_mode'] = original
    if form.is_bound:
        # Old clients and partial candidate saves must not clear newly added fields.
        data = form.data.copy()
        for name in ('phone_country', 'whatsapp_mode', 'whatsapp_number', 'administration_name', 'administration_phone'):
            if name in form.fields and form.add_prefix(name) not in data:
                data[form.add_prefix(name)] = form.initial.get(name, '')
        form.data = data


def _contact_input_region(form, name, value, region):
    if getattr(form, 'compact_contact_fields', False) and (
            getattr(getattr(form, 'instance', None), 'pk', None) or form._preserve_existing_contacts):
        original = form._original_contact_values.get(name, '')
        original_region = form.initial.get('phone_country') or getattr(form.instance, 'phone_country', 'AZ') or 'AZ'
        if value in (original.strip(), format_phone(original, default_region=original_region).strip()):
            return original_region
    return region


def _contact_error(form, error):
    if getattr(form, 'compact_contact_fields', False) and getattr(error, 'code', None) == 'invalid_phone':
        return ValidationError(
            pgettext(
                "Contact form",
                "Укажите корректный номер: 050 123 45 67 или +994 50 123 45 67. "
                "Для другой страны используйте международный +код.",
            ),
            code='invalid_phone',
        )
    return error


def clean_contact_form(form, cleaned):
    region = cleaned.get('phone_country') or 'AZ'
    for name, original in form._original_contact_values.items():
        if name not in cleaned:
            continue
        value = str(cleaned.get(name) or '').strip()
        input_region = _contact_input_region(form, name, value, region)
        try:
            normalizer = normalize_whatsapp if name in ('whatsapp_number', 'whatsapp') else normalize_phone
            cleaned[name] = normalizer(value, default_region=input_region)
        except ValidationError as exc:
            # Historical invalid numbers need manual review, not invented repairs.
            # An unrelated edit must still round-trip the untouched raw value.
            if (getattr(getattr(form, 'instance', None), 'pk', None) or form._preserve_existing_contacts) and value in (original.strip(), format_phone(original).strip()):
                cleaned[name] = original
            else:
                form.add_error(name, _contact_error(form, exc))
    if 'administration_name' in cleaned:
        try:
            require_administration_name(cleaned['administration_name'], cleaned.get('administration_phone'))
        except ValidationError as exc:
            form.add_error('administration_name', exc)
    if cleaned.get('whatsapp_mode') == 'separate' and not cleaned.get('whatsapp_number') and 'whatsapp_number' not in form.errors:
        form.add_error('whatsapp_number', pgettext("Contact form", "Укажите отдельный номер WhatsApp."))
    return cleaned


class ContactPhoneFormMixin:
    @property
    def editor_errors(self):
        if not self.is_bound:return {}
        # The publication summary repeats the same field issues. Keep genuine
        # non-field failures (for example a version conflict) visible.
        errors=self.errors.as_data();has_fields=any(name!='__all__' for name in errors)
        result={}
        for name,items in errors.items():
            messages=[str(message) for error in items
                if not (has_fields and name=='__all__' and error.code=='publication_incomplete')
                for message in error.messages]
            if messages:result[name]=messages
        return result

    @property
    def editor_error_targets(self):
        return {name:[(error.params or {}).get('field_path') for error in errors]
            for name,errors in self.errors.as_data().items()} if self.is_bound else {}

    def __init__(self, *args, **kwargs):
        self._preserve_existing_contacts = kwargs.pop('preserve_existing_contacts', False)
        super().__init__(*args, **kwargs)
        configure_contact_form(self)
        if 'instagram' in self.fields:
            self._original_instagram_value = self.initial.get(
                'instagram', getattr(getattr(self, 'instance', None), 'instagram', '')) or ''
            # Do not silently erase whitespace/control characters before validation.
            self.fields['instagram'].strip = False

    def clean_instagram(self):
        from catalog.services.place_social_profiles import validate_instagram_profile
        value = self.cleaned_data.get('instagram') or ''
        try:
            return validate_instagram_profile(value)
        except ValidationError:
            if (getattr(getattr(self, 'instance', None), 'pk', None) or self._preserve_existing_contacts) and value == self._original_instagram_value:
                return self._original_instagram_value
            raise

    def _clean_phone(self, name):
        value = str(self.cleaned_data.get(name) or '').strip()
        region = self.cleaned_data.get('phone_country') or self.data.get(self.add_prefix('phone_country')) or self.initial.get('phone_country') or 'AZ'
        region = _contact_input_region(self, name, value, region)
        try:
            return normalize_phone(value, default_region=region)
        except ValidationError as exc:
            original = self._original_contact_values.get(name, '')
            if (getattr(getattr(self, 'instance', None), 'pk', None) or self._preserve_existing_contacts) and value in (original.strip(), format_phone(original, default_region=region).strip()):
                return original
            error = _contact_error(self, exc)
            if error is exc:
                raise
            raise error from exc

    def clean_phone1(self):
        return self._clean_phone('phone1')

    def clean_phone2(self):
        return self._clean_phone('phone2')

    def clean_phone3(self):
        return self._clean_phone('phone3')

    def clean(self):
        return clean_contact_form(self, super().clean())
