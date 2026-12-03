import json

from django import forms
from django.db import models
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from catalog.forms import PlaceScheduleEditorFormMixin, SubcategorySelect, MultipleFileField, PlainMultipleImageInput
from catalog.services.phone_forms import ContactPhoneFormMixin
from catalog.services.place_public_links import PublicLinksFormMixin
from catalog.models import Place, Subcategory
from catalog.services.image_uploads import normalize_uploaded_image, MAX_GALLERY_IMAGES, MAX_IMAGE_BATCH_BYTES
from catalog.services.pricing_plans import normalize_pricing_plans
from catalog.services.place_schedule import validate_schedule_payload, dump_schedule_payload, WEEKDAY_ORDER
from catalog.services.locations import clean_location_fields, configure_location_choices, init_location_fields


# Everything else (owner, creator, publication, verification, SEO, ratings,
# recommendation flags, deletion) is server-owned and never mass-assigned.
CONTENT_FIELDS = (
    "name_az", "name_ru", "name_en", "category", "subcategory",
    "description_az", "description_ru", "description_en",
    "age_from", "age_to", "age_open_ended", "age_varies_by_program", "offers_adult_classes",
    "district", "metro", "address", "lat", "lng",
    "phone1", "phone2", "phone3", "phone_country", "whatsapp_mode", "whatsapp_number", "instagram", "website", "public_links",
    "photo", "cover_photo", "schedule", "schedule_mode",
    "schedule_note_az", "schedule_note_ru", "schedule_note_en",
    "price_mode", "lesson_duration_minutes", "lesson_format",
    "lessons_per_week", "lessons_per_month",
    "extra_conditions", "additional_info",
    "extra_conditions_az", "extra_conditions_ru", "extra_conditions_en",
    "additional_info_az", "additional_info_ru", "additional_info_en",
    "custom_price_badge_az", "custom_price_badge_ru", "custom_price_badge_en",
    "administration_name", "administration_phone",
)


class VolunteerPlaceForm(PublicLinksFormMixin, ContactPhoneFormMixin, PlaceScheduleEditorFormMixin, forms.ModelForm):
    require_location_region = False
    revision_version = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    base_token = forms.CharField(widget=forms.HiddenInput)
    create_as_distinct_branch = forms.BooleanField(required=False, widget=forms.CheckboxInput(attrs={'aria-describedby': 'branch-help'}))
    pricing_plans = forms.CharField(required=False, widget=forms.HiddenInput(attrs={"data-tariff-input": ""}))
    gallery_images = MultipleFileField(label=_("Дополнительные фото (до 10)"), required=False,
        widget=PlainMultipleImageInput(attrs={'accept':'image/jpeg,image/png,image/webp,.heic,.heif,.hif'}))
    gallery_order = forms.JSONField(required=False, widget=forms.HiddenInput)
    delete_gallery_ids = forms.MultipleChoiceField(required=False, widget=forms.CheckboxSelectMultiple)
    region = forms.ChoiceField(
        label=_("Город / регион"),
        required=False,
        choices=(),
        widget=forms.Select(attrs={"class": "field", "data-km-location-region": ""}),
    )
    district = forms.ChoiceField(
        label=_("Район города"),
        required=False,
        choices=(),
        widget=forms.Select(attrs={"class": "field", "data-km-location-district": ""}),
    )

    class Meta:
        model = Place
        fields = CONTENT_FIELDS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # An empty optional multi-select from older form clients means no
        # deletion; nonempty unknown IDs still fail the scoped choices check.
        if self.is_bound and self.data.get('delete_gallery_ids') == '':
            values = self.data.getlist('delete_gallery_ids') if hasattr(self.data, 'getlist') else [self.data.get('delete_gallery_ids')]
            if values == ['']:
                self.data = self.data.copy()
                self.data.pop('delete_gallery_ids', None)
        self.draft_save_only = bool(self.data and self.data.get("action") == "draft")
        self.invalid_schedule = False
        if self.is_bound and self.data.get("structured_schedule"):
            # The shared editor initializer expects normalized day objects.
            # Validate hostile/malformed payloads before giving it display data.
            try:
                raw = json.loads(self.data["structured_schedule"])
                if not isinstance(raw, list) or any(
                    not isinstance(day, dict) or day.get("weekday") not in WEEKDAY_ORDER
                    or not isinstance(day.get("intervals", []), list)
                    or any(not isinstance(interval, dict) for interval in day.get("intervals", []))
                    for day in raw
                ):
                    raise ValueError
                validation = validate_schedule_payload(raw)
                self.invalid_schedule = bool(validation.errors)
                normalized = validation.days
            except (ValueError, TypeError, KeyError, AttributeError):
                self.invalid_schedule = True
                normalized = []
            self.data = self.data.copy()
            self.data["structured_schedule"] = dump_schedule_payload(normalized)
        self._init_schedule_editor()
        self.fields["price_mode"].widget = forms.HiddenInput()
        self.fields["price_mode"].required = False
        self.fields["photo"].widget = forms.FileInput()
        self.fields["cover_photo"].widget = forms.FileInput()
        self.fields["photo"].widget.attrs["accept"] = "image/jpeg,image/png,image/webp,image/heic"
        self.fields["cover_photo"].widget.attrs["accept"] = "image/jpeg,image/png,image/webp,image/heic"
        for name in ('photo', 'cover_photo'):
            self.fields[name].widget.attrs['aria-describedby'] = f'{name}-help'
        for field in self.fields.values():
            if isinstance(field.widget, forms.Textarea):
                field.widget.attrs["rows"] = 3
        for name in ("extra_conditions", "additional_info"):
            self.fields[name].label = f'{self.fields[name].label} — {_("Текст старой карточки (RU)")}'
            self.fields[name].help_text = _("Показывается только в RU, если соответствующий перевод RU пуст. Чтобы убрать примечание полностью, очистите и перевод, и старый текст.")
        if not self.is_bound:
            self.initial["pricing_plans"] = json.dumps(self.instance.pricing_plans, ensure_ascii=False)
        init_location_fields(self, self.instance)
        configure_location_choices(self)
        self.fields["subcategory"].widget = SubcategorySelect()
        self.fields["subcategory"].queryset = Subcategory.objects.select_related("category").all()
        from catalog.services.publication_forms import gallery_for_edit
        from catalog.services.photo_gallery import gallery_key
        self._saved_gallery = gallery_for_edit(self.instance)
        self.photo_gallery_ids = [row['id'] for row in self._saved_gallery if row['id'] is not None]
        self.candidate_gallery_keys = [gallery_key(row) for row in self._saved_gallery if row['id'] is None]
        self.fields['delete_gallery_ids'].choices = [(str(row['id']) if row['id'] is not None else gallery_key(row), _("Фото %(number)s") % {'number':index+1}) for index,row in enumerate(self._saved_gallery)]

    def clean(self):
        cleaned = super().clean()
        category, subcategory = cleaned.get("category"), cleaned.get("subcategory")
        if subcategory and category and subcategory.category_id != category.pk:
            self.add_error("subcategory", _("Подкатегория должна относиться к выбранной категории."))
        cleaned = clean_location_fields(self, cleaned)
        if (
            cleaned.get("region") == "baku"
            and not cleaned.get("district")
            and (getattr(self.instance, "district", "") or "").strip() == "baku"
        ):
            cleaned["district"] = "baku"
        if self.invalid_schedule:
            self.add_error("structured_schedule", _("Проверьте расписание работы."))
        if not any((cleaned.get(f"name_{lang}") or "").strip() for lang in ("az", "ru", "en")):
            self.add_error("name_az", _("Укажите название места."))
        self.instance.name = next(((cleaned.get(f"name_{lang}") or "").strip() for lang in ("az", "ru", "en") if (cleaned.get(f"name_{lang}") or "").strip()), "")
        if cleaned.get("age_open_ended"):
            cleaned["age_to"] = None
            cleaned["age_from"] = cleaned.get("age_from") or 0
        cleaned["price_mode"] = cleaned.get("price_mode") or Place.PRICE_MODE_TARIFFS
        try:
            cleaned["pricing_plans"] = normalize_pricing_plans(cleaned.get("pricing_plans") or "[]", allow_verified=False, legacy_place=self.instance)
        except ValidationError as exc:
            self.add_error("pricing_plans", exc)
        raw = cleaned.get("structured_schedule") or self.data.get("structured_schedule")
        if raw:
            try:
                if not isinstance(json.loads(raw), list):
                    raise ValueError
            except (ValueError, TypeError):
                self.add_error("structured_schedule", _("Проверьте расписание работы."))
        gallery = cleaned.get('gallery_images') or []
        deleted = cleaned.get('delete_gallery_ids') or []
        slots = max(MAX_GALLERY_IMAGES - len(self._saved_gallery) + len(deleted), 0)
        if len(gallery) > slots:
            self.add_error('gallery_images', _("В галерее может быть не больше 10 фото."))
        total = sum(getattr(file, 'size', 0) for file in gallery)
        total += sum(getattr(self.files.get(name), 'size', 0) for name in ('photo','cover_photo'))
        if total > MAX_IMAGE_BATCH_BYTES:
            self.add_error('gallery_images', _("Общий размер фотографий не должен превышать 22 МБ."))
        normalized = []
        if 'gallery_images' not in self.errors:
            for file in gallery:
                try:
                    normalized.append(normalize_uploaded_image(file))
                except ValidationError as error:
                    self.add_error('gallery_images', error)
            if 'gallery_images' not in self.errors:
                cleaned['gallery_images'] = normalized
                from catalog.services.photo_gallery import validate_gallery_order
                try:
                    validate_gallery_order(cleaned.get('gallery_order'), self.photo_gallery_ids, deleted, len(normalized), self.candidate_gallery_keys)
                except ValidationError as error:
                    self.add_error('gallery_images', error)
        return self._clean_schedule_editor(cleaned)

    def full_clean(self):
        super().full_clean()
        for name in ('photo', 'cover_photo'):
            errors = self.errors.get(name, [])
            self.fields[name].widget.attrs['aria-invalid'] = 'true' if errors else 'false'
            self.fields[name].widget.attrs['aria-describedby'] = ' '.join([f'{name}-help', *[f'{name}-error-{i}' for i in range(1, len(errors) + 1)]])

    def clean_photo(self):
        value = self.cleaned_data.get("photo")
        return normalize_uploaded_image(value) if "photo" in self.files else value

    def clean_cover_photo(self):
        value = self.cleaned_data.get("cover_photo")
        return normalize_uploaded_image(value) if "cover_photo" in self.files else value

    @property
    def publication_rules(self):
        # Owner browser validation differs from canonical moderation readiness.
        # Volunteer mode shows server readiness; it never claims owner-rule readiness.
        return {}

    @property
    def wizard_steps(self):
        from catalog.services.permanent_place_wizard import build_steps
        steps = build_steps(self)
        steps[5]["fields"] = [self["photo"], self["cover_photo"]]
        extra = [name for name in CONTENT_FIELDS if name.startswith("custom_price_badge_")]
        steps[2]["optional"] = [self[name] for name in extra]
        return steps

    @property
    def pricing_editor_contract(self):
        from catalog.services.pricing_editor_contract import build_pricing_editor_contract
        return build_pricing_editor_contract()

    @property
    def wizard_copy(self):
        from catalog.services.permanent_place_wizard import ui_copy
        from catalog.services.permanent_place_rules import editor_pgettext as pgettext
        ui = ui_copy()
        ui.update(intro=pgettext(
            "Volunteer place forms",
            "Заполните карточку и отправьте её администратору. Публикация — только после проверки.",
        ),
                  submit=_("Отправить на проверку"), browser_saved=pgettext(
                      "Volunteer place forms",
                      "Есть несохранённые изменения. Сохраните черновик перед выходом.",
                  ),
                  ready=pgettext(
                      "Volunteer place forms",
                      "После сохранения готовность будет пересчитана сервером.",
                  ))
        return ui

    def sections(self):
        groups = (
            (_("Основное"), ("name_az", "category", "subcategory", "description_az"), False),
            (_("Переводы (необязательно)"), ("name_ru", "name_en", "description_ru", "description_en"), True),
            (_("Возраст"), CONTENT_FIELDS[8:12], False),
            (_("Адрес и контакты"), ("region",) + CONTENT_FIELDS[12:22] + ("administration_name", "administration_phone"), False),
            (_("Фотографии"), ("photo", "cover_photo"), False),
            (_("Дополнительно"), CONTENT_FIELDS[30:40], True),
        )
        return [(title, [self[name] for name in names if not self[name].is_hidden], optional) for title, names, optional in groups]

# Additional entity editors use publication.fields_for for server validation.
# This bounded field map only controls presentation, never authorization.
VOLUNTEER_ENTITY_FIELDS = {
    'organization': ('name_az', 'name_ru', 'name_en', 'description_az', 'description_ru', 'description_en', 'phone', 'whatsapp', 'website'),
    'program': ('name_az', 'name_ru', 'name_en', 'description_az', 'description_ru', 'description_en'),
    'activity': ('name_az', 'name_ru', 'name_en', 'description_az', 'description_ru', 'description_en', 'supplement_az', 'supplement_ru', 'supplement_en'),
    'offering_group': ('name_az', 'name_ru', 'name_en', 'age_from', 'age_to', 'lesson_format', 'language', 'schedule_text', 'teachers_text', 'conditions_az', 'conditions_ru', 'conditions_en'),
}


def volunteer_entity_form(kind, data=None, initial=None, *, existing=False):
    from django import forms
    from catalog.services import publication
    from catalog.services.permanent_place_rules import editor_pgettext as pgettext
    if kind not in VOLUNTEER_ENTITY_FIELDS:
        raise ValidationError('Unsupported volunteer entity form.')
    fields = {}
    model = publication.TARGETS[kind]
    for name in VOLUNTEER_ENTITY_FIELDS[kind]:
        db_field = model._meta.get_field(name)
        labels = {
            'phone': pgettext("Volunteer place forms", "Телефон"), 'whatsapp': 'WhatsApp', 'website': pgettext(
                "Volunteer place forms",
                "Сайт",
            ),
            'age_from': pgettext("Volunteer place forms", "Возраст от"), 'age_to': pgettext(
                "Volunteer place forms",
                "Возраст до",
            ),
            'lesson_format': pgettext("Volunteer place forms", "Формат занятия"),
            'language': pgettext("Volunteer place forms", "Язык"), 'schedule_text': pgettext(
                "Volunteer place forms",
                "Расписание",
            ),
            'teachers_text': pgettext("Volunteer place forms", "Преподаватели"),
        }
        if name.startswith('name_'):
            label = f"{pgettext("Volunteer place forms", "Название")} ({name[-2:].upper()})"
        elif name.startswith('description_'):
            label = f"{pgettext("Volunteer place forms", "Описание")} ({name[-2:].upper()})"
        elif name.startswith('supplement_'):
            label = f"{pgettext("Volunteer place forms", "Дополнение")} ({name[-2:].upper()})"
        elif name.startswith('conditions_'):
            label = f"{pgettext("Volunteer place forms", "Условия")} ({name[-2:].upper()})"
        else:
            label = labels.get(name, str(db_field.verbose_name))
        common = {'label': label, 'required': False}
        if name in {'age_from', 'age_to'}:
            fields[name] = forms.IntegerField(min_value=0, max_value=120, **common)
        elif name == 'website':
            fields[name] = forms.URLField(**common)
        elif name == 'lesson_format':
            fields[name] = forms.ChoiceField(choices=[('', '—'), *db_field.choices], **common)
        elif isinstance(db_field, models.TextField):
            fields[name] = forms.CharField(widget=forms.Textarea(attrs={'rows': 3}), **common)
        else:
            fields[name] = forms.CharField(max_length=db_field.max_length, **common)
    form_class = type('VolunteerEntityForm', ((ContactPhoneFormMixin, forms.Form) if kind == 'organization' else (forms.Form,)), fields)
    form = form_class(data=data, initial=initial, **({'preserve_existing_contacts': existing} if kind == 'organization' else {}))
    if data is not None and not form.is_valid():
        for name in form.errors:
            if name in form.fields:
                form.fields[name].widget.attrs.update({'aria-invalid': 'true', 'aria-describedby': f'id_{name}-error'})
    return form
